"""Populated, isolated WebView chart/layout checks with screenshots for review."""
import base64
import json
import time
import uuid
from datetime import datetime,timedelta
from pathlib import Path
import webview
from focus_timer.app import FocusTimerController,Api
from focus_timer.database import FocusDatabase
from focus_timer.insights import shop_summary
from focus_timer.timeutil import utc_iso


def main():
    root=Path.cwd()/'.test-runtime'/uuid.uuid4().hex
    db=FocusDatabase(root/'test.db')
    day=datetime.combine(datetime.now().date(),datetime.min.time()).astimezone()
    elapsed=(datetime.now().astimezone()-day).total_seconds()
    c=FocusTimerController(db)
    br=c.add_task('Break','#53a7ff','stopwatch')['id']
    for n in range(14):
        start=day-timedelta(days=n)+timedelta(hours=1+n%5)
        end=start+timedelta(hours=2+n%4)
        if n==0:
            start=day+timedelta(seconds=elapsed*.1)
            end=day+timedelta(seconds=elapsed*.4)
        task=n%4+1
        db.add_manual_session(utc_iso(start),utc_iso(end),task,'A clear next step. Testing notes in the hover, with enough detail to read comfortably.',n%5+1,n%10+1)
        summary=shop_summary(db,utc_iso(start),utc_iso(end))
        with db.conn:
            db.conn.execute('INSERT INTO shop_days(opened_at,closed_at,plan,opening_focus,expected_difficulty,summary_json) VALUES (?,?,?,?,?,?)',
                (utc_iso(start),utc_iso(end),'Work on the core tasks. Leave a clear next step for tomorrow.',3,6,json.dumps(summary)))
    db.add_manual_session(utc_iso(day+timedelta(seconds=elapsed*.5)),utc_iso(day+timedelta(seconds=elapsed*.7)),br)
    mini=webview.create_window('Shuchu chart test mini',str(Path.cwd()/'focus_timer/ui/mini.html'),js_api=Api(c),width=180,height=180,frameless=True,hidden=True)
    dash=webview.create_window('Shuchu chart test',str(Path.cwd()/'focus_timer/ui/dashboard.html'),js_api=Api(c),width=1180,height=900)
    c.attach_windows(mini,dash)
    errors=[]

    def capture(name):
        from System import Action
        pending={}
        def grab():pending['task']=dash.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync('Page.captureScreenshot','{}')
        dash.native.webview.BeginInvoke(Action(grab))
        for _ in range(100):
            if 'task' in pending and pending['task'].IsCompleted:break
            time.sleep(.05)
        out=Path.cwd()/'.artifacts';out.mkdir(exist_ok=True)
        (out/name).write_bytes(base64.b64decode(json.loads(str(pending['task'].Result))['data']))

    def inspect():
        try:
            for _ in range(60):
                if dash.evaluate_js("!!document.querySelector('#todayPieLegend') && document.querySelector('#todayPieLegend').textContent.includes('Break')"):break
                time.sleep(.2)
            assert dash.evaluate_js("!document.querySelector('#clockLegend').textContent.includes('Break')")
            assert dash.evaluate_js("document.querySelector('#todayStats').textContent.includes('Break time')")
            dash.evaluate_js("document.querySelector('.today-share-card').scrollIntoView({block:'start'});")
            time.sleep(.2);capture('reflections-today.png')
            assert dash.evaluate_js("(()=>{let s=document.querySelector('#focusChart .chart-point');s.dispatchEvent(new MouseEvent('mouseenter',{clientX:300,clientY:350}));return document.querySelector('#tooltip').textContent.includes('clear next step')})()")
            dash.evaluate_js("hideTip();setView('history')")
            time.sleep(.7)
            assert dash.evaluate_js("document.querySelectorAll('#shopWorkChart .day-hover-target').length") == 14
            assert dash.evaluate_js("!document.querySelector('#heatmaps').textContent.includes('Break')")
            assert dash.evaluate_js("document.querySelector('#shopRecords').scrollHeight>document.querySelector('#shopRecords').clientHeight")
            assert dash.evaluate_js("document.querySelector('#heatmaps').nextElementSibling===document.querySelector('.shop-history')")
            dash.evaluate_js("document.querySelector('.history-rating-chart').scrollIntoView({block:'start'})")
            time.sleep(.2);capture('reflections-history-chart.png')
            assert dash.evaluate_js("(()=>{let p=document.querySelector('#shopWorkChart .day-hover-target');p.dispatchEvent(new MouseEvent('mouseenter',{clientX:300,clientY:350}));return document.querySelector('#tooltip').textContent.includes('Shop opened:')})()")
            dash.evaluate_js("hideTip();document.querySelector('.shop-history').scrollIntoView({block:'start'})")
            time.sleep(.2);capture('reflections-shop-records.png')
            dash.resize(760,780);time.sleep(.4)
            assert dash.evaluate_js("document.documentElement.scrollWidth<=innerWidth"),'Narrow history overflows'
            dash.evaluate_js("setView('today');document.querySelector('.today-share-card').scrollIntoView({block:'start'})")
            time.sleep(.3)
            assert dash.evaluate_js("document.documentElement.scrollWidth<=innerWidth"),'Narrow Today overflows'
            capture('reflections-narrow.png')
            print('Populated chart UI checks passed; screenshots in .artifacts',flush=True)
        except BaseException as exc:
            import traceback
            traceback.print_exc();errors.append(exc)
        finally:dash.destroy()
    webview.start(inspect,gui='edgechromium',private_mode=True)
    if errors:raise errors[0]


if __name__=='__main__':main()
