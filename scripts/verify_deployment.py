#!/usr/bin/env python
"""End-to-end deployment verification against a running instance.

    python scripts/verify_deployment.py --base-url https://my-app.onrender.com

Checks (in order):
  1. local env safety (no SQLite / localhost / direct Supabase host)
  2. /health and database connectivity
  3. reference data endpoints
  4. pre-validation (optionally seeds the demo dataset first)
  5. synchronous generation with 0 hard violations
  6. section view round-trip
  7. Excel + PDF exports
  8. background job lifecycle (optional)

Exit code 0 only when every required check passes.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""
    required: bool = True


def check_env() -> list[Check]:
    checks: list[Check] = []
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        checks.append(
            Check(
                "env DATABASE_URL",
                False,
                "not set in this shell (fine if the platform injects it remotely; "
                "skip with --skip-env)",
                required=False,
            )
        )
        return checks
    lowered = url.lower()
    problems = []
    if lowered.startswith("sqlite"):
        problems.append("SQLite is not supported")
    if "localhost" in lowered or "127.0.0.1" in lowered:
        problems.append("local database host")
    if "supabase.co" in lowered and ".pooler.supabase.com" not in lowered:
        problems.append("direct Supabase host (IPv6-only on Render)")
    if "pooler.supabase.com" in lowered and ":6543" not in lowered and ":5432" not in lowered:
        problems.append("Supavisor URL should use port 6543 (app) or 5432 (migrations)")
    checks.append(Check("env DATABASE_URL", not problems, "; ".join(problems) or "looks safe"))
    return checks


def magic_ok(content: bytes, kind: str) -> bool:
    if kind == "xlsx":
        return content[:2] == b"PK" and len(content) > 1000
    return content[:4] == b"%PDF" and len(content) > 1000


def run(args: argparse.Namespace) -> list[Check]:
    checks: list[Check] = []
    if not args.skip_env:
        checks.extend(check_env())

    headers: dict[str, str] = {}
    base = args.base_url.rstrip("/")
    api = f"{base}{args.api_prefix}"

    with httpx.Client(timeout=args.timeout, follow_redirects=True) as client:
        # ---- auth (optional) ----
        if args.email and args.password:
            try:
                response = client.post(
                    f"{api}/auth/login",
                    json={"email": args.email, "password": args.password},
                )
                ok = response.status_code == 200
                detail = "token acquired" if ok else f"HTTP {response.status_code}: {response.text[:180]}"
                checks.append(Check("auth login", ok, detail))
                if ok:
                    headers["Authorization"] = f"Bearer {response.json()['access_token']}"
            except httpx.HTTPError as exc:
                checks.append(Check("auth login", False, str(exc)))

        # ---- health ----
        try:
            response = client.get(f"{base}/health")
            body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
            db = body.get("database", {}) if isinstance(body, dict) else {}
            ok = response.status_code == 200 and db.get("ok") is True
            checks.append(
                Check(
                    "health + database",
                    ok,
                    f"HTTP {response.status_code}, db.ok={db.get('ok')}, {db.get('message', '')}".strip(", "),
                )
            )
        except httpx.HTTPError as exc:
            checks.append(Check("health + database", False, str(exc)))
            return checks

        # ---- SPA ----
        try:
            response = client.get(f"{base}/")
            ok = response.status_code == 200 and "text/html" in response.headers.get("content-type", "")
            checks.append(Check("SPA index", ok, f"HTTP {response.status_code}"))
        except httpx.HTTPError as exc:
            checks.append(Check("SPA index", False, str(exc)))

        # ---- reference data ----
        for name, path in (
            ("time config", "/time-config"),
            ("timetables list", "/timetables"),
        ):
            try:
                response = client.get(f"{api}{path}", headers=headers)
                checks.append(Check(name, response.status_code == 200, f"HTTP {response.status_code}"))
            except httpx.HTTPError as exc:
                checks.append(Check(name, False, str(exc)))

        # ---- optional seed ----
        if args.seed_demo:
            try:
                response = client.post(f"{api}/seed/demo", headers=headers)
                checks.append(
                    Check(
                        "seed demo dataset",
                        response.status_code == 200,
                        f"HTTP {response.status_code}: {response.text[:160]}",
                    )
                )
            except httpx.HTTPError as exc:
                checks.append(Check("seed demo dataset", False, str(exc)))

        # ---- validate ----
        try:
            response = client.post(f"{api}/validate", headers=headers)
            body = response.json() if response.status_code == 200 else {}
            ok = response.status_code == 200 and body.get("ok") is True
            checks.append(
                Check(
                    "pre-validation",
                    ok,
                    f"HTTP {response.status_code}, ok={body.get('ok')}, "
                    f"reasons={len(body.get('reasons', []))}",
                    required=args.seed_demo,
                )
            )
        except httpx.HTTPError as exc:
            checks.append(Check("pre-validation", False, str(exc), required=False))

        # ---- generate ----
        timetable_id: Optional[int] = None
        try:
            response = client.post(
                f"{api}/timetables/generate",
                headers=headers,
                json={
                    "solver": args.solver,
                    "seed": 7,
                    "timeout_s": args.solver_timeout,
                    "optimize": False,
                    "run_in_background": False,
                },
            )
            ok = response.status_code == 201
            body = response.json() if ok else {}
            if ok:
                timetable_id = body["timetable"]["id"]
                ok = body["timetable"]["hard_violations"] == 0
                detail = (
                    f"HTTP 201, id={timetable_id}, "
                    f"hard={body['timetable']['hard_violations']}, "
                    f"soft={body['timetable']['soft_score']:.2f}, "
                    f"ms={body['timetable']['gen_time_ms']}"
                )
            else:
                detail = f"HTTP {response.status_code}: {response.text[:220]}"
            checks.append(Check("generate timetable", ok, detail))
        except (httpx.HTTPError, KeyError) as exc:
            checks.append(Check("generate timetable", False, repr(exc)))

        # ---- view + exports ----
        if timetable_id is not None:
            try:
                sections = client.get(f"{api}/sections", headers=headers).json()
                entity = sections[0]["id"] if sections else 1
                response = client.get(
                    f"{api}/timetables/{timetable_id}/view",
                    headers=headers,
                    params={"mode": "section", "entity_id": entity},
                )
                body = response.json() if response.status_code == 200 else {}
                grid = body.get("grid", [])
                filled = sum(1 for row in grid for cell in row if cell)
                checks.append(
                    Check(
                        "section view",
                        response.status_code == 200 and filled > 0 and not body.get("conflicts"),
                        f"HTTP {response.status_code}, {filled} filled cells, "
                        f"{len(body.get('conflicts', []))} conflicts",
                    )
                )
            except (httpx.HTTPError, KeyError, IndexError) as exc:
                checks.append(Check("section view", False, repr(exc)))

            for kind in ("xlsx", "pdf"):
                try:
                    response = client.get(
                        f"{api}/timetables/{timetable_id}/export/{kind}", headers=headers
                    )
                    ok = response.status_code == 200 and magic_ok(response.content, kind)
                    checks.append(
                        Check(
                            f"export {kind}",
                            ok,
                            f"HTTP {response.status_code}, {len(response.content)} bytes, "
                            f"magic {'valid' if ok else 'invalid'}",
                        )
                    )
                except httpx.HTTPError as exc:
                    checks.append(Check(f"export {kind}", False, str(exc)))

        # ---- background job ----
        if args.check_background:
            try:
                import time

                response = client.post(
                    f"{api}/timetables/generate",
                    headers=headers,
                    json={
                        "solver": "backtracking",
                        "seed": 11,
                        "timeout_s": args.solver_timeout,
                        "optimize": False,
                        "run_in_background": True,
                    },
                )
                job_id = response.json().get("job_id") if response.status_code == 202 else None
                status = "no job id"
                body = {}
                if job_id:
                    deadline = time.monotonic() + args.timeout
                    while time.monotonic() < deadline:
                        job = client.get(f"{api}/jobs/{job_id}", headers=headers)
                        body = job.json() if job.status_code == 200 else {}
                        status = body.get("status", "?")
                        if status in ("done", "failed"):
                            break
                        time.sleep(0.5)
                ok = status == "done" and body.get("timetable_id") is not None
                checks.append(Check("background job", ok, f"job={job_id}, status={status}"))
            except httpx.HTTPError as exc:
                checks.append(Check("background job", False, str(exc)))

    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("DEPLOY_BASE_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument("--api-prefix", default="/api/v1")
    parser.add_argument("--email", default=os.environ.get("DEPLOY_EMAIL"))
    parser.add_argument("--password", default=os.environ.get("DEPLOY_PASSWORD"))
    parser.add_argument("--solver", default="backtracking")
    parser.add_argument("--solver-timeout", type=float, default=30)
    parser.add_argument("--timeout", type=float, default=60, help="HTTP timeout (s)")
    parser.add_argument("--seed-demo", action="store_true", help="POST /seed/demo first")
    parser.add_argument("--check-background", action="store_true")
    parser.add_argument("--skip-env", action="store_true", help="ignore local DATABASE_URL checks")
    args = parser.parse_args()

    print(f"Verifying {args.base_url} …\n")
    checks = run(args)
    width = max(len(c.name) for c in checks) if checks else 10
    failed_required = 0
    for check in checks:
        status = "PASS" if check.ok else ("WARN" if not check.required else "FAIL")
        if not check.ok and check.required:
            failed_required += 1
        print(f"[{status}] {check.name:<{width}}  {check.detail}")

    print(
        f"\n{len(checks) - failed_required}/{len(checks)} checks passed "
        f"({failed_required} required failure(s))."
    )
    return 0 if failed_required == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
