"""Regression for compact timers restored from another display/scale."""
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

from focus_timer.app import FocusTimerController
from focus_timer.database import FocusDatabase


class WindowRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.db=FocusDatabase(Path.cwd()/'.test-runtime'/uuid.uuid4().hex/'test.db')
        self.c=FocusTimerController(self.db)
        self.c.mini=Mock(width=160,height=160,x=1600,y=680,native=None)
        self.c.dashboard=Mock(native=None)
        self.c.push_state=Mock()
        self.c._queue_mini_shape=Mock()

    def tearDown(self):self.db.close()

    def test_collapse_clamps_saved_timer_inside_current_work_area(self):
        self.db.set_setting('floating_geometry',{'width':160,'height':160,'x':1600,'y':680})
        with patch('focus_timer.app.window_work_area',return_value=(0,0,960,520)):
            self.c._collapse_mini()
        self.c.mini.move.assert_called_with(800,360)

    def test_show_mini_recovers_position_before_hiding_dashboard(self):
        self.db.set_setting('floating_geometry',{'width':160,'height':160,'x':-16000,'y':-16000})
        with patch('focus_timer.app.window_work_area',return_value=(0,0,960,520)):
            self.c.show_mini()
        self.c.mini.move.assert_called_with(0,0)

    def test_valid_position_on_left_hand_monitor_is_preserved(self):
        self.db.set_setting('floating_geometry',{'width':180,'height':180,'x':-1200,'y':200})
        with patch('focus_timer.app.window_work_area',return_value=(-1280,0,0,720)):
            self.c._collapse_mini()
        self.c.mini.move.assert_called_with(-1200,200)

    def test_restore_failure_keeps_dashboard_available(self):
        with patch.object(self.c,'_restore_compact_mini',return_value=False),patch('focus_timer.app.show_main_window') as show:
            self.c.show_mini()
        show.assert_called_once_with(self.c.dashboard)
        self.c.dashboard.hide.assert_not_called()

    def test_late_load_uses_requested_view_instead_of_stale_native_visibility(self):
        self.c._window_mode='mini'
        self.c.dashboard.native=Mock(Visible=True)
        self.c._window_loaded('mini')
        self.c.mini.hide.assert_not_called()


if __name__=='__main__':unittest.main()
