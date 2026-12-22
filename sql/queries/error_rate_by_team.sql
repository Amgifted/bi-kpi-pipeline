-- Quality: errors and rework, measured over completed tasks only
-- (errors are found at QA, so unfinished tasks have no final count yet).
SELECT
    t.team_name,
    SUM(k.status = 'completed')                                 AS completed_tasks,
    SUM(CASE WHEN k.status = 'completed' THEN k.error_count ELSE 0 END)
                                                                AS total_errors,
    ROUND(1.0 * SUM(CASE WHEN k.status = 'completed' THEN k.error_count ELSE 0 END)
                / NULLIF(SUM(k.status = 'completed'), 0), 2)    AS errors_per_completed_task,
    ROUND(100.0 * SUM(k.status = 'completed' AND k.error_count > 0)
                / NULLIF(SUM(k.status = 'completed'), 0), 1)    AS pct_tasks_with_errors,
    SUM(CASE WHEN k.status = 'completed' THEN k.rework_count ELSE 0 END)
                                                                AS total_rework_cycles,
    ROUND(100.0 * SUM(k.status = 'completed' AND k.rework_count > 0)
                / NULLIF(SUM(k.status = 'completed'), 0), 1)    AS pct_tasks_reworked
FROM teams AS t
JOIN tasks AS k ON k.team_id = t.team_id
GROUP BY t.team_id, t.team_name
ORDER BY errors_per_completed_task DESC, t.team_name;
