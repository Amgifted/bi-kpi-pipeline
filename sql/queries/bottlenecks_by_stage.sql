-- Bottlenecks: how long tasks spend in each stage, and how many are
-- currently waiting there (exited_at IS NULL). Slowest stage first.
SELECT
    stage,
    COUNT(*)                                                    AS stage_visits,
    SUM(exited_at IS NOT NULL)                                  AS completed_visits,
    SUM(exited_at IS NULL)                                      AS tasks_currently_here,
    ROUND(AVG(CASE WHEN exited_at IS NOT NULL
                   THEN (julianday(exited_at) - julianday(entered_at)) * 24
              END), 1)                                          AS avg_stage_hours,
    ROUND(MAX(CASE WHEN exited_at IS NOT NULL
                   THEN (julianday(exited_at) - julianday(entered_at)) * 24
              END), 1)                                          AS max_stage_hours
FROM task_events
GROUP BY stage
ORDER BY avg_stage_hours DESC;
