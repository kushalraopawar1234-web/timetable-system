from __future__ import annotations

from fastapi import APIRouter

from ..schemas import BenchmarkRequest
from ..services.benchmark_service import run_benchmark

router = APIRouter(tags=["benchmark"])


@router.post("/benchmark")
def benchmark(payload: BenchmarkRequest) -> dict:
    sizes = [s.model_dump() for s in payload.sizes] or [{"departments": 1, "sections": 2}]
    return run_benchmark(
        sizes=sizes,
        solvers=payload.solvers,
        timeout_s=payload.timeout_s,
        seed=payload.seed,
    )
