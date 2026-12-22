-- The same quality/turnaround view sliced by task type instead of team,
-- to separate "hard work" from "team performance".
SELECT
    task_type,
    COUNT(*)                                                    AS total_tasks,
    SUM(status = 'completed')                                   AS completed_tasks,
    ROUND(AVG(CASE WHEN status = 'completed'
                   THEN (julianday(completed_at) - julianday(created_at)) * 24
              END), 1)                                          AS avg_turnaround_hours,
    ROUND(1.0 * SUM(CASE WHEN status = 'completed' THEN error_count ELSE 0 END)
                / NULLIF(SUM(status = 'completed'), 0), 2)      AS errors_per_completed_task,
    ROUND(100.0 * SUM(status = 'completed' AND completed_at <= due_at)
                / NULLIF(SUM(status = 'completed'), 0), 1)      AS on_time_rate_pct
FROM tasks
GROUP BY task_type
ORDER BY avg_turnaround_hours DESC;
