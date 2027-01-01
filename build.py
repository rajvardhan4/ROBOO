"""
Build ROBOO for sharing:   python build.py      (on Windows for Windows, on a Mac for that kind of Mac)

Produces dist/ROBOO/ROBOO.exe (plus its support files) and dist/ROBOO-Windows.zip.
The person you share it with unzips it and double-clicks ROBOO.exe - no Python
needed. Each user enters their own API key on first launch.
On a Mac: dist/ROBOO.app and dist/ROBOO-Mac-AppleSilicon.zip or dist/ROBOO-Mac-Intel.zip.
"""
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

import PyInstaller.__main__
import speech_recognition

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist"
SR = Path(speech_recognition.__file__).parent
MAC = sys.platform == "darwin"

# Big libraries that happen to be installed but ROBOO never uses. PyInstaller
# follows optional imports into them (pyautogui -> cv2, etc.) and the bundle
# balloons from ~100 MB to 850 MB, so they are cut out explicitly.
EXCLUDE = ["torch", "torchvision", "torchaudio", "cv2", "scipy", "transformers",
           "matplotlib", "huggingface_hub", "hf_xet", "tokenizers", "sklearn", "pandas",
           "IPython", "jupyter", "notebook", "sympy", "tensorflow",
           "keras", "pocketsphinx", "PyQt5", "PyQt6", "PySide2", "PySide6", "tkinter",
           "test"]

PyInstaller.__main__.run([
    str(HERE / "main.py"),
    "--name=ROBOO",
    "--windowed",                                   # no console window
    "--noconfirm", "--clean",
    f"--add-data={HERE / 'web'}:web",               # the HUD
    "--collect-data=tzdata",                        # time zones for the calendar
    *[f"--exclude-module={m}" for m in EXCLUDE],
    *([
        f"--icon={HERE / 'assets' / 'roboo.png'}",
        "--osx-bundle-identifier=io.github.rajvardhan4.roboo",
        "--hidden-import=webview.platforms.cocoa",
    ] if MAC else [
        f"--icon={HERE / 'assets' / 'icon.ico'}",
        f"--add-data={HERE / 'assets' / 'icon.ico'}:assets",
        # Google recognition needs only the FLAC encoder, not the offline models.
        f"--add-binary={SR / 'flac-win32.exe'}:speech_recognition",
        "--collect-submodules=pycaw",
        "--collect-submodules=comtypes",
        "--hidden-import=webview.platforms.edgechromium",
        "--hidden-import=webview.platforms.winforms",
    ]),
    f"--distpath={DIST}",
    f"--workpath={HERE / 'build'}",
    f"--specpath={HERE / 'build'}",
])

if MAC:
    from core.config import VERSION
    app = DIST / "ROBOO.app"
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.update({
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION, "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
        # macOS shows these when it asks the user for permission.
        "NSMicrophoneUsageDescription": "ROBOO listens to what you ask it to do.",
        "NSAppleEventsUsageDescription": "ROBOO shuts the Mac down or restarts it when you ask for that.",
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}})      # its own page, from this computer
    plist.write_bytes(plistlib.dumps(info))
    # Without an Apple developer account: signed for nobody in particular, which Apple chips insist on.
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    zip_path = DIST / f"ROBOO-Mac-{'AppleSilicon' if platform.machine() == 'arm64' else 'Intel'}.zip"
    subprocess.run(["ditto", "-c", "-k", "--keepParent", str(app), str(zip_path)], check=True)
    print(f"\nBuilt {app}\nZip   {zip_path}  ({zip_path.stat().st_size / 1e6:.0f} MB)")
    sys.exit(0)

app = DIST / "ROBOO"
shutil.copy2(HERE / "assets" / "icon.ico", app / "roboo.ico")
(app / "README.txt").write_text(
    "ROBOO - holographic AI assistant\r\n\r\n"
    "1. Double-click ROBOO.exe\r\n"
    "2. Give it a nickname, paste any AI API key (Gemini keys are free at aistudio.google.com)\r\n"
    "3. Press the mic (or Ctrl+Space) and talk.\r\n\r\n"
    "If Windows shows 'Windows protected your PC', click More info -> Run anyway\r\n"
    "(the app is not code-signed).\r\n",
    encoding="utf-8")
zip_path = shutil.make_archive(str(DIST / "ROBOO-Windows"), "zip", DIST, "ROBOO")
print(f"\nBuilt {app / 'ROBOO.exe'}\nZip   {zip_path}  ({Path(zip_path).stat().st_size / 1e6:.0f} MB)")
sys.exit(0)
