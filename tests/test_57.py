"""5.7.0: albums left out of liked and watchlist fetches; columns keep a dragged width."""
import os, sys, json, tempfile, time
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
fake = start_fake(); patch_network(mod, fake)
lib = tmp / "lib"; lib.mkdir(parents=True)
U = mod.album_url_for
SIG = "all|0"     # the default content filter


def vid(aid):
    path = f"/v5/900/{aid}/f1_720p.mp4"
    fake.files.setdefault(path, os.urandom(3000))
    return {"sources": [(f"https://v5.erome.com/900/{aid}/f1_720p.mp4", 720)], "duration": "1:00"}


for aid in ("DONE0001", "MINE0001", "GONE0001", "FILT0001", "NEWW0001"):
    fake.pages[f"/www/a/{aid}"] = fake.album_html(f"Album {aid}", "someone", videos=[vid(aid)])
del fake.pages["/www/a/GONE0001"]
LISTING = ["DONE0001", "MINE0001", "GONE0001", "FILT0001", "NEWW0001"]
fake.pages["/www/someone?page=1"] = fake.listing_html(LISTING)
fake.pages["/www/someone?page=2"] = fake.listing_html([])
fake.pages["/www/someone"] = fake.listing_html(LISTING)

print("=== the records ===")
check("nothing left out yet", mod.read_left_out(lib) == {} and mod.left_out_albums(lib, SIG) == {})
check("leaving one out", mod.set_left_out(lib, add={"MINE0001": {"title": "Mine", "uploader": "someone"}}))
rec = mod.read_left_out(lib)["MINE0001"]
check("it keeps the title, uploader and day", rec["title"] == "Mine" and rec["uploader"] == "someone" and len(rec["date"]) == 10, rec)
check("it lives in the library folder", (lib / mod.LEFT_OUT_NAME).is_file())
check("leaving it out again changes nothing", not mod.set_left_out(lib, add={"MINE0001": {}}))
mod.update_gone(lib, gone=["GONE0001", "DONE0001"])
(lib / mod.FILTERED_NAME).write_text(json.dumps({"FILT0001": SIG}))
(lib / mod.COMPLETED_NAME).write_text("DONE0001\n")
left = mod.left_out_albums(lib, SIG)
check("each with its reason; a downloaded album is not counted", left == {"MINE0001": "you", "GONE0001": "gone", "FILT0001": "filter"}, left)
check("another content filter: the filtered album is read again", "FILT0001" not in mod.left_out_albums(lib, "videos|0"))
check("a 410 or 404 reads as deleted from Erome", 'f"deleted from Erome ({code})"' in Path(mod.__file__).read_text(encoding="utf-8"))

print("=== the daily run leaves them out ===")
mod.save_config({"out_dir": str(lib), "welcomed": True, "file_delay": 0, "album_delay": 0,
                 "watchlist": {"someone": {}}})
fake.hits.clear()
code = mod.headless_run(no_liked=True, no_queue=True)
pages = [h[0] for h in fake.hits if h[0].startswith("/www/a/")]
check("only the new album was read", code == 0 and pages == ["/www/a/NEWW0001"], (code, pages))
runlog = (lib / mod.RUN_LOG).read_text()
check("the run log counts the ones left out", "3 left out" in runlog, runlog[-400:])
(lib / mod.COMPLETED_NAME).write_text("DONE0001\n")   # forget NEWW0001 for the window test

print("=== the window ===")
mod.save_config({"out_dir": str(lib), "welcomed": True, "file_delay": 0, "album_delay": 0,
                 "watchlist": {"someone": {}}})
import tkinter as tk
mod.messagebox.showinfo = lambda *a, **k: None
mod.messagebox.askyesno = lambda *a, **k: True
rt, _ = mod.make_root("darkly"); app = mod.App(rt); rt.geometry("1160x860+0+0")
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
def wait(cond, s=15):
    end = time.time() + s
    while time.time() < end:
        rt.update()
        if cond(): return True
        time.sleep(0.02)
    return False
logtext = lambda: app.log_text.get("1.0", "end")
pump()
check("the Left out sub-tab counts them", app.watch_nb.tab(app.left_out_tab, "text").strip() == "Left out (3)", app.watch_nb.tab(app.left_out_tab, "text"))
rows = {i: app.left_tree.item(i, "values") for i in app.left_tree.get_children()}
check("each row says why", rows["MINE0001"][3] == "You left it out" and rows["GONE0001"][3] == "Deleted from Erome" and rows["FILT0001"][3] == "Your content filter skips it", rows)
check("the title you left it out with is shown", rows["MINE0001"][0] == "Mine", rows["MINE0001"])
app.watch_check(True)
check("a watchlist check queues only the new album", wait(lambda: not app.listing.is_alive() and list(app.rows) == [U("NEWW0001")], 10), list(app.rows))
check("and says what it left out", "Left out: 1 skipped by your content filter, 1 deleted from Erome, 1 you left out" in logtext(), logtext()[-500:])

print("=== leaving out from the queue, and taking it back ===")
app.tree.selection_set(U("NEWW0001")); app.leave_out_selected(); pump()
check("it leaves the queue", U("NEWW0001") not in app.rows)
check("it is recorded with its reason", mod.read_left_out(lib).get("NEWW0001") is not None and app.watch_nb.tab(app.left_out_tab, "text").strip() == "Left out (4)")
app.watch_check(True)
check("the next check does not bring it back", wait(lambda: not app.listing.is_alive(), 10) and pump() is None and U("NEWW0001") not in app.rows, list(app.rows))
check("the queue menu offers it", "leave_out_selected" in Path(mod.__file__).read_text(encoding="utf-8"))
app.left_tree.selection_set(["NEWW0001", "GONE0001", "FILT0001"]); app.left_out_restore(); pump()
check("Download after all: queued again", U("NEWW0001") in app.rows and U("GONE0001") in app.rows, list(app.rows))
check("...and no longer left out", "NEWW0001" not in mod.read_left_out(lib) and "GONE0001" not in mod.read_gone(lib))
check("a filtered one stays, with a hint to change the filter", U("FILT0001") not in app.rows and "Change the filter" in logtext())
check("the list follows", app.watch_nb.tab(app.left_out_tab, "text").strip() == "Left out (2)", app.watch_nb.tab(app.left_out_tab, "text"))

print("=== columns keep a dragged width ===")
app.clear_queue(); app.add_urls([U("NEWW0001")])
app.nb.select(0); pump(0.5)
tree = app.tree
before = {c: tree.column(c, "width") for c in ("album", "files", "status")}
edge = next((x for x in range(before["album"] - 6, before["album"] + 8)
             if tree.identify_region(x, 8) == "separator"), None)
check("the edge after Album is a separator", edge is not None, before)
if edge is not None:
    tree.event_generate("<ButtonPress-1>", x=edge, y=8); pump(0.05)
    tree.event_generate("<B1-Motion>", x=edge + 40, y=8); pump(0.05)
    tree.event_generate("<B1-Motion>", x=edge + 80, y=8); pump(0.05)
    tree.event_generate("<ButtonRelease-1>", x=edge + 80, y=8); pump(0.6)
    after = {c: tree.column(c, "width") for c in ("album", "files", "status")}
    check("Album is wider and stays wider", abs(after["album"] - before["album"] - 80) <= 4, (before, after))
    check("the column to its right gave the room", after["files"] + after["status"] < before["files"] + before["status"], (before, after))
    check("only Album stretches again afterwards", tree.column("album", "stretch") and not tree.column("status", "stretch"))
    rt.geometry("1260x860"); pump(0.6)
    check("a wider window still goes to Album", tree.column("album", "width") > after["album"], tree.column("album", "width"))
    saved = (app.cfg.get("column_widths") or {}).get("queue") or {}
    check("the widths are kept in the settings", saved.get("album") == after["album"], saved)
    pump(1.2)
    check("...and written to disk", (json.loads(mod.CONFIG_PATH.read_text()).get("column_widths") or {}).get("queue", {}).get("album") == after["album"])
check("the Library list has its widths kept too", 'name="library"' in Path(mod.__file__).read_text(encoding="utf-8"))
app.quit_app(); pump(0.3)
check.done()
