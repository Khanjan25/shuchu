"""Create a synthetic Shuchu database for demos and screenshots.

Every row is generated: no real sessions, notes, or ratings are copied.

    python tools/seed_demo_data.py .demo-data
    $env:FOCUS_TIMER_HOME = (Resolve-Path .demo-data); python run_focus_timer.py
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from focus_timer.database import FocusDatabase  # noqa: E402
from focus_timer.insights import shop_summary  # noqa: E402
from focus_timer.timeutil import local_context, utc_iso  # noqa: E402

NOTES = {
    "Job Apps": [
        "Tailored two applications and logged them in the tracker.",
        "Rewrote the project bullet so it leads with the result.",
        "Drafted a follow-up note; sending it after lunch.",
    ],
    "LeetCode": [
        "Two-pointer problem clicked after drawing the indices.",
        "Stuck on the DP transition; wrote the recurrence by hand first.",
        "Solved a graph problem with BFS, then cleaned up the edge cases.",
    ],
    "ARENA": [
        "Worked through the attention exercises; shapes finally make sense.",
        "Re-derived the gradient instead of copying it.",
        "Notebook ran end to end; wrote down what surprised me.",
    ],
    "Codex": [
        "Paired with the agent on a refactor and reviewed every diff.",
        "Added a regression test before touching the timer loop.",
        "Fixed the flaky UI test by waiting on state, not on time.",
    ],
    "Break": ["Walk outside.", "Lunch away from the desk."],
}
JOTS = [
    "Idea: show the expected vs. actual discomfort gap on the weekly view.",
    "Remember to export data before the schema bump.",
    "Read about spaced repetition for interview prep.",
]
PLANS = [
    "Two applications, one hard problem, finish the attention notebook.",
    "Deep work before noon, applications after lunch.",
    "Review yesterday's notes, then one focused coding block.",
]


def seed(target: Path, days: int, rng: random.Random) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    db_path = target / "focus_timer.db"
    if db_path.exists():
        raise SystemExit(f"{db_path} already exists; choose an empty folder.")
    db = FocusDatabase(db_path)
    conn = db.conn
    work = ["Job Apps", "LeetCode", "ARENA", "Codex"]
    for task, name in zip(db.tasks(), work):  # rename the placeholder tasks
        db.update_task(task["id"], name, task["color"])
    db.add_task("Break")
    conn.execute("UPDATE tasks SET timing_mode='stopwatch' WHERE name='Break'")
    tasks = {r["name"]: r["id"] for r in db.tasks()}
    offset, zone = local_context()
    now = datetime.now().astimezone()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    for back in range(days, -1, -1):
        day = today - timedelta(days=back)
        if back and rng.random() < 0.18:
            continue  # a few rest days keep the heatmap honest
        start = day + timedelta(hours=8, minutes=rng.choice([0, 15, 30, 45]))
        limit = min(day + timedelta(hours=18), now - timedelta(minutes=20))
        if start >= limit:
            continue
        conn.execute(
            "INSERT INTO shop_days(opened_at,plan,opening_focus,expected_difficulty) VALUES (?,?,?,?)",
            (utc_iso(start - timedelta(minutes=5)), rng.choice(PLANS), rng.randint(3, 5), rng.randint(4, 7)),
        )
        shop_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        clock = start
        for block in range(rng.randint(2, 3)):
            if clock >= limit:
                break
            session_start = clock
            cur = conn.execute(
                "INSERT INTO tracking_sessions(started_at,interval_seconds,rating_seconds,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?)",
                (utc_iso(session_start), 1800, 5400, offset, zone),
            )
            sid = cur.lastrowid
            previous = None
            for _ in range(rng.randint(2, 3)):
                name = rng.choice([t for t in work if t != previous])
                previous = name
                length = timedelta(minutes=rng.choice([45, 60, 75, 90]))
                seg_end = min(clock + length, limit)
                if seg_end <= clock:
                    break
                seg = conn.execute(
                    "INSERT INTO task_segments(session_id,task_id,started_at,ended_at,end_reason) VALUES (?,?,?,?,?)",
                    (sid, tasks[name], utc_iso(clock), utc_iso(seg_end), "task_switched"),
                ).lastrowid
                window = clock
                while window + timedelta(minutes=30) <= seg_end:
                    end = window + timedelta(minutes=30)
                    rated = (end - session_start) % timedelta(minutes=90) < timedelta(minutes=30)
                    focus = rng.choices([2, 3, 4, 5], [1, 3, 4, 2])[0] if rated else None
                    difficulty = rng.randint(3, 8) if rated else None
                    note = rng.choice(NOTES[name]) if rng.random() < 0.8 else ""
                    conn.execute(
                        "INSERT INTO check_ins(session_id,window_start,window_end,note,focus_rating,difficulty_rating,created_at,updated_at,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (sid, utc_iso(window), utc_iso(end), note, focus, difficulty, utc_iso(end), utc_iso(end), offset, zone),
                    )
                    window = end
                if rng.random() < 0.5:
                    expected = rng.randint(3, 8)
                    actual = max(1, min(10, expected + rng.randint(-3, 1)))
                    conn.execute(
                        "INSERT INTO session_reflections(segment_id,target,expected_discomfort,prediction_saved_at,actual_discomfort,target_finished,feelings_json,interrupted,outcome_saved_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (seg, f"Finish one {name} milestone", expected, utc_iso(clock + timedelta(minutes=2)), actual,
                         int(rng.random() < 0.7), json.dumps(rng.sample(["bored", "frustrated", "anxious"], 1)), 0, utc_iso(seg_end)),
                    )
                clock = seg_end
            conn.execute(
                "UPDATE tracking_sessions SET ended_at=?,end_reason='user_stopped' WHERE id=?",
                (utc_iso(clock), sid),
            )
            conn.execute("UPDATE task_segments SET end_reason='user_stopped' WHERE id=(SELECT max(id) FROM task_segments WHERE session_id=?)", (sid,))
            if block == 0 and clock + timedelta(minutes=45) < limit:
                brk = conn.execute(
                    "INSERT INTO tracking_sessions(started_at,ended_at,end_reason,interval_seconds,rating_seconds,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?,?,?)",
                    (utc_iso(clock), utc_iso(clock + timedelta(minutes=40)), "user_stopped", 1800, 5400, offset, zone),
                ).lastrowid
                conn.execute(
                    "INSERT INTO task_segments(session_id,task_id,started_at,ended_at,end_reason) VALUES (?,?,?,?,?)",
                    (brk, tasks["Break"], utc_iso(clock), utc_iso(clock + timedelta(minutes=40)), "user_stopped"),
                )
                clock += timedelta(minutes=40)
            clock += timedelta(minutes=rng.choice([10, 20, 30]))
        conn.commit()
        if back:
            closed = utc_iso(clock)
            summary = shop_summary(db, conn.execute("SELECT opened_at FROM shop_days WHERE id=?", (shop_id,)).fetchone()[0], closed)
            conn.execute("UPDATE shop_days SET closed_at=?,summary_json=? WHERE id=?", (closed, json.dumps(summary), shop_id))
        conn.commit()

    for i, text in enumerate(JOTS):
        stamp = utc_iso(now - timedelta(days=i, hours=2))
        conn.execute(
            "INSERT INTO jots(text,created_at,updated_at,task_id,task_name,task_color) VALUES (?,?,?,?,?,?)",
            (text, stamp, stamp, tasks["Codex"], "Codex", "#43d6a0"),
        )
    conn.commit()
    db.close()
    return db_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="empty folder for the demo database")
    parser.add_argument("--days", type=int, default=364)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    print(seed(args.folder, args.days, random.Random(args.seed)))


if __name__ == "__main__":
    main()
