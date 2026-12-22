-- Throughput: task volume and completion by team.
SELECT
    t.team_name,
    COUNT(*)                                                    AS total_tasks,
    SUM(k.status = 'completed')                                 AS completed_tasks,
    SUM(k.status = 'in_progress')                               AS in_progress_tasks,
    SUM(k.status = 'blocked')                                   AS blocked_tasks,
    ROUND(100.0 * SUM(k.status = 'completed') / COUNT(*), 1)    AS completion_rate_pct
FROM teams AS t
JOIN tasks AS k ON k.team_id = t.team_id
GROUP BY t.team_id, t.team_name
ORDER BY completed_tasks DESC, t.team_name;
