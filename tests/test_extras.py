import os, sys, tempfile, time, shutil, json, queue, threading, subprocess
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
tmp = Path(tempfile.mkdtemp()); root = tmp / "lib"
mod.CONFIG_PATH = tmp / "cfg.json"
logs = []; log = lambda m, level="info": logs.append((level, m))
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
U = mod.album_url_for
def album(aid, title, names):
    vids = []
    for name in names:
        fake.files[f"/v5/900/{aid}/{name}"] = os.urandom(20_000)
        vids.append({"sources": [(V(aid, name), 720)], "duration": "1:00"})
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, "u1", videos=vids)
def opts(**kw):
    o = mod.opts_from_config({"file_delay": 0, "album_delay": 0}, root); o.update(kw); return o
def run(urls, **kw):
    q = queue.Queue(); w = mod.Worker(q, urls, opts(**kw)); t0 = time.time(); w.start(); w.join(60)
    return w, drain(q), time.time() - t0

print("=== smarter delays ===")
for i in range(4): album(f"DLAY000{i}", f"Delay {i}", [f"d{i}_720p.mp4"])
urls = [U(f"DLAY000{i}") for i in range(4)]
w, ev, el = run(urls, album_delay=0.6)
check(f"first run pays the album delay between downloads ({el:.1f}s for 4 albums)", el >= 1.7)
w, ev, el = run(urls, album_delay=0.6, rescan=True)
check(f"re-scan with nothing new skips the album delay ({el:.2f}s)", el < 0.9, el)
check("...and still looked at every album page", sum(1 for h in fake.hits if h[0].startswith("/www/a/DLAY")) == 8)

print("=== run lock ===")
(root / mod.LOCK_NAME).write_text(f"{os.getppid()}\n")       # a live foreign process
album("LOCK0001", "Locked", ["l_720p.mp4"])
w, ev, el = run([U("LOCK0001")])
check("refuses to start while another process holds the library", not (root / "Locked_LOCK0001").exists() and any("already" in e[1] for e in ev if e[0] == "log"), [e for e in ev if e[0] == "log"])
check("foreign_run reports it", mod.foreign_run(root) == os.getppid())
(root / mod.LOCK_NAME).write_text("999999999\n")             # stale: no such process
w, ev, el = run([U("LOCK0001")])
check("a stale lock is ignored", (root / "Locked_LOCK0001" / "l_720p.mp4").exists())
check("lock released afterwards", not (root / mod.LOCK_NAME).exists())

print("=== login form ===")
fake.login = {"user": "me@x.io", "password": "s3cret", "captcha": None, "script": False}
fake.pages["/www/user/liked?page=1"] = fake.listing_html(["LIKE0001", "LOCK0001"])
fake.pages["/www/user/liked?page=2"] = fake.listing_html([])
fake.pages["/www/user/liked"] = fake.listing_html(["LIKE0001", "LOCK0001"])
album("LIKE0001", "Liked one", ["k_720p.mp4"])
s = mod.bare_session()
check("fresh session is not logged in", mod.session_logged_in(s) is False)
form = mod.fetch_login_form(s)
check("form discovered by following the redirect", form["action"].endswith("/www/user/login") and form["user_field"] == "email" and form["pass_field"] == "password", form)
check("CSRF token and remember-me carried along", form["fields"] == {"_token": "tok-123", "remember": "on"}, form["fields"])
check("no captcha detected", form["captcha_field"] is None and form["blocker"] is None)
ok, detail = mod.submit_login(s, form, "me@x.io", "wrong")
check("wrong password: refused, with the site's own message", ok is False and "credentials" in detail, detail)
form = mod.fetch_login_form(s); ok, detail = mod.submit_login(s, form, "me@x.io", "s3cret")
check("right password: logged in", ok is True and mod.session_logged_in(s))
cookie = mod.cookie_header(s)
check("session cookie captured (HttpOnly included)", "sess=" in cookie, cookie)
s2 = mod.make_session(False, cookie, log=log)
check("saved cookie string works in a brand new session", mod.session_logged_in(s2))
check("password never appears in what gets stored", "s3cret" not in cookie)

fake.login["captcha"] = "AB12"
s = mod.bare_session(); form = mod.fetch_login_form(s)
check("image captcha detected and its picture fetched", form["captcha_field"] == "captcha" and (form["captcha_image"] or b"")[:4] == b"\x89PNG")
ok, _ = mod.submit_login(s, form, "me@x.io", "s3cret", "nope"); check("wrong captcha refused", ok is False)
form = mod.fetch_login_form(s); ok, _ = mod.submit_login(s, form, "me@x.io", "s3cret", "AB12"); check("right captcha accepted", ok is True)
fake.login.update(captcha=None, script=True)
form = mod.fetch_login_form(mod.bare_session())
check("script captcha is reported as a blocker, not attempted", bool(form["blocker"]))
fake.login["script"] = False

print("=== remembered password ===")
check("no plain-text fallback off Windows", mod.protect_secret("x") == "" and mod.unprotect_secret("abc") == "")
mod.SECRETS_AVAILABLE = True
mod._dpapi = lambda data, encrypt: data[::-1]     # stand-in for Windows DPAPI
blob = mod.protect_secret("s3cret")
check("secret round-trips and is not stored readable", mod.unprotect_secret(blob) == "s3cret" and "s3cret" not in blob, blob)
fake.sessions.clear()
c = mod.auto_login("me@x.io", blob, log)
check("auto login returns a working cookie", c and mod.session_logged_in(mod.make_session(False, c, log=log)), c)
check("auto login with a bad password gives up cleanly", mod.auto_login("me@x.io", mod.protect_secret("bad"), log) is None)
fake.login["captcha"] = "ZZ99"
check("auto login refuses to guess a captcha", mod.auto_login("me@x.io", blob, log) is None and any("captcha" in m for _, m in logs))
fake.login["captcha"] = None

print("=== headless run ===")
album("WTCH0001", "Watched", ["w_720p.mp4"]); album("QUEU0001", "Queued", ["q_720p.mp4"])
fake.pages["/www/watched_user?page=1"] = fake.listing_html(["WTCH0001", "LOCK0001"])
fake.pages["/www/watched_user?page=2"] = fake.listing_html([])
fake.sessions.clear()
pushes = []; mod.send_ntfy = lambda url, title, msg: pushes.append((url, msg, title))
mod.save_config({"out_dir": str(root), "file_delay": 0, "album_delay": 0, "ntfy_url": "https://ntfy.example/t",
                 "saved_cookie": "sess=expired", "login_user": "me@x.io", "login_secret": blob,
                 "queue": [[U("QUEU0001"), None, None]], "watchlist": {"watched_user": {}}})
code = mod.headless_run()
check("exit code 0", code == 0)
for aid, folder in (("QUEU0001", "Queued"), ("LIKE0001", "Liked one"), ("WTCH0001", "Watched")):
    check(f"downloaded {folder} ({'queue' if aid.startswith('Q') else 'liked' if aid.startswith('L') else 'watchlist'})", any((root / f"{folder}_{aid}").glob("*.mp4")))
cfg = mod.load_config()
check("expired session was renewed and the new cookie saved", cfg["saved_cookie"] != "sess=expired" and "sess=" in cfg["saved_cookie"], cfg["saved_cookie"])
check("finished albums left the saved queue", cfg["queue"] == [], cfg["queue"])
check("watchlist stats updated", cfg["watchlist"]["watched_user"].get("known") == 2 and cfg["watchlist"]["watched_user"].get("new") == 1, cfg["watchlist"])
runlog = (root / mod.RUN_LOG).read_text(encoding="utf-8")
check("run log written", "scheduled run starting" in runlog and "Scheduled run finished: 3 album(s) done, 3 file(s)" in runlog, runlog[-400:])
check("discreet by default: a plain title and counts only", len(pushes) == 1 and pushes[0][2] == "Downloads"
      and pushes[0][1] == "Downloads finished: 3 new file(s)." , pushes)
check("...no app, site or names in it", not any(w in (pushes[0][1] + pushes[0][2]).lower() for w in ("erome", "watched", "queued", "liked")), pushes)
pushes.clear(); code = mod.headless_run()
check("second run finds nothing new and stays quiet", code == 0 and not pushes and "Nothing new to download." in (root / mod.RUN_LOG).read_text(encoding="utf-8"))
fake.sessions.clear(); cfg = mod.load_config(); cfg.pop("login_secret"); mod.save_config(cfg)
pushes.clear(); mod.headless_run()
check("discreet: a problem says only that something needs a look", len(pushes) == 1 and "needs a look" in pushes[0][1] and "login" not in pushes[0][1].lower(), pushes)
cfg = mod.load_config(); cfg["discreet_notify"] = False; mod.save_config(cfg)
fake.sessions.clear(); pushes.clear(); mod.headless_run()
check("expired login with no remembered password: push says so", len(pushes) == 1 and "login has expired" in pushes[0][1], pushes)
(root / mod.LOCK_NAME).write_text(f"{os.getppid()}\n")
n = len(fake.hits); mod.headless_run()
check("scheduled run backs off while the window is downloading", len(fake.hits) == n and "Skipping this run" in (root / mod.RUN_LOG).read_text(encoding="utf-8"))
(root / mod.LOCK_NAME).unlink()

print("=== command line, no display ===")
work = tmp / "cli"; work.mkdir(); shutil.copy(APP, work / "erome_suite.pyw")
(work / "erome_grabber_config.json").write_text(json.dumps({"out_dir": str(tmp / "clilib")}))
env = {k: v for k, v in os.environ.items() if k != "DISPLAY"}
r = subprocess.run([sys.executable, str(work / "erome_suite.pyw"), "--run", "--no-liked", "--no-watchlist"], capture_output=True, text=True, env=env, timeout=60)
check("--run works with no display and exits 0", r.returncode == 0 and "Nothing new to download." in r.stdout, (r.returncode, r.stdout[-300:], r.stderr[-300:]))
exe, script = mod.headless_command()
check("headless command points at this script", script.endswith("erome_suite.pyw") and exe)

shutil.rmtree(tmp); check.done()
