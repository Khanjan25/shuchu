# Shuchu

Shuchu is a Windows focus timer. The timer, storage and analytics are Python in `focus_timer/`. The interface is HTML, CSS and JavaScript in `focus_timer/ui/`, shown in WebView2 through pywebview. `docs/BEHAVIOR.md` has the rules the app follows and `docs/DATA.md` has the database.

## Run and test

- Unit tests: `python -m unittest discover`
- One test file: `python -m unittest tests.test_timer`
- UI checks open windows, so run them one at a time: `python -m tests.shuchu_ui_smoke`
- Demo data: `python tools/seed_demo_data.py .demo-data`, then set `FOCUS_TIMER_HOME` to that folder before starting the app.

## Rules

- Never read or write `%LOCALAPPDATA%\FocusTimer`. That's real data. Use a temporary folder or `FOCUS_TIMER_HOME`.
- Write the test first. For a bug, the new test has to fail before the fix and pass after it.
- Use the fake clock in `tests/test_timer.py`. Don't use `sleep` to test the timer.
- Never wait for the controller lock inside a window close event. The timer can hold that lock while it waits for the window, and the app freezes.
- A rating someone skips is `NULL`. Never store or show it as zero.
- Every number, chart and note in Today uses the same time range.
- A database change needs a migration that keeps existing data, and a backup runs first.
- For a UI change, take a screenshot of the running app and look at it before you call it done.
- If the behavior changes, update `docs/BEHAVIOR.md` in the same commit.

## Done means

1. The unit tests pass.
2. The UI check for the part you changed passes.
3. You say what you changed, what you tested and what you couldn't test.
