-- Headline KPIs across all teams (single row).
SELECT
    COUNT(*)                                                    AS total_tasks,
    SUM(status = 'completed')                                   AS completed_tasks,
    SUM(status = 'in_progress')                                 AS in_progress_tasks,
    SUM(status = 'blocked')                                     AS blocked_tasks,
    ROUND(100.0 * SUM(status = 'completed') / COUNT(*), 1)      AS completion_rate_pct,
    ROUND(AVG(CASE WHEN status = 'completed'
                   THEN (julianday(completed_at) - julianday(created_at)) * 24
              END), 1)                                          AS avg_turnaround_hours,
    ROUND(100.0 * SUM(status = 'completed' AND completed_at <= due_at)
                / NULLIF(SUM(status = 'completed'), 0), 1)      AS on_time_rate_pct,
    SUM(CASE WHEN status = 'completed' THEN error_count ELSE 0 END)
                                                                AS total_errors,
    ROUND(1.0 * SUM(CASE WHEN status = 'completed' THEN error_count ELSE 0 END)
                / NULLIF(SUM(status = 'completed'), 0), 2)      AS errors_per_completed_task,
    SUM(CASE WHEN status = 'completed' THEN rework_count ELSE 0 END)
                                                                AS total_rework_cycles
FROM tasks;
