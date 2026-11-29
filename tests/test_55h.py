"""5.5.2: changing the content filter makes albums it skipped or trimmed worth another go."""
import os, sys, json, tempfile, time, queue
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
fake = start_fake(); patch_network(mod, fake)
lib = tmp / "lib"


def vid(aid, n, dur):
    path = f"/v5/900/{aid}/f{n}_720p.mp4"
    fake.files.setdefault(path, os.urandom(2000 + n))
    return {"sources": [(f"https://v5.erome.com/900/{aid}/f{n}_720p.mp4", 720)], "duration": dur}


def opts(minimum):
    return {"out_dir": str(lib), "media_filter": "all", "min_video_sec": minimum, "rescan": False,
            "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1, "file_delay": 0, "album_delay": 0,
            "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}


def run(urls, o):
    q = queue.Queue(); w = mod.Worker(q, urls, o); w.start(); w.join(60)
    return [i for i in drain(q) if i[0] == "album" and i[2] != "active"]


def files(aid):
    return sorted(p.name for p in lib.glob(f"*{aid}*/*.mp4"))


fake.pages["/www/a/MIXD0001"] = fake.album_html("Mixed lengths", "someone", videos=[vid("MIXD0001", 1, "0:10"), vid("MIXD0001", 2, "1:00")])
fake.pages["/www/a/SHRT0001"] = fake.album_html("Only short", "someone", videos=[vid("SHRT0001", 1, "0:10")])
mixed, short = mod.album_url_for("MIXD0001"), mod.album_url_for("SHRT0001")

print("=== skip videos shorter than 30s ===")
ev = run([mixed, short], opts(30))
check("mixed album: only the long video", len(files("MIXD0001")) == 1, files("MIXD0001"))
check("short album: skipped, nothing matched", ev[-1][2] == "skipped" and "nothing matches" in ev[-1][3], ev)
check("the mixed album counts as complete", "MIXD0001" in mod.read_lines(lib / mod.COMPLETED_NAME))
check("and the filter that trimmed it is remembered", json.loads((lib / mod.TRIMMED_NAME).read_text()) == {"MIXD0001": "all|30"})
ev = run([mixed, short], opts(30))
check("same filter again: both skipped without reading the pages", [e[3] for e in ev] == ["completed earlier", "nothing matched the content filter last time"], ev)
sig5 = mod.filter_signature(opts(5))
check("a new filter: both are worth another go", mod.filter_changed_albums(lib, sig5) == {"MIXD0001", "SHRT0001"})
check("the same filter: neither", mod.filter_changed_albums(lib, mod.filter_signature(opts(30))) == set())

print("=== lower it to 5s ===")
ev = run([mixed, short], opts(5))
check("mixed album: the short video arrives too", len(files("MIXD0001")) == 2, (files("MIXD0001"), ev))
check("short album: downloaded now", len(files("SHRT0001")) == 1, (files("SHRT0001"), ev))
check("nothing is trimmed any more", json.loads((lib / mod.TRIMMED_NAME).read_text()) == {})
check("so a later filter change has nothing to look at again", mod.filter_changed_albums(lib, mod.filter_signature(opts(60))) == set())
ev = run([mixed], opts(5))
check("an album with nothing left out stays skipped under a new filter", ev and ev[-1][3] == "completed earlier", ev)

print("=== the window: Start picks them up ===")
fake.pages["/www/a/SHRT0002"] = fake.album_html("Short too", "someone", videos=[vid("SHRT0002", 1, "0:10")])
short2 = mod.album_url_for("SHRT0002")
run([short2], opts(30))
mod.save_config({"out_dir": str(lib), "welcomed": True, "min_video_sec": 30})
import tkinter as tk
from tkinter import messagebox
rt, _ = mod.make_root("darkly"); app = mod.App(rt)
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
app.add_urls([short2, mixed]); pump(0.1)
app._set_row(short2, "skipped", "nothing matches the content filter"); app._set_row(mixed, "done", "done")
started = []
class FakeWorker:
    def __init__(self, q, urls, o): started.append((list(urls), o["min_video_sec"]))
    def start(self): pass
    def is_alive(self): return False
real_worker = mod.Worker; mod.Worker = FakeWorker
infos = []; messagebox.showinfo = lambda *a, **k: infos.append(a)
app.start(); pump(0.1)
check("same filter: nothing to do", not started and infos, (started, infos))
app.mindur_var.set("5"); app.start(); pump(0.1)
check("lower minimum: the skipped album runs again, the complete one does not", started and started[-1] == ([short2], 5), started)
mod.Worker = real_worker
app.quit_app(); pump(0.3)
check.done()
