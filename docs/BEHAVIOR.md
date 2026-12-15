# How Shuchu behaves

These are the exact rules the app follows. The [README](../README.md) has the overview.

## Timer and stopwatch

- A timer task runs in cycles of 30 minutes by default. You can set any length from one second up. The next cycle starts by itself, even while a check-in is open.
- A stopwatch task counts up and has no check-ins.
- Switching tasks ends the old task right away and starts the new one. Switching between two timer tasks keeps the countdown going. Going from a stopwatch task to a timer task starts a full cycle.
- Paused time never counts toward a task.

## Check-ins

- A check-in takes a note of up to 250 words. Escape dismisses it.
- If you skip a check-in, the next one covers that time too.
- Focus from 1 to 5 and difficulty from 1 to 10 appear after every 90 minutes of active time. You can change that in Settings and you can leave both blank.
- You can pick a distraction when focus is 4 or lower. The list is editable in Settings.
- A check-in closes after ten minutes without activity, but never while you're typing. The draft stays until you quit the app.
- The pencil on the floating timer opens a jot, which is a note of any length. A check-in waits while a jot is open.

## Prediction and outcome

- When a task starts, the app asks for a short target and how much discomfort you expect. The prompt goes away after five minutes.
- You can save a prediction only while the task is running, and you can't change it afterward.
- When the task ends, the app asks for the actual discomfort, whether you finished, how you felt and whether something interrupted you.
- Discomfort runs from 1 for none to 10 for extreme. It's separate from focus and difficulty.
- You can skip every question. A skipped answer is stored as null.
- Pausing doesn't start a new prediction, and quitting the app never waits for an answer.

## Opening and closing shop

- Opening shop saves a plan for the day, your focus and the difficulty you expect. It doesn't start the timer.
- Closing shop stops tracking and saves the average difficulty and your most focused stretch for that period.
- If you don't close shop, it stays open after a restart.

## Today

- Today runs from midnight to now by default. You can change the hours and the app remembers them.
- Every note, rating, chart and total in Today uses that range.
- Effective time is rated time multiplied by focus out of 5. Unrated time is shown separately. It's an estimate from your own ratings.
- Total time in the summary is effective time plus unrated time, so it can be lower than the time you tracked.
- A task named Break has its own total. It's left out of the heatmaps but still counts in the task share chart.

## History

- Each session is one row with its tasks, notes and ratings.
- You can correct times, notes and ratings or add time you forgot to track. The app keeps the original times, ratings and check-in notes. Editing the note from a task switch replaces the old one.
- Heatmaps cover 30 days, 90 days, a year or all time. Today is always the bottom-right cell.
- Averages per day include days with no work. Days with no data stay empty in the charts.
- If a check-in covers more than one task, it counts toward the task with the most active time.

## Sleep, lock and crashes

- Sleep pauses everything. Locking the screen pauses timer tasks, and stopwatch tasks keep counting.
- A paused task stays paused until you resume it.
- The app saves a heartbeat about every five seconds. After a crash, the session ends at the last one or at the last pause or task switch.

## Windows

- Shuchu opens on the Today dashboard.
- Closing the floating timer hides it in the tray. Closing the dashboard quits the app and ends the session.
- If the floating timer's saved position is off screen, the app moves it back.

## Data

- Everything stays on your computer unless you move it. There's no account or telemetry.
- Exports are CSV files and one JSONL file. [DATA.md](DATA.md) has the schema.
