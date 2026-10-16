import json
import sqlite3
import unittest
import uuid
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from focus_timer.app import FocusTimerController
from focus_timer.database import FocusDatabase
from focus_timer.exporter import export_data
from focus_timer.prediction import save_prediction, save_outcome, reflection
from focus_timer.timeutil import parse_utc, utc_iso
from tests.test_timer import FakeClock


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.root=Path.cwd()/'.test-runtime'/uuid.uuid4().hex
        self.db=FocusDatabase(self.root/'test.db')
        self.c=FocusTimerController(self.db)
        self.clock=FakeClock();self.c.timer.clock=self.clock

    def tearDown(self):
        self.c._closing=True
        self.c._cancel_prediction()
        if self.c._panel_timer:self.c._panel_timer.cancel()
        self.db.close()

    def start(self):
        self.c.start_session()
        return self.c.panel['segment_id']

    def test_prediction_never_delays_timer_or_stopwatch(self):
        for task in (1,self.c.add_task('Break','#53a7ff','stopwatch')['id']):
            self.c.select_task(task)
            segment=self.start()
            self.clock.advance(12)
            self.assertTrue(self.c.timer.running)
            self.assertFalse(self.c.timer.paused)
            self.assertEqual(self.c.panel['mode'],'prediction')
            self.assertEqual(round(self.c.timer.remaining),12 if self.c.timer.mode=='stopwatch' else 1788)
            self.assertNotIn('error',self.c.save_prediction(segment,'Read two pages',7))
            self.assertIsNone(self.c.panel)
            self.c.stop_session();self.c.dismiss_panel()

    def test_prediction_is_original_and_cannot_be_changed_after_finish(self):
        segment=self.start()
        self.c.save_prediction(segment,'Attempt one problem',8)
        original=reflection(self.db,segment)
        with self.assertRaises(ValueError):save_prediction(self.db,segment,'Rewrite',1)
        self.c.stop_session()
        self.assertEqual(self.c.panel['reflection']['target'],'Attempt one problem')
        with self.assertRaises(ValueError):save_prediction(self.db,segment,'Hindsight',1)
        self.c.save_reflection_outcome(segment,{'actual_discomfort':3,'target_finished':True})
        after=reflection(self.db,segment)
        self.assertEqual(after['expected_discomfort'],8)
        self.assertEqual(after['prediction_saved_at'],original['prediction_saved_at'])
        self.assertIsNone(after['feelings_json'])
        self.assertIsNone(after['interrupted'])

    def test_five_minute_deadline_not_extended_by_typing_or_checkpoints(self):
        segment=self.start()
        self.assertLessEqual(self.c._prediction_timer.interval,300)
        self.c.panel_activity(True)
        self.c._checkpoint_due(True)
        self.assertEqual(self.c.panel['mode'],'prediction')
        self.c._expire_prediction(segment)
        self.assertEqual(self.c.panel['mode'],'periodic')
        self.assertEqual(reflection(self.db,segment),{})
        self.assertTrue(self.c.timer.running)
        self.assertIn('error',self.c.save_prediction(segment,'Too late',5))

    def test_database_enforces_deadline_and_validation_without_ui(self):
        segment=self.start()
        started=self.db.conn.execute('SELECT started_at FROM task_segments WHERE id=?',(segment,)).fetchone()[0]
        at_deadline=utc_iso(parse_utc(started)+timedelta(seconds=300))
        with self.assertRaises(ValueError):save_prediction(self.db,segment,'Late',2,now=at_deadline)
        for value in (0,11,True,4.5):
            with self.assertRaises(ValueError):save_prediction(self.db,segment,'Target',value)
        with self.assertRaises(ValueError):save_prediction(self.db,segment,'x'*161,None)
        self.assertEqual(reflection(self.db,segment),{})

    def test_blank_fields_and_skip_create_no_meaningless_records(self):
        segment=self.start();self.c.save_prediction(segment,' ',None)
        self.c.stop_session();self.c.save_reflection_outcome(segment,{})
        self.assertEqual(reflection(self.db,segment),{})
        self.assertEqual(self.db.conn.execute('SELECT count(*) FROM task_wrapups').fetchone()[0],0)

    def test_finished_and_interrupted_are_independent_multiple_feelings(self):
        segment=self.start();self.c.dismiss_panel();self.c.stop_session()
        values={'actual_discomfort':6,'target_finished':True,'interrupted':True,
                'feelings':['anxious','frustrated','other'],'other_feeling':'uncertain',
                'interruption':'Stuck on the first paragraph','response':'Tried a smaller step'}
        self.c.save_reflection_outcome(segment,values,'Existing task note')
        row=reflection(self.db,segment)
        self.assertEqual((row['target_finished'],row['interrupted']),(1,1))
        self.assertEqual(json.loads(row['feelings_json']),['anxious','frustrated','other'])
        self.assertEqual(row['other_feeling'],'uncertain')
        self.assertIsNone(row['expected_discomfort'])
        self.assertEqual(self.db.conn.execute('SELECT count(*) FROM task_wrapups').fetchone()[0],1)
        self.assertEqual(self.db.conn.execute('SELECT count(*) FROM check_ins').fetchone()[0],0)

    def test_hidden_interruption_and_other_do_not_save_stale_answers(self):
        segment=self.start();self.c.dismiss_panel();self.c.stop_session()
        self.c.save_reflection_outcome(segment,{'interrupted':False,'interruption':'Old text',
             'response':'Old response','feelings':['bored'],'other_feeling':'Old custom'})
        row=reflection(self.db,segment)
        self.assertEqual(row['interrupted'],0)
        self.assertIsNone(row['interruption']);self.assertIsNone(row['response']);self.assertIsNone(row['other_feeling'])
        self.assertIsNone(row['target_finished']);self.assertIsNone(row['actual_discomfort'])

    def test_switch_tracks_new_task_while_wrapups_queue_for_correct_segments(self):
        a=self.start();self.c.save_prediction(a,'First',9)
        self.c.select_task(2)
        self.assertTrue(self.c.timer.running)
        self.assertEqual(self.c.panel['segment_id'],a)
        b=self.c.pending_prediction['id']
        self.c.select_task(3)
        self.assertEqual(self.c.panel['segment_id'],a)
        self.c.save_reflection_outcome(a,{'actual_discomfort':2})
        self.assertEqual(self.c.panel['segment_id'],b)
        self.c.dismiss_panel()
        self.assertEqual(self.c.panel['mode'],'prediction')
        self.assertEqual(self.c.pending_prediction['task_id'],3)
        self.assertIn('error',self.c.save_reflection_outcome(a,{'actual_discomfort':10}))
        self.assertEqual(reflection(self.db,a)['actual_discomfort'],2)

    def test_jot_has_priority_and_expired_prediction_does_not_return(self):
        segment=self.start();self.c.open_jot();self.c._expire_prediction(segment)
        self.assertEqual(self.c.panel['mode'],'jot')
        self.c.select_task(2)
        self.assertEqual(self.c.panel['mode'],'jot')
        self.c.save_jot('A separate idea')
        self.assertEqual(self.c.panel['mode'],'wrapup')
        self.assertEqual(self.c.panel['segment_id'],segment)
        self.c.dismiss_panel()
        self.assertEqual(self.c.panel['mode'],'prediction')

    def test_pause_does_not_finish_or_restart_prediction(self):
        segment=self.start();self.c.pause_resume();self.c.pause_resume()
        self.assertEqual(self.c.panel['segment_id'],segment)
        self.assertEqual(self.db.conn.execute('SELECT count(*) FROM task_segments').fetchone()[0],1)

    def test_shutdown_no_wrapup_and_no_prediction_write_afterwards(self):
        segment=self.start();self.c.on_shutdown()
        self.assertIsNone(self.c.panel)
        self.assertIsNone(self.c.pending_prediction)
        with self.assertRaises(ValueError):save_prediction(self.db,segment,'After shutdown',2)

    def test_pre_v6_backup_and_export_join(self):
        segment=self.start();self.c.save_prediction(segment,'Small step',6)
        self.c.stop_session();self.c.save_reflection_outcome(segment,{'actual_discomfort':4})
        self.assertEqual(self.c.get_reflection_history()[0]['segment_id'],segment)
        output=export_data(self.db,self.root/'export')
        records=[json.loads(line) for line in output.read_text(encoding='utf-8').splitlines()]
        row=next(r for r in records if r['record_type']=='session_reflections')
        self.assertEqual((row['expected_discomfort'],row['actual_discomfort']),(6,4))
        outside=export_data(self.db,self.root/'outside','2099-01-01','2099-01-02')
        self.assertFalse(any(json.loads(line)['record_type']=='session_reflections' for line in outside.read_text(encoding='utf-8').splitlines()))
        self.db.conn.execute('UPDATE schema_meta SET version=5');self.db.conn.commit()
        self.db._backup_if_needed()
        self.assertTrue(list((self.root/'backups').glob('*pre-v5.db')))
        with closing(sqlite3.connect(next((self.root/'backups').glob('*pre-v5.db')))) as backup:
            self.assertEqual(backup.execute('SELECT version FROM schema_meta').fetchone()[0],5)

    def test_existing_v5_database_migrates_without_changing_history(self):
        old_path=self.root/'old.db'
        old=FocusDatabase(old_path)
        sid=old.add_manual_session('2026-10-01T12:00:00.000Z','2026-10-01T13:00:00.000Z',1,'Original note',3,7)
        old.conn.execute('DROP TABLE session_reflections')
        old.conn.execute('UPDATE schema_meta SET version=5');old.conn.commit();old.close()
        migrated=FocusDatabase(old_path)
        try:
            self.assertEqual(migrated.conn.execute('SELECT version FROM schema_meta').fetchone()[0],6)
            self.assertEqual(migrated.conn.execute('SELECT note FROM check_ins WHERE session_id=?',(sid,)).fetchone()[0],'Original note')
            self.assertEqual(migrated.conn.execute('SELECT count(*) FROM session_reflections').fetchone()[0],0)
            self.assertEqual(migrated.conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        finally:migrated.close()


if __name__=='__main__':unittest.main()
