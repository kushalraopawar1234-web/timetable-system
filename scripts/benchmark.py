#!/usr/bin/env python
"""Run the solver benchmark from the CLI and write CSV + Markdown reports.

Examples
--------
    python scripts/benchmark.py --preset growth --solvers backtracking,ga
    python scripts/benchmark.py --size 2x8 --size 4x16 --timeout 20
    python scripts/benchmark.py --out docs/benchmark

The script only imports the pure solver package, so it does not need a
DATABASE_URL. Run it from the repository root with any Python 3.10+.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.benchmark_service import run_benchmark  # noqa: E402

PRESETS: dict[str, list[dict[str, int]]] = {
    "small": [{"departments": 1, "sections": 4}],
    "medium": [{"departments": 2, "sections": 12}],
    "growth": [
        {"departments": 1, "sections": 4},
        {"departments": 2, "sections": 8},
        {"departments": 4, "sections": 16},
        {"departments": 4, "sections": 24},
    ],
    "demo": [{"departments": 2, "sections": 8}],
}

FIELDS = [
    "departments",
    "sections",
    "solver",
    "variables",
    "ok",
    "gen_time_ms",
    "hard_violations",
    "soft_before",
    "soft_after",
    "optimize_ms",
    "nodes",
    "reason",
]


def parse_size(value: str) -> dict[str, int]:
    try:
        departments, sections = value.lower().split("x", 1)
        return {"departments": int(departments), "sections": int(sections)}
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid size {value!r}; expected DEPARTMENTSxSECTIONS, e.g. 2x8"
        ) from exc


def markdown(rows: list[dict], meta: dict) -> str:
    lines = [
        "# Solver benchmark",
        "",
        f"Seed `{meta['seed']}` · timeout `{meta['timeout_s']}s` per run · "
        f"{meta['rows']} rows. Soft score is a cost (lower is better).",
        "",
        "| Dept | Sections | Solver | Variables | Time (ms) | Nodes | Hard | Soft before | Soft after | Status |",
        "| ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for row in rows:
        status = "ok" if row["ok"] else (row["reason"] or "failed")
        lines.append(
            f"| {row['departments']} | {row['sections']} | {row['solver']} | "
            f"{row['variables']} | {row['gen_time_ms']} | {row['nodes'] or '–'} | "
            f"{row['hard_violations'] if row['hard_violations'] is not None else '–'} | "
            f"{row['soft_before'] if row['soft_before'] is not None else '–'} | "
            f"{row['soft_after'] if row['soft_after'] is not None else '–'} | {status} |"
        )
    lines += [
        "",
        f"> {meta['note']}",
        "",
        f"Estimated manual effort for this run: **{meta['manual_effort_estimate_hours']} hours**.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preset",
        choices=sorted(PRESETS),
        default="growth",
        help="named size preset (ignored when --size is given)",
    )
    parser.add_argument(
        "--size",
        action="append",
        type=parse_size,
        default=None,
        help="DEPARTMENTSxSECTIONS; repeatable",
    )
    parser.add_argument(
        "--solvers",
        default="backtracking,ga",
        help="comma separated: backtracking, ga (ortools if installed)",
    )
    parser.add_argument("--timeout", type=float, default=20.0, help="solver budget per run (s)")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--optimize-budget",
        type=float,
        default=1.0,
        help="simulated-annealing budget after each feasible solve (s)",
    )
    parser.add_argument(
        "--out",
        default=str(ROOT / "docs" / "benchmark"),
        help="output prefix; writes <prefix>.csv and <prefix>.md",
    )
    args = parser.parse_args()

    sizes = args.size if args.size else PRESETS[args.preset]
    solvers = [s.strip() for s in args.solvers.split(",") if s.strip()]
    print(
        f"Running {len(sizes)} size(s) × {len(solvers)} solver(s), "
        f"timeout {args.timeout}s …"
    )
    result = run_benchmark(
        sizes=sizes,
        solvers=solvers,
        timeout_s=args.timeout,
        seed=args.seed,
        optimize_budget_s=args.optimize_budget,
    )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    csv_path = out.with_suffix(".csv")
    md_path = out.with_suffix(".md")

    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow({key: row.get(key) for key in FIELDS})
    md_path.write_text(markdown(result["rows"], result["meta"]), encoding="utf-8")

    for row in result["rows"]:
        mark = "ok " if row["ok"] else "FAIL"
        print(
            f"  {mark} {row['sections']:>2} sections {row['solver']:<12} "
            f"{row['gen_time_ms']:>5} ms  soft {row['soft_after']}  {row['reason'] or ''}"
        )
    print(f"\nWrote {csv_path}\nWrote {md_path}")
    return 0 if all(row["ok"] for row in result["rows"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
