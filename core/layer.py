"""See-through windows drawn pixel by pixel (Windows calls them layered windows), with smooth edges on any
background."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from PIL import Image

from core import winutil

LRESULT = ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM) \
    if winutil.IS_WIN else None


class BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), ("compression", wintypes.DWORD), ("image", wintypes.DWORD),
                ("x", wintypes.LONG), ("y", wintypes.LONG), ("used", wintypes.DWORD), ("important", wintypes.DWORD),
                ("colours", wintypes.DWORD * 3)]


class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]


class _Class(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", PROC or ctypes.c_void_p), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("instance", wintypes.HANDLE), ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HANDLE), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


u = g = None
if winutil.IS_WIN:
    u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")       # own copies: pywebview types the shared ones its way
    H, I = wintypes.HANDLE, ctypes.c_int
    u.DefWindowProcW.argtypes, u.DefWindowProcW.restype = [H, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], LRESULT
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, I, I, I, I, H, H, H, H]
    u.CreateWindowExW.restype = u.LoadCursorW.restype = H
    u.LoadCursorW.argtypes = [H, ctypes.c_void_p]
    u.SetWindowPos.argtypes = [H, H, I, I, I, I, wintypes.UINT]
    u.SetCapture.argtypes = u.GetDpiForWindow.argtypes = [H]
    u.ShowWindow.argtypes = [H, I]
    u.UpdateLayeredWindow.argtypes = [H, H, ctypes.c_void_p, ctypes.c_void_p, H, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.c_void_p, wintypes.DWORD]
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [H], H
    g.CreateDIBSection.argtypes = [H, ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, H, wintypes.DWORD]
    g.CreateDIBSection.restype = g.SelectObject.restype = H
    g.SelectObject.argtypes, g.DeleteObject.argtypes, g.DeleteDC.argtypes = [H, H], [H], [H]

_procs: dict[str, object] = {}                   # kept: Windows calls them as long as we live


def create(cls: str, title: str = "", proc=None):
    """A window above all others that never takes the keyboard.
    It belongs to the calling thread, which has to pump() it."""
    if cls not in _procs:
        _procs[cls] = PROC(proc or u.DefWindowProcW)
        u.RegisterClassW(ctypes.byref(_Class(proc=_procs[cls], name=cls, cursor=u.LoadCursorW(None, 32649))))
    # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE
    return u.CreateWindowExW(0x00080000 | 0x8 | 0x80 | 0x08000000, cls, title,
                             0x80000000, 0, 0, 10, 10, None, None, None, None)


def pixels(img: Image.Image) -> tuple[bytes, int, int]:
    """What paint() wants: BGRA, multiplied by alpha."""
    r, g_, b, a = img.convert("RGBa").split()
    return Image.merge("RGBA", (b, g_, r, a)).tobytes(), img.width, img.height


def paint(hwnd, px: tuple[bytes, int, int], xy: tuple[int, int] | None = None, alpha: int = 255) -> None:
    data, w, h = px
    info, bits = BitmapInfo(40, w, -h, 1, 32), ctypes.c_void_p()
    dc = g.CreateCompatibleDC(None)
    bmp = g.CreateDIBSection(dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
    try:
        if not bmp:
            return
        ctypes.memmove(bits, data, len(data))
        old = g.SelectObject(dc, bmp)
        u.UpdateLayeredWindow(hwnd, None, ctypes.byref(wintypes.POINT(*xy)) if xy else None, ctypes.byref(wintypes.SIZE(w, h)),
                              dc, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(_Blend(0, 0, alpha, 1)), 2)
        g.SelectObject(dc, old)
    finally:
        g.DeleteObject(bmp)
        g.DeleteDC(dc)


def pump(wait: float) -> None:
    """Handle this thread's window messages, then sleep until the next one or `wait` seconds."""
    msg = wintypes.MSG()
    while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
        u.TranslateMessage(ctypes.byref(msg))
        u.DispatchMessageW(ctypes.byref(msg))
    u.MsgWaitForMultipleObjects(0, None, False, round(wait * 1000), 0x04FF)


def raise_(hwnd) -> None:
    u.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
