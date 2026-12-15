import unittest
import threading
import uuid

from focus_timer.app import _anchored_popup_position
from focus_timer.timer import ActiveTimer
from focus_timer.timeutil import trim_words
from focus_timer.windows import SingleInstance


class FakeClock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class ActiveTimerTests(unittest.TestCase):
    def test_stopwatch_pauses_and_returns_to_full_countdown(self):
        clock=FakeClock();timer=ActiveTimer(clock)
        timer.start(30,90);clock.advance(10)
        timer.set_mode('stopwatch',reset=True);clock.advance(600)
        self.assertEqual(timer.remaining,600);self.assertEqual(timer.tick(),[])
        timer.pause();clock.advance(60);self.assertEqual(timer.remaining,600)
        timer.resume();clock.advance(5);self.assertEqual(timer.remaining,605)
        timer.set_mode('timer');self.assertEqual(timer.remaining,30)
        clock.advance(30);self.assertEqual(len(timer.tick()),1)

    def setUp(self):
        self.clock = FakeClock()
        self.timer = ActiveTimer(self.clock)

    def test_checkin_expands_inward_and_stays_on_monitor(self):
        work = (0, 0, 1920, 1040)
        self.assertEqual(
            _anchored_popup_position((180, 180, 0, 60), (328, 240), work),
            (0, 60),
        )
        self.assertEqual(
            _anchored_popup_position((180, 180, 1740, 800), (328, 240), work),
            (1592, 740),
        )
        self.assertEqual(
            _anchored_popup_position((180, 180, -40, -20), (328, 240), work),
            (0, 0),
        )

    def test_repeating_timer_keeps_rolling(self):
        self.timer.start(30, 90)
        self.clock.advance(95)
        due = self.timer.tick()
        self.assertEqual([d.active_second for d in due], [30, 60, 90])
        self.assertEqual([d.rating_due for d in due], [False, False, True])
        self.assertEqual(self.timer.remaining, 25)

    def test_default_thirty_minute_cycle_asks_for_ratings_at_ninety(self):
        self.timer.start(1800, 5400)
        self.clock.advance(1799)
        self.assertEqual(self.timer.tick(), [])
        self.clock.advance(1)
        self.assertEqual([d.rating_due for d in self.timer.tick()], [False])
        self.clock.advance(3600)
        self.assertEqual([d.rating_due for d in self.timer.tick()], [False, True])

    def test_pause_excludes_elapsed_wall_time(self):
        self.timer.start(30, 90)
        self.clock.advance(10)
        self.assertTrue(self.timer.pause())
        self.clock.advance(500)
        self.assertEqual(self.timer.remaining, 20)
        self.assertEqual(self.timer.tick(), [])
        self.assertTrue(self.timer.resume())
        self.clock.advance(20)
        self.assertEqual(len(self.timer.tick()), 1)

    def test_sleep_resume_does_not_resume_manual_pause(self):
        self.timer.start(30, 90)
        self.timer.pause(automatic=False)
        self.assertFalse(self.timer.resume(automatic_only=True))
        self.assertTrue(self.timer.paused)

    def test_new_duration_applies_after_current_checkpoint(self):
        self.timer.start(30, 90)
        self.clock.advance(10)
        self.timer.set_interval(60)
        self.clock.advance(20)
        self.assertEqual(len(self.timer.tick()), 1)
        self.assertEqual(self.timer.interval_seconds, 60)
        self.assertEqual(self.timer.remaining, 60)

    def test_rating_cadence_independent_of_cycle(self):
        self.timer.start(25, 90)
        self.clock.advance(100)
        due = self.timer.tick()
        self.assertEqual([d.rating_due for d in due], [False, False, False, True])

    def test_accelerated_soak(self):
        self.timer.start(7, 37)
        self.clock.advance(7 * 500 + 1)
        due = self.timer.tick()
        self.assertEqual(len(due), 500)
        self.assertGreater(sum(d.rating_due for d in due), 90)

    def test_word_limit_handles_unicode_and_emoji(self):
        text = " ".join(["focused🎯", "café"] * 80)
        trimmed, count = trim_words(" ".join([text, text]), 250)
        self.assertEqual(count, 250)
        self.assertEqual(len(trimmed.split()), 250)
        self.assertIn("🎯", trimmed)

    def test_second_launch_signals_hidden_instance(self):
        name = "Local\\FocusTimerTest_" + uuid.uuid4().hex
        first = SingleInstance(name)
        second = SingleInstance(name)
        received = threading.Event()
        try:
            self.assertFalse(first.already_running)
            self.assertTrue(second.already_running)
            first.watch(received.set)
            second.signal_show()
            self.assertTrue(received.wait(2))
        finally:
            second.close()
            first.close()


if __name__ == "__main__":
    unittest.main()
