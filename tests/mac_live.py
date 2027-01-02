"""python tests/mac_live.py tools|app|built      Mac only. REALLY opens programs, clicks and types: made for an
empty test machine (.github/workflows/mac.yml), not for the Mac you are working on."""
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from core import config  # noqa: E402

TMP = Path(tempfile.mkdtemp())
config.CONFIG_DIR, config.CONFIG_FILE, config.DATA_DIR = TMP / "config", TMP / "config/settings.json", TMP / "data"
import certifi  # noqa: E402

os.environ.setdefault("SSL_CERT_FILE", certifi.where())
from core import eyes, files, history, mac, pointer, screen, tools, winutil  # noqa: E402

history._FILE = TMP / "data/chat.json"
SHOTS = ROOT / "shots"
SHOTS.mkdir(exist_ok=True)
bad = []


def shot(name):
    subprocess.run(["screencapture", "-x", str(SHOTS / f"{name}.png")])


def check(name, ok, more=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}  {str(more)[:400]}", flush=True)
    if not ok:
        bad.append(name)
        shot("fail-" + "".join(c if c.isalnum() else "-" for c in name)[:40])


def step(fn):
    t = time.time()
    try:
        fn()
    except Exception as e:
        import traceback
        traceback.print_exc()
        check(fn.__name__, False, f"{type(e).__name__}: {e}")
    print(f"     {fn.__name__}: {time.time() - t:.1f}s", flush=True)


def run(tool, /, **args):
    t = time.time()
    out = tools.execute(tool, args)
    print(f"     {time.time() - t:4.1f}s {tool}{args} -> {' | '.join(out.splitlines())[:260]}", flush=True)
    return out


def until(f, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        got = f()
        if got:
            return got
        time.sleep(.2)
    return f()


PAGE = """<!doctype html><title>Roboo test page</title><body style="font:20px sans-serif">
<button onclick="document.title='pressed once'">Settings</button> <a href="#there" onclick="document.title='link opened'">Learn Python today</a>
<p><input aria-label="Search box" id=q onkeydown="if(event.key=='Enter')document.title='searched '+this.value">
<p><input type=range aria-label=Loudness min=0 max=100 value=20 style="width:400px" oninput="document.title='loud '+this.value">
<p><input type=password aria-label=Secret><div style="height:3000px"></div><button>Far below</button>"""


# ── tools ──
def permissions():
    print("macOS", subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip(), os.uname().machine)
    check("may click", mac.trusted())
    check("may see the screen", mac.can_see())


def lists():
    apps = [a["Name"] for a in mac.app_files()]
    check("finds programs", {"Safari", "TextEdit", "Calculator", "Finder"} <= set(apps), len(apps))
    check("default browser", winutil.default_browser(), winutil.default_browser())
    check("weather of this Mac", "cpu_percent" in run("system_status"))


def text_edit():
    out = run("open_app", name="notepad", write="Hello from ROBOO, नमस्ते")
    check("opens TextEdit and writes", "written" in out, out)
    check("the text is there", "Hello from ROBOO, नमस्ते" in screen.focused_text(), screen.focused_text())
    check("in front", winutil.process(winutil.foreground()) == "textedit", winutil.process(winutil.foreground()))
    run("press_keys", keys="ctrl+a")
    run("press_keys", keys="backspace")
    check("ctrl+a and backspace", screen.focused_text().strip() == "", repr(screen.focused_text()))
    run("type_text", text="second")
    check("types again", screen.focused_text().strip() == "second", screen.focused_text())
    w = winutil.foreground()
    run("window", action="maximize")
    check("maximises", until(lambda: winutil.box(w)[2] - winutil.box(w)[0] > 900, 3), winutil.box(w))
    shot("textedit")


def calculator():
    out = run("open_app", name="calculator", write="5+5=")
    shot("calculator")
    check("opens the calculator and types a sum", "written" in out, out)
    words = lambda: " ".join(str(mac._get(e, "AXValue")) for e in every(mac._element(winutil.foreground())) if mac._get(e, "AXRole") == "AXStaticText")
    check("it says 10", until(lambda: "10" in words(), 3), words())
    found = screen.items(winutil.foreground())
    print("     ", [i.name for i in found][:40])
    check("its buttons have names", len([i for i in found if i.role == "button"]) > 10, len(found))


def every(e, depth=0):
    if e is None or depth > 30:
        return
    yield e
    for c in mac._get(e, "AXChildren") or []:
        yield from every(c, depth + 1)


def browser(name):
    def job():
        import http.server
        import socket
        socket.getfqdn = lambda n="": n          # see main.py
        (TMP / "www").mkdir(exist_ok=True)
        (TMP / "www/index.html").write_text(PAGE)
        h = lambda *a: type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *_: None})(*a, directory=str(TMP / "www"))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/index.html"
        title = lambda: winutil.title(winutil.foreground())
        out = run("open_url", url=url, browser=name)
        check(f"{name}: opens a page", "Opened" in out, out)
        check(f"{name}: the page is in front", until(lambda: "Roboo test page" in title(), 20), title())
        shot(name)
        time.sleep(1)
        out = run("screen_items")
        check(f"{name}: names of the page", "Settings" in out and "Learn Python" in out, out.replace("\n", " | "))
        check(f"{name}: not what is out of sight", "Far below" not in out)
        out = run("click", target="Settings")
        check(f"{name}: presses a button", until(lambda: "pressed once" in title(), 3), title())
        out = run("click", target="learn python")
        check(f"{name}: presses a link", until(lambda: "link opened" in title(), 3), title())
        run("click", target="Search box")
        run("type_text", text="cricket")
        run("press_keys", keys="enter")
        check(f"{name}: fills a box", until(lambda: "searched cricket" in title(), 3), title())
        run("drag", what="Loudness", to="80%")
        check(f"{name}: moves a slider", until(lambda: title().startswith(("loud 7", "loud 8")), 3), title())
        run("click", target="Secret")
        out = run("type_text", text="x")
        check(f"{name}: leaves password boxes alone", "password" in out, out)
        run("scroll", direction="bottom")
        check(f"{name}: scrolls", until(lambda: "Far below" in run("screen_items"), 4))
        n = len(screen.tabs(winutil.foreground()))
        run("open_url", url="https://example.com", browser=name)
        check(f"{name}: another site gets its own tab", until(lambda: "Example" in title(), 15), title())
        until(lambda: any(t[0].startswith("Example") for t in screen.tabs(winutil.foreground())), 5)
        print("     tabs", n, [(t[0], t[1]) for t in screen.tabs(winutil.foreground())])
        out = run("open_url", url="https://example.com/", browser=name)
        check(f"{name}: an open site is used again", "already open" in out, out)
        shot(name + "-end")
    job.__name__ = f"browser_{name}"
    return job


def sound():
    before = mac.volume()
    check("volume", "30%" in run("set_volume", level=30) and mac.volume()[0] in (29, 30, 31), (before, mac.volume()))
    run("set_volume", mute=True)
    check("mute", mac.volume()[1], mac.volume())
    run("set_volume", mute=False)
    check("louder", mac.volume()[0] < int(run("set_volume", change=20).split("to ")[1].split("%")[0]))
    print("      microphone off:", winutil.mic_muted(), "| brightness:", run("set_brightness", level=70))


def file_work():
    d = Path.home() / "Downloads/roboo-live"
    d.mkdir(parents=True, exist_ok=True)
    (d / "old list.txt").write_text("x")
    (d / "bill.txt").write_text("x")
    check("renames", (run("manage_files", action="rename", path="downloads/roboo-live/bill", to="rent"), (d / "rent.txt").exists())[1])
    out = run("manage_files", action="delete", path="downloads/roboo-live/old list")
    check("deletes into the Trash", "Trash" in out and not (d / "old list.txt").exists(), out)
    check("leaves the system alone", "belongs to the system" in run("manage_files", action="delete", path="/Applications/Safari.app"))
    check("finds the folders", winutil.user_folder("videos").name == "Movies")
    tools.ctx.made = d / "rent.txt"
    tools.show_result()
    check("shows the file in the Finder", until(lambda: winutil.process(winutil.foreground()) == "finder", 5), winutil.process(winutil.foreground()))
    shot("finder")
    names = lambda: [f"{i.role} {i.name}" for i in screen.items(winutil.foreground())]
    check("names in the Finder", until(lambda: any("rent.txt" in n for n in names()), 4), names()[-30:])


def key_store():
    config.save({"nickname": "Nova", "provider": "gemini", "model": "auto", "api_key": "sk-live-test-\"quote 123456"})
    raw = config.CONFIG_FILE.read_text()
    mac._keys.clear()
    check("the API key is in the Keychain, not in the file", "sk-live" not in raw and config.load()["api_key"] == "sk-live-test-\"quote 123456", raw[:200])


def voices():
    """Microsoft's voice says something, Google writes it down: both over this Mac's own certificates."""
    import numpy as np
    from core import voice
    mp3 = voice._get_speaker().say("यूट्यूब खोलो और अरिजीत के गाने चलाओ", "hi-IN-MadhurNeural")
    (TMP / "a.mp3").write_bytes(mp3)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(TMP / "a.mp3"), str(TMP / "a.wav")], check=True)
    pcm = np.frombuffer((TMP / "a.wav").read_bytes()[4096:], np.int16)
    got = []
    l = voice.Listener(lambda v: None, lambda t, pressed, others, known: got.extend([t, *others]), lambda s: None, lambda m: got.append("ERROR " + m))
    l.auto = True                                # in its own setting: English (India) and Hindi listen together
    threading.Thread(target=l._loop, daemon=True).start()
    for i in range(0, len(pcm) - 800, 800):
        l._q.put(pcm[i:i + 800].tobytes())
        time.sleep(.05)
    for _ in range(60):
        l._q.put(np.zeros(800, np.int16).tobytes())
        time.sleep(.05)
    check("hears a sentence", any("youtube" in t.lower() or "यूट्यूब" in t for t in got), got)
    check("the second try works too", "youtube" in " ".join(l._again(pcm.tobytes())).lower())
    m = voice.Listener(lambda v: None, lambda *a: None, lambda s: None, lambda m: None)
    print("      microphone of this machine:", m._candidates(), m.start(), m.device_name)


def watching():
    e = eyes.Eyes(lambda: True, lambda: None)
    time.sleep(3)
    check("keeps watching the screen", until(lambda: e.picture() is not None, 3), e.words(True)[:300])
    e.awake = lambda: False


def closing():
    run("open_app", name="calculator")
    check("closes a program", "Closed" in run("close_app", name="calculator") and until(lambda: not mac.running("calculator"), 3))


# ── the whole app ──
def app():
    config.save({"nickname": "Nova", "user_name": "Asha", "provider": "ollama", "model": "x", "voice_enabled": True, "auto_listen": True})
    import main
    import webview
    from core import memory
    memory._FILE = TMP / "data/memory.json"
    start, seen = webview.start, []
    push = main.Api.push
    main.Api.push = lambda self, e: (seen.append({k: v for k, v in e.items() if k != "audio"} | {"sound": bool(e.get("audio"))})
                                     if e["type"] not in ("mic", "stream") else None, push(self, e))[1]

    def drive():
        try:
            win = webview.windows[0]
            api = win._js_api
            a = api._assistant
            t0 = time.time()
            check("window ready", until(lambda: api._ready, 60), f"{time.time() - t0:.1f}s")
            js = lambda s: win.evaluate_js(s)
            check("greets", until(lambda: any(e["type"] == "speak" and e["sound"] for e in seen), 15), [e for e in seen if e["type"] in ("speak", "notice", "mic_status")])
            playing = until(lambda: js("!!(NX.playing && NX.audio && !NX.audio.paused && NX.audio.currentTime > 0)"), 6)
            check("its voice plays without a click", playing, js("JSON.stringify({playing: !!NX.playing, state: NX.actx ? NX.actx.state : '-', audio: NX.audio ? [NX.audio.paused, NX.audio.currentTime, NX.audio.error && NX.audio.error.message] : 0})"))
            shot("app")
            print("      page:", js("navigator.userAgent"), "| mediaDevices:", js("!!navigator.mediaDevices"), "| hears interruptions:", js("!!NX.ear"))
            box = winutil.box(a.dock.hwnd)
            check("fills the screen", box[2] - box[0] > 900, box)
            check("stops speaking by itself", until(lambda: not a.listener.paused, 12))
            subprocess.Popen(["open", "-a", "TextEdit"])
            until(lambda: winutil.process(winutil.foreground()) == "textedit", 15)
            box, at = winutil.box(a.dock.hwnd), mac.position()
            js("window._l = 0; { const o = HUD.look; HUD.look = (x, y) => { _l++; o.call(HUD, x, y); }; } 1")
            pointer.glide(500, 5)                # the menu bar: outside the window
            check("the eyes follow the cursor outside the window", until(lambda: js("_l") > 0, 4), (box, at))
            a.dock.shrink()
            time.sleep(1.5)
            shot("small")
            check("small window only", a.dock.mini and a.dock.hwnd not in winutil._windows(), (a.dock.pill.box(), a.dock.pill.dense))
            check("the other program keeps the keyboard", winutil.process(winutil.foreground()) == "textedit", winutil.process(winutil.foreground()))
            for to in ("top-left", "center", "bottom-right"):
                a.dock.move(to)
                time.sleep(.4)
                print("     ", to, a.dock.pill.box())
            n = []
            paint = a.dock.pill._paint
            a.dock.pill._paint = lambda: (n.append(time.time()), paint())
            a.dock.pill.state = "THINKING"
            time.sleep(2)
            t0 = time.time()
            for _ in range(20):
                a.dock.pill.render()
            check("moves smoothly", len(n) > 20, f"{len(n) / 2:.0f} pictures a second, {(time.time() - t0) * 50:.0f} ms to draw one")
            l, t, r, b = a.dock.pill.buttons()["full"]
            x, y = a.dock.pill.box()[:2]
            pointer.glide(round(x + (l + r) / 2 * a.dock.pill.scale), round(y + (t + b) / 2 * a.dock.pill.scale))
            mac.click(*mac.position())
            check("its button brings the window back", until(lambda: not a.dock.mini, 4))
            time.sleep(1)
            check("the window is in front", winutil.foreground() == a.dock.hwnd, winutil.process(winutil.foreground()))
            shot("app-again")
            a.submit("volume 40 karo", source="text")
            check("does what is asked", until(lambda: mac.volume()[0] in (39, 40, 41), 6), mac.volume())
            a.submit("khud ko band karo", source="text")
            check("closes itself", until(lambda: api._closed, 8))
        except Exception:
            import traceback
            traceback.print_exc()
            bad.append("drive")
        finally:
            time.sleep(1)
            print("FAILED:" if bad else "ALL OK", bad, flush=True)
            os._exit(bool(bad))

    webview.start = lambda *x, **k: (threading.Thread(target=drive, daemon=True).start(), start(*x, **k))
    main.main()
    time.sleep(20)                               # drive() ends the program


def built():
    path = ROOT / "dist/ROBOO.app"
    subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(path)])
    subprocess.Popen(["open", str(path)])
    here = lambda: next((h for h in winutil._windows() if winutil.process(h) == "roboo"), None)
    h = until(here, 40)
    check("the built app opens", h, winutil.title(h) if h else "")
    time.sleep(12)
    shot("built")
    check("and stays open", here() and winutil.box(here())[2] > 900, winutil.box(here()) if here() else "")
    print("     error log:", [f.read_text()[-1500:] for f in (Path.home() / "Library/Application Support/ROBOO").rglob("error.log")])


if __name__ == "__main__":
    what = sys.argv[1]
    tools.ctx.confirm = lambda title, detail: True
    tools.ctx.pointer = pointer
    if what == "app":
        app()
    for fn in {"tools": (permissions, lists, key_store, sound, text_edit, calculator, file_work, watching, voices,
                         browser("chrome"), browser("safari"), closing), "built": (built,)}[what]:
        step(fn)
    print("FAILED:" if bad else "ALL OK", bad, flush=True)
    os._exit(bool(bad))
