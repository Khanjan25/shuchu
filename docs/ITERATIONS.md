# What changed along the way

I found these three bugs by using Shuchu every day. Each one has a test now.

## A task that ran overnight

One night Windows forced a shutdown while a task was running. The next day History showed that task running through the night. I compared its timestamps with when I'd stopped working and they didn't match.

When Shuchu opened again it found a session with no end time, and it used the time of that launch as the end. So every hour the computer was off counted as work.

Now the app saves a heartbeat about every five seconds while it's tracking. After a crash or a forced shutdown, the session ends at the last heartbeat. If the task was paused, it ends at the pause. The fix is in [3536d99](https://github.com/Khanjan25/shuchu/commit/3536d99).

The tests are `test_crash_recovery_ends_at_last_heartbeat` and `test_crash_recovery_while_paused_ends_at_pause` in [tests/test_insights.py](../tests/test_insights.py).

## Yesterday's work in Today

Some numbers in Today included work from the day before, while other views started at midnight. For example, a session that ran past midnight could bring yesterday's notes and ratings with it.

I asked for one time range that every number, chart and note in Today follows. It runs from midnight to now and you can change the hours at the top of the page. A session that crosses midnight only counts the part inside the range.

The test is `test_midnight_session_does_not_leak_yesterday_notes_or_ratings` in [tests/test_insights.py](../tests/test_insights.py).

## A freeze on close

Closing the dashboard sometimes froze the app. Windows runs the close event on the UI thread, and that thread was waiting for a lock the timer was holding. The timer was waiting for the UI thread to update the page, so neither could finish.

Now the close event only asks for an exit and returns right away. A separate thread stops the timer, saves the session and then closes the windows. The fix is in [294d6f4](https://github.com/Khanjan25/shuchu/commit/294d6f4).

There are two tests. `test_close_callback_never_waits_for_busy_controller` in [tests/test_insights.py](../tests/test_insights.py) holds the lock and checks that closing doesn't wait for it. [tests/shuchu_ui_smoke.py](../tests/shuchu_ui_smoke.py) closes a real window.
