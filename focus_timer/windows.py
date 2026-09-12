from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import threading
import winreg


if not hasattr(wintypes, "LRESULT"):
    wintypes.LRESULT = ctypes.c_ssize_t

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_POWERBROADCAST = 0x0218
WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
PBT_APMSUSPEND = 0x0004
PBT_APMRESUMEAUTOMATIC = 0x0012
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 16
IDI_APPLICATION = 32512
MF_STRING = 0
TPM_RIGHTBUTTON = 2
ERROR_ALREADY_EXISTS = 183


def show_main_window(window):
    """Restore on the UI thread, repair off-screen bounds, and activate."""
    from System import Action
    from System.Drawing import Rectangle
    from System.Windows.Forms import Screen, FormWindowState
    native = getattr(window, 'native', None)
    if native is None:
        window.show()
        window.restore()
        return
    def restore():
        native.WindowState = FormWindowState.Normal
        area = Screen.FromControl(native).WorkingArea
        bounds = native.Bounds
        if not area.IntersectsWith(bounds) or bounds.Width < 300 or bounds.Height < 200:
            width=min(1180,area.Width);height=min(760,area.Height)
            native.Bounds=Rectangle(area.Left+(area.Width-width)//2,area.Top+(area.Height-height)//2,width,height)
        native.Show()
        native.WindowState = FormWindowState.Maximized
        native.BringToFront()
        native.Activate()
    native.Invoke(Action(restore))


def apply_app_icon(window):
    """Set the WinForms host icon as well as the packaged executable icon."""
    from System import Action
    from System.Drawing import Icon
    native = getattr(window, 'native', None)
    if native is None:
        return
    def assign():
        native.Icon = Icon(str(Path(__file__).parent / 'ui' / 'shuchu.ico'))
    native.BeginInvoke(Action(assign))


def apply_rounded_window(window, radius: int = 20) -> bool:
    """Clip a pywebview WinForms window to a real rounded native region.

    CSS border radii only round the page inside WebView2. Windows can expose
    the rectangular host surface again after a resize, which is the pale
    corner bezel this avoids. SetWindowRgn must be reapplied whenever the host
    size changes.
    """
    native = getattr(window, "native", None)
    if native is None:
        return False
    try:
        hwnd = int(native.Handle.ToInt64())
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False
    if not hwnd:
        return False

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    user32.SetWindowRgn.restype = ctypes.c_int
    gdi32.CreateRoundRectRgn.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ]
    gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]

    rect = wintypes.RECT()
    # A window region is expressed in window coordinates, including the thin
    # invisible resize frame that WinForms keeps around a resizable frameless
    # window. Using ClientRect here clips 13-20 px off the right and bottom.
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False
    dpi = user32.GetDpiForWindow(hwnd) if hasattr(user32, "GetDpiForWindow") else 96
    diameter = max(2, round(radius * 2 * dpi / 96))
    region = gdi32.CreateRoundRectRgn(
        0, 0, max(1, rect.right - rect.left) + 1,
        max(1, rect.bottom - rect.top) + 1, diameter, diameter,
    )
    if not region:
        return False
    if not user32.SetWindowRgn(hwnd, region, True):
        gdi32.DeleteObject(region)
        return False
    # After a successful SetWindowRgn, Windows owns the HRGN.
    return True


def window_work_area(window) -> tuple[int, int, int, int]:
    """Return the current monitor work area in pywebview logical pixels."""
    native = getattr(window, "native", None)
    try:
        hwnd = int(native.Handle.ToInt64())
    except (AttributeError, TypeError, ValueError, OverflowError):
        user32 = ctypes.windll.user32
        return (0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    info = MONITORINFO(); info.cbSize = ctypes.sizeof(info)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return (0, 0, int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))
    dpi = user32.GetDpiForWindow(hwnd) if hasattr(user32, "GetDpiForWindow") else 96
    scale = max(1.0, dpi / 96)
    return tuple(round(value / scale) for value in (
        info.rcWork.left, info.rcWork.top, info.rcWork.right, info.rcWork.bottom,
    ))


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT), ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256), ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HICON),
    ]


class NativeWindowsBridge:
    """Native tray icon plus power/shutdown notifications."""

    def __init__(self, dispatch, on_show, on_quit, on_suspend, on_resume, on_shutdown, on_lock=None) -> None:
        self.dispatch = dispatch
        self.on_show = on_show
        self.on_quit = on_quit
        self.on_suspend = on_suspend
        self.on_resume = on_resume
        self.on_shutdown = on_shutdown
        self.on_lock = on_lock or on_suspend
        self.hwnd = None
        self.error: Exception | None = None
        self.ready = threading.Event()
        self._wndproc = None
        self._thread = threading.Thread(target=self._thread_main, name="FocusTimerWindowsBridge", daemon=True)
        self._thread.start()
        self.ready.wait(3)
        if self.error:
            raise RuntimeError("Windows tray integration could not start") from self.error

    def _thread_main(self) -> None:
        try:
            self._run()
        except Exception as exc:
            self.error = exc
            self.ready.set()

    def _run(self) -> None:
        user32, shell32, kernel32 = ctypes.windll.user32, ctypes.windll.shell32, ctypes.windll.kernel32
        WPARAM = ctypes.c_size_t
        LPARAM = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(wintypes.LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = wintypes.LRESULT
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreatePopupMenu.argtypes = []
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wintypes.HICON
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        def proc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAY:
                if lparam == WM_LBUTTONDBLCLK:
                    self.dispatch(self.on_show)
                elif lparam == WM_RBUTTONUP:
                    menu = user32.CreatePopupMenu()
                    user32.AppendMenuW(menu, MF_STRING, 1, "Show Shuchu")
                    user32.AppendMenuW(menu, MF_STRING, 2, "Quit and end session")
                    point = wintypes.POINT()
                    user32.GetCursorPos(ctypes.byref(point))
                    user32.SetForegroundWindow(hwnd)
                    user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON, point.x, point.y, 0, hwnd, None)
                    user32.DestroyMenu(menu)
                return 0
            if msg == WM_COMMAND:
                command = int(wparam) & 0xFFFF
                if command == 1:
                    self.dispatch(self.on_show)
                elif command == 2:
                    self.dispatch(self.on_quit)
                return 0
            if msg == WM_POWERBROADCAST:
                if wparam == PBT_APMSUSPEND:
                    self.dispatch(self.on_suspend)
                elif wparam == PBT_APMRESUMEAUTOMATIC:
                    self.dispatch(self.on_resume)
                return 1
            if msg == 0x02B1:  # WM_WTSSESSION_CHANGE
                if wparam in (7, 2, 4):  # lock, console disconnect, remote disconnect
                    self.dispatch(self.on_lock)
                return 0
            if msg in (WM_QUERYENDSESSION, WM_ENDSESSION):
                self.dispatch(self.on_shutdown)
                return 1
            if msg == WM_CLOSE:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(wintypes.HWND(hwnd))
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(hwnd)))
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(proc)
        instance = kernel32.GetModuleHandleW(None)
        class_name = f"FocusTimerTray_{os.getpid()}"
        wc = WNDCLASSW()
        wc.lpfnWndProc = ctypes.cast(self._wndproc, ctypes.c_void_p).value
        wc.hInstance = instance
        wc.lpszClassName = class_name
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, class_name, "Focus Timer", 0, 0, 0, 0, 0, None, None, instance, None)
        if self.hwnd:
            ctypes.windll.wtsapi32.WTSRegisterSessionNotification(wintypes.HWND(self.hwnd),0)
            nid = self._nid(self.hwnd)
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        self.ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _nid(self, hwnd, title: str = "", message: str = "") -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(nid)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        user32 = ctypes.windll.user32
        if not getattr(self, '_brand_icon', None):
            user32.LoadImageW.argtypes = [wintypes.HINSTANCE,wintypes.LPCWSTR,wintypes.UINT,ctypes.c_int,ctypes.c_int,wintypes.UINT]
            user32.LoadImageW.restype = wintypes.HANDLE
            self._brand_icon = user32.LoadImageW(None,str(Path(__file__).parent/'ui'/'shuchu.ico'),1,32,32,0x10)
        nid.hIcon = self._brand_icon or user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
        nid.szTip = "Shuchu · Observe and improve"
        if message:
            nid.uFlags |= NIF_INFO
            nid.szInfoTitle = title[:63]
            nid.szInfo = message[:255]
            nid.uTimeoutOrVersion = 5000
        return nid

    def notify(self, title: str, message: str) -> None:
        if self.hwnd:
            nid = self._nid(self.hwnd, title, message)
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def close(self) -> None:
        if self.hwnd:
            ctypes.windll.user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)


class SingleInstance:
    def __init__(self, name: str = "Local\\FocusTimerApp") -> None:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = kernel32.CreateMutexW(None, False, name)
        self.already_running = kernel32.GetLastError() == ERROR_ALREADY_EXISTS
        self.event = kernel32.CreateEventW(None, False, False, name + "ShowEvent")
        self._watching = False

    def signal_show(self) -> None:
        if self.event:
            ctypes.windll.kernel32.SetEvent(self.event)

    def watch(self, callback) -> None:
        if self._watching or not self.event:
            return
        self._watching = True

        def wait_loop():
            while self._watching:
                result = ctypes.windll.kernel32.WaitForSingleObject(self.event, 500)
                if result == 0 and self._watching:
                    callback()

        threading.Thread(target=wait_loop, name="FocusTimerShowSignal", daemon=True).start()

    def close(self) -> None:
        self._watching = False
        if self.event:
            ctypes.windll.kernel32.SetEvent(self.event)
            ctypes.windll.kernel32.CloseHandle(self.event)
            self.event = None
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    launcher = Path(__file__).resolve().parents[1] / "run_focus_timer.py"
    return f'"{pythonw}" "{launcher}"'


def set_startup_enabled(enabled: bool) -> None:
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "FocusTimer", 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, "FocusTimer")
            except FileNotFoundError:
                pass
