"""Exercise the production window creation order with isolated storage."""
import os
import time
import uuid
from pathlib import Path
from unittest.mock import Mock,patch
import webview
from focus_timer import app


def main():
    os.environ['FOCUS_TIMER_HOME']=str(Path.cwd()/'.test-runtime'/uuid.uuid4().hex)
    original_start=webview.start
    errors=[]
    def start(callback,**kwargs):
        def inspect():
            controller=callback.__self__
            try:
                callback()
                for _ in range(60):
                    if all(controller._ready.values()):break
                    time.sleep(.2)
                dash=controller.dashboard
                assert dash.uid=='master'
                assert str(dash.native.WindowState)=='Maximized'
                assert dash.native.Visible
                assert not controller.mini.native.Visible
                assert dash.evaluate_js("document.querySelector('#today').classList.contains('active')")
                assert not controller.timer.running
                from System.Windows.Forms import Screen
                def on_screen():
                    mini=controller.mini.native
                    assert mini.Visible,'Floating timer is hidden'
                    assert str(mini.WindowState)=='Normal'
                    area=Screen.FromControl(mini).WorkingArea
                    assert area.Contains(mini.Bounds),f'Off-screen floating timer: {mini.Bounds}, work area: {area}'
                def wait_until(check):
                    for _ in range(100):
                        if check():return
                        time.sleep(.05)
                    raise AssertionError('UI transition timed out')
                controller.db.set_setting('floating_geometry',{'width':160,'height':160,'x':1600,'y':680})
                controller.show_mini()
                assert controller.mini.native.Visible and not dash.native.Visible
                on_screen()
                controller.show_dashboard()
                assert dash.native.Visible and not controller.mini.native.Visible
                controller.db.set_setting('floating_geometry',{'width':160,'height':160,'x':-16000,'y':-16000})
                dash.evaluate_js("document.querySelector('#showMiniButton').click()")
                wait_until(lambda:not dash.native.Visible)
                on_screen()
                controller.start_session()
                wait_until(lambda:controller.panel and controller.panel['mode']=='prediction')
                controller.mini.evaluate_js("document.querySelector('#saveCheckin').click()")
                wait_until(lambda:controller.panel is None)
                on_screen()
                controller.show_dashboard()
                assert dash.native.Visible and not controller.mini.native.Visible
                dash.evaluate_js("document.querySelector('#showMiniButton').click()")
                wait_until(lambda:not dash.native.Visible)
                on_screen()
                controller._checkpoint_due(True)
                controller.dismiss_panel()
                on_screen()
                controller.stop_session();controller.dismiss_panel()
                on_screen()
                controller.show_dashboard()
                assert dash.native.Visible
                print('Production startup: stale positions repaired; mini, prediction submit, check-in dismiss and dashboard recovery verified',flush=True)
            except BaseException as exc:
                import traceback
                traceback.print_exc();errors.append(exc)
            finally:controller.quit_app()
        return original_start(inspect,**kwargs)
    instance=Mock(already_running=False)
    with patch.object(app,'SingleInstance',return_value=instance),patch.object(webview,'start',side_effect=start):
        app.main()
    if errors:raise errors[0]


if __name__=='__main__':main()
