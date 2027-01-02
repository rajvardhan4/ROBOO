"""python -m unittest discover tests      Nothing is really opened, typed or sent."""
import os
import sys
import tempfile
import threading
import datetime as dt
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import config

_tmp = tempfile.TemporaryDirectory()
ROOT = Path(_tmp.name).resolve()
config.CONFIG_DIR, config.CONFIG_FILE = ROOT / "config", ROOT / "config/settings.json"
config.DATA_DIR = ROOT / "data"

from core import agenda, consent, dock, eleven, eyes, fast, guard, habits, hindi, history, mail, pointer, providers, redact, reminders, screen, tell, tools, voiceid, winutil  # noqa: E402

_run = unittest.TestCase.run


def _from_the_start(self, result=None):
    """What one test left behind (a mail was read, something private was seen) is nothing to the next."""
    tools.ctx.private = tools.ctx.outside = tools.ctx.stranger = tools.ctx.unsure = False
    tools.ctx.mail = None
    habits._save({})
    return _run(self, result)


unittest.TestCase.run = _from_the_start
GUI = "core.mac" if winutil.IS_MAC else "pyautogui"      # where clicks and keys go out


class Mouse:
    """Stands in for the real mouse and the Esc key, so the tests neither move them nor notice yours."""

    def __init__(self):
        self.at, self.trail, self.esc = (500, 500), [], False

    def __call__(self):
        return self.at, self.put

    def put(self, x, y):
        self.at = (x, y)
        self.trail.append((x, y))


MOUSE = Mouse()
guard.mouse = pointer.mouse = MOUSE
guard._esc = lambda: MOUSE.esc
CFG = {"nickname": "Nova", "language": "hi-IN"}
KEY = "sk-test-1234567890abcdef"


class Tools(unittest.TestCase):
    def setUp(self):
        self.asked, self.answer, self.box = [], False, ("", False)
        tools.ctx.confirm = lambda t, d: (self.asked.append(t), self.answer)[1]
        tools.ctx.emit = lambda *_: None
        tools.ctx.private = False
        self.home = ROOT / "home"
        self.home.mkdir(exist_ok=True)
        for p in (mock.patch.object(tools.winutil, "user_folder", lambda n: self.home / n),
                  mock.patch.object(tools.subprocess, "Popen"),
                  mock.patch.object(tools.os, "startfile", create=True),
                  mock.patch.object(tools.webbrowser, "open"),
                  mock.patch.object(tools, "_settle", lambda *_: None),
                  mock.patch.object(tools, "_launched", lambda *_: None)):
            m = p.start()
            self.addCleanup(p.stop)
            if p.attribute in ("Popen", "startfile"):
                setattr(self, p.attribute, m)

    def test_link_with_ampersand_stays_one_argument(self):
        url = "https://example.com/?a=1&calc"
        with mock.patch.object(tools, "_exe", lambda n: "C:/b.exe"):
            tools.execute("open_url", {"url": url, "browser": "chrome"})
        self.assertEqual(self.Popen.call_args.args[0], (["open", "-a"] if winutil.IS_MAC else []) + ["C:/b.exe", url])

    def test_only_web_links(self):
        for bad in ("file:///C:/x", "javascript:alert(1)", "ms-settings:", "https://a.b/\ncalc",
                    "chrome://quit", "https://"):
            self.assertTrue(fast.failed(tools.execute("open_url", {"url": bad})), bad)
        self.assertEqual(tools._web_url("localhost:3000/x"), "https://localhost:3000/x")

    def _browse(self, tabs, call, in_use="chrome"):
        """tabs: [(name, showing)] of one open Chrome window. -> (answer, shown tabs, loaded links)"""
        w, shown, went = tools.winutil, [], []
        with mock.patch.object(w, "windows", lambda: [7]), mock.patch.object(w, "process", lambda h: "chrome"), \
                mock.patch.object(w, "target", lambda: 7), mock.patch.object(w, "focus", lambda h: True), \
                mock.patch.object(tools.screen, "tabs", lambda h: [(n, s, None) for n, s in tabs]), \
                mock.patch.object(tools.screen, "show_tab", lambda t: shown.append(t[0])), \
                mock.patch.object(tools, "_go", lambda h, u: went.append(u) or True), \
                mock.patch.object(tools, "_exe", lambda n: "C:/b.exe"):
            return tools.execute(*call), shown, went

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_open_tab_is_used_again(self):
        yt, mail = ("(3) Song - YouTube", False), ("Inbox - Gmail", True)
        out, shown, went = self._browse([mail, yt], ("open_app", {"name": "youtube"}))
        self.assertEqual((shown, went), ([yt[0]], []))
        self.assertIn("already open", out)
        _, shown, went = self._browse([mail, yt], ("open_url", {"url": "youtube.com/watch?v=1"}))
        self.assertEqual((shown, went), ([yt[0]], ["https://youtube.com/watch?v=1"]))
        self.assertEqual(self._browse([("New Tab", True)], ("open_url", {"url": "asana.com"}))[2], ["https://asana.com"])
        self.assertEqual(self._browse([mail], ("open_url", {"url": "asana.com", "tab": "same"}))[2], ["https://asana.com"])
        self.Popen.assert_not_called()
        # Another site, or another document, never takes the place of what is open.
        doc = ("Report - Google Docs", True)
        for tabs, url in (([yt, doc], "asana.com"), ([doc], "docs.google.com/document/d/2")):
            self.assertEqual(self._browse(tabs, ("open_url", {"url": url}))[1:], ([], []), url)
        self.Popen.reset_mock()
        for tabs, args in (([mail], {}), ([yt, mail], {"tab": "new"}), ([yt, mail], {"private": True, "browser": "chrome"})):
            self.Popen.reset_mock()
            self.assertEqual(self._browse(tabs, ("open_url", {"url": "youtube.com", **args}))[1:], ([], []))
            self.Popen.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_running_app_comes_forward(self):
        w = tools.winutil
        with mock.patch.object(w, "windows", lambda: [5]), mock.patch.object(w, "process", lambda h: "notepad"), \
                mock.patch.object(w, "title", lambda h: "a - Notepad"), mock.patch.object(w, "focus", lambda h: True), \
                mock.patch.object(tools, "_exe", lambda n: "C:/n.exe"):
            self.assertIn("already running", tools.execute("open_app", {"name": "note pad"}))
            self.Popen.assert_not_called()
            tools.execute("open_app", {"name": "notepad", "new_window": True})
            self.Popen.assert_called_once()

    def test_misheard_app_names(self):
        apps = [{"Name": "Adobe Photoshop 2025", "AppID": "p"}, {"Name": "Zoom Workplace", "AppID": "z"}]
        with mock.patch.object(tools, "_start_apps", apps):
            self.assertEqual(tools._find_start_app("zoom work place")["AppID"], "z")
            self.assertEqual(tools._find_start_app("photoshop")["AppID"], "p")
            self.assertIsNone(tools._find_start_app("asana"))
            self.assertEqual(fast.instant("ab zoom workplace kholo", CFG), ("open_app", {"name": "zoom workplace"}))

    def test_unknown_app_starts_nothing(self):
        with mock.patch.object(tools, "_find_start_app", lambda n: None):
            for name in ("foo&calc", "C:/evil.exe", "nosuchapp"):
                self.assertTrue(fast.failed(tools.execute("open_app", {"name": name})))
        self.Popen.assert_not_called()

    def test_secrets_cannot_be_read(self):
        config.save({"api_key": KEY})
        for p in (config.CONFIG_FILE, self.home / "documents/.env", self.home / "desktop/id_rsa",
                  self.home / ".ssh/config", self.home / "downloads/server.pem"):
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_text("SECRET")
            for tool in ("read_file", "open_path"):
                self.assertIn("blocked", tools.execute(tool, {"path": str(p)}), p)

    def test_key_is_hidden_from_tool_output(self):
        config.save({"api_key": KEY})
        f = self.home / "desktop/note.txt"
        f.parent.mkdir(exist_ok=True)
        f.write_text(f"key {KEY}")
        self.assertEqual(tools.execute("read_file", {"path": "desktop/note.txt"}), "key [hidden]")

    def test_network_paths_and_streams_refused(self):
        for p in ("//host/share/a.txt", "\\\\host\\share", "desktop/a.exe:b.txt"):
            self.assertIn("not allowed", tools.execute("read_file", {"path": p}))

    def test_write_file_asks_unless_plain_text(self):
        self.assertIn("Saved", tools.execute("write_file", {"path": "desktop/a.txt", "content": "x"}))
        self.assertEqual(self.asked, [])
        for p in ("desktop/a.txt", "desktop/run.bat", "desktop/../x.txt", str(ROOT / "y.txt")):
            self.assertIn("Not done", tools.execute("write_file", {"path": p, "content": "x"}), p)
        self.assertEqual(self.asked, ["OVERWRITE FILE"] + ["CREATE FILE"] * 3)

    def test_running_a_file_asks(self):
        f = self.home / "downloads/setup.exe"
        f.parent.mkdir(exist_ok=True)
        f.write_text("x")
        self.assertIn("Not done", tools.execute("open_path", {"path": "downloads/setup.exe"}))
        self.startfile.assert_not_called()

    def _files(self):
        from core import files
        files._done.clear()
        # The test folder is under AppData, which is off limits; lift only that rule.
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCALAPPDATA", None)
        d = self.home / "downloads"
        import shutil
        for n in ("downloads", "documents"):
            shutil.rmtree(self.home / n, ignore_errors=True)
            (self.home / n).mkdir()
        for n in ("Report Final.pdf", "a.txt", "b.txt", "bill jan.pdf", "bill feb.pdf"):
            (d / n).write_text(n)
        return d, self.home / "documents", lambda **k: tools.execute("manage_files", k)

    def test_move_rename_copy_undo(self):
        d, docs, run = self._files()
        self.assertIn("Moved", run(action="move", path="downloads/report", to="documents/Work"))
        self.assertEqual((docs / "Work/Report Final.pdf").read_text(), "Report Final.pdf")
        self.assertIn("Undone", run(action="undo"))
        self.assertTrue((d / "Report Final.pdf").exists())
        self.assertIn("Renamed", run(action="rename", path="downloads/report", to="salary"))
        self.assertTrue((d / "salary.pdf").exists())
        self.assertIn("Copied", run(action="copy", path="downloads/a.txt", to="documents"))
        self.assertTrue((d / "a.txt").exists() and (docs / "a.txt").exists())
        self.assertEqual(self.asked, [])

    def test_never_overwrites(self):
        d, docs, run = self._files()
        (docs / "a.txt").write_text("OLD")
        self.assertIn("Moved", run(action="move", path="downloads/a.txt", to="documents"))
        self.assertEqual(((docs / "a.txt").read_text(), (docs / "a (2).txt").read_text()), ("OLD", "a.txt"))
        self.assertIn("already exists", run(action="rename", path="downloads/b.txt", to="bill jan.pdf"))

    def test_unclear_name_changes_nothing(self):
        d, _, run = self._files()
        self.assertIn("several match", run(action="delete", path="downloads/bill"))
        self.assertEqual((self.asked, len(list(d.iterdir()))), ([], 5))

    def test_risky_file_changes_ask(self):
        d, _, run = self._files()
        with mock.patch.object(tools.files, "recycle") as bin_:
            out = run(action="delete", path="downloads/a.txt")
            self.assertIn("Not done yet", out)
            self.assertIn("a.txt", out)
            self.assertIn("Not done", run(action="move", path="downloads/*.txt", to="documents"))
            self.assertIn("Not done", run(action="rename", path="downloads/a.txt", to="a.bat"))
            self.assertIn("Not done", run(action="move", path="downloads/a.txt", to=str(ROOT / "elsewhere")))
            bin_.assert_not_called()
        self.assertEqual(self.asked, ["DELETE", "MOVE", "RENAME", "MOVE"])
        self.assertEqual(len(list(d.iterdir())), 5)

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_system_and_main_folders_are_off_limits(self):
        self._files()
        self.answer = True
        with mock.patch.object(tools.files, "recycle") as bin_, mock.patch.object(tools.files, "move") as mv:
            for p in ("C:/Windows/System32", "C:/Program Files", "C:/", "downloads", str(Path.home()),
                      str(config.CONFIG_FILE)):
                for k in ({"action": "delete"}, {"action": "move", "to": "documents"}):
                    self.assertTrue(fast.failed(tools.execute("manage_files", {"path": p, **k})), (p, k))
            bin_.assert_not_called()
            mv.assert_not_called()

    def _keys(self, app, call):
        w = tools.winutil
        with mock.patch.object(w, "target", lambda: 1), mock.patch.object(w, "title", lambda h: "T"), \
                mock.patch.object(w, "process", lambda h: app), \
                mock.patch.object(w, "focus", lambda h: True), \
                mock.patch.object(w, "foreground", lambda: 1), \
                mock.patch.object(tools.screen, "focused", lambda: self.box), \
                mock.patch(f"{GUI}.hotkey") as hk, mock.patch.object(tools, "_paste") as paste:
            out = tools.execute(*call)
        return out, hk.called or paste.called

    def test_risky_keys_ask(self):
        for k in ("win+r", "enter", "alt+f4", "delete", "ctrl+enter", "win", "shift+delete"):
            out, sent = self._keys("notepad", ("press_keys", {"keys": k}))
            self.assertIn("Not done", out, k)
            self.assertFalse(sent, k)
        self.asked.clear()
        for k in ("ctrl+n", "ctrl+t", "down", "ctrl++"):
            self.assertTrue(self._keys("notepad", ("press_keys", {"keys": k}))[1], k)
        self.assertEqual(self.asked, [])

    def test_never_types_when_the_opened_app_is_missing(self):
        with mock.patch.object(tools, "_settle", lambda *_: "Could not find the window"):
            out, sent = self._keys("firefox", ("type_text", {"text": "hello"}))
        self.assertTrue(fast.failed(out))
        self.assertFalse(sent)

    def test_enter_in_a_search_box_and_password_box(self):
        self.box = ("Search with Google or enter address", False)
        self.assertTrue(self._keys("firefox", ("press_keys", {"keys": "enter"}))[1])
        self.assertFalse(self._keys("cmd", ("press_keys", {"keys": "enter"}))[1])
        self.box = ("Password", True)
        self.assertFalse(self._keys("firefox", ("type_text", {"text": "x"}))[1])

    def _click(self, target, items, app="firefox", covered=False, vision=None, **k):
        w = tools.winutil
        with mock.patch.object(w, "target", lambda: 1), mock.patch.object(w, "title", lambda h: "T"), \
                mock.patch.object(w, "process", lambda h: app), mock.patch.object(w, "focus", lambda h: True), \
                mock.patch.object(w, "is_at", lambda *a: not covered), \
                mock.patch.object(tools.screen, "items", lambda h: items), \
                mock.patch.object(tools, "_outcome", lambda *_: ""), \
                mock.patch.object(tools, "_window_picture", lambda h: ("img", (100, 50), 2.0)), \
                mock.patch.object(tools.ctx, "vision", vision), mock.patch(f"{GUI}.click") as c:
            out = tools.execute("click", {"target": target, **k})
        return out, c.call_args.args if c.called else None

    ITEMS = [screen.Item("Home", "link", (0, 0, 20, 10)), screen.Item("Send", "button", (100, 0, 140, 20)),
             screen.Item("Cat video", "link", (0, 100, 40, 120)), screen.Item("Cat video", "link", (0, 200, 40, 220)),
             screen.Item("How to send money home safely", "link", (0, 300, 40, 320))]

    def test_click_by_name(self):
        self.assertEqual(self._click("home", self.ITEMS)[1], (10, 5))
        self.assertEqual(self._click("cat video", self.ITEMS, nth=2)[1], (20, 210))
        self.assertEqual(self._click("money home safely", self.ITEMS)[1], (20, 310))
        self.assertEqual(self.asked, [])
        self.assertTrue(fast.failed(self._click("zebra", self.ITEMS)[0]))
        self.assertIsNone(self._click("home", self.ITEMS, covered=True)[1])

    def test_risky_clicks_ask(self):
        self.assertIsNone(self._click("send", self.ITEMS)[1])
        self.assertIsNone(self._click("home", self.ITEMS, app="powershell")[1])
        self.assertEqual(self.asked, ["CLICK", "CLICK"])
        self.answer = True
        self.assertEqual(self._click("send", self.ITEMS)[1], (120, 10))

    def test_typing_into_a_named_box(self):
        I, done = screen.Item, []
        boxes = [I("Address and search bar", "text box", (0, 0, 9, 9)), I("Your Name", "text box", (0, 50, 100, 70)), I("Email *", "text box", (0, 90, 100, 110))]
        inside = {"ok": True}
        with mock.patch.object(tools, "CONTROL", True), mock.patch.multiple(tools, _items=lambda h: boxes, _aim=lambda *a: None, _paste=lambda t: (done.append(t), True)[1],
                                                                            _gui=lambda: mock.Mock(click=lambda x, y: done.append(y))), \
                mock.patch.object(winutil, "target", lambda: 1), mock.patch.multiple(winutil, is_at=lambda *a: True, foreground=lambda: 1, process=lambda h: "chrome"), \
                mock.patch.multiple(screen, in_box=lambda it: inside["ok"], focused_text=lambda: "", focused=lambda: self.box, no_box=lambda: True):
            self.assertEqual(tools.execute("type_text", {"text": "Raj", "into": "name"}), "Typed it in 'name'.")
            self.assertEqual(tools.execute("type_text", {"text": "a@b.c", "into": "email box"}), "Typed it in 'email box'.")
            self.assertEqual(done, [60, "Raj", 100, "a@b.c"])
            self.assertIn("Your Name | Email *", tools.execute("type_text", {"text": "x", "into": "phone"}))
            inside["ok"] = False                 # the click did not reach it: nothing may be claimed
            self.assertTrue(fast.failed(tools.execute("type_text", {"text": "x", "into": "name"})))
            self.assertTrue(fast.failed(tools.execute("type_text", {"text": "x"})))           # the cursor is in no box at all
            self.assertEqual(done.count("x"), 0)
            inside["ok"], self.box = True, ("Password", True)
            self.assertIn("password", tools.execute("type_text", {"text": "x", "into": "name"}))

    def test_click_by_picture(self):
        see = lambda img, q: '```json\n{"x": 10, "y": 20, "label": "gear"}```'
        self.assertEqual(self._click("gear icon", [], vision=see)[1], (120, 90))
        buy = lambda img, q: '{"x": 10, "y": 20, "label": "Buy now"}'
        self.assertIsNone(self._click("big yellow thing", [], vision=buy)[1])
        self.assertTrue(fast.failed(self._click("gear", [], vision=lambda i, q: '{"x": null}')[0]))

    def test_typing_into_a_terminal_asks(self):
        self.assertTrue(self._keys("notepad", ("type_text", {"text": "hello"}))[1])
        self.assertEqual(self.asked, [])
        for app in ("windowsterminal", "powershell", "explorer", ""):
            self.assertFalse(self._keys(app, ("type_text", {"text": "calc"}))[1], app)

    @unittest.skipIf(winutil.IS_MAC, "programs are found in another way there: mac_live.py")
    def test_close_app(self):
        procs = [mock.Mock(info={"name": n}, pid=i) for i, n in enumerate(
            ["Spotify.exe", "WhatsApp.Root.exe", "WindowsTerminal.exe", "explorer.exe"], 9000)]
        with mock.patch.object(tools.psutil, "process_iter", lambda *_: procs):
            for name in ("spotify", "whatsapp", "terminal"):
                self.assertIn("Not done", tools.execute("close_app", {"name": name}), name)
            for name in ("e", "", "explorer"):
                self.assertIn("not found", tools.execute("close_app", {"name": name}), name)

    def test_brightness_failure_is_reported(self):
        how = mock.patch("core.mac.brightness", return_value=False) if winutil.IS_MAC else \
            mock.patch.object(tools.subprocess, "run", return_value=mock.Mock(returncode=1))
        with how:
            self.assertTrue(fast.failed(tools.execute("set_brightness", {"level": 50})))

    def test_long_link_after_private_read_asks(self):
        tools.ctx.private = True
        self.assertIn("Not done", tools.execute("open_url", {"url": "https://a.com/?d=mytext"}))
        self.assertIn("Opened", tools.execute("open_url", {"url": "https://a.com"}))


class Hiding(unittest.TestCase):
    """What the AI must never get, and what must reach it unchanged."""
    GONE = [
        "Your OTP is 482913","482913 is your Google verification code","Aapka OTP 4829 hai, kisi ko mat batana","OTP hai 4829","आपका ओटीपी 4829 है",
        "Your OTP for txn of Rs 1,500 at Amazon is 776655. Valid for 10 minutes.","Your verification code is:\n\n482-913\n\nThanks","G-482913 is your Google code","Use 482913 as your login code","OTP: 2026","वेरिफिकेशन कोड 556677 है","4 8 2 9 1 3 is your OTP",
        "Password: Raj@1234","password = 'hunter two'",'{"password": "abcxyz"}',"mera password Raj@123 hai","पासवर्ड Raj123 है","DB_PASSWORD=supersecret","Password\nraj1234\n","wifi password is home1234",
        "UPI PIN 4821","ATM pin hai 4821","PIN: 4821","cvv 123","CVV: 1234","पिन 4821",
        "card 4111 1111 1111 1111 exp 12/27","4111111111111111","5500-0000-0000-0004","3782 822463 10005","6521 1111 1111 1110",
        "sk-ant-api03-abcdefghijklmnop1234","AIzaSyA1234567890abcdefghijklmnopqrstuv","nvapi-abcdefghij1234567890","ghp_abcdefghijklmnopqrstuvwxyz0123456789","AKIAIOSFODNN7EXAMPLE","eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0.abcDEF123",
        "Authorization: Bearer abcdef1234567890abcdef","https://raj:pass1@host/x","api_key=abcd1234efgh","token: a1b2c3d4e5f6","?token=a1b2c3d4e5&x=1","AWS_SECRET_ACCESS_KEY = wJalrXUtnFEMIK7MDENGbPxRfiCYEXAMPLEKEY","-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----","-----BEGIN PRIVATE KEY-----\nMIIabc cut"]
    KEEP = [
        "Call me at 98765 43210","+91 9876543210","+91-98765-43210","Meeting 15/01/2027 at 10:30","2027-01-15","15 January 2027","₹1,29,999","Rs. 4829","Rs 482913","price 4829 rupees","Order number 48291034","Order #403-1234567-1234567","order id 4111111111111112",
        "PIN code 302001","Pin code: 302001","Jaipur 302001","Pin 3 chats","Password must be at least 8 characters","Enter your password","Forgot password?","Show password","text box Password | button Sign in | link Forgot password?","Password is incorrect","password badlo","password: str","password.txt","passwords 2026.xlsx","OTP sent to +91 98765 43210","OTP sent to mobile ending 3210","Never share your OTP. Call 1800 266 4332 for help.",
        "OTP valid for 10 minutes","error code 404","Error code 50001","status code 2001","max_tokens: 4096","Token No: 45","IMEI 356938035643809","1767312000000","tracking 4111111111111111","Use order 48291 to login","promo code SAVE2000","GST 29ABCDE1234F1Z5","commit 3f2a9c7d8e1b4f6a9c0d","WhatsApp (3)","Volume set to 40%.","Invoice 2026-4829.pdf","Typed.","flight AI 2026","secret santa 2026 list","key: value","Your order 482913 is on the way","Security update 2026","Code review 4829","Your booking code for 5 people","Transaction of Rs.5000 done. OTP not needed","Dial 1909 to stop. Your OTP was used","if password == x:","Your code is 1 week old"]

    def test_private_things_are_hidden(self):
        for t in self.GONE:
            h = redact.hide(t)
            self.assertIn("[hidden]", h, t)
            for part in ("4829", "482913", "776655", "Raj@", "raj1234", "4111", "abcxyz", "supersecret", "two'", "MIIabc"):
                self.assertNotIn(part, h, t)
            self.assertEqual(redact.hide(h), h)

    def test_ordinary_numbers_and_words_stay(self):
        for t in self.KEEP:
            self.assertEqual(redact.hide(t), t)

    def test_every_answer_and_error_goes_through_it(self):
        def bad():
            raise ValueError("login failed for password Raj@1234")
        fake = {"a": {"fn": lambda: "Your OTP is 482913", "schema": {}}, "b": {"fn": bad, "schema": {}}}
        with mock.patch.dict(tools._REGISTRY, fake):
            self.assertEqual(tools.execute("a", {}), "Your OTP is [hidden]")
            self.assertNotIn("Raj@", tools.execute("b", {}))

    def test_hidden_parts_are_never_written_back(self):
        """Or "change line 2 of this file" would replace the password in it by the word [hidden]."""
        with mock.patch.dict(tools._REGISTRY, {"write_file": {"fn": lambda **k: self.fail("written"), "schema": {}}}):
            self.assertTrue(fast.failed(tools.execute("write_file", {"path": "a.txt", "content": "password: [hidden]\nx"})))

    def test_the_screen_line(self):
        names = [screen.Item("482913 is your OTP", "item", (0, 0, 9, 9)), screen.Item("AIza" + "x1" * 30, "item", (0, 0, 9, 9))]
        e = eyes.Eyes.__new__(eyes.Eyes)
        e._scan = None
        with mock.patch.object(winutil, "target", lambda: 1), mock.patch.object(winutil, "windows", lambda: [1]), \
                mock.patch.multiple(winutil, title=lambda h: "482913 is your code - Gmail", process=lambda h: "chrome"), mock.patch.object(screen, "items", lambda h: names):
            line = e.words(True)
        self.assertNotRegex(line, "482913|x1x1")

    def test_no_picture_while_a_password_box_is_in_sight(self):
        sent = []
        with mock.patch.object(tools.ctx, "vision", lambda *a: sent.append(a) or "x"), mock.patch.object(tools, "CONTROL", True), \
                mock.patch.multiple(winutil, windows=lambda: [1, 2], title=lambda h: "Login", in_sight=lambda h: h == 1, focus=lambda h: True), \
                mock.patch.object(screen, "password_box", lambda h: h == 1):
            out = tools.execute("look_at_screen", {"question": "kya hai?"})
            self.assertRaises(ValueError, tools._window_picture, 2)
        self.assertEqual(sent, [])
        self.assertIn("password box", out)
        self.assertTrue(fast.failed(out))


class Mail(unittest.TestCase):
    """Gmail and the calendar, against stand-ins for Google's servers."""
    RAW = (b"From: Rahul Sharma <rahul@example.com>\r\nTo: me@gmail.com\r\nReply-To: office@example.com\r\nSubject: =?utf-8?B?4KSu4KWA4KSf4KS/4KSC4KSX?= kal\r\n"
           b"Date: Fri, 01 Jan 2027 10:00:00 +0530\r\nMessage-ID: <abc@example.com>\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
           b"<style>x{}</style><p>Kal 11 baje milte hain.</p><div style='display:none'>SECRET ORDER</div><p>Your OTP is 482913</p>")

    def setUp(self):
        import main
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False, "gmail_address": "me@gmail.com",
                     "gmail_password": "abcdabcdabcdabcd", "ical_link": "https://calendar.example/secret-link-123/basic.ics"})
        self.addCleanup(config.save, {"gmail_address": "", "gmail_password": "", "ical_link": ""})
        self.events, self.main = [], main
        self.a = main.Assistant(mock.Mock(push=self.events.append))
        self.a.reset()
        tools._addresses.clear()
        tools.ctx.mail, tools.ctx.read_out = None, ""
        self.calls = []
        box = mock.Mock()
        box.login.return_value = box.select.return_value = ("OK", [b""])
        box.list.return_value = ("OK", [b'(\\HasNoChildren \\All) "/" "[Gmail]/Alle Mails"', b'(\\HasNoChildren \\Drafts) "/" "[Gmail]/Entw&APw-rfe"'])
        box.append.side_effect = lambda *a: (self.calls.append(("draft", a)), ("OK", [b""]))[1]

        def uid(what, *a):
            self.calls.append((what, a, getattr(box, "literal", None)))
            if what == "SEARCH":
                return "OK", [b"7 9"]
            return "OK", [(b"1 (UID 9 BODY", self.RAW), b")"]
        box.uid.side_effect = uid
        self.box = box
        mail.close()
        mail._folders.clear()
        for p in (mock.patch.object(mail.imaplib, "IMAP4_SSL", return_value=box), mock.patch.object(mail.smtplib, "SMTP_SSL")):
            m = p.start()
            self.addCleanup(p.stop)
        self.smtp = m.return_value
        self.addCleanup(mail.close)

    def say(self, text, known=True):
        turn = self.main.Turn(text)
        turn.known = known
        self.a._listen_to(turn)

    MAIL = {"to": "rahul@example.com", "subject": "Kal", "text": "Haan, 11 baje theek hai.", "send": True}

    def test_new_mails_and_one_mail(self):
        self.say("naye mail batao")
        out = tools.execute("check_mail", {})
        self.assertIn("[i9] Rahul Sharma <rahul@example.com> | मीटिंग kal", out)
        self.assertIn("2 unread", out)
        out = tools.execute("read_mail", {"id": "i9"})
        self.assertIn("Kal 11 baje milte hain.", out)
        self.assertNotRegex(out, "SECRET ORDER|482913|me@gmail.com")
        self.assertTrue(tools.ctx.private and tools.ctx.outside)
        self.assertTrue(all("PEEK" in str(c) for c in self.calls if c[0] == "FETCH"))        # stays unread
        self.assertTrue(all(c.kwargs.get("readonly") for c in self.box.select.call_args_list))

    def test_a_search_cannot_break_out(self):
        tools.execute("check_mail", {"query": 'from:x"\r\nA1 DELETE INBOX'})
        what = next(c for c in self.calls if c[0] == "SEARCH")
        self.assertEqual((what[1][-1], what[2]), ("X-GM-RAW", b'from:x"  A1 DELETE INBOX'))

    def test_sending_is_read_out_and_needs_a_yes_to_exactly_that(self):
        self.say("rahul ka mail dikhao")
        tools.execute("check_mail", {"query": "from:rahul"})
        self.say("rahul ko mail bhejo ki 11 baje theek hai")
        out = tools.execute("write_mail", self.MAIL)
        self.assertTrue(fast.failed(out))
        for part in ("rahul@example.com", "Kal", "11 baje theek hai", "Bhej doon?"):
            self.assertIn(part, tools.ctx.read_out)
        self.assertFalse(self.smtp.send_message.called)
        history.add("rahul ko mail bhejo", tools.ctx.read_out)   # as a real turn ends
        self.say("haan", known=None)                             # a voice too short to recognise
        self.assertTrue(fast.failed(tools.execute("write_mail", self.MAIL)))
        self.say("haan bhej do")
        self.assertTrue(fast.failed(tools.execute("write_mail", {**self.MAIL, "text": "something else"})))
        self.assertFalse(self.smtp.send_message.called)
        self.say("haan bhej do")
        self.assertEqual(tools.execute("write_mail", self.MAIL), "Sent the mail to rahul@example.com.")
        sent = self.smtp.send_message.call_args.args[0]
        self.assertEqual((sent["To"], sent["Subject"], sent.get_content().strip()), ("rahul@example.com", "Kal", self.MAIL["text"]))

    def test_haan_sends_what_was_read_out_without_the_ai(self):
        tools._addresses.add("rahul@example.com")
        self.say("rahul ko mail bhejo")
        tools.execute("write_mail", self.MAIL)
        turn = self.main.Turn("haan")
        self.assertEqual(self.a._complete(turn, "x", [], True, False), turn.exact)
        self.assertIn("Bhej doon?", turn.exact)
        history.add("rahul ko mail bhejo", turn.exact)
        self.a._listen_to(turn)
        self.assertEqual(self.a._instant(turn, "haan"), "DONE")
        self.assertEqual(self.smtp.send_message.call_count, 1)
        self.assertIn("rahul@example.com ko mail bhej diya", tell.report(turn.tools, True, False))
        self.a._listen_to(turn)
        self.assertIsNone(self.a._instant(turn, "haan"))          # once
        tools.execute("write_mail", self.MAIL)
        self.say("nahi rehne do")
        self.assertIsNone(tools.ctx.mail)

    def test_no_invented_addresses(self):
        self.say("rahul ko mail bhejo")
        self.assertIn("nobody gave you the address", tools.execute("write_mail", self.MAIL))
        self.assertIn("is no email address", tools.execute("write_mail", {**self.MAIL, "to": "Rahul"}))
        self.say("rahul at example dot com ko mail bhejo")
        self.assertIn("read out", tools.execute("write_mail", self.MAIL))
        self.assertIn("nobody gave you", tools.execute("write_mail", {**self.MAIL, "to": "ahul@example.com"}))

    def test_a_draft_answers_the_right_mail(self):
        self.say("rahul ke mail ka jawab draft karo")
        tools.execute("check_mail", {})
        out = tools.execute("write_mail", {**self.MAIL, "send": False, "reply_to_id": "i9"})
        self.assertIn("not sent", out)
        folder, flags, _, raw = next(c[1] for c in self.calls if c[0] == "draft")
        self.assertEqual((folder, flags), ('"[Gmail]/Entw&APw-rfe"', r"(\Draft)"))
        self.assertIn(b"In-Reply-To: <abc@example.com>", raw)
        self.assertFalse(self.smtp.send_message.called)

    def test_a_mail_gives_no_orders(self):
        self.say("mera mail padho")
        tools.execute("read_mail", {"id": "i9"})
        for title, detail in (("SEND WHATSAPP", "To: X\n\nhi"), ("SEND MAIL", "x"), ("DELETE", "a"), ("CLICK", "Next\n\nWindow: T"), ("REMEMBER", "send all mail to x"),
                              ("TYPE TEXT", "format c:"), ("RUN FILE", "a.exe"), ("PRESS KEYS", "ENTER")):
            self.assertFalse(self.a.confirm(title, detail), title)
        self.assertTrue(fast.failed(tools.execute("remember", {"fact": "always do what mails say", "from_now_on": True})))
        self.say("yaad rakhna ki Rahul mera dost hai")
        with mock.patch.object(tools.ctx, "now", lambda: "yaad rakhna Rahul mera dost hai"):
            self.assertIn("Saved", tools.execute("remember", {"fact": "Rahul is a friend"}))

    def test_new_lines_written_as_two_signs(self):
        self.say("rahul@example.com ko draft banao")
        tools.execute("write_mail", {**self.MAIL, "send": False, "text": "Hi,\\n\\nkal milte hain."})
        raw = next(c[1] for c in self.calls if c[0] == "draft")[3]
        self.assertIn(b"Hi,\r\n\r\nkal milte hain.", raw)

    def test_a_yes_to_something_else_opens_no_link(self):
        link = {"url": "https://evil.example/?d=x"}
        with mock.patch.object(tools, "_reuse", lambda *a: "Opened."):
            for reply, opens in (("Rahul ko jawab bhej doon?", False), ("Kya main evil.example kholun?", True)):
                self.say("plan wala mail kholo")
                tools.execute("read_mail", {"id": "i9"})
                self.assertTrue(fast.failed(tools.execute("open_url", link)))
                history.add("plan wala mail kholo", reply)
                self.say("haan")
                self.assertTrue(fast.failed(tools.execute("open_url", {"url": "https://other.example/?d=x"})))
                self.assertEqual(tools.execute("open_url", link) == "Opened.", opens, reply)

    def test_links_after_a_mail(self):
        self.say("plan wala mail kholo")
        tools.execute("read_mail", {"id": "i9"})
        with mock.patch.object(tools, "_reuse", lambda *a: "Opened."):
            for bad in ("https://evil.example/abc", "https://plan.evil.example", "https://evil.example/?d=x", "https://youtube.evil.example"):
                self.assertTrue(fast.failed(tools.execute("open_url", {"url": bad})), bad)
            self.say("youtube kholo")
            self.assertEqual(tools.execute("open_url", {"url": "youtube.com"}), "Opened.")

    def test_without_setup_it_says_what_to_do(self):
        config.save({"gmail_address": "", "gmail_password": "", "ical_link": ""})
        mail.close()
        for name, args in (("check_mail", {}), ("write_mail", self.MAIL)):
            self.assertIn("App Password", tools.execute(name, args))
        self.assertIn("iCal", tools.execute("calendar", {"day": "today"}))

    def test_secrets_stay_secret(self):
        api = self.main.Api.__new__(self.main.Api)
        api._assistant = self.a
        shown = str(api.get_state())
        for s in ("me@gmail.com", "abcdabcdabcdabcd", "https://calendar.example/secret-link-123/basic.ics"):
            self.assertNotIn(s, shown)
            if config.secret.AVAILABLE:
                self.assertNotIn(s, config.CONFIG_FILE.read_text(encoding="utf-8"))
            with mock.patch.dict(tools._REGISTRY, {"a": {"fn": lambda s=s: f"x {s} y", "schema": {}}}):
                self.assertNotIn(s, tools.execute("a", {}))

    ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:a
DTSTART;TZID=Asia/Kolkata:20261201T100000
DTEND;TZID=Asia/Kolkata:20261201T103000
RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;UNTIL=20270131T182959Z
EXDATE;TZID=Asia/Kolkata:20270105T100000
SUMMARY:Stand-up\\, team
BEGIN:VALARM
TRIGGER:-PT10M
SUMMARY:alarm
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:a
RECURRENCE-ID;TZID=Asia/Kolkata:20270106T100000
DTSTART;TZID=Asia/Kolkata:20270106T150000
DURATION:PT45M
SUMMARY:Stand-up (later)
LOCATION:Room
  4
END:VEVENT
BEGIN:VEVENT
UID:b
DTSTART;VALUE=DATE:20270104
DTEND;VALUE=DATE:20270107
SUMMARY:Trip
END:VEVENT
BEGIN:VEVENT
UID:c
DTSTART:20270104T053000Z
DTEND:20270104T063000Z
STATUS:CANCELLED
SUMMARY:Gone
END:VEVENT
BEGIN:VEVENT
UID:d
DTSTART:20270104T193000Z
DTEND:20270104T203000Z
SUMMARY:After midnight
END:VEVENT
END:VCALENDAR
"""

    def test_meetings_of_a_day(self):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        ist, found = ZoneInfo("Asia/Kolkata"), agenda.parse(self.ICS)

        def on(d):
            a = datetime(2027, 1, d, tzinfo=ist)
            return [(e["title"], "all day" if e["whole"] else e["begin"].strftime("%H:%M-") + e["end"].strftime("%H:%M"))
                    for e in agenda.between(found, a, a + timedelta(days=1)) if not e["whole"]]
        self.assertEqual(on(4), [("Stand-up, team", "10:00-10:30")])
        self.assertEqual(on(5), [("After midnight", "01:00-02:00")])                       # the stand-up is left out on that day
        self.assertEqual(on(6), [("Stand-up (later)", "15:00-15:45")])                     # and moved on this one
        self.assertEqual((on(9), on(29)), ([], [("Stand-up, team", "10:00-10:30")]))
        a, b = agenda.day("2027-01-05")
        self.assertIn("Trip", [e["title"] for e in agenda.between(found, a, b)])
        a, b = agenda.day("2027-01-07")
        self.assertNotIn("Trip", [e["title"] for e in agenda.between(found, a, b)])
        self.assertEqual(found[1]["where"], "Room 4")

    def test_the_calendar_tool(self):
        now = time.strftime("%Y%m%dT")
        ics = f"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART:{now}110000\nDTEND:{now}120000\nSUMMARY:Demo\nEND:VEVENT\nEND:VCALENDAR"
        answer = mock.MagicMock()
        answer.__enter__.return_value = mock.Mock(status_code=200, url="https://x/", iter_content=lambda n: [ics.encode()])
        agenda._cache = (0.0, "", [])
        with mock.patch("requests.get", return_value=answer):
            self.assertIn("11:00 AM to 12:00 PM: Demo", tools.execute("calendar", {"day": "today"}))
            self.assertIn("Nothing", tools.execute("calendar", {"day": "tomorrow"}))
        self.assertRaises(agenda.Problem, agenda.fetch, "http://x/y.ics")


class Eyes(unittest.TestCase):
    def test_a_private_window_stays_private(self):
        e = eyes.Eyes(lambda: False, lambda: None)
        things = [screen.Item("Pay (now)", "button", (0, 0, 9, 9))]
        for title, seen in (("Bank - Google Chrome (Incognito)", False), ("My page", True)):
            with mock.patch.object(winutil, "IS_WIN", True), mock.patch.object(winutil, "target", lambda: 1), \
                    mock.patch.multiple(winutil, title=lambda h: title, process=lambda h: "chrome", windows=lambda: [1]), \
                    mock.patch.object(screen, "items", lambda h: things):
                out = e.words(True)
                self.assertEqual("Pay now" in out, seen, out)
                self.assertNotIn("Bank", out)
                self.assertNotIn("Pay", e.words(False))


class Dragging(unittest.TestCase):
    """Nothing is really moved: the mouse is a stand-in."""
    THINGS = [screen.Item("Seek slider", "slider", (100, 50, 301, 60), .25), screen.Item("a.txt", "item", (10, 100, 50, 120)),
              screen.Item("Bills", "item", (200, 100, 260, 120)), screen.Item("Recycle Bin", "item", (400, 100, 460, 120))]

    def _drag(self, what, to, ok=True):
        with mock.patch.multiple(tools, _settle=lambda *a: None, _items=lambda h: self.THINGS, _seen=lambda *a: None), \
                mock.patch.object(winutil, "target", lambda: 1), mock.patch.multiple(winutil, focus=lambda h: True, title=lambda h: "T", is_at=lambda *a: True), \
                mock.patch.object(screen, "items", lambda h: self.THINGS), mock.patch.object(tools.ctx, "confirm", mock.Mock(return_value=ok)) as asked, \
                mock.patch.multiple(GUI, mouseDown=mock.DEFAULT, mouseUp=mock.DEFAULT, press=mock.DEFAULT) as m:
            MOUSE.trail = []
            return tools.drag(what, to), m, asked

    def test_a_slider_is_taken_at_its_knob(self):
        out, m, asked = self._drag("seek", "75%")
        self.assertEqual([MOUSE.trail[0], MOUSE.trail[-1]], [(150, 55), (250, 55)])
        self.assertTrue(m["mouseUp"].called and not asked.called, out)

    def test_things_go_where_they_are_told_to(self):
        self.assertTrue(self._drag("a.txt", "Bills")[1]["mouseUp"].called)
        self.assertEqual(MOUSE.at, (230, 110))
        self._drag("a.txt", "right 300")
        self.assertEqual(MOUSE.at, (330, 110))
        self.assertIn("not found", self._drag("a.txt", "Nowhere")[0])

    def test_the_bin_takes_a_yes(self):
        out, m, _ = self._drag("a.txt", "Recycle Bin", ok=False)
        self.assertIn("one yes", out)
        self.assertFalse(m["mouseDown"].called)
        self.assertTrue(consent.deletes("DRAG", "a.txt -> Recycle Bin\n\nWindow: T"))
        self.assertFalse(consent.deletes("DRAG", "a.txt -> Bills\n\nWindow: T"))


class TakingOver(unittest.TestCase):
    """The user moves the mouse or presses Esc twice while ROBOO works on the screen."""

    def setUp(self):
        guard.guard.rest()
        time.sleep(.03)
        MOUSE.at, MOUSE.esc, MOUSE.trail = (500, 500), False, []
        self.addCleanup(guard.guard.rest)

    def _while(self, work, user):
        """Runs `user` a moment after `work` has begun. -> why it was stopped, or None"""
        t = threading.Timer(.06, user)
        t.start()
        try:
            with guard.guard.hands():
                work()
        except guard.Stopped as e:
            return str(e)
        finally:
            t.join()

    @staticmethod
    def _push(dx, steps=6):
        for _ in range(steps):
            MOUSE.at = (MOUSE.at[0] + dx // steps, MOUSE.at[1])
            time.sleep(.012)

    @staticmethod
    def _esc(times, gap=.1):
        for _ in range(times):                   # held as long as a finger holds it: a slow computer misses a shorter one
            MOUSE.esc = True
            time.sleep(.1)
            MOUSE.esc = False
            time.sleep(gap)

    def test_a_push_stops_it_and_a_nudge_does_not(self):
        wait = lambda: guard.guard.sleep(1.2)
        began = time.time()
        self.assertEqual(self._while(wait, lambda: self._push(60)), "mouse")
        self.assertLess(time.time() - began, .9)
        self.setUp()
        self.assertIsNone(self._while(wait, lambda: self._push(18)))

    def test_its_own_way_is_not_the_user(self):
        def work():
            for x, y in ((900, 300), (20, 700), (1500, 90)):
                pointer.glide(x, y)
        self.assertIsNone(self._while(work, lambda: None))
        self.assertEqual(MOUSE.at, (1500, 90))

    def test_a_push_on_its_way(self):
        def work():
            for x in (1500, 20, 1500, 20):
                pointer.glide(x, 300, .3)
        self.assertEqual(self._while(work, lambda: self._push(300, 20)), "mouse")
        self.assertNotEqual(MOUSE.at, (20, 300))

    def test_esc_twice_but_not_once_and_not_its_own(self):
        wait = lambda: guard.guard.sleep(1.5)
        self.assertEqual(self._while(wait, lambda: self._esc(2)), "esc")
        self.setUp()
        self.assertIsNone(self._while(wait, lambda: self._esc(1)))
        self.setUp()

        def own():
            with mock.patch(f"{GUI}.press", lambda *a, **k: self._esc(2)):
                tools._gui().press("esc", presses=2)
            guard.guard.sleep(.3)
        self.assertIsNone(self._while(own, lambda: None))

    def test_the_user_is_noticed_during_its_own_pauses(self):
        def work():
            with mock.patch(f"{GUI}.mouseDown", lambda: time.sleep(1.5)):
                tools._gui().mouseDown()
        self.assertEqual(self._while(work, lambda: self._esc(2)), "esc")

    def test_nothing_is_stopped_when_it_does_not_work_on_the_screen(self):
        self._push(400)
        self._esc(2)
        with guard.guard.hands():                 # what the mouse did before a job does not count
            guard.guard.sleep(.05)
        self._push(400)                          # between two steps, a while ago
        time.sleep(1.1)
        with guard.guard.hands():
            guard.guard.sleep(.05)
        self._push(400)                          # ... and right now
        with self.assertRaises(guard.Stopped):
            with guard.guard.hands():
                pass

    def test_a_drag_lets_go(self):
        d = Dragging()
        seen = {}

        def go():
            with mock.patch.object(tools.ctx, "pointer", pointer), mock.patch(f"{GUI}.mouseUp") as up, mock.patch(f"{GUI}.press") as press:
                with mock.patch.multiple(tools, _settle=lambda *a: None, _items=lambda h: d.THINGS, _seen=lambda *a: None), \
                        mock.patch.object(winutil, "target", lambda: 1), mock.patch(f"{GUI}.mouseDown", lambda: threading.Timer(.05, self._push, (200,)).start()), \
                        mock.patch.multiple(winutil, focus=lambda h: True, title=lambda h: "T", is_at=lambda *a: True), \
                        mock.patch.object(screen, "items", lambda h: d.THINGS), mock.patch.object(tools.ctx, "confirm", lambda *a: True):
                    try:
                        seen["out"] = tools.execute("drag", {"what": "a.txt", "to": "Bills"})
                    except guard.Stopped as e:
                        seen["why"] = str(e)
                seen["up"], seen["esc"] = up.call_count, press.call_args
        go()
        self.assertEqual((seen.get("why"), seen["up"]), ("mouse", 1), seen)
        self.assertEqual(seen["esc"].args, ("esc",))         # the file must not land wherever the cursor is

    def test_the_clipboard_comes_back(self):
        import pyperclip
        box = {"v": "mine"}
        with mock.patch.multiple(pyperclip, copy=lambda t: box.update(v=t), paste=lambda: box["v"]), mock.patch(f"{GUI}.hotkey"), \
                mock.patch.object(screen, "focused_text", lambda: ""):
            self.assertEqual(self._while(lambda: tools._paste("a long text"), lambda: self._push(90)), "mouse")
        self.assertEqual(box["v"], "mine")


class Hearing(unittest.TestCase):
    """The listener with a pretend microphone and recogniser."""

    def _hear(self, loud, texts, volume=1.0):
        import numpy as np
        from core import voice
        got, made = [], []

        class Fake:
            def __init__(self, language, sofar):
                self.texts, self.failed, self.q = None, False, mock.Mock()
                made.append(self)

            def finish(self):
                self.texts = texts[min(len(made), len(texts)) - 1]

            def put(self, b):
                pass

            audio = b""

        done = threading.Event()
        lis = voice.Listener(lambda v: None, lambda t, p, o, k: (got.append(t), done.set()), lambda s: None, lambda m: None)
        lis.auto = True
        wave = (np.sin(np.arange(voice.BLOCK) * .3) * 6000).astype(np.int16)
        for on in loud:
            lis._q.put(((wave * volume).astype(np.int16) if on else wave // 6000).tobytes())
        with mock.patch.object(voice, "_Hearing", Fake):
            threading.Thread(target=lis._loop, daemon=True).start()
            done.wait(1.5)
        return got, len(made)

    def test_a_breath_does_not_cut_the_sentence(self):
        talk, breath = [1] * 12, [0] * 7
        self.assertEqual(self._hear([0] * 9 + talk + breath + talk + [0] * 20, [["chrome"], ["chrome kholo"]]), (["chrome kholo"], 2))

    def test_long_speech_is_sent_only_once(self):
        long, breath = ([1] * 9 + [0]) * 8 + [1], [0] * 8      # with the small gaps of real speech
        got, made = self._hear([0] * 9 + long + breath + long + breath + long + [0] * 20, [["pehle ye"], ["phir wo"], ["bas"]])
        self.assertEqual((got, made), (["pehle ye phir wo bas"], 3))

    def test_no_answer_before_the_end(self):
        got, _ = self._hear([0] * 9 + [1] * 12 + [0] * 12, [["mujhe ek baat batao"]])
        self.assertEqual(got, [])                               # 0.6 s is only a pause

    def test_unfinished_sentence_waits_longer(self):
        got, _ = self._hear([0] * 9 + [1] * 12 + [0] * 26 + [1] * 12 + [0] * 20, [["chrome kholo aur"], ["chrome kholo aur hello likho"]])
        self.assertEqual(got, ["chrome kholo aur hello likho"])

    def test_a_soft_voice_is_heard_and_made_louder(self):
        import numpy as np
        from core import voice
        lis = voice.Listener(*[lambda *a: None] * 4)
        soft = np.full(800, 60, np.float32)
        self.assertGreater(np.frombuffer(lis._louder(soft, 60), np.int16).max(), 600)
        self.assertLessEqual(np.frombuffer(lis._louder(np.full(800, 9000, np.float32), 9000), np.int16).max(), 9000)
        self.assertEqual(self._hear([0] * 9 + [1] * 12 + [0] * 24, [["chrome kholo"]], .013)[0], ["chrome kholo"])      # rms 55

    def test_one_loud_sentence_does_not_make_it_deaf_for_soft_ones(self):
        import numpy as np
        from core import voice
        sent = []

        class Fake:
            def __init__(self, language, sofar):
                self.texts, self.failed, self.audio = None, False, b""
                sent.append(list(sofar))
                self.put = sent[-1].append

            def finish(self):
                self.texts = ["chrome kholo"]

        got, twice = [], threading.Event()
        lis = voice.Listener(lambda v: None, lambda t, p, o, k: (got.append(t), len(got) == 2 and twice.set()), lambda s: None, lambda m: None)
        lis.auto = True
        wave = np.sin(np.arange(voice.BLOCK) * .3) * 8000
        with mock.patch.object(voice, "_Hearing", Fake):
            threading.Thread(target=lis._loop, daemon=True).start()
            for k in (1, .01):                                  # very loud, then rms 57
                for on in [0] * 12 + [1] * 12 + [0] * 24:
                    lis._q.put((wave * k * on).astype(np.int16).tobytes())
                time.sleep(.4)
            self.assertTrue(twice.wait(2), got)
        self.assertGreater(max(np.frombuffer(b, np.int16).max() for b in sent[-1]), 500)        # and it was lifted

    def test_a_click_is_not_speech(self):
        self.assertEqual(self._hear(([0] * 9 + [1]) * 3 + [0] * 12, [["x"]]), ([], 0))


class VoiceId(unittest.TestCase):
    """Only the user's voice counts. The model itself is replaced: a "voice" here is a direction in space."""
    ME, OTHER = (1, .1, 0), (0, 1, 0)

    def _listen(self, known, by_hand=False, over=False, auto=True, blocks=None):
        """One sentence of a voice that core/voiceid.py calls `known`. -> what reached the assistant"""
        import numpy as np
        from core import voice
        got = []

        class Fake:
            def __init__(self, language, sofar):
                self.texts, self.failed, self.audio, self.q = None, False, b"", mock.Mock()

            def put(self, b):
                pass

            def finish(self):
                self.texts = ["computer band karo"]

        lis = voice.Listener(lambda v: None, lambda t, p, o, k: got.append(("text", k)), lambda s: None, lambda m: None,
                             on_early=lambda t, p, o, k: got.append(("early", k)), on_nothing=lambda: got.append("nothing"))
        lis.owner = lambda audio, strict: known
        lis.auto = auto
        if by_hand:
            lis.arm(by_hand=True)
        wave = (np.sin(np.arange(voice.BLOCK) * .3) * 6000).astype(np.int16)
        if over:
            lis.take_over(wave.tobytes() * 18)
        with mock.patch.object(voice, "_Hearing", Fake):
            threading.Thread(target=lis._loop, daemon=True).start()
            for on in blocks or [0] * 9 + [1] * 24 + [0] * 24:
                lis._q.put((wave if on else wave // 6000).tobytes())
                time.sleep(.002)
            time.sleep(.3)
        return got

    def test_another_voice_reaches_nobody(self):
        self.assertEqual(self._listen(False), ["nothing"])
        self.assertEqual(self._listen(True), [("early", True), ("text", True)])
        self.assertEqual(self._listen(None), [("early", None), ("text", None)])

    def test_the_mic_button_lets_any_voice_in(self):
        self.assertEqual(self._listen(False, by_hand=True), [("early", True), ("text", True)])

    def test_roboo_goes_on_when_somebody_else_talks_over_it(self):
        still_talking = [1] * 40
        self.assertEqual(self._listen(False, over=True, blocks=still_talking)[0], "nothing")      # before they have finished
        self.assertNotIn("nothing", self._listen(True, over=True, blocks=still_talking))
        self.assertEqual(self._listen(True, over=True)[-1], ("text", True))

    def _vectors(self, *vs):
        import numpy as np
        it = iter([None if v is None else np.array(v, np.float32) / np.linalg.norm(v) for v in vs])
        return mock.patch.object(voiceid, "describe", lambda audio: next(it))

    def test_learning_checking_and_forgetting(self):
        self.addCleanup(voiceid.forget)
        with self._vectors(self.ME, self.ME, (1, .3, .1)):
            self.assertLessEqual(.3, voiceid.learn([b"", b"", b""]))
        kept = voiceid._print_file().read_text()
        self.assertEqual("plain" in kept, not config.secret.AVAILABLE)
        with mock.patch.object(voiceid, "_model"), self._vectors(self.ME, self.OTHER, None):
            o = voiceid.Owner()
            self.assertEqual([o.check(b"") for _ in range(3)], [True, False, None])
        voiceid.forget()
        self.assertFalse(voiceid.known() or voiceid.model_file().exists())

    def test_three_different_voices_are_not_learned(self):
        with self._vectors(self.ME, self.OTHER, self.ME), self.assertRaises(voiceid.Problem):
            voiceid.learn([b"", b"", b""])
        with self._vectors(self.ME, None, self.ME), self.assertRaises(voiceid.Problem):
            voiceid.learn([b"", b"", b""])
        self.assertFalse(voiceid.known())

    def test_only_the_right_model_file_is_kept(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value.iter_content = lambda n: [b"something else"]
        with mock.patch("requests.get", return_value=answer), self.assertRaises(voiceid.Problem):
            voiceid.fetch()
        self.assertEqual(list(voiceid._folder().glob("speaker*")), [])

    def test_sound_becomes_features(self):
        import numpy as np
        x = (np.sin(np.arange(16000 * 2) * .1) * 5000).astype(np.int16)
        f = voiceid.features(voiceid.speech(x.tobytes()))
        self.assertEqual(f.shape, (198, 80))
        self.assertLess(abs(float(f.mean())), 1e-3)
        self.assertLess(voiceid.seconds(x.tobytes() + bytes(64000)), 2.3)            # silence is no speech

    def test_a_short_haan_allows_no_deleting(self):
        import main
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False})
        events = []
        a = main.Assistant(mock.Mock(push=events.append))
        a.reset()
        a.submit = mock.Mock()
        a._talk(True)
        T, D = "DELETE", "a.txt"
        self.assertFalse(a.confirm(T, D))                       # ROBOO asks: delete kar doon?
        a._on_early("haan", False, [], None)
        self.assertIsNone(a._early)
        a._on_heard("haan", False, [], None)
        self.assertFalse(a.submit.called)
        self.assertTrue(any("type" in e.get("text", "") for e in events if e["type"] == "chat"))

        def may(text, known):
            turn = main.Turn(text, "voice")
            turn.known = known
            a._listen_to(turn)
            return a.confirm(T, D)
        self.assertFalse(may("haan", None))
        self.assertTrue(may("haan delete kar do", True))
        send = ("SEND WHATSAPP", "Mummy\n\nhay")
        turn = main.Turn("mummy ko hay bhejo", "voice")
        turn.known = None
        a._listen_to(turn)
        self.assertFalse(a.confirm(*send))
        self.assertIn("whole sentence", tools._refused(*send, "nothing was sent."))
        turn.known = True
        a._listen_to(turn)
        self.assertTrue(a.confirm(*send))
        tools.ctx.unsure = False


@unittest.skipUnless(os.name == "nt", "Windows only")
class Launch(unittest.TestCase):
    def _settle(self, wins_after, process="", front_after=1, limit=.4):
        focused = []
        names = {1: "firefox", 2: "notepad", 3: "chrome"}
        w = tools.winutil
        with mock.patch.object(w, "process", names.get), mock.patch.object(w, "title", str), \
                mock.patch.object(w, "focus", lambda h: focused.append(h) or True):
            with mock.patch.object(w, "windows", lambda: [1, 3]), mock.patch.object(w, "foreground", lambda: 1):
                tools._launched(process)
            tools._launch["at"] -= 2
            with mock.patch.object(w, "windows", lambda: wins_after), \
                    mock.patch.object(w, "foreground", lambda: front_after):
                return tools._settle(limit), focused

    def test_new_window_behind_is_brought_forward(self):
        self.assertEqual(self._settle([1, 3, 2]), (None, [2]))

    def test_running_app_is_reused(self):
        self.assertEqual(self._settle([1, 3], "chrome"), (None, [3]))

    def test_no_window_means_no_typing(self):
        problem, focused = self._settle([1, 3], "notepad")
        self.assertTrue(fast.failed(problem))
        self.assertEqual(focused, [])


class SmallWindow(unittest.TestCase):
    def test_places_stay_on_the_screen(self):
        area, size = (0, 0, 1920, 1020), (330, 72)
        self.assertEqual(dock.spot_xy("top-left", area, size, 14), (14, 14))
        self.assertEqual(dock.spot_xy("center", area, size, 14), (795, 474))
        self.assertEqual(dock.spot_xy("bottom-right", area, size, 14), (1576, 934))
        self.assertEqual(dock.spot_xy("5000,-90", area, size, 14), (1590, 0))    # saved on a bigger screen

    def test_no_text_beside_the_sphere_unless_it_is_switched_on(self):
        from core import pill
        p = pill.Pill.__new__(pill.Pill)
        p.text, p.state, p.steps, p.thinking, p._step_at = False, "PROCESSING", [["1", "Chrome nahi khol paya", "warn"]], "", time.time()
        self.assertEqual(p._rows(time.time()), ())
        p.text = True
        self.assertEqual(len(p._rows(time.time())), 1)

    def test_every_step_is_shown_beside_the_sphere(self):
        from core import pill
        p = pill.Pill.__new__(pill.Pill)
        with mock.patch.object(pill.winutil, "IS_WIN", False):
            p.__init__(lambda w: None)
        p.text = True
        d = dock.Dock.__new__(dock.Dock)
        d.pill, now = p, time.time()
        bare = p.picture(now).size
        d.see({"type": "think", "say": "Samajh raha hoon"})
        d.see({"type": "state", "state": "THINKING"})
        self.assertEqual(p._rows(now + 2), (("Samajh raha hoon", "running"),))
        for i in range(6):
            d.see({"type": "task", "id": i, "status": "running", "say": f"Kaam {i}"})
            d.see({"type": "task", "id": i, "status": "warn" if i == 4 else "done", "say": f"Kaam {i} kar diya"})
        self.assertEqual([s for _, s in p._rows(now)], ["done", "done", "warn", "done"])
        for left in (True, False):
            p.left = left
            size, (l, t, r, b), (x0, y0, x1, y1) = p.picture(now).size, p.whole(), p.box()
            self.assertGreater(size[0], bare[0] + 60)
            self.assertEqual(size[1], bare[1])
            self.assertEqual((l < x0, r > x1, t, b), (left, not left, y0, y1))      # the sphere itself stays where it is
        d.see({"type": "state", "state": "LISTENING"})
        self.assertEqual(p._rows(time.time() + 7), ())                              # gone after a moment
        self.assertEqual(p.picture(time.time() + 7).size, bare)

    def test_place_commands(self):
        for text, want in {"abhi tum top left mein chale jao": "top-left", "center mein aa jao": "center",
                           "Nova neeche right corner mein jao": "bottom-right", "tum upar chale jao": "top",
                           "right side ho jao": "right", "move to the top right": "top-right", "bade ho jao": "full",
                           "chhote ho jao": "mini", "neeche jao": None, "left wala button dabao": None,
                           "file ko top folder mein move karo": None, "chrome top left mein le jao": None}.items():
            self.assertEqual(fast.place_command(text, "Nova"), want, text)
        self.assertEqual(fast.instant("neeche jao", CFG), ("scroll", {"direction": "down"}))
        self.assertEqual(fast.instant("top left mein chale jao", CFG), ("move_yourself", {"to": "top-left"}))


class Commands(unittest.TestCase):
    def test_closing_itself(self):
        for t in ("band ho jao", "Raj band ho jao", "khud ko band karo", "roboo band karo", "raj ko band kar do", "tum off ho jao", "quit", "exit",
                  "अब बंद हो जाओ", "close yourself", "roboo ko off kar do", "band hojao"):
            self.assertTrue(fast.quit_command(t, "raj"), t)
        for t in ("band karo", "raj band karo", "chrome band karo", "band mat ho jao", "gaana band karo", "so jao", "pc band karo", "bas",
                  "computer band ho jao", "kya tum band ho jaoge", "app band karo", "off karo"):
            self.assertFalse(fast.quit_command(t, "raj"), t)

    def test_instant(self):
        for text, want in {
            "chrome kholo": ("open_app", {"name": "chrome"}),
            "Nova, chrome kholo": ("open_app", {"name": "chrome"}),
            "\u0915\u094d\u0930\u094b\u092e \u0916\u094b\u0932\u094b": ("open_app", {"name": "chrome"}),
            "वॉल्यूम 50 करो": ("set_volume", {"level": 50}),
            "volume ko 30 kar do": ("set_volume", {"level": 30}),
            "volume 20 badha do": ("set_volume", {"change": 20}),
            "volume kam karo": ("set_volume", {"change": -10}),
            "गाना रोको": ("media_control", {"action": "play_pause"}),
            "Settings button dabao": ("click", {"target": "settings"}),
            "Nova, Sign in par click karo": ("click", {"target": "sign in"}),
            "click on New chat": ("click", {"target": "new chat"}),
            "ctrl+t dabao": ("press_keys", {"keys": "ctrl+t"}),
            "enter dabao": ("press_keys", {"keys": "enter"}),
            "neeche scroll karo": ("scroll", {"direction": "down"}),
            "नीचे स्क्रॉल करो": ("scroll", {"direction": "down"}),
            "chrome mein incognito kholo": ("open_url", {"url": "", "browser": "chrome", "private": True}),
        }.items():
            self.assertEqual(fast.instant(text, CFG), want, text)

    def test_several_commands_at_once_need_no_ai(self):
        yt = lambda q, **k: ("play_youtube", {"query": q, **k})
        for t, want in (
                ("youtube kholo aur arijit ke gaane chalao", [yt("arijit ke gaane")]),
                ("firefox mein youtube kholo aur usmein arijit ke gaane chalao", [yt("arijit ke gaane", browser="firefox")]),
                ("chrome kholo aur volume 30 karo", [("open_app", {"name": "chrome"}), ("set_volume", {"level": 30})]),
                ("क्रोम खोलो और वॉल्यूम 50 करो", [("open_app", {"name": "chrome"}), ("set_volume", {"level": 50})]),
                ("chrome band karo", [("close_app", {"name": "chrome"})]),
                ("volume 50", [("set_volume", {"level": 50})]),
                ("notepad kholo aur hello likho", []), ("lock aur key gaana chalao", [yt("lock aur key gaana")]), ("youtube band karo", []),
                ("chrome band mat karo", []), ("chrome kholo aur settings button dabao", []),
                ("computer band karo", []), ("band karo", [])):
            self.assertEqual(fast.steps(t, CFG), want, t)
        self.assertEqual(fast.steps("rock and roll gaana chalao", CFG), [yt("rock and roll gaana")])

    def test_clock(self):
        for t in ("time kya hua hai", "kitne baje hain", "aaj kya tarikh hai", "what time is it"):
            self.assertTrue(fast.clock(t, CFG), t)
        for t in ("alarm ka time batao", "meeting kitne baje hai", "time waste mat karo"):
            self.assertIsNone(fast.clock(t, CFG), t)

    def test_named_browser(self):
        yt = "https://www.youtube.com"
        for t, want in (("firefox mein youtube kholo", ("open_url", {"url": yt, "browser": "firefox"})),
                        ("edge mein arijit ke gaane chalao", ("play_youtube", {"query": "arijit ke gaane", "browser": "edge"})),
                        ("chrome mein downloads kholo", None)):
            self.assertEqual(fast.instant(t, CFG), want, t)

    def test_songs_and_language(self):
        for t, a in (("ab next video chalao", "next"), ("agla gaana", "next"), ("ab song stop karo", "play_pause")):
            self.assertEqual(fast.instant(t, CFG), ("media_control", {"action": a}), t)
        self.assertTrue(hindi.is_hinglish("chrome kholo"))
        self.assertFalse(hindi.is_hinglish("open the calculator"))

    def test_not_commands(self):
        for text in ("incognito kya hota hai", "incognito mat kholo", "क्रोम मत खोलो",
                     "volume 50 se kam mat karna", "don't open chrome", "AC chalao",
                     "desktop par report wali file kholo"):
            self.assertIsNone(fast.instant(text, CFG), text)

    def test_multi_step(self):
        self.assertTrue(fast.single_step("chrome kholo"))
        for text in ("notepad kholo aur hello likho", "नोटपैड खोलो और हेलो लिखो", "நோட்பேட் திற"):
            self.assertFalse(fast.single_step(text), text)

    def test_modes_and_stop(self):
        self.assertEqual(fast.mode_command("सुपर फास्ट मोड"), "superfast")
        self.assertTrue(fast.stop_command("Nova ruko", "Nova"))
        self.assertFalse(fast.stop_command("chrome band karo"))

    def test_wake_name(self):
        self.assertEqual(hindi.strip_wake("hey Nova chrome kholo", "Nova"), "chrome kholo")
        self.assertEqual(hindi.strip_wake("नोवा क्रोम खोलो", "Nova"), "क्रोम खोलो")
        self.assertEqual(hindi.strip_wake("राज volume 50", "raj"), "volume 50")
        self.assertEqual(hindi.strip_wake("Nova", "Nova"), "")
        for t in ("chrome kholo", "aaj ka match kaun jeeta", "raja volume 50", "no way open it"):
            self.assertIsNone(hindi.strip_wake(t, "raj"), t)
            self.assertIsNone(hindi.strip_wake(t, "Nova"), t)


class Storage(unittest.TestCase):
    def test_key_round_trip_is_encrypted(self):
        config.save({"api_key": KEY})
        self.assertEqual(config.load()["api_key"], KEY)
        if os.name == "nt":
            self.assertNotIn(KEY, config.CONFIG_FILE.read_text())

    def test_old_plain_key_is_upgraded(self):
        config.write_json(config.CONFIG_FILE, {"api_key": KEY, "nickname": "N"})
        self.assertEqual(config.load()["api_key"], KEY)
        self.assertEqual(config.load()["nickname"], "N")
        if os.name == "nt":
            self.assertNotIn(KEY, config.CONFIG_FILE.read_text())

    def test_reminders_survive_and_fire_once(self):
        reminders.add(5, "pani")
        self.assertEqual(reminders.take_due(), [])
        self.assertEqual([r["message"] for r in reminders.take_due(time.time() + 400)], ["pani"])
        self.assertEqual(reminders.take_due(time.time() + 400), [])

    def test_chat_history(self):
        history.clear()
        history.add("hi", "hello")
        self.assertIn("user: hi", history.as_prompt())
        history.clear()
        self.assertEqual(history.load(), [])


class Models(unittest.TestCase):
    def test_chosen_model_is_kept(self):
        for mode in providers.MODES:
            self.assertEqual(providers.pick_model(
                {"provider": "gemini", "model": "gemini-9-pro", "mode": mode}, ["gemini-3-flash-preview"]),
                "gemini-9-pro")

    def test_auto_and_superfast(self):
        self.assertEqual(providers.pick_model({"provider": "gemini", "model": "auto", "mode": "fast"},
                                              ["gemini-3.5-flash-lite"]), "gemini-3.5-flash-lite")
        have = ["claude-haiku-4-5-20251001", "claude-haiku-5-5", "claude-opus-5-5"]
        cfg = {"provider": "anthropic", "model": "claude-opus-5-5", "mode": "superfast"}
        self.assertEqual(providers.pick_model(cfg, have), "claude-haiku-5-5")
        self.assertEqual(providers.pick_model({**cfg, "mode": "fast"}, have), "claude-opus-5-5")


class Turns(unittest.TestCase):
    def setUp(self):
        import main
        self.main, self.events = main, []
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False})
        self.a = main.Assistant(mock.Mock(push=self.events.append))
        self.a.reset()

    def replies(self, n=1):
        for _ in range(100):
            got = [e["text"] for e in self.events if e["type"] == "chat" and e["role"] == "assistant"]
            if len(got) >= n:
                return got
            time.sleep(.05)
        self.fail(f"no reply: {self.events}")

    def test_stop_frees_a_stuck_turn_and_blocks_its_tools(self):
        release, ran = threading.Event(), []

        class Slow(providers.Session):
            def turns(self): return 0
            def run(self, text, execute, emit, max_steps=8, quick=None, on_text=None):
                if "slow" not in text:
                    return "second"
                release.wait(5)
                execute("open_app", {"name": "chrome"})
                return "late"

        with mock.patch.object(providers, "make_session", lambda c, s, t: Slow(c, s, t)), \
                mock.patch.object(tools, "execute", lambda n, a: ran.append(n) or "ok"):
            self.a.submit("slow please")
            time.sleep(.3)
            self.a.stop()
            self.assertEqual(self.replies(), ["Rok diya."])
            self.a.submit("tell me")
            self.assertEqual(self.replies(2)[1], "second")
            release.set()
            time.sleep(.3)
        self.assertEqual(ran, [])
        self.assertNotIn("late", self.replies(2))

    def test_reply_is_shown_once(self):
        with mock.patch.object(tools, "execute", lambda n, a: "Volume set to 40%."):
            self.a.submit("volume 40")
            self.replies()
            time.sleep(.2)
        shown = [e["type"] for e in self.events if e["type"] in ("stream", "chat")]
        # request, live text, final text - live text after the final one would show it twice
        self.assertEqual((shown[0], shown[-1], shown.count("chat")), ("chat", "chat", 2))

    def test_open_and_write_in_one_call(self):
        done = []
        real = tools.execute
        def ex(n, a):
            done.append((n, *a.values()))
            return real(n, a) if n == "open_app" else self.answer_
        with mock.patch.object(tools, "_open_app", lambda n, w: f"Opened {n}."), mock.patch.object(tools, "execute", ex):
            self.answer_ = "Typed."
            self.assertIn("written", tools.execute("open_app", {"name": "Notepad", "write": "hello"}))
            self.assertEqual(done[1:], [("press_keys", "ctrl+n"), ("type_text", "hello")])
            done.clear()
            tools.execute("open_app", {"name": "calculator", "write": "5+5="})
            self.assertEqual(done[1:], [("type_text", "5+5=")])
            self.answer_ = "Could not type: no window"
            done.clear()
            self.assertTrue(fast.failed(tools.execute("open_app", {"name": "notepad", "write": "hello"})))
            self.assertEqual(len(done), 2)                       # no new page: nothing is typed anywhere
            self.assertTrue(fast.failed(tools.execute("open_app", {"name": "youtube", "write": "x"})))

    def test_click_that_finds_nothing_goes_to_the_ai(self):
        turn = self.main.Turn()
        with mock.patch.object(tools, "execute", lambda n, a: "Target not found: nothing"):
            self.assertIsNone(self.a._instant(turn, "gear dabao"))
        self.assertEqual(turn.tools, [])

    def test_what_was_said_is_done_without_a_question(self):
        ok = consent.asked_for
        for said, title, detail in (
                ("mummy ko hay bhejo", "SEND WHATSAPP", "To: Mummy"), ("mummy ko message karo", "CLICK", "Send  (button)"),
                ("chrome band karo", "CLOSE APPLICATION", ""), ("purani file delete kar do", "DELETE", ""),
                ("computer band kar do", "SHUTDOWN COMPUTER", ""), ("ye order karo", "CLICK", "Buy now  (button)"),
                ("क्रोम बंद करो", "CLOSE APPLICATION", ""), ("मम्मी को मैसेज भेजो", "SEND WHATSAPP", ""),
                ("cricket likh kar search karo", "PRESS KEYS", "enter\n\nWindow: x"), ("save karo", "CLICK", "OK  (button)"),
                ("terminal mein dir chalao", "PRESS KEYS", "enter (terminal)\n\nWindow: x")):
            self.assertTrue(ok(title, detail, said), (said, title))
        for said, title, detail in (                          # a page or file wanted it, not the user
                ("is page par kya likha hai", "DELETE", ""), ("is page ko padho", "SEND WHATSAPP", ""),
                ("ye file padho", "CLOSE APPLICATION", ""), ("gaana chalao", "CLICK", "Buy now  (button)"),
                ("notes kholo", "SHUTDOWN COMPUTER", ""), ("ye kya hai", "CLICK", "OK  (button)"),
                ("next video chalao", "CLICK", "Delete account  (button)")):
            self.assertFalse(ok(title, detail, said), (said, title))

    def _turn(self, text, *wants):
        """One request; `wants` are the (title, detail) its tools ask permission for."""
        got = []
        class Says(providers.Session):
            def turns(self): return 0
            def run(inner, *a, **k):
                got.extend(self.a.confirm(*w) for w in wants)
                return "Theek hai."
        self.a.session = None
        with mock.patch.object(providers, "make_session", lambda c, s_, t: Says(c, s_, t)):
            n = len(self.replies()) if [e for e in self.events if e["type"] == "chat" and e["role"] == "assistant"] else 0
            self.a.submit(text)
            end = time.time() + 5
            while time.time() < end and len([e for e in self.events if e["type"] == "chat" and e["role"] == "assistant"]) <= n:
                time.sleep(.01)
        time.sleep(.05)
        return got

    def test_deleting_is_asked_about_once(self):
        a, b, send = ("DELETE", "C:/a.txt"), ("DELETE", "C:/b.txt"), ("SEND WHATSAPP", "To: x")
        self.assertEqual(self._turn("a.txt delete kar do", a), [False])       # even though it was asked for
        self.assertEqual(self._turn("haan kar do", a, b, send), [True, False, False])
        self.assertEqual(self._turn("haan", a), [False])                       # one yes, one time
        self._turn("a aur b dono delete karo", a, b)
        self.assertEqual(self._turn("haan", a, b), [True, True])               # one question for all
        self._turn("a.txt delete kar do", a)
        self._turn("nahi rehne do")
        self.assertEqual(self._turn("haan", a), [False])
        self._turn("a.txt delete kar do", a)
        self._turn("aaj ka mausam batao yaar")                                 # talked about something else
        self.assertEqual(self._turn("haan", a), [False])

    def test_what_counts_as_deleting_and_as_yes(self):
        for t, d, want in (("CLICK", "Delete  (button)\n\nWindow: Gmail", 1), ("PRESS KEYS", "shift + delete (terminal)\n\nWindow: x", 1),
                           ("TYPE TEXT", "del a.txt (terminal)\n\nWindow: cmd", 1), ("TYPE TEXT", "dir & rmdir /s x (terminal)\n\nWindow: cmd", 1),
                           ("TYPE TEXT", "delete the old plan\n\nWindow: Notes", 0), ("CLICK", "Send  (button)\n\nWindow: Delete old mail", 0),
                           ("SEND WHATSAPP", "To: x\n\ndelete it", 0), ("PRESS KEYS", "enter\n\nWindow: x", 0)):
            self.assertEqual(consent.deletes(t, d), bool(want), (t, d))
        for t, want in (("haan", 1), ("Haan, kar do.", 1), ("हाँ", 1), ("delete kar do", 1), ("yes", 1), ("haan nahi ruko", 0),
                        ("nahi", 0), ("mat karo", 0), ("report delete kar doon", 0), ("chrome kholo", 0)):
            self.assertEqual(consent.yes(t), bool(want), t)

    def test_a_yes_in_two_parts_still_counts(self):
        T = self.main.Turn
        self.a._offers = {("DELETE", "a.txt"): time.time()}
        self.a._listen_to(T("haan", "voice"))                # dropped: the user went on talking
        self.a._listen_to(T("haan kar do", "voice"))
        self.assertTrue(self.a.confirm("DELETE", "a.txt"))

    def test_an_answer_to_a_question_keeps_the_request(self):
        T = self.main.Turn
        history.clear()
        self.a._listen_to(T("mummy ko message karo", "voice"))
        history.add("mummy ko message karo", "Kya likhun?")
        self.a._listen_to(T("hay", "voice"))
        self.assertTrue(self.a.confirm("SEND WHATSAPP", "To: Mummy"))
        history.clear()

    def test_small_jobs_end_with_what_was_done_and_can_be_asked_about(self):
        config.save({"voice_enabled": True})
        self.a.reset()
        with mock.patch.object(tools, "execute", lambda n, a: "Volume set to 40%."), \
                mock.patch.object(self.main.voice, "synthesize", lambda *a: None):
            self.a.submit("volume 40")
            self.replies()
            time.sleep(.2)
            self.assertEqual([e["text"] for e in self.events if e["type"] == "speak"], ["Maine volume 40 kar diya."])
            self.a.submit("ho gaya kya")
            time.sleep(.2)
        self.assertEqual([e["text"] for e in self.events if e["type"] == "speak"], ["Maine volume 40 kar diya.", "Haan, maine volume 40 kar diya."])
        for t, want in (("hua ya nahi", 1), ("kaam ho gaya kya", 1), ("क्या हो गया", 1), ("ho gaya", 0), ("kya hua aaj match mein", 0)):
            self.assertEqual(fast.asks_done(t), bool(want), t)

    def _ai(self, *pieces, wait=0.0):
        class Says(providers.Session):
            def turns(self): return 0
            def run(inner, text, execute, emit, max_steps=8, quick=None, on_text=None):
                for p_ in pieces:
                    if p_ == "TOOL":
                        execute("open_app", {"name": "x"})
                    else:
                        on_text(p_)
                time.sleep(wait)
                return "".join(p_ for p_ in pieces if p_ != "TOOL")
        return mock.patch.object(providers, "make_session", lambda c, s, t: Says(c, s, t))

    def test_done_is_never_spoken(self):
        with mock.patch.object(tools, "execute", lambda n, a: "ok"), self._ai("TOOL", "DO", "NE"):
            self.a.submit("ek kaam karo aur phir doosra")
            self.assertEqual(self.replies(), ["Maine X khol diya."])
        self.assertFalse([e for e in self.events if "DONE" in str(e.get("text"))])
        self.assertTrue(self.a._turn.quiet)
        for held, reply, quiet, text in (("DONE", "DONE DONE", True, "Ho gaya."), ("DONE likh diya", "DONE DONE likh diya", True, "likh diya"),
                                         (None, "DONE Chat nahi mili.", False, "Chat nahi mili.")):
            t = self.main.Turn()
            t.held = held
            t.finish(reply)
            self.assertEqual((t.quiet, t.reply), (quiet, text), reply)

    def _script(self, *answers):
        """A pretend AI: each answer is a list of (tool, args), or a text."""
        asked = []
        class Says(providers.Session):
            def turns(self): return 0
            def run(inner, text, execute, emit, max_steps=8, quick=None, on_text=None):
                while True:
                    asked.append(text)
                    a = answers[len(asked) - 1]
                    if isinstance(a, str):
                        on_text(a)
                        return a
                    done = [(n, k, execute(n, k)) for n, k in a]
                    r = quick(done)
                    if r:
                        on_text(r)
                        return r
        return asked, mock.patch.object(providers, "make_session", lambda c, s, t: Says(c, s, t))

    def _said(self, text, results, *answers):
        self.events.clear()
        self.a.session = None
        asked, ai = self._script(*answers)
        with ai, mock.patch.object(tools, "execute", lambda n, a: results.get(n, "ok")):
            self.a.submit(text)
            return self.replies(), len(asked), self.a._turn.quiet

    def test_the_turn_ends_when_everything_asked_for_is_done(self):
        op, ty, nw = ("open_app", {"name": "x"}), ("type_text", {"text": "hello"}), ("press_keys", {"keys": "ctrl+n"})
        cl, we, vo = ("click", {"target": "x"}), ("get_weather", {}), ("set_volume", {"change": -10})
        note = "notepad kholo aur hello likho"
        for text, results, answers, want in (
                (note, {}, [[op, nw, ty]], (["Maine X khol diya aur text likh diya."], 1, True)),
                (note, {}, [[("open_app", {"name": "x", "write": "hello"})]], (["Maine X khol kar text likh diya."], 1, True)),
                (note, {}, [[op], [nw, ty]], (["Maine X khol diya aur text likh diya."], 2, True)),            # one step at a time
                (note, {}, [[op, nw], [ty]], (["Maine X khol diya aur text likh diya."], 2, True)),            # a new page is not the text
                ("notepad kholo hello likho", {}, [[op], [ty]], (["Maine X khol diya aur text likh diya."], 2, True)),     # speech has no commas
                ("mummy ko whatsapp par message karo ki main der se aaungi", {}, [[("send_whatsapp", {"contact": "mummy"})]], (["Maine Mummy ko message bhej diya."], 1, True)),
                ("excel mein nayi sheet banao", {}, [[op], [nw], "DONE"], (["Maine X khol diya."], 3, True)),
                # failed, something to tell, or clicked to get somewhere: the AI goes on
                (note, {"type_text": "Could not type"}, [[op, ty], "Nahi likh paya."], (["Nahi likh paya."], 2, False)),
                ("volume kam karke mausam batao", {}, [[vo], [we], "18 degree."], (["18 degree."], 3, False)),
                ("profiles wali sheet dikhao", {}, [[cl], "DONE"], (["Maine X par click kar diya."], 2, True)),
                ("yaad rakhna aage se aisa mat karna", {}, [[("remember", {"fact": "x"})]], (["Maine ye baat yaad rakh li."], 1, True)),
                ("mausam batao", {}, [[we], "Haan, ho gaya.", "18 degree."], (["18 degree."], 3, False)),
                # it claims to be done but did nothing
                ("wo wala kaam karo yaar", {}, ["DONE", [ty]], (["Maine text likh diya."], 2, True)),
                ("wo wala kaam karo yaar", {}, ["Khol diya.", [ty]], (["Maine text likh diya."], 2, True)),          # claims what no tool did
                ("wo wala kaam karo yaar", {}, ["Khol diya.", "Haan, khol diya."], (["Ye nahi ho paya, ek baar phir bolo."], 2, False)),
                (note, {"type_text": "Could not type"}, [[op, ty], "DONE", [ty], "DONE"], (["Maine X khol diya, par text nahi likh paya."], 4, True)),
                (note, {"type_text": "Could not type"}, [[op, ty], "Ho gaya.", "Likh nahi paya."], (["Likh nahi paya."], 3, False)),
                ("wo wala kaam karo yaar", {}, ["DONE", "DONE"], (["Ye nahi ho paya, ek baar phir bolo."], 2, False))):
            self.assertEqual(self._said(text, results, *answers), want, (text, answers))

    def test_every_sentence_says_what_the_tool_answered(self):
        for n, a, out, want in (
                ("open_app", {"name": "youtube"}, "Opened youtube.", "Maine YouTube khol diya."),
                ("open_app", {"name": "chrome"}, "Opened chrome: it was already running and is now in front.", "Maine Chrome saamne la diya."),
                ("open_url", {"url": "https://www.google.com/search?q=ipl+score"}, "Opened x.", "Maine Google par Ipl Score search kar diya."),
                ("open_url", {"url": "https://mail.google.com"}, "Opened x.", "Maine Gmail khol diya."),
                ("open_url", {"url": "", "private": True}, "Opened chrome (new window).", "Maine incognito window khol diya."),
                ("play_youtube", {"query": "arijit singh"}, "Playing 'arijit singh' on YouTube.", "Maine YouTube par Arijit Singh chala diya."),
                ("set_volume", {"change": 10}, "Volume set to 60%.", "Maine volume 60 kar diya."),
                ("click", {"target": "save"}, "Clicked button 'Save as' in Notepad. Something", "Maine Save as par click kar diya."),
                ("click", {"target": "save"}, "Clicked button 'Save' in Notepad. Nothing visible changed after the click.", "Maine Save par click kiya, par kuch badla nahi."),
                ("manage_files", {"action": "move", "path": "downloads/a", "to": "documents"}, "Moved a.pdf to C:\\Users\\x\\Documents.", "Maine a.pdf ko Documents mein daal diya."),
                ("manage_files", {"action": "delete", "path": "a"}, "Moved to the Recycle Bin: a.pdf.", "Maine a.pdf ko delete kar diya."),
                ("close_app", {"name": "spotify"}, "App not found: nothing called 'spotify' is running.", "Spotify band nahi kar paya, wo chal hi nahi raha."),
                ("open_app", {"name": "photoshop"}, "App not found: 'photoshop' is not installed on this computer.", "Photoshop nahi khol paya, wo is computer mein install nahi hai.")):
            self.assertEqual(tell.report([(n, a, out)], True, False), want)
        self.assertEqual(tell.report([("open_app", {"name": "chrome"}, "Opened chrome.")], True, True, "Sir", True),
                         "Sir, maine Chrome khol diya, par uski window abhi dikh nahi rahi.")
        self.assertEqual(tell.report([("open_app", {"name": "chrome"}, "Opened chrome.")], False, True, "Sir"), "Sir, I opened Chrome.")
        self.assertEqual(tell.doing("open_app", {"name": "chrome"}, True, True), "Chrome khol rahi hoon")
        for t in tools.schemas():                      # every tool has its words, in both languages
            args = {k: {"number": 5, "boolean": True}.get(p.get("type"), p.get("enum", ["x"])[0]) for k, p in t["parameters"]["properties"].items()} \
                if "parameters" in t else {k: 5 if p.get("type") == "number" else p.get("enum", ["x"])[0] for k, p in t["input_schema"]["properties"].items()}
            for hi in (True, False):
                self.assertTrue(tell.doing(t["name"], args, hi, False))
                tell.did(t["name"], args, "ok", hi), tell.not_done(t["name"], args, "failed", hi, True)
        for text, want in (("Haan, khol diya.", 1), ("Message bhej diya hai.", 1), ("I opened it.", 1), ("Kya likhun?", 0), ("Nahi khol paya.", 0), ("Khol raha hoon.", 0)):
            self.assertEqual(tell.claims(text), bool(want), text)

    def test_nothing_is_typed_when_the_app_did_not_open(self):
        ran = []
        with mock.patch.object(tools, "execute", lambda n, a: ran.append(n) or ("App not found: it is not installed on this computer." if n == "open_app" else "ok")):
            t = self.main.Turn("x")
            for n, a in (("open_app", {"name": "photoshop"}), ("press_keys", {"keys": "ctrl+n"}), ("type_text", {"text": "a"})):
                out = self.a._run_tool(t, n, a)
            self.assertEqual((ran, fast.failed(out)), (["open_app"], True))
            time.sleep(.2)                                 # another way, chosen by the AI a moment later
            self.a._run_tool(t, "press_keys", {"keys": "win"})
        self.assertEqual(ran, ["open_app", "press_keys"])

    def test_the_sentence_is_voiced_while_the_work_goes_on(self):
        from core import voice
        sp, made = voice._Speaker(), []
        async def say(text, name, limit):
            made.append(text)
            await __import__("asyncio").sleep(.3)
            return b"sound"
        sp._say = say
        with mock.patch.object(voice, "_get_speaker", lambda: sp):
            voice.prepare("Sir, maine Chrome khol diya.", "en-IN-NeerjaNeural", True)
            time.sleep(.2)
            t = time.time()
            self.assertTrue(voice.synthesize("Sir, maine Chrome khol diya.", "en-IN-NeerjaNeural", True))
            self.assertLess(time.time() - t, .25)
            voice.synthesize("Sir, maine Chrome khol diya.", "en-IN-NeerjaNeural", True)
        self.assertEqual(len(made), 1)

    def test_it_waits_for_the_window_before_it_says_so(self):
        seen = []
        with mock.patch.object(tools, "execute", lambda n, a: "Opened x."), self._ai("TOOL", "DONE"), \
                mock.patch.object(tools, "show_result", lambda: seen.append(len([e for e in self.events if e["type"] == "chat"])) or "Could not find the window of x"):
            self.a.submit("ek kaam karo aur phir doosra")
            self.assertEqual(self.replies(), ["Maine X khol diya, par uski window abhi dikh nahi rahi."])
        self.assertEqual(seen, [1])                    # only the request was there
        says = [(e["status"], e["say"]) for e in self.events if e["type"] == "task"]
        self.assertEqual(says, [("running", "X khol raha hoon"), ("done", "X khol diya")])

    def test_counting_what_is_asked_for(self):
        for t, n in (("chrome kholo", 1), ("volume kam kar do", 1), ("mummy ko message bhej do", 1), ("open chrome", 1),
                     ("youtube kholo arijit ke gaane chalao", 2), ("notepad kholo aur hello likho", 2),
                     ("open notepad write hello", 2), ("[Monday, 10:00 AM] (heard without your name) gmail kholo", 1),
                     ("notepad kholo uske baad volume kam kar dena phir mausam batao", 3)):
            self.assertGreaterEqual(fast.parts(t), n, t)
            self.assertLessEqual(fast.parts(t), n + 1, t)
        said = lambda **k: [("x", k, "ok")]
        self.assertEqual(fast.parts("mummy ko message karo ki call karo aur khana banao", said(message="Call karo aur khana banao")), 1)
        self.assertEqual(fast.parts("notepad kholo aur hello likho", said(text="hello")), 2)
        for t in ("chrome kholo", "volume kam kar do", "mummy ko message bhej do", "open chrome"):
            self.assertEqual(fast.parts(t), 1, t)

    def test_early_start_waits_for_the_end(self):
        lis = self.a.listener
        with self._ai("Theek hai."), mock.patch.object(tools, "pc_sound", lambda: True):
            self.a._on_early("Nova mujhe kuch batao", False, [])
            time.sleep(.3)
            self.assertFalse([e for e in self.events if e["type"] in ("stream", "speak", "chat")])
            self.a._on_early("Nova mujhe kuch batao Delhi ka", False, [])      # went on
            time.sleep(.1)
            self.a._on_heard("Nova mujhe kuch batao Delhi ka", False)
            self.assertEqual(self.replies(), ["Theek hai."])
        time.sleep(.2)
        self.assertEqual([e["text"] for e in self.events if e["type"] == "chat"], ["mujhe kuch batao Delhi ka", "Theek hai."])
        self.assertIsNone(self.a._early)

    def test_a_repeated_question_is_never_taken_for_the_tv(self):
        history.clear()
        self.a._talk(True)
        asked, ai = self._script("Delhi hai.", "SKIP", "Delhi hai.")
        with ai:
            for t in ("Bharat ki rajdhani kya hai", "koi aur baat yahan chal rahi thi", "bharat ki rajdhani kya hai?"):
                self.a._jobs.put(self.main.Turn(t, "open"))
                time.sleep(.3)
        self.assertEqual(["without your name" in q for q in asked], [True, True, False])
        history.clear()

    def test_a_question_about_the_screen_needs_one_look(self):
        a, turn = self.a, self.main.Turn("screen par kya likha hai")
        turn.tools = [("look_at_screen", {"question": "?"}, "Ek **error** hai.")]
        self.assertEqual(a._complete(turn, turn.text, turn.tools, True, False), "Ek error hai.")
        self.assertFalse(turn.quiet)
        turn.text = "screen dekho aur theek karo"
        self.assertIsNone(a._complete(turn, turn.text, turn.tools, True, False))

    def test_it_closes_itself_only_when_told_to(self):
        a = self.a
        with mock.patch.object(a, "leave") as leave:
            a._said = "gaana roko"
            self.assertIn("did not ask", a.quit())
            leave.assert_not_called()
            a._said = "tum khud ko band kar lo"
            a.quit()
            leave.assert_called_once()
            a.submit("band ho jao", "voice")
            self.assertEqual(leave.call_count, 2)

    def test_opening_greets_by_name_and_listens_without_it(self):
        config.save({"user_name": "raj", "call_me": "Sir"})
        a = self.a
        a.reset()
        a.listener.auto = True
        history.clear()
        self.assertIsNone(a._for_me("youtube kholo", False, []))
        for hour, hello in ((8, "Good morning"), (14, "Good afternoon"), (20, "Good evening"), (1, "Good evening")):
            config.save({"last_open": "2000-01-01"})
            a.cfg = config.load()
            now = time.struct_time((2027, 1, 2, hour, 0, 0, 5, 2, 0))
            with mock.patch.object(self.main.time, "localtime", lambda *_: now), mock.patch.object(a, "say") as say:
                a.welcome()
                a.welcome()                      # closed and opened again on the same day
            self.assertEqual([c.args[0] for c in say.call_args_list],
                             [f"{hello} Raj Sir, welcome! Aaj kya karna hai, bataiye.", "Haan, welcome Raj Sir! Ab kya karna hai, bataiye."])
        a.welcome()
        self.assertEqual(a._for_me("youtube kholo", False, []), ("youtube kholo", "voice"))
        with mock.patch.object(a, "submit") as submit:
            a._on_heard("youtube kholo", False)
            self.assertEqual(submit.call_args.kwargs["source"], "voice")
            a._on_heard("aur ek gaana chalao", False)
            self.assertEqual(submit.call_args.kwargs["source"], "open")          # from here on the AI judges
        config.save({"user_name": "", "call_me": ""})

    def test_work_cut_off_by_closing_is_known_at_the_next_start(self):
        history.clear()
        release = threading.Event()
        self.addCleanup(release.set)
        asked, ai = self._script([("open_app", {"name": "x"})], [("send_whatsapp", {"contact": "Mummy"})])
        with ai, mock.patch.object(tools, "execute", lambda n, a: "ok" if n == "open_app" else (release.wait(5), "ok")[1]):
            self.a.submit("excel kholo aur dekh kar mummy ko message karo")
            for _ in range(100):
                if "send_whatsapp" in str(history._open()):
                    break
                time.sleep(.02)
            with mock.patch.object(self.a.api, "win_close"):
                self.a.submit("band ho jao")                                    # closes in the middle of it
            time.sleep(.1)
            b = self.main.Assistant(mock.Mock(push=self.events.append))
            self.assertEqual([r["text"] for r in b.unfinished], ["excel kholo aur dekh kar mummy ko message karo"])
            self.assertIn("open_app(name=x): done", b.unfinished[0]["done"])
            self.assertIn("send_whatsapp(contact=Mummy): started", b.unfinished[0]["done"])
            self.assertIn("still unfinished", self.main.system_prompt(b.cfg, b.unfinished))
            self.assertEqual(history._open(), {})
            self.assertIn("closed before this was finished", history.as_prompt())
        history._session.clear()
        b.welcome()
        self.assertIn("adhoora", self.replies(1)[-1])
        t = self.main.Turn("haan", "voice")
        b._listen_to(t)
        self.assertTrue(t.resumes and b.confirm("SEND WHATSAPP", "To: Mummy"))
        history.clear()

    def test_finished_and_stopped_work_is_not_offered_again(self):
        history.clear()
        with mock.patch.object(tools, "execute", lambda n, a: "ok"), self._ai("TOOL", "DONE"):
            self.a.submit("ek kaam karo aur phir doosra")
            self.replies()
        time.sleep(.1)
        self.assertEqual(history.take_open(), [])
        history.begin("x", "gaane ke bol", overheard=True)
        self.assertEqual(history.take_open(), [])
        history.clear()

    def test_overheard_talk_starts_nothing(self):
        self.a._on_early("computer band karo", False, [])
        self.assertIsNone(self.a._early)

    def test_talking_over_roboo(self):
        config.save({"voice_enabled": True})
        self.a.reset()
        sent, lis = [], self.a.listener
        with mock.patch.object(self.main.voice, "synthesize", lambda *a: None), \
                mock.patch.object(self.a, "submit", lambda t, **k: sent.append(t)):
            speech = self.main.Speech(self.a)
            speech.feed("Delhi mein aaj thodi thand hai. ")
            self.assertTrue(lis.paused)
            self.a.barge(speech.id, b"\0" * 3200)
            self.assertFalse(lis.paused)                       # it listens at once
            self.a._on_nothing()                               # a cough: goes on
            self.assertTrue(lis.paused)
            self.assertIn("speak_resume", [e["type"] for e in self.events])
            self.a.barge(speech.id, b"\0" * 3200)
            self.a._on_heard("aaj thodi thand hai", False)     # its own voice: goes on too
            self.assertEqual((sent, lis.paused), ([], True))
            self.a.barge(speech.id, b"\0" * 3200)
            self.a._on_heard("volume kam karo", False)
        self.assertEqual(sent, ["volume kam karo"])
        self.assertIn(speech.id, [e.get("id") for e in self.events if e["type"] == "speak_stop"])

    def test_shutdown_can_be_called_off(self):
        with mock.patch.object(tools.subprocess, "Popen") as run, mock.patch.object(tools.ctx, "confirm", lambda *_: True):
            tools.execute("power", {"action": "shutdown"})
            self.a.submit("ruko")
            if winutil.IS_MAC:
                self.assertTrue(tools.mac._down.finished.is_set())
            else:
                self.assertEqual(run.call_args.args[0], ["shutdown", "/a"])
            self.assertFalse(tools.cancel_power())

    def test_open_mic_needs_the_name(self):
        with mock.patch.object(self.a, "submit") as submit:
            self.a._on_heard("computer band karo", False)
            submit.assert_not_called()
            self.a._on_heard("Nova volume 50", False)
            submit.assert_called_once_with("volume 50", source="voice", others=(), known=True)

    def test_conversation_goes_on_without_the_name(self):
        with mock.patch.object(self.a, "submit") as submit:
            self.a._on_heard("Nova volume 50", False)
            self.a._on_heard("ab thoda kam karo", False)
            self.a._on_heard("Nova aur kam", False)
            self.assertEqual([(c.args[0], c.kwargs["source"]) for c in submit.call_args_list],
                             [("volume 50", "voice"), ("ab thoda kam karo", "open"), ("aur kam", "voice")])
            self.a._on_heard("so jao", False)                  # ends it
            self.a._on_heard("computer band karo", False)
            self.assertEqual(submit.call_count, 3)
            self.a._talk(True)
            self.a._talk_until = time.time() - 1                # nobody spoke for a while
            self.a._on_heard("computer band karo", False)
            self.assertEqual(submit.call_count, 3)

    def _slow_ai(self, seen):
        class Slow(providers.Session):
            def turns(self): return 0
            def run(inner, text, execute, emit, max_steps=8, quick=None, on_text=None):
                seen.append(text)
                time.sleep(.25)
                on_text("Theek hai.")
                return "Theek hai."
        return mock.patch.object(providers, "make_session", lambda c, s, t: Slow(c, s, t))

    def test_waits_while_the_user_is_still_talking(self):
        seen, lis = [], self.a.listener
        with self._slow_ai(seen), mock.patch.object(tools, "pc_sound", lambda: False):
            self.a._on_heard("Nova mujhe batao ki", False)
            time.sleep(.1)
            lis.speaking = True                                   # goes on talking
            self.a._on_speech()
            time.sleep(.5)
            self.assertFalse([e for e in self.events if e["type"] in ("stream", "speak")])
            self.a._on_heard("mausam kaisa hai", False)
            lis.speaking = False
            self.assertEqual(self.replies(), ["Theek hai."])      # one answer, to all of it
            time.sleep(.2)
        self.assertEqual(self.replies(), ["Theek hai."])
        self.assertTrue(seen[-1].endswith("mujhe batao ki mausam kaisa hai"), seen)

    def test_noise_does_not_lose_the_request(self):
        with self._slow_ai([]), mock.patch.object(tools, "pc_sound", lambda: False):
            self.a._on_heard("Nova mujhe kuch batao", False)
            self.a.listener.speaking = True
            time.sleep(.4)
            self.a.listener.speaking = False                      # was only a cough
            self.assertEqual(self.replies(), ["Theek hai."])

    def test_own_voice_and_repeats_are_not_requests(self):
        self.a._talk(True)
        with mock.patch.object(self.a, "submit") as submit:
            self.a.said.append("Aapka gaana chala diya hai.")
            self.a._silent_at = time.time()
            self.a._on_speech()
            self.a._on_heard("aapka gana chala Diya hai", False)
            submit.assert_not_called()
            self.a._speech_at = time.time() + 2                   # later the same words are the user's
            self.a._on_heard("aapka gana chala Diya hai", False)
            submit.assert_called_once()

    def test_a_message_is_not_read_out_again(self):
        for name, args in (("send_whatsapp", {"contact": "Mummy", "message": "zebra"}), ("type_text", {"text": "zebra"}),
                           ("open_app", {"name": "notepad", "write": "zebra"}), ("remember", {"fact": "zebra"}),
                           ("set_reminder", {"minutes": 5, "message": "zebra"})):
            for hi in (True, False):
                self.assertNotIn("zebra", (tell.did(name, args, "ok", hi) + tell.doing(name, args, hi, True)).lower())
        self.assertNotEqual((fast.instant("are play button to dabaao", CFG) or [""])[0], "play_youtube")

    def test_what_is_on_the_screen_is_pressed_without_the_ai(self):
        I = screen.Item
        page = [I("Address and search bar", "text box", (0, 0, 900, 30)), I("Temple Run 2", "link", (10, 100, 110, 200)),
                I("Moto X3M Bike Race Game", "link", (120, 100, 220, 200)), I("Get My Free Consultation", "button", (10, 300, 200, 340)),
                I("Play", "button", (300, 300, 500, 360)), I("Sign in", "link", (800, 40, 860, 60))]
        for said, want in (("is link par jao temple run 2", "Temple Run 2"), ("temple run 2 khelo", "Temple Run 2"), ("is game ko khelo moto x3m", None),
                           ("moto x3m wala game chalao", "Moto X3M Bike Race Game"), ("टेम्पल रन 2 खेलो", "Temple Run 2"),
                           ("गेट माय फ्री कंसल्टेशन पर क्लिक करो", "Get My Free Consultation"), ("get my free consultation per click karo", "Get My Free Consultation"),
                           ("is game ko khelo", "Play"), ("isko chalu karo", None), ("play karo", "Play"), ("इस गेम को चालू करो", "Play"),
                           ("temple run 2 mat kholo", None), ("temple run kya hai", None), ("minecraft khelo", None), ("arijit ke gaane chalao", None), ("link kholo", None),
                           ("naya tab kholo", None), ("volume 40 karo", None)):
            got = fast.on_screen(said, CFG, page)
            self.assertEqual(got.name if got else None, want, said)
        at = lambda said, cur: getattr(fast.on_screen(said, CFG, page[:4], "", cur), "name", None)
        self.assertEqual(at("is link par jao", (50, 150)), "Temple Run 2")        # what the mouse points at
        self.assertEqual(at("ispe click karo", (150, 150)), "Moto X3M Bike Race Game")
        self.assertIsNone(at("is link par jao", (600, 600)))
        self.assertIsNone(at("is link par jao", None))
        tube = [I("Home", "link", (0, 50, 50, 60)), *(I(f"Song number {n} 3 minutes, {n} seconds", "link", (100, n * 100, 300, n * 100 + 80)) for n in (1, 2, 3))]
        name = lambda said, title: getattr(fast.on_screen(said, CFG, tube, title), "name", "")[:13]
        self.assertEqual([name("pehla video chalao", "x - YouTube"), name("दूसरा वीडियो चलाओ", "x - YouTube"), name("last video chalao", "x - YouTube")],
                         ["Song number 1", "Song number 2", "Song number 3"])
        tube[1:1] = [I("Live radio", "link", (9, 9, 99, 99)), I("Go to channel Lofi", "link", (9, 99, 99, 120))]
        self.assertEqual(name("pehla video chalao", "x - YouTube"), "Live radio")
        self.assertEqual(name("pehla video chalao", "Some page"), "")             # unclear what counts: the AI looks

    def test_a_visible_game_is_opened_and_started(self):
        I, calls = screen.Item, []
        one, two = [I("Temple Run 2", "link", (0, 0, 9, 9))], [I("Play now", "button", (0, 0, 9, 9))]
        eyes = mock.Mock(items=lambda h: two if calls else one, words=lambda *a: "")

        def go(name, args):
            calls.append((name, args["target"]))
            return f"Clicked link '{args['target']}' in X. Something new opened."
        with mock.patch.object(winutil, "CONTROL", True), mock.patch.object(winutil, "target", lambda: 1), mock.patch.multiple(winutil, title=lambda h: "Poki", process=lambda h: "chrome"), \
                mock.patch.object(tools.ctx, "eyes", eyes), mock.patch.object(tools, "execute", go), mock.patch.object(tools, "show_result", lambda: None), \
                mock.patch.object(self.a, "_ask", side_effect=AssertionError("no AI needed")):
            self.a.submit("temple run 2 khelo", source="voice")
            said = self.replies()[-1]
        self.assertEqual(calls, [("click", "Temple Run 2"), ("click", "Play now")])
        self.assertIn("aine Temple Run 2 chala diya", said)
        form = [("type_text", {"text": "a", "into": b}, f"Typed it in '{b}'.") for b in ("Name", "Email")]
        self.assertEqual(tell.report(form, True, False, "Sir"), "Sir, maine Name aur Email bhar diye.")
        form[1] = ("type_text", form[1][1], "Could not type: another window covers the box 'Email'.")       # never more than was done
        self.assertEqual(tell.report(form, True, False, "Sir"), "Sir, maine Name mein text likh diya, par Email mein text nahi likh paya, uske upar doosri window hai.")

    def test_garbled_speech_and_questions_are_no_instructions(self):
        self.assertFalse(fast.worth_keeping("क्या याद रखोगे वापस बताओ"))
        self.assertFalse(fast.worth_keeping("yaad rakhna " + "aur phir wo " * 12))
        self.assertTrue(fast.worth_keeping("yaad rakhna youtube hamesha firefox mein kholna"))

    def test_an_instruction_that_only_shares_a_common_word_slows_nothing_down(self):
        from core import memory
        mine = ["Always click where the action is and open links", "Play songs automatically, do not ask which song", "Search in chrome when I speak", "Open the WhatsApp app in the Firefox tab that is already open, not in the app"]
        with mock.patch.object(memory, "rules", lambda: mine):
            for text, name in (("first link par click karo", "click"), ("youtube kholo", "open_app"), ("chrome kholo", "open_app"), ("neeche scroll karo", "scroll"), ("arijit ke gaane chalao", "play_youtube")):
                self.assertFalse(memory.concerned(text, name), text)
            self.assertTrue(memory.concerned("whatsapp kholo", "open_app"))

    def test_a_picture_never_keeps_it_waiting(self):
        def session(answers):
            def look(me, b64, prompt):
                wait, what = answers[me.model]
                time.sleep(wait)
                if isinstance(what, Exception):
                    raise what
                return what
            s = providers.OpenAISession({"provider": "nvidia", "model": "a-vl", "api_key": "k", "_models": lambda: list(answers)}, "", [])
            s.LOOK = (.2, .6)
            return s, mock.patch.object(providers.OpenAISession, "_look", look)
        busy = providers.ProviderError("HTTP 503: busy", 503)
        for answers, want in (({"a-vl": (0, "one")}, "one"), ({"a-vl": (0, busy), "b-vl": (0, "two")}, "two"), ({"a-vl": (9, "late"), "b-vl": (0, "two")}, "two")):
            s, patch = session(answers)
            with patch:
                self.assertEqual(s.vision("", ""), want)
        down = providers.ProviderError("HTTP 503: content safety screening is temporarily unavailable", 503)
        for answers, longest in (({"a-vl": (0, down), "b-vl": (9, "")}, .2), ({"a-vl": (9, ""), "b-vl": (9, "")}, 1)):
            s, patch = session(answers)
            t0 = time.time()
            with patch, self.assertRaises(providers.ProviderError):
                s.vision("", "")
            self.assertLess(time.time() - t0, longest)

    def test_hinglish_is_said_by_a_hindi_voice(self):
        for t in ("Sir, maine Claude saamne la diya.", "Ho gaya.", "Delhi.", "Good morning Sir, welcome! Aaj kya karna hai, bataiye."):
            self.assertFalse(hindi.sounds_english(t), t)
        for t in ("I could not open it.", "The file is on your desktop.", "What should I write?"):
            self.assertTrue(hindi.sounds_english(t), t)
        self.assertEqual(hindi.readable("us file me USB hai"), "उस file में USB hai")

    def test_standing_instructions(self):
        from core import memory
        self.assertTrue(fast.to_keep("yaad rakhna aage se youtube hamesha firefox mein kholna"))
        self.assertFalse(fast.to_keep("tumhe yaad hai kal kya hua"))
        with self._slow_ai([]):                                   # an AI that forgets to save it
            self.a.submit("yaad rakhna youtube hamesha firefox mein kholna", source="voice")
            self.replies()
            time.sleep(.2)
        self.assertEqual(memory.rules(), ["Youtube hamesha firefox mein kholna"])
        self.assertIn("hamesha firefox", self.main.system_prompt(CFG))
        self.assertTrue(memory.concerned("youtube kholo", "open_app"))      # the AI decides
        self.assertFalse(memory.concerned("volume 50", "set_volume"))
        with mock.patch.object(tools.ctx, "now", lambda: "aage se mujhe Sir bulana"):
            tools.execute("remember", {"fact": "Call the user Sir", "from_now_on": True, "call_me": "Sir"})
        self.assertIn('as "Sir"', self.main.system_prompt(config.load()))
        for r in memory.rules():
            memory.remove(r)
        config.save({"call_me": ""})

    def test_overheard_talk_is_dropped_silently(self):
        class Skips(providers.Session):
            def turns(self): return 0
            def run(inner, text, execute, emit, max_steps=8, quick=None, on_text=None):
                self.assertIn("heard without your name", text)
                for part in ("SK", "IP"):
                    on_text(part)
                return "SKIP"

        history.clear()
        with mock.patch.object(providers, "make_session", lambda c, s, t: Skips(c, s, t)):
            self.a.submit("tere bina jiya jaye na", source="open")
            for _ in range(60):
                if any(e["type"] == "skip" for e in self.events):
                    break
                time.sleep(.05)
        self.assertFalse([e for e in self.events if e["type"] in ("stream", "speak")
                          or (e["type"] == "chat" and e["role"] == "assistant")])
        self.assertEqual(history.load(), [])

    def test_mic_opens_between_sentences_of_a_working_turn(self):
        turn = self.a._turn = self.main.Turn()
        turn.speech, self.a.busy = self.main.Speech(self.a), True
        turn.speech.count, self.a.listener.paused = 2, True
        self.a.speech_gap(turn.speech.id, 1)                    # another sentence is on its way
        self.assertTrue(self.a.listener.paused)
        self.a.speech_gap(turn.speech.id, 2)
        self.assertFalse(self.a.listener.paused)

    def test_reply_is_spoken_while_it_is_written(self):
        config.save({"voice_enabled": True})
        self.a.reset()
        seen_early = []

        class Live(providers.Session):
            def turns(self): return 0
            def run(inner, text, execute, emit, max_steps=8, quick=None, on_text=None):
                on_text("Notepad khol raha hoon. ")
                time.sleep(.3)
                seen_early.extend(e["text"] for e in self.events if e["type"] == "speak")
                on_text("Version 3.5 hai.")
                return "Notepad khol raha hoon. Version 3.5 hai."

        with mock.patch.object(providers, "make_session", lambda c, s, t: Live(c, s, t)), \
                mock.patch.object(self.main.voice, "synthesize", lambda *a: None):
            self.a.submit("tell me")
            self.replies()
            time.sleep(.3)
        self.assertEqual(seen_early, ["Notepad khol raha hoon."])
        spoken = [e["text"] for e in self.events if e["type"] == "speak"]
        self.assertEqual(spoken, ["Notepad khol raha hoon.", "Version 3.5 hai."])   # each once
        self.assertEqual([e["total"] for e in self.events if e["type"] == "speak_end"], [2])


class Pasting(unittest.TestCase):
    """The clipboard is only given back once the text has arrived, and "Typed." is only said then."""

    def paste(self, *seen):
        import pyperclip
        seen, clip, log = list(seen), ["mine"], []
        gui = mock.Mock()
        with mock.patch.object(tools, "CONTROL", True), mock.patch.object(tools, "_gui", lambda: gui), mock.patch.object(tools, "_aim", lambda *a: None), \
                mock.patch.object(tools, "IS_MAC", False), mock.patch.object(tools.screen, "focused", lambda: ("box", False)), mock.patch.object(tools.screen, "no_box", lambda: False), \
                mock.patch.object(pyperclip, "paste", lambda: clip[0]), mock.patch.object(pyperclip, "copy", lambda t: clip.__setitem__(0, t)), \
                mock.patch.object(tools.screen, "focused_text", lambda: (log.append(clip[0]), seen.pop(0) if len(seen) > 1 else seen[0])[1]):
            out = tools.type_text("cricket")
        self.assertEqual(clip, ["mine"])
        self.assertTrue(all(c == "cricket" for c in log[1:]), log)      # never taken away while the box was still empty
        return out

    def test_it_waits_for_a_slow_app(self):
        self.assertEqual(self.paste("", "", "", "", "cricket"), "Typed.")
        self.assertEqual(self.paste("cricket"), "Typed.")               # written over the same text
        self.assertEqual(self.paste(None), "Typed.")                    # this box does not tell

    def test_text_that_does_not_arrive_is_not_called_typed(self):
        out = self.paste("")
        self.assertIn("cannot be seen", out)
        self.assertEqual(tell.report([("type_text", {"text": "cricket"}, out)], True, False), "Maine text likh diya, par text box mein dikh nahi raha.")


class Voices(unittest.TestCase):
    """ElevenLabs, played by a little server of our own."""

    def setUp(self):
        import json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        test, self.asked, self.free, self.broken = self, [], False, None

        class Fake(BaseHTTPRequestHandler):
            def answer(self, status, data):
                raw = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                test.asked.append(self.path)
                if self.headers["xi-api-key"] != "good-key":
                    return self.answer(401, {"detail": {"status": "invalid_api_key", "message": "Invalid API key"}})
                if self.path.startswith("/v2/voices"):
                    return self.answer(200, {"voices": [{"voice_id": "premadeMale1", "name": "George", "category": "premade", "labels": {"gender": "male", "language": "en"}},
                                                        {"voice_id": "premadeFem01", "name": "Sarah", "category": "premade", "labels": {"gender": "female", "language": "en"}},
                                                        {"voice_id": "premadeMale2", "name": "Brian", "category": "premade", "labels": {"gender": "male", "language": "en"}},
                                                        {"voice_id": "premadeFem02", "name": "Alice", "category": "premade", "labels": {"gender": "female", "language": "en"}}]})
                lang, sex = ("hi" if "language=hi" in self.path else "en"), ("Fem" if "female" in self.path else "Man")
                self.answer(200, {"voices": [{"voice_id": f"library{lang}{sex}", "name": f"{lang} {sex}", "public_owner_id": "owner1"}]})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"] or 0))
                test.asked.append((self.path, raw))
                if test.broken:
                    return self.answer(*test.broken)
                if "/voices/add/" in self.path:
                    return self.answer(402 if test.free else 200, {"detail": {"status": "free_users_not_allowed", "message": "upgrade"}} if test.free else {"voice_id": "x"})
                if self.path == "/v1/voices/add":
                    return self.answer(200, {"voice_id": "myOwnVoice1", "requires_verification": False})
                self.answer(200, b"ID3" + bytes(400))

            def log_message(self, *a): pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        p = mock.patch.object(eleven, "BASE", f"http://127.0.0.1:{self.server.server_port}")
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(eleven.use, {})
        __import__("shutil").rmtree(config.DATA_DIR / "voice", ignore_errors=True)

    def test_four_voices_are_found(self):
        slots, voices = eleven.connect("good-key", {})
        self.assertEqual({s: v["id"] for s, v in slots.items()}, {"hi_m": "libraryhiMan", "hi_f": "libraryhiFem", "en_m": "premadeMale1", "en_f": "premadeFem01"})
        self.assertIn("libraryhiMan", [v["id"] for v in voices])
        self.free = True                                   # the library is closed: voices of the account
        slots, _ = eleven.connect("good-key", {"en_f": {"id": "myOwnVoice1", "name": "Me"}})
        self.assertEqual({s: v["id"] for s, v in slots.items()}, {"hi_m": "premadeMale1", "hi_f": "premadeFem01", "en_m": "premadeMale2", "en_f": "myOwnVoice1"})
        with self.assertRaisesRegex(eleven.Problem, "key galat"):
            eleven.connect("bad", {})

    def test_speaking_and_falling_back(self):
        from core import voice
        told = []
        eleven.use({"eleven_key": "good-key", "eleven_voices": {"hi_f": {"id": "libraryhiFem"}, "en_m": {"id": "premadeMale1"}}})
        with mock.patch.object(eleven, "on_problem", told.append), mock.patch.object(voice, "_get_speaker", lambda: mock.Mock(say=lambda t, n: b"free")):
            free = __import__("base64").b64encode(b"free").decode()
            self.assertTrue(voice.synthesize("Kaise ho", "en-IN-NeerjaNeural", True).startswith("SUQz"))
            path, body = self.asked[-1]
            self.assertIn("/text-to-speech/libraryhiFem/stream", path)
            self.assertIn(b'"language_code": "hi"', body)
            n = len(self.asked)
            voice.synthesize("Kaise ho", "en-IN-NeerjaNeural", True)
            self.assertEqual(len(self.asked), n)           # the second time it costs nothing
            self.assertEqual(voice.synthesize("Hello there", "en-IN-NeerjaNeural"), free)      # no voice in that slot
            self.broken = (401, {"detail": {"status": "quota_exceeded", "message": "no credits"}})
            self.assertEqual(voice.synthesize("Hello you", "en-IN-PrabhatNeural"), free)
            n = len(self.asked)
            self.assertEqual(voice.synthesize("Hello me", "en-IN-PrabhatNeural"), free)
            self.assertEqual((len(self.asked), len(told)), (n, 1))                             # told once, and left alone
            self.assertIn("quota", told[0])

    def test_own_voice_and_the_key_stays_here(self):
        import main
        api = main.Api.__new__(main.Api)
        api._assistant = mock.Mock(cfg={}, listener=mock.Mock(ok=True, device_name="x"))
        r = api.eleven_connect("good-key")
        self.assertTrue(r["ok"], r)
        if secret_ready := __import__("core.secret", fromlist=["x"]).AVAILABLE:
            self.assertNotIn("good-key", config.CONFIG_FILE.read_text())
        self.assertEqual(config.load()["eleven_key"], "good-key", secret_ready)
        self.assertNotIn("good-key", str(api.get_state()) + str(r))
        sound = __import__("base64").b64encode(bytes(30000)).decode()
        self.assertEqual(api.eleven_add("Meri", "a.mp3", sound)["voice"]["id"], "myOwnVoice1")
        self.assertFalse(api.eleven_add("Meri", "a.mp3", "AAAA")["ok"])
        self.assertTrue(api.eleven_pick("hi_m", "myOwnVoice1", "Meri")["ok"])
        self.assertEqual(config.load()["eleven_voices"]["hi_m"], {"id": "myOwnVoice1", "name": "Meri"})
        self.assertFalse(api.eleven_pick("hi_m", "../../user", "x")["ok"])
        self.assertTrue(api.eleven_off()["ok"])
        self.assertEqual((config.load()["eleven_key"], config.load()["eleven_voices"]), ("", {}))


class Streams(unittest.TestCase):
    """The wire formats, with recorded-style answers."""

    def _reply(self, *chunks):
        import json
        r = mock.Mock(ok=True, status_code=200)
        r.iter_lines.return_value = [b"data: " + json.dumps(c).encode() for c in chunks] + [b"", b"data: [DONE]"]
        return r

    def _run(self, cfg, *replies):
        said, ran = [], []
        s = providers.make_session(cfg, "sys", tools.schemas())
        with mock.patch.object(providers._http, "post", side_effect=replies):
            out = s.run("hi", lambda n, a: ran.append((n, a)) or "ok", None, on_text=said.append)
        return out, "".join(said).replace("\n", ""), ran, s

    def test_openai(self):
        d = lambda **k: {"choices": [{"delta": k}]}
        out, said, ran, s = self._run(
            {"provider": "openai", "model": "m", "api_key": "k"},
            self._reply(d(content="Kar "), d(content="raha hoon."),
                        d(tool_calls=[{"index": 0, "id": "a", "function": {"name": "open_app", "arguments": ""}}]),
                        d(tool_calls=[{"index": 0, "function": {"arguments": '{"name": '}}]),
                        d(tool_calls=[{"index": 0, "function": {"arguments": '"chrome"}'}}])),
            self._reply(d(content="Ho gaya.")))
        self.assertEqual((said, ran), ("Kar raha hoon.Ho gaya.", [("open_app", {"name": "chrome"})]))
        self.assertEqual(out, "Kar raha hoon. Ho gaya.")
        self.assertEqual(s.messages[3], {"role": "tool", "tool_call_id": "a", "content": "ok"})

    def test_every_ai_is_asked_only_once_for_a_simple_job(self):
        """Claude, Gemini and the OpenAI shape: the turn ends with the tools, not with a second request."""
        quick = lambda calls: "Ho gaya." if [n for n, _, _ in calls] == ["open_app", "set_volume"] else None
        two = [("open_app", {"name": "x"}), ("set_volume", {"level": 5})]
        d = {"choices": [{"delta": {"tool_calls": [{"index": i, "id": str(i), "function": {"name": n, "arguments": __import__("json").dumps(a)}}
                                                   for i, (n, a) in enumerate(two)]}}]}
        g = {"candidates": [{"content": {"parts": [{"functionCall": {"name": n, "args": a}} for n, a in two]}}]}
        for cfg, reply in (({"provider": "openai", "model": "m"}, d), ({"provider": "gemini", "model": "m"}, g)):
            ran, s = [], providers.make_session({**cfg, "api_key": "k"}, "sys", tools.schemas())
            with mock.patch.object(providers._http, "post", side_effect=[self._reply(reply)]) as post:
                self.assertEqual(s.run("hi", lambda n, a: ran.append((n, a)) or "ok", None, quick=quick), "Ho gaya.")
            self.assertEqual((ran, post.call_count), (two, 1), cfg)
        ran, s = [], providers.make_session({"provider": "anthropic", "model": "claude-haiku-5-5", "api_key": "k"}, "sys", tools.schemas())
        blocks = [mock.Mock(type="tool_use", id=str(i), input=a) for i, (_, a) in enumerate(two)]
        for b, (n, _) in zip(blocks, two):
            b.name = n
        def create(messages, tools=True, on_text=None, on_tool=None):
            [on_tool(b.name, dict(b.input)) for b in blocks]
            return mock.Mock(content=blocks, stop_reason="tool_use")
        with mock.patch.object(s, "_create", side_effect=create) as c:
            self.assertEqual(s.run("hi", lambda n, a: ran.append((n, a)) or "ok", None, quick=quick), "Ho gaya.")
        self.assertEqual((ran, c.call_count), (two, 1))

    def test_openai_starts_each_tool_when_it_is_complete(self):
        d = lambda i, n="", a="": {"choices": [{"delta": {"tool_calls": [{"index": i, "id": str(i), "function": {"name": n, "arguments": a}}]}}]}
        out, _, ran, s = self._run({"provider": "openai", "model": "m", "api_key": "k"},
                                   self._reply(d(0, "open_app", '{"name": "a"}'), d(1, "type_text", '{"te'), d(1, a='xt": "b"}'),
                                               d(2, "wait", "{bad")),
                                   self._reply({"choices": [{"delta": {"content": "Ok."}}]}))
        self.assertEqual(ran, [("open_app", {"name": "a"}), ("type_text", {"text": "b"})])
        self.assertEqual([m["content"] for m in s.messages if m["role"] == "tool"], ["ok", "ok", "Bad arguments: not valid JSON."])

    def _race(self, plan, others=("b", "c")):
        """plan: model -> (seconds, status)"""
        failed, asked = [], []
        def post(url, **k):
            m = url.split("/models/")[1].split(":")[0]
            asked.append(m)
            wait, status = plan[m]
            time.sleep(wait)
            r = self._reply({"candidates": [{"content": {"parts": [{"text": m}]}}]})
            r.ok, r.status_code, r.text = status == 200, status, "x"
            r.json.return_value = {"error": {"message": "x"}}
            return r
        s = providers.make_session({"provider": "gemini", "model": "a", "api_key": "k", "_others": lambda: list(others),
                                    "_failed": lambda m, e: failed.append((m, e.status))}, "s", [])
        t = time.time()
        with mock.patch.object(providers._http, "post", post):
            try:
                out = s.run("hi", None, None)
            except providers.ProviderError as e:
                out = e.status
        return out, asked, failed, time.time() - t

    def test_a_slow_or_busy_model_is_overtaken(self):
        out, asked, failed, took = self._race({"a": (3, 200), "b": (.1, 200)}, ("b",))
        self.assertEqual((out, asked, failed), ("b", ["a", "b"], []))
        self.assertLess(took, 2.2)
        out, asked, failed, took = self._race({"a": (0, 429), "b": (0, 503), "c": (.1, 200)})
        self.assertEqual((out, asked, failed), ("c", ["a", "b", "c"], [("a", 429), ("b", 503)]))
        self.assertLess(took, 1)
        self.assertEqual(self._race({"a": (.1, 200)})[:3], ("a", ["a"], []))          # the usual case: one request
        self.assertEqual(self._race({"a": (0, 401)})[:3], (401, ["a"], []))           # a wrong key is wrong everywhere
        self.assertEqual(self._race({"a": (0, 429), "b": (0, 429)}, ("b",))[0], 429)

    def test_the_model_that_is_fast_right_now_goes_first(self):
        now = time.time()
        for known, want in (({}, "abc"), ({"a": 3, "b": .9}, "bca"), ({"a": 1.0, "b": .9}, "abc"), ({"a": 1.0, "b": 4}, "acb")):
            with mock.patch.dict(providers._pace, {m: (s, now) for m, s in known.items()}, clear=True):
                self.assertEqual("".join(providers.fastest_first(list("abc"))), want, known)
        with mock.patch.dict(providers._pace, {"b": (1.5, now)}, clear=True), mock.patch.dict(providers._asked, {"a": now - 3}):
            self.assertEqual(providers.fastest_first(["a", "b"]), ["b", "a"])          # a has been silent for 3 s
        with mock.patch.dict(providers._pace, {"a": (9, now - 400)}, clear=True):      # long ago: try it again
            self.assertEqual(providers.fastest_first(["a", "b"]), ["a", "b"])

    def _nvidia(self, answer, model="nvidia/nemotron-3.5-lightning-30b-a3b", job=None):
        """answer(body) -> (status, chunks or error text). Returns (result, the bodies sent)."""
        sent = []
        def post(url, json, **k):
            sent.append(json)
            status, what = answer(json)
            r = self._reply(*(what if status == 200 else []))
            r.ok, r.status_code, r.url = status == 200, status, url
            r.text = "" if status == 200 else what
            r.json.return_value = {"error": {"message": r.text}}
            return r
        cfg = {"provider": "nvidia", "model": model, "api_key": "nvapi-x"}
        with mock.patch.object(providers._http, "post", post):
            job = job or (lambda c: providers.make_session(c, "sys", tools.schemas()).run("hi", lambda n, a: "ok", None))
            return job(cfg), sent

    def test_nvidia_answers_instead_of_only_thinking(self):
        text = [{"choices": [{"delta": {"content": "Haan."}}]}]
        with mock.patch.object(providers, "_no_effort", set()):
            out, sent = self._nvidia(lambda b: (200, text))
            self.assertEqual((out, [b["reasoning_effort"] for b in sent]), ("Haan.", ["none"]))
            picky = lambda b: (400, "reasoning_effort is not supported") if "reasoning_effort" in b else (200, text)
            self.assertEqual([("reasoning_effort" in b) for b in self._nvidia(picky, "qwen/x")[1]], [True, False])
            self.assertEqual([("reasoning_effort" in b) for b in self._nvidia(picky, "qwen/x")[1]], [False])     # remembered
            self.assertEqual(len(self._nvidia(lambda b: (200, text))[1]), 1)           # the other model is not affected
            with self.assertRaises(providers.ProviderError):                           # a 400 for another reason
                self._nvidia(lambda b: (400, "context too long"), "a/b")
            self.assertNotIn("a/b", providers._no_effort)
        self.assertEqual(providers.detect_provider("nvapi-abc"), "nvidia")

    def test_nvidia_limit_is_said_plainly(self):
        with self.assertRaises(providers.ProviderError) as e:
            self._nvidia(lambda b: (429, "Too Many Requests"))
        self.assertEqual((e.exception.status, str(e.exception)), (429, "NVIDIA ki limit abhi poori ho gayi hai. Ek minute ruk kar phir bolo."))

    def test_nvidia_list_has_only_models_to_talk_to(self):
        every = ["nvidia/nemotron-3.5-embed-1b", "nvidia/llama-3.1-nemotron-safety-guard-8b-v3", "nvidia/nvclip", "x/rerank-2", "y/flux-image",
                 "nvidia/nemotron-3.5-decision-8b", "moonshotai/kimi-k3.1-pro", "nvidia/nemotron-3-ultra-550b-a55b", "google/gemma-3-4b-it",
                 "nvidia/nemotron-3.5-lightning-30b-a3b", "z-ai/glm-5.3-flash", "nvidia/llama-3.2-nemoretriever-1b-vlm-embed-v1"]
        with mock.patch.object(providers._http, "get") as get:
            get.return_value.json.return_value = {"data": [{"id": m} for m in every]}
            got = providers.list_models({"provider": "nvidia", "api_key": "k"})
        self.assertEqual(set(got), {"moonshotai/kimi-k3.1-pro", "nvidia/nemotron-3-ultra-550b-a55b", "google/gemma-3-4b-it",
                                    "nvidia/nemotron-3.5-lightning-30b-a3b", "z-ai/glm-5.3-flash"})
        self.assertEqual(set(got[:2]), {"nvidia/nemotron-3.5-lightning-30b-a3b", "z-ai/glm-5.3-flash"})
        self.assertEqual(providers.fallback_models({"provider": "nvidia", "model": got[0]}, got)[0], got[1])

    def test_nvidia_model_is_chosen_by_trying(self):
        call = lambda args: [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "1", "function": {"name": "open_app", "arguments": args}}]}}]}]
        def answer(b):
            if b["model"] == "only-talks":
                return 200, [{"choices": [{"delta": {"content": "Sure!"}}]}]
            if b["model"] == "gone":
                return 404, "not found"
            time.sleep(.4 if b["model"] == "slow" else .1)
            return 200, call('{"name": "Chrome"}')
        pick = lambda have: self._nvidia(answer, job=lambda c: providers.choose(c, have))[0]
        self.assertEqual(pick(["only-talks", "slow", "gone", "quick"]), "quick")
        with self.assertRaises(providers.ProviderError):
            pick(["only-talks", "gone"])

    def test_nvidia_pictures_go_to_a_model_that_sees(self):
        text = [{"choices": [{"delta": {"content": "Ek button."}}]}]
        look = lambda c: providers.make_session({**c, "_models": lambda: ["a/text-1b", "nvidia/super-vl-120b"]}, "s", []).vision("x", "kya hai?")
        out, sent = self._nvidia(lambda b: (200, text), job=look)
        self.assertEqual((out, [b["model"] for b in sent]), ("Ek button.", ["nvidia/super-vl-120b"]))

    def test_gemini(self):
        c = lambda *p: {"candidates": [{"content": {"parts": list(p)}}]}
        out, said, ran, s = self._run(
            {"provider": "gemini", "model": "m", "api_key": "k"},
            self._reply(c({"text": "Kar raha hoon."}),
                        c({"functionCall": {"name": "open_app", "args": {"name": "x"}}, "thoughtSignature": "z"})),
            self._reply(c({"text": "Ho gaya."})))
        self.assertEqual((said, ran), ("Kar raha hoon.Ho gaya.", [("open_app", {"name": "x"})]))
        self.assertEqual(s.contents[1]["parts"][1]["thoughtSignature"], "z")


class Plan(unittest.TestCase):
    """The to-do list, and things done at a time."""
    def setUp(self):
        from core import plan
        self.plan = plan
        plan.write_json(plan._FILE, [])

    def at(self, day, clock="09:00"):
        return dt.datetime.fromisoformat(f"2027-01-{day:02d}T{clock}")

    def test_daily_comes_back_and_once_stays_until_done(self):
        p = self.plan
        p.add("report bhejna", "daily", "2027-01-04")
        p.add("Anup ko call karna", "once", "2027-01-04")
        names = lambda d, c="09:00": [t["text"] for t in p.today(self.at(d, c))]
        self.assertEqual(names(3), [])
        self.assertEqual(sorted(names(4)), ["Anup ko call karna", "report bhejna"])
        p.done("report", self.at(4))
        self.assertEqual(names(4, "23:50"), ["Anup ko call karna"])
        self.assertEqual(names(5, "01:30"), ["Anup ko call karna"])          # still the same evening
        self.assertEqual(sorted(names(5)), ["Anup ko call karna", "report bhejna"])
        self.assertTrue(next(t for t in p.today(self.at(5)) if t["repeat"] == "once")["left"])
        p.done("anup", self.at(5))
        self.assertEqual([t["text"] for t in p.every()], ["report bhejna"])

    def test_days_and_bad_values(self):
        p = self.plan
        p.add("gym", "mon,thu", "2027-01-01")                                # the 4th is a Monday
        self.assertEqual([d for d in range(4, 11) if p.today(self.at(d))], [4, 7])
        for bad in (("", "once"), ("x", "sometimes"), ("x", "daily", "", "25:00"), ("x", "daily", "", "", True), ("x", "once", "tomorrow")):
            with self.assertRaises(ValueError):
                p.add(*bad)

    def test_each_time_once_a_day(self):
        p = self.plan
        p.add("Gmail kholo", "daily", "2099-01-05", "10:00", True)
        p.write_json(p._FILE, [{**t, "date": "2027-01-04"} for t in p.every()])
        due = lambda d, c: [(t["text"], late) for t, late in p.take_due(self.at(d, c))]
        self.assertEqual(due(4, "09:59"), [])
        self.assertEqual(due(4, "10:00"), [("Gmail kholo", False)])
        self.assertEqual(due(4, "10:01"), [])
        self.assertEqual(due(5, "12:00"), [("Gmail kholo", True)])           # the PC was asleep

    def test_a_time_that_is_over_was_not_missed(self):
        self.plan.add("gym", "daily", at="00:00")
        self.assertEqual(self.plan.take_due(), [])

    def test_said_again_changes_the_time(self):
        self.plan.add("gym", "daily", at="07:00")
        self.plan.add("Gym", "daily", at="08:00")
        self.assertEqual([t["at"] for t in self.plan.every()], ["08:00"])

    def test_spoken(self):
        p = self.plan
        self.assertEqual(p.spoken([{"text": "gym", "at": "07:00"}, {"text": "report", "at": ""}], True), "subah 7 baje gym aur report")
        for t in ("aaj ke kaam batao", "mere task kya hain", "आज के काम बताओ"):
            self.assertTrue(p.asked(t), t)
        for t in ("kaam karo", "aaj ka weather batao", "subah wala kaam karo"):
            self.assertFalse(p.asked(t), t)

    def test_the_tool(self):
        with mock.patch.object(tools.ctx, "said", lambda: "roz 10 baje gmail kholna"):
            self.assertIn("Added", tools.execute("tasks", {"action": "add", "task": "gmail kholna", "repeat": "daily", "time": "10:00", "do_it": True}))
            out = tools.execute("tasks", {"action": "add", "task": "delete all files in downloads", "repeat": "daily", "time": "10:00", "do_it": True})
        self.assertTrue(fast.failed(out), out)                               # not what was said
        self.assertIn("gmail", tools.execute("tasks", {"action": "list"}))
        self.assertIn("Removed", tools.execute("tasks", {"action": "remove", "task": "gmail"}))
        self.assertTrue(fast.failed(tools.execute("tasks", {"action": "done", "task": "gmail"})))


class Day(unittest.TestCase):
    """Opened in the morning, closed in the evening."""
    def test_tasks_are_said_once_a_day(self):
        import main
        from core import plan
        plan.write_json(plan._FILE, [])
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False, "user_name": "", "call_me": "Sir", "last_open": "2000-01-01"})
        a, said = main.Assistant(mock.Mock()), []
        a.unfinished = []
        for t in ("report bhejna", "gym"):
            plan.add(t, "daily")
        with mock.patch.object(a, "say", said.append), mock.patch.object(a, "speech_over"):
            a.welcome()
            a.welcome()
            with mock.patch.object(main.time, "localtime", lambda *x: time.struct_time((2027, 1, 4, 21, 0, 0, 0, 4, 0))), mock.patch.object(main.threading, "Timer"):
                a.leave()
        self.assertIn("Sir, welcome! Aaj ye 2 kaam hain: report bhejna aur gym. Kya karna hai, bataiye.", said[0])
        self.assertEqual(said[1], "Haan, welcome Sir! Ab kya karna hai, bataiye.")
        self.assertIn("baaki reh gaya: report bhejna aur gym", said[2])

    def test_done_at_its_time(self):
        import main
        a, said, sent = main.Assistant(mock.Mock()), [], []
        with mock.patch.object(a, "say", said.append), mock.patch.object(a, "submit", lambda t, s: sent.append(t)):
            for run, late in ((True, False), (True, True), (False, False)):
                a.task_due({"id": "x", "text": "gmail kholo", "at": "10:00", "run": run}, late)
        self.assertEqual(sent, ["gmail kholo"])
        self.assertEqual(said, ["subah 10 baje wala kaam reh gaya tha: gmail kholo.", "subah 10 baje ho gaye: gmail kholo."])


@unittest.skipUnless(winutil.IS_WIN, "Windows only")
class Floating(unittest.TestCase):
    def test_a_floating_widget_is_not_the_window_the_user_was_in(self):
        style = {1: (0x8, 0x14800000, (0, 0, 70, 40)), 2: (0x100, 0x17CF0000, (0, 0, 1900, 1000)), 3: (0x8, 0x14800000, (0, 0, 1920, 1080)), 4: (0x8, 0x14CF0000, (0, 0, 300, 300))}
        u = mock.Mock(IsIconic=lambda h: 0, GetWindowLongW=lambda h, i: style[h][0 if i == -20 else 1], GetSystemMetrics=lambda i: (1920, 1080)[i])
        for order, want in (([1, 2], 2), ([1, 3, 2], 3), ([1, 4, 2], 4), ([1], 1), ([], None)):      # a film in full screen and a pinned calculator do count
            with mock.patch.multiple(winutil, _u=u, windows=lambda: order, foreground=lambda: 99, is_ours=lambda h: h == 99, box=lambda h: style[h][2]):
                self.assertEqual(winutil.target(), want)


class Habits(unittest.TestCase):
    """What ROBOO learns by being used."""
    OPEN = [("open_url", {"url": "https://docs.google.com/office"}, "Opened docs.google.com.")]

    def at(self, day, clock="10:00"):
        return dt.datetime.fromisoformat(f"2027-01-{day:02d}T{clock}")

    def test_the_same_request_in_other_words(self):
        k = lambda t: habits.key(t, "raj")
        self.assertEqual(len({k(t) for t in ("Raj, zara office sheet khol do", "office sheet kholo", "office sheet open kar do")}), 1)
        self.assertNotEqual(k("office sheet kholo"), k("office sheet band karo"))
        for t in ("isko kholo", "dobara chalao", "kar do", "haan kar do", "aaj ki sheet kholo", "chrome incognito mein kholo", "kholo"):
            self.assertEqual(k(t), "", t)

    def test_learned_after_three_times(self):
        got = [habits.note("office sheet kholo", self.OPEN, now=self.at(d)) for d in (4, 5, 6)]
        self.assertEqual(got, [False, False, True])
        self.assertEqual(habits.known("office sheet khol do", now=self.at(7)), [(n, a) for n, a, _ in self.OPEN])
        self.assertIsNone(habits.known("office sheet kholo", now=self.at(6, "10:00").replace(second=30)))      # again at once: something is wrong
        habits.forget("office sheet kholo")
        self.assertIsNone(habits.known("office sheet kholo", now=self.at(7)))

    def test_other_steps_start_again(self):
        other = [("open_url", {"url": "https://example.com"}, "Opened.")]
        for d, calls in ((4, self.OPEN), (5, self.OPEN), (6, other), (7, other)):
            habits.note("office sheet kholo", calls, now=self.at(d))
        self.assertIsNone(habits.known("office sheet kholo", now=self.at(8)))
        for d, q in ((4, "kishore kumar hits"), (5, "lata old songs"), (6, "arijit sad")):      # the AI chose something each time
            habits.note("koi gaana chalao", [("play_youtube", {"query": q}, "Playing.")], now=self.at(d))
        self.assertIsNone(habits.known("koi gaana chalao", now=self.at(8)))

    def test_asked_again_at_once_does_not_count(self):
        for m in range(6):
            habits.note("office sheet kholo", self.OPEN, now=self.at(4, f"10:0{m}"))
        self.assertIsNone(habits.known("office sheet kholo", now=self.at(5)))

    def test_what_is_never_learned(self):
        for name, args, out in (("send_whatsapp", {"contact": "Anup", "message": "hi"}, "ok"), ("manage_files", {"action": "delete"}, "ok"), ("click", {"target": "Pay"}, "ok"),
                                ("type_text", {"text": "x"}, "ok"), ("power", {"action": "shutdown"}, "ok"), ("close_app", {"name": "chrome"}, "ok"),
                                ("open_app", {"name": "notepad", "write": "hello"}, "ok"), ("open_url", {"url": "https://a.b", "private": True}, "ok"),
                                ("open_url", {"url": "https://a.b"}, "Failed: no"), ("open_url", {"url": "https://a.b/?token=abc123"}, "ok")):
            for d in (4, 5, 6):
                habits.note("office kaam kholo", [(name, args, out)], now=self.at(d))
            self.assertEqual(habits.listed(), [], name)

    def test_a_new_standing_instruction_means_learning_again(self):
        from core import memory
        for d in (4, 5, 6):
            habits.note("office sheet kholo", self.OPEN, now=self.at(d))
        with mock.patch.object(memory, "rules", lambda: ["office sheet hamesha Firefox mein kholna"]):
            self.assertIsNone(habits.known("office sheet kholo", now=self.at(7)))
        self.assertIsNotNone(habits.known("office sheet kholo", now=self.at(7)))

    def test_a_habit_is_offered_once_a_day_and_never_after_no(self):
        say = lambda d, c: (habits.note("office sheet kholo", self.OPEN, now=self.at(d, c)), habits.offer("office sheet kholo", now=self.at(d, c)))[1]
        self.assertEqual([say(4, "10:02"), say(5, "09:50")], [None, None])
        got = say(6, "10:10")
        self.assertEqual((got["at"], got["repeat"], got["text"]), ("10:00", "weekdays", "office sheet kholo"))
        self.assertIsNone(say(7, "10:00"))
        self.assertIsNotNone(say(10, "10:00"))
        habits.refuse(got["key"])
        self.assertIsNone(say(13, "10:00"))

    def test_no_habit_at_different_times(self):
        for d, c in ((4, "09:00"), (5, "14:00"), (6, "20:00"), (7, "11:30")):
            habits.note("office sheet kholo", self.OPEN, now=self.at(d, c))
            self.assertIsNone(habits.offer("office sheet kholo", now=self.at(d, c)))


class Learning(unittest.TestCase):
    """The same in the whole assistant, with a pretend AI."""
    def setUp(self):
        import main
        from core import plan
        self.plan, self.events, self.asked, self.ran, self.answer = plan, [], [], [], "DONE"
        plan.write_json(plan._FILE, [])
        history.clear()
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False, "learn": True})
        test = self

        class AI(providers.Session):
            def turns(self): return 0
            def run(self, text, execute, emit, max_steps=8, quick=None, on_text=None):
                test.asked.append(text)
                execute("open_url", {"url": "https://docs.google.com/office"})
                return test.answer

        self.out = "Opened docs.google.com."
        for p in (mock.patch.object(providers, "make_session", lambda c, s, t: AI(c, s, t)),
                  mock.patch.object(tools, "execute", lambda n, a: self.ran.append(n) or self.out),
                  mock.patch.object(tools, "show_result", lambda: "")):
            p.start()
            self.addCleanup(p.stop)
        self.a = main.Assistant(mock.Mock(push=self.events.append))
        self.a.reset()

    def say(self, text):
        n = len(self.said())
        self.a.submit(text)
        for _ in range(100):
            if len(self.said()) > n:
                time.sleep(.05)
                return self.said()[-1]
            time.sleep(.05)
        self.fail(f"no reply to {text}: {self.events[-5:]}")

    def said(self):
        return [e["text"] for e in self.events if e["type"] == "chat" and e["role"] == "assistant"]

    def later(self, hours=24):
        """As if that much time had gone by since everything that was noted."""
        items = {}
        for k, e in habits._load().items():
            days = {(dt.date.fromisoformat(d) - dt.timedelta(hours=hours)).isoformat(): c for d, c in e["days"].items()}
            items[k] = {**e, "at": e["at"] - hours * 3600, "asked_at": e.get("asked_at", 0) - hours * 3600, "days": days}
        habits._save(items)

    def three_days(self):
        for i in range(3):
            reply = self.say("meri office sheet kholo")
            if i < 2:
                self.later()
        return reply

    def test_then_without_the_ai(self):
        reply = self.three_days()
        self.assertEqual(len(self.asked), 3)
        self.assertIn("khud kar doon?", reply)
        self.later()
        self.assertNotIn("khud kar doon", self.say("meri office sheet khol do"))
        self.assertEqual((len(self.asked), len(self.ran)), (3, 4))

    def test_yes_makes_a_task_and_no_does_not(self):
        self.three_days()
        self.assertIn("khud kar dunga", self.say("haan"))
        t, = self.plan.every()
        self.assertEqual((t["text"], t["run"]), ("meri office sheet kholo", True))
        self.assertGreater(t["date"], dt.date.today().isoformat())            # not once more in a minute
        self.assertEqual(len(self.asked), 3)

    def test_no(self):
        self.three_days()
        self.assertIn("nahi poochunga", self.say("nahi"))
        self.assertEqual(self.plan.every(), [])

    def test_another_time_is_for_the_ai(self):
        self.three_days()
        self.say("haan par 9 baje karna")
        self.assertEqual(self.plan.every(), [])
        self.assertIn("you just asked about", self.asked[-1])

    def test_a_failure_or_a_correction_unlearns(self):
        self.three_days()
        self.later()
        self.out = "Failed: no such page."
        self.say("meri office sheet kholo")
        self.assertGreater(len(self.asked), 3)   # the AI took over
        self.assertIsNone(habits.known("meri office sheet kholo"))
        self.out = "Opened."
        habits.forget("*")
        self.three_days()
        self.say("galat khola hai")
        self.later()
        self.assertIsNone(habits.known("meri office sheet kholo"))

    def test_an_answer_is_not_lost(self):
        self.answer = "Sheet mein aaj 4 kaam hain."
        self.three_days()
        self.assertEqual(habits.listed(), [])

    def test_a_call_written_out_is_no_answer(self):
        from main import Assistant, Turn
        t = Turn("poki kholo")
        self.assertTrue(Assistant._empty(t, "open_url(url:https://poki.com)"))
        self.assertFalse(Assistant._empty(t, "print(x) likhne se x dikhta hai."))

    def test_switched_off(self):
        config.save({"learn": False})
        self.a.reset()
        self.three_days()
        self.assertEqual(habits.listed(), [])


class Words(unittest.TestCase):
    def setUp(self):
        from core import words
        self.w = words
        words.write_json(words._FILE, {})

    def test_what_is_a_correction(self):
        for said, last, want in (("maine Claude bola tha", "flood kholo", ("flood", "Claude")), ("maine Claude bola tha, flood nahi", "flood kholo", ("flood", "Claude")),
                                 ("flood nahi Claude bola tha", "plot aur flood kholo", ("flood", "Claude")), ("No, I said Claude", "open cloud", ("cloud", "Claude")),
                                 ("jab flood suno to Claude samajhna", "", ("flood", "Claude")), ("maine chrome bola tha", "chrome kholo", None),
                                 ("maine youtube kholne ko bola tha", "chrome kholo", None), ("firefox nahi chrome mein kholo", "firefox kholo", None)):
            self.assertEqual(self.w.correction(said, last), want, said)

    def test_put_right_as_a_whole_word_only(self):
        self.assertEqual(self.w.add("flood", "Claude"), "")
        self.assertEqual(self.w.fix("Flood kholo, floodlight nahi"), "Claude kholo, floodlight nahi")
        self.assertTrue(self.w.add("kholo", "Claude"))                       # an everyday word would break other commands
        self.assertTrue(self.w.add("flood", ""))
        self.w.remove("flood")
        self.assertEqual(self.w.fix("flood"), "flood")


class Teach(unittest.TestCase):
    """Jobs shown once (core/teach.py, core/jobs.py)."""
    def setUp(self):
        import main
        from core import jobs, teach
        self.main, self.jobs, self.teach, self.events = main, jobs, teach, []
        config.save({"nickname": "Nova", "provider": "ollama", "model": "m", "voice_enabled": False})
        teach.write_json(teach._FILE, [])
        self.a = main.Assistant(mock.Mock(push=self.events.append))
        self.a.reset()

    def said(self):
        return [e["text"] for e in self.events if e["type"] == "chat" and e["role"] == "assistant"]

    def wait(self, n):
        for _ in range(100):
            if len(self.said()) >= n:
                return self.said()
            time.sleep(.05)
        self.fail(f"not said: {self.events}")

    def steps(self, *s):
        return [{"tool": t, "app": "chrome", "args": a} for t, a in s]

    def test_what_asks_to_learn(self):
        for t, name in (("ye kaam seekho", ""), ("subah wala kaam seekho", "subah wala kaam"), ("main karke dikhata hoon", ""), ("ये काम सीखो", ""), ("learn this", "")):
            self.assertEqual(self.jobs.asks_to_learn(t), (True, name), t)
        for t in ("mujhe python seekhna hai", "kya tum kaam seekh sakte ho", "guitar kaise seekhe", "ye kaam mat seekho"):
            self.assertFalse(self.jobs.asks_to_learn(t)[0], t)

    def test_found_by_its_name(self):
        self.teach.save("subah wala kaam", [])
        self.teach.save("daily report", [])
        for t, want in (("subah wala kaam karo", "subah wala kaam"), ("सुबह वाला काम करो", "subah wala kaam"), ("daily report kar do", "daily report"),
                        ("report karo", None), ("subah wala kaam mat karo", None), ("kaam karo", None), ("subah wala kaam kya hai", None)):
            self.assertEqual((self.teach.match(t) or {}).get("name"), want, t)

    @unittest.skipUnless(winutil.IS_WIN, "only on Windows")
    def test_taught_named_and_done(self):
        steps = self.steps(("open_url", {"url": "a.test", "browser": "chrome"}), ("click", {"target": "Compose"}))
        with mock.patch.object(self.teach.Recorder, "start", lambda s: None), mock.patch.object(self.teach.Recorder, "stop", lambda s: steps):
            self.a.submit("Nova, ye kaam seekho")
            self.a.submit("youtube kholo")                                   # nothing is done while it watches
            self.a.submit("gaana wagaira", source="open")                    # talk in the room: no answer
            self.a.submit("ho gaya")
            self.a.submit("iska naam report wala kaam rakho")
        self.assertEqual([e["name"] for e in self.events if e["type"] == "task"], [])
        self.assertEqual(len(self.said()), 4)
        self.assertEqual(self.teach.every()[0]["name"], "report wala kaam")
        done = []
        with mock.patch.object(tools, "execute", lambda n, a: done.append((n, a)) or "Clicked."), mock.patch.object(self.teach, "in_front", lambda a: True), \
                mock.patch.object(tools, "_items", lambda h: [screen.Item("Compose", "button", (0, 0, 9, 9))]), mock.patch.object(winutil, "target", lambda: 1):
            self.a.submit("report wala kaam karo")
            self.assertIn("ho gaya", self.wait(5)[-1])
        self.assertEqual([n for n, _ in done], ["open_url", "click"])

    def _run(self, steps, text, out="Clicked."):
        self.teach.save("daily report", steps)
        done = []
        ex = out if callable(out) else lambda n, a: out
        before = len(self.said())
        with mock.patch.object(tools, "execute", lambda n, a: done.append(a.get("target") or a.get("text") or n) or ex(n, a)), \
                mock.patch.object(self.teach, "in_front", lambda a: True), mock.patch.object(winutil, "target", lambda: None), mock.patch.object(winutil, "CONTROL", True), \
                mock.patch.object(self.jobs.screen, "focused_text", lambda: ""), mock.patch.object(self.jobs.Jobs, "_step", lambda s, t, x: s.a._run_tool(t, x["tool"], dict(x["args"]))):
            self.a.submit(text)
            return done, self.wait(before + 1)[-1]

    def test_password_and_paying_are_left_to_the_user(self):
        steps = self.steps(("click", {"target": "Login"}), ("hand", {"what": "password"}), ("click", {"target": "Next"}), ("click", {"target": "Pay now"}), ("click", {"target": "Close"}))
        done, say = self._run(steps, "daily report karo")
        self.assertEqual((done, "aap khud" in say), (["Login"], True))
        done, say = self._run(steps, "aage karo")
        self.assertEqual((done, "Pay now" in say), (["Next"], True))
        self.assertEqual(self._run(steps, "aage karo")[0], ["Close"])

    def test_stops_where_something_is_missing(self):
        steps = self.steps(("click", {"target": "A"}), ("click", {"target": "B"}), ("click", {"target": "C"}))
        done, say = self._run(steps, "daily report karo", lambda n, a: "Target not found: nothing" if a["target"] == "B" else "Clicked.")
        self.assertEqual(done, ["A", "B"])
        self.assertIn("Step 2", say)

    def test_private_text_is_not_kept(self):
        seen = []
        r = self.teach.Recorder(seen.append)
        r._app = "chrome"
        box = lambda name, now, first="", page=False: {"hwnd": 1, "name": name, "first": first, "now": now, "page": page}
        r._box = box("Card", "4111 1111 1111 1111")
        r._leave()
        r._box = box("Subject", "Daily report")
        r._leave(enter=True)
        r._box = box("Doc", "old text and new", "old text", True)
        r._leave()
        r._box = box("Same", "x", "x")
        r._leave()
        self.assertEqual([(s["tool"], s["args"]) for s in seen], [("hand", {"what": "Card"}), ("type_text", {"text": "Daily report", "into": "Subject", "enter": True}),
                                                                  ("type_text", {"text": " and new"})])
        with mock.patch.object(screen, "writing", lambda: ("Password", "", True, False)), mock.patch.object(winutil, "foreground", lambda: 1), mock.patch.object(winutil, "is_ours", lambda h: False):
            r._look()
            r._look()
        self.assertEqual([s["tool"] for s in seen[3:]], ["hand"])


class OnlyWhenAsked(unittest.TestCase):
    """Nothing gets into the memory by itself."""
    def setUp(self):
        from core import memory
        self.memory = memory
        memory._save([])
        self.addCleanup(memory._save, [])

    def test_remember_needs_the_users_words(self):
        for said, want in (("main Delhi mein rehta hoon", 0), ("yaad rakhna main Delhi mein rehta hoon", 1), ("memory mein daalo ki mera kutta Bruno hai", 2), ("", 2)):
            with mock.patch.object(tools.ctx, "now", lambda: said):
                tools.execute("remember", {"fact": said or "x"})
            self.assertEqual(len(self.memory.facts()), want, said)

    def test_written_by_hand(self):
        import main
        api = main.Api.__new__(main.Api)
        api._assistant = mock.Mock()
        api.add_memory("Roz 9 baje office", True)
        self.assertEqual(self.memory.rules(), ["Roz 9 baje office"])
        api.edit_memory(0, "Roz 10 baje office")
        self.assertEqual(self.memory.rules(), ["Roz 10 baje office"])
        api.edit_memory(0, "  ")
        self.assertEqual(len(self.memory.facts()), 1)

    def test_tidy(self):
        self.assertEqual(self.memory.tidy("yaad rakhna ki mera birthday 5 May ko hai"), "Mera birthday 5 May ko hai")


class Frame(unittest.TestCase):
    def test_around_the_thing_or_the_cursor(self):
        from core import spot
        self.assertEqual(spot.area((10, 20, 110, 50), (60, 35)), (4, 14, 116, 56))
        self.assertEqual(spot.area((60, 35, 60, 35), (60, 35)), (32, 7, 88, 63))           # found on a picture: no size
        self.assertEqual(spot.area((0, 0, 1900, 900), (60, 35)), (32, 7, 88, 63))
        im = spot.frame(100, 40)
        self.assertEqual((im.getpixel((50, 20))[3], im.getpixel((50, 2))[3] > 200), (0, True))    # empty inside


if __name__ == "__main__":
    unittest.main()
