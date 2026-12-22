# bi-kpi-pipeline

A SQL-first business-intelligence pipeline for annotation / QA operations:
tasks move through **intake → annotation → review → QA → delivery** across
three teams, and this project turns that raw activity into the KPIs an
operations lead actually asks for — throughput, error rate, turnaround
time, on-time delivery, and where work is bottlenecking.

Everything is plain SQL plus Python's standard library. No dependencies,
no external services, and the dashboard is a single self-contained HTML
file (inline CSS, no JavaScript, no CDN).

> **Synthetic data only.** The 60 tasks in `sql/seed.sql` are generated
> deterministically by `scripts/generate_seed.py` from fixed arithmetic
> patterns. No real, employer, or confidential data is used anywhere, and
> the numbers below describe that synthetic dataset — not any real team.

## Quickstart

Requires Python 3.10+ (standard library only, including `sqlite3`).

```bash
# Build the database, run every KPI query, write CSV/JSON + dashboard
python3 pipeline.py --db output/kpi.db --out output

# Run the tests
python3 -m unittest discover -s tests -v
```

Then open `output/dashboard.html` in a browser. The `output/` directory is
gitignored — everything in it is a generated artifact.

### Example output

```text
$ python3 pipeline.py --db output/kpi.db --out output
Built output/kpi.db and wrote 7 query results to output/
  tasks: 60 total, 51 completed (85.0% completion)
  avg turnaround: 42.9 h, on-time: 66.7%, errors/completed task: 1.71
  slowest stage: annotation (21.6 h avg, 3 tasks waiting)
  dashboard: output/dashboard.html
```

Files written to `output/`: one CSV per query (`summary.csv`,
`throughput_by_team.csv`, `error_rate_by_team.csv`,
`turnaround_by_team.csv`, `bottlenecks_by_stage.csv`,
`weekly_throughput.csv`, `kpis_by_task_type.csv`), a combined
`kpis.json`, the SQLite database, and `dashboard.html`.

A snippet of the results (full tables are in the CSVs and dashboard):

**Throughput & turnaround by team**

| team_name | total | completed | completion % | avg turnaround (h) | on-time % |
|---|---:|---:|---:|---:|---:|
| Beacon | 24 | 21 | 87.5 | 47.2 | 42.9 |
| Aster | 18 | 16 | 88.9 | 41.1 | 75.0 |
| Cobalt | 18 | 14 | 77.8 | 38.4 | 92.9 |

**Stage bottlenecks (slowest first)**

| stage | visits | tasks currently here | avg stage hours | max stage hours |
|---|---:|---:|---:|---:|
| annotation | 60 | 3 | 21.6 | 36.0 |
| review | 57 | 2 | 11.7 | 19.0 |
| qa | 55 | 4 | 4.8 | 7.0 |
| intake | 60 | 0 | 3.0 | 4.0 |
| delivery | 51 | 0 | 1.5 | 2.0 |

Reading the synthetic data the way an ops lead would: annotation is the
dominant stage (~half of total turnaround), Beacon carries the most volume
but its longer review queue drags its on-time rate to 42.9%, and Cobalt is
fastest and cleanest (1.50 errors/completed task vs. Beacon's 1.81) but has
the most blocked work. Those patterns are planted in the generator so the
queries have something real to surface.

## Data model

```text
teams                          tasks                              task_events
┌──────────────┐               ┌──────────────────────┐           ┌──────────────────┐
│ team_id  PK  │◄── team_id ───│ task_id         PK   │◄─ task_id │ event_id    PK   │
│ team_name    │               │ task_type            │           │ stage            │
└──────────────┘               │ status               │           │ entered_at       │
                               │ created_at / due_at  │           │ exited_at (NULL  │
                               │ completed_at (NULL   │           │   = still there) │
                               │   unless completed)  │           └──────────────────┘
                               │ error_count          │
                               │ rework_count         │
                               └──────────────────────┘
```

| Table | Grain | Notes |
|---|---|---|
| `teams` | one row per team | Aster, Beacon, Cobalt in the seed data |
| `tasks` | one row per operations task | `task_type` ∈ image_annotation / text_classification / audio_transcription; `status` ∈ completed / in_progress / blocked; 48-hour SLA in `due_at` |
| `task_events` | one row per task × stage visit | `stage` ∈ intake / annotation / review / qa / delivery; `exited_at IS NULL` means the task is currently sitting in that stage |

Integrity is enforced in `sql/schema.sql` with `CHECK` constraints (valid
status/stage/type values, `completed_at` present exactly when
`status = 'completed'`, non-negative error/rework counts, stage exit not
before entry) and foreign keys.

## Metric definitions

All metrics are defined in SQL under `sql/queries/` — one file per KPI
view, so each definition can be read, reviewed, and reused on its own.

| Metric | Definition | Query |
|---|---|---|
| Completion rate | completed ÷ all tasks | `summary.sql`, `throughput_by_team.sql` |
| Throughput | tasks created vs. completed per ISO week (Monday-labelled) | `weekly_throughput.sql` |
| Turnaround time | elapsed hours `created_at → completed_at`, **completed tasks only**; avg/min/max | `turnaround_by_team.sql`, `kpis_by_task_type.sql` |
| On-time rate | completed on/before `due_at` ÷ completed tasks | `turnaround_by_team.sql` |
| Errors per completed task | Σ `error_count` ÷ completed tasks | `error_rate_by_team.sql` |
| % tasks with errors / reworked | completed tasks with count > 0 ÷ completed tasks | `error_rate_by_team.sql` |
| Stage bottleneck | avg elapsed hours per stage visit (`entered_at → exited_at`) plus tasks currently waiting (`exited_at IS NULL`) | `bottlenecks_by_stage.sql` |

Two denominator choices are deliberate and worth stating: quality and
turnaround metrics are measured **over completed tasks only** (errors are
found at QA, so an unfinished task has no final error count, and including
it would flatter the rate), and turnaround is **elapsed** time, not
business hours (see Limitations).

## How it works

```text
sql/schema.sql ─┐
                ├─► pipeline.py ─► output/kpi.db        (SQLite)
sql/seed.sql ───┘        │
sql/queries/*.sql ───────┴─► output/<query>.csv         (one per query)
                             output/kpis.json           (all results)
                             output/dashboard.html      (static, inline CSS)
```

`pipeline.py` rebuilds the database from scratch on every run, executes
each query file in `sql/queries/` (drop in a new `.sql` file and it is
exported automatically), and renders the dashboard from the same result
set — so the CSVs, JSON, and HTML can never disagree with each other.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The KPI tests run against a tiny four-task fixture whose expected values
are worked out by hand in the test comments (e.g. Aster turnaround
(48 + 24) / 2 = 36 h), so a wrong query can't hide behind a snapshot of
its own output. Further tests pin the seed data's headline numbers, check
that team rows add up to the summary, verify `sql/seed.sql` is
byte-for-byte reproducible from `scripts/generate_seed.py --check`, and
run the pipeline end to end asserting the CSV/JSON/HTML outputs and that
the dashboard references no external assets.

## Design decisions

- **SQL-first.** The metric logic lives in readable `.sql` files, not
  buried in Python. Python only orchestrates: build DB → run queries →
  write files. The same queries would port to Postgres with minor
  date-function changes (`julianday(...)` → `EXTRACT(EPOCH FROM ...)`).
- **SQLite + standard library only.** Zero install friction for a reviewer:
  clone, run one command, open the dashboard.
- **Deterministic synthetic data.** `sql/seed.sql` is committed as the
  canonical input; `scripts/generate_seed.py` regenerates it exactly
  (`--check` verifies), making the data's provenance auditable.
- **Generated artifacts are gitignored.** Database, CSVs, JSON, and HTML
  are rebuilt on demand rather than committed, so the repo never contains
  stale numbers.
- **Self-contained dashboard.** Inline CSS bar chart for stage bottlenecks,
  no JavaScript and no external requests — the file works offline and
  can be emailed as-is.

## Limitations

- Synthetic, small data (60 tasks, one month): enough to exercise the
  queries, not to draw operational conclusions.
- Turnaround and stage times are elapsed clock hours, including nights
  and weekends; a production version would use business-hour calendars.
- Averages only — SQLite has no built-in median/percentile, so tail
  latency (p90 turnaround) is not reported. Min/max are shown as a
  partial guard against outlier-driven averages.
- `UNIQUE (task_id, stage)` models one visit per stage; rework loops are
  counted in `rework_count` rather than as repeat stage events. Modelling
  rework as events would be the natural next step.
- No assignee-level data, so individual workload/quality analysis is out
  of scope by design.

## Repository layout

```text
pipeline.py                  CLI: build DB, run queries, write outputs
sql/schema.sql               tables, constraints, indexes
sql/seed.sql                 synthetic seed data (generated, committed)
sql/queries/*.sql            one file per KPI view (7 queries)
scripts/generate_seed.py     deterministic seed generator (--check mode)
tests/test_pipeline.py       hand-checkable KPI tests + end-to-end tests
.github/workflows/ci.yml     runs the test suite on push / PR
output/                      generated artifacts (gitignored)
```

## License

MIT — see [LICENSE](LICENSE).
