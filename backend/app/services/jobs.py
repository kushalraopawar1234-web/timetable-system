"""Background solver jobs so HTTP requests never hit Render's request timeout."""

from __future__ import annotations

import logging
from typing import Any

from ..db import get_session_factory
from ..errors import ApiError
from ..models import SolverJob
from .timetable_ops import (
    GenerationFailure,
    PrevalidationFailure,
    generate_timetable,
)

log = logging.getLogger("timetable.jobs")


def _set_failed(db, job_id: str, code: str, message: str, entities: list | None = None) -> None:
    job = db.get(SolverJob, job_id)
    if job is None:
        return
    job.status = "failed"
    job.error = {
        "reasons": [
            {"code": code, "message": message, "entities": entities or []}
        ]
    }
    db.commit()


def run_generation_job(job_id: str) -> None:
    db = get_session_factory()()
    try:
        job = db.get(SolverJob, job_id)
        if job is None:
            log.warning("Job %s vanished", job_id)
            return
        job.status = "running"
        db.commit()
        params: dict[str, Any] = job.params or {}
        tt, metrics = generate_timetable(
            db,
            solver=params.get("solver", "backtracking"),
            seed=int(params.get("seed", 0)),
            timeout_s=params.get("timeout_s"),
            name=params.get("name"),
            optimize=bool(params.get("optimize", True)),
            optimize_budget_s=float(params.get("optimize_budget_s", 3.0)),
        )
        job = db.get(SolverJob, job_id)
        if job is not None:
            job.status = "done"
            job.timetable_id = tt.id
            job.result = {"timetable_id": tt.id, "metrics": metrics}
            db.commit()
    except PrevalidationFailure as exc:
        db.rollback()
        _set_failed(
            db,
            job_id,
            "VALIDATION_FAILED",
            "Pre-validation failed; fix the reasons and retry.",
            exc.report.get("reasons", []),
        )
    except GenerationFailure as exc:
        db.rollback()
        _set_failed(
            db,
            job_id,
            exc.reason.get("code", "GENERATION_FAILED"),
            exc.reason.get("message", "Solver could not find a feasible timetable."),
            exc.reason.get("entities", []),
        )
    except ApiError as exc:
        db.rollback()
        _set_failed(db, job_id, exc.code, exc.message, exc.entities)
    except Exception as exc:  # pragma: no cover - defensive
        db.rollback()
        log.exception("Generation job %s crashed", job_id)
        _set_failed(db, job_id, "INTERNAL_ERROR", f"{type(exc).__name__}: {exc}")
    finally:
        db.close()
