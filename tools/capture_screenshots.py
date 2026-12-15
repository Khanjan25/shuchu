"""Capture README screenshots from the real app running on synthetic data.

    python tools/seed_demo_data.py .demo-data
    python tools/capture_screenshots.py .demo-data docs/screenshots

Windows only.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    data, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    os.environ["FOCUS_TIMER_HOME"] = str(data)
    out.mkdir(parents=True, exist_ok=True)
    import ctypes
    from ctypes import wintypes
    import webview
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    user32.GetWindowDC.restype = gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    gdi32.DeleteObject.argtypes = gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
    user32.PrintWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_uint]
    user32.ReleaseDC.argtypes = [wintypes.HWND, ctypes.c_void_p]
    from focus_timer import app

    original_start = webview.start
    errors: list[BaseException] = []

    def snapshot(window, delay: float = 2.5):
        """Return the window's pixels at device resolution and its DPI scale."""
        # PrintWindow renders the window itself, so overlapping windows and
        # desktop notifications never end up in the image.
        time.sleep(delay)
        hwnd = int(window.native.Handle.ToInt64())
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width, height = rect.right - rect.left, rect.bottom - rect.top
        window_dc = user32.GetWindowDC(hwnd)
        memory_dc = gdi32.CreateCompatibleDC(window_dc)
        bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
        gdi32.SelectObject(memory_dc, bitmap)
        user32.PrintWindow(hwnd, memory_dc, 2)  # PW_RENDERFULLCONTENT
        header = (ctypes.c_uint32 * 10)(40, width, (-height) & 0xFFFFFFFF, 1 | (32 << 16), 0, 0, 0, 0, 0, 0)
        buffer = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, header, 0)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory_dc)
        user32.ReleaseDC(hwnd, window_dc)
        image = Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)
        scale = user32.GetDpiForWindow(hwnd) / 96
        if str(window.native.WindowState) == "Maximized":  # trim the hidden resize border
            border = round(8 * scale)
            image = image.crop((border, border, width - border, height - border))
        return image, scale

    def save(image, scale: float, name: str) -> None:
        if scale > 1:  # README images at 1x keep the repository small
            image = image.resize((round(image.width / scale), round(image.height / scale)), Image.LANCZOS)
        image.save(out / f"{name}.png", optimize=True)
        print("saved", out / f"{name}.png", image.size, flush=True)

    def grab(window, name: str, delay: float = 2.5):
        image, scale = snapshot(window, delay)
        save(image, scale, name)
        return image, scale

    def render_backdrop(scale: float):
        """Render the made-up job application page as a 1920x1080 screen."""
        import subprocess
        import tempfile
        edge = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
        page = Path(__file__).with_name("demo_background.html").resolve().as_uri()
        with tempfile.TemporaryDirectory() as folder:
            shot = Path(folder) / "backdrop.png"
            subprocess.run([str(edge), "--headless", "--disable-gpu", "--hide-scrollbars",
                            f"--user-data-dir={folder}", f"--force-device-scale-factor={scale}",
                            "--window-size=1920,1080", f"--screenshot={shot}", page],
                           check=True, capture_output=True, timeout=60)
            return Image.open(shot).convert("RGB")

    def floating_in_context(background, mini, scale: float) -> None:
        """Place the floating timer just above the taskbar of a work screen.

        PrintWindow ignores the window's rounded region, so the corners are
        masked here to match apply_rounded_window's 20 px radius.
        """
        supersample = 4
        radius = 20 * scale
        mask = Image.new("L", (mini.width * supersample, mini.height * supersample), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, mask.width - 1, mask.height - 1), radius=radius * supersample, fill=255)
        mask = mask.resize(mini.size, Image.LANCZOS)
        scene = background.copy()
        margin, taskbar = round(12 * scale), round(40 * scale)
        x, y = scene.width - mini.width - margin, scene.height - taskbar - mini.height - margin
        shadow = Image.new("L", scene.size, 0)
        shadow.paste(mask, (x, y + round(6 * scale)))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14 * scale))
        scene = Image.composite(Image.new("RGB", scene.size, (0, 0, 0)), scene, shadow.point(lambda v: v * 0.45))
        scene.paste(mini, (x, y), mask)
        save(scene, scale, "floating-timer")

    def start(callback, **kwargs):
        def run():
            controller = callback.__self__
            try:
                callback()
                for _ in range(100):
                    if all(controller._ready.values()):
                        break
                    time.sleep(0.2)
                dash = controller.dashboard
                controller.current_task_id = 3
                controller.start_session()
                time.sleep(1)
                controller.dismiss_panel()
                controller.show_dashboard("today")
                grab(dash, "today", 6)
                dash.evaluate_js("document.querySelector('#todayNotes').closest('article').scrollIntoView({block:'start'})")
                grab(dash, "today-insights")
                dash.evaluate_js("setView('history')")
                time.sleep(2)
                dash.evaluate_js("document.querySelector('.history-rating-chart').scrollIntoView({block:'start'});"
                                 "document.querySelectorAll('.daily-scroll').forEach(e=>e.scrollLeft=e.scrollWidth)")
                grab(dash, "history")
                controller.select_task(1)  # Job Apps, to match the backdrop
                time.sleep(1)
                controller.dismiss_panel()
                controller.show_mini()
                time.sleep(1)
                controller.dismiss_panel()
                mini, scale = snapshot(controller.mini)
                floating_in_context(render_backdrop(scale), mini, scale)
            except BaseException as exc:  # surface failures after the UI closes
                import traceback
                traceback.print_exc()
                errors.append(exc)
            finally:
                controller.quit_app()
        return original_start(run, **kwargs)

    with patch.object(app, "SingleInstance", return_value=Mock(already_running=False)), \
            patch.object(webview, "start", side_effect=start):
        app.main()
    if errors:
        raise errors[0]


if __name__ == "__main__":
    main()
