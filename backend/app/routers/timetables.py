from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..errors import ApiError
from ..models import SolverJob, Timetable
from ..schemas import (
    GenerateRequest,
    JobRead,
    OptimizeRequest,
    TimetableDetail,
    TimetableView,
)
from ..solver import LocalSearchOptimizer
from ..services.jobs import run_generation_job
from ..services.problem_builder import get_soft_weights, load_problem
from ..services.timetable_ops import (
    GenerationFailure,
    PrevalidationFailure,
    build_view,
    generate_timetable,
    get_timetable_or_404,
    load_placements,
    replace_entries,
    timetable_counts,
)

router = APIRouter(tags=["timetables"])


def _detail(tt: Timetable, db: Session) -> TimetableDetail:
    return TimetableDetail(
        id=tt.id,
        name=tt.name,
        created_at=tt.created_at,
        status=tt.status,
        solver_used=tt.solver_used,
        gen_time_ms=tt.gen_time_ms,
        hard_violations=tt.hard_violations,
        soft_score=tt.soft_score,
        seed=tt.seed,
        config_snapshot=tt.config_snapshot or {},
        notes=tt.notes,
        entry_count=timetable_counts(db, tt.id),
    )


@router.get("/timetables", response_model=list[TimetableDetail])
def list_timetables(
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=500),
):
    rows = list(
        db.scalars(select(Timetable).order_by(Timetable.created_at.desc()).limit(limit))
    )
    return [_detail(tt, db) for tt in rows]


@router.get("/timetables/{timetable_id}", response_model=TimetableDetail)
def read_timetable(timetable_id: int, db: Session = Depends(get_db)):
    return _detail(get_timetable_or_404(db, timetable_id), db)


@router.delete("/timetables/{timetable_id}", status_code=204)
def delete_timetable(timetable_id: int, db: Session = Depends(get_db)):
    tt = get_timetable_or_404(db, timetable_id)
    db.delete(tt)
    db.commit()
    return Response(status_code=204)


@router.post("/timetables/generate")
def generate(
    payload: GenerateRequest,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if payload.run_in_background:
        job = SolverJob(
            kind="generate",
            status="pending",
            params=payload.model_dump(mode="json"),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        background.add_task(run_generation_job, job.id)
        response.status_code = 202
        return {
            "ok": True,
            "job_id": job.id,
            "status": "pending",
            "poll": f"/api/v1/jobs/{job.id}",
        }

    try:
        tt, metrics = generate_timetable(
            db,
            solver=payload.solver,
            seed=payload.seed,
            timeout_s=payload.timeout_s,
            name=payload.name,
            optimize=payload.optimize,
            optimize_budget_s=payload.optimize_budget_s,
        )
    except PrevalidationFailure as exc:
        return JSONResponse(
            status_code=422,
            content=jsonable_encoder(
                {
                    "ok": False,
                    "reasons": exc.report.get("reasons", []),
                    "stats": exc.report.get("stats", {}),
                }
            ),
        )
    except GenerationFailure as exc:
        return JSONResponse(
            status_code=422,
            content=jsonable_encoder(
                {
                    "ok": False,
                    "reasons": [exc.reason],
                    "stats": exc.stats,
                }
            ),
        )
    response.status_code = 201
    return {
        "ok": True,
        "timetable": jsonable_encoder(_detail(tt, db)),
        "metrics": metrics,
    }


@router.post("/timetables/{timetable_id}/optimize")
def optimize_timetable(
    timetable_id: int,
    payload: OptimizeRequest,
    db: Session = Depends(get_db),
):
    tt = get_timetable_or_404(db, timetable_id)
    problem = load_problem(db)
    placements = load_placements(db, timetable_id, problem)
    if not placements:
        raise ApiError("EMPTY_TIMETABLE", "This timetable has no entries to optimize.", 422)
    weights = get_soft_weights(db)
    result = LocalSearchOptimizer(
        problem,
        placements,
        weights=weights,
        seed=payload.seed,
        time_budget_s=payload.time_budget_s,
    ).run()
    if not result.ok:
        raise ApiError(
            "OPTIMIZER_FAILED",
            "Optimizer could not keep the timetable hard-feasible; nothing was saved.",
            409,
        )
    updated = replace_entries(
        db,
        tt,
        problem,
        result.placements,
        weights,
        extra_stats={
            "kind": "optimize",
            "score_before": round(result.score_before, 4),
            "score_after": round(result.score_after, 4),
            **result.stats,
        },
    )
    return {
        "ok": True,
        "timetable_id": updated.id,
        "score_before": round(result.score_before, 4),
        "score_after": round(result.score_after, 4),
        "improvement": round(result.score_before - result.score_after, 4),
        "breakdown_before": result.breakdown_before,
        "breakdown_after": result.breakdown_after,
        "stats": result.stats,
        "timetable": jsonable_encoder(_detail(updated, db)),
    }


@router.get("/timetables/{timetable_id}/view", response_model=TimetableView)
def view_timetable(
    timetable_id: int,
    mode: str = Query(default="section", pattern="^(section|teacher|room)$"),
    entity_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
):
    tt = get_timetable_or_404(db, timetable_id)
    return build_view(db, tt, mode, entity_id)


@router.get("/jobs/{job_id}", response_model=JobRead)
def read_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(SolverJob, job_id)
    if job is None:
        raise ApiError("NOT_FOUND", "Job not found.", 404)
    return job


@router.get("/jobs", response_model=list[JobRead])
def list_jobs(
    db: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
):
    return list(
        db.scalars(select(SolverJob).order_by(SolverJob.created_at.desc()).limit(limit))
    )
