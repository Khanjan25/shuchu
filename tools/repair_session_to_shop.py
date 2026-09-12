"""Explicit, audited repair using a user-approved recorded shop closure."""
import argparse
import sqlite3
from datetime import datetime
from contextlib import closing
from focus_timer.database import FocusDatabase, default_data_dir
from focus_timer.timeutil import parse_utc

args=argparse.ArgumentParser();args.add_argument('session',type=int);args.add_argument('shop',type=int)
options=args.parse_args()
path=default_data_dir()/'focus_timer.db'
with closing(sqlite3.connect(path)) as source:
    if source.execute('SELECT 1 FROM tracking_sessions WHERE ended_at IS NULL').fetchone():
        raise RuntimeError('Close active tracking before repair')
    backup=path.parent/'backups'/('before-shop-repair-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.db')
    backup.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(backup)) as target:source.backup(target)
db=FocusDatabase(path)
try:
    session=db.conn.execute('SELECT * FROM tracking_sessions WHERE id=?',(options.session,)).fetchone()
    shop=db.conn.execute('SELECT * FROM shop_days WHERE id=?',(options.shop,)).fetchone()
    assert session and shop and shop['closed_at']
    end=shop['closed_at']
    assert parse_utc(shop['opened_at'])<=parse_utc(session['started_at'])<parse_utc(end)<parse_utc(session['ended_at'])
    db.update_session_times(options.session,session['started_at'],end)
    with db.conn:
        for pause in db.conn.execute('SELECT * FROM pause_events WHERE session_id=?',(options.session,)).fetchall():
            if pause['ended_at'] and parse_utc(pause['ended_at'])>parse_utc(end):
                assert parse_utc(pause['started_at'])<parse_utc(end)
                db.conn.execute('UPDATE pause_events SET ended_at=? WHERE id=?',(end,pause['id']))
                after=dict(pause);after['ended_at']=end
                db._record_history_revision('pause',pause['id'],dict(pause),after)
    print('Corrected session',options.session,'to',end,'Backup:',backup)
finally:db.close()
