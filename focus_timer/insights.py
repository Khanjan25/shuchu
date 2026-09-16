"""Read-only range projections. Stored timestamps and calendar days never move."""
from datetime import datetime, timedelta
from .timeutil import parse_utc, utc_iso, format_period, format_local


def is_break(task):
    """Break is a task category, not a synonym for stopwatch mode."""
    return task['name'].strip().casefold() == 'break'


def active_parts(db, start, end):
    result = []
    for row in db.conn.execute(
        "SELECT s.*,t.name,t.color,t.built_in FROM task_segments s JOIN tasks t ON t.id=s.task_id "
        "WHERE s.started_at<? AND COALESCE(s.ended_at,?)>?", (utc_iso(end), utc_iso(end), utc_iso(start)),
    ):
        a, b = max(start, parse_utc(row['started_at'])), min(end, parse_utc(row['ended_at']) if row['ended_at'] else end)
        pauses = [(parse_utc(p['started_at']), parse_utc(p['ended_at']) if p['ended_at'] else end)
                  for p in db.conn.execute('SELECT * FROM pause_events WHERE session_id=?', (row['session_id'],))]
        for left, right in db._subtract_pauses(a, b, pauses):
            if right > left:
                result.append({**dict(row), 'a': left, 'b': right, 'seconds': (right-left).total_seconds()})
    return sorted(result, key=lambda p: p['a'])


def samples(db, start, end):
    result = []
    for row in db.conn.execute(
        'SELECT * FROM check_ins WHERE window_end>? AND window_end<=? ORDER BY window_end,id',
        (utc_iso(start), utc_iso(end)),
    ):
        if row['focus_rating'] is None and row['difficulty_rating'] is None:
            continue
        parts = active_parts(db, parse_utc(row['window_start']), parse_utc(row['window_end']))
        parts = [p for p in parts if p['session_id'] == row['session_id']]
        totals = {}
        for p in parts:
            totals[p['task_id']] = totals.get(p['task_id'], 0) + p['seconds']
        task = max(parts, key=lambda p: totals[p['task_id']], default=None)
        moment = parse_utc(row['window_end']).astimezone()
        midpoint = (parse_utc(row['window_start']) + (parse_utc(row['window_end'])-parse_utc(row['window_start']))/2).astimezone()
        result.append({'id': row['id'], 'time': format_local(row['window_end']),
                       'at': row['window_end'], 'seconds': moment.hour*3600+moment.minute*60+moment.second,
                       'midpoint_at': utc_iso(midpoint), 'midpoint_seconds': midpoint.hour*3600+midpoint.minute*60+midpoint.second,
                       'window_start': row['window_start'], 'window_end': row['window_end'],
                       'note': row['note'], 'period': format_period(row['window_start'], row['window_end']),
                       'focus': row['focus_rating'], 'difficulty': row['difficulty_rating'],
                       'task': task['name'] if task else 'Unassigned',
                       'task_id': task['task_id'] if task else None,
                       'color': task['color'] if task else '#8292aa',
                       'distraction_id': row['distraction_id']})
    return result


def today(db, now=None):
    now = now or datetime.now().astimezone()
    # Naive local dates converted by astimezone use Windows' historical DST rules.
    midnight = datetime.combine(now.date(), datetime.min.time())
    pref = db.get_setting('today_range', {'start': 0, 'end': 'present'})
    hour = min(max(0, int(pref['start'])), now.hour)
    start = (midnight + timedelta(hours=hour)).astimezone()
    ending = pref['end']
    end = now if ending == 'present' else min(now, (midnight+timedelta(hours=int(ending))).astimezone())
    if end <= start:
        end = now
        ending = 'present'
    parts = active_parts(db, start, end)
    rated = samples(db, start, end)
    task_totals, session_totals = {}, {}
    for p in parts:
        task_totals[p['task_id']] = task_totals.get(p['task_id'], 0)+p['seconds']
        session_totals[p['session_id']] = session_totals.get(p['session_id'], 0)+p['seconds']
    notes = []
    for session in db.session_history(local_date=now.date().isoformat()):
        for n in session['notes']:
            # Use the observation's end, not session membership or creation date.
            moment = parse_utc(n['end_at'] or n['created_at'])
            if start < moment <= end and n['note'].strip():
                notes.append({**n, 'time': format_local(n['end_at'] or n['created_at'])})
    effective = covered = 0.0
    # Edited observation windows may overlap: count each active second at most once.
    for p in parts:
        remaining = [(p['a'], p['b'])]
        for c in db.conn.execute('SELECT * FROM check_ins WHERE session_id=? AND focus_rating IS NOT NULL ORDER BY window_end DESC,id DESC', (p['session_id'],)):
            a,b = parse_utc(c['window_start']),parse_utc(c['window_end'])
            for left,right in remaining:
                seconds = max(0,(min(right,b)-max(left,a)).total_seconds())
                covered += seconds
                effective += seconds*c['focus_rating']/5
            remaining = [q for left,right in remaining for q in db._subtract_pauses(left,right,[(a,b)])]
    most_id = max(task_totals,key=task_totals.get,default=None)
    most = next((p for p in parts if p['task_id']==most_id),None)
    def mean(key):
        values=[r[key] for r in rated if r[key] is not None]
        return round(sum(values)/len(values),1) if values else None
    segments=[]
    for p in parts:
        a,b=p['a'].astimezone(),p['b'].astimezone()
        segments.append({'task_id':p['task_id'],'name':p['name'],'color':p['color'],
                         'seconds':p['seconds'],'start_seconds':a.hour*3600+a.minute*60+a.second,
                         'end_seconds':b.hour*3600+b.minute*60+b.second,
                         'period':format_period(utc_iso(p['a']),utc_iso(p['b']))})
    total=sum(p['seconds'] for p in parts)
    shares = [{**dict(t), 'seconds':task_totals.get(t['id'],0)} for t in db.tasks(include_archived=True)
              if task_totals.get(t['id'],0)]
    return {'date':now.date().isoformat(),'range':{'start':hour,'end':ending,'current_hour':now.hour},
            'timeline':{'segments':segments,'total_seconds':total},'notes':sorted(notes,key=lambda n:n['end_at'],reverse=True),
            'task_shares':shares,
            'samples':rated,'missing_core':[dict(t) for t in db.tasks() if t['built_in'] and not task_totals.get(t['id'])],
            'stats':{'average_focus':mean('focus'),'average_difficulty':mean('difficulty'),
                     'longest_session_seconds':max(session_totals.values(),default=0),
                     'most_worked_task':{'name':most['name'],'seconds':task_totals[most_id]} if most else None,
                     'effective_seconds':effective,'unrated_seconds':max(0,total-covered),
                     'break_seconds':sum(p['seconds'] for p in parts if is_break(p))}}


def effective_for_parts(db, parts):
    effective = 0.0
    for p in parts:
        remaining=[(p['a'],p['b'])]
        for c in db.conn.execute('SELECT * FROM check_ins WHERE session_id=? AND focus_rating IS NOT NULL ORDER BY window_end DESC,id DESC',(p['session_id'],)):
            a,b=parse_utc(c['window_start']),parse_utc(c['window_end'])
            for left,right in remaining:
                effective+=max(0,(min(right,b)-max(left,a)).total_seconds())*c['focus_rating']/5
            remaining=[q for left,right in remaining for q in db._subtract_pauses(left,right,[(a,b)])]
    return effective


def daily_totals(db, first, last):
    from datetime import date
    first,last=date.fromisoformat(first),date.fromisoformat(last)
    if last<first: raise ValueError('End date must be on or after start date')
    if (last-first).days>3660: raise ValueError('Choose up to ten years at a time')
    result=[]
    now=datetime.now().astimezone()
    for i in range((last-first).days+1):
        day=first+timedelta(days=i)
        a=datetime.combine(day,datetime.min.time()).astimezone()
        b=min(now,datetime.combine(day+timedelta(days=1),datetime.min.time()).astimezone())
        parts=active_parts(db,a,b) if b>a else []
        result.append({'date':day.isoformat(),'total':sum(p['seconds'] for p in parts),
                       'effective':effective_for_parts(db,parts),'has_data':bool(parts)})
    return result


def shop_summary(db, opened_at, closed_at):
    a,b=parse_utc(opened_at),parse_utc(closed_at)
    ratings=samples(db,a,b)
    difficulties=[s['difficulty'] for s in ratings if s['difficulty'] is not None]
    candidates=[]
    for c in db.conn.execute('SELECT * FROM check_ins WHERE window_end>? AND window_end<=? AND focus_rating IS NOT NULL',(opened_at,closed_at)):
        for p in active_parts(db,max(a,parse_utc(c['window_start'])),min(b,parse_utc(c['window_end']))):
            if p['session_id']==c['session_id']:
                candidates.append({'focus':c['focus_rating'],'task_id':p['task_id'],'task':p['name'],'start':utc_iso(p['a']),'end':utc_iso(p['b']),'seconds':p['seconds']})
    # Combine adjacent equally rated spans of the same task; never bridge a pause.
    merged=[]
    for p in sorted(candidates,key=lambda p:p['start']):
        if merged and all(merged[-1][k]==p[k] for k in ('task_id','focus')) and merged[-1]['end']==p['start']:
            merged[-1]['end']=p['end'];merged[-1]['seconds']+=p['seconds']
        else: merged.append(p.copy())
    best=max(merged,key=lambda p:(p['focus'],p['seconds']),default=None)
    return {'best_focus_period':best,'actual_difficulty':round(sum(difficulties)/len(difficulties),2) if difficulties else None,
            'difficulty_samples':len(difficulties)}


def shop_work_history(db, first='', last='', now=None):
    """Calendar-day comparison; first opening that day, active work excluding Break."""
    from datetime import date
    now = now or datetime.now().astimezone()
    shops = list(db.conn.execute('SELECT opened_at FROM shop_days ORDER BY opened_at'))
    oldest = db.conn.execute('SELECT min(started_at) FROM task_segments').fetchone()[0]
    known = [parse_utc(r['opened_at']).astimezone().date() for r in shops]
    if oldest:
        known.append(parse_utc(oldest).astimezone().date())
    start = date.fromisoformat(first) if first else min(known, default=now.date())
    end = min(date.fromisoformat(last), now.date()) if last else now.date()
    if end < start:
        raise ValueError('End date must be on or after start date')
    if (end-start).days > 3660:
        raise ValueError('Choose up to ten years at a time')
    openings = {}
    for r in shops:
        local = parse_utc(r['opened_at']).astimezone()
        openings.setdefault(local.date(), []).append(local)
    a = datetime.combine(start, datetime.min.time()).astimezone()
    b = min(now, datetime.combine(end+timedelta(days=1), datetime.min.time()).astimezone())
    by_day = {}
    for p in active_parts(db, a, b):
        if is_break(p):
            continue
        cursor = p['a']
        while cursor < p['b']:
            day = cursor.astimezone().date()
            boundary = min(p['b'], datetime.combine(day+timedelta(days=1),datetime.min.time()).astimezone())
            bucket = by_day.setdefault(day, {})
            t = bucket.setdefault(p['task_id'], {'id':p['task_id'],'name':p['name'],'color':p['color'],'seconds':0})
            t['seconds'] += (boundary-cursor).total_seconds()
            cursor = boundary
    days = []
    for i in range((end-start).days+1):
        day = start+timedelta(days=i)
        tasks = list(by_day.get(day, {}).values())
        opening = openings.get(day, [])
        days.append({'date':day.isoformat(),'work_seconds':sum(t['seconds'] for t in tasks),'tasks':tasks,
                     'opened_at':utc_iso(opening[0]) if opening else None,
                     'opening_hour':opening[0].hour+opening[0].minute/60+opening[0].second/3600 if opening else None,
                     'opening_count':len(opening)})
    return {'days':days,'average_seconds':sum(d['work_seconds'] for d in days)/len(days) if days else 0,
            'first':start.isoformat(),'last':end.isoformat()}


def heatmaps(db, range_key='30d', now=None):
    now=now or datetime.now().astimezone()
    days={'30d':30,'90d':90,'365d':365}.get(range_key)
    earliest=db.conn.execute('SELECT min(started_at) FROM task_segments').fetchone()[0]
    first=now.date()-timedelta(days=days-1) if days else (parse_utc(earliest).astimezone().date() if earliest else now.date())
    first=min(first,now.date())
    start=datetime.combine(first,datetime.min.time()).astimezone()
    parts=active_parts(db,start,now)
    ratings=samples(db,start,now)
    tasks=[]
    for task in db.tasks(include_archived=True):
        if is_break(task):
            continue
        daily={}
        for p in parts:
            if p['task_id']!=task['id']:continue
            cursor=p['a']
            while cursor<p['b']:
                local=cursor.astimezone()
                boundary=min(p['b'],datetime.combine(local.date()+timedelta(days=1),datetime.min.time()).astimezone())
                key=local.date().isoformat()
                daily[key]=daily.get(key,0)+(boundary-cursor).total_seconds()
                cursor=boundary
        days_count=(now.date()-first).days+1
        best={}
        for key in ('focus','difficulty'):
            groups={}
            for s in ratings:
                if s['task_id']==task['id'] and s[key] is not None:
                    day=parse_utc(s['at']).astimezone().date().isoformat()
                    groups.setdefault(day,[]).append(s[key])
            averages={day:sum(v)/len(v) for day,v in groups.items()}
            day=max(averages,key=averages.get,default=None)
            best[key]={'date':day,'value':round(averages[day],2),'samples':len(groups[day])} if day else None
        longest=max(daily,key=daily.get,default=None)
        tasks.append({'id':task['id'],'name':task['name'],'color':task['color'],'active':bool(task['active']),
                      'seconds':sum(daily.values()),'days':daily,'metrics':{
                          'showed_up':len(daily),'days':days_count,'percent':round(len(daily)/days_count*100,1),
                          'longest':{'date':longest,'seconds':daily[longest]} if longest else None,
                          'best_focus':best['focus'],'highest_difficulty':best['difficulty'],
                          'average_active_day':sum(daily.values())/len(daily) if daily else 0}})
    return {'tasks':tasks,'heatmap_start':first.isoformat(),'heatmap_days':(now.date()-first).days+1}
