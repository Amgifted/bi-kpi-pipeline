-- bi-kpi-pipeline schema (SQLite)
-- Annotation / QA operations tasks moving through a fixed stage pipeline.
-- All timestamps are ISO-8601 text in UTC, e.g. '2025-01-06 09:00:00'.

PRAGMA foreign_keys = ON;

CREATE TABLE teams (
    team_id   INTEGER PRIMARY KEY,
    team_name TEXT NOT NULL UNIQUE
);

CREATE TABLE tasks (
    task_id      INTEGER PRIMARY KEY,
    team_id      INTEGER NOT NULL REFERENCES teams (team_id),
    task_type    TEXT NOT NULL CHECK (task_type IN (
                     'image_annotation',
                     'text_classification',
                     'audio_transcription'
                 )),
    status       TEXT NOT NULL CHECK (status IN (
                     'completed', 'in_progress', 'blocked'
                 )),
    created_at   TEXT NOT NULL,
    due_at       TEXT NOT NULL,
    completed_at TEXT,
    error_count  INTEGER NOT NULL DEFAULT 0 CHECK (error_count >= 0),
    rework_count INTEGER NOT NULL DEFAULT 0 CHECK (rework_count >= 0),
    CHECK (
        (status = 'completed' AND completed_at IS NOT NULL
             AND completed_at >= created_at)
        OR (status <> 'completed' AND completed_at IS NULL)
    ),
    CHECK (due_at > created_at)
);

-- One row per visit of a task to a stage. exited_at IS NULL means the task
-- is currently sitting in that stage (work in progress / blocked there).
CREATE TABLE task_events (
    event_id   INTEGER PRIMARY KEY,
    task_id    INTEGER NOT NULL REFERENCES tasks (task_id),
    stage      TEXT NOT NULL CHECK (stage IN (
                   'intake', 'annotation', 'review', 'qa', 'delivery'
               )),
    entered_at TEXT NOT NULL,
    exited_at  TEXT,
    CHECK (exited_at IS NULL OR exited_at >= entered_at),
    UNIQUE (task_id, stage)
);

CREATE INDEX idx_tasks_team_status ON tasks (team_id, status);
CREATE INDEX idx_tasks_completed_at ON tasks (completed_at);
CREATE INDEX idx_events_stage ON task_events (stage, exited_at);
CREATE INDEX idx_events_task ON task_events (task_id);
