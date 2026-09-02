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
    def get_analytics(self, *_): return {"tasks": [], "heatmap_start": "2026-06-11", "heatmap_days": 84}
    def get_day_timeline(self, *_): return {"total_seconds": 0, "segments": []}
    def select_task(self, *_): return None
    def add_task(self, *_): return {"ok": True}
    def update_task(self, *_): return {"ok": True}
    def archive_task(self, *_): return {"ok": True}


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
            metrics = json.loads(window.evaluate_js(
                """JSON.stringify({
                    timerTask:document.querySelector('#mainTimerCard').style.getPropertyValue('--task'),
                    cardTask:document.querySelector('#taskCard').style.getPropertyValue('--task'),
                    taskName:document.querySelector('#mainTask').textContent,
                    selectedTask:document.querySelector('#dashboardTask').value,
                    optionColors:[...document.querySelectorAll('#dashboardTask option')].map(x=>x.style.color),
                    modalOpen:document.querySelector('#taskModal').classList.contains('open'),
                    swatches:document.querySelectorAll('#taskColors .color-swatch').length,
                    customEditButtons:document.querySelectorAll('#taskManager .edit-task').length,
                    newTaskHandler:String(document.querySelector('#newTaskButton').onclick),
                    overflow:document.documentElement.scrollWidth>innerWidth
                })"""
            ))
            print(json.dumps(metrics))
            assert metrics["timerTask"] == metrics["cardTask"] == "#a879ff"
            assert metrics["taskName"] == "ARENA" and metrics["selectedTask"] == "3"
            assert len(metrics["optionColors"]) == 5 and all(metrics["optionColors"])
            assert metrics["modalOpen"] and metrics["swatches"] == 10
            assert metrics["customEditButtons"] == 1 and not metrics["overflow"]
        except BaseException as exc:
            errors.append(exc)
        finally:
            window.destroy()

    webview.start(inspect, gui="edgechromium", private_mode=True)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
