"""5.4.0: update notice, crash log, diagnostics, browser ID, first-run welcome."""
import os, sys, json, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app, Checker
check = Checker(); mod = load_app()
STAGE = os.environ.get("T54_STAGE", "")
tmp = Path(os.environ.get("T54_TMP") or tempfile.mkdtemp())
mod.DATA_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"

# ---------------------------------------------------------------- fake GitHub
class GH(BaseHTTPRequestHandler):
    reply = (200, {"tag_name": "v9.9.9", "html_url": "https://evil.example/x"}); hits = []
    def do_GET(self):
        GH.hits.append((self.path, dict(self.headers)))
        code, body = GH.reply
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def log_message(self, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), GH); threading.Thread(target=srv.serve_forever, daemon=True).start()
mod.GITHUB_API = f"http://127.0.0.1:{srv.server_port}"

home = str(Path.home())
chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
if not STAGE:
    print("=== versions ===")
    check("v5.4.1 is newer than 5.4.0", mod.is_newer("v5.4.1", "5.4.0"))
    check("5.10.0 is newer than 5.9.3 (numbers, not text)", mod.is_newer("5.10.0", "5.9.3"))
    check("the same version is not newer", not mod.is_newer("v5.4.0", "5.4.0") and not mod.is_newer("5.4", "5.4.0"))
    check("an older one is not newer", not mod.is_newer("v5.3.9", "5.4.0"))
    check("junk is not newer", not mod.is_newer("latest", "5.4.0") and not mod.is_newer("", "5.4.0") and not mod.is_newer(None, "5.4.0"))
    check("a -beta suffix is ignored", mod.version_tuple("v6.0.0-beta2") == (6, 0, 0))

    print("=== where releases live ===")
    mod.UPDATE_REPO = ""
    check("from source with nothing set: no repository, so no checks", mod.update_repo() == "")
    meipass = tmp / "bundle"; meipass.mkdir(); (meipass / "build_info.json").write_text(json.dumps({"repo": "someone/erome-suite"}))
    sys._MEIPASS = str(meipass)
    check("a packaged build reads it from build_info.json", mod.update_repo() == "someone/erome-suite", mod.update_repo())
    (meipass / "build_info.json").write_text(json.dumps({"repo": "https://evil.example/x?y"}))
    check("anything that is not owner/name is refused", mod.update_repo() == "")
    (meipass / "build_info.json").write_text("not json")
    check("a damaged build_info.json is ignored", mod.update_repo() == "")
    del sys._MEIPASS
    mod.UPDATE_REPO = "someone/erome-suite"
    check("the constant works when running from source", mod.update_repo() == "someone/erome-suite")
    check("the download link is built here, never taken from the reply",
          mod.releases_url("someone/erome-suite") == "https://github.com/someone/erome-suite/releases/latest")

    print("=== asking GitHub ===")
    check("a published release is found", mod.latest_release("someone/erome-suite") == "v9.9.9")
    path, headers = GH.hits[-1]
    check("the right address is asked", path == "/repos/someone/erome-suite/releases/latest", path)
    sent = " ".join(f"{k}={v}" for k, v in headers.items()).lower()
    check("nothing personal is sent (no cookie, no erome, no home path)",
          "cookie" not in sent and "erome.com" not in sent and str(Path.home()).lower() not in sent, sent)
    GH.reply = (404, {"message": "Not Found"})
    check("no releases yet, or a private repository: None, no error", mod.latest_release("someone/erome-suite") is None)
    GH.reply = (200, {"tag_name": "nightly"})
    check("a tag that is not a version is ignored", mod.latest_release("someone/erome-suite") is None)
    GH.reply = (403, {"message": "rate limit"})
    try: mod.latest_release("someone/erome-suite"); raised = False
    except mod.requests.RequestException: raised = True
    check("a GitHub error is raised to the caller", raised)

    print("=== masking ===")
    home = str(Path.home())
    t = mod.scrub(f"File \"{home}/app/erome_suite.pyw\", line 5\nerome_session=abc123DEF; erome_remember_8e9=zzz; XSRF-TOKEN=qqq\nSaved session: yes")
    check("the home folder is masked", home not in t and "~/app/erome_suite.pyw" in t, t)
    check("cookie values are masked, names kept", "abc123DEF" not in t and "zzz" not in t and "qqq" not in t and "erome_session=<hidden>" in t, t)
    check("ordinary text is left alone", "Saved session: yes" in t)

    print("=== crash log ===")
    def boom():
        try: raise ValueError("bad thing in " + home)
        except ValueError as e: return type(e), e, e.__traceback__
    s1, first1 = mod.record_crash("test", *boom())
    check("an error is written to crash.log", mod.CRASH_LOG.exists() and "ValueError" in mod.CRASH_LOG.read_text() and "Traceback" in mod.CRASH_LOG.read_text())
    check("first time is flagged, summary is masked", first1 and home not in s1 and home not in mod.CRASH_LOG.read_text(), s1)
    for _ in range(10): _, again = mod.record_crash("test", *boom())
    check("the same error repeating is written 3 times at most", mod.CRASH_LOG.read_text().count("--- ") == 3 and not again, mod.CRASH_LOG.read_text().count("--- "))
    mod.CRASH_LOG.write_text("x" * (mod.CRASH_LOG_MAX + 5000)); mod._crash_seen.clear()
    mod.record_crash("test", *boom())
    check("an oversized crash.log is trimmed, newest kept", mod.CRASH_LOG.stat().st_size < mod.CRASH_LOG_MAX and "ValueError" in mod.CRASH_LOG.read_text(), mod.CRASH_LOG.stat().st_size)
    mod.CRASH_LOG.unlink(); mod._crash_seen.clear()
    old_hooks = sys.excepthook, threading.excepthook
    told = []
    mod.install_crash_hooks(told.append)
    th = threading.Thread(target=lambda: {}["missing"], name="worker-7"); th.start(); th.join()
    check("an error in a background thread is recorded", "KeyError" in mod.CRASH_LOG.read_text() and "worker-7" in mod.CRASH_LOG.read_text())
    check("...and reported once", len(told) == 1 and "KeyError" in told[0], told)
    th = threading.Thread(target=lambda: sys.exit(0)); th.start(); th.join()
    check("a normal exit is not treated as a crash", len(told) == 1)
    sys.excepthook, threading.excepthook = old_hooks

    print("=== browser ID ===")
    d = mod.default_user_agent()
    check("the default is a current Firefox, not the 2024 one", "Firefox/160.0" in d and "127" not in d, d)
    check("...for the OS it runs on", "Linux" in d, d)
    chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    check("a login browser's ID is used for new sessions", mod.set_user_agent(chrome) == chrome and mod.bare_session().headers["User-Agent"] == chrome)
    check("junk falls back to the default", mod.set_user_agent("curl/8\r\nX-Evil: 1") == d and mod.set_user_agent("x" * 500) == d)
    check("a headless browser's ID is not adopted", mod.set_user_agent(chrome.replace("Chrome/", "HeadlessChrome/")) == d)
    check("empty means default", mod.set_user_agent("") == d and mod.make_session().headers["User-Agent"] == d)

    print("=== diagnostics text ===")
    cfg = {"out_dir": str(tmp / "lib"), "saved_cookie": "erome_session=SECRETCOOKIE", "login_secret": "ENCRYPTEDPW", "login_user": "mylogin",
           "ntfy_url": "https://ntfy.example/private-topic", "watchlist": {"someprofile": {}}, "queue": [["https://www.erome.com/a/AbCd1234", "A title", "up"]],
           "parallel": 2, "theme": "darkly", "cookie_user_agent": chrome}
    text = mod.diagnostics(cfg, f"12:00:00  Saved to {home}/Downloads/x.mp4")
    check("it names the version and system", mod.VERSION in text and "Python" in text and "System:" in text, text[:200])
    leaks = [w for w in ("SECRETCOOKIE", "ENCRYPTEDPW", "mylogin", "private-topic", "someprofile", "AbCd1234", home) if w in text]
    check("no cookie, password, user, notification address, watchlist, queue or home path", not leaks, leaks)
    check("safe settings and counts are there", "parallel=2" in text and "Queue: 1 album(s)" in text and "Watchlist: 1 profile(s)" in text, text)
    check("recent errors and activity are included", "ValueError" not in text and "KeyError" in text and "~/Downloads/x.mp4" in text, text[-400:])

import tkinter as tk
def pump(root, s=0.3):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
def tops(root): return [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
def texts(w):
    out = []
    for c in w.winfo_children():
        try: out.append(str(c.cget("text")))
        except tk.TclError: pass
        out += texts(c)
    return out
def button(w, label):
    for c in w.winfo_children():
        try:
            if c.winfo_class() in ("TButton", "Button") and c.cget("text") == label: return c
        except tk.TclError: pass
        found = button(c, label)
        if found: return found

if STAGE == "A":
    print("=== brand-new user ===")
    mod.UPDATE_REPO = ""
    check("no settings file yet", not mod.CONFIG_PATH.exists())
    root, _ = mod.make_root("darkly"); app = mod.App(root); pump(root)
    opened = []; app.open_login = lambda *a, **k: opened.append(1)
    check("building the window alone shows no dialog (the build self-test relies on this)", not tops(root))
    app.first_run(); pump(root)
    w = tops(root)
    check("first launch shows the welcome", len(w) == 1 and "Welcome" in w[0].title(), [x.title() for x in w])
    body = " ".join(texts(w[0]))
    check("it says 18+, not affiliated, and where settings are kept", "18+" in body and "not affiliated" in body and str(mod.DATA_DIR) in body, body)
    check("the library defaults to a folder in Downloads", "Downloads" in app.out_var.get(), app.out_var.get())
    app.out_var.set(str(tmp / "my library"))
    button(w[0], "Start without logging in").invoke(); pump(root)
    saved = json.loads(mod.CONFIG_PATH.read_text())
    check("choosing 'Start without logging in' closes it and saves the folder", not tops(root) and saved.get("welcomed") is True and saved.get("out_dir") == str(tmp / "my library"), saved)
    check("...and does not open the login", not opened)
    app.first_run(); pump(root)
    check("it never comes back", not tops(root))
    root.destroy()
    check.done()

if STAGE == "B":
    if mod.CONFIG_PATH.exists(): mod.CONFIG_PATH.unlink()
    root, _ = mod.make_root("darkly"); app = mod.App(root); pump(root)
    opened = []; app.open_login = lambda *a, **k: opened.append(1)
    app.first_run(); pump(root)
    button(tops(root)[0], "Log in now").invoke(); pump(root)
    check("'Log in now' closes the welcome and opens the login", opened == [1] and not tops(root))
    root.destroy()

    check.done()

if STAGE == "C":
    print("=== existing user (settings carried over from 5.3) ===")
    mod.save_config({"out_dir": str(tmp / "lib"), "parallel": 2})
    root, _ = mod.make_root("darkly"); app = mod.App(root); pump(root)
    app.first_run(); pump(root, 0.8)
    check("no welcome for someone who already has settings", not tops(root))
    check("...and it is remembered as done", json.loads(mod.CONFIG_PATH.read_text()).get("welcomed") is True)

    print("=== update notice ===")
    mod.UPDATE_REPO = ""       # the shipped default names the real repository
    GH.hits.clear(); GH.reply = (200, {"tag_name": "v9.9.9"})
    app.start_update_check(); pump(root, 0.6)
    check("with no repository known, nothing is asked", not GH.hits and app._banner is None)
    mod.UPDATE_REPO = "someone/erome-suite"
    app.updates_var.set(False); app.start_update_check(); pump(root, 0.6)
    check("with the setting off, nothing is asked", not GH.hits and app._banner is None)
    app.updates_var.set(True); app.start_update_check(); pump(root, 1.0)
    check("a newer release shows the bar under the header", app._banner is not None and any("9.9.9" in t for t in texts(app._banner)), GH.hits)
    check("...above the tabs, not at the bottom", app._banner is not None and app._banner.winfo_y() < app.paned.winfo_y())
    check("the result is remembered", app.cfg.get("update_latest") == "v9.9.9" and app.cfg.get("update_checked_at"))
    n = len(GH.hits); app._hide_update()
    app.start_update_check(); pump(root, 0.6)
    check("a second launch the same day does not ask again, but still shows it", len(GH.hits) == n and app._banner is not None, (len(GH.hits), n))
    opened_urls = []; real_open = mod.webbrowser.open; mod.webbrowser.open = lambda u: opened_urls.append(u)
    button(app._banner, "Get it").invoke()
    check("'Get it' opens the releases page on github.com", opened_urls == ["https://github.com/someone/erome-suite/releases/latest"], opened_urls)
    mod.webbrowser.open = real_open
    button(app._banner, "Skip this version").invoke(); pump(root)
    check("'Skip this version' hides it and remembers", app._banner is None and json.loads(mod.CONFIG_PATH.read_text()).get("update_skipped") == "v9.9.9")
    app.start_update_check(); pump(root, 0.6)
    check("a skipped version does not nag", app._banner is None)
    app.start_update_check(force=True); pump(root, 1.0)
    check("'Check now' still shows it", app._banner is not None)
    app._hide_update()
    GH.reply = (200, {"tag_name": "v" + mod.VERSION}); app.start_update_check(force=True); pump(root, 1.0)
    log = app.log_text.get("1.0", "end")
    check("'Check now' on the newest version says so", "You have the newest version" in log and app._banner is None)
    GH.reply = (500, {}); app.cfg["update_checked_at"] = 0; app.start_update_check(); pump(root, 1.0)
    check("an automatic check that fails stays quiet", "Could not check for updates" not in app.log_text.get("1.0", "end"))
    app.start_update_check(force=True); pump(root, 1.0)
    check("a failed 'Check now' says why", "Could not check for updates" in app.log_text.get("1.0", "end"))

    print("=== an unexpected error in the window ===")
    if mod.CRASH_LOG.exists(): mod.CRASH_LOG.unlink()
    mod._crash_seen.clear()
    root.after(0, lambda: 1 / 0); pump(root, 0.5)
    check("it lands in crash.log", mod.CRASH_LOG.exists() and "ZeroDivisionError" in mod.CRASH_LOG.read_text())
    check("the activity log says so and points to Copy diagnostics", "Something went wrong: ZeroDivisionError" in app.log_text.get("1.0", "end") and "Copy diagnostics" in app.log_text.get("1.0", "end"))
    check("the window keeps working", app.nb.index("end") == 6 and root.winfo_exists())
    threading.Thread(target=lambda: [][3]).start(); pump(root, 0.5)
    check("an error in a background thread is shown too", "IndexError" in app.log_text.get("1.0", "end"))

    print("=== diagnostics window ===")
    app.cookie_var.set("erome_session=SECRETCOOKIE"); app.remember_cookie_var.set(True)
    app.log(f"Saved {home}/Downloads/erome/clip.mp4")
    app.show_diagnostics(); pump(root)
    w = tops(root)
    check("it opens", len(w) == 1 and w[0].title() == "Diagnostics")
    box = [c for c in w[0].winfo_children()[0].winfo_children()[2].winfo_children() if isinstance(c, tk.Text)][0]
    shown = box.get("1.0", "end")
    check("it shows the report, with the crash and recent activity", mod.VERSION in shown and "ZeroDivisionError" in shown and "~/Downloads/erome/clip.mp4" in shown, shown[-300:])
    check("no cookie, no home path", "SECRETCOOKIE" not in shown and home not in shown)
    button(w[0], "Copy").invoke(); pump(root, 0.2)
    check("Copy puts exactly that on the clipboard", root.clipboard_get().strip() == shown.strip())
    app.show_diagnostics(); pump(root, 0.2)
    check("asking twice does not open two", len(tops(root)) == 1)
    button(w[0], "Close").invoke(); pump(root, 0.2)

    print("=== browser ID follows the login ===")
    app._apply_login("erome_session=abc", user_agent=chrome)
    check("a browser-window login saves that browser's ID", json.loads(mod.CONFIG_PATH.read_text()).get("cookie_user_agent") == chrome and mod.HEADERS["User-Agent"] == chrome)
    app._apply_login("erome_session=def")
    check("a silent renewal keeps it", app.cfg.get("cookie_user_agent") == chrome and mod.HEADERS["User-Agent"] == chrome)
    real_rm = mod.shutil.rmtree; mod.shutil.rmtree = lambda *a, **k: None
    app.forget_login(); mod.shutil.rmtree = real_rm
    check("Forget goes back to the default", "cookie_user_agent" not in json.loads(mod.CONFIG_PATH.read_text()) and mod.HEADERS["User-Agent"] == mod.default_user_agent())
    root.destroy()
    check.done()

if STAGE == "D":
    mod.save_config({"out_dir": str(tmp / "lib"), "cookie_user_agent": chrome, "saved_cookie": "erome_session=abc"})
    root, _ = mod.make_root("darkly"); app = mod.App(root)
    check("the saved ID is used again after a restart", mod.HEADERS["User-Agent"] == chrome)
    root.destroy()
    check.done()


if not STAGE:
    import subprocess
    for st in "ABCD":
        r = subprocess.run([sys.executable, __file__] + sys.argv[1:], env=dict(os.environ, T54_STAGE=st, T54_TMP=str(tmp)),
                           capture_output=True, text=True)
        lines = [l for l in r.stdout.splitlines() if l.strip() and "CHECKS PASS" not in l]
        print("\n".join(lines))
        check.n += sum("[PASS]" in l or "[FAIL]" in l for l in lines)
        if r.returncode != 0:
            check.ok = False
            print(f"  stage {st} exited {r.returncode}\n" + r.stderr[-1500:])
    check.done()
