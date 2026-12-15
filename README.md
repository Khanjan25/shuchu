# Shuchu

Shuchu is a Windows app that shows me where my time and focus go. I built it because I wanted to know what pulls me off track, which work gives me energy and which drains it. Tasks I expected to be hard usually went better than I thought, so I stopped putting them off.

![Today dashboard with the running timer and a 24-hour task clock](docs/screenshots/today.png)

- I built it for myself with Codex and use it every time I work.
- It has 68 unit tests and 7 UI scripts. Six of the scripts open real windows.
- The timer takes its clock as an argument, so a test runs a 30-minute cycle instantly.
- After a crash or a forced shutdown, the session ends at the last saved heartbeat, so hours the computer was off don't count.
- Everything stays on your computer in a SQLite file. There's no account or telemetry.

## Where it started and where it is now

The first version had a timer, a task list and a history table. It came before the first commit here. The design was rough. I showed Codex a habit app I like and kept reworking the design until I looked forward to opening it every day.

| First version | Now |
|---|---|
| <img src="docs/screenshots/first-today.png" width="400" alt="The first Today page with a plain countdown and flat panels"> | <a href="docs/screenshots/today.png"><img src="docs/screenshots/now-today.png" width="400" alt="The current Today page with the timer and a 24-hour task clock"></a> |
| <img src="docs/screenshots/first-history.png" width="400" alt="The first History page with one table"> | <a href="docs/screenshots/history.png"><img src="docs/screenshots/now-history.png" width="400" alt="The current History page with opening times and hours worked"></a> |

Each task has its own heatmap, so I can see how often I show up for it. This is a year of sample data.

![Heatmaps for three tasks over one year, with the days worked, the longest day and the average time on active days](docs/screenshots/heatmaps.png)

The floating timer stays on top of other windows, so I can switch tasks or write down a thought without opening the dashboard.

![The floating timer set to Job Apps in the bottom-right corner of the screen, over a job board](docs/screenshots/floating-timer.png)

## How I work with Codex

I write the requirements and make the design calls, and Codex writes the code and the tests.

Before Codex builds anything I have it interview me with the `grill-me` skill, and my answers become the spec. Before building task switching, for example, it asked whether you should be able to switch tasks anytime or only when you answer a check-in. I said anytime, so the floating timer got a task picker and an optional note on how the last task went.

I keep the project's rules in `AGENTS.md` so every new chat starts with them, including the ones that exist because something broke, so the same mistake doesn't come back.

Codex writes the tests first and builds until they pass. The tests fake the clock, so a 30-minute timer cycle runs in a second. For the UI it takes screenshots of the running app and fixes what looks off. In one screenshot the labels on a chart were cut off at a normal window size, and it fixed the layout before I ever saw it.

Codex also catches bugs on its own. While testing a change, it found that the app could start with no visible window, because it opened a hidden timer window before the dashboard. It fixed the startup order and added a test for it.

Every big change gets its own branch, with a Git checkpoint each time a part works, so I can always roll back. Every 8 hours a scheduled task starts a fresh Codex chat in a separate worktree, sweeps the recent commits for bugs and leaves each fix on its own branch for me to review.

I also use the app myself, because tests can't tell you something is annoying. Check-ins used to close after a fixed time limit, even if I was in the middle of typing, so I changed them to close only after ten minutes without activity and to keep the draft if one gets closed. The first floating timer worked fine, but it was big and crowded with buttons, so I had it cut down to a small square with the countdown, the task picker and a few icons. One time my laptop shut down while a task was running, and the next day the app showed that task running all night. Codex fixed it and added a test, and I do the same with every bug I find, so each one is a line drawn in the sand.

Another scheduled task collects new Claude Code and Codex features into short reports with sources, and when I catch myself repeating the same instructions I turn them into a skill.

## What changed along the way

These are three bugs I found by using the app. [docs/ITERATIONS.md](docs/ITERATIONS.md) has the cause, the fix and the test for each one.

- **A task that ran overnight.** After a forced shutdown, the app counted the hours my computer was off as work.
- **Yesterday's work in Today.** Some numbers in Today included the day before, so now they all follow one time range.
- **A freeze on close.** The UI thread and the timer were waiting on each other, so I had Codex change the shutdown order.

## What it does

- **Tasks.** A fresh install starts with four placeholder tasks. Rename and recolor them in Settings or add your own.
- **Timer and stopwatch.** Timer tasks repeat on a cycle you set. Stopwatch tasks count up without check-ins.
- **Check-ins.** The app asks for a short note every 30 minutes and a focus and difficulty rating every 90. You can change both times. If you skip one, the next check-in covers that time too.
- **Opening and closing shop.** Write a plan when you start the day. When you close shop, the app stops tracking and saves a summary.
- **Prediction and outcome.** Before a task, write a target and how uncomfortable you expect it to feel. Afterward, record how it went.
- **History.** Look back at sessions, daily hours and a heatmap for each task. You can correct past entries and the app keeps the original times and ratings.
- **Export.** You can export everything to CSV and JSONL.

![Session notes, summary stats and task share](docs/screenshots/today-insights.png)

## Engineering notes

- **Stack.** The timer, storage and analytics are in Python. The interface is HTML, CSS and JavaScript in WebView2, through [pywebview](https://pywebview.flowrl.com/).
- **Data.** Task periods, pauses and check-ins are separate rows with UTC timestamps. A rating you skip is stored as `NULL` and never as zero. [docs/DATA.md](docs/DATA.md) has the schema and example queries.
- **Migrations.** The app backs up the database before it changes the schema.
- **Timing.** The timer is separate from the interface and uses a monotonic clock, so changing the system time doesn't affect the countdown.
- **Sleep, lock and crashes.** Sleep pauses all tracking and locking the screen pauses timer tasks. After a crash, the session ends at the last saved heartbeat.
- **Windows.** The app listens for sleep, lock and shutdown, runs from the tray and moves the floating timer back on screen if a monitor is gone.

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

### Try it with sample data

This fills a separate folder with sample data, so you can see the app with a year of work in it.

```powershell
.\.venv\Scripts\python.exe tools\seed_demo_data.py .demo-data
$env:FOCUS_TIMER_HOME = (Resolve-Path .demo-data).Path
.\.venv\Scripts\python.exe run_focus_timer.py
```

These commands retake the full-size dashboard screenshots from the sample data.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tools\capture_screenshots.py .demo-data docs\screenshots
```

### Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover
```

This runs the unit tests. Most of the `tests/*_smoke.py` scripts open real windows, so run them one at a time.

```powershell
.\.venv\Scripts\python.exe -m tests.shuchu_ui_smoke
```

### Build a Windows app

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File tools\build_windows.ps1
powershell -ExecutionPolicy Bypass -File tools\install_windows.ps1
```

This builds the app with PyInstaller, installs it in `%LOCALAPPDATA%\Programs\FocusTimer` and adds a desktop shortcut. The installed app opens when you sign in to Windows and you can turn that off in Settings. The folders and the program still use the app's first name, Focus Timer.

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
docs/            screenshots, behavior rules, data guide and bug write-ups
```

## More detail

- [docs/BEHAVIOR.md](docs/BEHAVIOR.md) has the exact rules for check-ins, predictions, history and the floating timer.
- [docs/DATA.md](docs/DATA.md) has the database tables and example SQL.
- [docs/ITERATIONS.md](docs/ITERATIONS.md) has the three bugs in full.

## License

[MIT](LICENSE)
