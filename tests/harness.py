"""Shared test harness: loads the app module and runs a fake erome on localhost."""
import importlib.util, sys, threading, time, re, json
from importlib.machinery import SourceFileLoader
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "erome_suite.pyw"

def load_app():
    ld = SourceFileLoader("erome_suite", str(APP))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("erome_suite", ld))
    ld.exec_module(mod)
    return mod

class Fake:
    """State of the fake site. pages: path -> html. files: path -> bytes.
    behave: path -> list of one-shot behaviours consumed per request."""
    def __init__(self):
        self.pages, self.files, self.behave = {}, {}, {}
        self.hits = []          # (path, range header)
        self.lock = threading.Lock()
        # login simulation: None = the liked list is public (old tests)
        self.login = None       # {"user","password","captcha": None|str,"script": bool}
        self.sessions = set()
        self.posts = []
        self.guest_redirect = "/www/user/login"   # where /user/liked sends a visitor

    def login_page(self, error=""):
        cap = ""
        if self.login.get("captcha"):
            cap = '<img src="/www/captcha/default?7"><input type="text" name="captcha">'
        script = '<div class="g-recaptcha" data-sitekey="x"></div>' if self.login.get("script") else ""
        err = f'<div class="alert alert-danger">{error}</div>' if error else ""
        return (f'<html><body>{err}<form method="POST" action="/www/user/login">'
                '<input type="hidden" name="_token" value="tok-123">'
                '<input type="text" name="email"><input type="password" name="password">'
                f'<input type="checkbox" name="remember">{cap}{script}'
                '<button type="submit">Login</button></form></body></html>')

    def album_html(self, title, uploader, videos=(), images=()):
        groups = []
        for v in videos:   # v: dict(sources=[(url,res)], duration="1:23")
            srcs = "".join(f'<source src="{u}" res="{r}">' for u, r in v["sources"])
            dur = f'<span class="duration">{v["duration"]}</span>' if v.get("duration") else ""
            groups.append(f'<div class="media-group"><video>{srcs}</video>{dur}</div>')
        for u in images:
            groups.append(f'<div class="media-group"><img class="img-front" data-src="{u}"></div>')
        return (f'<html><body><h1 class="album-title-page">{title}</h1>'
                f'<a id="user_name" href="/{uploader}">{uploader}</a>{"".join(groups)}</body></html>')

    def listing_html(self, album_ids):
        return "<html><body>" + "".join(
            f'<a class="album-link" href="https://www.erome.com/a/{a}">x</a>' for a in album_ids) + "</body></html>"

def make_handler(fake):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass
        def _send(self, code, body=b"", ctype="text/html", headers=()):
            if isinstance(body, str): body = body.encode()
            self.send_response(code); self.send_header("Content-Type", ctype)
            for k, v in headers: self.send_header(k, v)
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def _authed(self):
            cookie = self.headers.get("Cookie") or ""
            return any(f"sess={s}" in cookie or f"erome_session={s}" in cookie
                       for s in fake.sessions)
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            from urllib.parse import parse_qs
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
            fake.posts.append((self.path, form))
            L = fake.login or {}
            ok = (self.path == "/www/user/login" and form.get("_token") == "tok-123"
                  and form.get("email") == L.get("user") and form.get("password") == L.get("password")
                  and (not L.get("captcha") or form.get("captcha") == L["captcha"]))
            if ok:
                import secrets
                s = secrets.token_hex(8); fake.sessions.add(s)
                self._send(302, headers=[("Set-Cookie", f"sess={s}; Path=/; HttpOnly"), ("Location", "/www/")])
            else:
                self._send(200, fake.login_page("These credentials do not match our records."))
        def do_GET(self):
            path = self.path
            rng = self.headers.get("Range")
            if fake.login is not None:
                bare0 = path.split("?")[0]
                if bare0 == "/www/user/login":
                    fake.hits.append((path, None)); self._send(200, fake.login_page()); return
                if bare0 == "/www/captcha/default":
                    import io
                    from PIL import Image
                    buf = io.BytesIO(); Image.new("RGB", (120, 40), (40, 90, 160)).save(buf, "PNG")
                    self._send(200, buf.getvalue(), "image/png"); return
                if bare0 == "/www/user/liked" and not self._authed():
                    fake.hits.append((path, None)); self._send(302, headers=[("Location", fake.guest_redirect)]); return
                if bare0 == "/www/":
                    self._send(200, "<html><body>home</body></html>"); return
            with fake.lock:
                fake.hits.append((path, rng))
                todo = fake.behave.get(path.split("?")[0]) or []
                act = todo.pop(0) if todo else None
            bare = path.split("?")[0]
            if path in fake.pages or bare in fake.pages:
                body = (fake.pages.get(path) or fake.pages.get(bare)).encode()
                if act == "throttle":
                    self.send_response(429); self.send_header("Retry-After", "1")
                    self.send_header("Content-Length", "0"); self.end_headers(); return
                self.send_response(200); self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
            if bare not in fake.files or act == "dead":
                body = b'<?xml version="1.0"?><Error><Code>NoSuchKey</Code></Error>'
                self.send_response(404); self.send_header("Content-Type", "application/xml")
                self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body); return
            if act == "forbidden":
                self.send_response(403); self.send_header("Content-Length", "0"); self.end_headers(); return
            if act == "throttle":
                self.send_response(429); self.send_header("Retry-After", "1")
                self.send_header("Content-Length", "0"); self.end_headers(); return
            data = fake.files[bare]
            if not rng:
                self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else len(data) - 1
            if act == "ignore_range":
                self.send_response(200); self.send_header("Content-Length", str(len(data)))
                self.end_headers(); self.wfile.write(data); return
            if start >= len(data):
                self.send_response(416); self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0"); self.end_headers(); return
            chunk = data[start:end + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{start+len(chunk)-1}/{len(data)}")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            try:
                if act == "truncate":
                    self.wfile.write(chunk[: len(chunk) // 2]); self.wfile.flush()
                    self.connection.close(); return
                if act == "slow":
                    for i in range(0, len(chunk), 8192):
                        self.wfile.write(chunk[i:i + 8192]); self.wfile.flush(); time.sleep(0.02)
                    return
                self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
    return H

def start_fake():
    fake = Fake()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(fake))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    fake.port = srv.server_address[1]
    fake.server = srv
    return fake

def patch_network(mod, fake):
    """Route https://<host>.erome.com/... to the local fake as /<host>/..."""
    import requests
    class RSession(requests.Session):
        def request(self, method, url, **kw):
            m = re.match(r"https?://([a-z0-9]+)\.erome\.com(/.*)?$", url)
            if m:
                url = f"http://127.0.0.1:{fake.port}/{m.group(1)}{m.group(2) or '/'}"
            return super().request(method, url, **kw)
    mod.requests.Session = RSession      # every session the app makes is rerouted
    mod.COOKIE_DOMAIN = ""               # so saved cookies are sent to 127.0.0.1 too
    mod.RETRY_DELAYS = (0.2, 0.4)
    mod.PAGE_DELAY = 0.01

def drain(q):
    out = []
    while True:
        try: out.append(q.get_nowait())
        except Exception: return out

class Checker:
    def __init__(self): self.ok = True; self.n = 0
    def __call__(self, label, cond, detail=""):
        self.n += 1
        if not cond: self.ok = False
        print(f"  [{'PASS' if cond else 'FAIL'}] {label}" + (f"   <- {detail}" if detail and not cond else ""))
    def done(self):
        print(f"\n{'ALL ' + str(self.n) + ' CHECKS PASS' if self.ok else 'FAILURES ABOVE'}")
        sys.exit(0 if self.ok else 1)
