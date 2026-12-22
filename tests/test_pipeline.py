"""Tests for the KPI queries and the end-to-end pipeline.

The core KPI tests run against a tiny four-task fixture whose expected
values are worked out by hand in the comments, so a wrong query cannot
hide behind a snapshot of its own output. A second group pins the
synthetic seed data's headline numbers, and a third checks the files
the pipeline writes.
"""

import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pipeline  # noqa: E402


def fixture_conn() -> sqlite3.Connection:
    """Four tasks, two teams. Hand-checkable expectations:

    Task 1  Aster   completed   Jan 1 09:00 -> Jan 3 09:00 (48 h, on time:
                                due Jan 3 09:00), 2 errors, 1 rework
    Task 2  Aster   completed   Jan 1 09:00 -> Jan 2 09:00 (24 h, on time),
                                0 errors, 0 rework
    Task 3  Beacon  completed   Jan 1 09:00 -> Jan 4 09:00 (72 h, late:
                                due Jan 3 09:00), 3 errors, 2 rework
    Task 4  Beacon  in_progress created Jan 2, not completed

    Stage events: intake took 2 h (task 1), 4 h (task 2), 6 h (task 3);
    annotation took 10 h (task 1), 6 h (task 2) and task 4 is still in
    annotation (exited_at NULL).
    """
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    conn.executescript(
        """
        INSERT INTO teams VALUES (1, 'Aster'), (2, 'Beacon');
        INSERT INTO tasks VALUES
          (1, 1, 'image_annotation',    'completed',
           '2025-01-01 09:00:00', '2025-01-03 09:00:00',
           '2025-01-03 09:00:00', 2, 1),
          (2, 1, 'text_classification', 'completed',
           '2025-01-01 09:00:00', '2025-01-03 09:00:00',
           '2025-01-02 09:00:00', 0, 0),
          (3, 2, 'audio_transcription', 'completed',
           '2025-01-01 09:00:00', '2025-01-03 09:00:00',
           '2025-01-04 09:00:00', 3, 2),
          (4, 2, 'image_annotation',    'in_progress',
           '2025-01-02 09:00:00', '2025-01-04 09:00:00', NULL, 0, 0);
        INSERT INTO task_events VALUES
          (1, 1, 'intake',     '2025-01-01 09:00:00', '2025-01-01 11:00:00'),
          (2, 1, 'annotation', '2025-01-01 11:00:00', '2025-01-01 21:00:00'),
          (3, 2, 'intake',     '2025-01-01 09:00:00', '2025-01-01 13:00:00'),
          (4, 2, 'annotation', '2025-01-01 13:00:00', '2025-01-01 19:00:00'),
          (5, 3, 'intake',     '2025-01-01 09:00:00', '2025-01-01 15:00:00'),
          (6, 4, 'annotation', '2025-01-02 09:00:00', NULL);
        """
    )
    return conn


def run_fixture() -> dict:
    conn = fixture_conn()
    try:
        return pipeline.run_queries(conn, pipeline.load_queries())
    finally:
        conn.close()


class HandCheckableKpiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = run_fixture()

    def test_summary(self):
        # 3 of 4 completed; turnaround (48+24+72)/3 = 48 h; 2 of 3 on
        # time; 5 errors / 3 completed = 1.67; rework 1+0+2 = 3.
        self.assertEqual(self.results["summary"], [{
            "total_tasks": 4,
            "completed_tasks": 3,
            "in_progress_tasks": 1,
            "blocked_tasks": 0,
            "completion_rate_pct": 75.0,
            "avg_turnaround_hours": 48.0,
            "on_time_rate_pct": 66.7,
            "total_errors": 5,
            "errors_per_completed_task": 1.67,
            "total_rework_cycles": 3,
        }])

    def test_throughput_by_team(self):
        rows = {r["team_name"]: r for r in self.results["throughput_by_team"]}
        self.assertEqual(rows["Aster"]["completed_tasks"], 2)
        self.assertEqual(rows["Aster"]["completion_rate_pct"], 100.0)
        self.assertEqual(rows["Beacon"]["completed_tasks"], 1)
        self.assertEqual(rows["Beacon"]["in_progress_tasks"], 1)
        self.assertEqual(rows["Beacon"]["completion_rate_pct"], 50.0)

    def test_error_rate_by_team(self):
        rows = {r["team_name"]: r for r in self.results["error_rate_by_team"]}
        # Aster: (2+0)/2 = 1.0 errors per completed task, 1 of 2 with errors.
        self.assertEqual(rows["Aster"]["errors_per_completed_task"], 1.0)
        self.assertEqual(rows["Aster"]["pct_tasks_with_errors"], 50.0)
        self.assertEqual(rows["Aster"]["pct_tasks_reworked"], 50.0)
        # Beacon: 3/1 = 3.0, its only completed task had errors and rework.
        # The in-progress task must not dilute the denominator.
        self.assertEqual(rows["Beacon"]["errors_per_completed_task"], 3.0)
        self.assertEqual(rows["Beacon"]["pct_tasks_with_errors"], 100.0)
        self.assertEqual(rows["Beacon"]["total_rework_cycles"], 2)

    def test_turnaround_by_team(self):
        rows = {r["team_name"]: r for r in self.results["turnaround_by_team"]}
        # Aster (48+24)/2 = 36 h, both on time; Beacon 72 h, late.
        self.assertEqual(rows["Aster"]["avg_turnaround_hours"], 36.0)
        self.assertEqual(rows["Aster"]["min_turnaround_hours"], 24.0)
        self.assertEqual(rows["Aster"]["max_turnaround_hours"], 48.0)
        self.assertEqual(rows["Aster"]["on_time_rate_pct"], 100.0)
        self.assertEqual(rows["Beacon"]["avg_turnaround_hours"], 72.0)
        self.assertEqual(rows["Beacon"]["on_time_rate_pct"], 0.0)

    def test_bottlenecks_by_stage(self):
        rows = self.results["bottlenecks_by_stage"]
        # Slowest first: annotation (10+6)/2 = 8 h, then intake
        # (2+4+6)/3 = 4 h. Task 4 is still waiting in annotation.
        self.assertEqual([r["stage"] for r in rows], ["annotation", "intake"])
        self.assertEqual(rows[0]["avg_stage_hours"], 8.0)
        self.assertEqual(rows[0]["tasks_currently_here"], 1)
        self.assertEqual(rows[0]["completed_visits"], 2)
        self.assertEqual(rows[1]["avg_stage_hours"], 4.0)
        self.assertEqual(rows[1]["max_stage_hours"], 6.0)
        self.assertEqual(rows[1]["tasks_currently_here"], 0)


class SeedDataTests(unittest.TestCase):
    """Pin the synthetic seed's headline numbers (60 tasks, Jan 2025)."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            conn = pipeline.build_database(Path(tmp) / "kpi.db")
            try:
                cls.results = pipeline.run_queries(conn, pipeline.load_queries())
            finally:
                conn.close()

    def test_summary_matches_seed(self):
        self.assertEqual(self.results["summary"], [{
            "total_tasks": 60,
            "completed_tasks": 51,
            "in_progress_tasks": 6,
            "blocked_tasks": 3,
            "completion_rate_pct": 85.0,
            "avg_turnaround_hours": 42.9,
            "on_time_rate_pct": 66.7,
            "total_errors": 87,
            "errors_per_completed_task": 1.71,
            "total_rework_cycles": 31,
        }])

    def test_team_rows_add_up_to_summary(self):
        summary = self.results["summary"][0]
        throughput = self.results["throughput_by_team"]
        self.assertEqual(sum(r["total_tasks"] for r in throughput),
                         summary["total_tasks"])
        self.assertEqual(sum(r["completed_tasks"] for r in throughput),
                         summary["completed_tasks"])
        errors = self.results["error_rate_by_team"]
        self.assertEqual(sum(r["total_errors"] for r in errors),
                         summary["total_errors"])

    def test_annotation_is_the_bottleneck(self):
        slowest = self.results["bottlenecks_by_stage"][0]
        self.assertEqual(slowest["stage"], "annotation")
        self.assertEqual(slowest["avg_stage_hours"], 21.6)
        # Every unfinished task is waiting in exactly one stage.
        waiting = sum(r["tasks_currently_here"]
                      for r in self.results["bottlenecks_by_stage"])
        self.assertEqual(waiting, 9)  # 6 in progress + 3 blocked

    def test_seed_sql_is_reproducible(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "generate_seed.py"),
             "--check"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class EndToEndTests(unittest.TestCase):
    def test_pipeline_writes_csv_json_and_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "output"
            results = pipeline.run(Path(tmp) / "kpi.db", out)

            for name in results:
                self.assertTrue((out / f"{name}.csv").exists(), name)
            self.assertTrue((out / "kpis.json").exists())
            self.assertTrue((out / "dashboard.html").exists())

            with (out / "summary.csv").open(newline="") as fh:
                summary_csv = list(csv.DictReader(fh))
            self.assertEqual(summary_csv[0]["total_tasks"], "60")
            self.assertEqual(summary_csv[0]["completed_tasks"], "51")

            kpis = json.loads((out / "kpis.json").read_text(encoding="utf-8"))
            self.assertEqual(kpis["summary"][0]["total_errors"], 87)
            self.assertEqual(set(kpis), set(results))

            dashboard = (out / "dashboard.html").read_text(encoding="utf-8")
            self.assertIn("Operations KPI Dashboard", dashboard)
            self.assertIn("annotation", dashboard)
            # Self-contained: no external assets of any kind.
            for marker in ("http://", "https://", "<script", "<link", "src="):
                self.assertNotIn(marker, dashboard)


if __name__ == "__main__":
    unittest.main()
