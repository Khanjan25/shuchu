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
                controller.show_mini()
                assert controller.mini.native.Visible and not dash.native.Visible
                controller.show_dashboard()
                assert dash.native.Visible and not controller.mini.native.Visible
                print('Production startup: maximized Today, mini toggle and return verified',flush=True)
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
