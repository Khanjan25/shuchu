# Shuchu

Shuchu is a Windows app I built to understand where my time and focus go. It asks short questions while I work and keeps the answers on my computer.

![Today dashboard with the running timer and a 24-hour task clock](docs/screenshots/today.png)

*Dashboard screenshots use [generated demo data](tools/seed_demo_data.py).*

## Why I built it

I wanted to know when I break from work, what pulls me off track, which work gives me energy and which drains it. Tracking only works if you keep doing it and I knew I wouldn't keep up one more habit. So the app does the remembering. Every 30 minutes it asks what moved forward or what got in the way. Every 90 minutes it also asks how focused I was and how hard the work felt. When I switch tasks, it asks how the last one went. The timer keeps running while I answer and I can skip any question.

After a few weeks I can see what tends to pull me off track and plan around it. I use Shuchu every day.

## What it does

- **Tasks.** A fresh install starts with four placeholder tasks. Rename and recolor them in Settings or add your own.
- **Timer and stopwatch.** Timer tasks repeat on a cycle you set. Stopwatch tasks count up without check-ins.
- **Check-ins.** Write a short note and rate focus out of 5 and difficulty out of 10. If you skip one, the next check-in covers that time too.
- **Prediction and outcome.** Before a task, write a target and how uncomfortable you expect it to feel. Afterward, record how it went.
- **History.** Look back at sessions, daily hours and a heatmap for each task. You can correct past entries and the app keeps the original values.
- **Floating timer.** Switch tasks, pause or jot down a thought without opening the dashboard.
- **Local data.** Everything is in one SQLite file. There's no account or telemetry, and you can export to CSV and JSONL.

| Today | History |
|---|---|
| ![Session notes, summary stats and task share](docs/screenshots/today-insights.png) | ![Daily opening time, hours worked and time by day](docs/screenshots/history.png) |

The floating timer stays on top of whatever you're working on.

![The floating timer set to Job Apps in the bottom-right corner of the screen, over a job board](docs/screenshots/floating-timer.png)

## Engineering notes

- **Stack.** The timer, storage and analytics are in Python. The interface is HTML, CSS and JavaScript in WebView2, through [pywebview](https://pywebview.flowrl.com/).
- **Data.** Task periods, pauses and check-ins are separate rows with UTC timestamps. A rating you skip is stored as `NULL` and never as zero. [ANALYSIS.md](ANALYSIS.md) has the schema and example queries.
- **Migrations.** The app backs up the database before it changes the schema.
- **Timing.** The timer is separate from the interface and takes its clock as an argument, so a test can run a 30-minute cycle instantly.
- **Sleep, lock and crashes.** Sleep pauses all tracking and locking the screen pauses timer tasks. After a crash, the session ends at the last saved heartbeat.
- **Windows.** The app listens for sleep, lock and shutdown, runs from the tray and moves the floating timer back on screen if a monitor is gone.

## How I built it

I built Shuchu with Codex using test-driven development. I wrote the requirements, made the design calls and tested it every day. Codex wrote the code and the tests, and took screenshots of the running app to fix the UI. I used Git checkpoints so I could roll back a bad change. The first UI was rough, so I showed Codex a habit app I like and it built a new one from that.

Every bug I found got a fix and a test, so each one was a line drawn in the sand. There are 66 unit tests and 7 scripts that check the Windows UI. These are three of the bugs.

- **A task that ran overnight.** After a forced shutdown, History showed a task running into the next day. The app had used the next launch as the end of the task. I found it by comparing the timestamps with when I'd stopped working. Now the task ends at the last saved heartbeat.
- **Yesterday's work in Today.** Some Today numbers included the day before while other views used calendar days. Now every number, chart and note in Today uses the same time range.
- **A freeze on close.** Closing the dashboard while the timer was busy caused a deadlock between the UI thread and the timer controller. I had Codex change the shutdown order and add a test that closes a real window.

Tests and screenshots check one part at a time. Sometimes every part worked and the flow still broke when I used the app, so I'd have Codex fix the flow and add tests for similar cases.

## Run it

You need Windows 10 or 11, the Microsoft Edge WebView2 runtime and Python. I tested it on Python 3.13.

```powershell
git clone https://github.com/Khanjan25/shuchu.git
cd shuchu
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_focus_timer.py
```

Your data is saved in `%LOCALAPPDATA%\FocusTimer\focus_timer.db`. Set `FOCUS_TIMER_HOME` to use a different folder.

### Try it with demo data

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_data.py .demo-data
$env:FOCUS_TIMER_HOME = (Resolve-Path .demo-data).Path
.\.venv\Scripts\python.exe run_focus_timer.py
```

These commands retake the dashboard screenshots from the demo data.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tools\capture_screenshots.py .demo-data docs\screenshots
```

### Tests

```powershell
.\tools\run_tests.ps1
```

This runs the unit tests. The `tests/*_smoke.py` scripts open real windows, so run them one at a time, for example with `python -m tests.ui_smoke`.

The scripts in `tools/` use `$env:SHUCHU_PYTHON` if you set it, then `.venv`, then the `python` on your PATH.

### Build a Windows app

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\tools\build_windows.ps1
.\tools\install_windows.ps1
```

This builds the app with PyInstaller, installs it in `%LOCALAPPDATA%\Programs\FocusTimer` and adds a desktop shortcut.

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

- [docs/BEHAVIOR.md](docs/BEHAVIOR.md) has the exact rules for check-ins, predictions, history and the floating timer.
- [ANALYSIS.md](ANALYSIS.md) has the database tables and example SQL.

## License

[MIT](LICENSE)
