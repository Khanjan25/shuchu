import json
import sqlite3
import unittest
import uuid
from datetime import datetime
from pathlib import Path

from focus_timer.database import (
    CORE_TASKS, CORE_TASK_COLORS, FocusDatabase, SCHEMA_VERSION, TASK_COLOR_PALETTE,
)
from focus_timer.exporter import EXPORT_TABLES, export_data
from focus_timer.timeutil import utc_iso


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path.cwd() / ".test-runtime" / uuid.uuid4().hex
        self.root.mkdir(parents=True)
        self.db = FocusDatabase(self.root / "focus_timer.db")

    def tearDown(self):
        self.db.close()

    def test_core_tasks_have_expected_order(self):
        self.assertEqual(tuple(row["name"] for row in self.db.tasks()), CORE_TASKS)
        self.assertEqual(
            {row["name"]: row["color"] for row in self.db.tasks()}, CORE_TASK_COLORS,
        )

    def test_default_tasks_can_be_renamed_and_stay_renamed(self):
        first = self.db.tasks()[0]
        self.db.update_task(first["id"], "Job Apps", "#53a7ff")
        path = self.db.path
        self.db.close()
        self.db = FocusDatabase(path)
        names = [row["name"] for row in self.db.tasks()]
        self.assertEqual(names, ["Job Apps", *CORE_TASKS[1:]])
        self.assertEqual(self.db.tasks()[0]["color"], "#53a7ff")

    def test_custom_task_color_is_structured_and_editable(self):
        task_id = self.db.add_task("Research", TASK_COLOR_PALETTE[3])
        task = self.db.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        self.assertEqual(task["color"], TASK_COLOR_PALETTE[3])
        self.db.update_task(task_id, "Deep Research", TASK_COLOR_PALETTE[6])
        task = self.db.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        self.assertEqual((task["name"], task["color"]), ("Deep Research", TASK_COLOR_PALETTE[6]))
        with self.assertRaises(ValueError):
            self.db.add_task("Unsafe color", "red; background:url(example)")

    def test_version_one_database_migrates_task_colors(self):
        path = self.root / "legacy.db"
        legacy = sqlite3.connect(path)
        legacy.executescript(
            """
            CREATE TABLE schema_meta(version INTEGER NOT NULL);
            INSERT INTO schema_meta VALUES (1);
            CREATE TABLE tasks(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                task_group TEXT NOT NULL, built_in INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            INSERT INTO tasks(name,task_group,built_in,created_at,updated_at)
            VALUES ('Job Apps','Core',1,'2026-01-01T00:00:00Z','2026-01-01T00:00:00Z');
            """
        )
        legacy.commit(); legacy.close()
        migrated = FocusDatabase(path)
        try:
            row = migrated.conn.execute("SELECT color FROM tasks WHERE name='Job Apps'").fetchone()
            self.assertEqual(row[0], CORE_TASK_COLORS[CORE_TASKS[0]])
            self.assertEqual([r[0] for r in migrated.conn.execute("SELECT name FROM tasks WHERE built_in=1")], ["Job Apps"])
            self.assertEqual(migrated.conn.execute("SELECT version FROM schema_meta").fetchone()[0], SCHEMA_VERSION)
            self.assertIsNotNone(migrated.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='history_revisions'"
            ).fetchone())
        finally:
            migrated.close()

    def test_one_open_session_and_foreign_keys(self):
        sid = self.db.start_session(1800, 5400, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.start_session(1800, 5400, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute(
                "INSERT INTO task_segments(session_id,task_id,started_at) VALUES (999,1,?)", (utc_iso(),)
            )
        self.db.end_session(sid)

    def test_switch_tasks_closes_old_segment(self):
        sid = self.db.start_session(1800, 5400, 1)
        old = self.db.switch_task(sid, 2)
        self.assertEqual(old["end_reason"], "task_switched")
        open_rows = self.db.conn.execute("SELECT * FROM task_segments WHERE ended_at IS NULL").fetchall()
        self.assertEqual(len(open_rows), 1)
        self.assertEqual(open_rows[0]["task_id"], 2)

    def test_wrapup_does_not_change_periodic_checkin_window(self):
        sid = self.db.start_session(1800, 5400, 1)
        start = self.db.conn.execute("SELECT started_at FROM tracking_sessions WHERE id=?", (sid,)).fetchone()[0]
        old = self.db.switch_task(sid, 2)
        self.db.add_wrapup(old["id"], "Switching because the first task is blocked.")
        end = utc_iso()
        cid = self.db.add_check_in(sid, start, end, "Periodic view across both tasks.", None, None)
        row = self.db.conn.execute("SELECT window_start,window_end FROM check_ins WHERE id=?", (cid,)).fetchone()
        self.assertEqual((row[0], row[1]), (start, end))

    def test_checkin_edit_creates_revision_and_preserves_window(self):
        sid = self.db.start_session(1800, 5400, 1)
        start = self.db.conn.execute("SELECT started_at FROM tracking_sessions WHERE id=?", (sid,)).fetchone()[0]
        end = utc_iso()
        cid = self.db.add_check_in(sid, start, end, "original", 4, 6)
        self.db.update_check_in(cid, "edited", 5, 7)
        current = self.db.conn.execute("SELECT * FROM check_ins WHERE id=?", (cid,)).fetchone()
        revision = self.db.conn.execute("SELECT * FROM check_in_revisions WHERE check_in_id=?", (cid,)).fetchone()
        self.assertEqual((current["window_start"], current["window_end"]), (start, end))
        self.assertEqual((current["note"], current["focus_rating"]), ("edited", 5))
        self.assertEqual((revision["previous_note"], revision["previous_focus_rating"]), ("original", 4))

    def test_full_history_editing_is_audited(self):
        start = "2026-09-02T14:00:00Z"
        end = "2026-09-02T15:00:00Z"
        sid = self.db.add_manual_session(start, end, 1, "first", 2, 7)
        segment = self.db.conn.execute(
            "SELECT * FROM task_segments WHERE session_id=?", (sid,),
        ).fetchone()
        checkin = self.db.conn.execute(
            "SELECT * FROM check_ins WHERE session_id=?", (sid,),
        ).fetchone()
        self.db.update_check_in(
            checkin["id"], "corrected", 4, 5,
            "2026-09-02T14:05:00Z", "2026-09-02T14:55:00Z",
        )
        self.db.update_segment(
            segment["id"], 2, "2026-09-02T14:00:00Z", "2026-09-02T15:00:00Z",
        )
        self.db.update_session_times(
            sid, "2026-09-02T13:55:00Z", "2026-09-02T15:05:00Z",
        )
        row = self.db.conn.execute(
            "SELECT note,focus_rating,difficulty_rating,window_start,window_end FROM check_ins WHERE id=?",
            (checkin["id"],),
        ).fetchone()
        self.assertEqual(tuple(row), ("corrected", 4, 5, "2026-09-02T14:05:00Z", "2026-09-02T14:55:00Z"))
        self.assertEqual(self.db.conn.execute(
            "SELECT count(*) FROM history_revisions WHERE entity_id IN (?,?,?)",
            (checkin["id"], segment["id"], sid),
        ).fetchone()[0], 3)

    def test_history_date_filter_and_manual_entry(self):
        sid = self.db.add_manual_session(
            "2026-09-02T15:00:00Z", "2026-09-02T15:30:00Z", 3,
            "Backfilled observation", 5, 8,
        )
        local_day = datetime.fromisoformat("2026-09-02T15:00:00+00:00").astimezone().date().isoformat()
        rows = self.db.session_history(local_date=local_day)
        self.assertEqual([row["id"] for row in rows], [sid])
        self.assertIn(local_day, self.db.history_dates())
        self.assertEqual(rows[0]["notes"][0]["focus_rating"], 5)

    def test_rating_constraints_allow_null_but_reject_bad_values(self):
        sid = self.db.start_session(1800, 5400, 1)
        now = utc_iso()
        self.db.add_check_in(sid, now, now, "ratings skipped", None, None)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.add_check_in(sid, now, now, "bad", 6, 11)

    def test_recovery_closes_open_session(self):
        sid = self.db.start_session(1800, 5400, 1)
        self.db.close()
        self.db = FocusDatabase(self.root / "focus_timer.db")
        row = self.db.conn.execute("SELECT * FROM tracking_sessions WHERE id=?", (sid,)).fetchone()
        self.assertEqual(row["end_reason"], "unexpected_exit")
        self.assertIsNotNone(row["ended_at"])

    def test_checkpoint_dispositions_and_latency(self):
        sid = self.db.start_session(1800, 5400, 1)
        checkpoint = self.db.add_checkpoint(sid, utc_iso(), True)
        self.db.present_checkpoint(checkpoint)
        self.db.resolve_checkpoint(checkpoint, "deferred")
        row = self.db.conn.execute("SELECT * FROM timer_checkpoints WHERE id=?", (checkpoint,)).fetchone()
        self.assertEqual(row["disposition"], "deferred")
        self.assertIsNotNone(row["response_latency_seconds"])

    def test_history_filters_by_task_and_ratings(self):
        sid = self.db.start_session(1800, 5400, 1)
        start = self.db.conn.execute("SELECT started_at FROM tracking_sessions WHERE id=?", (sid,)).fetchone()[0]
        end = utc_iso()
        self.db.add_check_in(sid, start, end, "focused", 5, 8)
        self.assertEqual(len(self.db.history(task_id=1, focus=5, difficulty=8)), 1)
        self.assertEqual(self.db.history(task_id=2), [])

    def test_session_is_visible_in_history_without_notes(self):
        sid = self.db.start_session(2, 90, 1)
        self.db.end_session(sid)
        sessions = self.db.history(note_type="Session")
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["id"], sid)
        self.assertEqual(sessions[0]["tasks"], CORE_TASKS[0])
        self.assertNotIn(CORE_TASKS[0], sessions[0]["note"])
        self.assertIn("0 check-in(s)", sessions[0]["note"])

    def test_history_exposes_task_as_a_separate_column_for_every_note_type(self):
        sid = self.db.start_session(1800, 5400, 1)
        start = self.db.conn.execute("SELECT started_at FROM tracking_sessions WHERE id=?", (sid,)).fetchone()[0]
        old = self.db.switch_task(sid, 2)
        self.db.add_wrapup(old["id"], "Finished the application pass.")
        end = utc_iso()
        self.db.add_check_in(sid, start, end, "Worked across the handoff.", 4, 6)
        rows = self.db.history()
        self.assertTrue(all("tasks" in row for row in rows))
        self.assertEqual(next(row for row in rows if row["type"] == "Task wrap-up")["tasks"], CORE_TASKS[0])
        self.assertIn(CORE_TASKS[1], next(row for row in rows if row["type"] == "Check-in")["tasks"])

    def test_task_time_analytics_subtracts_pauses_and_preserves_empty_days(self):
        sid = self.db.start_session(1800, 5400, 1)
        self.db.conn.execute(
            "UPDATE tracking_sessions SET started_at=?,ended_at=?,end_reason='user_stopped' WHERE id=?",
            ("2026-09-01T15:00:00Z", "2026-09-01T16:00:00Z", sid),
        )
        self.db.conn.execute(
            "UPDATE task_segments SET started_at=?,ended_at=?,end_reason='user_stopped' WHERE session_id=?",
            ("2026-09-01T15:00:00Z", "2026-09-01T16:00:00Z", sid),
        )
        self.db.conn.execute(
            "INSERT INTO pause_events(session_id,started_at,ended_at,pause_type) VALUES (?,?,?,'manual')",
            (sid, "2026-09-01T15:20:00Z", "2026-09-01T15:30:00Z"),
        )
        self.db.conn.commit()
        result = self.db.task_time_analytics("24h", "2026-09-01T16:00:00Z")
        job_apps = next(task for task in result["tasks"] if task["name"] == CORE_TASKS[0])
        self.assertEqual(job_apps["seconds"], 3000)
        self.assertEqual(sum(job_apps["days"].values()), 3000)
        self.assertEqual(result["heatmap_days"], 84)

    def test_session_history_nests_notes_instead_of_creating_extra_rows(self):
        sid = self.db.start_session(1800, 5400, 1)
        start = self.db.conn.execute("SELECT started_at FROM tracking_sessions WHERE id=?", (sid,)).fetchone()[0]
        old = self.db.switch_task(sid, 2)
        self.db.add_wrapup(old["id"], "Application batch finished.")
        self.db.add_check_in(sid, start, utc_iso(), "Solved the next problem.", 4, 7)
        self.db.end_session(sid)
        rows = self.db.session_history()
        self.assertEqual(len(rows), 1)
        self.assertEqual([task["task_name"] for task in rows[0]["tasks"]], [CORE_TASKS[0], CORE_TASKS[1]])
        self.assertEqual({note["kind"] for note in rows[0]["notes"]}, {"wrapup", "checkin"})

    def test_day_timeline_returns_task_arcs_and_excludes_pause(self):
        sid = self.db.start_session(1800, 5400, 1)
        today = datetime.now().astimezone().date().isoformat()
        start = f"{today}T15:00:00Z"; end = f"{today}T16:00:00Z"
        self.db.conn.execute("UPDATE tracking_sessions SET started_at=?,ended_at=? WHERE id=?", (start, end, sid))
        self.db.conn.execute("UPDATE task_segments SET started_at=?,ended_at=? WHERE session_id=?", (start, end, sid))
        self.db.conn.execute(
            "INSERT INTO pause_events(session_id,started_at,ended_at,pause_type) VALUES (?,?,?,'manual')",
            (sid, f"{today}T15:15:00Z", f"{today}T15:25:00Z"),
        )
        self.db.conn.commit()
        timeline = self.db.day_timeline(today)
        self.assertEqual(timeline["total_seconds"], 3000)
        self.assertEqual(len(timeline["segments"]), 2)

    def test_export_produces_joinable_csv_and_jsonl(self):
        sid = self.db.start_session(1800, 5400, 1)
        self.db.end_session(sid)
        out = self.root / "export"
        jsonl = export_data(self.db, out)
        self.assertTrue(jsonl.exists())
        self.assertTrue(all((out / f"{table}.csv").exists() for table in EXPORT_TABLES))
        records = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(row["record_type"] == "tracking_sessions" and row["id"] == sid for row in records))

    def test_integrity_check(self):
        self.assertEqual(self.db.conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")


if __name__ == "__main__":
    unittest.main()
