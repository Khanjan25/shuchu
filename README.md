# Shuchu

A local-first Windows focus timer that asks short questions while you work, so that over weeks you can see where your time and attention actually go.

![Today dashboard with the running timer and a 24-hour task clock](docs/screenshots/today.png)

*Screenshots use synthetic demo data from [`tools/seed_demo_data.py`](tools/seed_demo_data.py).*

## Why I built it

Shuchu is less a timer than a way to see my own work clearly. I wanted to know when I break from work, what pulls me off track, which work gives me energy and which drains it, and where time goes without my noticing. Tracking only works if you keep doing it, and I kept forgetting to. So Shuchu does the remembering. On a set rhythm, and whenever I switch tasks, it asks a few quick questions: how focused I was, how hard the work felt, and what was distracting me. The timer never waits for an answer, and every prompt can be skipped.

After a few weeks the answers show patterns: which tasks I show up for, when my focus drops, and what pulls me away. I use those to plan around distractions instead of guessing. I use Shuchu every day.

## What it does

- **Your own tasks.** A fresh install starts with four placeholder tasks, Task 1 to Task 4. Rename and recolor them in Settings, and add more.
- **Timer and stopwatch tasks.** Countdown tasks repeat automatically at each checkpoint. Stopwatch tasks count up with no prompts. Each task has its own color everywhere it appears.
- **Gentle check-ins.** A short note, plus focus (1–5) and difficulty (1–10) on a slower cadence. Escape dismisses any prompt. Missed periods roll into the next window.
- **Prediction vs. outcome.** When a task starts, you can predict a target and how uncomfortable it will feel. When it ends, you record what happened, so the gap becomes visible.
- **Today view.** The live timer, a 24-hour task clock, session notes, rated focus through the day, and task share.
- **History.** Every session with its task timeline and notes, a daily opening-time and hours chart, time by day, and per-task heatmaps. Past entries can be corrected, and every correction is kept in audit tables.
- **Floating timer.** A small, square, always-on-top window for switching tasks without opening the dashboard.
- **Your data stays yours.** One SQLite file on your machine. No account, network calls, or telemetry. Export to CSV and JSONL for your own analysis.

| Today's notes and summary | History: opening time and hours worked |
|---|---|
| ![Session notes, summary stats and task share](docs/screenshots/today-insights.png) | ![Daily opening time, hours worked and time by day](docs/screenshots/history.png) |

The floating timer stays on top of whatever you are working on, just above the taskbar. Here it is on a 1080p screen during a job application (the form is a made-up example):

![The floating timer set to Job Apps, in the bottom-right corner above the taskbar, over a sample job application form](docs/screenshots/floating-timer.png)

## Engineering notes

- **Python core, web UI.** Timer logic, storage and analytics are standard-library Python. The interface is HTML, CSS and JavaScript rendered in WebView2 through [pywebview](https://pywebview.flowrl.com/), which keeps it sharp at any Windows display scale.
- **Exact, analysis-friendly data.** Task periods, pauses, checkpoints and check-ins are stored as separate rows with UTC timestamps plus the local offset at the time. Unanswered ratings stay `NULL`, never zero. The schema is documented in [ANALYSIS.md](ANALYSIS.md) with example queries.
- **Safe upgrades.** Schema migrations run in place, and a backup is written with SQLite's backup API before any migration.
- **Testable timing.** Timer logic is separate from the interface and takes an injectable clock, so tests run a 30-minute cycle instantly. The live app measures elapsed time with a monotonic clock.
- **Honest time.** Sleep pauses tracking. Screen lock pauses countdown tasks. After a crash, coverage ends at the last saved heartbeat instead of stretching to the next launch.
- **Windows details.** Native hooks for sleep, wake, lock and shutdown. A tray icon and single-instance guard. Window positions are checked against the current monitor so the floating timer never opens off-screen.

## How I built it

I built Shuchu test-first with Codex. Codex wrote code and tests, debugged, and took its own screenshots of the running app to fix layout problems. I wrote the requirements, made the design calls, tested it daily, and used Git checkpoints so any change could be rolled back. The first interface was rough, so I showed Codex a habit-tracking app I liked as a reference, and the design improved from there.

One rule held throughout: every bug becomes a fix plus a test, a line in the sand so the same bug can't come back. The repository has 66 unit tests and 7 scripts that drive the real Windows UI. A few bugs I found by using it every day:

- **A task that ran overnight.** After a forced shutdown, History showed a task running into the next day, because recovery treated the next launch as the task's end. I caught it by comparing the timestamps with when I actually stopped. Recovery now ends at the last saved heartbeat.
- **Two definitions of "today."** Some Today metrics included yesterday's activity while other views used calendar days. Now one shared time range drives every Today number, chart and note.
- **A deadlock on close.** Closing the dashboard while the timer controller was busy locked the UI thread against the controller. The shutdown order was changed and a regression test drives the real close event.

The biggest lesson: tests and screenshots check parts, but the experience is the whole flow, and every part can pass while the flow breaks. When that happened, I had Codex fix the flow and add tests for similar cases.

## Run it

Requires Windows 10 or 11 with the Microsoft Edge WebView2 runtime (included with current Windows) and Python 3. Developed and tested on Python 3.13.

```powershell
git clone https://github.com/Khanjan25/shuchu.git
cd shuchu
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_focus_timer.py
```

Live data is stored in `%LOCALAPPDATA%\FocusTimer\focus_timer.db`. Set `FOCUS_TIMER_HOME` to use a different folder.

### Try it with demo data

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_data.py .demo-data
$env:FOCUS_TIMER_HOME = (Resolve-Path .demo-data).Path
.\.venv\Scripts\python.exe run_focus_timer.py
```

The generator writes about four months of made-up sessions, notes and ratings. To regenerate the README screenshots from that data:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tools\capture_screenshots.py .demo-data docs\screenshots
```

### Tests

```powershell
.\tools\run_tests.ps1
```

The unit tests cover timer cadence, pauses, task analytics, prediction records, history edits and their audit trail, migrations, crash recovery, exports, Unicode note limits, and a 500-checkpoint accelerated soak. The `tests/*_smoke.py` scripts open real WebView2 windows and check layout and startup behavior; run them one at a time with `python -m tests.ui_smoke` and similar.

The PowerShell scripts in `tools/` use `$env:SHUCHU_PYTHON` if it is set, then `.venv`, then `python` on your PATH.

### Build a Windows app

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\tools\build_windows.ps1
.\tools\install_windows.ps1
```

This builds `dist\Focus Timer\Focus Timer.exe` with PyInstaller, copies it to `%LOCALAPPDATA%\Programs\FocusTimer`, and adds a desktop shortcut.

## Project layout

```
focus_timer/
  app.py         window controller and the JavaScript API
  timer.py       countdown and stopwatch engine
  database.py    SQLite schema, migrations, history edits
  insights.py    daily totals, shop summaries, rating samples
  prediction.py  prediction and outcome records
  exporter.py    CSV and JSONL export
  windows.py     Win32 hooks: power, lock, tray, window geometry
  ui/            dashboard and floating-timer HTML, CSS, JavaScript
tests/           unit tests and WebView2 UI smoke scripts
tools/           build, install, test, demo-data and screenshot scripts
docs/            screenshots and detailed behavior notes
```

## More detail

- [docs/BEHAVIOR.md](docs/BEHAVIOR.md): exact rules for check-ins, predictions, the shop day, history ranges and window recovery.
- [ANALYSIS.md](ANALYSIS.md): database tables and example SQL.

## License

[MIT](LICENSE)
