# Shuchu data guide

The database is `%LOCALAPPDATA%\FocusTimer\focus_timer.db`. Timestamps are ISO-8601 strings in UTC. Sessions and check-ins also keep the local offset and timezone from when they were written. Tables link to each other by integer IDs that don't change.

## Main tables

| Table | Purpose |
|---|---|
| `tracking_sessions` | Start/end and configuration for each deliberate timer run |
| `tasks` | Core and custom task categories, including their stable UI `color` |
| `task_segments` | Exact contiguous task periods within a session |
| `timer_checkpoints` | Each due prompt, whether it was submitted/deferred/timed out, and response latency |
| `check_ins` | Periodic observation windows, notes, focus from 1 to 5 and difficulty from 1 to 10 |
| `task_wrapups` | Optional note about one exact outgoing task segment |
| `pause_events` | Manual and sleep pauses, excluded from active countdowns |
| `lifecycle_events` | App, sleep/wake, shutdown, and unexpected-recovery events |
| `check_in_revisions` | Prior note/rating values retained after a History edit |
| `history_revisions` | JSON before/after snapshots for session, task-period, and check-in corrections |
| `settings` | Persisted app preferences as JSON values |
| `distractions` | Editable distraction categories. `check_ins.distraction_id` points here and can be null |
| `jots` | Unlimited separate thoughts with capture UTC time and task name/color snapshot |

`settings.today_range` stores the start hour and the end hour, or `present`. It only filters what Today shows. A jot never resets the check-in window. Before a migration the app saves a backup through SQLite's backup API, so the backup includes what's still in the WAL.

A missing rating means it wasn't recorded. It never means zero. A task wrap-up can cover the same time as a check-in because the two ask different questions.

## Example Python connection

```python
import os
import sqlite3
from pathlib import Path

db = Path(os.environ["LOCALAPPDATA"]) / "FocusTimer" / "focus_timer.db"
connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
connection.row_factory = sqlite3.Row
```

## Daily task totals

This counts whole task periods by the UTC day they started, including pauses. Subtract `pause_events` to match the app.

```sql
SELECT
  substr(s.started_at, 1, 10) AS utc_day,
  t.name AS task,
  round(sum((julianday(s.ended_at)-julianday(s.started_at))*24*60), 1) AS minutes
FROM task_segments s
JOIN tasks t ON t.id=s.task_id
WHERE s.ended_at IS NOT NULL
GROUP BY utc_day, t.id
ORDER BY utc_day, minutes DESC;
```

## Focus versus difficulty

```sql
SELECT
  difficulty_rating,
  count(*) AS samples,
  round(avg(focus_rating), 2) AS average_focus
FROM check_ins
WHERE focus_rating IS NOT NULL AND difficulty_rating IS NOT NULL
GROUP BY difficulty_rating
ORDER BY difficulty_rating;
```

## Weekly check-in patterns

```sql
SELECT
  strftime('%Y-W%W', window_start) AS utc_week,
  count(*) AS check_ins,
  round(avg(focus_rating), 2) AS average_focus,
  round(avg(difficulty_rating), 2) AS average_difficulty,
  sum(length(note)>0) AS notes_written
FROM check_ins
GROUP BY utc_week
ORDER BY utc_week;
```

## Hourly pattern

```sql
SELECT
  strftime('%H', window_end) AS utc_hour,
  count(*) AS samples,
  round(avg(focus_rating), 2) AS average_focus
FROM check_ins
WHERE focus_rating IS NOT NULL
GROUP BY utc_hour
ORDER BY utc_hour;
```

To group by local day or hour, convert the UTC timestamps to your timezone in Python first. That way daylight saving is handled correctly.

## Stopwatch tasks and shop days

`tasks.timing_mode` is `timer` or `stopwatch`. Both kinds store their time in `task_segments`.

`shop_days` stores `opened_at`, `closed_at`, `plan`, `opening_focus`, `expected_difficulty` and `summary_json`, which is a summary saved when you close shop. Shop times don't change which calendar day your work counts toward. The best focus period in the summary comes from rated check-ins, and the actual difficulty is the average of the difficulty ratings while shop was open. Editing history later doesn't change a saved summary.

## Prediction and outcome

`session_reflections` has at most one row for each row in `task_segments`, linked by `segment_id`. A segment starts when you start or switch to a task. It ends when you stop, switch, close shop or quit the app. The timer starting a new cycle doesn't create a new segment. Join `task_segments.session_id` to `tracking_sessions` for the session, and `tasks` for the name and color.

| Column | What it stores |
|---|---|
| `target` | What you plan to finish, up to 160 characters |
| `expected_discomfort` | 1 to 10 |
| `prediction_saved_at` | UTC time, within five minutes of the start and before the segment ends |
| `actual_discomfort` | 1 to 10 |
| `target_finished` | 0, 1 or null |
| `feelings_json` | JSON list of the feelings you picked |
| `other_feeling` | Up to 40 characters |
| `interrupted` | 0, 1 or null |
| `interruption`, `response` | Up to 240 characters each, stored only when `interrupted` is 1 |
| `outcome_saved_at` | UTC time |

The feelings to pick from are anxious, frustrated, inadequate, ashamed, bored, overwhelmed, left behind and other. Discomfort is emotional discomfort, where 1 is none, 5 is moderate and 10 is extreme. It's separate from focus and difficulty.

A saved prediction can't be changed. You can skip the prediction and still save an outcome, or the other way around. If you skip both, there's no row. Anything you leave blank is null, so don't read it as zero or as a no.

```sql
SELECT s.id AS segment_id, t.name, s.started_at, s.ended_at, r.target,
       r.expected_discomfort, r.actual_discomfort,
       r.actual_discomfort-r.expected_discomfort AS outcome_minus_prediction,
       r.target_finished, r.feelings_json, r.other_feeling,
       r.interrupted, r.interruption, r.response,
       r.prediction_saved_at, r.outcome_saved_at
FROM session_reflections r
JOIN task_segments s ON s.id=r.segment_id
JOIN tasks t ON t.id=s.task_id
ORDER BY s.started_at;
```

The difference is null unless both ratings exist. A negative number means the task felt less uncomfortable than you expected, but it doesn't say why.
