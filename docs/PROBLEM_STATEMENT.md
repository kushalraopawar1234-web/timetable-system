# Problem Statement

**Project:** Automated Timetable & Classroom Allocation System
**Team:** Kushal, Mithilesh, Manoj, Manjunath

## Short version (for the abstract)

Preparing a college timetable by hand is slow, error-prone, and cannot guarantee that a
teacher, a room, or a section is never double-booked. The problem is to assign every
required weekly teaching session — including multi-period laboratory blocks — to a valid
day, period, and room such that all institutional rules hold at once, while producing the
most convenient feasible schedule and explaining clearly when no feasible schedule exists.
The system must also re-plan quickly when a teacher is absent and let staff view and export
the result from any device.

---

## 1. Background

Every academic term, an institution must schedule the classes of all its sections across a
limited number of teachers, classrooms, laboratories, days, and periods. The input is a set
of departments, sections, subjects with weekly period requirements, teachers with workload
limits and availability, rooms with capacities and lab facilities, and a weekly time grid
with breaks. The output is a timetable: one room and one time slot for every required
teaching session.

This is a constraint-satisfaction and optimization problem. The number of possible
assignments grows combinatorially with sections, teachers, rooms, and periods, which makes
it impractical to solve by inspection and classifies the general problem as NP-hard.

## 2. Limitations of the current (manual) process

1. **Conflicts go unnoticed.** A teacher, room, or section can be assigned twice in the
   same period; the error is usually found only after the timetable is published.
2. **Institutional rules are applied inconsistently.** Laboratory sessions need
   consecutive periods in a lab room and must not cross a break; teachers have daily and
   weekly load caps and declared unavailable slots. These are hard to track in a spreadsheet.
3. **No notion of quality.** Even a clash-free timetable may leave teachers with unwanted
   gaps, unbalanced daily loads, or repeated subjects on the same day for a section.
4. **Re-planning is expensive.** A single teacher absence can require hours of manual
   reshuffling, and the revised timetable may silently introduce new clashes.
5. **No verification or audit trail.** There is no independent check that the published
   timetable actually satisfies the rules, and no record of why a change was made.
6. **Poor accessibility.** Printed or spreadsheet timetables are difficult to query by
   teacher, section, or room, and cannot be exported in consistent formats.

## 3. Formal problem statement

Given:

- a set of **sections** `S`, each with a student strength,
- a set of **teachers** `T`, each with a department, a maximum number of periods per day
  and per week, a set of unavailable `(day, period)` slots, and optional preferred slots,
- a set of **rooms** `R`, each with a capacity, a theory/lab type, and an optional owning
  department,
- a set of **subjects** with a weekly period requirement, a lab flag, and a lab block size,
- a set of **teaching assignments** linking a subject, a section, and a teacher,
- a weekly grid of `D` days and `P` periods with a set of break positions,

find an assignment of every required teaching session (single theory periods and
consecutive multi-period lab blocks) to a `(day, period, room)` slot such that **all hard
constraints hold simultaneously**:

1. a teacher is never scheduled in two places in the same slot;
2. a room is never scheduled for two sessions in the same slot;
3. a section is never scheduled for two sessions in the same slot;
4. every session is placed in a room of the required type with sufficient capacity;
5. every lab block occupies consecutive periods in a lab room and never crosses a break;
6. each teacher stays within their daily and weekly period limits;
7. no session is placed in a slot where the teacher is unavailable;
8. every subject receives exactly its required number of periods per week;
9. every slot lies inside the configured day/period grid.

Among all feasible assignments, **minimize** the weighted soft cost:

- consecutive periods taught by the same teacher,
- sessions placed outside a teacher's preferred slots,
- imbalance in daily load across sections and teachers,
- idle gaps between a section's first and last period in a day,
- the same subject appearing more than once on the same day for a section (labs excluded).

If no feasible assignment exists, the system must **not** persist or display an invalid
timetable; it must return the specific blocking reasons (for example, insufficient lab
rooms, demand exceeding available section slots, or over-constrained teacher availability)
so that the data can be corrected.

In addition, when a teacher is marked absent for a date range, the system must produce a
revised feasible timetable that replaces the affected sessions with valid substitutions,
minimizing disruption, and report any session it cannot resolve.

## 4. Objectives

1. Model the institution's academic data (departments, teachers, sections, subjects,
   rooms, assignments, time configuration, availability, preferences) in a single
   validated database.
2. Provide a solver that always returns a **zero-hard-violation** timetable for feasible
   input, and structured, actionable reasons for infeasible input.
3. Reduce the soft cost of the timetable through a post-generation optimization pass while
   keeping hard constraints locked.
4. Pre-validate the dataset before generation so that impossible requests fail fast
   instead of hanging.
5. Offer an interactive web interface to enter data, generate, inspect by section/teacher/
   room, optimize, and handle absences.
6. Support background generation so that long runs do not time out on a free hosting tier.
7. Export timetables to Excel and PDF for notice boards and office use.
8. Enforce role-based access (admin, HOD, teacher) when authentication is enabled.
9. Provide an automated deployment check covering health, generation, viewing, exports,
   background jobs, and absence handling.
10. Offer a reproducible benchmark comparing the backtracking solver with a genetic
    algorithm.

## 5. Scope

**In scope**

- one institution, one weekly grid per configuration;
- theory periods and multi-period lab blocks;
- hard constraints listed above and the five weighted soft criteria;
- absence-driven substitution with preview and apply;
- single-user and role-based access modes;
- Excel import, Excel/PDF export, and a seeded demo dataset;
- deployment as a single web service with a hosted PostgreSQL database.

**Out of scope**

- examination scheduling, invigilation, and student elective registration;
- multi-campus travel time between buildings;
- real-time collaborative editing and calendar integration;
- automatic creation of teaching assignments (they are entered or imported);
- long-term historical analytics.

## 6. Expected outcomes and success criteria

- The seeded institutional dataset generates a timetable with **0 hard violations**.
- Generation completes in seconds for the demo dataset, with a documented soft score.
- Pre-validation identifies infeasible data before the solver starts.
- The viewer shows no conflicts for any section, teacher, or room.
- A one-week teacher absence is re-planned with no unresolved sessions and no hard
  violations, and the change is recorded.
- Excel and PDF exports open correctly.
- The deployed system passes all automated checks and is usable from a phone.
- Every result is reproducible from the stored seed and configuration snapshot.

## 7. Why the problem matters

A verified, automatically generated timetable removes a recurring administrative burden,
prevents clashes that disrupt classes, applies workload and room rules consistently, makes
teacher preferences visible instead of accidental, and allows the institution to react to
absence within minutes rather than days. Because every result carries its input snapshot
and validation outcome, the schedule becomes auditable rather than a document nobody can
explain.
