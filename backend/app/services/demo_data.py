"""Realistic, deterministic demo dataset (2 departments, 8 sections, 20 teachers,
25 subjects, theory + lab rooms of varying capacity).

``POST /api/v1/seed/demo`` calls this. It is intentionally sized so the demo
generates in well under a second, while still exercising labs, capacities,
breaks, availability and preferences.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Absence,
    AppSetting,
    Department,
    Room,
    Section,
    SolverJob,
    Subject,
    Teacher,
    TeacherAvailability,
    TeacherPreference,
    TeachingAssignment,
    Timetable,
    TimeConfig,
    User,
)
from ..security import hash_password

DEMO_TEACHERS = {
    "CSE": [
        ("Dr. Ananya Rao", "ananya.rao@example.edu"),
        ("Dr. Vikram Mehta", "vikram.mehta@example.edu"),
        ("Prof. Neha Gupta", "neha.gupta@example.edu"),
        ("Dr. Arjun Nair", "arjun.nair@example.edu"),
        ("Prof. Kavita Iyer", "kavita.iyer@example.edu"),
        ("Dr. Rahul Bose", "rahul.bose@example.edu"),
        ("Prof. Meera Joshi", "meera.joshi@example.edu"),
        ("Dr. Sanjay Verma", "sanjay.verma@example.edu"),
        ("Prof. Divya Menon", "divya.menon@example.edu"),
        ("Dr. Karthik Reddy", "karthik.reddy@example.edu"),
    ],
    "ECE": [
        ("Dr. Latha Krishnan", "latha.krishnan@example.edu"),
        ("Dr. Imran Sheikh", "imran.sheikh@example.edu"),
        ("Prof. Priya Desai", "priya.desai@example.edu"),
        ("Dr. Rohan Kulkarni", "rohan.kulkarni@example.edu"),
        ("Prof. Sneha Pillai", "sneha.pillai@example.edu"),
        ("Dr. Aditya Sharma", "aditya.sharma@example.edu"),
        ("Prof. Fatima Khan", "fatima.khan@example.edu"),
        ("Dr. Girish Patil", "girish.patil@example.edu"),
        ("Prof. Ritu Saxena", "ritu.saxena@example.edu"),
        ("Dr. Manoj Thomas", "manoj.thomas@example.edu"),
    ],
}

DEMO_SUBJECTS = {
    "CSE": [
        ("CS301", "Data Structures", False, 4, 1),
        ("CS302", "Database Management Systems", False, 4, 1),
        ("CS303", "Operating Systems", False, 4, 1),
        ("CS304", "Computer Networks", False, 3, 1),
        ("CS305", "Theory of Computation", False, 3, 1),
        ("CS306", "Software Engineering", False, 3, 1),
        ("CS307", "Artificial Intelligence", False, 4, 1),
        ("CS308", "Machine Learning", False, 3, 1),
        ("CS351", "Data Structures Lab", True, 2, 2),
        ("CS352", "DBMS Lab", True, 2, 2),
        ("CS353", "OS Lab", True, 2, 2),
        ("CS354", "Networks Lab", True, 2, 2),
        ("CS355", "AI Lab", True, 2, 2),
    ],
    "ECE": [
        ("EC301", "Digital Electronics", False, 4, 1),
        ("EC302", "Signals and Systems", False, 4, 1),
        ("EC303", "Analog Circuits", False, 4, 1),
        ("EC304", "Microprocessors", False, 3, 1),
        ("EC305", "Communication Systems", False, 3, 1),
        ("EC306", "Control Systems", False, 3, 1),
        ("EC307", "VLSI Design", False, 3, 1),
        ("EC308", "Embedded Systems", False, 3, 1),
        ("EC351", "Digital Electronics Lab", True, 2, 2),
        ("EC352", "Signals Lab", True, 2, 2),
        ("EC353", "Microprocessor Lab", True, 2, 2),
        ("EC354", "Communication Lab", True, 2, 2),
    ],
}

# section -> (department, semester, strength, [subject codes])
DEMO_SECTIONS = [
    ("CS-3A", "CSE", 3, 60, ["CS301", "CS302", "CS303", "CS304", "CS305", "CS351", "CS352"]),
    ("CS-3B", "CSE", 3, 60, ["CS301", "CS302", "CS303", "CS304", "CS305", "CS351", "CS352"]),
    ("CS-5A", "CSE", 5, 58, ["CS306", "CS307", "CS308", "CS304", "CS305", "CS353", "CS354"]),
    ("CS-5B", "CSE", 5, 58, ["CS306", "CS307", "CS308", "CS304", "CS305", "CS353", "CS354"]),
    ("EC-3A", "ECE", 3, 60, ["EC301", "EC302", "EC303", "EC304", "EC305", "EC351", "EC352"]),
    ("EC-3B", "ECE", 3, 60, ["EC301", "EC302", "EC303", "EC304", "EC305", "EC351", "EC352"]),
    ("EC-5A", "ECE", 5, 55, ["EC305", "EC306", "EC307", "EC308", "EC304", "EC353", "EC354"]),
    ("EC-5B", "ECE", 5, 55, ["EC305", "EC306", "EC307", "EC308", "EC304", "EC353", "EC354"]),
]

DEMO_ROOMS = [
    ("C-101", 70, False, "CSE"),
    ("C-102", 70, False, "CSE"),
    ("C-201", 60, False, "CSE"),
    ("C-202", 60, False, "CSE"),
    ("E-101", 70, False, "ECE"),
    ("E-102", 60, False, "ECE"),
    ("Seminar Hall", 120, False, None),
    ("CS Lab 1", 60, True, "CSE"),
    ("CS Lab 2", 60, True, "CSE"),
    ("EC Lab 1", 60, True, "ECE"),
    ("EC Lab 2", 60, True, "ECE"),
]

DEPARTMENT_NAMES = {
    "CSE": "Computer Science & Engineering",
    "ECE": "Electronics & Communication Engineering",
}


def seed_demo(db: Session, reset: bool = True) -> dict[str, Any]:
    settings = get_settings()
    if reset:
        # Child tables first. Users are preserved (auth survives a reseed).
        db.execute(delete(Absence))
        db.execute(delete(SolverJob))
        db.execute(delete(Timetable))
        db.execute(delete(TeachingAssignment))
        db.execute(delete(TeacherPreference))
        db.execute(delete(TeacherAvailability))
        db.execute(delete(Subject))
        db.execute(delete(Section))
        db.execute(delete(Teacher))
        db.execute(delete(Room))
        db.execute(delete(Department))
        db.execute(delete(TimeConfig))
        db.commit()

    depts: dict[str, Department] = {}
    for code, name in DEPARTMENT_NAMES.items():
        dept = Department(name=name, code=code)
        db.add(dept)
        depts[code] = dept
    db.flush()

    teachers: dict[str, list[Teacher]] = {"CSE": [], "ECE": []}
    for code, people in DEMO_TEACHERS.items():
        for name, email in people:
            teacher = Teacher(
                name=name,
                email=email,
                department_id=depts[code].id,
                max_periods_per_day=6,
                max_periods_per_week=24,
            )
            db.add(teacher)
            teachers[code].append(teacher)
    db.flush()

    # One unavailable afternoon slot + a handful of preferred morning slots.
    for code, people in teachers.items():
        for index, teacher in enumerate(people):
            db.add(
                TeacherAvailability(
                    teacher_id=teacher.id,
                    day=(index % 5) + 1,
                    period=7 + (index % 2),
                    available=False,
                )
            )
            preferred = [
                ((index + 0) % 5 + 1, 1),
                ((index + 1) % 5 + 1, 2),
                ((index + 2) % 5 + 1, 3),
                ((index + 3) % 5 + 1, 5),
                ((index + 4) % 5 + 1, 6),
            ]
            for day, period in preferred:
                db.add(
                    TeacherPreference(
                        teacher_id=teacher.id, day=day, period=period, weight=1.0
                    )
                )

    subjects: dict[str, Subject] = {}
    for code, rows in DEMO_SUBJECTS.items():
        for subject_code, name, is_lab, ppw, block in rows:
            subject = Subject(
                code=subject_code,
                name=name,
                department_id=depts[code].id,
                is_lab=is_lab,
                periods_per_week=ppw,
                lab_block_size=block,
            )
            db.add(subject)
            subjects[subject_code] = subject
    db.flush()

    rooms: list[Room] = []
    for name, capacity, is_lab, dept_code in DEMO_ROOMS:
        room = Room(
            name=name,
            capacity=capacity,
            is_lab=is_lab,
            department_id=depts[dept_code].id if dept_code else None,
        )
        db.add(room)
        rooms.append(room)
    db.flush()

    sections: list[Section] = []
    section_subjects: dict[str, list[str]] = {}
    for name, dept_code, semester, strength, codes in DEMO_SECTIONS:
        section = Section(
            name=name,
            department_id=depts[dept_code].id,
            semester=semester,
            strength=strength,
        )
        db.add(section)
        sections.append(section)
        section_subjects[name] = codes
    db.flush()

    # Balanced round-robin teacher assignment within each department.
    loads: dict[int, int] = {t.id: 0 for people in teachers.values() for t in people}
    cursor = {"CSE": 0, "ECE": 0}
    assignments = 0
    for section in sections:
        dept_code = "CSE" if section.name.startswith("CS") else "ECE"
        pool = teachers[dept_code]
        for subject_code in section_subjects[section.name]:
            subject = subjects[subject_code]
            # Pick the least-loaded teacher in the department, rotating on ties.
            ordered = sorted(
                pool,
                key=lambda t: (loads[t.id], (pool.index(t) - cursor[dept_code]) % len(pool)),
            )
            teacher = ordered[0]
            loads[teacher.id] += subject.periods_per_week
            cursor[dept_code] = (cursor[dept_code] + 1) % len(pool)
            db.add(
                TeachingAssignment(
                    subject_id=subject.id,
                    section_id=section.id,
                    teacher_id=teacher.id,
                )
            )
            assignments += 1
    db.flush()

    db.add(TimeConfig(id=1, days_per_week=5, periods_per_day=8, break_after_periods=[4]))
    if db.get(AppSetting, "soft_weights") is None:
        db.add(
            AppSetting(
                key="soft_weights",
                value={
                    "consecutive": 1.0,
                    "preference": 1.0,
                    "balance": 0.5,
                    "idle_gap": 0.5,
                    "same_subject_same_day": 1.0,
                },
            )
        )

    # Demo accounts (documented in README). Passwords come from env in production.
    if db.scalar(select_user_by_email(settings.demo_admin_email.lower())) is None:
        db.add(
            User(
                email=settings.demo_admin_email.lower(),
                name="System Admin",
                role="admin",
                password_hash=hash_password(settings.demo_admin_password),
            )
        )
    for email, name, role in (
        ("hod.cse@example.edu", "HOD CSE", "hod"),
        ("teacher.cse@example.edu", "Demo Teacher", "teacher"),
    ):
        if db.scalar(select_user_by_email(email)) is None:
            db.add(
                User(
                    email=email,
                    name=name,
                    role=role,
                    department_id=depts["CSE"].id,
                    password_hash=hash_password("demo12345"),
                )
            )

    db.commit()

    return {
        "ok": True,
        "departments": len(depts),
        "teachers": sum(len(v) for v in teachers.values()),
        "sections": len(sections),
        "subjects": len(subjects),
        "rooms": len(rooms),
        "assignments": assignments,
        "time_config": {
            "days_per_week": 5,
            "periods_per_day": 8,
            "break_after_periods": [4],
        },
        "next": "POST /api/v1/validate then POST /api/v1/timetables/generate",
    }


def select_user_by_email(email: str):
    from sqlalchemy import select

    return select(User).where(User.email == email)
