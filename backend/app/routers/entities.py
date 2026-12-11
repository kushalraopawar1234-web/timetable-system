"""CRUD routers for every domain entity (plus time config)."""

from __future__ import annotations

from typing import Any, Callable, Optional, Type

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, create_model
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import (
    Department,
    Room,
    Section,
    Subject,
    Teacher,
    TeacherAvailability,
    TeacherPreference,
    TeachingAssignment,
    TimeConfig,
)
from ..schemas import (
    AssignmentIn,
    AssignmentRead,
    DepartmentIn,
    DepartmentRead,
    RoomIn,
    RoomRead,
    SectionIn,
    SectionRead,
    SubjectIn,
    SubjectRead,
    TeacherAvailabilityIn,
    TeacherAvailabilityRead,
    TeacherIn,
    TeacherPreferenceIn,
    TeacherPreferenceRead,
    TeacherRead,
    TimeConfigIn,
    TimeConfigRead,
)

Validator = Callable[[Session, dict[str, Any]], None]


def _friendly_integrity(exc: IntegrityError) -> str:
    text = str(getattr(exc, "orig", exc)).lower()
    if "unique" in text or "duplicate" in text:
        return "A record with the same unique values already exists."
    if "foreign key" in text:
        return "Referenced record does not exist, or this record is still referenced."
    if "check constraint" in text:
        return "A database check constraint rejected this value."
    return "The database rejected this change."


def _conflict(exc: IntegrityError) -> ApiError:
    return ApiError("CONFLICT", _friendly_integrity(exc), status_code=409)


def make_update_schema(name: str, base: Type[BaseModel]) -> Type[BaseModel]:
    fields: dict[str, Any] = {}
    for key, info in base.model_fields.items():
        fields[key] = (Optional[info.annotation], None)
    return create_model(name, **fields)  # type: ignore[call-overload]


def generic_crud(
    *,
    prefix: str,
    tag: str,
    model: Type[BaseModel],
    create_schema: Type[BaseModel],
    read_schema: Type[BaseModel],
    search_columns: tuple[str, ...] = ("name",),
    validate: Optional[Validator] = None,
) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    update_schema = make_update_schema(f"{model.__name__}Update", create_schema)

    def get_or_404(db: Session, item_id: int):
        obj = db.get(model, item_id)
        if obj is None:
            raise ApiError(
                "NOT_FOUND",
                f"{model.__name__} {item_id} not found",
                status_code=404,
                entities=[{"id": item_id}],
            )
        return obj

    def list_items(
        db: Session = Depends(get_db),
        q: Optional[str] = Query(default=None, max_length=100),
        limit: int = Query(default=1000, ge=1, le=5000),
        offset: int = Query(default=0, ge=0),
    ):
        stmt = select(model)
        if q and search_columns:
            conditions = [
                getattr(model, col).ilike(f"%{q}%")
                for col in search_columns
                if hasattr(model, col)
            ]
            if conditions:
                stmt = stmt.where(or_(*conditions))
        stmt = stmt.order_by(model.id).limit(limit).offset(offset)
        return list(db.scalars(stmt))

    def create_item(payload, db: Session = Depends(get_db)):
        data = payload.model_dump()
        if validate:
            validate(db, data)
        obj = model(**data)
        db.add(obj)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise _conflict(exc) from exc
        db.refresh(obj)
        return obj

    def read_item(item_id: int, db: Session = Depends(get_db)):
        return get_or_404(db, item_id)

    def update_item(item_id: int, payload, db: Session = Depends(get_db)):
        obj = get_or_404(db, item_id)
        data = payload.model_dump(exclude_unset=True)
        if validate:
            merged = {**{c.name: getattr(obj, c.name) for c in obj.__table__.columns}, **data}
            validate(db, merged)
        for key, value in data.items():
            if value is not None:
                setattr(obj, key, value)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise _conflict(exc) from exc
        db.refresh(obj)
        return obj

    def delete_item(item_id: int, db: Session = Depends(get_db)):
        obj = get_or_404(db, item_id)
        db.delete(obj)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise _conflict(exc) from exc
        return Response(status_code=204)

    # Dynamic payload schemas are local to this factory, so resolve the
    # annotation explicitly before FastAPI inspects the signature.
    create_item.__annotations__["payload"] = create_schema
    update_item.__annotations__["payload"] = update_schema

    router.add_api_route(
        "", list_items, methods=["GET"], response_model=list[read_schema]
    )
    router.add_api_route(
        "",
        create_item,
        methods=["POST"],
        response_model=read_schema,
        status_code=201,
    )
    router.add_api_route(
        "/{item_id}", read_item, methods=["GET"], response_model=read_schema
    )
    router.add_api_route(
        "/{item_id}", update_item, methods=["PATCH"], response_model=read_schema
    )
    router.add_api_route("/{item_id}", delete_item, methods=["DELETE"], status_code=204)

    return router


# --------------------------------------------------------------------------- helpers
def get_time_config(db: Session) -> Optional[TimeConfig]:
    return db.get(TimeConfig, 1)


def validate_slot(db: Session, data: dict[str, Any]) -> None:
    cfg = get_time_config(db)
    days = cfg.days_per_week if cfg else 5
    periods = cfg.periods_per_day if cfg else 8
    day = data.get("day")
    period = data.get("period")
    if day is not None and not (1 <= int(day) <= days):
        raise ApiError(
            "INVALID_SLOT",
            f"day must be between 1 and {days} (time_config.days_per_week)",
            status_code=422,
            entities=[{"field": "day", "value": day}],
        )
    if period is not None and not (1 <= int(period) <= periods):
        raise ApiError(
            "INVALID_SLOT",
            f"period must be between 1 and {periods} (time_config.periods_per_day)",
            status_code=422,
            entities=[{"field": "period", "value": period}],
        )


# --------------------------------------------------------------------------- routers
router = APIRouter()
router.include_router(
    generic_crud(
        prefix="/departments",
        tag="departments",
        model=Department,
        create_schema=DepartmentIn,
        read_schema=DepartmentRead,
    )
)
router.include_router(
    generic_crud(
        prefix="/teachers",
        tag="teachers",
        model=Teacher,
        create_schema=TeacherIn,
        read_schema=TeacherRead,
        search_columns=("name", "email"),
    )
)
router.include_router(
    generic_crud(
        prefix="/sections",
        tag="sections",
        model=Section,
        create_schema=SectionIn,
        read_schema=SectionRead,
    )
)
router.include_router(
    generic_crud(
        prefix="/subjects",
        tag="subjects",
        model=Subject,
        create_schema=SubjectIn,
        read_schema=SubjectRead,
        search_columns=("code", "name"),
    )
)
router.include_router(
    generic_crud(
        prefix="/teaching-assignments",
        tag="teaching-assignments",
        model=TeachingAssignment,
        create_schema=AssignmentIn,
        read_schema=AssignmentRead,
        search_columns=(),
    )
)
router.include_router(
    generic_crud(
        prefix="/rooms",
        tag="rooms",
        model=Room,
        create_schema=RoomIn,
        read_schema=RoomRead,
    )
)
router.include_router(
    generic_crud(
        prefix="/teacher-availability",
        tag="teacher-availability",
        model=TeacherAvailability,
        create_schema=TeacherAvailabilityIn,
        read_schema=TeacherAvailabilityRead,
        search_columns=(),
        validate=validate_slot,
    )
)
router.include_router(
    generic_crud(
        prefix="/teacher-preferences",
        tag="teacher-preferences",
        model=TeacherPreference,
        create_schema=TeacherPreferenceIn,
        read_schema=TeacherPreferenceRead,
        search_columns=(),
        validate=validate_slot,
    )
)

time_router = APIRouter(prefix="/time-config", tags=["time-config"])


@time_router.get("", response_model=TimeConfigRead)
def read_time_config(db: Session = Depends(get_db)):
    cfg = get_time_config(db)
    if cfg is None:
        return TimeConfigRead(days_per_week=5, periods_per_day=8, break_after_periods=[])
    return cfg


@time_router.put("", response_model=TimeConfigRead)
def upsert_time_config(payload: TimeConfigIn, db: Session = Depends(get_db)):
    cfg = get_time_config(db)
    if cfg is None:
        cfg = TimeConfig(id=1)
        db.add(cfg)
    for key, value in payload.model_dump().items():
        setattr(cfg, key, value)
    db.commit()
    db.refresh(cfg)
    return cfg


router.include_router(time_router)
