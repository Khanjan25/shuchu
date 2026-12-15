# Shuchu data guide

The database is `%LOCALAPPDATA%\FocusTimer\focus_timer.db`. Timestamps are ISO-8601 UTC strings; sessions and check-ins also retain the local offset and timezone label observed when written. Stable integer IDs connect tables.

## Main tables

| Table | Purpose |
|---|---|
| `tracking_sessions` | Start/end and configuration for each deliberate timer run |
| `tasks` | Core and custom task categories, including their stable UI `color` |
| `task_segments` | Exact contiguous task periods within a session |
| `timer_checkpoints` | Each due prompt, whether it was submitted/deferred/timed out, and response latency |
| `check_ins` | Periodic observation windows, notes, focus 1–5, and difficulty 1–10 |
| `task_wrapups` | Optional note about one exact outgoing task segment |
| `pause_events` | Manual and sleep pauses, excluded from active countdowns |
| `lifecycle_events` | App, sleep/wake, shutdown, and unexpected-recovery events |
| `check_in_revisions` | Prior note/rating values retained after a History edit |
| `history_revisions` | JSON before/after snapshots for session, task-period, and check-in corrections |
| `settings` | Persisted app preferences as JSON values |
| `distractions` | Editable distraction categories; referenced by nullable `check_ins.distraction_id` |
| `jots` | Unlimited separate thoughts with capture UTC time and task name/color snapshot |

`settings.today_range` stores start hour and end hour or `present`. These are display filters only. Jots never reset a periodic check-in window. A pre-migration SQLite backup includes the WAL contents using SQLite's backup API.

Ratings are nullable. An absent rating means “not recorded,” never zero. Task wrap-ups may overlap periodic check-in windows by design because they answer different questions.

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

For local-calendar grouping with daylight-saving accuracy, parse UTC timestamps in Python and convert them with the intended local timezone before grouping.

## Stopwatch tasks and shop days

`tasks.timing_mode` is `timer` or `stopwatch`; task segments remain unchanged.
`shop_days` stores `opened_at`, `closed_at`, `plan`, `opening_focus`,
`expected_difficulty`, and a closure-time `summary_json` snapshot. Shop timestamps
do not alter local calendar-day attribution. The summary's best focus period is
inferred from rated check-in coverage; actual difficulty is an arithmetic mean
of non-null check-in difficulty ratings within the shop interval. Later history
edits do not rewrite a previously saved closure snapshot.

## Prediction and outcome

`session_reflections` has at most one record per `task_segments.id`, linked by
`segment_id`. A task stretch begins on Start or a task switch and ends on Stop,
switch, shop closure or app lifecycle exit. Repeating timer checkpoints do not
create extra stretches. Join `task_segments.session_id` to `tracking_sessions`
for the parent tracking session; task name/color come from `tasks`.

Prediction fields are `target` (up to 160 characters), `expected_discomfort`
(1–10), and `prediction_saved_at` (UTC, saved before the stretch ends and within
five minutes of its start). The original saved prediction cannot be overwritten.
Outcome fields are `actual_discomfort` (1–10), `target_finished` (nullable 0/1),
`feelings_json` (JSON array of selected labels), `other_feeling` (up to 40
characters), `interrupted` (nullable 0/1), `interruption` and `response` (each up
to 240 characters), and `outcome_saved_at` (UTC). Interruption details are stored
only when `interrupted=1`. These columns represent one significant interruption,
not a separate interruption table. Feeling labels: anxious, frustrated,
inadequate, ashamed, bored, overwhelmed, left behind, other.

All unanswered values are NULL, including empty text and unselected feelings.
A skipped prediction can have a saved outcome and vice versa. A fully skipped
check creates no row. Do not interpret missing values as zero, No, or no emotion.
Discomfort measures emotional discomfort (1 none / 5 moderate / 10 extreme),
independent of focus and difficulty. Existing notes remain only in their existing
tables; task-wrap-up notes refer to the same segment.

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

The difference stays NULL unless both ratings exist. A negative difference means
reported discomfort was lower than expected; it does not by itself establish why.
