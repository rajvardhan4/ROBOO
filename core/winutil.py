"""Which window the user is working in, and bringing one forward. On a Mac core/mac.py does the work."""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

import psutil

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
CONTROL = IS_WIN or IS_MAC                       # ROBOO can work the screen here
BIN = "Trash" if IS_MAC else "Recycle Bin"
_u = ctypes.windll.user32 if IS_WIN else None
if IS_WIN:
    _u.GetForegroundWindow.restype = wintypes.HWND
    _u.GetWindow.restype = _u.GetTopWindow.restype = wintypes.HWND
    _u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _u.GetTopWindow.argtypes = [wintypes.HWND]
    _u.WindowFromPoint.argtypes, _u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    _u.GetAncestor.argtypes, _u.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    _u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    for _f in (_u.IsWindow, _u.IsWindowVisible, _u.IsIconic, _u.SetForegroundWindow, _u.BringWindowToTop,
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
    return [h for h in _windows() if not is_ours(h) and title(h) not in ("Program Manager", "Task Switching")
            and process(h) not in ("textinputhost", "")]


def _windows():
    h = _u.GetTopWindow(None)
    while h:
        if _u.IsWindowVisible(h) and title(h):
            yield h
        h = _u.GetWindow(h, 2)               # GW_HWNDNEXT: top to bottom


def has_window(pid: int) -> bool:
    return CONTROL and any(_pid(h) == pid for h in _windows())


def own_window():
    return next((h for h in _windows() if is_ours(h)), None)


def target():
    """The window keystrokes are meant for: the one in front, or - when ROBOO
    itself is in front - the one the user was in just before."""
    h = foreground()
    if h and not is_ours(h):
        return h
    there = [w for w in windows() if IS_MAC or not _u.IsIconic(w)]
    return next((w for w in there if not _widget(w)), there[0] if there else None)


def _widget(hwnd) -> bool:
    """A small thing that always floats above everything (a clock, a clipboard, a dock): in front of the
    window the user was in, but not that window."""
    if IS_MAC or not _u.GetWindowLongW(hwnd, -20) & 0x8 or _u.GetWindowLongW(hwnd, -16) & 0xC00000 == 0xC00000:
        return False                             # not always on top, or with a title bar
    l, t, r, b = box(hwnd)
    return (r - l) * (b - t) < _u.GetSystemMetrics(0) * _u.GetSystemMetrics(1) / 4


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
        # Windows only lets the program with the latest input come forward. 0xE8 is a key
        # nobody uses (ALT, the usual trick, opens menus that swallow the next click).
        _u.keybd_event(0xE8, 0, 0, 0)
        _u.keybd_event(0xE8, 0, 2, 0)
        _u.BringWindowToTop(hwnd)
        _u.SetForegroundWindow(hwnd)
        if joined:
            _u.AttachThreadInput(me, other, False)
        for _ in range(15):                      # usually there at once
            if foreground() == hwnd:
                time.sleep(0.02)
                return True
            time.sleep(0.01)
    return foreground() == hwnd


def show(hwnd, how: int) -> None:
    _u.ShowWindow(hwnd, how)


def box(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    _u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def is_at(hwnd, x: int, y: int) -> bool:
    """Would a click at x, y land in this window (or a menu or dialog of its program)?
    A window that was just brought forward gets a moment to really be there."""
    for _ in range(20):
        h = _u.WindowFromPoint(wintypes.POINT(x, y))
        if h and (_u.GetAncestor(h, 2) == hwnd or _pid(h) == _pid(hwnd)):
            return True
        time.sleep(0.05)
    return False


def shows(hwnd, x: int, y: int) -> bool:
    """Is this window what one sees at x, y? ROBOO's own window does not count, pictures leave it out."""
    h = _u.WindowFromPoint(wintypes.POINT(x, y))
    return bool(h) and (_u.GetAncestor(h, 2) == hwnd or is_ours(h))


def in_sight(hwnd) -> bool:
    """Can any part of this window be seen, or is it minimised or covered by others?"""
    if IS_MAC:
        return True                              # only windows on the screen are listed there
    if _u.IsIconic(hwnd):
        return False
    l, t, r, b = box(hwnd)
    return any(shows(hwnd, l + (r - l) * (2 * i + 1) // 24, t + (b - t) * (2 * j + 1) // 24) for i in range(12) for j in range(12))


def set_icon(hwnd, ico: Path) -> None:
    """Show ROBOO's icon in the taskbar and Alt+Tab instead of Python's."""
    if not (IS_WIN and hwnd and ico.is_file()):
        return
    _u.LoadImageW.restype = wintypes.HANDLE
    _u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    for which, px in ((0, 16), (1, 32)):         # title bar, taskbar
        h = _u.LoadImageW(None, str(ico), 1, px, px, 0x10)          # from file
        if h:
            _u.SendMessageW(hwnd, 0x80, which, h)                   # WM_SETICON


def show_own() -> None:
    if IS_WIN:
        focus(own_window())


class own_hidden:
    """Leave ROBOO's own window out of screen pictures; the user keeps seeing it."""

    def __enter__(self):
        self.h = own_window() if IS_WIN else None
        if self.h:
            _u.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            _u.SetWindowDisplayAffinity(self.h, 0x11)        # WDA_EXCLUDEFROMCAPTURE
            time.sleep(0.08)

    def __exit__(self, *_):
        if self.h:
            _u.SetWindowDisplayAffinity(self.h, 0)


def default_browser() -> str:
    """Process name of the program that opens web links ("" when unknown)."""
    if not IS_WIN:
        return ""
    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    ctypes.windll.shlwapi.AssocQueryStringW(0, 2, "https", "open", buf, ctypes.byref(size))  # 2 = EXECUTABLE
    return Path(buf.value).stem.lower()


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
    return Path.home() / ("Movies" if IS_MAC and name == "videos" else name.capitalize())


def mic_muted() -> bool:
    """Is the microphone switched off in Windows (or with the key on the keyboard)?"""
    try:
        from comtypes import CLSCTX_ALL, CoInitialize
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        CoInitialize()
        mic = AudioUtilities.GetMicrophone()
        return bool(mic.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume).GetMute())
    except Exception:
        return False


def reveal(path: Path) -> None:
    """Show a file in its folder, marked. Uses that folder's window again when it is open."""
    sh, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    sh.ILCreateFromPathW.argtypes, sh.ILCreateFromPathW.restype = [wintypes.LPCWSTR], ctypes.c_void_p
    sh.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD]
    sh.ILFree.argtypes = [ctypes.c_void_p]
    ole.CoInitialize(None)
    item = sh.ILCreateFromPathW(str(path))
    if item:
        sh.SHOpenFolderAndSelectItems(item, 0, None, 0)
        sh.ILFree(item)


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


if IS_MAC:
    from core import mac
    # The functions above find these under the same names.
    from core.mac import (_pid, _windows, box, default_browser, focus, foreground, is_at, mic_muted,  # noqa: F401
                          own_hidden, process, reveal, show, single_instance, title)
    from core.mac import global_hotkey as hotkey  # noqa: F401
