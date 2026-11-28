"""Drives the REAL window (under a virtual display) against the fake site."""
import os, sys, json, tempfile, time, shutil
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
if len(sys.argv) > 1 and sys.argv[1] == "plain":
    sys.modules["ttkbootstrap"] = None      # simulate ttkbootstrap not installed
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
tmp = Path(tempfile.mkdtemp()); lib = tmp / "erome"
mod.CONFIG_PATH = tmp / "cfg.json"
mod.save_config({"out_dir": str(lib), "file_delay": 0, "album_delay": 0})
asked = []
mod.messagebox.askyesno = lambda *a, **k: (asked.append(a[0]), True)[1]
mod.messagebox.showinfo = lambda *a, **k: asked.append(("info",) + a)
mod.webbrowser.open = lambda *a, **k: None
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
def album(aid, title, n, slow=False):
    vids = []
    for i in range(n):
        name = f"{aid.lower()}{i}_720p.mp4"; fake.files[f"/v5/900/{aid}/{name}"] = os.urandom(300_000 if slow else 30_000)
        if slow: fake.behave[f"/v5/900/{aid}/{name}"] = ["slow"]
        vids.append({"sources": [(V(aid, name), 720)], "duration": "1:00"})
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, "someuser", videos=vids)
album("AAAA1111", "First: one", 2); album("BBBB2222", "Second", 3); album("CCCC3333", "Third", 1)
album("SLOW4444", "Slow one", 2, slow=True)
fake.pages["/www/someuser?page=1"] = fake.listing_html(["BBBB2222", "CCCC3333"])
fake.pages["/www/someuser?page=2"] = fake.listing_html([])

import tkinter as tk
root = mod.tb.Window(themename="darkly") if mod.HAS_TB else tk.Tk()
app = mod.App(root); root.geometry("1160x860+0+0")
def pump(seconds=0.2):
    end = time.time() + seconds
    while time.time() < end:
        root.update(); time.sleep(0.01)
def wait(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if cond(): return True
        time.sleep(0.01)
    return False
def logtext(): return app.log_text.get("1.0", "end")
U = mod.album_url_for
print(f"=== mode: {'ttkbootstrap' if mod.HAS_TB else 'plain ttk fallback'} ===")

print("=== smart add: a link in prose + a profile name ===")
app.add_text.insert("1.0", "grab this one https://erome.com/a/AAAA1111 please")
app.smart_add(); pump()
check("album link pulled out of a sentence", list(app.rows) == [U("AAAA1111")], list(app.rows))
app.add_text.insert("1.0", "someuser"); app.smart_add()
check("profile fetch finished", wait(lambda: len(app.rows) == 3 and not app.listing.is_alive()), list(app.rows))
check("fetch buttons re-enabled", wait(lambda: str(app.liked_btn.cget("state")) == "normal"))

print("=== start, finish ===")
app.start()
check("worker ran to completion", wait(lambda: app.worker and not app.worker.is_alive() and str(app.start_btn.cget("state")) == "normal"))
states = {u: r["state"] for u, r in app.rows.items()}
check("all three rows done", set(states.values()) == {"done"}, states)
check("row shows the title once known", app.tree.item(U("AAAA1111"), "values")[0].startswith("First: one"), app.tree.item(U("AAAA1111"), "values"))
check("files on disk", len(list(lib.rglob("*.mp4"))) == 6)
check("summary logged", "Finished: 3 album(s) done, 6 file(s)" in logtext(), logtext()[-300:])

print("=== queue persists; finished rows are not restored ===")
app.add_urls([U("SLOW4444")]); app._save_config()
cfg = json.loads(mod.CONFIG_PATH.read_text())
check("config keeps only unfinished queue items", [q[0] for q in cfg["queue"]] == [U("SLOW4444")], cfg.get("queue"))

print("=== pause, add while running, stop ===")
app.start(); wait(lambda: app.rows[U("SLOW4444")]["state"] == "active" and app._streams, 10)
app.toggle_pause(); pump(0.3)
check("pause button flips to Resume", app.pause_btn.cget("text") == "Resume")
app.toggle_pause()
fake.pages["/www/a/LATE5555"] = fake.pages["/www/a/CCCC3333"]
app.add_urls([U("LATE5555")])
check("album added mid-run reaches the live worker", U("LATE5555") in app.worker.pending)
app.stop()
check("stopped cleanly", wait(lambda: not app.worker.is_alive() and str(app.start_btn.cget("state")) == "normal"))
check("interrupted row marked stopped", app.rows[U("SLOW4444")]["state"] == "stopped", app.rows[U("SLOW4444")])
app.remove_selected(); app.tree.selection_set(U("LATE5555")); app.remove_selected()
app.start()
check("resumed run finished", wait(lambda: not app.worker.is_alive() and app.rows[U("SLOW4444")]["state"] == "done", 30), app.rows[U("SLOW4444")])
app.clear_finished(); pump()
check("clear finished empties the queue", len(app.rows) == 0, list(app.rows))

print("=== library tab ===")
app.nb.select(1)
check("library auto-scans when opened", wait(lambda: len(app.lib_albums) == 4), len(app.lib_albums))
check("rows rendered", len(app.lib_tree.get_children()) == 4)
app.lib_search_var.set("second"); wait(lambda: len(app.lib_tree.get_children()) == 1, 3)
check("search filters as you type", len(app.lib_tree.get_children()) == 1)
app.lib_search_var.set(""); wait(lambda: len(app.lib_tree.get_children()) == 4, 3)
victim = sorted((lib / "Second_BBBB2222").glob("*.mp4"))[1]; victim.unlink()
app.refresh_library(); wait(lambda: not app.lib_loading and any(a["missing"] for a in app.lib_albums))
app.lib_filter_var.set(mod.LIB_FILTERS[1]); app._render_library()
check("'Missing files' filter isolates the album", len(app.lib_tree.get_children()) == 1)
app.lib_repair(); pump()
check("repair asked for confirmation", "Repair missing files" in asked)
check("repair queued the album", list(app.rows) == [U("BBBB2222")], list(app.rows))
fake.hits.clear(); app.start(); wait(lambda: not app.worker.is_alive() and app.rows[U("BBBB2222")]["state"] == "done")
media = [h[0] for h in fake.hits if h[0].startswith("/v5/")]
check("repair fetched exactly the one missing file", media == [f"/v5/900/BBBB2222/{victim.name}"] and victim.exists(), media)

print("=== rename + undo through the UI ===")
app.nb.select(3); app.do_scan()
check("scan produced a plan off the UI thread", wait(lambda: len(app.plans) == 8 and str(app.apply_btn.cget("state")) == "normal"), len(app.plans))
app.do_apply()
check("apply finished", wait(lambda: not app.task.is_alive() and not app.plans and "Renamed 8 file(s)" in logtext()))
check("single-video album gets the bare title", (lib / "Third_CCCC3333" / "Third.mp4").exists(), list((lib / "Third_CCCC3333").iterdir()))
check("illegal ':' replaced in the file name", (lib / "First- one_AAAA1111" / "First- one_01.mp4").exists())
app.do_undo_scan(); pump()
check("undo scan found the batch", len(app.undo_rows) == 8 and str(app.uapply_btn.cget("state")) == "normal")
app.do_undo_all()
check("undo everything restored CDN names", wait(lambda: not app.task.is_alive() and (lib / "Third_CCCC3333" / "cccc33330_720p.mp4").exists()))

print("=== tools ===")
app.run_health(); check("health check reported", wait(lambda: not app.task.is_alive() and "Health check" in logtext() and "4 album(s)" in logtext()))
shutil.copy(lib / "Third_CCCC3333" / "cccc33330_720p.mp4", lib / "Second_BBBB2222" / "extra_copy.mp4")
app.find_dupes()
check("duplicate window opened", wait(lambda: any(isinstance(w, tk.Toplevel) and w.title() == "Duplicate files" for w in root.winfo_children())))
for w in root.winfo_children():
    if isinstance(w, tk.Toplevel) and w.title() == "Duplicate files":
        root.update(); 
        if len(sys.argv) > 2:
            from PIL import ImageGrab
            x, y = w.winfo_rootx(), w.winfo_rooty()
            ImageGrab.grab(bbox=(x, y, x + w.winfo_width(), y + w.winfo_height())).save(sys.argv[2])
        w.destroy()
(root_archive := lib / mod.ARCHIVE_NAME).unlink()
app.do_rebuild(); check("archive rebuilt from the UI", wait(lambda: not app.task.is_alive() and root_archive.exists() and len(mod.read_lines(root_archive)) >= 8))

print("=== watchlist ===")
app.watch_entry_var.set("https://www.erome.com/someuser"); app.watch_add()
check("profile URL parsed into the watchlist", list(app.watch) == ["someuser"])
album("NEWW9999", "Brand new", 1); fake.pages["/www/someuser?page=1"] = fake.listing_html(["BBBB2222", "CCCC3333", "NEWW9999"])
app.watch_check(True)
check("check queued only the album not yet downloaded", wait(lambda: not app.listing.is_alive() and list(app.rows) == [U("BBBB2222"), U("NEWW9999")] or list(app.rows) == [U("NEWW9999")], 10), list(app.rows))
check("watchlist row updated", wait(lambda: app.watch["someuser"].get("known") == 3 and app.watch["someuser"].get("new") == 1, 3), app.watch)
ees = tmp / "ees-backup.json"; ees.write_text(json.dumps({"favoriteUsers": ["alpha_1", "beta.two", "someuser"], "viewedAlbums": {}}))
mod.filedialog.askopenfilename = lambda *a, **k: str(ees); app.watch_import()
check("userscript favourites imported, no duplicates", sorted(app.watch) == ["alpha_1", "beta.two", "someuser"], sorted(app.watch))

print("=== settings ===")
app.layout_var.set("{title}_{n}{ext}"); pump(0.1)
check("template preview warns about flat layouts without {id}", "collide" in app.preview_lbl.cget("text"), app.preview_lbl.cget("text"))
app.layout_var.set(mod.DEFAULT_TEMPLATE)
if mod.HAS_TB:
    app.theme_var.set("flatly"); app.change_theme(); pump(0.3)
    check("live theme switch works", app.style.theme.name == "flatly")
    if len(sys.argv) > 3:
        from PIL import ImageGrab
        app.nb.select(0); pump(0.3)
        ImageGrab.grab(bbox=(root.winfo_rootx(), root.winfo_rooty(), root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())).save(sys.argv[3])
app.clip_var.set(True); pump(1.2)
root.clipboard_clear(); root.clipboard_append("https://www.erome.com/a/CLIP7777"); pump(1.3)
check("clipboard watch queued a copied link", U("CLIP7777") in app.rows, list(app.rows))
bad = [l for l in logtext().splitlines() if "Internal error" in l or "FATAL" in l or " failed: " in l and "Traceback" in l]
check("no internal errors were logged during the whole session", not bad, bad)
app.on_close(); 
try:
    pump(0.3)
except tk.TclError:
    pass
cfg = json.loads(mod.CONFIG_PATH.read_text())
check("settings + watchlist + queue saved on close", "someuser" in cfg["watchlist"] and cfg["watch_clipboard"] is True and len(cfg["queue"]) >= 2, cfg)
shutil.rmtree(tmp); check.done()
