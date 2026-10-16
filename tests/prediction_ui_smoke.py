"""Production WebView forms with isolated data; no personal records touched."""
import base64
import json
import time
import uuid
from pathlib import Path
import webview
from focus_timer.app import FocusTimerController, Api
from focus_timer.database import FocusDatabase
from focus_timer.prediction import reflection


def main():
    db=FocusDatabase(Path.cwd()/'.test-runtime'/uuid.uuid4().hex/'test.db')
    c=FocusTimerController(db)
    dash=webview.create_window('Shuchu prediction test dashboard',str(Path.cwd()/'focus_timer/ui/dashboard.html'),js_api=Api(c),width=1180,height=800)
    mini=webview.create_window('Shuchu prediction test',str(Path.cwd()/'focus_timer/ui/mini.html'),js_api=Api(c),width=180,height=180,frameless=True,hidden=True)
    c.attach_windows(mini,dash)
    errors=[]

    def wait_for(js):
        for _ in range(60):
            if mini.evaluate_js(js):return
            time.sleep(.1)
        raise AssertionError(js)

    def capture(name):
        from System import Action
        pending={}
        def grab():pending['task']=mini.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync('Page.captureScreenshot','{}')
        mini.native.webview.BeginInvoke(Action(grab))
        for _ in range(100):
            if 'task' in pending and pending['task'].IsCompleted:break
            time.sleep(.05)
        folder=Path.cwd()/'.artifacts';folder.mkdir(exist_ok=True)
        (folder/name).write_bytes(base64.b64decode(json.loads(str(pending['task'].Result))['data']))

    def inspect():
        try:
            wait_for("typeof reflectionDraft==='function' && !!state")
            c.start_session();segment=c.panel['segment_id']
            wait_for("!document.querySelector('#predictionForm').hidden")
            assert mini.evaluate_js("document.querySelectorAll('#expectedDiscomfort [aria-pressed=true]').length")==0
            assert c.timer.running and not c.timer.paused
            mini.evaluate_js("document.querySelector('#sessionTarget').value='Read two pages';document.querySelector('#expectedDiscomfort button:nth-child(8)').click()")
            c.push_state();c.push_state()
            assert mini.evaluate_js("document.querySelector('#sessionTarget').value")=='Read two pages'
            capture('prediction-start.png')
            mini.evaluate_js("document.querySelector('#saveCheckin').click()")
            wait_for("!state.panel")
            assert reflection(db,segment)['expected_discomfort']==8
            c.select_task(2)
            wait_for("state.panel?.mode==='wrapup'")
            assert mini.evaluate_js("document.querySelector('#targetReminder').textContent")=='Your target: Read two pages'
            assert mini.evaluate_js("document.querySelector('#interruptionFields').hidden")
            assert mini.evaluate_js("document.querySelectorAll('#actualDiscomfort [aria-pressed=true]').length")==0
            mini.evaluate_js("document.querySelector('#actualDiscomfort button:nth-child(3)').click();document.querySelector('#targetFinished button').click();document.querySelector('#wasInterrupted button').click()")
            wait_for("!document.querySelector('#interruptionFields').hidden")
            mini.evaluate_js("document.querySelector('#interruptionText').value='Wanted to avoid the first page';document.querySelector('#responseText').value='Read one paragraph first';document.querySelector('#feelingsDropdown').open=true;document.querySelector('#feelingChoices input[value=anxious]').click();document.querySelector('#feelingChoices input[value=other]').click();document.querySelector('#otherFeeling').value='restless'")
            assert not mini.evaluate_js("document.querySelector('#otherFeeling').hidden")
            mini.evaluate_js("document.querySelector('#wasInterrupted button:nth-child(2)').click()")
            assert mini.evaluate_js("document.querySelector('#interruptionFields').hidden")
            mini.evaluate_js("document.querySelector('#wasInterrupted button').click();document.querySelector('#feelingsDropdown').open=false")
            assert mini.evaluate_js("document.querySelector('#responseText').value")=='Read one paragraph first'
            mini.evaluate_js("document.querySelector('.outcome-note').open=true;document.querySelector('#note').focus();document.querySelector('#note').value='Original task note';document.querySelector('#note').setSelectionRange(4,4)")
            c.push_state();c.push_state()
            assert mini.evaluate_js("document.activeElement.id")=='note'
            assert mini.evaluate_js("document.querySelector('#note').selectionStart")==4
            mini.evaluate_js("document.querySelector('.outcome-note').open=false")
            time.sleep(.4);capture('prediction-outcome.png')
            assert mini.evaluate_js("document.documentElement.scrollWidth<=innerWidth")
            mini.evaluate_js("document.querySelector('#saveCheckin').click()")
            wait_for("state.panel?.mode==='prediction'")
            row=reflection(db,segment)
            assert row['expected_discomfort']==8 and row['actual_discomfort']==3
            assert row['target_finished']==1 and row['interrupted']==1
            assert json.loads(row['feelings_json'])==['anxious','other']
            assert row['other_feeling']=='restless'
            assert db.conn.execute('SELECT count(*) FROM task_wrapups').fetchone()[0]==1
            assert db.conn.execute('SELECT count(*) FROM check_ins').fetchone()[0]==0
            second=c.panel['segment_id'];c._expire_prediction(second)
            wait_for('!state.panel')
            assert c.timer.running
            assert reflection(db,second)=={}
            c.stop_session();wait_for("state.panel?.mode==='wrapup'")
            mini.evaluate_js("document.querySelector('#later').click()")
            wait_for('!state.panel')
            c.show_dashboard('history');time.sleep(.5)
            assert dash.evaluate_js("document.querySelector('#predictionRecords').textContent.includes('Read two pages')")
            assert dash.evaluate_js("document.querySelector('#predictionRecords').textContent.includes('restless')")
            print('Prediction UI passed: tracking, blank ratings, conditional fields, multi-feelings, draft/focus retention, saved outcomes and History.',flush=True)
        except BaseException as exc:
            import traceback
            traceback.print_exc();errors.append(exc)
        finally:c.quit_app()
    webview.start(inspect,gui='edgechromium',private_mode=True)
    if errors:raise errors[0]


if __name__=='__main__':main()
