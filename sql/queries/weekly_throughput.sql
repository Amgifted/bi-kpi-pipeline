-- Weekly throughput: tasks created vs. completed per ISO week
-- (week labelled by its Monday, via the 'weekday 0'/'-6 days' idiom).
WITH weeks AS (
    SELECT date(created_at, 'weekday 0', '-6 days') AS week_start FROM tasks
    UNION
    SELECT date(completed_at, 'weekday 0', '-6 days') FROM tasks
    WHERE completed_at IS NOT NULL
)
SELECT
    w.week_start,
    (SELECT COUNT(*) FROM tasks
      WHERE date(created_at, 'weekday 0', '-6 days') = w.week_start)
                                                                AS tasks_created,
    (SELECT COUNT(*) FROM tasks
      WHERE completed_at IS NOT NULL
        AND date(completed_at, 'weekday 0', '-6 days') = w.week_start)
                                                                AS tasks_completed
FROM weeks AS w
ORDER BY w.week_start;
