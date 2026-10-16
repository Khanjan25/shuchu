"""Optional prediction/outcome records for one continuous task stretch.

Consistency matters more than completeness. Keep both captures short, optional,
and separate from focus/difficulty scores and existing notes in future redesigns.
"""
from datetime import timedelta
import json

from .timeutil import parse_utc, utc_iso

FEELINGS = ('anxious', 'frustrated', 'inadequate', 'ashamed', 'bored',
            'overwhelmed', 'left behind', 'other')
PREDICTION_SECONDS = 300


def short_text(value, limit):
    value = str(value or '').strip()
    if len(value) > limit:
        raise ValueError(f'Keep this field to {limit} characters.')
    return value or None


def rating(value):
    if value is None or value == '':
        return None
    if isinstance(value, bool) or str(value) not in {str(i) for i in range(1, 11)}:
        raise ValueError('Discomfort must be a whole number from 1 to 10.')
    return int(value)


def yes_no(value):
    if value is None or value == '':
        return None
    if value is True or value == 1:
        return 1
    if value is False or value == 0:
        return 0
    raise ValueError('Choose Yes or No, or leave blank.')


def save_prediction(db, segment_id, target='', expected=None, now=None):
    now = now or utc_iso()
    segment = db.conn.execute('SELECT * FROM task_segments WHERE id=?', (segment_id,)).fetchone()
    if not segment or segment['ended_at']:
        raise ValueError('This task stretch has ended; its prediction cannot be changed.')
    if parse_utc(now) >= parse_utc(segment['started_at']) + timedelta(seconds=PREDICTION_SECONDS):
        raise ValueError('The five-minute prediction window has ended.')
    existing = db.conn.execute('SELECT prediction_saved_at FROM session_reflections WHERE segment_id=?', (segment_id,)).fetchone()
    if existing and existing[0]:
        raise ValueError('The original prediction is already saved.')
    target, expected = short_text(target, 160), rating(expected)
    if target is None and expected is None:
        return
    with db.conn:
        db.conn.execute('INSERT INTO session_reflections(segment_id,target,expected_discomfort,prediction_saved_at) '
                        'VALUES (?,?,?,?) ON CONFLICT(segment_id) DO UPDATE SET '
                        'target=excluded.target,expected_discomfort=excluded.expected_discomfort,prediction_saved_at=excluded.prediction_saved_at',
                        (segment_id, target, expected, now))


def save_outcome(db, segment_id, values):
    segment = db.conn.execute('SELECT ended_at FROM task_segments WHERE id=?', (segment_id,)).fetchone()
    if not segment or not segment['ended_at']:
        raise ValueError('Finish or switch tasks before recording the outcome.')
    actual = rating(values.get('actual_discomfort'))
    finished, interrupted = yes_no(values.get('target_finished')), yes_no(values.get('interrupted'))
    feelings = values.get('feelings') or []
    if not isinstance(feelings, list) or any(f not in FEELINGS for f in feelings):
        raise ValueError('Choose feelings from the list.')
    feelings = [f for f in FEELINGS if f in feelings]
    other = short_text(values.get('other_feeling'), 40) if 'other' in feelings else None
    interruption = short_text(values.get('interruption'), 240) if interrupted == 1 else None
    response = short_text(values.get('response'), 240) if interrupted == 1 else None
    if actual is None and finished is None and not feelings and interrupted is None:
        return
    with db.conn:
        db.conn.execute('INSERT INTO session_reflections(segment_id,actual_discomfort,target_finished,feelings_json,'
                        'other_feeling,interrupted,interruption,response,outcome_saved_at) VALUES (?,?,?,?,?,?,?,?,?) '
                        'ON CONFLICT(segment_id) DO UPDATE SET actual_discomfort=excluded.actual_discomfort,'
                        'target_finished=excluded.target_finished,feelings_json=excluded.feelings_json,'
                        'other_feeling=excluded.other_feeling,interrupted=excluded.interrupted,'
                        'interruption=excluded.interruption,response=excluded.response,outcome_saved_at=excluded.outcome_saved_at',
                        (segment_id, actual, finished, json.dumps(feelings) if feelings else None,
                         other, interrupted, interruption, response, utc_iso()))


def reflection(db, segment_id):
    row = db.conn.execute('SELECT * FROM session_reflections WHERE segment_id=?', (segment_id,)).fetchone()
    return dict(row) if row else {}
