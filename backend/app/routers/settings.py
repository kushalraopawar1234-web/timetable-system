from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AppSetting
from ..schemas import SettingsRead, SoftWeights
from ..services.problem_builder import get_soft_weights

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsRead)
def read_settings(db: Session = Depends(get_db)) -> SettingsRead:
    return SettingsRead(soft_weights=SoftWeights(**get_soft_weights(db).as_dict()))


@router.put("", response_model=SettingsRead)
def update_settings(payload: SettingsRead, db: Session = Depends(get_db)) -> SettingsRead:
    row = db.get(AppSetting, "soft_weights")
    if row is None:
        row = AppSetting(key="soft_weights", value={})
        db.add(row)
    row.value = payload.soft_weights.model_dump()
    db.commit()
    return payload
