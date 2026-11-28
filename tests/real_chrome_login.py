"""Real Chrome + real DevTools against a tiny erome look-alike on localhost.
Usage: real_chrome_login.py <app.pyw>"""
import os, sys, json, time, threading, secrets, importlib.util, re, shutil
from importlib.machinery import SourceFileLoader
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import requests

APP = Path(sys.argv[1]).resolve()
import tempfile
work = Path(tempfile.mkdtemp(prefix="rc_"))
work.mkdir(parents=True, exist_ok=True)
shutil.copy(APP, work / "erome_suite.pyw")
ld = SourceFileLoader("app", str(work / "erome_suite.pyw"))
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("app", ld)); ld.exec_module(mod)
mod.LOGIN_PROFILE_DIR = work / "erome_login_profile"   # since 5.3.0 it lives in the data folder

# ---- erome look-alike: Laravel-style visitor session, Remember Me, guests bounced to /
authed, all_sids = set(), set()
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def sid(self):
        m = re.search(r"erome_session=([0-9a-f]+)", self.headers.get("Cookie") or "")
        return m.group(1) if m else None
    def send(self, code, body="", headers=()):
        b = body.encode()
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        if not self.sid():     # every visitor gets a session cookie, like Laravel
            s = secrets.token_hex(8); all_sids.add(s)
            self.send_header("Set-Cookie", f"erome_session={s}; Path=/; HttpOnly")
        self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/user/login":
            return self.send(200, '<html><head><title>Login</title></head><body><form method="post" action="/user/login">'
                             '<input name="email"><input type="password" name="password">'
                             '<label><input type="checkbox" name="remember">Remember Me</label></form></body></html>')
        if p == "/test/user-logs-in":   # stands in for the human finishing the form + Turnstile
            new = secrets.token_hex(8); authed.add(new)   # Laravel regenerates the session id
            b = b""
            self.send_response(302)
            self.send_header("Set-Cookie", f"erome_session={new}; Path=/; HttpOnly")
            self.send_header("Set-Cookie", "remember_web_59ba36add=1|abc; Path=/; Max-Age=31536000; HttpOnly")
            self.send_header("Location", "/"); self.send_header("Content-Length", "0"); self.end_headers(); return
        if p == "/user/liked":
            if self.sid() in authed:
                return self.send(200, '<html><body><a href="/user/logout">Logout</a>'
                                      '<a class="album-link" href="https://www.erome.com/a/AAA111">x</a></body></html>')
            return self.send(302, headers=[("Location", "/")])        # visitors -> home page
        if p == "/":
            return self.send(200, '<html><body><a href="/explore">explore</a></body></html>')
        self.send(404, "nope")
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]

# ---- point the app (python side + Chrome) at the look-alike
mod.BASE = "http://erome.test"
mod.COOKIE_DOMAIN = ""      # test reroute: let unscoped cookies go to 127.0.0.1
class Local(requests.Session):
    def request(self, method, url, **kw):
        url = re.sub(r"^https?://erome\.test", f"http://127.0.0.1:{PORT}", url)
        return super().request(method, url, **kw)
mod.requests.Session = Local
_o = mod._cookies_to_session      # rerouted to 127.0.0.1, so host-scoped cookies must be unscoped
mod._cookies_to_session = lambda cs: _o([dict(c, domain="") for c in cs])
real_popen = mod.subprocess.Popen
def popen(args, *a, **k):
    if args and "chrome" in str(args[0]):
        args = list(args) + ["--no-sandbox", "--no-proxy-server", "--disable-gpu",
                             f"--host-resolver-rules=MAP erome.test 127.0.0.1:{PORT}", "--disable-features=HttpsUpgrades"]
    return real_popen(args, *a, **k)
mod.subprocess.Popen = popen

result, logs = {}, []
def app_side():
    t0 = time.time()
    try:
        result["out"] = mod.browser_login(lambda m, l="info": logs.append(m), threading.Event(), timeout=40)
    except Exception as e:
        result["err"] = f"{type(e).__name__}: {e}"
    result["t"] = time.time() - t0
th = threading.Thread(target=app_side, daemon=True); th.start()

def port_of_chrome():
    for _ in range(60):
        for line in os.popen("pgrep -af remote-debugging-port").read().splitlines():
            m = re.search(r"--remote-debugging-port=(\d+)", line)
            if m and str(work) in line: return int(m.group(1))
        time.sleep(0.25)
cport = port_of_chrome()
def pages():
    try:
        return [t for t in requests.get(f"http://127.0.0.1:{cport}/json/list", timeout=2,
                proxies={"http": None, "https": None}).json() if t.get("type") == "page"]
    except Exception:
        return None
time.sleep(6)   # the user is "reading the login page" for 6 seconds
print("Look-alike handed out visitor sessions:", len(all_sids))
still_open = pages()
print(f"After 6s as a visitor: app {'RETURNED -> ' + str(result) if 'out' in result or 'err' in result else 'still waiting'}; "
      f"Chrome tabs open: {[p['url'] for p in still_open] if still_open is not None else 'NONE (browser closed)'}")
if still_open and "out" not in result and "err" not in result:
    import websocket   # the "user" finishes logging in, in their own tab
    ws = websocket.create_connection(still_open[0]["webSocketDebuggerUrl"], suppress_origin=True)
    ws.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": "http://erome.test/test/user-logs-in"}}))
    ws.recv(); ws.close()
th.join(45)
print("App result:", ("LOGGED IN, cookie has authed session: " + str(any(f"erome_session={s}" in result["out"][0] for s in authed))
                     + " | " + result["out"][1]) if "out" in result else result.get("err"), f"after {result.get('t', 0):.1f}s")
time.sleep(1.5)
print("Chrome after the app finished:", "closed" if pages() is None else "STILL OPEN")
print("Activity log:", logs)
os.system(f"pkill -f '{work}' >/dev/null 2>&1"); shutil.rmtree(work, ignore_errors=True)
