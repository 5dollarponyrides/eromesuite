"""January 2027 audit, window part: the Library after changes, canceled tools, failed fetches."""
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


def make_album(aid, title, uploader, files, day):
    d = lib / f"{title}_{aid}"; d.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, size in files:
        if size is not None: (d / name).write_bytes(os.urandom(size))
        entries.append({"name": name, "source_name": name})
    (d / "info.json").write_text(json.dumps({"album_id": aid, "title": title, "uploader": uploader,
                                             "files": entries, "downloaded_at": f"{day}T10:00:00"}))


make_album("UPAA0001", "Beach", "anna", [("a.mp4", 1000), ("b.jpg", 500)], "2026-11-01")
make_album("UPAA0002", "Hills", "Anna", [("c.mp4", 2000), ("gone.mp4", None)], "2026-12-05")
make_album("UPBB0001", "City", "bob", [("d.mp4", 100)], "2026-10-10")
make_album("UPNO0001", "Nameless", "", [("e.mp4", 50)], "2026-09-09")

print("=== the window ===")
mod.save_config({"out_dir": str(lib), "welcomed": True, "watchlist": {"bob": {"known": 120, "new": 0, "checked": "2026-12-01 10:00"}}})
import tkinter as tk
mod.messagebox.showinfo = lambda *a, **k: None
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
app.nb.select(app.tab_library); app.refresh_library()
check("library scanned", wait(lambda: len(app.lib_albums) == 4), len(app.lib_albums))
logs = lambda: app.log_box.get("1.0", "end") if hasattr(app, "log_box") else ""
said = []; real_log = app.log
app.log = lambda msg, *a, **k: (said.append(msg), real_log(msg, *a, **k))[1]
rows = lambda: len(app.lib_tree.get_children())
idle = lambda: not (app.task and app.task.is_alive()) and app.q.empty()

print("=== a download that ends while the Library is showing ===")
make_album("UPCC0001", "New one", "carl", [("n.mp4", 10)], "2027-01-01")
app._on_done(dict.fromkeys(("files", "failed", "bytes", "albums_done", "albums_skipped", "albums_failed", "dead", "renamed"), 0), False, False)
app._render_library()
check("the list is not emptied", rows() >= 4, rows())
check("and picks up the new album by itself", wait(lambda: rows() == 5), rows())
app.nb.select(app.tab_download); pump(0.2); app._library_stale()
check("elsewhere it waits for the tab", app._lib_stale and not app.lib_loading)
app.nb.select(app.tab_library)
check("then reads it again", wait(lambda: not app._lib_stale and not app.lib_loading and rows() == 5))

print("=== another library folder ===")
other = tmp / "other"; other.mkdir()
app.refresh_library(); app.out_var.set(str(other))
check("the old albums are gone at once", rows() == 0 and not app.lib_view)
check("a scan of the old folder that lands late is not shown", wait(lambda: not app.lib_loading) and not app.lib_albums, len(app.lib_albums))
app.out_var.set(str(lib)); app.refresh_library(); wait(lambda: rows() == 5)

print("=== canceled tools ===")
real_scan, real_dupes = mod.scan_library, mod.find_duplicates
def slow(*a, **k):
    stop = k.get("stop") or (a[1] if len(a) > 1 else None)
    if stop is not None: stop.wait(5)
    return []
mod.scan_library = slow
app.run_health(); pump(0.2); app.cancel_task(); wait(idle); pump(0.2)
check("health check: canceled, the Library stays", any("Health check canceled" in m for m in said) and rows() == 5, said[-4:])
mod.scan_library = real_scan
mod.find_duplicates = lambda root, exts, stop=None, progress=None: slow(stop=stop)
app.find_dupes(); pump(0.2); app.cancel_task(); wait(idle); pump(0.2)
check("duplicates: canceled, not 'none found'", any("Duplicate scan canceled" in m for m in said) and not any("No duplicate files" in m for m in said), said[-4:])
mod.find_duplicates = real_dupes

print("=== check for deleted albums without opening the Library ===")
app.lib_albums = []; app._render_library()
asked = []; app._check_gone = lambda albums: asked.append(len(albums))
app.check_gone_all()
check("it scans off the window thread, fills the Library, then checks", wait(lambda: asked == [5]) and rows() == 5, (asked, rows()))

print("=== covers ===")
app.lib_grid._select({4}); app.lib_grid.anchor = 4
app.lib_search_var.set("city"); app._render_library()
check("the shift-click start is forgotten when the list changes", app.lib_grid.anchor is None)
app.lib_search_var.set(""); app.lib_grid.thumb_of = {"A": None, "B": "x"}
app.refresh_library(); wait(lambda: not app.lib_loading)
check("Refresh gives failed covers another try", "A" not in app.lib_grid.thumb_of and "B" in app.lib_grid.thumb_of)

print("=== a list that could not be read ===")
relogins = []; app._relogin = lambda then=None: relogins.append(1)
app._on_listing({"kind": "watch", "name": "bob", "problem": "HTTP 429"}, [], False)
check("a profile keeps its last count", app.watch["bob"]["known"] == 120 and app.watch["bob"]["checked"] == "2026-12-01 10:00", app.watch["bob"])
app._known_done, app._left_out = set(), {}
app._on_listing({"kind": "liked", "name": "liked", "problem": "HTTP 429", "logged_in": None}, [], False)
check("the liked list does not ask for a login", not relogins and any("could not be read" in m for m in said), said[-3:])
app._on_listing({"kind": "liked", "name": "liked", "problem": "x", "logged_in": False}, [], False)
check("unless the login really ended", relogins == [1])

print("=== settings held by another program ===")
app.add_urls([mod.album_url_for("QQQQ0001")]); app._save_config(); time.sleep(0.05)
os.utime(mod.CONFIG_PATH)
real_read = mod.read_config
def unreadable(): raise mod.ConfigUnreadable("in use")
mod.read_config = unreadable
app._sync_from_disk()
check("the queue is not taken for finished", app.rows[mod.album_url_for("QQQQ0001")]["state"] == "queued")
mod.read_config = real_read

print("=== closing during a rename ===")
import threading
hold = threading.Event()
app.run_task("Rename", lambda stop: hold.wait(20)); pump(0.1)
closed = []; app.root.destroy, real_destroy = (lambda: closed.append(1)), app.root.destroy
app.quit_app(); pump(0.5)
check("the window waits for it", not closed)
hold.set(); wait(lambda: closed)
check("and then closes", closed == [1])
app.root.destroy = real_destroy
check.done()
