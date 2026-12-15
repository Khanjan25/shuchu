"""Programmatic smoke test for the WebView-independent application core."""

from pathlib import Path
import uuid

from focus_timer.app import CHECKIN_HEIGHT, CHECKIN_SIMPLE_HEIGHT, CHECKIN_WIDTH, FocusTimerController
from focus_timer.database import FocusDatabase


class FakeWindow:
    def __init__(self) -> None:
        self.width = self.height = 270
        self.x = self.y = 50
        self.on_top = True
        self.visible = True
        self.scripts: list[str] = []

    def evaluate_js(self, script: str) -> None: self.scripts.append(script)
    def resize(self, width: int, height: int) -> None: self.width, self.height = width, height
    def move(self, x: int, y: int) -> None: self.x, self.y = x, y
    def show(self) -> None: self.visible = True
    def hide(self) -> None: self.visible = False
    def restore(self) -> None: self.visible = True
    def destroy(self) -> None: self.visible = False


def main() -> None:
    runtime = Path.cwd() / ".ui-programmatic" / uuid.uuid4().hex
    runtime.mkdir(parents=True)
    db = FocusDatabase(runtime / "focus_timer.db")
    controller = FocusTimerController(db)
    mini, dashboard = FakeWindow(), FakeWindow()
    controller.mini, controller.dashboard = mini, dashboard  # type: ignore[assignment]
    controller._ready = {"mini": True, "dashboard": True}
    try:
        controller.set_duration(2)
        assert controller.configured_interval_seconds == 2
        controller.start_session()
        assert controller.timer.running and controller.session_id
        if controller.panel and controller.panel["mode"] == "prediction":
            controller.dismiss_panel()  # the optional prediction opens first

        controller._checkpoint_due(rating_due=True)
        assert controller.panel and controller.panel["mode"] == "periodic"
        assert (mini.width, mini.height) == (CHECKIN_WIDTH, CHECKIN_HEIGHT)
        controller.save_panel("Focused on the hard edge case 🎯.", 4, 7)
        assert db.conn.execute("SELECT count(*) FROM check_ins").fetchone()[0] == 1

        controller._checkpoint_due(rating_due=False)
        assert controller.panel and not controller.panel["rating_due"]
        assert (mini.width, mini.height) == (CHECKIN_WIDTH, CHECKIN_SIMPLE_HEIGHT)
        controller.save_panel("Kept the ordinary check-in lightweight.", 5, 10)
        saved = db.conn.execute("SELECT focus_rating,difficulty_rating FROM check_ins ORDER BY id DESC").fetchone()
        assert tuple(saved) == (None, None)

        controller.select_task(2)
        assert controller.current_task_id == 2
        assert controller.panel and controller.panel["mode"] == "wrapup"
        controller.save_panel("Finished the planned slice.", None, None)
        assert db.conn.execute("SELECT count(*) FROM task_wrapups").fetchone()[0] == 1
        if controller.panel and controller.panel["mode"] == "prediction":
            controller.dismiss_panel()

        controller.resize_mini(244)
        assert (mini.width, mini.height) == (244, 244)

        controller.pause_resume(); assert controller.timer.paused
        controller.pause_resume(); assert not controller.timer.paused
        controller.hide_to_tray(); assert not mini.visible
        controller.show_mini(); assert mini.visible
        controller.stop_session()
        rows = controller.get_history()
        assert any(row["tasks"] and "notes" in row for row in rows)
        assert db.task_time_analytics("24h")["tasks"]
        assert db.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        print("UI core smoke passed: seconds/task switch/check-in/cadenced ratings/wrap-up/pause/tray/history/analytics")
    finally:
        if controller.timer.running:
            controller.stop_session("test_cleanup")
        db.close()


if __name__ == "__main__":
    main()
