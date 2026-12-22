-- Turnaround: elapsed hours from creation to completion (completed tasks
-- only), plus the share delivered on or before its due time.
SELECT
    t.team_name,
    SUM(k.status = 'completed')                                 AS completed_tasks,
    ROUND(AVG(CASE WHEN k.status = 'completed'
                   THEN (julianday(k.completed_at) - julianday(k.created_at)) * 24
              END), 1)                                          AS avg_turnaround_hours,
    ROUND(MIN(CASE WHEN k.status = 'completed'
                   THEN (julianday(k.completed_at) - julianday(k.created_at)) * 24
              END), 1)                                          AS min_turnaround_hours,
    ROUND(MAX(CASE WHEN k.status = 'completed'
                   THEN (julianday(k.completed_at) - julianday(k.created_at)) * 24
              END), 1)                                          AS max_turnaround_hours,
    ROUND(100.0 * SUM(k.status = 'completed' AND k.completed_at <= k.due_at)
                / NULLIF(SUM(k.status = 'completed'), 0), 1)    AS on_time_rate_pct
FROM teams AS t
JOIN tasks AS k ON k.team_id = t.team_id
GROUP BY t.team_id, t.team_name
ORDER BY avg_turnaround_hours, t.team_name;
