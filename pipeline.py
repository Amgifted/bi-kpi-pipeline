#!/usr/bin/env python3
"""SQL-first BI KPI pipeline for annotation / QA operations.

Builds a SQLite database from sql/schema.sql + sql/seed.sql, runs every
query in sql/queries/*.sql, and writes to the output directory:

    <query_name>.csv   one CSV per query
    kpis.json          all query results in one JSON document
    dashboard.html     self-contained static dashboard (inline CSS,
                       no external assets, no JavaScript)

Usage (from the repository root):

    python3 pipeline.py --db output/kpi.db --out output

Standard library only; Python 3.10+.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCHEMA_PATH = ROOT / "sql" / "schema.sql"
SEED_PATH = ROOT / "sql" / "seed.sql"
QUERIES_DIR = ROOT / "sql" / "queries"

# Display order and titles for the dashboard; any extra query file found in
# sql/queries/ is still exported and appended after these.
QUERY_TITLES = {
    "summary": "Headline KPIs",
    "throughput_by_team": "Throughput by team",
    "error_rate_by_team": "Error rate & rework by team",
    "turnaround_by_team": "Turnaround time by team",
    "bottlenecks_by_stage": "Stage bottlenecks",
    "weekly_throughput": "Weekly throughput",
    "kpis_by_task_type": "KPIs by task type",
}


def build_database(db_path: Path) -> sqlite3.Connection:
    """Create a fresh database from the schema and seed SQL files."""
    if db_path != Path(":memory:"):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if db_path.exists():
            db_path.unlink()  # rebuild from scratch: output is reproducible
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.executescript(SEED_PATH.read_text(encoding="utf-8"))
    conn.commit()
    return conn


def load_queries(queries_dir: Path = QUERIES_DIR) -> dict[str, str]:
    """Read query files, ordered by QUERY_TITLES then alphabetically."""
    files = {p.stem: p for p in queries_dir.glob("*.sql")}
    ordered = [name for name in QUERY_TITLES if name in files]
    ordered += sorted(name for name in files if name not in QUERY_TITLES)
    return {name: files[name].read_text(encoding="utf-8") for name in ordered}


def run_queries(conn: sqlite3.Connection,
                queries: dict[str, str]) -> dict[str, list[dict]]:
    return {
        name: [dict(row) for row in conn.execute(sql).fetchall()]
        for name, sql in queries.items()
    }


def write_csvs(results: dict[str, list[dict]], out_dir: Path) -> list[Path]:
    written = []
    for name, rows in results.items():
        path = out_dir / f"{name}.csv"
        fieldnames = list(rows[0]) if rows else []
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        written.append(path)
    return written


def write_json(results: dict[str, list[dict]], out_dir: Path) -> Path:
    path = out_dir / "kpis.json"
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return path


def _fmt(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _table(rows: list[dict]) -> str:
    if not rows:
        return "<p>No rows.</p>"
    head = "".join(f"<th>{html.escape(col)}</th>" for col in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(_fmt(v))}</td>"
                         for v in row.values()) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _stage_bars(rows: list[dict]) -> str:
    """Inline-CSS bar chart of average stage hours (no JS, no images)."""
    values = [r["avg_stage_hours"] or 0 for r in rows]
    peak = max(values) if values else 0
    bars = []
    for row in rows:
        width = round(100 * (row["avg_stage_hours"] or 0) / peak) if peak else 0
        bars.append(
            '<div class="bar-row">'
            f'<span class="bar-label">{html.escape(str(row["stage"]))}</span>'
            f'<span class="bar" style="width:{width}%"></span>'
            f'<span class="bar-value">{_fmt(row["avg_stage_hours"])} h avg, '
            f'{_fmt(row["tasks_currently_here"])} waiting</span></div>'
        )
    return "\n".join(bars)


def render_dashboard(results: dict[str, list[dict]]) -> str:
    summary = results.get("summary", [{}])[0]
    cards = [
        ("Total tasks", summary.get("total_tasks")),
        ("Completed", summary.get("completed_tasks")),
        ("Completion rate", f"{_fmt(summary.get('completion_rate_pct'))}%"),
        ("Avg turnaround", f"{_fmt(summary.get('avg_turnaround_hours'))} h"),
        ("On-time rate", f"{_fmt(summary.get('on_time_rate_pct'))}%"),
        ("Errors / completed task",
         _fmt(summary.get("errors_per_completed_task"))),
        ("In progress", summary.get("in_progress_tasks")),
        ("Blocked", summary.get("blocked_tasks")),
    ]
    card_html = "\n".join(
        f'<div class="card"><div class="card-value">{html.escape(_fmt(v))}</div>'
        f'<div class="card-label">{html.escape(label)}</div></div>'
        for label, v in cards
    )

    sections = []
    for name, rows in results.items():
        title = QUERY_TITLES.get(name, name.replace("_", " ").title())
        extra = ""
        if name == "bottlenecks_by_stage":
            extra = f'<div class="bars">{_stage_bars(rows)}</div>'
        sections.append(
            f"<section><h2>{html.escape(title)}</h2>{extra}{_table(rows)}"
            f'<p class="src">Source: sql/queries/{html.escape(name)}.sql '
            f"· data: {html.escape(name)}.csv</p></section>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Operations KPI Dashboard</title>
<style>
  body {{ font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
         margin: 2rem auto; max-width: 960px; padding: 0 1rem;
         color: #1a1a2e; background: #f7f7fa; }}
  h1 {{ font-size: 1.6rem; margin-bottom: .25rem; }}
  .sub {{ color: #555; margin-top: 0; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
            gap: .75rem; margin: 1.25rem 0; }}
  .card {{ background: #fff; border: 1px solid #e2e2ea; border-radius: 8px;
           padding: .9rem; text-align: center; }}
  .card-value {{ font-size: 1.5rem; font-weight: 700; }}
  .card-label {{ color: #555; font-size: .8rem; margin-top: .2rem; }}
  section {{ background: #fff; border: 1px solid #e2e2ea; border-radius: 8px;
             padding: 1rem 1.25rem; margin: 1rem 0; overflow-x: auto; }}
  h2 {{ font-size: 1.1rem; margin-top: 0; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .9rem; }}
  th, td {{ border-bottom: 1px solid #ececf2; padding: .45rem .6rem;
            text-align: right; white-space: nowrap; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ color: #444; font-weight: 600; }}
  .src {{ color: #888; font-size: .78rem; margin-bottom: 0; }}
  .bars {{ margin-bottom: 1rem; }}
  .bar-row {{ display: flex; align-items: center; gap: .6rem; margin: .35rem 0;
              font-size: .88rem; }}
  .bar-label {{ width: 6.5rem; text-align: right; font-weight: 600; }}
  .bar {{ display: inline-block; height: 1rem; min-width: 2px;
          background: #4f6df5; border-radius: 3px; }}
  .bar-value {{ color: #555; }}
  footer {{ color: #888; font-size: .8rem; margin: 1.5rem 0; }}
</style>
</head>
<body>
<h1>Operations KPI Dashboard</h1>
<p class="sub">Annotation / QA pipeline &mdash; synthetic data, generated by
<code>pipeline.py</code> from the SQL queries in <code>sql/queries/</code>.</p>
<div class="cards">
{card_html}
</div>
{chr(10).join(sections)}
<footer>Metric definitions are documented in README.md. This file is a
generated artifact and is not committed to the repository.</footer>
</body>
</html>
"""


def run(db_path: Path, out_dir: Path) -> dict[str, list[dict]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = build_database(db_path)
    try:
        results = run_queries(conn, load_queries())
    finally:
        conn.close()
    write_csvs(results, out_dir)
    write_json(results, out_dir)
    (out_dir / "dashboard.html").write_text(
        render_dashboard(results), encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("output/kpi.db"),
                        help="SQLite database to build (default: output/kpi.db)")
    parser.add_argument("--out", type=Path, default=Path("output"),
                        help="output directory (default: output)")
    args = parser.parse_args(argv)

    results = run(args.db, args.out)

    summary = results["summary"][0]
    print(f"Built {args.db} and wrote {len(results)} query results to {args.out}/")
    print(f"  tasks: {summary['total_tasks']} total, "
          f"{summary['completed_tasks']} completed "
          f"({summary['completion_rate_pct']}% completion)")
    print(f"  avg turnaround: {summary['avg_turnaround_hours']} h, "
          f"on-time: {summary['on_time_rate_pct']}%, "
          f"errors/completed task: {summary['errors_per_completed_task']}")
    bottleneck = results["bottlenecks_by_stage"][0]
    print(f"  slowest stage: {bottleneck['stage']} "
          f"({bottleneck['avg_stage_hours']} h avg, "
          f"{bottleneck['tasks_currently_here']} tasks waiting)")
    print(f"  dashboard: {args.out}/dashboard.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
