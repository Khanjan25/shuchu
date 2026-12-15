from __future__ import annotations

import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import date, datetime, time as datetime_time, timedelta
from pathlib import Path
from typing import Any

from .timeutil import local_context, local_day_bounds, parse_utc, utc_iso


SCHEMA_VERSION = 6
# Placeholder names for a fresh install. People rename them to their own
# recurring work in Settings; existing databases keep whatever names they have.
CORE_TASKS = ("Task 1", "Task 2", "Task 3", "Task 4")
CORE_COLORS = ("#ff6f7e", "#ffb44a", "#a879ff", "#43d6a0")
CORE_TASK_COLORS = dict(zip(CORE_TASKS, CORE_COLORS))
TASK_COLOR_PALETTE = (
    "#53a7ff", "#ef6bb3", "#56c8cb", "#fa8b5c", "#8f9bff",
    "#e76f8f", "#75c96b", "#d79bff", "#ffd166", "#5ed4e8",
    "#f04452", "#c4e538", "#f4ef62", "#00b894", "#008fb3",
    "#5260e8", "#cd49dd", "#bc8054", "#e8dfd0", "#93a4b8",
)


def default_data_dir() -> Path:
    override = os.environ.get("FOCUS_TIMER_HOME")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "FocusTimer"


class FocusDatabase:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_data_dir() / "focus_timer.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_if_needed()
        # pywebview invokes API calls from worker threads. The controller
        # serializes every access with an RLock, so this connection can safely
        # be shared without sacrificing SQLite's transaction guarantees.
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()
        self.recover_open_session()

    def close(self) -> None:
        self.conn.close()

    def _backup_if_needed(self) -> None:
        if not self.path.exists():
            return
        backup_dir = self.path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d")
        destination = backup_dir / f"focus_timer-{stamp}.db"
        if not destination.exists():
            with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(destination)) as target:
                source.backup(target)
        with closing(sqlite3.connect(self.path)) as source:
            try:
                version = source.execute('SELECT version FROM schema_meta').fetchone()[0]
            except sqlite3.OperationalError:
                version = 0
            if version < SCHEMA_VERSION:
                migration_backup = backup_dir / f'focus_timer-{stamp}-pre-v{version}.db'
                if not migration_backup.exists():
                    with closing(sqlite3.connect(migration_backup)) as target:
                        source.backup(target)
        backups = sorted(backup_dir.glob("focus_timer-*.db"), reverse=True)
        for old in backups[7:]:
            old.unlink(missing_ok=True)

    def _migrate(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tracking_sessions(
                id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT,
                end_reason TEXT, interval_seconds INTEGER NOT NULL,
                rating_seconds INTEGER NOT NULL, utc_offset_minutes INTEGER NOT NULL,
                timezone_name TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_session
                ON tracking_sessions((1)) WHERE ended_at IS NULL;
            CREATE TABLE IF NOT EXISTS tasks(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                task_group TEXT NOT NULL CHECK(task_group IN ('Core','Others')),
                built_in INTEGER NOT NULL DEFAULT 0 CHECK(built_in IN (0,1)),
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                color TEXT NOT NULL DEFAULT '#53a7ff',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS task_segments(
                id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES tracking_sessions(id),
                task_id INTEGER NOT NULL REFERENCES tasks(id), started_at TEXT NOT NULL,
                ended_at TEXT, end_reason TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_segment
                ON task_segments((1)) WHERE ended_at IS NULL;
            CREATE TABLE IF NOT EXISTS timer_checkpoints(
                id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES tracking_sessions(id),
                scheduled_at TEXT NOT NULL, presented_at TEXT,
                disposition TEXT NOT NULL DEFAULT 'due'
                    CHECK(disposition IN ('due','presented','deferred','timed_out','submitted')),
                responded_at TEXT, response_latency_seconds REAL, rating_due INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS check_ins(
                id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES tracking_sessions(id),
                window_start TEXT NOT NULL, window_end TEXT NOT NULL, note TEXT NOT NULL,
                focus_rating INTEGER CHECK(focus_rating BETWEEN 1 AND 5),
                difficulty_rating INTEGER CHECK(difficulty_rating BETWEEN 1 AND 10),
                trigger TEXT NOT NULL DEFAULT 'periodic', created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, utc_offset_minutes INTEGER NOT NULL,
                timezone_name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS task_wrapups(
                id INTEGER PRIMARY KEY, segment_id INTEGER NOT NULL REFERENCES task_segments(id),
                note TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pause_events(
                id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL REFERENCES tracking_sessions(id),
                started_at TEXT NOT NULL, ended_at TEXT, pause_type TEXT NOT NULL
                    CHECK(pause_type IN ('manual','sleep'))
            );
            CREATE TABLE IF NOT EXISTS lifecycle_events(
                id INTEGER PRIMARY KEY, session_id INTEGER REFERENCES tracking_sessions(id),
                event_type TEXT NOT NULL, occurred_at TEXT NOT NULL, details_json TEXT
            );
            CREATE TABLE IF NOT EXISTS check_in_revisions(
                id INTEGER PRIMARY KEY, check_in_id INTEGER NOT NULL REFERENCES check_ins(id),
                previous_note TEXT NOT NULL, previous_focus_rating INTEGER,
                previous_difficulty_rating INTEGER, revised_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS history_revisions(
                id INTEGER PRIMARY KEY, entity_type TEXT NOT NULL,
                entity_id INTEGER NOT NULL, before_json TEXT NOT NULL,
                after_json TEXT NOT NULL, revised_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS distractions(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                active INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS jots(
                id INTEGER PRIMARY KEY, text TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, task_id INTEGER REFERENCES tasks(id),
                task_name TEXT NOT NULL, task_color TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shop_days(
                id INTEGER PRIMARY KEY, opened_at TEXT NOT NULL, closed_at TEXT,
                plan TEXT NOT NULL, opening_focus INTEGER CHECK(opening_focus BETWEEN 1 AND 5),
                expected_difficulty INTEGER CHECK(expected_difficulty BETWEEN 1 AND 10),
                summary_json TEXT
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_shop ON shop_days((1)) WHERE closed_at IS NULL;
            CREATE TABLE IF NOT EXISTS session_reflections(
                id INTEGER PRIMARY KEY,
                segment_id INTEGER NOT NULL UNIQUE REFERENCES task_segments(id),
                target TEXT CHECK(target IS NULL OR length(target)<=160),
                expected_discomfort INTEGER CHECK(expected_discomfort BETWEEN 1 AND 10),
                prediction_saved_at TEXT,
                actual_discomfort INTEGER CHECK(actual_discomfort BETWEEN 1 AND 10),
                target_finished INTEGER CHECK(target_finished IN (0,1)),
                feelings_json TEXT,
                other_feeling TEXT CHECK(other_feeling IS NULL OR length(other_feeling)<=40),
                interrupted INTEGER CHECK(interrupted IN (0,1)),
                interruption TEXT CHECK(interruption IS NULL OR length(interruption)<=240),
                response TEXT CHECK(response IS NULL OR length(response)<=240),
                outcome_saved_at TEXT
            );
            """
        )
        row = self.conn.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()
        if row is None:
            self.conn.execute("INSERT INTO schema_meta(version) VALUES (?)", (SCHEMA_VERSION,))
        elif row[0] > SCHEMA_VERSION:
            raise RuntimeError("This database was created by a newer Focus Timer version.")
        else:
            if row[0] < 2:
                self.conn.execute("ALTER TABLE tasks ADD COLUMN color TEXT NOT NULL DEFAULT '#53a7ff'")
                built_in = self.conn.execute("SELECT id FROM tasks WHERE built_in=1 ORDER BY id").fetchall()
                for (task_id,), color in zip(built_in, CORE_COLORS):
                    self.conn.execute("UPDATE tasks SET color=? WHERE id=?", (color, task_id))
            if row[0] < SCHEMA_VERSION:
                self.conn.execute("UPDATE schema_meta SET version=?", (SCHEMA_VERSION,))
        now = utc_iso()
        if 'timing_mode' not in [r[1] for r in self.conn.execute('PRAGMA table_info(tasks)')]:
            self.conn.execute("ALTER TABLE tasks ADD COLUMN timing_mode TEXT NOT NULL DEFAULT 'timer' CHECK(timing_mode IN ('timer','stopwatch'))")
        if 'distraction_id' not in [r[1] for r in self.conn.execute('PRAGMA table_info(check_ins)')]:
            self.conn.execute('ALTER TABLE check_ins ADD COLUMN distraction_id INTEGER REFERENCES distractions(id)')
        for name in ('Music', 'Past events', 'Phone', 'Idea'):
            self.conn.execute('INSERT OR IGNORE INTO distractions(name) VALUES (?)', (name,))
        if self.conn.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0:
            for name in CORE_TASKS:
                self.conn.execute(
                    "INSERT INTO tasks(name,task_group,built_in,color,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                    (name, "Core", 1, CORE_TASK_COLORS[name], now, now),
                )
        self.conn.commit()

    def recover_open_session(self) -> None:
        row = self.conn.execute("SELECT id,started_at FROM tracking_sessions WHERE ended_at IS NULL").fetchone()
        if not row:
            return
        sid = row[0]
        heartbeat=self.get_setting('tracking_heartbeat',{})
        candidates=[row['started_at']]
        if heartbeat.get('session_id')==sid:
            candidates.append(heartbeat['at'])
        for table,column in [('task_segments','started_at'),('check_ins','window_end'),('pause_events','started_at')]:
            value=self.conn.execute(f'SELECT max({column}) FROM {table} WHERE session_id=?',(sid,)).fetchone()[0]
            if value: candidates.append(value)
        now=max(candidates,key=parse_utc)
        pause=self.conn.execute('SELECT started_at FROM pause_events WHERE session_id=? AND ended_at IS NULL',(sid,)).fetchone()
        if pause:
            latest_segment=self.conn.execute('SELECT max(started_at) FROM task_segments WHERE session_id=?',(sid,)).fetchone()[0]
            now=max(pause[0],latest_segment or pause[0],key=parse_utc)
        self.conn.execute("UPDATE tracking_sessions SET ended_at=?,end_reason='unexpected_exit' WHERE id=?", (now, sid))
        self.conn.execute("UPDATE task_segments SET ended_at=?,end_reason='unexpected_exit' WHERE session_id=? AND ended_at IS NULL", (now, sid))
        self.conn.execute("UPDATE pause_events SET ended_at=? WHERE session_id=? AND ended_at IS NULL", (now, sid))
        self.conn.execute(
            "INSERT INTO lifecycle_events(session_id,event_type,occurred_at,details_json) VALUES (?,?,?,?)",
            (sid, "unexpected_exit_recovered", utc_iso(), json.dumps({'coverage_ended_at':now,'reason':'last confirmed timestamp; downtime excluded'})),
        )
        self.conn.commit()

    def get_setting(self, key: str, default: Any) -> Any:
        row = self.conn.execute("SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    def set_setting(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings(key,value_json,updated_at) VALUES (?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,updated_at=excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), utc_iso()),
        )
        self.conn.commit()

    def tasks(self, include_archived: bool = False) -> list[sqlite3.Row]:
        where = "" if include_archived else "WHERE active=1"
        return list(self.conn.execute(
            f"SELECT * FROM tasks {where} ORDER BY CASE task_group WHEN 'Core' THEN 0 ELSE 1 END,"
            "CASE WHEN built_in=1 THEN id ELSE 2147483647 END,name"
        ))

    @staticmethod
    def _valid_task_color(color: str) -> str:
        normalized = str(color or "").lower()
        allowed = {candidate.lower(): candidate for candidate in (*TASK_COLOR_PALETTE, *CORE_COLORS)}
        if normalized not in allowed:
            raise ValueError("Choose one of the available task colors.")
        return allowed[normalized]

    def add_task(self, name: str, color: str | None = None) -> int:
        name = " ".join(name.split()).strip()
        if not name:
            raise ValueError("Task name cannot be empty.")
        if color is None:
            custom_count = int(self.conn.execute(
                "SELECT count(*) FROM tasks WHERE built_in=0"
            ).fetchone()[0])
            color = TASK_COLOR_PALETTE[custom_count % len(TASK_COLOR_PALETTE)]
        color = self._valid_task_color(color)
        now = utc_iso()
        cur = self.conn.execute(
            "INSERT INTO tasks(name,task_group,built_in,color,created_at,updated_at) VALUES (?,'Others',0,?,?,?)",
            (name, color, now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_task(self, task_id: int, name: str, color: str) -> None:
        name = " ".join(name.split()).strip()
        if not name:
            raise ValueError("Task name cannot be empty.")
        color = self._valid_task_color(color)
        if not self.conn.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            raise ValueError("That task no longer exists.")
        self.conn.execute(
            "UPDATE tasks SET name=?,color=?,updated_at=? WHERE id=?",
            (name, color, utc_iso(), task_id),
        )
        self.conn.commit()

    def rename_task(self, task_id: int, name: str) -> None:
        name = " ".join(name.split()).strip()
        if not name:
            raise ValueError("Task name cannot be empty.")
        if not self.conn.execute("SELECT 1 FROM tasks WHERE id=?", (task_id,)).fetchone():
            raise ValueError("That task no longer exists.")
        self.conn.execute("UPDATE tasks SET name=?,updated_at=? WHERE id=?", (name, utc_iso(), task_id))
        self.conn.commit()

    def archive_task(self, task_id: int) -> None:
        self.conn.execute("UPDATE tasks SET active=0,updated_at=? WHERE id=? AND built_in=0", (utc_iso(), task_id))
        self.conn.commit()

    def start_session(self, interval_seconds: int, rating_seconds: int, task_id: int) -> int:
        now = utc_iso()
        offset, zone = local_context()
        cur = self.conn.execute(
            "INSERT INTO tracking_sessions(started_at,interval_seconds,rating_seconds,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?)",
            (now, interval_seconds, rating_seconds, offset, zone),
        )
        sid = int(cur.lastrowid)
        self.conn.execute(
            "INSERT INTO task_segments(session_id,task_id,started_at) VALUES (?,?,?)", (sid, task_id, now)
        )
        self.conn.execute(
            "INSERT INTO lifecycle_events(session_id,event_type,occurred_at) VALUES (?,?,?)", (sid, "session_started", now)
        )
        self.conn.commit()
        return sid

    def end_session(self, session_id: int, reason: str = "user_stopped") -> None:
        now = utc_iso()
        self.conn.execute("UPDATE tracking_sessions SET ended_at=?,end_reason=? WHERE id=? AND ended_at IS NULL", (now, reason, session_id))
        self.conn.execute("UPDATE task_segments SET ended_at=?,end_reason=? WHERE session_id=? AND ended_at IS NULL", (now, reason, session_id))
        self.conn.execute("UPDATE pause_events SET ended_at=? WHERE session_id=? AND ended_at IS NULL", (now, session_id))
        self.conn.execute("INSERT INTO lifecycle_events(session_id,event_type,occurred_at) VALUES (?,?,?)", (session_id, "session_ended", now))
        self.conn.commit()

    def switch_task(self, session_id: int, task_id: int) -> sqlite3.Row | None:
        now = utc_iso()
        old = self.conn.execute(
            "SELECT s.*,t.name task_name FROM task_segments s JOIN tasks t ON t.id=s.task_id WHERE s.session_id=? AND s.ended_at IS NULL",
            (session_id,),
        ).fetchone()
        if old and old["task_id"] == task_id:
            return None
        if old:
            self.conn.execute("UPDATE task_segments SET ended_at=?,end_reason='task_switched' WHERE id=?", (now, old["id"]))
        self.conn.execute("INSERT INTO task_segments(session_id,task_id,started_at) VALUES (?,?,?)", (session_id, task_id, now))
        self.conn.commit()
        return self.conn.execute(
            "SELECT s.*,t.name task_name FROM task_segments s JOIN tasks t ON t.id=s.task_id WHERE s.id=?",
            (old["id"],),
        ).fetchone() if old else None

    def add_checkpoint(self, session_id: int, scheduled_at: str, rating_due: bool) -> int:
        cur = self.conn.execute(
            "INSERT INTO timer_checkpoints(session_id,scheduled_at,rating_due) VALUES (?,?,?)",
            (session_id, scheduled_at, int(rating_due)),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def present_checkpoint(self, checkpoint_id: int) -> None:
        now = utc_iso()
        self.conn.execute("UPDATE timer_checkpoints SET presented_at=?,disposition='presented' WHERE id=?", (now, checkpoint_id))
        self.conn.commit()

    def resolve_checkpoint(self, checkpoint_id: int, disposition: str) -> None:
        now = utc_iso()
        row = self.conn.execute("SELECT presented_at FROM timer_checkpoints WHERE id=?", (checkpoint_id,)).fetchone()
        latency = None
        if row and row[0]:
            from .timeutil import parse_utc
            latency = (parse_utc(now) - parse_utc(row[0])).total_seconds()
        self.conn.execute(
            "UPDATE timer_checkpoints SET disposition=?,responded_at=?,response_latency_seconds=? WHERE id=?",
            (disposition, now, latency, checkpoint_id),
        )
        self.conn.commit()

    def add_check_in(self, session_id: int, start: str, end: str, note: str, focus: int | None, difficulty: int | None) -> int:
        now = utc_iso()
        offset, zone = local_context()
        cur = self.conn.execute(
            "INSERT INTO check_ins(session_id,window_start,window_end,note,focus_rating,difficulty_rating,created_at,updated_at,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (session_id, start, end, note.strip(), focus, difficulty, now, now, offset, zone),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def add_wrapup(self, segment_id: int, note: str) -> int | None:
        note = note.strip()
        if not note:
            return None
        now = utc_iso()
        cur = self.conn.execute(
            "INSERT INTO task_wrapups(segment_id,note,created_at,updated_at) VALUES (?,?,?,?)",
            (segment_id, note, now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def begin_pause(self, session_id: int, pause_type: str) -> int:
        cur = self.conn.execute(
            "INSERT INTO pause_events(session_id,started_at,pause_type) VALUES (?,?,?)", (session_id, utc_iso(), pause_type)
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def end_pause(self, pause_id: int) -> None:
        self.conn.execute("UPDATE pause_events SET ended_at=? WHERE id=? AND ended_at IS NULL", (utc_iso(), pause_id))
        self.conn.commit()

    def lifecycle(self, event_type: str, session_id: int | None = None, details: dict | None = None) -> None:
        self.conn.execute(
            "INSERT INTO lifecycle_events(session_id,event_type,occurred_at,details_json) VALUES (?,?,?,?)",
            (session_id, event_type, utc_iso(), json.dumps(details) if details else None),
        )
        self.conn.commit()

    def history(
        self, date_from: str = "", date_to: str = "", note_type: str = "All",
        task_id: int | None = None, focus: int | None = None, difficulty: int | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if note_type in ("All", "Session"):
            query = """
                SELECT ss.id,'Session' type,ss.started_at start_at,ss.ended_at end_at,
                       (SELECT group_concat(name, ', ') FROM (
                           SELECT DISTINCT t.name name FROM task_segments ts
                           JOIN tasks t ON t.id=ts.task_id WHERE ts.session_id=ss.id
                       )) task_names,
                       (SELECT count(*) FROM task_segments ts WHERE ts.session_id=ss.id) segment_count,
                       (SELECT count(*) FROM check_ins c WHERE c.session_id=ss.id) checkin_count,
                       ss.end_reason,NULL focus_rating,NULL difficulty_rating,
                       ss.started_at created_at,COALESCE(ss.ended_at,ss.started_at) updated_at
                FROM tracking_sessions ss WHERE 1=1
            """
            args: list[Any] = []
            if date_from:
                query += " AND substr(ss.started_at,1,10)>=?"; args.append(date_from)
            if date_to:
                query += " AND substr(ss.started_at,1,10)<=?"; args.append(date_to)
            if task_id:
                query += " AND EXISTS (SELECT 1 FROM task_segments ts WHERE ts.session_id=ss.id AND ts.task_id=?)"
                args.append(task_id)
            if focus or difficulty:
                query += " AND 0"
            for row in self.conn.execute(query, args):
                item = dict(row)
                state = "Active now" if not item["end_at"] else (item["end_reason"] or "ended").replace("_", " ").title()
                item["tasks"] = item.pop("task_names") or "No task"
                item["note"] = f"{item['segment_count']} segment(s) · {item['checkin_count']} check-in(s) · {state}"
                rows.append(item)
        if note_type in ("All", "Check-in"):
            query = """
                SELECT c.id,'Check-in' type,c.window_start start_at,c.window_end end_at,c.note,
                       c.focus_rating,c.difficulty_rating,c.created_at,c.updated_at,
                       (SELECT group_concat(name, ', ') FROM (
                           SELECT DISTINCT t.name name FROM task_segments s
                           JOIN tasks t ON t.id=s.task_id
                           WHERE s.session_id=c.session_id AND s.started_at<=c.window_end
                             AND COALESCE(s.ended_at,c.window_end)>=c.window_start
                       )) tasks
                FROM check_ins c WHERE 1=1
            """
            args = []
            if date_from:
                query += " AND substr(window_start,1,10)>=?"; args.append(date_from)
            if date_to:
                query += " AND substr(window_start,1,10)<=?"; args.append(date_to)
            if task_id:
                query += " AND EXISTS (SELECT 1 FROM task_segments s WHERE s.session_id=c.session_id AND s.task_id=? AND s.started_at<=c.window_end AND COALESCE(s.ended_at,c.window_end)>=c.window_start)"
                args.append(task_id)
            if focus:
                query += " AND focus_rating=?"; args.append(focus)
            if difficulty:
                query += " AND difficulty_rating=?"; args.append(difficulty)
            rows.extend(dict(r) for r in self.conn.execute(query, args))
        if note_type in ("All", "Task wrap-up"):
            query = "SELECT w.id,'Task wrap-up' type,s.started_at start_at,s.ended_at end_at,w.note,NULL focus_rating,NULL difficulty_rating,w.created_at,w.updated_at,t.name tasks FROM task_wrapups w JOIN task_segments s ON s.id=w.segment_id JOIN tasks t ON t.id=s.task_id WHERE 1=1"
            args = []
            if date_from:
                query += " AND substr(s.started_at,1,10)>=?"; args.append(date_from)
            if date_to:
                query += " AND substr(s.started_at,1,10)<=?"; args.append(date_to)
            if task_id:
                query += " AND s.task_id=?"; args.append(task_id)
            if focus or difficulty:
                query += " AND 0"
            rows.extend(dict(r) for r in self.conn.execute(query, args))
        return sorted(rows, key=lambda r: r["start_at"], reverse=True)

    def task_time_analytics(self, range_key: str = "7d", now_iso: str | None = None) -> dict[str, Any]:
        """Return active task time and a local-day heatmap derived from exact segments.

        Manual/sleep pauses are subtracted from task time. The heatmap always covers
        the latest twelve weeks so every task can be compared on the same grid.
        """
        now = parse_utc(now_iso) if now_iso else parse_utc(utc_iso())
        spans = {"24h": timedelta(hours=24), "7d": timedelta(days=7),
                 "30d": timedelta(days=30), "90d": timedelta(days=90)}
        range_start = now - spans.get(range_key, timedelta(days=36500))
        if range_key == "all":
            earliest = self.conn.execute("SELECT min(started_at) FROM tracking_sessions").fetchone()[0]
            range_start = parse_utc(earliest) if earliest else now

        pauses_by_session: dict[int, list[tuple[datetime, datetime]]] = {}
        for row in self.conn.execute("SELECT session_id,started_at,COALESCE(ended_at,?) ended_at FROM pause_events", (utc_iso(now),)):
            pauses_by_session.setdefault(int(row["session_id"]), []).append(
                (parse_utc(row["started_at"]), parse_utc(row["ended_at"]))
            )

        task_rows = [dict(row) for row in self.tasks(include_archived=True)]
        totals = {int(row["id"]): 0.0 for row in task_rows}
        daily: dict[int, dict[str, float]] = {int(row["id"]): {} for row in task_rows}
        heatmap_start_local = (now.astimezone().date() - timedelta(days=83))
        heatmap_start = datetime.combine(heatmap_start_local, datetime.min.time(), tzinfo=now.astimezone().tzinfo).astimezone(now.tzinfo)

        for row in self.conn.execute(
            "SELECT id,session_id,task_id,started_at,COALESCE(ended_at,?) ended_at FROM task_segments",
            (utc_iso(now),),
        ):
            start, end = parse_utc(row["started_at"]), min(parse_utc(row["ended_at"]), now)
            if end <= start:
                continue
            active_parts = [(start, end)]
            for pause_start, pause_end in pauses_by_session.get(int(row["session_id"]), []):
                next_parts: list[tuple[datetime, datetime]] = []
                for part_start, part_end in active_parts:
                    if pause_end <= part_start or pause_start >= part_end:
                        next_parts.append((part_start, part_end))
                    else:
                        if part_start < pause_start:
                            next_parts.append((part_start, min(pause_start, part_end)))
                        if pause_end < part_end:
                            next_parts.append((max(pause_end, part_start), part_end))
                active_parts = next_parts

            task_id = int(row["task_id"])
            for part_start, part_end in active_parts:
                clipped_start, clipped_end = max(part_start, range_start), min(part_end, now)
                if clipped_end > clipped_start:
                    totals[task_id] += (clipped_end - clipped_start).total_seconds()

                heat_start, heat_end = max(part_start, heatmap_start), min(part_end, now)
                cursor = heat_start
                while cursor < heat_end:
                    local_cursor = cursor.astimezone()
                    next_midnight_local = datetime.combine(
                        local_cursor.date() + timedelta(days=1), datetime.min.time(), tzinfo=local_cursor.tzinfo
                    )
                    boundary = min(heat_end, next_midnight_local.astimezone(cursor.tzinfo))
                    key = local_cursor.date().isoformat()
                    daily[task_id][key] = daily[task_id].get(key, 0.0) + (boundary - cursor).total_seconds()
                    cursor = boundary

        return {
            "range": range_key,
            "range_start": utc_iso(range_start),
            "range_end": utc_iso(now),
            "heatmap_start": heatmap_start_local.isoformat(),
            "heatmap_days": 84,
            "tasks": [
                {
                    "id": int(row["id"]), "name": row["name"], "group": row["task_group"],
                    "color": row["color"], "active": bool(row["active"]),
                    "seconds": round(totals[int(row["id"])]),
                    "days": {day: round(seconds) for day, seconds in daily[int(row["id"])].items()},
                }
                for row in task_rows
            ],
        }

    @staticmethod
    def _subtract_pauses(
        start: datetime, end: datetime, pauses: list[tuple[datetime, datetime]],
    ) -> list[tuple[datetime, datetime]]:
        parts = [(start, end)]
        for pause_start, pause_end in pauses:
            next_parts: list[tuple[datetime, datetime]] = []
            for part_start, part_end in parts:
                if pause_end <= part_start or pause_start >= part_end:
                    next_parts.append((part_start, part_end))
                    continue
                if part_start < pause_start:
                    next_parts.append((part_start, min(pause_start, part_end)))
                if pause_end < part_end:
                    next_parts.append((max(pause_end, part_start), part_end))
            parts = next_parts
        return parts

    def history_dates(self) -> list[str]:
        dates = {datetime.now().astimezone().date().isoformat()}
        now = parse_utc(utc_iso())
        for row in self.conn.execute("SELECT started_at,COALESCE(ended_at,?) ended_at FROM tracking_sessions", (utc_iso(now),)):
            cursor = parse_utc(row["started_at"]).astimezone().date()
            end = parse_utc(row["ended_at"]).astimezone().date()
            while cursor <= end:
                dates.add(cursor.isoformat())
                cursor += timedelta(days=1)
        return sorted(dates, reverse=True)

    def session_history(
        self, task_id: int | None = None, local_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return one human-facing row per tracking session.

        Check-ins and task wrap-ups remain normalized in SQLite for analysis,
        but are nested under their session instead of becoming timeline rows.
        """
        query = "SELECT * FROM tracking_sessions ss WHERE 1=1"
        args: list[Any] = []
        if local_date:
            day_start, day_end = local_day_bounds(local_date)
            query += " AND ss.started_at<? AND COALESCE(ss.ended_at,?)>?"
            args.extend((utc_iso(day_end), utc_iso(), utc_iso(day_start)))
        if task_id:
            query += " AND EXISTS (SELECT 1 FROM task_segments ts WHERE ts.session_id=ss.id AND ts.task_id=?)"
            args.append(task_id)
        query += " ORDER BY ss.started_at DESC"
        now = parse_utc(utc_iso())
        result: list[dict[str, Any]] = []
        for session in self.conn.execute(query, args):
            sid = int(session["id"])
            segments = [dict(row) for row in self.conn.execute(
                "SELECT s.id,s.task_id,s.started_at,s.ended_at,t.name task_name,t.task_group,t.color "
                "FROM task_segments s JOIN tasks t ON t.id=s.task_id "
                "WHERE s.session_id=? ORDER BY s.started_at", (sid,),
            )]
            pauses = [
                (parse_utc(row["started_at"]), parse_utc(row["ended_at"]) if row["ended_at"] else now)
                for row in self.conn.execute(
                    "SELECT started_at,ended_at FROM pause_events WHERE session_id=? ORDER BY started_at", (sid,),
                )
            ]
            active_seconds = 0.0
            for segment in segments:
                start = parse_utc(segment["started_at"])
                end = parse_utc(segment["ended_at"]) if segment["ended_at"] else now
                segment['active_seconds'] = sum(
                    (part_end - part_start).total_seconds()
                    for part_start, part_end in self._subtract_pauses(start, end, pauses)
                )
                active_seconds += segment['active_seconds']

            notes: list[dict[str, Any]] = []
            for row in self.conn.execute(
                "SELECT id,note,focus_rating,difficulty_rating,distraction_id,window_start start_at,window_end end_at,created_at,updated_at "
                "FROM check_ins WHERE session_id=? ORDER BY window_end", (sid,),
            ):
                item = dict(row); item["kind"] = "checkin"; notes.append(item)
            for row in self.conn.execute(
                "SELECT w.id,w.note,NULL focus_rating,NULL difficulty_rating,s.started_at start_at,s.ended_at end_at,w.created_at,w.updated_at "
                "FROM task_wrapups w JOIN task_segments s ON s.id=w.segment_id "
                "WHERE s.session_id=? ORDER BY w.created_at", (sid,),
            ):
                item = dict(row); item["kind"] = "wrapup"; notes.append(item)
            notes.sort(key=lambda item: item["created_at"])
            result.append({
                "id": sid, "started_at": session["started_at"], "ended_at": session["ended_at"],
                "end_reason": session["end_reason"],
                "created_at": session["started_at"],
                "updated_at": session["ended_at"] or session["started_at"],
                "active_seconds": round(active_seconds), "tasks": segments, "notes": notes,
            })
        return result

    def _record_history_revision(
        self, entity_type: str, entity_id: int, before: dict[str, Any], after: dict[str, Any],
    ) -> None:
        self.conn.execute(
            "INSERT INTO history_revisions(entity_type,entity_id,before_json,after_json,revised_at) VALUES (?,?,?,?,?)",
            (entity_type, entity_id, json.dumps(before, ensure_ascii=False),
             json.dumps(after, ensure_ascii=False), utc_iso()),
        )

    @staticmethod
    def _validate_period(started_at: str, ended_at: str) -> None:
        if parse_utc(ended_at) <= parse_utc(started_at):
            raise ValueError("End time must be after start time.")

    def update_session_times(self, session_id: int, started_at: str, ended_at: str) -> None:
        self._validate_period(started_at, ended_at)
        session = self.conn.execute("SELECT * FROM tracking_sessions WHERE id=?", (session_id,)).fetchone()
        if not session:
            raise ValueError("Session not found.")
        if session["ended_at"] is None:
            raise ValueError("End the active session before editing its time.")
        segments = self.conn.execute(
            "SELECT * FROM task_segments WHERE session_id=? ORDER BY started_at", (session_id,),
        ).fetchall()
        if not segments:
            raise ValueError("This session has no task periods to edit.")
        first_end = segments[0]["ended_at"] or ended_at
        last_start = segments[-1]["started_at"]
        if len(segments) > 1 and (
            parse_utc(started_at) >= parse_utc(first_end) or parse_utc(ended_at) <= parse_utc(last_start)
        ):
            raise ValueError("The new session bounds would invert one of its task periods.")
        before = {"session": dict(session), "segments": [dict(row) for row in segments]}
        self.conn.execute(
            "UPDATE tracking_sessions SET started_at=?,ended_at=? WHERE id=?",
            (started_at, ended_at, session_id),
        )
        self.conn.execute("UPDATE task_segments SET started_at=? WHERE id=?", (started_at, segments[0]["id"]))
        self.conn.execute("UPDATE task_segments SET ended_at=? WHERE id=?", (ended_at, segments[-1]["id"]))
        after_session = dict(self.conn.execute("SELECT * FROM tracking_sessions WHERE id=?", (session_id,)).fetchone())
        after_segments = [dict(row) for row in self.conn.execute(
            "SELECT * FROM task_segments WHERE session_id=? ORDER BY started_at", (session_id,),
        )]
        self._record_history_revision("session", session_id, before, {"session": after_session, "segments": after_segments})
        self.conn.commit()

    def update_segment(
        self, segment_id: int, task_id: int, started_at: str, ended_at: str,
    ) -> None:
        self._validate_period(started_at, ended_at)
        row = self.conn.execute(
            "SELECT s.*,ss.started_at session_start,ss.ended_at session_end "
            "FROM task_segments s JOIN tracking_sessions ss ON ss.id=s.session_id WHERE s.id=?",
            (segment_id,),
        ).fetchone()
        if not row:
            raise ValueError("Task period not found.")
        # Older minute-only editors must not turn an unchanged boundary into
        # an overlap by silently dropping its stored seconds/milliseconds.
        for field in ('started_at','ended_at'):
            submitted=started_at if field=='started_at' else ended_at
            if row[field] and parse_utc(submitted).second==0 and parse_utc(submitted).microsecond==0 and parse_utc(submitted).replace(second=0,microsecond=0)==parse_utc(row[field]).replace(second=0,microsecond=0):
                if field=='started_at': started_at=row[field]
                else: ended_at=row[field]
        if row["session_end"] is None or row["ended_at"] is None:
            raise ValueError("End the active session before editing its task periods.")
        if parse_utc(started_at) < parse_utc(row["session_start"]) or parse_utc(ended_at) > parse_utc(row["session_end"]):
            raise ValueError("Task periods must stay inside the session.")
        previous = self.conn.execute(
            "SELECT ended_at FROM task_segments WHERE session_id=? AND started_at<? ORDER BY started_at DESC LIMIT 1",
            (row["session_id"], row["started_at"]),
        ).fetchone()
        following = self.conn.execute(
            "SELECT started_at FROM task_segments WHERE session_id=? AND started_at>? ORDER BY started_at LIMIT 1",
            (row["session_id"], row["started_at"]),
        ).fetchone()
        if previous and previous[0] and parse_utc(started_at) < parse_utc(previous[0]):
            raise ValueError("Task periods cannot overlap.")
        if following and parse_utc(ended_at) > parse_utc(following[0]):
            raise ValueError("Task periods cannot overlap.")
        before = dict(row)
        self.conn.execute(
            "UPDATE task_segments SET task_id=?,started_at=?,ended_at=? WHERE id=?",
            (task_id, started_at, ended_at, segment_id),
        )
        after = dict(self.conn.execute("SELECT * FROM task_segments WHERE id=?", (segment_id,)).fetchone())
        self._record_history_revision("task_segment", segment_id, before, after)
        self.conn.commit()

    def add_manual_session(
        self, started_at: str, ended_at: str, task_id: int, note: str = "",
        focus: int | None = None, difficulty: int | None = None,
    ) -> int:
        self._validate_period(started_at, ended_at)
        offset, zone = local_context(parse_utc(started_at))
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO tracking_sessions(started_at,ended_at,end_reason,interval_seconds,rating_seconds,utc_offset_minutes,timezone_name) VALUES (?,?, 'manual_entry',1800,5400,?,?)",
                (started_at, ended_at, offset, zone),
            )
            session_id = int(cur.lastrowid)
            self.conn.execute(
                "INSERT INTO task_segments(session_id,task_id,started_at,ended_at,end_reason) VALUES (?,?,?,?, 'manual_entry')",
                (session_id, task_id, started_at, ended_at),
            )
            if note.strip() or focus is not None or difficulty is not None:
                now = utc_iso()
                self.conn.execute(
                    "INSERT INTO check_ins(session_id,window_start,window_end,note,focus_rating,difficulty_rating,trigger,created_at,updated_at,utc_offset_minutes,timezone_name) VALUES (?,?,?,?,?,?,'manual',?,?,?,?)",
                    (session_id, started_at, ended_at, note.strip(), focus, difficulty,
                     now, now, offset, zone),
                )
            self.conn.execute(
                "INSERT INTO lifecycle_events(session_id,event_type,occurred_at) VALUES (?,'manual_session_added',?)",
                (session_id, utc_iso()),
            )
        return session_id

    def day_timeline(self, local_date: str | None = None) -> dict[str, Any]:
        local_zone = datetime.now().astimezone().tzinfo
        chosen = date.fromisoformat(local_date) if local_date else datetime.now().astimezone().date()
        local_start = datetime.combine(chosen, datetime_time.min, tzinfo=local_zone)
        local_end = datetime.combine(chosen + timedelta(days=1), datetime_time.min, tzinfo=local_zone)
        utc_start, utc_end = local_start.astimezone(), local_end.astimezone()
        pauses_by_session: dict[int, list[tuple[datetime, datetime]]] = {}
        for row in self.conn.execute(
            "SELECT session_id,started_at,COALESCE(ended_at,?) ended_at FROM pause_events "
            "WHERE started_at<? AND COALESCE(ended_at,?)>?",
            (utc_iso(), utc_iso(utc_end), utc_iso(), utc_iso(utc_start)),
        ):
            pauses_by_session.setdefault(int(row["session_id"]), []).append(
                (parse_utc(row["started_at"]), parse_utc(row["ended_at"]))
            )
        segments: list[dict[str, Any]] = []
        total = 0.0
        for row in self.conn.execute(
            "SELECT s.session_id,s.task_id,s.started_at,COALESCE(s.ended_at,?) ended_at,t.name,t.task_group,t.color "
            "FROM task_segments s JOIN tasks t ON t.id=s.task_id "
            "WHERE s.started_at<? AND COALESCE(s.ended_at,?)>? ORDER BY s.started_at",
            (utc_iso(), utc_iso(utc_end), utc_iso(), utc_iso(utc_start)),
        ):
            start = max(parse_utc(row["started_at"]), utc_start)
            end = min(parse_utc(row["ended_at"]), utc_end)
            for part_start, part_end in self._subtract_pauses(
                start, end, pauses_by_session.get(int(row["session_id"]), []),
            ):
                start_local, end_local = part_start.astimezone(local_zone), part_end.astimezone(local_zone)
                start_clock = start_local.hour * 3600 + start_local.minute * 60 + start_local.second
                end_clock = 86400 if part_end >= utc_end else end_local.hour * 3600 + end_local.minute * 60 + end_local.second
                seconds = (part_end - part_start).total_seconds(); total += seconds
                segments.append({
                    "task_id": int(row["task_id"]), "name": row["name"], "group": row["task_group"],
                    "color": row["color"],
                    "start_seconds": start_clock, "end_seconds": end_clock,
                    "started_at": utc_iso(part_start), "ended_at": utc_iso(part_end), "seconds": round(seconds),
                })
        return {"date": chosen.isoformat(), "total_seconds": round(total), "segments": segments}

    def update_wrapup(self, wrapup_id: int, note: str) -> None:
        self.conn.execute(
            "UPDATE task_wrapups SET note=?,updated_at=? WHERE id=?", (note.strip(), utc_iso(), wrapup_id),
        )
        self.conn.commit()

    def update_check_in(
        self, check_in_id: int, note: str, focus: int | None, difficulty: int | None,
        window_start: str | None = None, window_end: str | None = None,
    ) -> None:
        old = self.conn.execute("SELECT * FROM check_ins WHERE id=?", (check_in_id,)).fetchone()
        if not old:
            raise ValueError("Check-in not found.")
        new_start = window_start or old["window_start"]
        new_end = window_end or old["window_end"]
        if parse_utc(new_end) < parse_utc(new_start):
            raise ValueError('End time cannot be before start time.')
        now = utc_iso()
        self.conn.execute(
            "INSERT INTO check_in_revisions(check_in_id,previous_note,previous_focus_rating,previous_difficulty_rating,revised_at) VALUES (?,?,?,?,?)",
            (check_in_id, old["note"], old["focus_rating"], old["difficulty_rating"], now),
        )
        self.conn.execute(
            "UPDATE check_ins SET note=?,focus_rating=?,difficulty_rating=?,window_start=?,window_end=?,updated_at=? WHERE id=?",
            (note.strip(), focus, difficulty, new_start, new_end, now, check_in_id),
        )
        if focus is None or focus == 5:
            self.conn.execute('UPDATE check_ins SET distraction_id=NULL WHERE id=?',(check_in_id,))
        after = dict(self.conn.execute("SELECT * FROM check_ins WHERE id=?", (check_in_id,)).fetchone())
        self._record_history_revision("check_in", check_in_id, dict(old), after)
        self.conn.commit()
