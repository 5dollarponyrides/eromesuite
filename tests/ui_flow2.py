"""Second UI pass: the handlers the main flow does not touch."""
import os, sys, json, tempfile, time, shutil, csv
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
tmp = Path(tempfile.mkdtemp()); lib = tmp / "erome"
mod.CONFIG_PATH = tmp / "cfg.json"
mod.save_config({"out_dir": str(lib), "file_delay": 0, "album_delay": 0, "geometry": "900x700+99999+50",
                 "saved_cookie": "a=b; c=d", "auto_rename": True})
asked = []
mod.messagebox.askyesno = lambda *a, **k: (asked.append(a[0]), True)[1]
mod.messagebox.showinfo = lambda *a, **k: asked.append("info:" + str(a[1])[:40])
opened = []
mod.webbrowser.open = lambda u, *a, **k: opened.append(u)
mod.open_path = lambda p: (opened.append(str(p)), True)[1]
posted = []
mod.requests.post = lambda url, **k: posted.append((url, k.get("data")))
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
def album(aid, title, names):
    vids = []
    for name in names:
        fake.files[f"/v5/900/{aid}/{name}"] = os.urandom(20_000)
        vids.append({"sources": [(V(aid, name), 720)], "duration": "1:00"})
    fake.pages[f"/www/a/{aid}"] = fake.album_html(title, "u1", videos=vids)
album("AAAA1111", "Alpha", ["a0_720p.mp4", "a1_720p.mp4"]); album("BBBB2222", "Beta", ["b0_720p.mp4"])
fake.behave["/v5/900/BBBB2222/b0_720p.mp4"] = ["forbidden"]   # only rendition 403s -> gives up -> failed list
fake.pages["/www/user/liked?page=1"] = fake.listing_html(["AAAA1111", "BBBB2222"])
fake.pages["/www/user/liked?page=2"] = fake.listing_html([])
fake.pages["/www/user/liked"] = fake.listing_html(["AAAA1111", "BBBB2222"])

import tkinter as tk
root = mod.tb.Window(themename="darkly") if mod.HAS_TB else tk.Tk()
app = mod.App(root)
def pump(s=0.2):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
def wait(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if cond(): return True
        time.sleep(0.01)
    return False
logtext = lambda: app.log_text.get("1.0", "end")
U = mod.album_url_for
check("off-screen saved geometry is ignored", "+99999" not in root.geometry(), root.geometry())
check("saved cookie restored with remember ticked", app.cookie_var.get() == "a=b; c=d" and app.remember_cookie_var.get())

print("=== liked list, auto-rename, failure handling, ntfy ===")
app.ntfy_var.set("https://ntfy.example/topic")
app.fetch_liked()
check("liked albums queued", wait(lambda: len(app.rows) == 2 and not app.listing.is_alive()), list(app.rows))
check("login pill turns green after a successful liked fetch", wait(lambda: app._login_state is True, 3))
app.start(); wait(lambda: not app.worker.is_alive() and str(app.start_btn.cget("state")) == "normal")
check("auto-rename named the videos as the album finished", (lib / "Alpha_AAAA1111" / "Alpha_01.mp4").exists(), list((lib / "Alpha_AAAA1111").iterdir()))
check("album with a failed file is 'partial', not done", app.rows[U("BBBB2222")]["state"] == "partial", app.rows[U("BBBB2222")])
check("failed url recorded", len(mod.read_lines(lib / mod.FAILED_NAME)) == 1)
check("failed album NOT marked completed", "BBBB2222" not in mod.read_lines(lib / mod.COMPLETED_NAME))
check("ntfy push sent on finish", wait(lambda: len(posted) == 1, 3) and posted[0][1].startswith(b"Downloads finished: "), posted)

print("=== requeue failed ===")
app.clear_finished(); app.tree.selection_set(U("BBBB2222")); app.remove_selected()
app.requeue_failed(); pump()
check("failed album back in the queue and list cleared", list(app.rows) == [U("BBBB2222")] and not mod.read_lines(lib / mod.FAILED_NAME), list(app.rows))
app.start(); wait(lambda: not app.worker.is_alive() and app.rows[U("BBBB2222")]["state"] == "done")
check("second attempt succeeded", (lib / "Beta_BBBB2222" / "Beta.mp4").exists(), list((lib / "Beta_BBBB2222").iterdir()))

print("=== re-scan toggle makes finished rows eligible ===")
app.rescan_var.set(True); fake.hits.clear(); app.start()
check("finished row re-ran under re-scan", wait(lambda: app.worker and not app.worker.is_alive() and any(h[0] == "/www/a/BBBB2222" for h in fake.hits), 10), fake.hits)
check("...without downloading anything again", not [h for h in fake.hits if h[0].startswith("/v5/")])
app.rescan_var.set(False)

print("=== queue context actions ===")
app.add_urls([U("ZZZZ1111"), U("ZZZZ2222")])
app.tree.selection_set(U("ZZZZ2222")); app._queue_top()
check("move to top", app.tree.get_children()[0] == U("ZZZZ2222"))
app.tree.selection_set(U("BBBB2222")); app._queue_open()
check("double-click a finished row opens its folder", opened and opened[-1].endswith("Beta_BBBB2222"), opened)
app.tree.selection_set(U("ZZZZ1111")); app._queue_open()
check("double-click an unstarted row opens the album page", opened[-1] == U("ZZZZ1111"))
app.clear_queue(); pump()

print("=== library actions ===")
app.nb.select(1); wait(lambda: len(app.lib_albums) == 2)
app.lib_tree.selection_set(app.lib_tree.get_children()[0]); app.lib_open_folder(); app.lib_open_page()
check("open folder / open page", "erome.com/a/" in opened[-1] and "_" in opened[-2], opened[-2:])
app.lib_recheck(); pump()
check("re-check queues the album and reopens it", len(app.rows) == 1 and len(mod.read_lines(lib / mod.COMPLETED_NAME)) == 1, (list(app.rows), mod.read_lines(lib / mod.COMPLETED_NAME)))
out_csv = tmp / "lib.csv"; mod.filedialog.asksaveasfilename = lambda *a, **k: str(out_csv); app.lib_export()
check("CSV export", out_csv.exists() and len(list(csv.reader(open(out_csv, encoding="utf-8")))) == 3)
app._sort_library("size"); app._sort_library("title"); app._sort_library("title")
check("column sorting toggles", app.lib_sort == ("title", True), app.lib_sort)
app.clear_queue()

print("=== tools: partials, duplicates round trip, recovery ===")
(lib / "Alpha_AAAA1111" / "x.mp4.0badf00d.part").write_bytes(b"1" * 5000)
app.clean_parts(); wait(lambda: not app.task.is_alive() and "Deleted 1 partial" in logtext())
check("partial downloads deleted after confirmation", not list(lib.rglob("*.part")) and "Delete partial downloads" in asked)
shutil.copy(lib / "Alpha_AAAA1111" / "Alpha_01.mp4", lib / "Beta_BBBB2222" / "Beta.mp4")   # Beta's own file is now a dupe of Alpha's
app.find_dupes(); wait(lambda: any(isinstance(w, tk.Toplevel) for w in root.winfo_children()))
win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]
def find_btn(w, text):
    for c in w.winfo_children():
        try:
            if c.winfo_class() == "TButton" and c.cget("text").startswith(text): return c
        except tk.TclError: pass
        r = find_btn(c, text)
        if r: return r
find_btn(win, "Move extra").invoke()
check("duplicates moved", wait(lambda: not app.task.is_alive() and "Moved 1 duplicate" in logtext()), logtext()[-400:])
moved = list((lib / mod.DUP_DIR).rglob("*.mp4"))
check("one copy now lives under _duplicates", len(moved) == 1, moved)
app.refresh_library(); wait(lambda: not app.lib_loading and any(a["dup"] for a in app.lib_albums))
check("library calls it deduplicated, not missing", not any(a["missing"] for a in app.lib_albums) and sum(a["dup"] for a in app.lib_albums) == 1, [(a["title"], a["missing"], a["dup"]) for a in app.lib_albums])
app.restore_dupes(); check("put back", wait(lambda: not app.task.is_alive() and "Put back 1 file" in logtext()))
app.refresh_library(); wait(lambda: not app.lib_loading and not any(a["dup"] for a in app.lib_albums))
check("library is whole again", all(a["present"] == a["total"] for a in app.lib_albums))
(lib / "Alpha_AAAA1111" / "Alpha_02.mp4").unlink()
app.check_recoverable()
check("recovery scan offers the deleted file back", wait(lambda: not app.task.is_alive() and "Recover files" in asked and len(app.rows) == 1, 15), (asked[-3:], list(app.rows)))
app.start(); wait(lambda: not app.worker.is_alive() and list(app.rows.values())[0]["state"] == "done")
check("recovered file is back, named in page order", sorted(p.name for p in (lib / "Alpha_AAAA1111").glob("*.mp4")) == ["Alpha_01.mp4", "Alpha_02.mp4"], list((lib / "Alpha_AAAA1111").iterdir()))

print("=== settings actions ===")
app.test_login(); check("login test reports", wait(lambda: app._login_state in (True, False) and "Login check" in logtext(), 5))
app.test_ntfy(); check("ntfy test posts", wait(lambda: len(posted) >= 2, 3))
log_out = tmp / "log.txt"; mod.filedialog.asksaveasfilename = lambda *a, **k: str(log_out); app.save_log()
check("log saved", log_out.exists() and "Recovery scan" in log_out.read_text(encoding="utf-8"))
app.copy_log(); check("log copied", "Finished" in root.clipboard_get())
app.remember_cookie_var.set(False); bad = [l for l in logtext().splitlines() if "Internal error" in l or "FATAL" in l or " failed: " in l and "Traceback" in l]
check("no internal errors were logged during the whole session", not bad, bad)
app.on_close()
cfg = json.loads(mod.CONFIG_PATH.read_text())
check("cookie forgotten when 'remember' is off", "saved_cookie" not in cfg, list(cfg))
shutil.rmtree(tmp); check.done()
