from __future__ import annotations

import csv
import json
from pathlib import Path

from .database import FocusDatabase


EXPORT_TABLES = (
    "tracking_sessions",
    "tasks",
    "task_segments",
    "timer_checkpoints",
    "check_ins",
    "task_wrapups",
    "pause_events",
    "lifecycle_events",
    "check_in_revisions",
    "history_revisions",
    "distractions",
    "jots",
    "shop_days",
    "session_reflections",
)


def export_data(db: FocusDatabase, destination: Path, date_from: str = "", date_to: str = "") -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    jsonl_path = destination / "focus_timer_export.jsonl"
    with jsonl_path.open("w", encoding="utf-8", newline="\n") as jsonl:
        for table in EXPORT_TABLES:
            rows = db.conn.execute(f"SELECT * FROM {table}").fetchall()
            if table == 'session_reflections' and (date_from or date_to):
                segment_starts = dict(db.conn.execute('SELECT id,started_at FROM task_segments'))
                records = [dict(row) for row in rows if _in_range(
                    {'started_at':segment_starts[row['segment_id']]}, date_from, date_to)]
            else:
                records = [dict(row) for row in rows if _in_range(dict(row), date_from, date_to)]
            csv_path = destination / f"{table}.csv"
            fields = list(records[0]) if records else [c[1] for c in db.conn.execute(f"PRAGMA table_info({table})")]
            with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fields)
                writer.writeheader()
                writer.writerows(records)
            for record in records:
                jsonl.write(json.dumps({"record_type": table, **record}, ensure_ascii=False) + "\n")
    return jsonl_path


def _in_range(record: dict, date_from: str, date_to: str) -> bool:
    timestamp = next(
        (record.get(k) for k in ("started_at", "window_start", "scheduled_at", "occurred_at", "created_at") if record.get(k)),
        None,
    )
    if not timestamp:
        return True
    date = timestamp[:10]
    return (not date_from or date >= date_from) and (not date_to or date <= date_to)
