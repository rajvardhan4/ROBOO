"""Windows helpers: which window the user is working in, and bringing one forward."""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

import psutil

IS_WIN = os.name == "nt"
_u = ctypes.windll.user32 if IS_WIN else None
if IS_WIN:
    _u.GetForegroundWindow.restype = wintypes.HWND
    _u.GetWindow.restype = _u.GetTopWindow.restype = wintypes.HWND
    _u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _u.GetTopWindow.argtypes = [wintypes.HWND]
    for _f in (_u.IsWindowVisible, _u.IsIconic, _u.SetForegroundWindow, _u.BringWindowToTop,
               _u.GetWindowTextLengthW):
        _f.argtypes = [wintypes.HWND]
    _u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    _u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(_u.GetWindowTextLengthW(hwnd) + 1)
    _u.GetWindowTextW(hwnd, buf, len(buf))
    return buf.value


def process(hwnd) -> str:
    """Process name without .exe, lower case ("" when it cannot be read)."""
    try:
        return psutil.Process(_pid(hwnd)).name().lower().removesuffix(".exe")
    except Exception:
        return ""


def foreground():
    return _u.GetForegroundWindow()


def is_ours(hwnd) -> bool:
    return bool(hwnd) and _pid(hwnd) == os.getpid()


def windows() -> list:
    """Other programs' visible windows, front to back."""
    return [h for h in _windows() if not is_ours(h) and title(h) != "Program Manager"
            and process(h) not in ("textinputhost", "")]


def _windows():
    h = _u.GetTopWindow(None)
    while h:
        if _u.IsWindowVisible(h) and title(h):
            yield h
        h = _u.GetWindow(h, 2)               # GW_HWNDNEXT: top to bottom


def has_window(pid: int) -> bool:
    return IS_WIN and any(_pid(h) == pid for h in _windows())


def own_window():
    return next((h for h in _windows() if is_ours(h)), None)


def target():
    """The window keystrokes are meant for: the one in front, or - when ROBOO
    itself is in front - the one the user was in just before."""
    h = foreground()
    if h and not is_ours(h):
        return h
    return next((w for w in windows() if not _u.IsIconic(w)), None)


def focus(hwnd) -> bool:
    """Bring a window to the front; True only if it really got there."""
    if not hwnd:
        return False
    for _ in range(3):
        if foreground() == hwnd:
            return True
        if _u.IsIconic(hwnd):
            _u.ShowWindow(hwnd, 9)
        # Windows lets the thread that owns the current foreground hand it over.
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        other = _u.GetWindowThreadProcessId(foreground(), None) if foreground() else 0
        joined = other and other != me and _u.AttachThreadInput(me, other, True)
        _u.keybd_event(0x12, 0, 0, 0)        # a tap of ALT lifts Windows' foreground lock
        _u.keybd_event(0x12, 0, 2, 0)
        _u.BringWindowToTop(hwnd)
        _u.SetForegroundWindow(hwnd)
        if joined:
            _u.AttachThreadInput(me, other, False)
        time.sleep(0.15)
    return foreground() == hwnd


def show_own() -> None:
    if IS_WIN:
        focus(own_window())


class own_hidden:
    """Step out of the way (ROBOO covers the screen) and come back afterwards."""

    def __enter__(self):
        self.h = own_window() if IS_WIN else None
        if self.h and not _u.IsIconic(self.h):
            _u.ShowWindow(self.h, 6)
            time.sleep(0.5)
        else:
            self.h = None

    def __exit__(self, *_):
        if self.h:
            _u.ShowWindow(self.h, 9)


# ── folders ──────────────────────────────────────────────────────────────────
_SHELL = {"desktop": "Desktop", "documents": "Personal", "pictures": "My Pictures",
          "music": "My Music", "videos": "My Video",
          "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}


def user_folder(name: str) -> Path:
    """The real Desktop/Documents/...: OneDrive often moves them out of the home folder."""
    if IS_WIN:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                                r"\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, _SHELL[name])[0]))
        except OSError:
            pass
    return Path.home() / name.capitalize()


def single_instance(name: str) -> bool:
    """False when another copy is running. The handle is kept until exit."""
    if not IS_WIN:
        return True
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    single_instance.handle = k.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != 183    # ERROR_ALREADY_EXISTS


HOTKEYS = (("Ctrl+Alt+Space", 0x20), ("Ctrl+Alt+R", 0x52), ("Ctrl+Alt+J", 0x4A))


def hotkey(callback, ready) -> None:
    """Call `callback` on a shortcut that works from any app: the first of HOTKEYS no
    other program has taken; `ready(name)` says which. Blocks: run it in a thread."""
    CTRL_ALT_NOREPEAT = 1 | 2 | 0x4000
    name = next((n for n, vk in HOTKEYS if _u.RegisterHotKey(None, 1, CTRL_ALT_NOREPEAT, vk)), None)
    if not name:
        return
    ready(name)
    msg = wintypes.MSG()
    while _u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:            # WM_HOTKEY
            callback()
