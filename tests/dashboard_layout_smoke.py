"""Real WebView2 DOM/layout smoke test for task-aware dashboard styling."""

from __future__ import annotations

import json
from pathlib import Path
import time

import webview


STATE = {
    "tasks": [
        {"id": 1, "name": "Job Apps", "group": "Core", "built_in": True, "active": True, "color": "#ff6f7e"},
        {"id": 2, "name": "LeetCode", "group": "Core", "built_in": True, "active": True, "color": "#ffb44a"},
        {"id": 3, "name": "ARENA", "group": "Core", "built_in": True, "active": True, "color": "#a879ff"},
        {"id": 4, "name": "Codex", "group": "Core", "built_in": True, "active": True, "color": "#43d6a0"},
        {"id": 5, "name": "Research", "group": "Others", "built_in": False, "active": True, "color": "#53a7ff"},
    ],
    "current_task_id": 3,
    "current_task": {"id": 3, "name": "ARENA", "group": "Core", "color": "#a879ff"},
    "task_color_palette": [
        "#53a7ff", "#ef6bb3", "#56c8cb", "#fa8b5c", "#8f9bff",
        "#e76f8f", "#75c96b", "#d79bff", "#ffd166", "#5ed4e8",
    ],
    "remaining": 1302,
    "interval_seconds": 1800,
    "configured_interval_seconds": 1800,
    "running": True,
    "paused": False,
    "status": "In focus · timer keeps rolling",
    "rating_minutes": 90,
    "always_on_top": True,
    "startup_enabled": True,
    "database_path": "C:\\Preview\\focus_timer.db",
    "panel": None,
}


class PreviewApi:
    def get_state(self): return STATE
    def get_history(self, *_): return []
    def get_history_dates(self): return ["2026-09-02"]
    def get_analytics(self, *_): return {"tasks": [], "heatmap_start": "2026-06-11", "heatmap_days": 84}
    def get_day_timeline(self, *_): return {"total_seconds": 0, "segments": []}
    def get_today_data(self):
        return {
            "range": {"start": 0, "end": "present", "current_hour": 13},
            "missing_core": [],
            "timeline": {"total_seconds": 13500, "segments": [
                {"task_id": 1, "name": "Job Apps", "color": "#ff6f7e", "start_seconds": 28800, "end_seconds": 34200, "period": "8:00 AM–9:30 AM · 1 hr 30 min"},
                {"task_id": 2, "name": "LeetCode", "color": "#ffb44a", "start_seconds": 36000, "end_seconds": 41400, "period": "10:00 AM–11:30 AM · 1 hr 30 min"},
                {"task_id": 3, "name": "ARENA", "color": "#a879ff", "start_seconds": 45000, "end_seconds": 47700, "period": "12:30 PM–1:15 PM · 45 min"},
            ]}, "sessions": [],
            "notes": [
                {"time": "9:30 AM", "note": "Applications moved forward; the next one is already queued.", "focus_rating": 4, "difficulty_rating": 3},
                {"time": "11:30 AM", "note": "Found the edge case and wrote a cleaner solution.", "focus_rating": 5, "difficulty_rating": 7},
            ],
            "samples": [
                {"time":"9:30 AM","seconds":34200,"focus":4,"difficulty":3,"task":"Job Apps","color":"#ff6f7e"},
                {"time":"11:30 AM","seconds":41400,"focus":5,"difficulty":7,"task":"LeetCode","color":"#ffb44a"},
                {"time":"1:15 PM","seconds":47700,"focus":3,"difficulty":8,"task":"ARENA","color":"#a879ff"},
            ],
            "stats": {"average_focus": 4.0, "average_difficulty": 6.0,
                      "effective_seconds": 10800, "unrated_seconds": 0,
                      "longest_session_seconds": 5400,
                      "most_worked_task": {"name":"LeetCode","seconds":5400}},
        }
    def select_task(self, *_): return None
    def add_task(self, *_): return {"ok": True}
    def update_task(self, *_): return {"ok": True}
    def archive_task(self, *_): return {"ok": True}
    def save_settings(self, minutes, *_): return {"message": "Settings saved", "rating_minutes": minutes}
    def get_heatmaps(self, *_): return {"tasks": [], "heatmap_start": "2026-08-04", "heatmap_days": 30}
    def get_rating_history(self, *_): return []


def main() -> None:
    errors: list[BaseException] = []
    window = webview.create_window(
        "Focus Timer Dashboard Smoke",
        str(Path(__file__).resolve().parents[1] / "focus_timer" / "ui" / "dashboard.html"),
        js_api=PreviewApi(), width=1180, height=760, min_size=(720, 520),
        background_color="#070a12", text_select=True,
    )

    def inspect() -> None:
        try:
            time.sleep(1)
            opened = window.evaluate_js("(()=>{try{openTaskEditor();return 'ok'}catch(e){return e.stack||String(e)}})()")
            if opened != "ok":
                raise AssertionError(opened)
            window.evaluate_js("document.querySelector('#ratingMinutes').value='17';document.querySelector('#ratingMinutes').dispatchEvent(new Event('input'));renderState({...state,rating_minutes:90})")
            metrics = json.loads(window.evaluate_js(
                """JSON.stringify({
                    timerTask:document.querySelector('#mainTimerCard').style.getPropertyValue('--task'),
                    selectedTask:document.querySelector('#dashboardTask').value,
                    optionColors:[...document.querySelectorAll('#dashboardTask option')].map(x=>x.style.color),
                    modalOpen:document.querySelector('#taskModal').classList.contains('open'),
                    swatches:document.querySelectorAll('#taskColors .color-swatch').length,
                    customEditButtons:document.querySelectorAll('#taskManager .edit-task').length,
                    clockOnToday:!!document.querySelector('#today #dayClock'),
                    clockInHistory:!!document.querySelector('#history #dayClock'),
                    sections:[...document.querySelectorAll('#history h2')].map(x=>x.textContent),
                    cycleInTimer:!!document.querySelector('#mainTimerCard .inline-cycle'),
                    graphs:document.querySelectorAll('#today .chart-card').length,
                    dirtyRating:document.querySelector('#ratingMinutes').value,
                    overflow:document.documentElement.scrollWidth>innerWidth
                })"""
            ))
            print(json.dumps(metrics))
            assert metrics["timerTask"] == "#a879ff"
            assert metrics["selectedTask"] == "3"
            assert len(metrics["optionColors"]) == 5 and all(metrics["optionColors"])
            assert metrics["modalOpen"] and metrics["swatches"] == 20
            assert metrics["customEditButtons"] == 5 and not metrics["overflow"]
            assert metrics["clockOnToday"] and not metrics["clockInHistory"]
            assert metrics["sections"][:4] == ["Sessions", "What I expected \u00b7 What happened", "Task share", "Task heatmaps"]
            assert metrics["cycleInTimer"] and metrics["graphs"] == 1
            assert metrics["dirtyRating"] == "17"
        except BaseException as exc:
            errors.append(exc)
        finally:
            window.destroy()

    webview.start(inspect, gui="edgechromium", private_mode=True)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
