# Focus Timer

A warm, local-first Windows focus timer. Its responsive WebView2 interface stays sharp at Windows display scaling, while the timer keeps repeating without waiting for a check-in and stores exact task/pause periods in analysis-friendly SQLite.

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
6. Closing the mini timer hides it in the tray. Double-click the tray icon—or open the desktop shortcut again—to restore it.

Focus (1–5) and difficulty (1–10) appear only when the configured active-time cadence is due (90 minutes by default), and may still be left blank. Custom tasks can be created or edited with a chosen color theme; that color follows the task through the mini timer, dashboard, timeline, and exports.

## History, edits, and export

History includes every timer session, even sessions with no notes. It shows one row per session with a dedicated task timeline and a separate, readable Notes column; internal checkpoint and wrap-up records do not become extra history rows. A 24-hour clock shows when today's task periods occurred. Range controls summarize active task time for 24 hours, 1 week, 1 month, 3 months, or all time. Each task also has a twelve-week activity grid: untouched days stay blank, color intensity reflects time, and hover text reports the exact duration. Paused and sleep time are excluded from task totals.

Periodic note text and ratings are editable; factual time boundaries remain immutable and every edit creates a revision record.

Export writes normalized UTF-8 CSV files plus `focus_timer_export.jsonl`. See [ANALYSIS.md](ANALYSIS.md) for the schema and example queries.

## Tests

```powershell
& 'D:\ae_interview\.venv\Scripts\python.exe' -m unittest discover -v
```

The app core is standard-library Python; `pywebview` supplies the local WebView2 interface. Tests cover timer cadence, pauses, task-time analytics, task transitions, revisions, constraints, recovery, exports, Unicode note limits, and a 500-checkpoint accelerated soak.

## Privacy

There is no account, network service, telemetry, or automatic model call. The SQLite database and exports stay on this computer unless you move them.
