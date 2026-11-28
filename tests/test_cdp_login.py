"""The 5.2.1 fix: the login window must not be taken for logged in until erome says so."""
import os, sys, json, time, threading, secrets
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
fake.login = {"user": "me@x.io", "password": "pw", "captcha": None, "script": True}
fake.guest_redirect = "/www/"          # visitors are bounced to the home page
fake.pages["/www/user/liked"] = fake.listing_html(["AAA111"])
logs = []; log = lambda m, level="info": logs.append(m)

def resp(path, cookie=""):
    return mod.make_session(False, cookie, log=lambda *a: None).get(f"https://www.erome.com{path}", timeout=10)

print("=== the check itself ===")
r = resp("/user/liked")
ok, why = mod.login_state(r)
check(f"visitor bounced to the home page is NOT logged in ({why})", ok is False)
old = r.status_code == 200 and "login" not in r.url and "type=\"password\"" not in r.text
check("(the 5.2.0 check would have said logged in here, which is the bug)", old)
tok = secrets.token_hex(6); fake.sessions.add(tok)
ok, why = mod.login_state(resp("/user/liked", f"erome_session={tok}"))
check(f"logged in with liked albums ({why})", ok is True)
fake.pages["/www/user/liked"] = '<html><body><a href="/user/logout">Logout</a></body></html>'
ok, why = mod.login_state(resp("/user/liked", f"erome_session={tok}"))
check(f"logged in with an empty liked list and a logout link ({why})", ok is True)
fake.pages["/www/user/liked"] = "<html><body>nothing here</body></html>"
ok, why = mod.login_state(resp("/user/liked", f"erome_session={tok}"))
check(f"logged in, empty list, stayed on the liked page ({why})", ok is True)
fake.pages["/www/user/liked"] = '<html><body><a href="/user/login">Login</a></body></html>'
ok, why = mod.login_state(resp("/user/liked", f"erome_session={tok}"))
check(f"a page that offers a login link is not logged in ({why})", ok is False)
fake.pages["/www/user/liked"] = "<html><head><title>Just a moment...</title></head><body></body></html>"
ok, why = mod.login_state(resp("/user/liked", f"erome_session={tok}"))
check(f"a Cloudflare interstitial is not logged in ({why})", ok is False)
fake.pages["/www/user/liked"] = fake.listing_html(["AAA111"])

print("=== the login window, end to end with a fake browser ===")
fake.pages["/json/version"] = json.dumps({"webSocketDebuggerUrl": "ws://fake"})
mod._free_port = lambda: fake.port
mod.find_cdp_browser = lambda: "msedge.exe"
class Proc:
    def wait(self, timeout=None): return 0
    def terminate(self): pass
mod.subprocess.Popen = lambda *a, **k: Proc()

CHROME_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
class Browser:
    """Scripted browser: a visitor on the login page, who logs in after a few polls."""
    script = []          # list of (cookies, page_url) per poll, last one repeats
    closed_at = None
    polls = 0
    def __init__(self, ws_url): pass
    def call(self, method, **params):
        step = Browser.script[min(Browser.polls, len(Browser.script) - 1)]
        if method == "Storage.getCookies":
            Browser.polls += 1
            return {"cookies": step[0]}
        if method == "Target.getTargets":
            return {"targetInfos": [{"type": "page", "url": step[1]}]}
        if method == "Browser.close":
            Browser.closed_at = Browser.polls
        if method == "Browser.getVersion":
            return {"product": "Chrome/150.0.0.0", "userAgent": CHROME_UA}
        return {}
    def close(self): pass
mod.CdpBrowser = Browser
# test-only: traffic to erome is rerouted to 127.0.0.1, so .erome.com-scoped
# cookies would never be sent; the real app talks to www.erome.com itself
_orig = mod._cookies_to_session
mod._cookies_to_session = lambda cookies: _orig([dict(c, domain="") for c in cookies])
def ck(name, value): return {"name": name, "value": value, "domain": ".erome.com", "path": "/"}

guest = secrets.token_hex(6)              # erome's visitor session, NOT logged in
authed = secrets.token_hex(6); fake.sessions.add(authed)
LOGIN, HOME = "https://www.erome.com/user/login", "https://www.erome.com/"

def run(script, timeout=60):
    Browser.script, Browser.polls, Browser.closed_at = script, 0, None
    logs.clear(); t0 = time.time()
    try:
        out = mod.browser_login(log, threading.Event(), timeout=timeout)
    except mod.LoginError as e:
        out = ("ERR", str(e))
    return out, time.time() - t0

# The bug: a visitor cookie is there from the first poll. 5.2.0 returned at once.
out, el = run([([ck("erome_session", guest)], LOGIN)] * 3
              + [([ck("erome_session", authed), ck("erome_remember_8e9bffa6", "x")], HOME)])
check("window is NOT closed while you are still a visitor on the login page", Browser.closed_at == 4, (Browser.closed_at, logs))
check("it finishes once you have actually logged in", out[0] != "ERR" and f"erome_session={authed}" in out[0], out)
check("the visitor cookie was never sent to erome as a login check",
      not any("Checked the login" in m for m in logs[:-1]) or all("visitor" not in m for m in logs), logs)

# Visitor wanders off the login page without logging in: checked, rejected, window stays.
out, el = run([([ck("erome_session", guest)], LOGIN), ([ck("erome_session", guest)], HOME)], timeout=8)
check("a visitor who leaves the login page is checked and NOT accepted", out[0] == "ERR" and "no login within" in out[1], out)
check("...the reason is in the activity log", any("instead of the liked list" in m for m in logs), logs)

# Profile from last time still holds a Remember Me cookie: done on the first poll.
out, el = run([([ck("erome_session", authed), ck("erome_remember_8e9bffa6", "x")], LOGIN)])
check("an already logged-in profile finishes immediately", out[0] != "ERR" and Browser.closed_at == 1, (out, Browser.closed_at))

# 5.4.0: the login window's own browser ID is reported, for later requests
Browser.script, Browser.polls, Browser.closed_at = [([ck("erome_session", authed), ck("erome_remember_8e9bffa6", "x")], LOGIN)], 0, None
extra = {}
out = mod.browser_login(log, threading.Event(), timeout=30, info=extra)
check("the login window's browser ID is handed back", extra.get("user_agent") == CHROME_UA, extra)
check("...and the old two-value result is unchanged", len(out) == 2 and f"erome_session={authed}" in out[0], out)
check.done()
