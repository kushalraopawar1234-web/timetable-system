from __future__ import annotations

from datetime import date

from .conftest import requires_db

pytestmark = requires_db


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"]["ok"] is True


def test_seed_demo_and_validate(seeded_client):
    client = seeded_client
    response = client.post("/api/v1/validate")
    assert response.status_code == 200
    report = response.json()
    assert report["ok"] is True, report["reasons"]
    assert report["stats"]["sections"] == 8
    assert report["stats"]["teachers"] == 20
    assert report["stats"]["lab_rooms"] >= 2


def test_generate_view_optimize_export(seeded_client):
    client = seeded_client
    generated = client.post(
        "/api/v1/timetables/generate",
        json={
            "solver": "backtracking",
            "seed": 11,
            "timeout_s": 20,
            "optimize": False,
        },
    )
    assert generated.status_code == 201, generated.text
    body = generated.json()
    assert body["metrics"]["hard_violations"] == 0
    assert body["timetable"]["hard_violations"] == 0
    tt_id = body["timetable"]["id"]

    sections = client.get("/api/v1/sections").json()
    view = client.get(
        f"/api/v1/timetables/{tt_id}/view",
        params={"mode": "section", "entity_id": sections[0]["id"]},
    )
    assert view.status_code == 200
    payload = view.json()
    assert payload["days_per_week"] == 5
    assert payload["periods_per_day"] == 8
    assert len(payload["grid"]) == 5
    assert all(len(row) == 8 for row in payload["grid"])
    assert payload["conflicts"] == []
    assert sum(1 for row in payload["grid"] for cell in row if cell) > 0

    optimized = client.post(
        f"/api/v1/timetables/{tt_id}/optimize",
        json={"time_budget_s": 1.0, "seed": 3},
    )
    assert optimized.status_code == 200, optimized.text
    opt = optimized.json()
    assert opt["stats"]["hard_violations"] == 0
    assert opt["score_after"] <= opt["score_before"] + 1e-6

    xlsx = client.get(f"/api/v1/timetables/{tt_id}/export/xlsx")
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"

    pdf = client.get(f"/api/v1/timetables/{tt_id}/export/pdf")
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


def test_absence_dry_run_then_apply(seeded_client):
    client = seeded_client
    generated = client.post(
        "/api/v1/timetables/generate",
        json={"solver": "backtracking", "seed": 4, "timeout_s": 20, "optimize": False},
    )
    assert generated.status_code == 201, generated.text
    tt_id = generated.json()["timetable"]["id"]

    teachers = client.get("/api/v1/teachers").json()
    payload = {
        "teacher_id": teachers[0]["id"],
        "day_from": "2026-12-14",  # Monday
        "day_to": "2026-12-18",  # Friday
        "reason": "conference",
        "dry_run": True,
    }
    preview = client.post(f"/api/v1/timetables/{tt_id}/absence", json=payload)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["ok"] is True, body
    assert body["hard_violations"] == 0
    assert body["diff"]["removed"], "teacher should have sessions during the week"

    payload["dry_run"] = False
    applied = client.post(f"/api/v1/timetables/{tt_id}/absence", json=payload)
    assert applied.status_code == 200, applied.text
    assert applied.json()["hard_violations"] == 0

    detail = client.get(f"/api/v1/timetables/{tt_id}").json()
    assert detail["hard_violations"] == 0


def test_generate_infeasible_returns_422(seeded_client):
    client = seeded_client
    rooms = client.get("/api/v1/rooms").json()
    for room in rooms:
        assert client.delete(f"/api/v1/rooms/{room['id']}").status_code == 204
    response = client.post(
        "/api/v1/timetables/generate",
        json={"solver": "backtracking", "seed": 1, "timeout_s": 5, "optimize": False},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["ok"] is False
    assert body["reasons"]
    assert all({"code", "message", "entities"} <= set(r) for r in body["reasons"])


def test_crud_conflict_and_validation(seeded_client):
    client = seeded_client
    created = client.post(
        "/api/v1/departments",
        json={"name": "Mechanical Engineering", "code": "ME"},
    )
    assert created.status_code == 201
    dept_id = created.json()["id"]

    duplicate = client.post(
        "/api/v1/departments",
        json={"name": "Mechanical Engineering", "code": "ME2"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["reasons"][0]["code"] == "CONFLICT"

    patched = client.patch(
        f"/api/v1/departments/{dept_id}", json={"code": "MECH"}
    )
    assert patched.status_code == 200
    assert patched.json()["code"] == "MECH"

    invalid = client.post("/api/v1/teachers", json={"name": "No Department"})
    assert invalid.status_code == 422
    assert invalid.json()["reasons"]

    assert client.delete(f"/api/v1/departments/{dept_id}").status_code == 204


def test_import_template_roundtrip(seeded_client):
    client = seeded_client
    template = client.get("/api/v1/import/template")
    assert template.status_code == 200
    assert template.content[:2] == b"PK"

    response = client.post(
        "/api/v1/import/excel",
        files={
            "file": (
                "timetable.xlsx",
                template.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["ok"] is True


def test_benchmark_small(seeded_client):
    response = seeded_client.post(
        "/api/v1/benchmark",
        json={
            "sizes": [{"departments": 1, "sections": 2}],
            "solvers": ["backtracking"],
            "timeout_s": 5,
            "seed": 1,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["rows"]
    assert body["rows"][0]["ok"] is True
    assert body["rows"][0]["hard_violations"] == 0


def test_auth_login_and_roles(seeded_client):
    from app.config import get_settings

    settings = get_settings()
    login = seeded_client.post(
        "/api/v1/auth/login",
        json={"email": settings.demo_admin_email, "password": settings.demo_admin_password},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    me = seeded_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert me.status_code == 200
    assert me.json()["role"] == "admin"
    users = seeded_client.get(
        "/api/v1/auth/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert users.status_code == 200
    assert len(users.json()) >= 1
    forbidden = seeded_client.get("/api/v1/auth/users")
    assert forbidden.status_code == 401
