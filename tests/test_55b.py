"""5.5.0 part 2: notifications (Apprise + desktop), tray, background watchlist checks, one copy."""
import os, sys, json, tempfile, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"

print("=== notification addresses ===")
class Hook(BaseHTTPRequestHandler):
    got = []
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        Hook.got.append((self.path, dict(self.headers), self.rfile.read(n)))
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), Hook); threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_port
check("several addresses, spaces or commas", mod.split_notify_urls(" a://x  b://y,c://z ") == ["a://x", "b://y", "c://z"])
sent, bad = mod.send_notifications(f"http://127.0.0.1:{port}/eme", "Erome Suite", "Finished: 3 album(s) done.")
path, headers, body = Hook.got[-1]
check("a self-hosted ntfy address keeps working exactly as before", sent == 1 and not bad and path == "/eme" and headers.get("Title") == "Erome Suite" and body == b"Finished: 3 album(s) done.", (sent, bad, Hook.got[-1:]))
Hook.got.clear()
sent, bad = mod.send_notifications(f"json://127.0.0.1:{port}/apprise-json  http://127.0.0.1:{port}/eme", "T", "M")
check("an Apprise address and an ntfy one in the same field both get it", sent == 2 and not bad and sorted(g[0] for g in Hook.got) == ["/apprise-json", "/eme"], (sent, bad, [g[0] for g in Hook.got]))
check("...Apprise sent its own format", any(g[0] == "/apprise-json" and b'"title": "T"' in g[2].replace(b'":"', b'": "') for g in Hook.got), Hook.got)
sent, bad = mod.send_notifications("garbage://nothing tgram://", "T", "M")
check("an address nobody understands is reported, not crashed on", sent == 0 and len(bad) == 2 and all("not an address" in b or "did not accept" in b for b in bad), bad)
sent, bad = mod.send_notifications("mailto://user:SECRETPW@example.invalid", "T", "M")
check("a failing address is reported without its password", sent == 0 and bad and "SECRETPW" not in " ".join(bad), bad)
sent, bad = mod.send_notifications(f"http://127.0.0.1:1/nothing-listens", "T", "M")
check("an unreachable ntfy address is reported", sent == 0 and bad and "could not reach" in bad[0], bad)
check("nothing set: nothing sent, nothing reported", mod.send_notifications("", "T", "M") == (0, []))
pover = "pover://Z9NAQUSERKEY0000@appcjp3fy5de2x5v92d87iw9t4w8bo/phone"
check("a Pushover address is named without its key or token", mod.notify_label(pover) == "pover://", mod.notify_label(pover))
check("a server address keeps its host name", mod.notify_label("https://ntfy.example.com/eme") == "https://ntfy.example.com"
      and mod.notify_label("gotify://push.example.com/TOKEN123") == "gotify://push.example.com")
import builtins
real_import = builtins.__import__
builtins.__import__ = lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n)) if n == "apprise" else real_import(n, *a, **k)
sent, bad = mod.send_notifications(pover, "T", "M")
no_apprise = not mod.apprise_available()
builtins.__import__ = real_import
check("without apprise: says how to install it, never shows the token", no_apprise and sent == 0 and bad
      and "python -m pip install apprise" in bad[0] and "appcjp3fy" not in bad[0] and "Z9NAQ" not in bad[0], bad)

print("=== desktop notifications ===")
calls = []
class P:
    def __init__(self, cmd, env=None, **k): calls.append((cmd, env, k))
real_popen = mod.subprocess.Popen; mod.subprocess.Popen = P
evil = 'Done"; rm -rf ~; echo "'
real_platform, real_which = mod.sys.platform, mod.shutil.which
for plat, exe in (("win32", "powershell.exe"), ("darwin", "osascript"), ("linux", "/usr/bin/notify-send")):
    calls.clear(); mod.sys.platform = plat; mod.shutil.which = lambda n: "/usr/bin/notify-send"
    ok = mod.desktop_notify("Erome Suite", evil)
    cmd, env, k = calls[0]
    script = " ".join(cmd)
    check(f"{plat}: uses {exe.split('/')[-1]}", ok and cmd[0] == exe, cmd)
    if plat != "linux":
        check(f"{plat}: the text travels in the environment, never in the command", evil not in script and env["EST_BODY"] == evil)
    else:
        check("linux: the text is a separate argument, no shell", cmd[-1] == evil and "shell" not in k)
mod.shutil.which = lambda n: None
calls.clear(); check("linux without notify-send: says it cannot", mod.desktop_notify("a", "b") is False and not calls)
mod.sys.platform, mod.shutil.which = real_platform, real_which
mod._DESKTOP_HOOK["fn"] = lambda t, m: calls.append(("tray", t, m)) or True
calls.clear(); mod.desktop_notify("T", "M")
check("while the tray icon is up, its own balloon is used", calls == [("tray", "T", "M")])
mod._DESKTOP_HOOK["fn"] = None
mod.subprocess.Popen = real_popen

print("=== tray icon ===")
img = mod.tray_image()
check("the icon is drawn in the app (no file to ship)", img.size == (64, 64) and img.getpixel((32, 32))[3] == 255)
check("a tray can be offered on this system", mod.Tray.available())

print("=== one copy at a time ===")
check("nothing open yet: this copy carries on", mod.hand_over_to_running_copy() is False)
shown = []
stop = mod.serve_instance(lambda: shown.append(1))
info = json.loads((mod.DATA_DIR / mod.INSTANCE_FILE).read_text())
check("the open copy leaves its address for later launches", info["port"] > 0 and len(info["token"]) == 32)
check("a second launch hands over and exits", mod.hand_over_to_running_copy() is True and shown == [1])
import socket
with socket.create_connection(("127.0.0.1", info["port"])) as c:
    c.sendall(b"wrongtoken show\n"); c.settimeout(2)
    try: reply = c.recv(10)
    except OSError: reply = b""
check("a request without the right token is ignored", shown == [1] and reply == b"", reply)
stop()
check("closing removes the address file", not (mod.DATA_DIR / mod.INSTANCE_FILE).exists())
mod.write_json_atomic(mod.DATA_DIR / mod.INSTANCE_FILE, info)   # left behind by a crash
check("a stale address file is not trusted", mod.hand_over_to_running_copy() is False)

print("=== in the window: background checks ===")
fake = start_fake(); patch_network(mod, fake)
for prof, ids in (("nightowl", ["NEWA0001", "NEWA0002"]), ("studio_k", ["OLDB0001"])):
    fake.pages[f"/www/{prof}"] = fake.listing_html(ids)
lib = tmp / "lib"; lib.mkdir()
(lib / mod.COMPLETED_NAME).write_text("OLDB0001\n")
mod.save_config({"out_dir": str(lib), "welcomed": True, "watchlist": {"nightowl": {}, "studio_k": {}}, "desktop_on_finish": True, "desktop_on_new": True, "discreet_notify": False, "ntfy_url": f"http://127.0.0.1:{port}/eme"})
import tkinter as tk
rt, _ = mod.make_root("darkly"); app = mod.App(rt)
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
def wait(cond, s=8):
    end = time.time() + s
    while time.time() < end:
        rt.update()
        if cond(): return True
        time.sleep(0.02)
    return False
desk = []; mod.desktop_notify = lambda t, m: desk.append(m) or True
check("desktop pop-ups are off unless turned on (shared computers)", mod.DEFAULT_SETTINGS["desktop_on_finish"] is False and mod.DEFAULT_SETTINGS["desktop_on_new"] is False)
starts = []; app.start = lambda: starts.append(1)
pump()
check("automatic checks are off by default", app.auto_check() is False and not app.listing)
app.autowatch_var.set("6"); pump(0.1)
Hook.got.clear()
check("on: the first check starts", app.auto_check() is True)
check("...finds the new albums, queues them and tells you", wait(lambda: desk) and "2 new album(s) from nightowl" in desk[0] and "Added to the queue" in desk[0], desk)
check("...on the phone too", wait(lambda: Hook.got) and b"2 new album(s)" in Hook.got[-1][2])
check("...queued, the one you already have left out", mod.album_url_for("NEWA0001") in app.rows and mod.album_url_for("OLDB0001") not in app.rows)
check("not downloading by itself unless asked", starts == [])
check("not due again for 6 hours", app.auto_check() is False)
desk.clear(); app.cfg["watch_auto_at"] = 0; app.autodl_var.set(True)
fake.pages["/www/nightowl"] = fake.listing_html(["NEWA0001", "NEWA0002", "NEWA0003"])
check("due again: it runs", app.auto_check() is True)
check("...with auto-download on, it starts downloading", wait(lambda: starts) and "Downloading now" in desk[0], (starts, desk))
desk.clear(); app.cfg["watch_auto_at"] = 0; starts.clear()
check("nothing new: no notification at all", app.auto_check() and wait(lambda: not app.listing.is_alive()) and (pump(0.3) or True) and desk == [] and starts == [], desk)
app.desk_watch_var.set(False); fake.pages["/www/studio_k"] = fake.listing_html(["OLDB0001", "OLDB0009"]); Hook.got.clear()
app.auto_check(force=True); wait(lambda: Hook.got, 6); pump(0.3)
check("desktop pop-up switched off: only the phone gets it", desk == [] and Hook.got and b"studio_k" in Hook.got[-1][2], (desk, Hook.got[-1:]))
app.desk_watch_var.set(True)

print("=== in the window: finished downloads ===")
desk.clear(); Hook.got.clear()
app._on_done({"files": 3, "albums_done": 1}, False, False); wait(lambda: Hook.got, 4)
check("finished: desktop notification and phone", desk and "Finished" in desk[0] and Hook.got and b"Finished" in Hook.got[-1][2], (desk, Hook.got))
desk.clear(); Hook.got.clear()
app._on_done({"files": 1}, True, False); pump(0.5)
check("stopped by you: no notification", desk == [] and Hook.got == [])
app.desk_done_var.set(False); app._on_done({"files": 1}, False, False); wait(lambda: Hook.got, 4)
check("desktop switched off: phone only", desk == [] and Hook.got)

print("=== discreet wording ===")
check("on by default", mod.DEFAULT_SETTINGS["discreet_notify"] is True)
titles = []; mod.desktop_notify = lambda t, m: titles.append(t) or desk.append(m) or True
app.discreet_var.set(True); app.desk_done_var.set(True); desk.clear(); Hook.got.clear()
app._on_done({"files": 3, "albums_done": 1, "failed": 1, "dead": 2}, False, False); wait(lambda: Hook.got, 4); pump(0.2)
check("finished: counts only, on the desktop and the phone", desk == ["Downloads finished: 3 new file(s), 1 failed."]
      and Hook.got and Hook.got[-1][2] == b"Downloads finished: 3 new file(s), 1 failed.", (desk, Hook.got[-1:]))
check("...under a plain title", titles == ["Downloads"] and Hook.got[-1][1].get("Title") == "Downloads", (titles, Hook.got[-1][1].get("Title")))
desk.clear(); Hook.got.clear(); app._on_done({"files": 0}, False, True); wait(lambda: Hook.got, 4)
check("disk full: says so plainly", desk == ["Downloads stopped: the disk is full."], desk)
desk.clear(); Hook.got.clear(); app._watch_hits = ["Some explicit title (2)"]; app._on_done({"files": 2}, False, False); wait(lambda: len(Hook.got) >= 2, 4); pump(0.2)
check("watched albums: how many, never which", "New files in 1 watched album(s)." in desk and not any(b"explicit" in g[2] for g in Hook.got) and not any("explicit" in m for m in desk), (desk, Hook.got))
check("the window's own log still has the details", "Some explicit title" in app.log_text.get("1.0", "end"))
check("the tray icon goes by the plain title too", app.tray.title() == "Downloads")
app.discreet_var.set(False)
check("...and by the app's name with it off", app.tray.title() == mod.APP_NAME)
mod.desktop_notify = lambda t, m: desk.append(m) or True

print("=== discreet: nothing pops up on this computer when the desktop ones are off ===")
app.desk_done_var.set(False); app.desk_watch_var.set(False); desk.clear(); Hook.got.clear()
app.test_ntfy(); wait(lambda: Hook.got, 4); pump(0.2)
check("Test with both off: phone only, no pop-up", desk == [] and Hook.got, (desk, Hook.got))
app.cfg.pop("told_hidden", None); real_start = app.tray.start; app.tray.start = lambda: True
app.hide_window(); pump(0.3); app.tray.start = real_start
check("closing to the tray: no 'still running' pop-up either", desk == [] and "Still running in the background" in app.log_text.get("1.0", "end"), desk)
app.show_window(); pump(0.2); app.cfg.pop("told_hidden", None)
app.desk_watch_var.set(True)

print("=== in the window: close to the background ===")
check("Keep running is off by default", app.tray_var.get() is False)
app.tray_var.set(True)
started = []
app.tray.start = lambda: started.append(1) or True
app.on_close(); pump(0.3)
check("with it on, closing hides the window instead of quitting", rt.winfo_exists() and rt.state() == "withdrawn" and started == [1], rt.state())
check("...and says so, once", any("Still running in the background" in m for m in desk) and "Still running in the background" in app.log_text.get("1.0", "end"))
app.q.put(("call", app._tray_action, ("show",))); pump(0.4)
check("tray Show brings it back", rt.state() == "normal")
app.tray.start = lambda: False
iconified = []; real_iconify = rt.iconify; rt.iconify = lambda: iconified.append(1)
app.on_close(); pump(0.3); rt.iconify = real_iconify
# (the test display has no window manager, so ask what was done, not what the WM did)
check("no tray available: it minimizes instead of vanishing", iconified == [1] and rt.state() != "withdrawn", rt.state())
check("...and says why there is no tray icon", "Minimized to the taskbar: there is no tray icon" in app.log_text.get("1.0", "end"))
real_avail = mod.Tray.available; mod.Tray.available = staticmethod(lambda: False)
app.show_window(); pump(0.1); rt.iconify = lambda: None
app.on_close(); pump(0.2); rt.iconify = real_iconify; mod.Tray.available = real_avail
check("without pystray it says how to get the tray icon", "python -m pip install pystray" in app.log_text.get("1.0", "end"))
app.show_window(); pump(0.2)
saved = json.loads(mod.CONFIG_PATH.read_text())
check("the new settings are saved", saved["keep_running"] is True and saved["watch_every_hours"] == 6 and saved["watch_auto_download"] is True and saved["desktop_on_finish"] is False)
app.q.put(("call", app._tray_action, ("quit",))); pump(0.8)
try: alive = rt.winfo_exists()
except tk.TclError: alive = False
check("tray Quit really quits", not alive)
check.done()
