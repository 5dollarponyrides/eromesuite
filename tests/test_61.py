"""Fixes from the January 2027 audit: files, records and settings that could get lost."""
import os, sys, json, queue, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
mod.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.json"
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
S = lambda alb, n: f"https://s5.erome.com/900/{alb}/{n}"

def put(alb, *names):
    for n in names:
        fake.files[f"/{'s5' if n.endswith('jpg') else 'v5'}/900/{alb}/{n}"] = (n.encode() + b"-") * 400

def publish(alb, title, videos=(), images=()):
    fake.pages[f"/www/a/{alb}"] = fake.album_html(
        title, "someone", videos=[{"sources": [(V(alb, v), 720) if isinstance(v, str) else None],
                                   "duration": d} for v, d in videos], images=[S(alb, i) for i in images])

def run(root, albums, **kw):
    o = {"out_dir": str(root), "media_filter": "all", "min_video_sec": 0, "max_video_sec": 0,
         "skip_words": [], "only_words": [], "rescan": False, "path_template": mod.DEFAULT_TEMPLATE,
         "parallel": 1, "file_delay": 0, "album_delay": 0, "speed_limit": 0, "cookie": "",
         "browser": "firefox", "auto_rename": False, "rescan_ids": ()}
    o.update(kw)
    q = queue.Queue()
    w = mod.Worker(q, [mod.album_url_for(a) for a in albums], o)
    w.start(); w.join(60)
    return {mod.album_id_of(e[1]): e[2] for e in drain(q) if e[0] == "album"}, w.stats

new = lambda: Path(tempfile.mkdtemp()) / "lib"
files = lambda root, ext=".mp4": {p.name: p.read_bytes()[:12] for p in root.rglob("*" + ext)}
content = lambda root: sorted(b.split(b".")[0].decode() for b in files(root).values())
done = lambda root: mod.read_lines(root / mod.COMPLETED_NAME)

print("=== numbered names: a new file never replaces one you have ===")
for par in (1, 3):
    root = new(); T = "{title}_{id}/{title}_{n}{ext}"
    put("NUMB0001", "old1.mp4", "old2.mp4", "first.mp4")
    publish("NUMB0001", "Trip", [("old1.mp4", "1:00"), ("old2.mp4", "1:00")])
    run(root, ["NUMB0001"], path_template=T, parallel=par)
    publish("NUMB0001", "Trip", [("first.mp4", "0:05"), ("old1.mp4", "1:00"), ("old2.mp4", "1:00")])
    run(root, ["NUMB0001"], path_template=T, parallel=par, rescan=True)
    check(f"all three are on disk ({par} at a time)", content(root) == ["first", "old1", "old2"], files(root))
    a = mod.scan_library(root)[0]
    names = [e["name"] for e in mod.load_info(next(root.rglob("info.json")))["files"]]
    check("and recorded under three names", len(set(names)) == 3 and not a["missing"] and a["present"] == 3, names)

print("=== a passing error is not a dead file ===")
root = new()
fake.pages["/www/a/FLAK0001"] = fake.album_html("Flaky", "x", videos=[
    {"sources": [(V("FLAK0001", "a_720p.mp4"), 720), (V("FLAK0001", "a_480p.mp4"), 480)]}])
real = mod.download_file
def flaky(session, url, *a, **k):
    if "720p" in url: raise IOError("timed out")
    return real(session, url, *a, **k)
mod.download_file = flaky
got, stats = run(root, ["FLAK0001"])
mod.download_file = real
check("counted as failed, not dead, and not completed", got["FLAK0001"] == "partial" and not stats["dead"] and not done(root), (got, stats))
put("FLAK0001", "a_720p.mp4")
check("so the next run gets it", run(root, ["FLAK0001"])[0]["FLAK0001"] == "done" and len(files(root)) == 1)

print("=== a completed album with a new file that fails ===")
root = new(); put("GROW0001", "a.mp4")
publish("GROW0001", "Grow", [("a.mp4", "1:00")]); run(root, ["GROW0001"])
publish("GROW0001", "Grow", [("a.mp4", "1:00"), ("b.mp4", "1:00")])
mod.download_file = lambda s, url, *a, **k: (_ for _ in ()).throw(IOError("no"))
run(root, ["GROW0001"], rescan=True); mod.download_file = real
check("is no longer completed", done(root) == [], done(root))
put("GROW0001", "b.mp4"); run(root, ["GROW0001"])
check("so a normal run fetches the file", len(files(root)) == 2 and done(root) == ["GROW0001"])

print("=== an album that cannot be written ===")
for par in (1, 2):
    root = new(); put("EEEE0001", "a.mp4"); put("FFFF0001", "b.mp4")
    publish("EEEE0001", "Blocked", [("a.mp4", "1:00")]); publish("FFFF0001", "Fine", [("b.mp4", "1:00")])
    root.mkdir(parents=True); (root / "Blocked_EEEE0001").write_text("a file is in the way")
    got, stats = run(root, ["EEEE0001", "FFFF0001"], parallel=par)
    check(f"it fails and the next one still downloads ({par} at a time)",
          got["EEEE0001"] in ("partial", "failed") and got["FFFF0001"] == "done" and done(root) == ["FFFF0001"], (got, done(root)))

print("=== a narrower filter keeps what is known about renamed files ===")
root = new(); put("FILT0001", "v.mp4", "p.jpg")
publish("FILT0001", "Trip", [("v.mp4", "1:00")], ["p.jpg"])
run(root, ["FILT0001"], auto_rename=True)
run(root, ["FILT0001"], rescan=True, media_filter="images", auto_rename=True)
run(root, ["FILT0001"], rescan=True, auto_rename=True)
a = mod.scan_library(root)[0]
check("the renamed video is not missing", not a["missing"] and list(files(root)) == ["Trip.mp4"], (a["missing"], files(root)))

print("=== renames ===")
root = new(); d1 = root / "A_AAAA1111"; d2 = root / "B_BBBB2222"
for d in (d1, d2):
    d.mkdir(parents=True)
    for n in ("x.mp4", "y.mp4"): (d / n).write_bytes(n.encode())
plan = [(d / a, b) for d in (d1, d2) for a, b in (("x.mp4", "y.mp4"), ("y.mp4", "z.mp4"))]
stop = threading.Event()
rows, _ = mod.apply_renames(plan, root, lambda *a: stop.set(), stop=stop)
check("stopping finishes the folder, logs it and leaves the rest",
      len(rows) == 2 == len(mod.read_rename_log(root)) and (d1 / "z.mp4").read_bytes() == b"y.mp4" and sorted(p.name for p in d2.iterdir()) == ["x.mp4", "y.mp4"], rows)
orig = Path.rename; n = [0]
def dies(self, target):
    n[0] += 1
    if n[0] > 2: raise KeyboardInterrupt
    return orig(self, target)
Path.rename = dies
try: mod.apply_renames(plan[2:], root, lambda *a: None)
except KeyboardInterrupt: pass
Path.rename = orig
check("killed half way, the scratch names still tell the originals", sorted(p.name.split("_")[-1] for p in d2.iterdir()) == ["x.mp4.rntmp", "y.mp4.rntmp"], [p.name for p in d2.iterdir()])
d = root / "C_CCCC3333"; d.mkdir()
for n_, c in (("new.mp4", "other"), ("T_01.mp4", "one"), ("T_02.mp4", "two")): (d / n_).write_text(c)
mod.apply_renames([(d / "T_01.mp4", "new.mp4"), (d / "T_02.mp4", "T_01.mp4")], root, lambda *a: None)
check("a target whose holder could not move is not overwritten", sorted(p.read_text() for p in d.iterdir()) == ["one", "other", "two"])

print("=== duplicates in a flat layout ===")
root = new(); put("FLAT0001", "x.mp4"); put("FLAT0002", "y.mp4")
fake.files["/v5/900/FLAT0002/y.mp4"] = fake.files["/v5/900/FLAT0001/x.mp4"]
publish("FLAT0001", "One", [("x.mp4", "1:00")]); publish("FLAT0002", "Two", [("y.mp4", "1:00")])
run(root, ["FLAT0001", "FLAT0002"], path_template="{title}_{id}_{file}")
moved, _ = mod.move_duplicates(root, mod.find_duplicates(root, mod.VIDEO_EXT), lambda *a: None)
lib = mod.scan_library(root)
check("the moved copy is not reported missing", moved == 1 and not any(a["missing"] for a in lib) and sum(a["dup"] for a in lib) == 1, [(a["missing"], a["dup"]) for a in lib])
mod.restore_duplicates(root, lambda *a: None)
check("and is normal again once put back", sum(a["dup"] for a in mod.scan_library(root)) == 0)
d = root / "[OF] x"; d.mkdir(); (d / "a.mp4.deadbeef.part").write_bytes(b"1"); mod.clean_parts(d / "a.mp4")
check("partials are cleaned in folders with brackets", not list(d.iterdir()))

print("=== settings that cannot be read for a moment ===")
mod.save_config({"out_dir": "D:/lib", "queue": [["u", "", ""]]})
orig_read = Path.read_text; bad = [0]
def locked(self, *a, **k):
    if self == mod.CONFIG_PATH and bad[0] > 0:
        bad[0] -= 1; raise PermissionError("in use")
    return orig_read(self, *a, **k)
Path.read_text = locked
bad[0] = 2
check("a short lock is waited out", mod.load_config().get("out_dir") == "D:/lib")
bad[0] = 99
check("a long one saves nothing", mod.change_config(lambda c: c.update(watchlist={})) is None)
bad[0] = 0; Path.read_text = orig_read
check("the settings are intact", mod.load_config().get("out_dir") == "D:/lib" and "watchlist" not in mod.load_config())
mod.CONFIG_PATH.write_text('\ufeff{"out_dir": "X"}', encoding="utf-8")
check("a byte order mark (Notepad) is fine", mod.load_config() == {"out_dir": "X"})
mod.CONFIG_PATH.write_text('{"out_dir": ')
check("a broken file is set aside", mod.load_config() == {} and mod.CONFIG_PATH.with_name(mod.CONFIG_PATH.name + ".bad").exists())
mod.CONFIG_PATH.unlink()
check("no file: defaults", mod.read_config() == {})

print("=== no answer is not a logout ===")
fake.pages["/www/user/liked"] = fake.listing_html(["AAA11111"])
fake.behave["/www/user/liked"] = ["throttle"]
check("429: cannot tell", mod.session_logged_in(mod.make_session()) is None)
check("normal: logged in", mod.session_logged_in(mod.make_session()) is True)
fake.pages["/www/bob?page=1"] = fake.listing_html(["BOB00001"]); fake.pages["/www/bob"] = fake.listing_html([])
fake.behave["/www/bob"] = ["throttle"]; why = []
got = mod.fetch_listing_albums(mod.make_session(), f"{mod.BASE}/bob", lambda *a: None, threading.Event(), why)
check("a profile that could not be read says so", got == [] and why == ["HTTP 429"], (got, why))

print("=== a lock left behind ===")
if sys.platform.startswith("linux"):
    root = new(); root.mkdir(parents=True); lock = root / mod.LOCK_NAME
    lock.write_text(f"{os.getppid()}\n")
    check("a program that was running then still holds it", mod.foreign_run(root) == os.getppid())
    os.utime(lock, (1e9, 1e9))
    check("one that started long after the lock does not", mod.foreign_run(root) is None)
check("this process's start time is known", abs((mod.pid_started(os.getpid()) or 0) - time.time()) < 3600 or sys.platform == "darwin", mod.pid_started(os.getpid()))
check.done()
