# Shuchu · Observe and improve

A warm, local-first Windows focus timer. Its responsive WebView2 interface stays sharp at Windows display scaling, while the timer keeps repeating without waiting for a check-in and stores exact task/pause periods in analysis-friendly SQLite.

## Quick prediction and outcome check

Consistency matters more than completeness: the goal is a useful, optional check
at least once a day. Keep this intent in future redesigns.

Starting or switching to a task starts tracking immediately in either timer or
stopwatch mode. A small dismissible prediction asks for a short target and expected
emotional discomfort. Save or Skip immediately; it disappears after five minutes
from the task's start. Predictions save while that task stretch is running and
cannot be rewritten afterward. No answers are selected for you.

Switching tasks, stopping, or closing shop offers the outgoing task's wrap-up:
actual discomfort while working overall, target finished (Yes/No), multiple feeling
labels, and whether progress was interrupted. Selecting interruption reveals one
short obstacle and response. Finishing and interruption are independent. An
existing task note can be added from its disclosure, without duplicating it into
the prediction record. Escape/Skip dismisses any prompt; tracking never waits.
Jots retain priority. Pausing/resuming does not create another prediction, and
shutdown/exit does not delay closing for a questionnaire.

Before and after use the same discomfort scale: **1 no discomfort, 5 moderate,
10 extreme**. Discomfort is separate from task difficulty and focus. Unanswered
fields remain null. History shows a scrollable comparison for the selected day
and task, and exports include `session_reflections` joined by `segment_id`.

## Run from source

Use the interview environment required for this repository:

```powershell
& 'D:\ae_interview\.venv\Scripts\python.exe' .\run_focus_timer.py
```

The app stores its live data in `%LOCALAPPDATA%\FocusTimer\focus_timer.db`. Set `FOCUS_TIMER_HOME` to use an alternate data folder for development or testing.

## Everyday use

1. Open the dashboard with **↗**, choose a task, and enter any cycle length in hours, minutes, and seconds (minimum one second).
2. Use the square, resizable floating timer to switch tasks or tap dashboard/play-pause/stop. The dashboard keeps History, Settings, task management, and exports out of the way.
3. The next cycle begins automatically at every checkpoint, even while a check-in is open.
4. Write up to 250 words and select **Submit**, or choose **Write later**. Pressing Escape dismisses a focused prompt instantly, and missed periods roll into the next clearly labeled window.
5. Switch tasks at any time. The old segment ends immediately and an optional wrap-up appears.
6. Closing the mini timer hides it in the tray. Double-click the tray icon—or open the desktop shortcut again—to restore it. Closing the full dashboard quits the app and ends the active session.

Focus (1–5) and difficulty (1–10) appear only when the configured active-time cadence is due (90 minutes by default), and may still be left blank. Custom tasks can be created or edited with a chosen color theme; that color follows the task through the mini timer, dashboard, timeline, and exports.

## History, edits, and export

Today defaults to local midnight–Present. Its From/To controls are remembered as hours, not fixed dates; Present advances with the clock. All Today notes, ratings, charts, task reminders, and time totals use that same range. Notes and rating samples are included by the observation end time; active task periods are clipped to the range and pauses are excluded. Calendar timestamps in storage never move.

Effective time is the sum of active seconds covered by a focus rating, multiplied by focus/5. Unrated time is reported separately. This is a self-review estimate, not an objective productivity measurement. Overlapping edited observations never count the same active second twice.

Heatmaps have independent 1-month (30 days), 3-month (90 days), 1-year (365 days), and all-time ranges. Attendance percentages use every calendar day in the selected range, including today. Best-focus and hardest-day metrics use mean recorded ratings, with sample counts. A check-in spanning tasks is attributed to the task with most active time in its observation window.

Use the pencil on the mini timer to jot a thought of any length. A due check-in waits while a jot is open. Jots retain the timestamp and task snapshot from when the jot was opened; find them in the Jots tab. The Keep draft action retains text until this app instance exits. Distractions are optional for focus 1–4 and can be added or renamed in Settings.

History includes every timer session, even sessions with no notes. Select one local-calendar day, optionally filter by task, and see the full date in every session row. Each row keeps a dedicated task timeline, a readable Notes column, and every individual focus/difficulty sample. Internal checkpoint and wrap-up records do not become extra history rows. History then shows a range-selectable task-share chart and the existing twelve-week activity grids. Paused and sleep time are excluded from task totals.

The Today view puts the live timer beside a larger 24-hour task clock, followed by today's notes, summary statistics, and task-colored focus/difficulty charts. From History you can correct session bounds, task periods, check-in coverage, notes, and ratings, or add forgotten time. Every correction is retained in the audit tables.

Export writes normalized UTF-8 CSV files plus `focus_timer_export.jsonl`. See [ANALYSIS.md](ANALYSIS.md) for the schema and example queries.

## Tests

```powershell
& 'D:\ae_interview\.venv\Scripts\python.exe' -m unittest discover -v
```

The app core is standard-library Python; `pywebview` supplies the local WebView2 interface. Tests cover timer cadence, pauses, task-time analytics, task transitions, revisions, constraints, recovery, exports, Unicode note limits, and a 500-checkpoint accelerated soak.

## Privacy

There is no account, network service, telemetry, or automatic model call. The SQLite database and exports stay on this computer unless you move them.
# Display refinements

Today uses one rating timeline: solid circles/lines for focus (left scale 1–5),
and dashed lines/diamonds for difficulty (right scale 1–10). Task colors remain
the same. History adds a pooled Gaussian-weighted descriptive trend once there
are at least 12 paired ratings across four difficulty levels; it does not imply
causation. Heatmap dates run oldest to newest with padding at the beginning so
today is always the bottom-right cell (rows are not fixed weekdays).

The summary's Total time is rated effective time plus unrated time, not actual
active duration. The mini stop control is retained in code but hidden by the
`#miniStop` CSS rule. The main timer retains Stop and includes Jot.
# Shop, stopwatch tasks, and safe check-ins

Check-ins collapse after ten minutes of inactivity, never while an input is
focused. Typing saves a session-scoped draft; timeout/dismissal does not discard
it. Drafts survive popup transitions but not quitting the application.

In Settings, add or edit a custom task and select Timer or Stopwatch. The
Add Break stopwatch preset opens that editor prefilled. Stopwatch tasks count
active time upward without periodic checkpoints; pauses still exclude time.
Returning to a countdown task begins a full cycle, while task-switch wrap-ups
remain available. Both modes retain the same task-segment storage and analytics.

Open shop stores a plan, opening focus, expected difficulty, and timestamp.
Close shop ends active tracking and stores a summary over that open-to-close interval: average observed
difficulty and the highest focus-rated task span. These are self-report-based
estimates, not continuous focus measurements. Shop records do not redefine
calendar dates; opening shop does not start the timer. An unclosed shop stays open across app
restarts until explicitly closed. Records export as `shop_days` (schema v5).

History's Time by day chart uses inclusive calendar dates. Total is actual
tracked active time; rated effective time weights only rated coverage by focus/5.
Missing days remain empty, and no interpolated curve invents time.

Sleep pauses all tracking. Screen lock and session disconnect pause countdown
tasks, but stopwatch tasks keep counting. Any paused task requires manual Resume
after wake/unlock. Crash recovery ends coverage at the latest confirmed heartbeat
(saved about every five seconds), or a recorded pause/task boundary; it never
extends coverage to the next launch. Session rows retain wall-clock endpoints
but label active duration explicitly. Timestamp editors preserve milliseconds.

Opening Shuchu now shows the maximized Today dashboard; the mini timer remains
available from its icon button. The task named Break (case-insensitive) has a
separate Today total and is excluded from encouragement and heatmaps, not from
stored records or the actual-time task-share chart. Other stopwatch tasks still
count as work. Today focus points represent the midpoint of the rated period
(clipped to the visible range when necessary), with the original period and note
on hover. Colors identify the predominant task during that observation.

History's opening/work chart compares the first recorded shop opening on each
local calendar day with active work excluding Break. Blue is work duration on
the left axis; amber diamonds are opening times on the right. Task-colored bars
show the work breakdown. The dotted average includes zero-work calendar days
in the selected range; absent opening records are never invented. Shop history
is scrollable below heatmaps. No existing timestamps are changed by these views.

The floating timer's saved position is checked against the current monitor work
area when shown and whenever a popup collapses. Old off-screen positions from
another monitor or display scale are brought fully on-screen and saved again.
Switching views shows the destination before hiding the other window; a failed
compact restoration returns to the dashboard. Hidden/minimized window positions
are never saved as the user's preferred geometry.
