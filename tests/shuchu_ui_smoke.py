"""Real WebView exercise with isolated data, including screenshot capture."""
import base64
import json
from pathlib import Path
import time
import uuid
from datetime import datetime,timedelta
import webview
from focus_timer.app import FocusTimerController,Api
from focus_timer.database import FocusDatabase
from focus_timer.timeutil import utc_iso

def main():
    root=Path.cwd()/'.test-runtime'/uuid.uuid4().hex
    db=FocusDatabase(root/'test.db')
    day=datetime.combine(datetime.now().date(),datetime.min.time()).astimezone()
    for task,h,focus in [(1,1,4),(2,3,3),(3,5,5)]:
        db.add_manual_session(utc_iso(day+timedelta(hours=h)),utc_iso(day+timedelta(hours=h+1)),task,'A useful observation from this task.',focus,6)
    c=FocusTimerController(db)
    mini=webview.create_window('Shuchu test mini',str(Path.cwd()/'focus_timer/ui/mini.html'),js_api=Api(c),width=180,height=180,frameless=True,hidden=True,easy_drag=False)
    dash=webview.create_window('Shuchu test dashboard',str(Path.cwd()/'focus_timer/ui/dashboard.html'),js_api=Api(c),width=1280,height=900)
    c.attach_windows(mini,dash)
    errors=[]
    def inspect():
        try:
            print('inspect started',flush=True)
            for _ in range(40):
                if dash.evaluate_js("!!document.querySelector('#todayFrom') && document.querySelector('#todayFrom').options.length>0"):break
                time.sleep(.2)
            assert dash.evaluate_js("document.querySelector('.brand span').textContent")=='Shuchu'
            print('dashboard initialized',flush=True)
            from System import Action
            from System.Drawing import Rectangle
            from System.Windows.Forms import FormWindowState, Screen
            def break_position():
                dash.native.WindowState=FormWindowState.Normal
                dash.native.Bounds=Rectangle(-32000,-32000,720,520)
            dash.native.Invoke(Action(break_position))
            c.show_dashboard()
            assert str(dash.native.WindowState)=='Maximized'
            assert Screen.FromControl(dash.native).WorkingArea.IntersectsWith(dash.native.Bounds)
            dash.native.Invoke(Action(lambda:setattr(dash.native,'WindowState',FormWindowState.Minimized)))
            c._save_window_geometry('dashboard',dash)
            assert db.get_setting('dashboard_geometry',None) is None
            c.show_dashboard()
            assert str(dash.native.WindowState)=='Maximized'
            assert dash.evaluate_js("!!document.querySelector('#shopAction')")
            assert dash.evaluate_js("document.querySelector('.today-hero').nextElementSibling===document.querySelector('#today .shop-card')")
            assert dash.evaluate_js("document.querySelector('#today #shopRecords')===null")
            assert dash.evaluate_js("document.querySelector('#heatmaps').nextElementSibling===document.querySelector('#history .shop-history')")
            dash.evaluate_js("document.querySelector('#shopAction').click();document.querySelector('#shopPlan').value='Core plan';document.querySelector('#shopFocus').value='4';document.querySelector('#shopDifficulty').value='7';document.querySelector('#saveShop').click()")
            time.sleep(.3)
            assert db.conn.execute('SELECT expected_difficulty FROM shop_days WHERE closed_at IS NULL').fetchone()[0]==7
            dash.evaluate_js("document.querySelector('#shopAction').click()")
            time.sleep(.3)
            assert db.conn.execute('SELECT closed_at FROM shop_days').fetchone()[0]
            assert dash.evaluate_js("document.querySelectorAll('#today .chart-card').length")==1
            assert dash.evaluate_js("!!document.querySelector('#mainJot')")==True
            assert mini.evaluate_js("getComputedStyle(document.querySelector('#miniStop')).display")=='none'
            assert dash.evaluate_js("document.querySelector('#todayFrom').value")=='0'
            dash.evaluate_js("document.querySelector('#todayFrom').value='1';document.querySelector('#todayFrom').dispatchEvent(new Event('change'))")
            time.sleep(.3)
            assert db.get_setting('today_range',{})['start']==1
            print('range persisted',flush=True)
            dash.evaluate_js("setView('history')")
            time.sleep(.5)
            assert dash.evaluate_js("document.querySelectorAll('.heat-metrics').length")==4
            assert dash.evaluate_js("document.querySelector('#history .daily-history')!==null")
            assert dash.evaluate_js("document.querySelector('#dailyBars').querySelectorAll('rect').length")>0
            assert dash.evaluate_js("Boolean(document.querySelector('.daily-history').compareDocumentPosition(document.querySelector('.heatmap-section-head')) & Node.DOCUMENT_POSITION_FOLLOWING)")
            assert dash.evaluate_js("[...document.querySelectorAll('.heatmap')].every(g=>g.children.length%7===0 && g.lastElementChild.classList.contains('heat-cell'))")
            assert dash.evaluate_js("document.querySelector('#todayStats').textContent.includes('Rated effective time')")
            assert dash.evaluate_js("document.querySelector('#historyScatter')===null")
            assert dash.evaluate_js("document.querySelector('#shopWorkChart').querySelectorAll('.day-hover-target').length")>0
            assert dash.evaluate_js("document.querySelector('#todayPieLegend').textContent.includes('Job Apps')")
            assert dash.evaluate_js("document.querySelector('#focusChart .chart-point').dataset.tip.includes('A useful observation')")
            dash.evaluate_js("setView('today')")
            print('history checked',flush=True)
            time.sleep(.2)
            from System import Action
            pending={}
            def capture():
                pending['task']=dash.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync('Page.captureScreenshot','{}')
            dash.native.webview.BeginInvoke(Action(capture))
            for _ in range(100):
                if 'task' in pending and pending['task'].IsCompleted:break
                time.sleep(.1)
            assert 'task' in pending and pending['task'].IsCompleted,'Screenshot timed out'
            encoded=json.loads(str(pending['task'].Result))['data']
            out=Path.cwd()/'.artifacts';out.mkdir(exist_ok=True)
            (out/'shuchu-today.png').write_bytes(base64.b64decode(encoded))
            print('screenshot captured',flush=True)
            from focus_timer.windows import apply_app_icon
            apply_app_icon(dash)
            time.sleep(.2)
            assert dash.native.Icon is not None
            c.start_session();c.dismiss_panel();c.open_jot()
            mini.evaluate_js("document.querySelector('#note').value='Important idea that must survive';")
            c._checkpoint_due(True)
            assert mini.evaluate_js("document.querySelector('#note').value")=='Important idea that must survive'
            assert mini.evaluate_js("document.querySelector('#checkTitle').textContent")=='A thought for later'
            c.save_jot('Important idea that must survive')
            assert c.panel['mode']=='periodic'
            mini.evaluate_js("document.querySelectorAll('#focusOptions button')[2].click()")
            time.sleep(.2)
            assert mini.evaluate_js("document.querySelector('#distractionRow').hidden")==False
            mini.evaluate_js("document.querySelectorAll('#focusOptions button')[4].click()")
            time.sleep(.2)
            assert mini.evaluate_js("document.querySelector('#distractionRow').hidden")==True
            mini.evaluate_js("document.querySelector('#note').focus();document.querySelector('#note').value='Do not lose this note';document.querySelector('#note').dispatchEvent(new Event('input'));keepCheckin(true)")
            time.sleep(.3)
            c._timeout_panel(c.current_checkpoint_id)
            assert c.panel is not None
            assert mini.evaluate_js("document.querySelector('#note').value")=='Do not lose this note'
            mini.evaluate_js("document.querySelector('#note').blur();keepCheckin(true)")
            time.sleep(.3)
            c._timeout_panel(c.current_checkpoint_id)
            assert c.panel is None
            c._checkpoint_due(True)
            assert mini.evaluate_js("document.querySelector('#note').value")=='Do not lose this note'
            c.stop_session()
            print('Shuchu UI: persisted range, heatmaps, shop/work chart, task share, midpoint notes, jot priority, distraction visibility passed')
        except BaseException as exc:
            import traceback
            traceback.print_exc()
            errors.append(exc)
        finally:
            print('closing test',flush=True)
            dash.destroy()  # Exercise FormClosing, not a direct controller exit.
    webview.start(inspect,gui='edgechromium',private_mode=True)
    if errors:raise errors[0]

if __name__=='__main__':main()
