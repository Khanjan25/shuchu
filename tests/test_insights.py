import unittest
import uuid
from pathlib import Path
from datetime import datetime, timedelta
from focus_timer.database import FocusDatabase
from focus_timer.insights import today, heatmaps, samples
from focus_timer.timeutil import utc_iso
from focus_timer.app import FocusTimerController


class InsightsTests(unittest.TestCase):
    def test_break_is_separate_and_not_all_stopwatches_are_breaks(self):
        controller=FocusTimerController(self.db)
        break_id=controller.add_task('Break','#53a7ff', 'stopwatch')['id']
        work_id=controller.add_task('Reading','#d79bff', 'stopwatch')['id']
        self.db.add_manual_session(self.stamp(6),self.stamp(7),break_id)
        self.db.add_manual_session(self.stamp(7),self.stamp(9),work_id)
        data=today(self.db,self.now)
        self.assertEqual(data['stats']['break_seconds'],3600)
        self.assertEqual(sum(t['seconds'] for t in data['task_shares']),10800)
        maps=heatmaps(self.db,'30d',self.now)
        self.assertNotIn(break_id,[t['id'] for t in maps['tasks']])
        self.assertIn(work_id,[t['id'] for t in maps['tasks']])
        self.db.set_setting('today_range',{'start':7,'end':9})
        self.assertEqual(today(self.db,self.now)['stats']['break_seconds'],0)

    def test_focus_sample_carries_past_period_midpoint_and_note(self):
        self.db.add_manual_session(self.stamp(6),self.stamp(7),1,'Past hour',4,7)
        sample=samples(self.db,self.midnight,self.now)[0]
        self.assertEqual(sample['midpoint_seconds'],6*3600+1800)
        self.assertEqual(sample['seconds'],7*3600)
        self.assertEqual(sample['note'],'Past hour')
        self.assertEqual(sample['window_start'],self.stamp(6))

    def test_shop_work_calendar_days_first_opening_pauses_and_breaks(self):
        from focus_timer.insights import shop_work_history
        br=FocusTimerController(self.db).add_task('Break','#53a7ff','stopwatch')['id']
        sid=self.db.add_manual_session(self.stamp(-1),self.stamp(2),1)
        self.db.add_manual_session(self.stamp(2),self.stamp(3),br)
        self.db.conn.execute("INSERT INTO pause_events(session_id,started_at,ended_at,pause_type) VALUES (?,?,?,'manual')",(sid,self.stamp(.5),self.stamp(1)))
        for hour in (1,4):
            self.db.conn.execute('INSERT INTO shop_days(opened_at,closed_at,plan) VALUES (?,?,?)',(self.stamp(hour),self.stamp(hour+.5),'Plan'))
        self.db.conn.commit()
        first=(self.midnight-timedelta(days=2)).date().isoformat()
        result=shop_work_history(self.db,first,self.now.date().isoformat(),self.now)
        self.assertEqual([d['work_seconds'] for d in result['days']],[0,3600,5400])
        self.assertIsNone(result['days'][0]['opening_hour'])
        self.assertEqual(result['days'][2]['opening_hour'],1)
        self.assertEqual(result['days'][2]['opening_count'],2)
        self.assertEqual(result['average_seconds'],3000)
        self.assertNotIn(br,[t['id'] for t in result['days'][2]['tasks']])
        with self.assertRaises(ValueError):shop_work_history(self.db,'2026-02-03','2026-02-01',self.now)

    def test_stopwatch_continues_on_lock_but_not_suspend_or_shutdown(self):
        from tests.test_timer import FakeClock
        c=FocusTimerController(self.db)
        clock=FakeClock();c.timer.clock=clock
        c.add_task('Break','#53a7ff','stopwatch');c.start_session()
        clock.advance(10);c.on_lock();clock.advance(20)
        self.assertFalse(c.timer.paused)
        self.assertEqual(c.timer.remaining,30)
        self.assertIsNone(c.pause_id)
        c.on_suspend();clock.advance(60)
        self.assertTrue(c.timer.paused)
        self.assertEqual(c.timer.remaining,30)
        c.on_resume();self.assertTrue(c.timer.paused)
        c.pause_resume();c.pause_resume();c.on_lock()
        self.assertTrue(c.timer.paused)  # Lock never resumes a manual pause.
        c.on_shutdown();self.assertFalse(c.timer.running)

    def test_close_callback_never_waits_for_busy_controller(self):
        import threading
        from unittest.mock import Mock
        c=FocusTimerController(self.db)
        held=threading.Event();release=threading.Event();finished=threading.Event()
        def busy_tick():
            with c.lock:
                held.set();release.wait(3)
        def shutdown():
            with c.lock: finished.set()
        c.quit_app=Mock(side_effect=shutdown)
        thread=threading.Thread(target=busy_tick);thread.start();held.wait(1)
        try:
            self.assertFalse(c._dashboard_closing())
            self.assertFalse(c._dashboard_closing())
            self.assertFalse(finished.is_set())
        finally:
            release.set();thread.join(1)
        self.assertTrue(finished.wait(1))
        self.assertEqual(c.quit_app.call_count,1)
        c._exit_ready=True
        self.assertTrue(c._dashboard_closing())

    def test_lock_wake_and_shop_close_never_restart_tracking(self):
        from focus_timer.app import Api
        c=FocusTimerController(self.db);api=Api(c)
        api.open_shop('Plan',3,4);c.start_session()
        c.on_lock();self.assertTrue(c.timer.paused)
        c.on_resume();self.assertTrue(c.timer.paused)
        c.pause_resume();self.assertFalse(c.timer.paused)
        api.close_shop();self.assertFalse(c.timer.running)

    def test_crash_recovery_ends_at_last_heartbeat(self):
        sid=self.open_session_started_hours_ago(10)
        heartbeat=utc_iso(self.opened+timedelta(hours=2))
        self.db.set_setting('tracking_heartbeat',{'session_id':sid,'at':heartbeat})
        self.db.recover_open_session()
        self.assertEqual(self.ended('tracking_sessions','id',sid),heartbeat)
        self.assertEqual(self.ended('task_segments','session_id',sid),heartbeat)

    def test_crash_recovery_while_paused_ends_at_pause(self):
        sid=self.open_session_started_hours_ago(10)
        paused=utc_iso(self.opened+timedelta(hours=1))
        self.db.conn.execute("INSERT INTO pause_events(session_id,started_at,pause_type) VALUES (?,?,'manual')",(sid,paused))
        self.db.set_setting('tracking_heartbeat',{'session_id':sid,'at':utc_iso(self.opened+timedelta(hours=2))})
        self.db.recover_open_session()
        self.assertEqual(self.ended('tracking_sessions','id',sid),paused)
        self.assertEqual(self.ended('task_segments','session_id',sid),paused)

    def open_session_started_hours_ago(self,hours):
        sid=self.db.start_session(1800,5400,1)
        self.opened=self.now-timedelta(hours=hours)
        self.db.conn.execute('UPDATE tracking_sessions SET started_at=? WHERE id=?',(utc_iso(self.opened),sid))
        self.db.conn.execute('UPDATE task_segments SET started_at=? WHERE session_id=?',(utc_iso(self.opened),sid))
        self.db.conn.commit()
        return sid

    def ended(self,table,column,sid):
        return self.db.conn.execute(f'SELECT ended_at FROM {table} WHERE {column}=?',(sid,)).fetchone()[0]

    def test_minute_editor_preserves_unchanged_task_boundary(self):
        sid=self.db.add_manual_session(self.stamp(-5),self.stamp(-1),1)
        first=self.db.conn.execute('SELECT id FROM task_segments WHERE session_id=?',(sid,)).fetchone()[0]
        boundary=utc_iso(self.midnight-timedelta(hours=3)+timedelta(seconds=25,milliseconds=416))
        self.db.conn.execute('UPDATE task_segments SET ended_at=? WHERE id=?',(boundary,first))
        cur=self.db.conn.execute('INSERT INTO task_segments(session_id,task_id,started_at,ended_at) VALUES (?,?,?,?)',(sid,2,boundary,self.stamp(-1)))
        self.db.conn.commit()
        self.db.update_segment(cur.lastrowid,2,self.stamp(-3),self.stamp(-2))
        self.assertEqual(self.db.conn.execute('SELECT started_at FROM task_segments WHERE id=?',(cur.lastrowid,)).fetchone()[0],boundary)

    def test_expanded_palette_matches_ui_and_preserves_choices(self):
        import re
        from focus_timer.database import TASK_COLOR_PALETTE
        script=(Path(__file__).parents[1]/'focus_timer/ui/shared.js').read_text(encoding='utf-8')
        choices=re.search(r'const TASK_COLOR_CHOICES=\[(.*?)\]',script).group(1)
        self.assertEqual(re.findall(r'#[0-9a-f]{6}',choices),list(TASK_COLOR_PALETTE))
        self.assertEqual(len(set(TASK_COLOR_PALETTE)),20)
        for i,color in enumerate(TASK_COLOR_PALETTE):
            task=self.db.add_task('Color '+str(i),color)
            self.assertEqual(self.db.conn.execute('SELECT color FROM tasks WHERE id=?',(task,)).fetchone()[0],color)

    def test_checkin_timeout_respects_editing_and_ten_minutes(self):
        c=FocusTimerController(self.db);c.start_session();c.dismiss_panel();c._checkpoint_due(True)
        checkpoint=c.current_checkpoint_id
        self.assertEqual(c._panel_timer.interval,600)
        c.panel_activity(True);c._timeout_panel(checkpoint)
        self.assertEqual(c.current_checkpoint_id,checkpoint)
        c.panel_activity(False);c._timeout_panel(checkpoint)
        self.assertIsNone(c.current_checkpoint_id)
        c.stop_session()

    def test_task_mode_and_shop_records(self):
        from focus_timer.app import Api
        c=FocusTimerController(self.db);api=Api(c)
        task=c.add_task('Break','#53a7ff','stopwatch')['id']
        c.start_session();self.assertEqual(c.timer.mode,'stopwatch')
        c.select_task(1);self.assertEqual(c.timer.mode,'timer')
        self.assertEqual(c.timer.remaining,1800)
        self.assertEqual(c.panel['mode'],'wrapup');c.stop_session()
        self.assertTrue(api.open_shop('Plan',3,8)['ok'])
        self.assertIn('error',api.open_shop('Duplicate',4,6))
        self.assertTrue(api.close_shop()['ok'])
        records=api.shop_records();self.assertEqual(records[0]['expected_difficulty'],8)
        self.assertIsNotNone(records[0]['closed_at'])

    def test_daily_totals_inclusive_no_invented_days(self):
        from focus_timer.insights import daily_totals,shop_summary
        sid=self.db.add_manual_session(self.stamp(-23),self.stamp(-22),1,'',5,4)
        first=(self.midnight-timedelta(days=2)).date().isoformat()
        last=self.midnight.date().isoformat()
        days=daily_totals(self.db,first,last)
        self.assertEqual(len(days),3)
        self.assertEqual(days[0]['total'],0)
        self.assertEqual(days[1]['total'],3600)
        self.assertEqual(days[1]['effective'],3600)
        summary=shop_summary(self.db,self.stamp(-24),self.stamp(0))
        self.assertEqual(summary['actual_difficulty'],4)
        self.assertEqual(summary['best_focus_period']['seconds'],3600)

    def setUp(self):
        self.root=Path.cwd()/'.test-runtime'/uuid.uuid4().hex
        self.root.mkdir(parents=True)
        self.db=FocusDatabase(self.root/'test.db')
        self.midnight=datetime.combine(datetime.now().date(),datetime.min.time()).astimezone()
        self.now=self.midnight+timedelta(hours=13,minutes=22)
    def tearDown(self):
        self.db.close()
    def stamp(self,h):return utc_iso(self.midnight+timedelta(hours=h))
    def test_midnight_session_does_not_leak_yesterday_notes_or_ratings(self):
        sid=self.db.add_manual_session(self.stamp(-2),self.stamp(10),1)
        self.db.add_check_in(sid,self.stamp(-2),self.stamp(-1),'yesterday',1,10)
        self.db.add_check_in(sid,self.stamp(6),self.stamp(8),'today',5,2)
        data=today(self.db,self.now)
        self.assertEqual([n['note'] for n in data['notes']],['today'])
        self.assertEqual(data['stats']['average_focus'],5)
        self.assertEqual(data['stats']['longest_session_seconds'],36000)
        self.db.set_setting('today_range',{'start':6,'end':9})
        data=today(self.db,self.now)
        self.assertEqual(data['timeline']['total_seconds'],10800)
        self.assertEqual(data['stats']['longest_session_seconds'],10800)
        self.assertEqual(data['stats']['effective_seconds'],7200)
        self.assertEqual(data['stats']['unrated_seconds'],3600)
    def test_effective_time_excludes_pauses_and_overlapping_ratings(self):
        sid=self.db.add_manual_session(self.stamp(6),self.stamp(8),2)
        self.db.add_check_in(sid,self.stamp(6),self.stamp(8),'full',5,5)
        self.db.add_check_in(sid,self.stamp(6),self.stamp(7),'overlap',1,9)
        self.db.conn.execute("INSERT INTO pause_events(session_id,started_at,ended_at,pause_type) VALUES (?,?,?,'manual')",(sid,self.stamp(6),self.stamp(6.5)))
        self.db.conn.commit()
        data=today(self.db,self.now)
        self.assertEqual(data['timeline']['total_seconds'],5400)
        self.assertEqual(data['stats']['effective_seconds'],5400)
        self.assertEqual(data['stats']['unrated_seconds'],0)
    def test_heatmap_range_changes_grid_and_metrics(self):
        self.db.add_manual_session(self.stamp(-24*40+6),self.stamp(-24*40+8),1,'old',2,9)
        self.db.add_manual_session(self.stamp(6),self.stamp(7),1,'new',5,3)
        month=heatmaps(self.db,'30d',self.now)
        quarter=heatmaps(self.db,'90d',self.now)
        self.assertEqual(month['heatmap_days'],30)
        self.assertEqual(quarter['heatmap_days'],90)
        self.assertEqual(month['tasks'][0]['metrics']['showed_up'],1)
        self.assertEqual(quarter['tasks'][0]['metrics']['showed_up'],2)
        self.assertEqual(month['tasks'][0]['seconds'],3600)
        self.assertEqual(quarter['tasks'][0]['seconds'],10800)
    def test_jot_survives_due_checkpoint_and_only_then_presents_it(self):
        c=FocusTimerController(self.db)
        c.start_session();c.dismiss_panel();c.open_jot()
        snapshot=c._jot_snapshot['at']
        c._checkpoint_due(True)
        self.assertEqual(c.panel['mode'],'jot')
        c.save_jot('Long thought '+('word '*1000))
        self.assertEqual(c.panel['mode'],'periodic')
        self.assertTrue(c.panel['rating_due'])
        row=c.get_jots()[0]
        self.assertEqual(row['created_at'],snapshot)
        self.assertGreater(len(row['text'].split()),1000)
        c.stop_session()
    def test_jot_without_checkpoint_does_not_invent_one(self):
        c=FocusTimerController(self.db);c.open_jot();c.save_jot('idea')
        self.assertIsNone(c.panel)
        self.assertEqual(self.db.conn.execute('SELECT count(*) FROM timer_checkpoints').fetchone()[0],0)

if __name__=='__main__':unittest.main()
