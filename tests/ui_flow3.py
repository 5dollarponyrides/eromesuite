"""Third UI pass: in-app login, session renewal, userscript hand-off, schedule card."""
import os, sys, json, tempfile, time, shutil
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
mod.find_cdp_browser = lambda: None   # this test covers the built-in form; the browser path has its own tests
tmp = Path(tempfile.mkdtemp()); lib = tmp / "erome"
mod.CONFIG_PATH = tmp / "cfg.json"
mod.save_config({"out_dir": str(lib), "file_delay": 0, "album_delay": 0, "watch_clipboard": True})
asked = []
mod.messagebox.askyesno = lambda *a, **k: (asked.append(a[0]), True)[1]
mod.messagebox.showinfo = lambda *a, **k: asked.append("info:" + str(a[1])[:50])
opened = []; mod.open_path = lambda p: (opened.append(str(p)), True)[1]
mod.SECRETS_AVAILABLE = True; mod._dpapi = lambda data, encrypt: data[::-1]
fake.login = {"user": "me@x.io", "password": "s3cret", "captcha": None, "script": False}
fake.pages["/www/user/liked?page=1"] = fake.listing_html(["LIKE0001"])
fake.pages["/www/user/liked?page=2"] = fake.listing_html([])
fake.pages["/www/user/liked"] = fake.listing_html(["LIKE0001"])
fake.files["/v5/900/LIKE0001/k_720p.mp4"] = os.urandom(20_000)
fake.pages["/www/a/LIKE0001"] = fake.album_html("Liked one", "u1", videos=[{"sources": [("https://v5.erome.com/900/LIKE0001/k_720p.mp4", 720)]}])

import tkinter as tk
from tkinter import ttk
root = mod.tb.Window(themename="darkly") if mod.HAS_TB else tk.Tk()
app = mod.App(root); root.geometry("1160x860+0+0")
def pump(s=0.2):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
def wait(cond, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if cond(): return True
        time.sleep(0.01)
    return False
logtext = lambda: app.log_text.get("1.0", "end")
def widgets(w, cls):
    out = []
    for c in w.winfo_children():
        if c.winfo_class() == cls: out.append(c)
        out += widgets(c, cls)
    return out
def dialog(): return app._login_win if app._login_win is not None and app._login_win.winfo_exists() else None
def button(win, text): return [b for b in widgets(win, "TButton") if b.cget("text") == text][0]
def shot(win, path):
    from PIL import ImageGrab
    root.update(); x, y = win.winfo_rootx(), win.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + win.winfo_width(), y + win.winfo_height())).save(path)
U = mod.album_url_for

print("=== liked fetch while logged out opens the login dialog ===")
app.fetch_liked()
check("dialog appears by itself", wait(lambda: dialog() is not None), logtext()[-300:])
win = dialog(); go = button(win, "Log in")
check("Log in enables once the form has loaded", wait(lambda: str(go.cget("state")) == "normal"))
entries = widgets(win, "TEntry")
entries[0].insert(0, "me@x.io"); entries[1].insert(0, "wrong"); go.invoke()
check("wrong password: stays open with the site's message", wait(lambda: any("credentials" in l.cget("text") for l in widgets(win, "TLabel"))), [l.cget("text") for l in widgets(win, "TLabel")])
check("form reloaded for another try", wait(lambda: str(go.cget("state")) == "normal"))
if len(sys.argv) > 1: shot(win, sys.argv[1])
entries[1].insert(0, "s3cret")
[c for c in widgets(win, "TCheckbutton")][0].invoke()      # Remember my password
go.invoke()
check("right password: dialog closes", wait(lambda: dialog() is None))
check("pill turns green", app._login_state is True)
check("liked fetch re-ran by itself and queued the album", wait(lambda: U("LIKE0001") in app.rows), list(app.rows))
cfg = json.loads(mod.CONFIG_PATH.read_text())
check("session cookie saved", "sess=" in cfg.get("saved_cookie", ""), cfg.get("saved_cookie"))
check("password stored only as an encrypted blob", cfg.get("login_secret") and "s3cret" not in json.dumps(cfg), cfg.get("login_secret"))
check("settings note reflects it", "remembered" in app.login_note.cget("text"), app.login_note.cget("text"))

print("=== session expires later: renewed silently ===")
wait(lambda: not app.listing.is_alive()); pump(0.6); app.clear_queue(); fake.sessions.clear(); fake.posts.clear()
app.fetch_liked()
check("album queued again with no dialog", wait(lambda: U("LIKE0001") in app.rows) and dialog() is None, logtext()[-400:])
check("exactly one automatic login happened", len(fake.posts) == 1, fake.posts)
check("log explains what happened", "Logged in again automatically" in logtext())

print("=== captcha: shown in the dialog ===")
wait(lambda: not app.listing.is_alive()); pump(0.6); fake.login["captcha"] = "AB12"; fake.sessions.clear()
app._relogin_at = time.monotonic()           # as if auto login was just tried
app.fetch_liked(); wait(lambda: dialog() is not None)
win = dialog(); go = button(win, "Log in"); wait(lambda: str(go.cget("state")) == "normal")
entries = widgets(win, "TEntry")
check("captcha entry appeared", len(entries) == 3, len(entries))
check("username prefilled from last time", entries[0].get() == "me@x.io")
if len(sys.argv) > 2: shot(win, sys.argv[2])
entries[1].insert(0, "s3cret"); entries[2].insert(0, "AB12"); go.invoke()
check("captcha login succeeds", wait(lambda: dialog() is None and app._login_state is True))
fake.login["captcha"] = None

print("=== userscript hand-off through the clipboard ===")
wait(lambda: not app.listing.is_alive()); pump(0.6); app.clear_queue(); pump(1.2)
good = "sess=" + next(iter(fake.sessions))
app.cookie_var.set(""); app._set_login_pill(None)
root.clipboard_clear(); root.clipboard_append(mod.COOKIE_MARKER + good)
check("a working login from the userscript is adopted", wait(lambda: app.cookie_var.get() == good and app._login_state is True, 6), (app.cookie_var.get(), logtext()[-300:]))
check("it was not mistaken for album links", len(app.rows) == 0)
try: clip = root.clipboard_get()
except tk.TclError: clip = ""
check("cookie wiped from the clipboard", good not in clip, clip)
pump(1.2); root.clipboard_clear(); root.clipboard_append(mod.COOKIE_MARKER + "foo=bar")
check("a useless cookie is rejected with an explanation", wait(lambda: "HttpOnly" in logtext(), 6) and app.cookie_var.get() == good)
pump(1.2); root.clipboard_clear(); root.clipboard_append("https://www.erome.com/a/DKEY0001\nhttps://www.erome.com/a/DKEY0002")
check("D / Shift+D output from the userscript is queued", wait(lambda: len(app.rows) == 2, 6), list(app.rows))

print("=== forget, schedule card, play ===")
app.forget_login()
cfg = json.loads(mod.CONFIG_PATH.read_text())
check("forget removes cookie and password", "saved_cookie" not in cfg and "login_secret" not in cfg, list(cfg))
app.sched_var.set("25:99"); app.schedule_create()
check("bad time rejected", any("3:30 pm" in a for a in asked), asked)
installed = []
mod.schedule_install = lambda when, argv: installed.append((when, argv)) or (True, "cron", "")
app.sched_var.set("03:30"); app.schedule_create()
end = time.time() + 5
while time.time() < end and not installed: pump(0.1)
pump(0.3)
check("off Windows it uses this system's own scheduler", installed == [("03:30", mod.headless_command() + ["--run"])] and "uses cron" in logtext(), (installed, logtext()[-300:]))
mod.schedule_install = lambda when, argv: (False, "", "no scheduler here")
app.schedule_create(); pump(1.0)
check("...and when it cannot, it says why and shows the command", "no scheduler here" in logtext() and "--run" in logtext())
calls = []; mod.sys.platform, real = "win32", mod.sys.platform
mod.schtasks = lambda *a: (calls.append(a), (0, "SUCCESS"))[1]
app.schedule_create(); wait(lambda: not app.task.is_alive() and "Scheduled: every day at 03:30" in logtext())
mod.sys.platform = real
check("on Windows it calls schtasks with a daily trigger and --run", calls and calls[0][:6] == ("/Create", "/F", "/SC", "DAILY", "/ST", "03:30") and calls[0][-1].endswith('--run') and '"' in calls[0][-1], calls)
check("schedule remembered in the config", json.loads(mod.CONFIG_PATH.read_text()).get("schedule_time") == "03:30")
app.clear_queue(); app.add_urls([U("LIKE0001")]); app.start(); wait(lambda: not app.worker.is_alive() and app.rows[U("LIKE0001")]["state"] == "done")
app.nb.select(1); wait(lambda: len(app.lib_albums) == 1); app.lib_tree.selection_set(app.lib_tree.get_children()[0]); app.lib_play()
check("Play opens the album's first video", opened and opened[-1].endswith("k_720p.mp4"), opened)
if len(sys.argv) > 3:
    app.nb.select(4); pump(0.4)
    from PIL import ImageGrab
    ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())).save(sys.argv[3])
    app.nb.select(5); pump(0.4)
    ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())).save(sys.argv[3].replace(".png", "_settings.png"))
bad = [l for l in logtext().splitlines() if "Internal error" in l or "FATAL" in l]
check("no internal errors were logged during the whole session", not bad, bad)
app.on_close()
shutil.rmtree(tmp); check.done()
