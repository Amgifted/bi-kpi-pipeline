#!/usr/bin/env python3
"""Regenerate sql/seed.sql deterministically.

The committed sql/seed.sql is the canonical input to the pipeline; this
script exists so the synthetic data's provenance is auditable and the file
can be reproduced byte-for-byte:

    python3 scripts/generate_seed.py            # rewrites sql/seed.sql
    python3 scripts/generate_seed.py --check    # exit 1 if it would change

No randomness and no real data: every value comes from the fixed arithmetic
patterns below (task index -> team, type, timestamps, errors).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = ROOT / "sql" / "seed.sql"

TEAMS = [(1, "Aster"), (2, "Beacon"), (3, "Cobalt")]
# 10-task cycle -> Aster 18, Beacon 24, Cobalt 18 of the 60 tasks.
TEAM_CYCLE = [1, 1, 1, 2, 2, 2, 2, 3, 3, 3]
TASK_TYPES = ["image_annotation", "text_classification", "audio_transcription"]
STAGES = ["intake", "annotation", "review", "qa", "delivery"]

# Tasks 1-45 all completed; the most recent batch (46-60) is mixed, as a
# live queue would be at the snapshot date.
RECENT_STATUS = {
    46: "completed", 47: "in_progress", 48: "completed", 49: "blocked",
    50: "completed", 51: "in_progress", 52: "completed", 53: "in_progress",
    54: "blocked", 55: "completed", 56: "in_progress", 57: "completed",
    58: "in_progress", 59: "blocked", 60: "in_progress",
}
# Stage an unfinished task is currently sitting in.
CURRENT_STAGE = ["annotation", "review", "qa"]


def fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def stage_hours(task_id: int, task_type: str, team_id: int) -> list[int]:
    """Elapsed hours per stage, from fixed patterns (audio work is slower,
    Cobalt's QA loop is tighter, Beacon's review queue is longer)."""
    i = task_id
    type_extra = {"image_annotation": 4, "text_classification": 0,
                  "audio_transcription": 14}[task_type]
    return [
        2 + (i % 3),                                            # intake
        10 + ((i * 3) % 13) + type_extra,                       # annotation
        5 + ((i * 5) % 9) + (6 if team_id == 2 else 0),         # review
        3 + ((i * 4) % 6) - (1 if team_id == 3 else 0),         # qa
        1 + (i % 2),                                            # delivery
    ]


def build_rows() -> tuple[list[str], list[str]]:
    task_rows: list[str] = []
    event_rows: list[str] = []
    event_id = 0
    start = datetime(2025, 1, 6, 8, 0)  # a Monday

    for task_id in range(1, 61):
        team_id = TEAM_CYCLE[(task_id - 1) % len(TEAM_CYCLE)]
        task_type = TASK_TYPES[(task_id - 1) % len(TASK_TYPES)]
        status = RECENT_STATUS.get(task_id, "completed")
        # Four tasks created per day, two hours apart.
        created = start + timedelta(days=(task_id - 1) // 4,
                                    hours=((task_id - 1) % 4) * 2)
        due = created + timedelta(hours=48)  # uniform 48-hour SLA

        durations = stage_hours(task_id, task_type, team_id)
        if status == "completed":
            last_stage = len(STAGES) - 1
        else:
            last_stage = STAGES.index(CURRENT_STAGE[task_id % len(CURRENT_STAGE)])

        cursor = created
        for stage_idx in range(last_stage + 1):
            event_id += 1
            entered = cursor
            if status == "completed" or stage_idx < last_stage:
                exited = entered + timedelta(hours=durations[stage_idx])
                exited_sql = f"'{fmt(exited)}'"
                cursor = exited
            else:  # currently sitting in this stage
                exited_sql = "NULL"
            event_rows.append(
                f"({event_id}, {task_id}, '{STAGES[stage_idx]}', "
                f"'{fmt(entered)}', {exited_sql})"
            )

        if status == "completed":
            completed_sql = f"'{fmt(cursor)}'"
            # Errors found at QA; Cobalt runs cleaner, audio work is noisier.
            # 11-long pattern avoids lining up with the 10-task team cycle.
            errors = [0, 2, 1, 0, 3, 1, 4, 0, 2, 1, 3][task_id % 11]
            if team_id == 3:
                errors = max(0, errors - 1)
            if task_type == "audio_transcription":
                errors += 1
            rework = errors // 2
        else:
            completed_sql = "NULL"
            errors = 0
            rework = 0

        task_rows.append(
            f"({task_id}, {team_id}, '{task_type}', '{status}', "
            f"'{fmt(created)}', '{fmt(due)}', {completed_sql}, "
            f"{errors}, {rework})"
        )

    return task_rows, event_rows


def render() -> str:
    task_rows, event_rows = build_rows()
    lines = [
        "-- Synthetic seed data for bi-kpi-pipeline (60 operations tasks,",
        "-- 3 teams, Jan 2025). Generated deterministically by",
        "-- scripts/generate_seed.py; do not edit by hand. No real or",
        "-- employer data is used anywhere in this project.",
        "",
        "INSERT INTO teams (team_id, team_name) VALUES",
        ",\n".join(f"({tid}, '{name}')" for tid, name in TEAMS) + ";",
        "",
        "INSERT INTO tasks (task_id, team_id, task_type, status, created_at,",
        "                   due_at, completed_at, error_count, rework_count) VALUES",
        ",\n".join(task_rows) + ";",
        "",
        "INSERT INTO task_events (event_id, task_id, stage, entered_at, exited_at) VALUES",
        ",\n".join(event_rows) + ";",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="fail if sql/seed.sql differs from generated output")
    args = parser.parse_args(argv)

    content = render()
    if args.check:
        current = SEED_PATH.read_text(encoding="utf-8") if SEED_PATH.exists() else ""
        if current != content:
            print("sql/seed.sql is out of date; run scripts/generate_seed.py",
                  file=sys.stderr)
            return 1
        print("sql/seed.sql is up to date")
        return 0

    SEED_PATH.write_text(content, encoding="utf-8")
    print(f"wrote {SEED_PATH} ({len(content.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
