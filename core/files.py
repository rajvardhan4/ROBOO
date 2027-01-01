"""Move, copy, rename and delete, without a way to lose anything: nothing is ever
overwritten, delete means the Recycle Bin, and the last change can be undone."""
from __future__ import annotations

import ctypes
import os
import re
import shutil
from ctypes import wintypes
from pathlib import Path

from core import winutil

# What undo() reverses: (kind, [(where it is now, where it was)]), newest last.
_done: list[tuple[str, list[tuple[Path, Path]]]] = []


def match(f: Path) -> list[Path]:
    """The files meant by a path that may be a pattern (*.pdf) or roughly said
    ("downloads/report" for "Report.pdf"). Several results = it was not clear."""
    if any(c in f.name for c in "*?"):
        return sorted(p for p in f.parent.glob(f.name) if not p.name.startswith("~$"))
    if f.exists() or not f.parent.is_dir():
        return [f] if f.exists() else []
    want = f.name.lower()
    names = [p for p in f.parent.iterdir() if p.name.lower() != "desktop.ini"]
    for ok in (lambda p: p.name.lower() == want, lambda p: p.stem.lower() == want,
               lambda p: p.stem.lower().startswith(want),
               lambda p: all(w in p.name.lower() for w in re.split(r"[\s_-]+", want))):
        hits = [p for p in names if ok(p)]
        if hits:
            return sorted(hits)
    return []


def protected(f: Path) -> bool:
    """Windows, programs, app data, whole drives, and the user's main folders themselves."""
    env = [os.environ.get(k) for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)",
                                       "ProgramData", "APPDATA", "LOCALAPPDATA")]
    if winutil.IS_MAC and any(f.is_relative_to(d) for d in (
            *map(Path, ("/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/etc", "/private/etc", "/opt", "/var")),
            Path.home().resolve() / "Library")) and not f.is_relative_to("/private/var/folders"):
        return True
    keep = [Path.home()] + [winutil.user_folder(n) for n in winutil._SHELL]
    return any(f.is_relative_to(Path(e).resolve()) for e in env if e) \
        or any(k.resolve().is_relative_to(f) for k in keep)


def free_name(f: Path) -> Path:
    """`f`, or "name (2).ext" when that is taken."""
    n, out = 2, f
    while out.exists():
        out, n = f.with_name(f"{f.stem} ({n}){f.suffix}"), n + 1
    return out


def move(pairs: list[tuple[Path, Path]]) -> None:
    done: list[tuple[Path, Path]] = []
    try:
        for src, dst in pairs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            done.append((dst, src))
    finally:
        if done:
            _done.append(("move", done))


def copy(pairs: list[tuple[Path, Path]]) -> None:
    done: list[tuple[Path, Path]] = []
    try:
        for src, dst in pairs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)
            done.append((dst, src))
    finally:
        if done:
            _done.append(("copy", done))


class _FileOp(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("func", wintypes.UINT), ("src", ctypes.c_void_p),
                ("dst", ctypes.c_void_p), ("flags", wintypes.WORD), ("aborted", wintypes.BOOL),
                ("map", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]


def recycle(files: list[Path]) -> list[Path]:
    """Send to the Recycle Bin. Returns the ones that are still there."""
    if winutil.IS_MAC:
        from core import mac
        mac.trash(files)
        return _gone(files)
    names = ctypes.create_unicode_buffer("\0".join(map(str, files)) + "\0")
    # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI | WANTNUKEWARNING: the last one makes
    # Windows ask if something does not fit in the bin and would be gone for good.
    op = _FileOp(None, 3, ctypes.cast(names, ctypes.c_void_p), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000)
    ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return _gone(files)


def _gone(files: list[Path]) -> list[Path]:
    left = [f for f in files if f.exists()]
    if len(left) < len(files):
        _done.append(("delete", [(f, f) for f in files if f not in left]))
    return left


def undo() -> str:
    if not _done:
        return "Nothing to undo: no files were changed since ROBOO was started."
    kind, pairs = _done[-1]
    names = ", ".join(old.name for _, old in pairs[:5])
    if kind == "delete":
        return (f"Could not undo by itself: {names} went to the {winutil.BIN}. The user can open the {winutil.BIN}, "
                f"right-click it and choose {'Put Back' if winutil.IS_MAC else 'Restore'}.")
    if kind == "copy":
        left = recycle([new for new, _ in pairs if new.exists()])
        if left:
            return f"Could not remove the copy: {left[0]} is in use."
        _done.pop()                              # the entry recycle() just added
        _done.pop()
        return f"Undone: removed the copy of {names}."
    for new, old in pairs:
        if old.exists() or not new.exists():
            return f"Could not undo: {old} is taken, or {new.name} was moved again."
    _done.pop()
    for new, old in reversed(pairs):
        old.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(new), str(old))
    return f"Undone: {names} is back in {pairs[0][1].parent}."
