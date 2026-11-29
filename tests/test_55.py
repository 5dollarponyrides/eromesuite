"""5.5.0: proxy, export/import/reset, word and length filters."""
import os, sys, json, tempfile, time, queue, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"

print("=== proxy address ===")
check("empty means none", mod.clean_proxy("") == "" and mod.clean_proxy("   ") == "")
check("host:port is taken as http", mod.clean_proxy("127.0.0.1:8080") == "http://127.0.0.1:8080")
check("socks5 is accepted", mod.clean_proxy(" socks5://127.0.0.1:1080 ") == "socks5://127.0.0.1:1080")
for bad in ("ftp://x:1", "http://nohost", "http://:8080", "javascript:alert(1)", "http://host:notaport"):
    try: mod.clean_proxy(bad); ok = False
    except ValueError: ok = True
    check(f"refused: {bad}", ok)
check("a bad address counts as no proxy", mod.set_proxy("ftp://x:1") == "" and mod.proxy_map() is None)
mod.set_proxy("http://user:pw@10.0.0.5:3128")
check("sessions made afterwards use it", mod.bare_session().proxies.get("https") == "http://user:pw@10.0.0.5:3128"
      and mod.make_session().proxies.get("http") == "http://user:pw@10.0.0.5:3128")
check("the browser flag leaves the password out", mod.proxy_for_browser() == "http://10.0.0.5:3128", mod.proxy_for_browser())
mod.set_proxy("socks5h://127.0.0.1:1080")
check("socks5h becomes socks5 for the browser", mod.proxy_for_browser() == "socks5://127.0.0.1:1080")
mod.set_proxy("")
check("cleared: sessions go direct again", not mod.bare_session().proxies and mod.proxy_for_browser() == "")

class Proxy(BaseHTTPRequestHandler):
    seen = []
    def do_GET(self):
        Proxy.seen.append(self.path); body = b"via proxy"
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
psrv = ThreadingHTTPServer(("127.0.0.1", 0), Proxy); threading.Thread(target=psrv.serve_forever, daemon=True).start()
mod.set_proxy(f"http://127.0.0.1:{psrv.server_port}")
r = mod.bare_session().get("http://some-site.invalid/page", timeout=10)
check("a real request really goes through the proxy", r.text == "via proxy" and Proxy.seen == ["http://some-site.invalid/page"], Proxy.seen)
captured = []
class Stop(Exception): pass
def fake_popen(args, **k): captured.append(args); raise Stop()
real_popen, real_find = mod.subprocess.Popen, mod.find_cdp_browser
mod.subprocess.Popen = fake_popen; mod.find_cdp_browser = lambda: "msedge.exe"
mod.LOGIN_PROFILE_DIR = tmp / "profile"
try: mod.browser_login(lambda *a: None, threading.Event())
except Stop: pass
check("the login window is started with the same proxy", f"--proxy-server=http://127.0.0.1:{psrv.server_port}" in captured[0], captured[0])
mod.set_proxy(""); captured.clear()
try: mod.browser_login(lambda *a: None, threading.Event())
except Stop: pass
check("...and with no proxy flag when none is set", not any("proxy-server" in a for a in captured[0]))
mod.subprocess.Popen, mod.find_cdp_browser = real_popen, real_find

print("=== word and length filters ===")
check("words: commas, spaces and capitals are tidied", mod.split_words(" Beach, road TRIP ,, ") == ["beach", "road trip"])
base = {"media_filter": "all", "min_video_sec": 0}
check("the saved 'nothing matched' marker keeps its old form when the new filters are off",
      mod.filter_signature(dict(base, max_video_sec=0, skip_words=[], only_words=[])) == "all|0" and mod.filter_signature(base) == "all|0")
check("...and changes when one is used", mod.filter_signature(dict(base, max_video_sec=60, skip_words=["x"], only_words=[])) == "all|0|60|x|")
o = {"skip_words": ["compilation"], "only_words": []}
check("skip word in the title", "compilation" in mod.album_word_filter(o, "Best COMPILATION ever", "someone"))
check("skip word in the uploader", mod.album_word_filter({"skip_words": ["spam"]}, "Nice", "SpamBot99") != "")
check("no match, no skip", mod.album_word_filter(o, "Weekend at the lake", "someone") == "")
o = {"skip_words": [], "only_words": ["lake", "studio"]}
check("only-words: kept when one matches", mod.album_word_filter(o, "Weekend at the LAKE", "x") == "")
check("only-words: skipped when none match", mod.album_word_filter(o, "Road trip", "x") != "")

fake = start_fake(); patch_network(mod, fake)
root = tmp / "lib"
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
def album(aid, title, uploader, durs):
    vids = []
    for i, d in enumerate(durs):
        name = f"{aid}_{i}_720p.mp4"; fake.files[f"/v5/900/{aid}/{name}"] = os.urandom(3000)
        vids.append({"sources": [(V(aid, name), 720)], "duration": d})
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, uploader, videos=vids)
album("LAKE0001", "Weekend at the lake", "lakeside", ["0:20", "2:00", "45:00"])
album("COMP0002", "Mega Compilation 7", "reposter", ["3:00"])
album("ROAD0003", "Road trip", "wanderers", ["1:00"])
def opts(**kw):
    o = {"out_dir": str(root), "media_filter": "all", "min_video_sec": 0, "max_video_sec": 0, "skip_words": [], "only_words": [],
         "rescan": False, "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1, "file_delay": 0, "album_delay": 0,
         "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}
    o.update(kw); return o
def run(urls, **kw):
    q = queue.Queue(); w = mod.Worker(q, urls, opts(**kw)); w.start(); w.join(60)
    return {e[1]: (e[2], e[3]) for e in drain(q) if e[0] == "album"}
U = mod.album_url_for
res = run([U("LAKE0001"), U("COMP0002"), U("ROAD0003")], min_video_sec=30, max_video_sec=600, skip_words=["compilation"])
files = lambda aid: sorted(p.name for d in root.iterdir() if d.is_dir() and aid in d.name for p in d.iterdir() if p.suffix == ".mp4")
check("too-short and too-long videos are left out, the rest downloads", files("LAKE0001") == ["LAKE0001_1_720p.mp4"], files("LAKE0001"))
check("an album with a skip word is skipped, with the reason", res[U("COMP0002")][0] == "skipped" and "compilation" in res[U("COMP0002")][1], res[U("COMP0002")])
check("...and none of its files were fetched", not any("COMP0002" in h[0] and "/v5/" in h[0] for h in fake.hits))
check("an ordinary album still downloads", files("ROAD0003") == ["ROAD0003_0_720p.mp4"])
fake.hits.clear(); res = run([U("COMP0002")], min_video_sec=30, max_video_sec=600, skip_words=["compilation"])
check("same filter next time: skipped without asking erome again", fake.hits == [] and res[U("COMP0002")][0] == "skipped", fake.hits)
res = run([U("COMP0002")])
check("filter removed: the album downloads after all", files("COMP0002") == ["COMP0002_0_720p.mp4"], res)
album("STUD0004", "Studio session", "studio_k", ["1:00"]); album("CITY0005", "City lights", "nightowl", ["1:00"])
res = run([U("STUD0004"), U("CITY0005")], only_words=["studio"])
check("only-words keeps the match and skips the rest", files("STUD0004") and not files("CITY0005") and res[U("CITY0005")][0] == "skipped", res)
check("a scheduled run reads the same filters from the settings",
      mod.opts_from_config({"max_video_sec": "600", "skip_words": "Compilation, x", "only_words": ""}, root)["skip_words"] == ["compilation", "x"]
      and mod.opts_from_config({"max_video_sec": "600"}, root)["max_video_sec"] == 600)

print("=== export and import (the file) ===")
cfg = {"out_dir": str(tmp / "lib"), "saved_cookie": "erome_session=SECRET", "login_secret": "PW", "login_user": "me", "cookie_user_agent": "Mozilla/5.0 x",
       "parallel": 3, "theme": "flatly", "skip_words": "a, b", "proxy": "socks5://127.0.0.1:1080", "ntfy_url": "https://ntfy.example/t",
       "watchlist": {"nightowl": {"known": 4, "new": 1, "checked": "2026-11-26 21:14"}}, "queue": [[U("ROAD0003"), "Road trip", "wanderers"]],
       "geometry": "1x1+0+0", "update_checked_at": 5, "welcomed": True}
exp = mod.export_settings(cfg); text = json.dumps(exp)
check("the export never contains the login", all(w not in text for w in ("SECRET", "login_secret", "login_user", "saved_cookie", "cookie_user_agent")), text[:300])
check("it has the settings, watchlist and queue", exp["settings"]["parallel"] == 3 and "nightowl" in exp["watchlist"] and exp["queue"][0][0] == U("ROAD0003"))
check("window position and update bookkeeping stay behind", "geometry" not in text and "update_checked_at" not in text and "welcomed" not in text)
f = tmp / "export.json"; f.write_text(text)
st, lib, wl, qu, wa = mod.read_settings_export(f)
check("a round trip brings everything back", st["parallel"] == 3 and st["skip_words"] == "a, b" and lib == str(tmp / "lib") and wl["nightowl"]["known"] == 4 and qu == [[U("ROAD0003"), "Road trip", "wanderers"]], (st, wl, qu))
evil = dict(exp, settings=dict(exp["settings"], parallel="rm -rf", saved_cookie="erome_session=STOLEN", theme=5, file_delay=-3, unknown_key="x"),
            watchlist={"ok_name": {"known": 1, "evil": {"a": 1}}, "../../etc": {}, "x" * 80: {}},
            queue=[["https://evil.example/a/XXXX1111"], ["https://www.erome.com/a/GOOD1234", 7, None], "junk", []])
f.write_text(json.dumps(evil)); st, lib, wl, qu, wa = mod.read_settings_export(f)
check("wrong types, unknown keys and a smuggled cookie are dropped", "parallel" not in st and "saved_cookie" not in st and "theme" not in st and "file_delay" not in st and "unknown_key" not in st, st)
check("only real profile names survive", list(wl) == ["ok_name"] and wl["ok_name"] == {"known": 1}, wl)
check("only erome album links survive", qu == [[U("GOOD1234"), None, None]], qu)
for bad, label in ((json.dumps({"kind": "other"}), "another program's file"), ("not json", "a broken file"), (json.dumps([1, 2]), "a list")):
    f.write_text(bad)
    try: mod.read_settings_export(f); ok = False
    except ValueError: ok = True
    check(f"refused: {label}", ok)
try: mod.read_settings_export(tmp / "missing.json"); ok = False
except ValueError: ok = True
check("refused: a file that is not there", ok)

print("=== in the window ===")
import tkinter as tk
(tmp / "otherlib").mkdir()
mod.save_config({"out_dir": str(tmp / "lib"), "parallel": 2, "watchlist": {"mine": {}}, "saved_cookie": "erome_session=KEEPME", "welcomed": True})
rt, _ = mod.make_root("darkly"); app = mod.App(rt)
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
pump()
app.maxdur_var.set("900"); app.skipwords_var.set("Compilation,  Teaser "); app.proxy_var.set("socks5://127.0.0.1:1080"); app._save_config()
saved = json.loads(mod.CONFIG_PATH.read_text())
check("the new settings are saved, words tidied", saved["max_video_sec"] == 900 and saved["skip_words"] == "compilation, teaser" and saved["proxy"] == "socks5://127.0.0.1:1080", saved)
check("...and the proxy is live for new sessions", mod.bare_session().proxies.get("https") == "socks5://127.0.0.1:1080")
o = app._opts(str(tmp / "lib"))
check("Start uses them", o["max_video_sec"] == 900 and o["skip_words"] == ["compilation", "teaser"] and o["only_words"] == [])
real_save, real_open, real_ask = mod.filedialog.asksaveasfilename, mod.filedialog.askopenfilename, mod.messagebox.askyesno
out = tmp / "moved.json"; mod.filedialog.asksaveasfilename = lambda **k: str(out)
app.export_settings_file(); pump(0.1)
check("Export writes the file, login left out", out.exists() and "KEEPME" not in out.read_text() and json.loads(out.read_text())["settings"]["max_video_sec"] == 900)
mod.messagebox.askyesno = lambda *a, **k: True
app.reset_settings(); pump(0.1)
saved = json.loads(mod.CONFIG_PATH.read_text())
check("Reset puts settings back to defaults", saved["max_video_sec"] == 0 and saved["skip_words"] == "" and saved["proxy"] == "" and saved["parallel"] == 1, saved)
check("...and keeps the library, login and watchlist", saved["out_dir"] == str(tmp / "lib") and saved["saved_cookie"] == "erome_session=KEEPME" and "mine" in saved["watchlist"])
check("...and the proxy is switched off", not mod.bare_session().proxies)
data = json.loads(out.read_text()); data["watchlist"] = {"mine": {"known": 99}, "newone": {}}; data["queue"] = [[U("ROAD0003"), "Road trip", "wanderers"]]
data["library"] = str(tmp / "otherlib"); out.write_text(json.dumps(data))
mod.filedialog.askopenfilename = lambda **k: str(out)
app.import_settings_file(); pump(0.2)
saved = json.loads(mod.CONFIG_PATH.read_text())
check("Import brings the settings back", saved["max_video_sec"] == 900 and saved["skip_words"] == "compilation, teaser" and app.proxy_var.get() == "socks5://127.0.0.1:1080", saved)
check("...adds new watchlist profiles without overwriting yours", "newone" in saved["watchlist"] and saved["watchlist"]["mine"] == {}, saved["watchlist"])
check("...adds queued albums", U("ROAD0003") in app.rows and saved["queue"][0][0] == U("ROAD0003"))
check("...takes the library folder because it exists here", saved["out_dir"] == str(tmp / "otherlib"))
check("...and never touches the login", saved["saved_cookie"] == "erome_session=KEEPME")
data["library"] = str(tmp / "nope"); out.write_text(json.dumps(data)); app.import_settings_file(); pump(0.2)
check("a library folder that is not on this PC is not adopted", app.out_var.get() == str(tmp / "otherlib") and "does not exist on this PC" in app.log_text.get("1.0", "end"))
out.write_text("garbage"); app.import_settings_file(); pump(0.1)
check("a bad file imports nothing and says why", "Nothing was imported" in app.log_text.get("1.0", "end"))
app.proxy_var.set("ftp://nope:1"); app.test_proxy(); pump(0.2)
check("Test with a bad proxy address explains it", "will not work" in app.log_text.get("1.0", "end"))
fake.pages["/www/"] = "<html>home</html>"
app.proxy_var.set(""); app.test_proxy(); pump(1.5)
check("Test with no proxy reports the direct result", "directly (no proxy set)" in app.log_text.get("1.0", "end") and "Erome answered" in app.log_text.get("1.0", "end"), app.log_text.get("1.0", "end")[-300:])
mod.filedialog.asksaveasfilename, mod.filedialog.askopenfilename, mod.messagebox.askyesno = real_save, real_open, real_ask
print("=== donate button ===")
real_addrs = mod.DONATE_ADDRESSES
kind, pairs = mod.donate_target()
check("the three addresses are offered", kind == "addresses" and [mod.coin_ticker(c) for c, a in pairs] == ["BTC", "ETH", "XMR"], pairs)
A = dict(pairs)
check("...exactly as given (no spaces from line wrapping)", A["Monero (XMR)"] == "42XTo8RPjYPDytkEHd6XPvXYmxgda4eKchuU2NnkUnVGQKaBbjKbFMSVwHrkCaEN889ryXFbPhK6PeiQaRryVcLaEAYSjcx"
      and A["Bitcoin (BTC)"] == "bc1qqw4y5z0xrvanze8d8qjdamwz3gwj9wvppjyteq" and A["Ethereum (ETH)"] == "0xC2d7Ebfb3E99a0877B3E5B68eDaE96e23e49B954")
check("payment links in each coin's standard form",
      mod.payment_uri("Bitcoin (BTC)", A["Bitcoin (BTC)"]) == "bitcoin:bc1qqw4y5z0xrvanze8d8qjdamwz3gwj9wvppjyteq?label=Erome%20Suite"
      and mod.payment_uri("Ethereum (ETH)", A["Ethereum (ETH)"]) == "ethereum:0xC2d7Ebfb3E99a0877B3E5B68eDaE96e23e49B954"
      and mod.payment_uri("Monero (XMR)", A["Monero (XMR)"]).startswith("monero:42XTo8") )
import subprocess, shutil
if shutil.which("zbarimg"):
    for label, addr in pairs:
        img = mod.qr_image(mod.payment_uri(label, addr)); f = tmp / "qr.png"; img.save(f)
        read = subprocess.run(["zbarimg", "-q", "--raw", str(f)], capture_output=True, text=True).stdout.strip()
        check(f"the {mod.coin_ticker(label)} QR code scans back to the right payment link", read == mod.payment_uri(label, addr), read)
check("the bottom bar has the link", app.tip_link is not None and app.tip_link.winfo_ismapped() and app.tip_link.cget("text") == "Buy me some lotion")
check("...right next to the free-space note", app.tip_link.master is app.free_lbl.master)
app.tip_link.event_generate("<Button-1>"); pump(0.3)
tw = app._tip_win
check("clicking it opens the donate window", tw.winfo_exists() and tw.title() == "Buy me some lotion")
def find(w, cls):
    out = []
    for c in w.winfo_children():
        if c.winfo_class() == cls: out.append(c)
        out += find(c, cls)
    return out
import gc; gc.collect(); pump(0.1)
labels = [l for l in find(tw, "Label") if str(l.cget("image"))]
check("a QR code is shown (and survives garbage collection)", labels and tw._qr.width() == 240)
ent = find(tw, "TEntry")[0]
check("the first coin's address is shown", ent.get() == A["Bitcoin (BTC)"])
btn = lambda t: [b for b in find(tw, "TButton") if b.cget("text") == t][0]
radios = [r for r in find(tw, "Toolbutton") + find(tw, "TRadiobutton")]
xmr = [r for r in radios if r.cget("text") == "Monero (XMR)"][0]
xmr.invoke(); pump(0.1)
check("picking Monero switches the address", ent.get() == A["Monero (XMR)"])
btn("Copy address").invoke(); pump(0.1)
check("Copy copies the coin on screen", rt.clipboard_get() == A["Monero (XMR)"])
opened = []; real_open = mod.open_path; mod.open_path = lambda u: opened.append(u) or True
btn("Open my wallet app").invoke(); pump(0.1)
check("'Open my wallet app' hands the payment link to the system", opened == [mod.payment_uri("Monero (XMR)", A["Monero (XMR)"])], opened)
mod.open_path = lambda u: False
btn("Open my wallet app").invoke(); pump(0.1)
check("no wallet app: it says to scan or copy instead", "Scan the code with your phone" in app.log_text.get("1.0", "end"))
mod.open_path = real_open
check("no card / any-coin button while no such link is set", not [b for b in find(tw, "TButton") if "card" in b.cget("text")])
tw.destroy()
mod.DONATE_URL = "https://example.com/donate"
app.donate(); pump(0.2); tw = app._tip_win
check("with a checkout link set, the window offers it too", [b for b in find(tw, "TButton") if b.cget("text") == "Pay by card or another coin"])
tw.destroy()
mod.DONATE_ADDRESSES = ()
check("only a link: the button goes straight to it", mod.donate_target() == ("url", "https://example.com/donate"))
mod.DONATE_URL = "http://not-https.example/x"
check("nothing usable: no donate button", mod.donate_target() == ())
mod.DONATE_ADDRESSES = real_addrs; mod.DONATE_URL = ""
app.on_close(); pump(0.5)
check.done()
