"""5.5.2: albums deleted from Erome are marked in the Library."""
import os, sys, json, tempfile, time, queue, csv, threading
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
fake = start_fake(); patch_network(mod, fake)
lib = tmp / "lib"
mod.COVER_LOOKUP_GAP = 0


def vid(aid, n):
    path = f"/v5/900/{aid}/f{n}_720p.mp4"
    fake.files.setdefault(path, os.urandom(2000 + n))
    return {"sources": [(f"https://v5.erome.com/900/{aid}/f{n}_720p.mp4", 720)], "duration": "1:00"}


def page(aid, title, count=1):
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, "someone", videos=[vid(aid, i) for i in range(1, count + 1)])


def run(urls):
    o = {"out_dir": str(lib), "media_filter": "all", "min_video_sec": 0, "rescan": True,
         "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1, "file_delay": 0, "album_delay": 0,
         "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}
    q = queue.Queue(); w = mod.Worker(q, urls, o); w.start(); w.join(60)
    return [i for i in drain(q) if i[0] == "album" and i[2] != "active"]


print("=== the record ===")
lib.mkdir(parents=True)
check("nothing recorded: empty", mod.read_gone(lib) == {})
check("marking one", mod.update_gone(lib, gone=["AAAA0001"]) == ["AAAA0001"] and "AAAA0001" in mod.read_gone(lib))
check("it lives in the library folder", (lib / mod.GONE_NAME).is_file())
day = mod.read_gone(lib)["AAAA0001"]
check("marking it again changes nothing", mod.update_gone(lib, gone=["AAAA0001"]) == [] and mod.read_gone(lib)["AAAA0001"] == day)
check("back on Erome: the mark goes", mod.update_gone(lib, back=["AAAA0001"]) == ["AAAA0001"] and mod.read_gone(lib) == {})
(lib / mod.GONE_NAME).write_text("not json")
check("a broken file reads as empty", mod.read_gone(lib) == {})
(lib / mod.GONE_NAME).write_text(json.dumps({"OK": "2026-01-01", "BAD": 5}))
check("only proper entries are kept", mod.read_gone(lib) == {"OK": "2026-01-01"})
(lib / mod.GONE_NAME).unlink()

print("=== the downloader marks and clears it ===")
page("KEEP0001", "Still here"); page("DELE0001", "Soon gone", 2)
run([mod.album_url_for("KEEP0001"), mod.album_url_for("DELE0001")])
check("both downloaded, nothing marked", mod.read_gone(lib) == {})
del fake.pages["/www/a/DELE0001"]
ev = run([mod.album_url_for("DELE0001")])
check("a re-check finds it gone (404)", ev and ev[-1][2] == "failed", ev)
check("and marks it deleted", "DELE0001" in mod.read_gone(lib))
page("DELE0001", "Soon gone", 2)
run([mod.album_url_for("DELE0001")])
check("back on Erome: the downloader clears the mark", "DELE0001" not in mod.read_gone(lib))
del fake.pages["/www/a/DELE0001"]

print("=== the check ===")
albums = {a["id"]: a for a in mod.scan_library(lib)}
check("scan: no mark yet", albums["DELE0001"]["gone"] == "" and albums["KEEP0001"]["gone"] == "")
logs = []; stop = threading.Event()
gone, there, errors = mod.check_albums_on_erome(lib, list(albums.values()), mod.bare_session(), lambda m, *a: logs.append(m), stop, gap=0)
check("finds the deleted one", gone == ["DELE0001"] and there == ["KEEP0001"] and not errors, (gone, there, errors))
check("says so in the log", any("Soon gone" in m for m in logs), logs)
albums = {a["id"]: a for a in mod.scan_library(lib)}
check("scan: the mark is on the album, with the day", albums["DELE0001"]["gone"] and albums["KEEP0001"]["gone"] == "")
fake.behave["/www/a/KEEP0001"] = ["throttle", "throttle", "throttle"]
# a slow-down request waits 30s; this stand-in returns at once
class QuickStop:
    def __init__(self): self.n = 0
    def is_set(self): return False
    def wait(self, s): self.n += 1; return False
qs = QuickStop()
gone, there, errors = mod.check_albums_on_erome(lib, [albums["KEEP0001"]], mod.bare_session(), lambda m, *a: logs.append(m), qs, gap=0)
check("Erome says slow down: waits and asks again, not marked deleted", gone == [] and errors == ["KEEP0001"] and qs.n >= 2, (gone, there, errors, qs.n))
check("still not marked", "KEEP0001" not in mod.read_gone(lib))
stop.set()
gone, there, errors = mod.check_albums_on_erome(lib, list(albums.values()), mod.bare_session(), lambda m, *a: logs.append(m), stop, gap=0)
check("a cancelled check stops at once", gone == [] and there == [])
stop.clear()

print("=== the cover lookup marks it too ===")
make = lib / "Old_COVG0001"; make.mkdir()
(make / "v.mp4").write_bytes(os.urandom(300))
(make / "info.json").write_text(json.dumps({"album_id": "COVG0001", "title": "Old", "files": [{"name": "v.mp4", "source_name": "v.mp4"}]}))
real_ff = mod.ffmpeg_path; mod.ffmpeg_path = lambda: None
a = {x["id"]: x for x in mod.scan_library(lib)}["COVG0001"]
check("no picture for a deleted album", mod.make_thumbnail(a) is None)
check("and it is marked deleted", "COVG0001" in mod.read_gone(lib))
mod.ffmpeg_path = real_ff

print("=== CSV ===")
out = tmp / "lib.csv"; mod.export_library_csv(mod.scan_library(lib), out)
rows = {r["album_id"]: r for r in csv.DictReader(open(out, encoding="utf-8"))}
check("the CSV has the deleted day", rows["DELE0001"]["album_deleted_from_erome"] and rows["KEEP0001"]["album_deleted_from_erome"] == "")

print("=== the window ===")
mod.save_config({"out_dir": str(lib), "welcomed": True})
import tkinter as tk
from tkinter import messagebox
rt, _ = mod.make_root("darkly"); app = mod.App(rt); rt.geometry("1160x860+0+0")
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
def wait(cond, s=20):
    end = time.time() + s
    while time.time() < end:
        rt.update()
        if cond(): return True
        time.sleep(0.02)
    return False
app.nb.select(app.tab_library); app.refresh_library()
check("library scanned", wait(lambda: len(app.lib_albums) >= 3), len(app.lib_albums))
check("the filter list has Deleted from Erome", "Deleted from Erome" in mod.LIB_FILTERS)
app.lib_filter_var.set("Deleted from Erome"); app._render_library()
check("the filter shows only deleted albums", sorted(a["id"] for a in app.lib_view) == ["COVG0001", "DELE0001"], [a["id"] for a in app.lib_view])
check("the status says so", all("deleted from Erome" in app.lib_tree.item(i, "values")[5] for i in app.lib_tree.get_children()))
app.lib_filter_var.set(mod.LIB_FILTERS[0])
app.lib_sort_var.set("Deleted from Erome first"); app._lib_sort_picked()
check("the sort puts deleted albums first", [a["id"] for a in app.lib_view][-1] == "KEEP0001" and all(a["gone"] for a in app.lib_view[:2]), [a["id"] for a in app.lib_view])
app.lib_mode_var.set("grid"); app._lib_mode_changed(); pump(0.4)
texts = [app.lib_grid.canvas.itemcget(i, "text") for i in app.lib_grid.canvas.find_withtag("tile") if app.lib_grid.canvas.type(i) == "text"]
check("the covers show a deleted badge", texts.count("deleted from Erome") == 2, texts)
gc = app.lib_grid.canvas
counts = sorted(gc.itemcget(i, "text") for i in gc.find_withtag("count") if gc.type(i) == "text")
check("each cover shows its file count top right", counts == sorted(str(a["present"]) for a in app.lib_view), counts)
app.lib_mode_var.set("list"); app._lib_mode_changed(); pump(0.2)
target = next(i for i in app.lib_tree.get_children() if app.lib_view[int(i)]["id"] == "DELE0001")
app.lib_tree.selection_set(target)
popped = []; app._popup = lambda event, entries: popped.append([x[0] for x in entries if x])
app._lib_popup(None)
check("right-click offers the check", popped and "Check if still on Erome" in popped[-1], popped)
page("DELE0001", "Soon gone", 2)
real_check = mod.check_albums_on_erome
mod.check_albums_on_erome = lambda *a, **k: real_check(*a, **dict(k, gap=0))
app.lib_check_gone()
check("checking it again: back on Erome, the mark goes", wait(lambda: not (app.task and app.task.is_alive()) and "DELE0001" not in mod.read_gone(lib)) and (pump(0.3) or True)
      and not next(a for a in app.lib_albums if a["id"] == "DELE0001")["gone"])
asked = []; messagebox.askyesno = lambda *a, **k: asked.append(a) or True
app.check_gone_all()
check("the Tools button checks every album", wait(lambda: not (app.task and app.task.is_alive())) and sorted(mod.read_gone(lib)) == ["COVG0001"], mod.read_gone(lib))
check("a small library is not asked about first", not asked)
app.quit_app(); pump(0.3)
check.done()
