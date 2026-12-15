"""Real WebView2 layout smoke test for the frameless mini/check-in window."""

from __future__ import annotations

import json
from pathlib import Path
import time
import ctypes
from ctypes import wintypes

import webview

from focus_timer.app import CHECKIN_HEIGHT, CHECKIN_SIMPLE_HEIGHT, CHECKIN_WIDTH, DEFAULT_MINI_SIZE
from focus_timer.windows import apply_rounded_window


def _state(*, paused: bool = False, panel: dict | None = None) -> dict:
    return {
        "tasks": [
            {"id": 1, "name": "Job Apps", "group": "Core", "color": "#ff6f7e"},
            {"id": 2, "name": "LeetCode", "group": "Core", "color": "#ffb44a"},
            {"id": 3, "name": "ARENA", "group": "Core", "color": "#a879ff"},
            {"id": 4, "name": "Codex", "group": "Core", "color": "#43d6a0"},
            {"id": 5, "name": "Research", "group": "Others", "color": "#53a7ff"},
        ],
        "current_task_id": 1,
        "current_task": {"id": 1, "name": "Job Apps", "color": "#ff6f7e"},
        "task_color_palette": ["#53a7ff", "#ef6bb3"],
        "remaining": 1789,
        "interval_seconds": 1800,
        "running": True,
        "paused": paused,
        "status": "Paused" if paused else "In focus",
        "panel": panel,
    }


class PreviewApi:
    def get_state(self): return _state()
    def mini_toggle(self): return None
    def stop_session(self): return None
    def show_dashboard(self, *_): return None
    def select_task(self, *_): return None
    def resize_mini(self, *_): return None
    def save_mini_size(self): return None
    def dismiss_panel(self): return None
    def save_panel(self, *_): return None


def main() -> None:
    errors: list[BaseException] = []
    window = webview.create_window(
        "Focus Timer Layout Smoke",
        str(Path(__file__).resolve().parents[1] / "focus_timer" / "ui" / "mini.html"),
        js_api=PreviewApi(), width=DEFAULT_MINI_SIZE, height=DEFAULT_MINI_SIZE,
        min_size=(160, 160), resizable=True, frameless=True, easy_drag=False,
        transparent=True, shadow=False,
    )
    assert window

    compact_metrics_js = """
      JSON.stringify({
        viewport:[innerWidth,innerHeight],
        time:(()=>{let r=document.querySelector('#miniTime').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),
        task:(()=>{let r=document.querySelector('#miniTask').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),
        taskLabelCenter:(()=>{let r=document.querySelector('#miniTaskLabel').getBoundingClientRect();return r.x+r.width/2})(),
        taskOptions:document.querySelectorAll('.task-option').length,
        controls:(()=>{let r=document.querySelector('.controls').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})(),
        status:document.querySelector('#miniStatus'),
        overflow:document.documentElement.scrollHeight>innerHeight||document.documentElement.scrollWidth>innerWidth
      })
    """
    checkin_metrics_js = """
      JSON.stringify({
        viewport:[innerWidth,innerHeight],
        overflow:document.documentElement.scrollHeight>innerHeight||document.documentElement.scrollWidth>innerWidth,
        optional:document.body.innerText.toLowerCase().includes('optional'),
        counter:document.querySelector('.count'),
        dismiss:document.querySelector('#dismiss'),
        focusButtons:document.querySelectorAll('#focusOptions button').length,
        difficultyButtons:document.querySelectorAll('#difficultyOptions button').length,
        ratingsHidden:document.querySelector('#ratings').hidden,
        textareaHeight:document.querySelector('#note').getBoundingClientRect().height
      })
    """

    def wait_for(condition: str) -> None:
        """Poll the page, since resizes and state updates arrive at different speeds."""
        for _ in range(100):
            if window.evaluate_js(condition):
                return
            time.sleep(.1)
        raise AssertionError(f"Timed out waiting for {condition}")

    def wait_for_size(width: int, height: int) -> None:
        wait_for(f"innerWidth==={width}&&innerHeight==={height}")

    def inspect() -> None:
        try:
            window.resize(DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE)
            # The page loads its first state after pywebview is ready.
            wait_for("document.querySelectorAll('.task-option').length===5")
            wait_for_size(DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE)
            before = json.loads(window.evaluate_js(compact_metrics_js))
            window.evaluate_js("window.__toggleIcon=document.querySelector('#miniToggle').firstElementChild;window.__openIcon=document.querySelector('#openDashboard').firstElementChild")
            window.evaluate_js(f"renderState({json.dumps(_state(paused=True))})")
            window.evaluate_js("window.__pausedToggleIcon=document.querySelector('#miniToggle').firstElementChild")
            window.evaluate_js(f"renderState({json.dumps(_state(paused=True))})")
            paused = json.loads(window.evaluate_js(compact_metrics_js))
            stable_controls = json.loads(window.evaluate_js(
                "JSON.stringify({open:window.__openIcon===document.querySelector('#openDashboard').firstElementChild,toggle:window.__pausedToggleIcon===document.querySelector('#miniToggle').firstElementChild,decorativeBottomRight:getComputedStyle(document.querySelector('.corner-mark.bottom-right')).display})"
            ))
            print(json.dumps({"before": before, "paused": paused, "stable": stable_controls}))
            assert before["time"] == paused["time"], (before, paused)
            assert before["task"] == paused["task"]
            assert before["controls"] == paused["controls"]
            assert before["status"] is None and not before["overflow"]
            assert abs(before["taskLabelCenter"] - before["viewport"][0] / 2) < .6
            assert before["taskOptions"] == 5
            assert stable_controls["open"] and stable_controls["toggle"]
            assert stable_controls["decorativeBottomRight"] == "none"
            assert apply_rounded_window(window)
            hwnd = int(window.native.Handle.ToInt64())
            gdi32, user32 = ctypes.windll.gdi32, ctypes.windll.user32
            region = gdi32.CreateRectRgn(0, 0, 1, 1)
            try:
                assert user32.GetWindowRgn(hwnd, region) == 3  # COMPLEXREGION: rounded, not rectangular
            finally:
                gdi32.DeleteObject(region)
            window.evaluate_js("document.querySelector('#miniTask').click()")
            menu = json.loads(window.evaluate_js("JSON.stringify({open:document.querySelector('#miniTaskMenu').classList.contains('open'),colors:[...document.querySelectorAll('.task-option')].map(x=>x.style.getPropertyValue('--option-task'))})"))
            assert menu["open"] and menu["colors"] == ["#ff6f7e", "#ffb44a", "#a879ff", "#43d6a0", "#53a7ff"]
            window.evaluate_js("closeTaskMenu()")

            window.resize(CHECKIN_WIDTH, CHECKIN_HEIGHT)
            panel = {
                "mode": "periodic", "title": "How are we doing?",
                "period": "Since your last check-in - 11:00 AM-11:30 AM - 30 min",
                "rating_due": True,
            }
            window.evaluate_js(f"renderState({json.dumps(_state(panel=panel))})")
            wait_for_size(CHECKIN_WIDTH, CHECKIN_HEIGHT)
            checkin = json.loads(window.evaluate_js(checkin_metrics_js))
            assert not checkin["overflow"]
            assert not checkin["optional"]
            assert checkin["counter"] is None and checkin["dismiss"] is None
            assert checkin["focusButtons"] == 5 and checkin["difficultyButtons"] == 10
            assert not checkin["ratingsHidden"]

            window.evaluate_js(f"renderState({json.dumps(_state())})")
            window.resize(DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE)
            wait_for_size(DEFAULT_MINI_SIZE, DEFAULT_MINI_SIZE)
            assert apply_rounded_window(window)
            window.resize(CHECKIN_WIDTH, CHECKIN_SIMPLE_HEIGHT)
            panel["rating_due"] = False
            window.evaluate_js(f"renderState({json.dumps(_state(panel=panel))})")
            wait_for_size(CHECKIN_WIDTH, CHECKIN_SIMPLE_HEIGHT)
            assert apply_rounded_window(window)
            simple = json.loads(window.evaluate_js(checkin_metrics_js))
            assert simple["viewport"] == [CHECKIN_WIDTH, CHECKIN_SIMPLE_HEIGHT]
            assert not simple["overflow"] and simple["ratingsHidden"]
            print(json.dumps({"compact": before, "paused": paused, "checkin": checkin, "simple": simple}))
        except BaseException as exc:
            errors.append(exc)
        finally:
            window.destroy()

    webview.start(inspect, gui="edgechromium", private_mode=True)
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
