from __future__ import annotations

import ctypes
from datetime import datetime
import json
import logging
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from typing import Any

import webview

from .database import FocusDatabase, TASK_COLOR_PALETTE
from .exporter import export_data
from .timer import ActiveTimer
from .prediction import PREDICTION_SECONDS, save_prediction, save_outcome, reflection
from .timeutil import (
    format_local, format_period, format_period_with_date, local_input_to_utc,
    parse_utc, trim_words, utc_iso,
)
from .windows import (
    NativeWindowsBridge, SingleInstance, apply_rounded_window, apply_app_icon, show_main_window,
    set_startup_enabled, window_work_area,
)

NOTE_WORD_LIMIT = 250
DEFAULT_MINI_SIZE = 180
CHECKIN_WIDTH = 328
CHECKIN_HEIGHT = 240
CHECKIN_SIMPLE_HEIGHT = 178


def duration_text(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _geometry(value: Any, default: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    if isinstance(value, dict):
        try:
            return tuple(int(value[k]) for k in ("width", "height", "x", "y"))  # type: ignore[return-value]
        except (KeyError, TypeError, ValueError):
            return default
    if isinstance(value, str):
        match = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", value)
        if match:
            return tuple(map(int, match.groups()))  # type: ignore[return-value]
    return default


def _ui_file(name: str) -> str:
    # A plain local path tells pywebview to serve the whole UI directory from
    # its private loopback server, which also makes sibling CSS/JS reliable.
    return str(Path(__file__).resolve().parent / "ui" / name)


def _visible_mini_geometry(geometry, work_area):
    """Keep the whole compact timer reachable after display/scale changes."""
    width,height,x,y=geometry
    left,top,right,bottom=work_area
    side=width if 160<=width<=600 and abs(width-height)<=24 else DEFAULT_MINI_SIZE
    side=min(side,right-left,bottom-top)
    return side,side,max(left,min(x,right-side)),max(top,min(y,bottom-side))


def _anchored_popup_position(
    current: tuple[int, int, int, int], target: tuple[int, int],
    work_area: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Expand toward the monitor center while preserving the nearest edges."""
    width, height, x, y = current
    target_width, target_height = target
    left, top, right, bottom = work_area
    if x + width / 2 <= (left + right) / 2:
        target_x = x
    else:
        target_x = x + width - target_width
    if y + height / 2 <= (top + bottom) / 2:
        target_y = y
    else:
        target_y = y + height - target_height
    target_x = max(left, min(target_x, right - target_width))
    target_y = max(top, min(target_y, bottom - target_height))
    return round(target_x), round(target_y)


class FocusTimerController:
    """Thread-safe application core shared by the two WebView2 windows."""

    def __init__(self, db: FocusDatabase) -> None:
        self.db = db
        self.timer = ActiveTimer()
        self.lock = threading.RLock()
        self.session_id: int | None = None
        self.pause_id: int | None = None
        self.last_checkin_at: str | None = None
        self.current_checkpoint_id: int | None = None
        self.current_rating_due = False
        self.panel: dict[str, Any] | None = None
        self.wrapup_segment: dict[str, Any] | None = None
        self.queued_wrapups: list[dict[str, Any]] = []
        self.pending_prediction: dict[str, Any] | None = None
        self._prediction_timer: threading.Timer | None = None
        self._panel_timer: threading.Timer | None = None
        self._shape_timer: threading.Timer | None = None
        self._shape_lock = threading.Lock()
        self._closing = False
        self._exit_ready = False
        self._exit_requested = threading.Event()
        self._mini_hidden = False
        self._window_mode = 'dashboard'
        self._ready = {"mini": False, "dashboard": False}
        self.bridge: NativeWindowsBridge | None = None
        self.mini: webview.Window | None = None
        self.dashboard: webview.Window | None = None

        old_minutes = int(db.get_setting("interval_minutes", 30))
        self.configured_interval_seconds = max(1, int(db.get_setting("interval_seconds", old_minutes * 60)))
        self.rating_minutes = max(1, int(db.get_setting("rating_minutes", 90)))
        self.always_on_top = bool(db.get_setting("always_on_top", True))
        self.startup_enabled = bool(db.get_setting("startup_enabled", True))
        self.current_task_id = int(db.get_setting("current_task_id", 1))

    def attach_windows(self, mini: webview.Window, dashboard: webview.Window) -> None:
        self.mini, self.dashboard = mini, dashboard
        mini.events.loaded += lambda: self._window_loaded("mini")
        dashboard.events.loaded += lambda: self._window_loaded("dashboard")
        mini.events.resized += self._mini_resized
        mini.events.closing += self._mini_closing
        dashboard.events.closing += self._dashboard_closing

    def started(self) -> None:
        for window in (self.mini, self.dashboard):
            apply_app_icon(window)
        self.bridge = NativeWindowsBridge(
            lambda fn: fn(), self.show_mini, self.quit_app,
            self.on_suspend, self.on_resume, self.on_shutdown, self.on_lock,
        )
        self.db.lifecycle("app_started")
        if self.startup_enabled and getattr(__import__("sys"), "frozen", False):
            try:
                set_startup_enabled(True)
            except OSError:
                pass
        threading.Thread(target=self._tick_loop, name="FocusTimerClock", daemon=True).start()
        self.show_dashboard("today")

    def _window_loaded(self, name: str) -> None:
        self._ready[name] = True
        if name == "mini":
            # WinForms applies the frameless style after assigning the initial
            # size. Reapplying it once loaded makes the client area a true
            # square instead of retaining the old title-bar inset.
            if self.mini:
                self.mini.resize(self.mini.width, self.mini.height)
            self._queue_mini_shape(0)
            # WebView2's transparent-window initialization can show the mini
            # after our first hide. Reassert the selected startup view once
            # navigation has finished, without stealing focus.
            if self._window_mode != 'mini':
                self.mini.hide()
        self.push_state(name)

    def _mini_resized(self, _width: int, _height: int) -> None:
        self._queue_mini_shape()

    def _queue_mini_shape(self, delay: float = .035) -> None:
        """Debounce native corner clipping while the mini window is resized."""
        if not self.mini:
            return
        with self._shape_lock:
            if self._shape_timer:
                self._shape_timer.cancel()
            self._shape_timer = threading.Timer(delay, self._apply_mini_shape)
            self._shape_timer.daemon = True
            self._shape_timer.start()

    def _apply_mini_shape(self) -> None:
        if self.mini:
            apply_rounded_window(self.mini, 20)

    def _mini_closing(self) -> bool:
        if self._closing:
            return True
        self.hide_to_tray()
        return False

    def _dashboard_closing(self) -> bool:
        if self._exit_ready:
            return True
        # FormClosing runs on the Windows UI thread. Never wait here for the
        # controller lock: the clock may hold it while waiting for evaluate_js.
        if not self._exit_requested.is_set():
            self._exit_requested.set()
            threading.Thread(target=self.quit_app,name='ShuchuExit',daemon=True).start()
        return False

    def _save_window_geometry(
        self, key: str, window: webview.Window | None, *, force: bool = False,
    ) -> None:
        if window and not (key == "floating" and self.panel and not force):
            native=getattr(window,'native',None)
            if native is not None and (str(native.WindowState) != 'Normal' or not native.Visible):
                return  # Never persist Windows' minimized sentinel coordinates.
            bounds=(window.width,window.height,window.x,window.y)
            if key=='floating':
                bounds=_visible_mini_geometry(bounds,window_work_area(window))
            self.db.set_setting(f"{key}_geometry",dict(zip(('width','height','x','y'),bounds)))

    def _tasks(self) -> list[dict[str, Any]]:
        return [
            {"id": int(row["id"]), "name": row["name"], "group": row["task_group"],
             "built_in": bool(row["built_in"]), "active": bool(row["active"]),
             "color": row["color"], "timing_mode": row['timing_mode']}
            for row in self.db.tasks()
        ]

    def get_state(self) -> dict[str, Any]:
        with self.lock:
            tasks = self._tasks()
            current = next((task for task in tasks if task["id"] == self.current_task_id), tasks[0])
            if current["id"] != self.current_task_id:
                self.current_task_id = current["id"]
            remaining = self.timer.remaining if self.timer.running else self.configured_interval_seconds
            if not self.timer.running and current['timing_mode']=='stopwatch':
                remaining = 0
            if not self.timer.running:
                status = "Ready when you are"
            elif self.timer.paused:
                status = "Paused · time excluded"
            else:
                status = "In focus · timer keeps rolling"
            return {
                "running": self.timer.running, "paused": self.timer.paused,
                "remaining": remaining,
                "timing_mode": current['timing_mode'],
                "interval_seconds": self.timer.interval_seconds if self.timer.running else self.configured_interval_seconds,
                "configured_interval_seconds": self.configured_interval_seconds,
                "status": status, "session_id": self.session_id,
                "current_task_id": self.current_task_id, "current_task": current, "tasks": tasks,
                "rating_minutes": self.rating_minutes, "always_on_top": self.always_on_top,
                "startup_enabled": self.startup_enabled, "panel": self.panel,
                "task_color_palette": list(TASK_COLOR_PALETTE),
                "database_path": str(self.db.path),
                "distractions": [dict(r) for r in self.db.conn.execute('SELECT * FROM distractions WHERE active=1 ORDER BY id')],
            }

    def push_state(self, target: str | None = None) -> None:
        payload = json.dumps(self.get_state(), ensure_ascii=False).replace("</", "<\\/")
        names = (target,) if target else ("mini", "dashboard")
        for name in names:
            window = self.mini if name == "mini" else self.dashboard
            if window and self._ready[name]:
                try:
                    window.evaluate_js(f"window.appUpdate({payload})")
                except Exception:
                    pass

    def set_duration(self, seconds: int) -> dict[str, Any]:
        with self.lock:
            self.configured_interval_seconds = max(1, int(seconds))
            self.db.set_setting("interval_seconds", self.configured_interval_seconds)
            self.timer.set_interval(self.configured_interval_seconds)
            self.push_state()
            return self.get_state()

    def toggle_session(self) -> None:
        with self.lock:
            if self.timer.running:
                self.stop_session()
            else:
                self.start_session()

    def mini_toggle(self) -> dict[str, Any]:
        with self.lock:
            if not self.timer.running:
                self.start_session()
            else:
                self.pause_resume()
            return self.get_state()

    def start_session(self) -> None:
        with self.lock:
            if self.timer.running:
                return
            rating_seconds = self.rating_minutes * 60
            self.session_id = self.db.start_session(
                self.configured_interval_seconds, rating_seconds, self.current_task_id
            )
            row = self.db.conn.execute(
                "SELECT started_at FROM tracking_sessions WHERE id=?", (self.session_id,)
            ).fetchone()
            self.last_checkin_at = row[0]
            self.timer.start(self.configured_interval_seconds, rating_seconds)
            mode=self.db.conn.execute('SELECT timing_mode FROM tasks WHERE id=?',(self.current_task_id,)).fetchone()[0]
            self.timer.set_mode(mode, reset=True)
            self._last_tick_mono=time.monotonic()
            self._last_tick_active=0.0
            self._last_tick_at=utc_iso()
            self._write_heartbeat()
            self._begin_prediction()
            self.push_state()

    def stop_session(self, reason: str = "user_stopped") -> dict[str, Any]:
        with self.lock:
            if not self.timer.running:
                return self.get_state()
            if self.session_id:
                segment = self.db.conn.execute(
                    'SELECT s.*,t.name task_name FROM task_segments s JOIN tasks t ON t.id=s.task_id '
                    'WHERE s.session_id=? AND s.ended_at IS NULL', (self.session_id,),
                ).fetchone()
                self.db.end_session(self.session_id, reason)
            else:
                segment = None
            self._cancel_prediction()
            if self.current_checkpoint_id:
                self.db.resolve_checkpoint(self.current_checkpoint_id, 'deferred')
            self.timer.stop()
            self.session_id = self.pause_id = self.current_checkpoint_id = None
            self.current_rating_due = False
            self.last_checkin_at = None
            if not self.panel or self.panel['mode'] not in ('jot', 'wrapup'):
                self._close_panel(False)
            if segment and reason in ('user_stopped', 'shop_closed'):
                ended = self.db.conn.execute(
                    'SELECT s.*,t.name task_name FROM task_segments s JOIN tasks t ON t.id=s.task_id WHERE s.id=?',
                    (segment['id'],),
                ).fetchone()
                self._show_wrapup(dict(ended))
            self.push_state()
            return self.get_state()

    def pause_resume(self) -> dict[str, Any]:
        with self.lock:
            if not self.session_id:
                return self.get_state()
            if self.timer.paused:
                if self.timer.resume():
                    if self.pause_id:
                        self.db.end_pause(self.pause_id)
                    self.pause_id = None
            elif self.timer.pause(False):
                self.pause_id = self.db.begin_pause(self.session_id, "manual")
            self.push_state()
            return self.get_state()

    def select_task(self, task_id: int) -> None:
        with self.lock:
            if task_id == self.current_task_id:
                return
            old = self.db.switch_task(self.session_id, task_id) if self.session_id else None
            self._cancel_prediction()
            if self.panel and self.panel['mode'] == 'prediction':
                self._close_panel(False)
            self.current_task_id = int(task_id)
            mode=self.db.conn.execute('SELECT timing_mode FROM tasks WHERE id=?',(task_id,)).fetchone()[0]
            self.timer.set_mode(mode, reset=mode=='stopwatch')
            self.db.set_setting("current_task_id", self.current_task_id)
            if old:
                old_dict = dict(old)
                self._show_wrapup(old_dict)
                self._begin_prediction()
            self.push_state()

    def _begin_prediction(self) -> None:
        if not self.session_id:
            return
        segment = self.db.conn.execute(
            'SELECT s.*,t.name task_name FROM task_segments s JOIN tasks t ON t.id=s.task_id '
            'WHERE s.session_id=? AND s.ended_at IS NULL', (self.session_id,),
        ).fetchone()
        if not segment:
            return
        self.pending_prediction = dict(segment)
        remaining = max(0, PREDICTION_SECONDS-(parse_utc(utc_iso())-parse_utc(segment['started_at'])).total_seconds())
        self._prediction_timer = threading.Timer(remaining, lambda: self._expire_prediction(segment['id']))
        self._prediction_timer.daemon = True
        self._prediction_timer.start()
        if not self.panel:
            self._show_prediction()

    def _cancel_prediction(self) -> None:
        if self._prediction_timer:
            self._prediction_timer.cancel()
            self._prediction_timer = None
        self.pending_prediction = None
        previous = getattr(self, '_jot_previous', None)
        if previous and previous.get('mode') == 'prediction':
            self._jot_previous = None

    def _show_prediction(self) -> None:
        segment = self.pending_prediction
        if not segment:
            return
        self.panel = {'mode':'prediction', 'title':'Before you begin',
                      'period':segment['task_name']+' · Already tracking',
                      'segment_id':segment['id'], 'draft_key':f"prediction-{segment['id']}", 'rating_due':False}
        self._expand_mini()
        self.push_state('mini')

    def _expire_prediction(self, segment_id: int) -> None:
        with self.lock:
            if self._closing or not self.pending_prediction or self.pending_prediction['id'] != segment_id:
                return
            self._cancel_prediction()
            if self.panel and self.panel['mode'] == 'prediction':
                self._close_panel(True)
                self.push_state()

    def save_prediction(self, segment_id, target='', expected=None):
        with self.lock:
            if not self.panel or self.panel['mode'] != 'prediction' or self.panel['segment_id'] != segment_id:
                return {'error':'This prediction is no longer open.'}
            try:
                save_prediction(self.db, segment_id, target, expected)
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {'error':str(exc)}
            self._cancel_prediction()
            self._close_panel(True)
            self.push_state()
            return {'ok':True}

    def save_reflection_outcome(self, segment_id, values, note=''):
        with self.lock:
            if not self.panel or self.panel['mode'] != 'wrapup' or self.panel['segment_id'] != segment_id:
                return {'error':'This wrap-up is no longer open.'}
            try:
                save_outcome(self.db, segment_id, values or {})
                if str(note).strip():
                    self.db.add_wrapup(segment_id, trim_words(note, NOTE_WORD_LIMIT)[0])
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {'error':str(exc)}
            self._close_panel(True)
            self.push_state()
            return {'ok':True}

    def resize_reflection(self, segment_id, height):
        with self.lock:
            if not self.mini or not self.panel or self.panel.get('segment_id') != segment_id:
                return
            if self.panel['mode'] not in ('prediction', 'wrapup'):
                return
            area = window_work_area(self.mini)
            target = (CHECKIN_WIDTH, min(max(200, int(height)), 560, area[3]-area[1]))
            current = (self.mini.width, self.mini.height, self.mini.x, self.mini.y)
            x,y = _anchored_popup_position(current, target, area)
            self.mini.resize(*target)
            self.mini.move(x,y)
            self._queue_mini_shape()

    def get_reflection_history(self, local_date=None):
        with self.lock:
            rows = self.db.conn.execute(
                'SELECT r.*,s.started_at,s.ended_at,s.session_id,s.task_id,t.name task_name,t.color '
                'FROM session_reflections r JOIN task_segments s ON s.id=r.segment_id '
                'JOIN tasks t ON t.id=s.task_id ORDER BY s.started_at DESC'
            ).fetchall()
            return [{**dict(r),'feelings':json.loads(r['feelings_json'] or '[]')}
                    for r in rows if not local_date or parse_utc(r['started_at']).astimezone().date().isoformat()==local_date]

    def add_task(self, name: str, color: str | None = None, timing_mode='timer') -> dict[str, Any]:
        with self.lock:
            try:
                if timing_mode not in ('timer','stopwatch'): raise ValueError('Choose timer or stopwatch')
                task_id = self.db.add_task(name, color)
                with self.db.conn:
                    self.db.conn.execute('UPDATE tasks SET timing_mode=? WHERE id=?',(timing_mode,task_id))
                self.select_task(task_id)
                return {"id": task_id}
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {"error": str(exc)}

    def update_task(self, task_id: int, name: str, color: str, timing_mode='timer') -> dict[str, Any]:
        with self.lock:
            try:
                if timing_mode not in ('timer','stopwatch'): raise ValueError('Choose timer or stopwatch')
                self.db.update_task(task_id, name, color)
                with self.db.conn:
                    self.db.conn.execute('UPDATE tasks SET timing_mode=? WHERE id=?',(timing_mode,task_id))
                if task_id==self.current_task_id: self.timer.set_mode(timing_mode)
                self.push_state()
                return {"ok": True}
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {"error": str(exc)}

    def rename_task(self, task_id: int, name: str) -> dict[str, Any]:
        with self.lock:
            try:
                self.db.rename_task(task_id, name)
                self.push_state()
                return {"ok": True}
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {"error": str(exc)}

    def archive_task(self, task_id: int) -> dict[str, Any]:
        with self.lock:
            self.db.archive_task(task_id)
            self.push_state()
            return {"ok": True}

    def _tick_loop(self) -> None:
        while not self._closing:
            with self.lock:
                if self._closing:
                    break
                if self.timer.running:
                    stamp=time.monotonic()
                    if stamp-getattr(self,'_last_tick_mono',stamp)>15 and not self.timer.paused:
                        self.timer.pause(True)
                        self.timer.accumulated_active=getattr(self,'_last_tick_active',self.timer.accumulated_active)
                        self.pause_id=self.db.begin_pause(self.session_id,'sleep')
                        with self.db.conn:
                            self.db.conn.execute('UPDATE pause_events SET started_at=? WHERE id=?',(getattr(self,'_last_tick_at',utc_iso()),self.pause_id))
                        self.db.lifecycle('unobserved_gap_paused',self.session_id)
                    self._last_tick_mono=stamp
                    self._last_tick_at=utc_iso()
                    self._last_tick_active=self.timer.active_elapsed
                    if time.monotonic()-getattr(self,'_last_heartbeat_mono',0)>5:
                        self._write_heartbeat()
                    due_items = self.timer.tick()
                    for due in due_items:
                        self._checkpoint_due(due.rating_due)
                    self.push_state()
            time.sleep(.25)

    def _write_heartbeat(self):
        if self.session_id:
            self.db.set_setting('tracking_heartbeat',{'session_id':self.session_id,'at':utc_iso()})
            self._last_heartbeat_mono=time.monotonic()

    def _checkpoint_due(self, rating_due: bool) -> None:
        if not self.session_id:
            return
        if self.current_checkpoint_id:
            self.db.resolve_checkpoint(self.current_checkpoint_id, "timed_out")
        checkpoint = self.db.add_checkpoint(self.session_id, utc_iso(), rating_due)
        self.current_checkpoint_id = checkpoint
        self.current_rating_due = self.current_rating_due or rating_due
        if self.panel and (self.panel['mode'] in ('jot', 'prediction', 'wrapup') or getattr(self,'_panel_editing',False)):
            return
        if self._mini_hidden:
            if self.bridge:
                self.bridge.notify("How are we doing?", "A check-in is ready. The timer is still running.")
        else:
            self._show_periodic(checkpoint)

    def _show_periodic(self, checkpoint_id: int) -> None:
        if not self.session_id:
            return
        end = utc_iso()
        self.panel = {
            "mode": "periodic", "title": "How are we doing?",
            "draft_key": f'checkin-{self.session_id}',
            "period": f"Since your last check-in · {format_period(self.last_checkin_at or end, end)}",
            "rating_due": self.current_rating_due,
        }
        self.db.present_checkpoint(checkpoint_id)
        self._expand_mini()
        self._schedule_panel_timeout(checkpoint_id)
        self.push_state("mini")

    def _show_wrapup(self, segment: dict[str, Any]) -> None:
        if self.panel:
            if not any(s['id'] == segment['id'] for s in self.queued_wrapups):
                self.queued_wrapups.append(segment)
            return
        self.wrapup_segment = segment
        self.panel = {
            "mode": "wrapup", "title": f"Wrap up {segment['task_name']}?",
            "draft_key": f"wrapup-{segment['id']}",
            "segment_id": segment['id'], "reflection": reflection(self.db, segment['id']),
            "period": format_period(segment['started_at'], segment['ended_at']),
            "task_color": self.db.conn.execute('SELECT color FROM tasks WHERE id=?', (segment['task_id'],)).fetchone()[0],
            "rating_due": False,
        }
        self._expand_mini()
        self.push_state("mini")

    def _schedule_panel_timeout(self, checkpoint_id: int) -> None:
        if self._panel_timer:
            self._panel_timer.cancel()
        self._panel_timer = threading.Timer(600, lambda: self._timeout_panel(checkpoint_id))
        self._panel_timer.daemon = True
        self._panel_timer.start()

    def _timeout_panel(self, checkpoint_id: int) -> None:
        with self.lock:
            if self.current_checkpoint_id == checkpoint_id and self.panel and self.panel["mode"] == "periodic":
                if getattr(self,'_panel_editing',False):
                    self._schedule_panel_timeout(checkpoint_id)
                    return
                self.db.resolve_checkpoint(checkpoint_id, "timed_out")
                self.current_checkpoint_id = None
                self._close_panel(True)
                self.push_state()

    def panel_activity(self, editing=False):
        with self.lock:
            self._panel_editing=bool(editing)
            if self.current_checkpoint_id and self.panel and self.panel['mode']=='periodic':
                self._schedule_panel_timeout(self.current_checkpoint_id)

    def dismiss_panel(self) -> None:
        with self.lock:
            if self.panel and self.panel['mode'] == 'jot':
                self._finish_jot()
                return
            if self.panel and self.panel['mode'] == 'prediction':
                self._cancel_prediction()
            if self.panel and self.panel["mode"] == "periodic" and self.current_checkpoint_id:
                self.db.resolve_checkpoint(self.current_checkpoint_id, "deferred")
                self.current_checkpoint_id = None
            self._close_panel(True)
            self.push_state()

    def save_panel(self, note: str, focus: int | None, difficulty: int | None, distraction_id=None) -> dict[str, Any]:
        with self.lock:
            note, count = trim_words(note or "", NOTE_WORD_LIMIT)
            if self.panel and self.panel["mode"] == "wrapup":
                if note and self.wrapup_segment:
                    self.db.add_wrapup(int(self.wrapup_segment["id"]), note)
                self._close_panel(True)
                self.push_state()
                return {"ok": True, "words": count}
            if not self.session_id:
                return {"error": "No active session"}
            # The cadence controls both visibility and acceptance. This keeps
            # ordinary checkpoints lightweight and avoids accidental ratings
            # from stale UI state.
            ratings_due = bool(self.panel and self.panel.get("rating_due"))
            focus_value = int(focus) if ratings_due and focus else None
            difficulty_value = int(difficulty) if ratings_due and difficulty else None
            if not note and focus_value is None and difficulty_value is None:
                self.dismiss_panel()
                return {"ok": True, "words": 0}
            end = utc_iso()
            checkin_id = self.db.add_check_in(
                self.session_id, self.last_checkin_at or end, end,
                note, focus_value, difficulty_value,
            )
            if focus_value is not None and focus_value < 5 and distraction_id:
                with self.db.conn:
                    self.db.conn.execute('UPDATE check_ins SET distraction_id=? WHERE id=?', (int(distraction_id),checkin_id))
            self.last_checkin_at = end
            if self.current_checkpoint_id:
                self.db.resolve_checkpoint(self.current_checkpoint_id, "submitted")
            self.current_checkpoint_id = None
            self.current_rating_due = False
            self._close_panel(True)
            self.push_state()
            return {"ok": True, "words": count}

    def _close_panel(self, show_queued: bool) -> None:
        if self._panel_timer:
            self._panel_timer.cancel()
            self._panel_timer = None
        self.panel = None
        self._panel_editing = False
        self.wrapup_segment = None
        self._collapse_mini()
        if show_queued and self.queued_wrapups:
            self._show_wrapup(self.queued_wrapups.pop(0))
        elif show_queued and self.pending_prediction:
            self._show_prediction()
        elif show_queued and self.current_checkpoint_id:
            self._show_periodic(self.current_checkpoint_id)

    def _expand_mini(self) -> None:
        self._mini_hidden = False
        self._window_mode = 'mini'
        if self.mini:
            try:
                # Keep the user's compact square so dismissing a prompt restores
                # the exact size and position they chose.
                if abs(self.mini.width - self.mini.height) <= 24:
                    self._save_window_geometry("floating", self.mini, force=True)
                self.mini.restore()
                height = CHECKIN_HEIGHT if self.panel and self.panel.get("rating_due") else CHECKIN_SIMPLE_HEIGHT
                if self.panel and self.panel['mode']=='jot':
                    height = 218
                if self.panel and self.panel['mode'] == 'prediction':
                    height = 252
                if self.panel and self.panel['mode'] == 'wrapup':
                    height = 480
                height = min(height, window_work_area(self.mini)[3]-window_work_area(self.mini)[1])
                current = (self.mini.width, self.mini.height, self.mini.x, self.mini.y)
                target = (CHECKIN_WIDTH, height)
                target_x, target_y = _anchored_popup_position(
                    current, target, window_work_area(self.mini),
                )
                self.mini.resize(CHECKIN_WIDTH, height)
                self.mini.move(target_x, target_y)
                self.mini.show()
                self._queue_mini_shape()
                if self.dashboard:
                    self.dashboard.hide()
            except Exception:
                logging.exception('Could not show check-in window')
                self.show_dashboard()

    def _collapse_mini(self) -> None:
        if self._restore_compact_mini() and self._window_mode == 'mini':
            self.mini.show()

    def _restore_compact_mini(self) -> bool:
        if self.mini:
            try:
                compact = _geometry(
                    self.db.get_setting("floating_geometry", {}),
                    (DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE, 42, 80),
                )
                self.mini.restore()
                compact=_visible_mini_geometry(compact,window_work_area(self.mini))
                self.mini.resize(compact[0], compact[1])
                self.mini.move(compact[2], compact[3])
                self.db.set_setting('floating_geometry',dict(zip(('width','height','x','y'),compact)))
                self._queue_mini_shape()
                return True
            except Exception:
                logging.exception('Could not restore floating timer')
        return False

    def resize_mini(self, size: int) -> None:
        """Resize the frameless compact timer while keeping it square."""
        with self.lock:
            if self.panel or not self.mini:
                return
            side = max(160, min(600, int(size)))
            self.mini.resize(side, side)
            self._queue_mini_shape()

    def save_mini_size(self) -> None:
        with self.lock:
            if not self.panel:
                self._save_window_geometry("floating", self.mini)

    def get_history(
        self, task_id: int | None = None, local_date: str | None = None,
    ) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.session_history(task_id=task_id, local_date=local_date)
            now = utc_iso()
            result = []
            for row in rows:
                ratings_focus = [n["focus_rating"] for n in row["notes"] if n["focus_rating"] is not None]
                ratings_difficulty = [n["difficulty_rating"] for n in row["notes"] if n["difficulty_rating"] is not None]
                tasks = [{
                    **task,
                    "period": format_period(task["started_at"], task["ended_at"] or now).rsplit(' · ',1)[0] + ' · ' + duration_text(task['active_seconds']) + ' active',
                } for task in row["tasks"]]
                notes = [{
                    **note,
                    "period": format_period(note["start_at"], note["end_at"] or note["start_at"]),
                    "time": format_local(note["created_at"]).split(", ", 1)[-1],
                } for note in row["notes"]]
                result.append({
                    **row, "tasks": tasks, "notes": notes,
                    "period": format_period_with_date(row["started_at"], row["ended_at"] or now).rsplit(' · ',1)[0] + ' · ' + duration_text(row['active_seconds']) + ' active',
                    "focus": round(sum(ratings_focus) / len(ratings_focus), 1) if ratings_focus else None,
                    "difficulty": round(sum(ratings_difficulty) / len(ratings_difficulty), 1) if ratings_difficulty else None,
                    "active": duration_text(row["active_seconds"]),
                })
            return result

    def get_history_dates(self) -> list[str]:
        with self.lock:
            return self.db.history_dates()

    def get_analytics(self, range_key: str = "7d") -> dict[str, Any]:
        with self.lock:
            return self.db.task_time_analytics(range_key)

    def get_day_timeline(self, local_date: str | None = None) -> dict[str, Any]:
        with self.lock:
            data = self.db.day_timeline(local_date)
            for segment in data["segments"]:
                segment["period"] = format_period(segment["started_at"], segment["ended_at"])
            return data

    def get_today_data(self):
        from .insights import today
        with self.lock:
            return today(self.db)

    def set_today_range(self, start, end):
        start = int(start)
        if not 0 <= start <= 23 or (end != 'present' and not start < int(end) <= 24):
            raise ValueError('Choose an end after the start.')
        with self.lock:
            self.db.set_setting('today_range', {'start': start, 'end': end})
            return self.get_today_data()

    def get_heatmaps(self, range_key='30d'):
        from .insights import heatmaps
        with self.lock:
            return heatmaps(self.db, range_key)

    def get_rating_history(self, date_from='', date_to=''):
        from .insights import samples
        from .timeutil import local_day_bounds
        with self.lock:
            start = local_day_bounds(date_from)[0] if date_from else parse_utc('1970-01-01T00:00:00Z')
            end = local_day_bounds(date_to)[1] if date_to else datetime.now().astimezone()
            return samples(self.db, start, end)

    def save_distraction(self, name, item_id=None):
        name = str(name).strip()
        if not name or len(name)>60:
            return {'error':'Use a name of 1–60 characters.'}
        with self.lock:
            try:
                with self.db.conn:
                    if item_id:
                        self.db.conn.execute('UPDATE distractions SET name=? WHERE id=?',(name,item_id))
                    else:
                        self.db.conn.execute('INSERT INTO distractions(name) VALUES (?)',(name,))
                self.push_state()
                return {'ok':True}
            except sqlite3.IntegrityError:
                return {'error':'That distraction already exists.'}

    def get_jots(self):
        with self.lock:
            return [dict(r) for r in self.db.conn.execute('SELECT * FROM jots ORDER BY created_at DESC')]

    def open_jot(self):
        with self.lock:
            if self.panel and self.panel['mode']=='jot':
                return
            self._jot_previous = self.panel
            if self._panel_timer:
                self._panel_timer.cancel()
            task = self.get_state()['current_task']
            self._jot_snapshot = {'at':utc_iso(), 'task':task}
            self.panel = {'mode':'jot','title':'A thought for later','period':task['name'],'rating_due':False}
            self._expand_mini()
            self.push_state()

    def save_jot(self, text):
        with self.lock:
            if not self.panel or self.panel['mode']!='jot':
                return {'error':'No jot is open.'}
            if not str(text).strip():
                return {'error':'Write a thought first.'}
            snap=self._jot_snapshot
            with self.db.conn:
                self.db.conn.execute('INSERT INTO jots(text,created_at,updated_at,task_id,task_name,task_color) VALUES (?,?,?,?,?,?)',
                    (text,snap['at'],utc_iso(),snap['task']['id'],snap['task']['name'],snap['task']['color']))
            self._finish_jot()
            return {'ok':True}

    def _finish_jot(self):
        self.panel = None
        previous = getattr(self, '_jot_previous', None)
        if previous and previous['mode'] in ('wrapup', 'prediction'):
            self.panel = previous
            self._expand_mini()
        elif self.queued_wrapups:
            self._show_wrapup(self.queued_wrapups.pop(0))
        elif self.pending_prediction:
            self._show_prediction()
        elif self.current_checkpoint_id:
            self._show_periodic(self.current_checkpoint_id)
        elif previous:
            self.panel=previous
            self._expand_mini()
        else:
            self._collapse_mini()
        self._jot_previous=None
        self.push_state()

    def resize_checkin(self, distracted=False):
        with self.lock:
            if self.panel and self.panel['mode']=='periodic' and self.panel.get('rating_due') and self.mini:
                height = CHECKIN_HEIGHT + (30 if distracted else 0)
                x,y = _anchored_popup_position((self.mini.width,self.mini.height,self.mini.x,self.mini.y),
                                               (CHECKIN_WIDTH,height),window_work_area(self.mini))
                self.mini.resize(CHECKIN_WIDTH,height)
                self.mini.move(x,y)
                self._queue_mini_shape()

    def update_checkin(self, checkin_id: int, note: str, focus: int | None, difficulty: int | None) -> dict[str, Any]:
        note, _ = trim_words(note or "", NOTE_WORD_LIMIT)
        with self.lock:
            self.db.update_check_in(checkin_id, note, focus, difficulty)
        return {"ok": True}

    def update_note(
        self, kind: str, note_id: int, note: str, focus: int | None,
        difficulty: int | None, start_local: str | None = None,
        end_local: str | None = None,
    ) -> dict[str, Any]:
        note, _ = trim_words(note or "", NOTE_WORD_LIMIT)
        with self.lock:
            try:
                if kind == "checkin":
                    start = local_input_to_utc(start_local) if start_local else None
                    end = local_input_to_utc(end_local) if end_local else None
                    self.db.update_check_in(note_id, note, focus, difficulty, start, end)
                elif kind == "wrapup":
                    self.db.update_wrapup(note_id, note)
                else:
                    return {"error": "Unknown note type"}
            except (TypeError, ValueError) as exc:
                return {"error": str(exc)}
        return {"ok": True}

    def update_session_times(self, session_id: int, start_local: str, end_local: str) -> dict[str, Any]:
        with self.lock:
            try:
                self.db.update_session_times(
                    session_id, local_input_to_utc(start_local), local_input_to_utc(end_local),
                )
                self.push_state("dashboard")
                return {"ok": True}
            except ValueError as exc:
                return {"error": str(exc)}

    def update_segment(
        self, segment_id: int, task_id: int, start_local: str, end_local: str,
    ) -> dict[str, Any]:
        with self.lock:
            try:
                self.db.update_segment(
                    segment_id, task_id, local_input_to_utc(start_local), local_input_to_utc(end_local),
                )
                self.push_state("dashboard")
                return {"ok": True}
            except ValueError as exc:
                return {"error": str(exc)}

    def add_manual_session(
        self, start_local: str, end_local: str, task_id: int, note: str = "",
        focus: int | None = None, difficulty: int | None = None,
    ) -> dict[str, Any]:
        note, _ = trim_words(note or "", NOTE_WORD_LIMIT)
        with self.lock:
            try:
                session_id = self.db.add_manual_session(
                    local_input_to_utc(start_local), local_input_to_utc(end_local),
                    int(task_id), note, int(focus) if focus else None,
                    int(difficulty) if difficulty else None,
                )
                self.push_state("dashboard")
                return {"id": session_id}
            except (ValueError, sqlite3.IntegrityError) as exc:
                return {"error": str(exc)}

    def save_settings(self, rating_minutes: int, always_on_top: bool, startup_enabled: bool) -> dict[str, Any]:
        with self.lock:
            self.rating_minutes = max(1, min(1440, int(rating_minutes)))
            self.always_on_top = bool(always_on_top)
            self.startup_enabled = bool(startup_enabled)
            self.db.set_setting("rating_minutes", self.rating_minutes)
            self.db.set_setting("always_on_top", self.always_on_top)
            self.db.set_setting("startup_enabled", self.startup_enabled)
            self.timer.set_rating_cadence(self.rating_minutes * 60)
            if self.mini:
                self.mini.on_top = self.always_on_top
            try:
                set_startup_enabled(self.startup_enabled)
                message = "Settings saved"
            except OSError:
                message = "Settings saved; Windows startup could not be updated"
            self.push_state()
            return {"message": message, "rating_minutes": self.rating_minutes}

    def export_data(self) -> dict[str, Any]:
        if not self.dashboard:
            return {"message": "Dashboard is not available"}
        selected = self.dashboard.create_file_dialog(webview.FOLDER_DIALOG)
        if not selected:
            return {}
        folder = Path(selected[0] if isinstance(selected, (list, tuple)) else selected)
        with self.lock:
            result = export_data(self.db, folder)
        return {"message": f"Exported to {result.parent}"}

    def show_dashboard(self, view: str = "today") -> None:
        with self.lock:
            self._mini_hidden = False
            self._window_mode = 'dashboard'
            if self.dashboard:
                show_main_window(self.dashboard)
                if self.mini:
                    self._save_window_geometry('floating',self.mini)
                    self.mini.hide()
                if self._ready["dashboard"]:
                    self.dashboard.evaluate_js(f"setView({json.dumps(view)})")

    def show_mini(self) -> None:
        with self.lock:
            self._mini_hidden = False
            self._window_mode = 'mini'
            if self.panel:
                self._expand_mini()
                return
            if self.mini:
                if not self._restore_compact_mini():
                    self.show_dashboard()
                    return
                self.mini.show()
                self._queue_mini_shape()
                if self.dashboard:
                    self.dashboard.hide()
            if self.current_checkpoint_id and not self.panel:
                self._show_periodic(self.current_checkpoint_id)

    def hide_to_tray(self) -> None:
        self._save_window_geometry("floating", self.mini)
        self._mini_hidden = True
        self._window_mode = 'tray'
        if self.mini:
            self.mini.hide()
        if self.bridge:
            self.bridge.notify(
                "Focus Timer is still here",
                "Double-click the tray icon or open the desktop shortcut to show the timer.",
            )

    def on_suspend(self) -> None:
        with self.lock:
            if self.session_id and self.timer.pause(True):
                self.pause_id = self.db.begin_pause(self.session_id, "sleep")
                self.db.lifecycle("sleep", self.session_id)

    def on_resume(self) -> None:
        with self.lock:
            if self.session_id:
                self.db.lifecycle("wake", self.session_id)
                self.push_state()

    def on_lock(self):
        with self.lock:
            if not self.session_id:
                return
            if self.timer.mode != 'stopwatch':
                self.on_suspend()
            self.db.lifecycle('screen_locked',self.session_id)

    def on_shutdown(self) -> None:
        with self.lock:
            if self.session_id:
                self.stop_session("system_shutdown")

    def _prepare_exit(self) -> bool:
        with self.lock:
            if self._closing:
                return False
            self._closing = True
            self._cancel_prediction()
            self._save_window_geometry("floating", self.mini)
            self._save_window_geometry("dashboard", self.dashboard)
            if self.session_id:
                self.db.end_session(self.session_id, "app_exit")
            self.timer.stop()
            self.session_id = self.pause_id = None
            if self._panel_timer:
                self._panel_timer.cancel()
            if self._shape_timer:
                self._shape_timer.cancel()
            if self.bridge:
                self.bridge.close()
            self.db.lifecycle("app_exited")
            self.db.close()
            return True

    def quit_app(self) -> None:
        if not self._prepare_exit():
            return
        self._exit_ready = True
        for window in (self.dashboard, self.mini):
            if window:
                try:
                    window.destroy()
                except Exception:
                    pass


class Api:
    """Small explicit bridge; never expose WebView window objects to JavaScript."""

    def __init__(self, controller: FocusTimerController) -> None:
        self._controller = controller

    def shop_work_history(self, first='', last=''):
        from .insights import shop_work_history
        with self._controller.lock:
            try: return shop_work_history(self._controller.db, first, last)
            except ValueError as exc: return {'error':str(exc)}

    def daily_totals(self, first, last):
        from .insights import daily_totals
        with self._controller.lock:
            try: return {'days':daily_totals(self._controller.db,first,last)}
            except ValueError as exc: return {'error':str(exc)}

    def shop_records(self):
        with self._controller.lock:
            return [dict(r) for r in self._controller.db.conn.execute('SELECT * FROM shop_days ORDER BY opened_at DESC')]

    def open_shop(self, plan, focus=None, difficulty=None):
        with self._controller.lock:
            db=self._controller.db
            if db.conn.execute('SELECT 1 FROM shop_days WHERE closed_at IS NULL').fetchone():
                return {'error':'Shop is already open. Close it before opening another.'}
            try:
                with db.conn:
                    db.conn.execute('INSERT INTO shop_days(opened_at,plan,opening_focus,expected_difficulty) VALUES (?,?,?,?)',
                                    (utc_iso(),str(plan),int(focus) if focus else None,int(difficulty) if difficulty else None))
                return {'ok':True}
            except (ValueError,sqlite3.IntegrityError) as exc: return {'error':str(exc)}

    def close_shop(self):
        from .insights import shop_summary
        with self._controller.lock:
            db=self._controller.db
            row=db.conn.execute('SELECT * FROM shop_days WHERE closed_at IS NULL').fetchone()
            if not row: return {'error':'Shop is not open'}
            self._controller.stop_session('shop_closed')
            end=utc_iso()
            summary=shop_summary(db,row['opened_at'],end)
            with db.conn:
                db.conn.execute('UPDATE shop_days SET closed_at=?,summary_json=? WHERE id=?',(end,json.dumps(summary),row['id']))
            return {'ok':True,'summary':summary}

    def get_state(self): return self._controller.get_state()
    def save_prediction(self, segment_id, target='', expected=None):
        return self._controller.save_prediction(segment_id, target, expected)
    def save_reflection_outcome(self, segment_id, values, note=''):
        return self._controller.save_reflection_outcome(segment_id, values, note)
    def resize_reflection(self, segment_id, height):
        return self._controller.resize_reflection(segment_id, height)
    def get_reflection_history(self, local_date=None):
        return self._controller.get_reflection_history(local_date)
    def set_duration(self, seconds): return self._controller.set_duration(seconds)
    def toggle_session(self): return self._controller.toggle_session()
    def mini_toggle(self): return self._controller.mini_toggle()
    def start_session(self): return self._controller.start_session()
    def stop_session(self): return self._controller.stop_session()
    def pause_resume(self): return self._controller.pause_resume()
    def select_task(self, task_id): return self._controller.select_task(task_id)
    def add_task(self, name, color=None, timing_mode='timer'): return self._controller.add_task(name, color, timing_mode)
    def update_task(self, task_id, name, color, timing_mode='timer'): return self._controller.update_task(task_id, name, color, timing_mode)
    def panel_activity(self, editing=False): return self._controller.panel_activity(editing)
    def rename_task(self, task_id, name): return self._controller.rename_task(task_id, name)
    def archive_task(self, task_id): return self._controller.archive_task(task_id)
    def dismiss_panel(self): return self._controller.dismiss_panel()
    def save_panel(self, note, focus=None, difficulty=None, distraction_id=None): return self._controller.save_panel(note, focus, difficulty, distraction_id)
    def get_history(self, task_id=None, local_date=None): return self._controller.get_history(task_id, local_date)
    def get_history_dates(self): return self._controller.get_history_dates()
    def get_analytics(self, range_key="7d"): return self._controller.get_analytics(range_key)
    def get_day_timeline(self, local_date=None): return self._controller.get_day_timeline(local_date)
    def get_today_data(self): return self._controller.get_today_data()
    def set_today_range(self, start, end): return self._controller.set_today_range(start, end)
    def get_heatmaps(self, range_key='30d'): return self._controller.get_heatmaps(range_key)
    def get_rating_history(self, date_from='', date_to=''): return self._controller.get_rating_history(date_from, date_to)
    def save_distraction(self, name, item_id=None): return self._controller.save_distraction(name, item_id)
    def open_jot(self): return self._controller.open_jot()
    def resize_checkin(self, distracted=False): return self._controller.resize_checkin(distracted)
    def save_jot(self, text): return self._controller.save_jot(text)
    def get_jots(self): return self._controller.get_jots()
    def update_checkin(self, checkin_id, note, focus=None, difficulty=None):
        return self._controller.update_checkin(checkin_id, note, focus, difficulty)
    def update_note(self, kind, note_id, note, focus=None, difficulty=None, start_local=None, end_local=None):
        return self._controller.update_note(kind, note_id, note, focus, difficulty, start_local, end_local)
    def update_session_times(self, session_id, start_local, end_local):
        return self._controller.update_session_times(session_id, start_local, end_local)
    def update_segment(self, segment_id, task_id, start_local, end_local):
        return self._controller.update_segment(segment_id, task_id, start_local, end_local)
    def add_manual_session(self, start_local, end_local, task_id, note="", focus=None, difficulty=None):
        return self._controller.add_manual_session(start_local, end_local, task_id, note, focus, difficulty)
    def save_settings(self, rating_minutes, always_on_top, startup_enabled):
        return self._controller.save_settings(rating_minutes, always_on_top, startup_enabled)
    def export_data(self): return self._controller.export_data()
    def show_dashboard(self, view="today"): return self._controller.show_dashboard(view)
    def show_mini(self): return self._controller.show_mini()
    def resize_mini(self, size): return self._controller.resize_mini(size)
    def save_mini_size(self): return self._controller.save_mini_size()


def _enable_dpi_awareness() -> None:
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass


def main() -> None:
    _enable_dpi_awareness()
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Shuchu.Desktop')
    instance = SingleInstance()
    if instance.already_running:
        instance.signal_show()
        instance.close()
        return

    db = FocusDatabase()
    controller = FocusTimerController(db)
    api = Api(controller)
    old_mini = _geometry(
        db.get_setting("floating_geometry", {}),
        (DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE, 42, 80),
    )
    # The old Tk version persisted a wide strip. Start this redesign as the
    # requested unobtrusive square while retaining a sensible screen position.
    keep_square = abs(old_mini[0] - old_mini[1]) <= 24 and 150 <= old_mini[0] <= 600
    old_default = old_mini[0] == 196 and old_mini[1] == 196
    mini_width = old_mini[0] if keep_square and not old_default else DEFAULT_MINI_SIZE
    mini_height = old_mini[1] if keep_square and not old_default else DEFAULT_MINI_SIZE
    if old_default:
        db.set_setting("floating_geometry", {
            "width": mini_width, "height": mini_height, "x": old_mini[2], "y": old_mini[3],
        })
    dashboard_geometry = _geometry(db.get_setting("dashboard_geometry", {}), (1180, 760, 150, 70))

    # The visible dashboard must be the primary WinForms window. Starting a
    # transparent, hidden mini as master can stall secondary-window startup.
    dashboard = webview.create_window(
        "Shuchu · Observe and improve", _ui_file("dashboard.html"), js_api=api,
        width=dashboard_geometry[0], height=dashboard_geometry[1],
        x=dashboard_geometry[2], y=dashboard_geometry[3], min_size=(720, 520),
        resizable=True, maximized=True, background_color="#070a12", text_select=True,
    )
    mini = webview.create_window(
        "Shuchu", _ui_file("mini.html"), js_api=api,
        width=mini_width, height=mini_height, x=old_mini[2], y=old_mini[3],
        min_size=(160, 160), resizable=True, frameless=True, easy_drag=False,
        transparent=True, shadow=False, on_top=controller.always_on_top, hidden=True,
        background_color="#090e18", text_select=False,
    )
    assert mini and dashboard
    controller.attach_windows(mini, dashboard)
    instance.watch(controller.show_dashboard)
    try:
        webview.start(
            controller.started, gui="edgechromium", debug=False,
            # The UI is bundled and all durable state lives in SQLite. An
            # ephemeral WebView profile prevents old HTML/CSS from surviving
            # an app upgrade and showing a stale floating layout.
            private_mode=True,
        )
    finally:
        instance.close()
        if not controller._closing:
            controller.quit_app()


if __name__ == "__main__":
    main()
