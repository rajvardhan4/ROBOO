"""Encrypt the API key for the signed-in Windows user (DPAPI); on a Mac it goes into the Keychain. The settings file
is then useless on another PC or to another account. It does not protect against
a program already running as this user."""
from __future__ import annotations

import base64
import ctypes
import os
import sys

MAC = sys.platform == "darwin"
AVAILABLE = os.name == "nt" or MAC


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _crypt(fn: str, raw: bytes) -> bytes:
    src = ctypes.create_string_buffer(raw, len(raw))
    inp, out = _Blob(len(raw), ctypes.cast(src, ctypes.c_void_p)), _Blob()
    # 1 = CRYPTPROTECT_UI_FORBIDDEN
    if not getattr(ctypes.windll.crypt32, fn)(ctypes.byref(inp), None, None, None, None, 1,
                                              ctypes.byref(out)):
        raise OSError(f"{fn} failed")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


def protect(text: str) -> str:
    """Encrypted form, or "" when there is nothing to encrypt or no DPAPI."""
    if not (text and AVAILABLE):
        return ""
    if MAC:
        from core import mac
        return mac.keep_secret(text)             # the settings file only says where it is
    return base64.b64encode(_crypt("CryptProtectData", text.encode())).decode()


def unprotect(enc: str) -> str:
    if MAC:
        from core import mac
        return mac.secret(enc)
    try:
        return _crypt("CryptUnprotectData", base64.b64decode(enc)).decode()
    except Exception:
        return ""                            # copied from another PC: ask for the key again
