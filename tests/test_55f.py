"""5.5.0 part 6: watched albums, looked at again for files added later."""
import os, sys, json, tempfile, time, queue
from datetime import datetime, timedelta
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


def vid(aid, n):
    path = f"/v5/900/{aid}/f{n}_720p.mp4"
    fake.files.setdefault(path, os.urandom(2000 + n))
    return {"sources": [(f"https://v5.erome.com/900/{aid}/f{n}_720p.mp4", 720)], "duration": "1:00"}


def page(aid, title, count, uploader="someone"):
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, uploader, videos=[vid(aid, i) for i in range(1, count + 1)])


def opts(**kw):
    o = {"out_dir": str(lib), "media_filter": "all", "min_video_sec": 0, "rescan": False,
         "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1, "file_delay": 0, "album_delay": 0,
         "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}
    o.update(kw); return o


def run(urls, o):
    q = queue.Queue(); w = mod.Worker(q, urls, o); w.start(); w.join(60)
    return [i for i in drain(q) if i[0] == "album" and i[2] not in ("active",)]


print("=== helpers ===")
info = mod.new_watched_album("Beach day", "someone")
check("a new watch remembers title, uploader and when", info["title"] == "Beach day" and info["uploader"] == "someone" and info["added"])
n = mod.record_album_check(info, "done", "2 new, 3 already had", {"new": 2, "title": "Beach day 2"}, "2026-11-01 10:00")
check("a check with new files is recorded", n == 2 and info["new"] == 2 and info["last_new"] == "2026-11-01 10:00" and info["checked"] == "2026-11-01 10:00")
check("a renamed album takes the new title", info["title"] == "Beach day 2")
n = mod.record_album_check(info, "done", "0 new, 5 already had", {"new": 0}, "2026-11-02 10:00")
check("nothing new: checked moves, last new stays", n == 0 and info["checked"] == "2026-11-02 10:00" and info["last_new"] == "2026-11-01 10:00")
n = mod.record_album_check(info, "failed", "album no longer exists (404)", {}, "2026-11-03 10:00")
check("a failed check says why", n == 0 and "404" in info["result"])
now = datetime(2026, 12, 31, 12, 0)
w = {"OLD": {"added": "2026-01-01 00:00"}, "FRESH": {"added": "2026-01-01 00:00", "last_new": "2026-12-20 00:00"},
     "NEW": {"added": "2026-12-30 00:00"}, "ODD": {"added": "garbage"}}
check("0 days: never expires", mod.expired_watched(w, 0, now) == [])
check("60 days: only the one with nothing new for that long", mod.expired_watched(w, 60, now) == ["OLD"])
check("a label falls back to the id", mod.watched_label("ABC", {}) == "ABC" and mod.watched_label("ABC", {"title": "T"}) == "T")

print("=== the downloader looks at a watched album again ===")
page("WTCH0001", "Growing album", 2)
ev = run([mod.album_url_for("WTCH0001")], opts())
check("first download: 2 files", ev and ev[-1][2] == "done" and ev[-1][4].get("new") == 2, ev)
page("WTCH0001", "Growing album", 3)
ev = run([mod.album_url_for("WTCH0001")], opts())
check("not watched: skipped as completed", ev and ev[-1][2] == "skipped" and "completed" in ev[-1][3], ev)
f1_before = len([h for h in fake.hits if "/WTCH0001/f1_" in h[0]])
ev = run([mod.album_url_for("WTCH0001")], opts(rescan_ids={"WTCH0001"}))
check("watched: the page is read again and only the new file downloads", ev and ev[-1][2] == "done" and ev[-1][4].get("new") == 1, ev)
check("all three files are on disk", len(list(lib.glob("*WTCH0001*/*.mp4"))) == 3)
check("the files it already had were not fetched again", len([h for h in fake.hits if "/WTCH0001/f1_" in h[0]]) == f1_before)

print("=== the scheduled run checks watched albums ===")
page("WTCH0002", "Scheduled one", 1)
run([mod.album_url_for("WTCH0002")], opts())
page("WTCH0002", "Scheduled one", 2)
old = (datetime.now() - timedelta(days=200)).strftime(mod.WATCH_STAMP)
mod.save_config({"out_dir": str(lib), "welcomed": True, "album_watch_days": 90,
                 "watched_albums": {"WTCH0002": {"title": "", "uploader": "", "added": mod.watch_stamp()},
                                    "STALE001": {"title": "Stale", "added": old}}})
code = mod.headless_run(no_liked=True, no_queue=True)
cfg = mod.load_config()
wa = cfg.get("watched_albums") or {}
check("the run finished", code == 0, code)
check("the new file was downloaded", len(list(lib.glob("*WTCH0002*/*.mp4"))) == 2)
check("the record shows it", wa.get("WTCH0002", {}).get("new") == 1 and wa["WTCH0002"].get("last_new") and wa["WTCH0002"].get("title") == "Scheduled one", wa.get("WTCH0002"))
check("an album with nothing new for longer than the limit is no longer watched", "STALE001" not in wa, list(wa))
log_text = (lib / mod.RUN_LOG).read_text(encoding="utf-8")
check("the run log names it", "New files in watched albums: Scheduled one (1)" in log_text and "Stopped watching 'Stale'" in log_text)
code = mod.headless_run(no_liked=True, no_queue=True)
wa = mod.load_config().get("watched_albums") or {}
check("next run: looked at again, nothing new", code == 0 and wa["WTCH0002"].get("new") == 0, wa.get("WTCH0002"))
mod.save_config({"out_dir": str(lib), "welcomed": True, "watched_albums": {"WTCH0002": wa["WTCH0002"]}})
before = len(fake.hits)
mod.headless_run(no_liked=True, no_queue=True, no_watchlist=True)
check("--no-watchlist leaves watched albums alone", not any("/a/WTCH0002" in h[0] for h in fake.hits[before:]))

print("=== export and import ===")
cfg = {"out_dir": str(lib), "watched_albums": {"WTCH0002": {"title": "Scheduled one", "uploader": "someone", "added": "2026-11-01 10:00", "new": 1}}}
exp = mod.export_settings(cfg)
check("watched albums are in the export", exp["watched_albums"]["WTCH0002"]["title"] == "Scheduled one")
f = tmp / "export.json"; f.write_text(json.dumps(exp))
st, lb, wl, qu, wa = mod.read_settings_export(f)
check("and come back on import", wa == {"WTCH0002": {"title": "Scheduled one", "uploader": "someone", "added": "2026-11-01 10:00", "new": 1}}, wa)
evil = dict(exp, watched_albums={"../x": {}, "GOOD0001": {"title": "ok", "evil": {"a": 1}, "new": True, "result": "x" * 900}, "BAD": "str"})
f.write_text(json.dumps(evil)); st, lb, wl, qu, wa = mod.read_settings_export(f)
check("only real album ids and known fields survive", wa == {"GOOD0001": {"title": "ok"}, "BAD": {}}, wa)
f.write_text(json.dumps(dict(exp, watched_albums=[1, 2]))); st, lb, wl, qu, wa = mod.read_settings_export(f)
check("a list instead of a table is ignored", wa == {})
f.write_text(json.dumps(exp))

print("=== the window ===")
page("WTCH0003", "Same title", 1, "alice"); page("WTCH0004", "Same title", 1, "bob")
run([mod.album_url_for("WTCH0003"), mod.album_url_for("WTCH0004")], opts())
mod.save_config({"out_dir": str(lib), "welcomed": True})
import tkinter as tk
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
notes = []; app.notify = lambda msg, desktop=True, remote=True, quiet=None: notes.append(quiet if app.discreet_var.get() and quiet else msg)
app.nb.select(app.tab_library); app.refresh_library()
check("library scanned", wait(lambda: len(app.lib_albums) >= 4), len(app.lib_albums))
app.lib_search_var.set("Same title"); app._render_library()
kids = app.lib_tree.get_children()
check("two albums with the same title", len(kids) == 2)
target = next(i for i in kids if app.lib_view[int(i)]["id"] == "WTCH0004")
app.lib_tree.selection_set(target)
popped = []; real_popup = app._popup; app._popup = lambda event, entries: popped.append([x[0] for x in entries if x])
app._lib_popup(None)
check("right-click offers to watch it", popped and "Watch for new files" in popped[-1], popped)
app.lib_toggle_watch(); pump(0.2)
check("it is watched", "WTCH0004" in app.watched_albums and app.watched_albums["WTCH0004"]["uploader"] == "bob")
check("the Library status says watched", any("watched" in app.lib_tree.item(i, "values")[5] for i in app.lib_tree.get_children()))
app.lib_tree.selection_set(next(i for i in app.lib_tree.get_children() if app.lib_view[int(i)]["id"] == "WTCH0004"))
app._lib_popup(None)
check("...and then offers to stop", "Stop watching for new files" in popped[-1], popped[-1])
app._popup = real_popup
app.lib_search_var.set(""); app.lib_filter_var.set(mod.LIB_FILTERS[4]); app._render_library()
check("the Watched filter shows only it", [a["id"] for a in app.lib_view] == ["WTCH0004"], [a["id"] for a in app.lib_view])
app.lib_filter_var.set(mod.LIB_FILTERS[0])
vals = app.walb_tree.item("WTCH0004", "values")
check("the Watchlist tab lists it with uploader and album ID", vals[0] == "Same title" and vals[1] == "bob" and vals[2] == "WTCH0004", vals)

app.watch_album_var.set("look: https://www.erome.com/a/WTCH0003 and junk")
app.watch_album_add(); pump(0.1)
check("an album link can be pasted in", "WTCH0003" in app.watched_albums and app.watched_albums["WTCH0003"]["uploader"] == "alice" and app.watch_album_var.get() == "")
check("pasting it again adds nothing", app.watch_album_add("https://www.erome.com/a/WTCH0003") == 0)

app.walb_tree.selection_set("WTCH0004")
app.watch_album_show(); pump(0.5)
sel = app._lib_selected()
check("Show in Library finds exactly that album", app.nb.select() == str(app.tab_library) and [a["id"] for a in sel] == ["WTCH0004"], [a["id"] for a in sel])
app.lib_search_var.set(""); app._render_library()

print("=== checking watched albums from the window ===")
page("WTCH0004", "Same title", 3, "bob")
app.walb_tree.selection_set(())
app.watch_album_check()
check("both watched albums are looked at", wait(lambda: not app._downloading() and app.watched_albums["WTCH0004"].get("checked") and app.watched_albums["WTCH0003"].get("checked"), 40),
      app.watched_albums)
check("the one with new files says how many", app.watched_albums["WTCH0004"].get("new") == 2 and app.watched_albums["WTCH0004"].get("last_new"))
check("the other one: nothing new", app.watched_albums["WTCH0003"].get("new") == 0)
check("a notification says how many watched albums have new files, not which (discreet)", any("New files in 1 watched album(s)." in n for n in notes) and not any("Same title" in n for n in notes), notes)
check("...the log names the album", "New files in watched albums: Same title (2)" in app.log_text.get("1.0", "end"))
check("its files are on disk", len(list(lib.glob("*WTCH0004*/*.mp4"))) == 3)
app._save_config()
check("saved with the settings", "WTCH0004" in (mod.load_config().get("watched_albums") or {}))

print("=== the background timer ===")
page("WTCH0003", "Same title", 2, "alice")
notes.clear()
app.autowatch_var.set("1"); app.autodl_var.set(True); app.cfg["watch_auto_at"] = 0
check("with no profiles, watched albums alone start a check", app.auto_check())
check("...which downloads the new file", wait(lambda: not app._downloading() and app.watched_albums["WTCH0003"].get("new") == 1, 40), app.watched_albums["WTCH0003"])
pump(1.0)   # let the window take in the downloader's last messages

print("=== a scheduled run while the window is open ===")
app._save_config(); time.sleep(0.05)   # file times are coarse: keep the two writes apart
cfg = mod.load_config(); cfg["watched_albums"].pop("WTCH0003"); cfg["watched_albums"]["WTCH0004"]["checked"] = "2999-01-01 00:00"
mod.save_config(cfg); time.sleep(0.05)
app._sync_from_disk(); pump(0.1)
check("an album the run stopped watching goes here too", "WTCH0003" not in app.watched_albums)
check("newer results from the run are taken", app.watched_albums["WTCH0004"]["checked"] == "2999-01-01 00:00")
app.watch_album_add("https://www.erome.com/a/WTCH0001"); time.sleep(0.05)
cfg = mod.load_config(); mod.save_config(cfg); time.sleep(0.05)
app._sync_from_disk()
check("one watched here but not saved yet is kept", "WTCH0001" in app.watched_albums)

print("=== the userscript's W key, through the clipboard ===")
app.clip_var.set(True); app._clip_last = None
rt.clipboard_clear(); rt.clipboard_append("something else"); app._clip_tick()
rt.clipboard_clear(); rt.clipboard_append(mod.WATCH_MARKER + "https://www.erome.com/a/WTCH0002"); app._clip_tick(); pump(0.1)
check("a watch request from the userscript is taken", "WTCH0002" in app.watched_albums)
check("and the album is not queued for download by it", mod.album_url_for("WTCH0002") not in app.rows or app.rows[mod.album_url_for("WTCH0002")]["state"] != "queued")
rt.clipboard_clear(); rt.clipboard_append(mod.WATCH_MARKER + "https://www.erome.com/a/WTCH0001\nhttps://www.erome.com/a/WTCH0003"); app._clip_tick(); pump(0.1)
check("several albums at once", {"WTCH0001", "WTCH0003"} <= set(app.watched_albums))
app.clip_var.set(False); app._clip_tick()

print("=== importing a settings file ===")
for aid in list(app.watched_albums): app.watched_albums.pop(aid)
app._refresh_watched_albums()
real_ask = mod.filedialog.askopenfilename; mod.filedialog.askopenfilename = lambda **kw: str(f)
app.import_settings_file(); pump(0.1)
mod.filedialog.askopenfilename = real_ask
check("import adds the watched albums", "WTCH0002" in app.watched_albums and app.walb_tree.exists("WTCH0002"))

print("=== settings ===")
app.album_days_var.set("90"); app._save_config()
check("the day limit is saved", mod.load_config().get("album_watch_days") == 90)
check("and exported with the other settings", mod.export_settings(mod.load_config())["settings"].get("album_watch_days") == 90)
app.walb_tree.selection_set("WTCH0002"); app.watch_album_remove()
check("Stop watching removes it", "WTCH0002" not in app.watched_albums and not app.walb_tree.exists("WTCH0002"))
app.quit_app(); pump(0.3)
check.done()
