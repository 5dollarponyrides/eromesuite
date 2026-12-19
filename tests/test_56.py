"""5.6.0: Tools, Settings, Library and Watchlist reorganized."""
import os, sys, json, tempfile, time, threading
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
lib = tmp / "lib"


def make_album(aid, title, files):
    d = lib / f"{title}_{aid}"; d.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, present in files:
        if present: (d / name).write_bytes(os.urandom(200))
        entries.append({"name": name, "source_name": name})
    (d / "info.json").write_text(json.dumps({"album_id": aid, "title": title, "uploader": "up", "files": entries}))


make_album("FULL0001", "Complete", [("a.mp4", True)])
make_album("MISS0001", "Has a gap", [("a.mp4", True), ("b.mp4", False)])
mod.save_config({"out_dir": str(lib), "welcomed": True})
import tkinter as tk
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
def texts(w):
    out = []
    for c in w.winfo_children():
        try: out.append(str(c.cget("text")))
        except tk.TclError: pass
        out += texts(c)
    return out

print("=== Tools ===")
app.nb.select(4); pump(0.3)
tools = texts(app._scroll_areas[0].body)
check("grouped: Check your library, Fix the records", "Check your library" in tools and "Fix the records" in tools)
check("the Stop a running tool card is gone", "Stop a running tool" not in tools)
check("the schedule is not on Tools any more", "Create or update schedule" not in tools)
check("idle: no running bar", not app.task_bar.winfo_ismapped())
go = threading.Event()
def job(stop):
    for i in range(1, 4):
        app.q.put(("task_progress", f"Checked {i} of 3...", i, 3)); time.sleep(0.05)
    go.wait(10); stop.wait(10); return "x"
app.run_task("Test tool", job); pump(0.4)
check("running: the bar shows", app.task_bar.winfo_ismapped())
check("with the tool and how far it got", wait(lambda: "checked 3 of 3" in app.task_lbl.cget("text")) and "Test tool" in app.task_lbl.cget("text"), app.task_lbl.cget("text"))
check("and a progress bar that counts", str(app.task_prog.cget("mode")) == "determinate" and float(app.task_prog.cget("value")) == 3)
go.set(); app.cancel_task()
check("canceled: the bar goes away", wait(lambda: not app.task_bar.winfo_ismapped()))

print("=== Settings ===")
check("five sections", mod.SETTINGS_PAGES == ["Downloads", "Background", "Notifications", "Login", "App"])
for page in mod.SETTINGS_PAGES:
    app.show_settings(page); pump(0.15)
    shown = [n for n, p in app.settings_pages.items() if p.winfo_ismapped()]
    check(f"{page}: only that section shows", shown == [page], shown)
check("the Settings tab is the one selected", app.nb.select() == str(app.settings_area))
bg = texts(app.settings_pages["Background"])
check("Background has the watchlist timer and the daily run", "Check the watchlist every" in bg and "Create or update schedule" in bg, bg)
check("Downloads has the filters, layout, speed and proxy", all(t in texts(app.settings_pages["Downloads"]) for t in ("Content", "File layout", "Speed and politeness", "Proxy")))
check("App has the theme, export and updates", all(t in texts(app.settings_pages["App"]) for t in ("Theme", "Export...", "Updates and help")))
nt = texts(app.settings_pages["Notifications"])
check("Notifications links to the Apprise address builder and the service list",
      [l.url for l in app.notify_links] == [mod.APPRISE_BUILDER_URL, mod.APPRISE_SERVICES_URL]
      and "Build an address" in nt and "pover://user_key@app_token" in " ".join(nt), nt)
app.show_settings("Notifications"); pump(0.15)
opened = []; real_open = mod.webbrowser.open; mod.webbrowser.open = opened.append
app.notify_links[0].event_generate("<Button-1>"); pump(0.1); mod.webbrowser.open = real_open
check("clicking the builder link opens it", opened == [mod.APPRISE_BUILDER_URL], opened)
app.show_settings("Background"); app._save_config()
check("the section is remembered", json.loads(mod.CONFIG_PATH.read_text()).get("settings_page") == "Background")
app.settings_page_var.set("Nonsense"); app._settings_page_changed()
check("an unknown section falls back to Downloads", app.settings_page_var.get() == "Downloads")

print("=== daily run time: 12 or 24 hour ===")
for text, want in (("03:30", "03:30"), ("3:30", "03:30"), ("15:30", "15:30"), ("3:30 pm", "15:30"), ("3pm", "15:00"),
                   ("12:15 AM", "00:15"), ("12 pm", "12:00"), ("24:00", None), ("13 pm", None), ("3", None), ("soon", None)):
    check(f"{text!r} -> {want}", mod.parse_clock(text) == want, mod.parse_clock(text))
check("the field says both forms work", "24 hour, or add am / pm: 03:30, 15:30, 3:30 pm" in bg, bg)
app.sched_var.set("3:30 pm")
check("a 12 hour time is accepted and shown as 24 hour", app._schedule_time() == "15:30" and app.sched_var.get() == "15:30")

print("=== Library ===")
app.nb.select(app.tab_library); app.refresh_library()
check("scanned", wait(lambda: len(app.lib_albums) == 2), len(app.lib_albums))
app.lib_tree.selection_set(()); pump(0.1)
check("nothing selected, one album has a gap: Repair shows", bool(app.lib_repair_btn.winfo_manager()))
full = next(i for i in app.lib_tree.get_children() if app.lib_view[int(i)]["id"] == "FULL0001")
gap = next(i for i in app.lib_tree.get_children() if app.lib_view[int(i)]["id"] == "MISS0001")
app.lib_tree.selection_set(full); pump(0.1)
check("a complete album selected: no Repair button", not app.lib_repair_btn.winfo_manager())
app.lib_tree.selection_set(gap); pump(0.1)
check("an album with a gap selected: Repair shows", bool(app.lib_repair_btn.winfo_manager()))
lib_texts = texts(app.tab_library)
check("Re-check and Export are no longer separate buttons", "Re-check for new files" not in lib_texts and "Export CSV..." not in lib_texts, lib_texts)
popped = []; app._popup = lambda event, entries: popped.append([x[0] for x in entries if x])
app._lib_more()
check("More has re-check, repair, the Erome check, export and the preview switch", popped and popped[-1] == ["Re-check for new files", "Repair missing files", "Check if still on Erome", "Export CSV...", "Turn off preview on hover"], popped)
app.lib_mode_var.set("grid"); app._lib_mode_changed(); pump(0.3)
app.lib_grid._select({[a["id"] for a in app.lib_grid.albums].index("FULL0001")}); pump(0.1)
check("Covers view: the selection drives the Repair button too", not app.lib_repair_btn.winfo_manager())
app.lib_mode_var.set("list"); app._lib_mode_changed()

print("=== Watchlist ===")
app.nb.select(2); pump(0.1)
check("two sub-tabs with counts", app.watch_nb.tab(app.watch_profiles_tab, "text").strip() == "Profiles (0)"
      and app.watch_nb.tab(app.watch_albums_tab, "text").strip() == "Watched albums (0)")
app.watch_entry_var.set("someone"); app.watch_add(); pump(0.1)
check("adding a profile updates its count", app.watch_nb.tab(app.watch_profiles_tab, "text").strip() == "Profiles (1)")
app.lib_tree.selection_set(gap); app.lib_toggle_watch(); pump(0.1)
check("watching an album updates the other count", app.watch_nb.tab(app.watch_albums_tab, "text").strip() == "Watched albums (1)")
print("=== scheduled runs show in the activity log ===")
rl = lib / mod.RUN_LOG
def run_lines(day, clock, extra=()):
    return "".join(f"{day} {clock}  {tag}  {msg}\n" for tag, msg in
                   [("     ", f"Erome Suite 5.6.2 scheduled run starting. Library: {lib}"), *extra])
rl.write_text(run_lines("2026-11-28", "22:20:00", [("     ", "Nothing new to download.")])
              + run_lines("2026-11-29", "22:20:01", [("     ", "Downloading 1 album(s)."),
                                                      ("WARN ", "Notification not sent to pover://."),
                                                      ("     ", "Scheduled run finished: 1 album, 2 files.")])
              + "2026-11-29 22:21:00         half a line still being writ")
app.clear_log()
shown = app.pull_run_log(); txt = app.log_text.get("1.0", "end")
check("first look at a library: only the most recent run", shown == 4 and "2026-11-28" not in txt and "Scheduled run, 2026-11-29" in txt, (shown, txt))
check("the times are the run's own", "22:20:01  Scheduled run, 2026-11-29" in txt and "22:20:01     Scheduled run finished" in txt, txt)
check("warnings keep their color", "warn" in app.log_text.tag_names(app.log_text.search("Notification not sent", "1.0")))
check("a half-written line waits", "half a line" not in txt)
check("where it got to is remembered", app.cfg.get("run_log_seen", {}).get("path") == str(rl))
check("nothing new: nothing shown", app.pull_run_log() == 0)
with open(rl, "a") as f:
    f.write("ten\n" + run_lines("2026-11-30", "22:20:00", [("     ", "Scheduled run finished: 2 albums.")]))
app.clear_log(); shown = app.pull_run_log(); txt = app.log_text.get("1.0", "end")
check("a later run shows, with the finished half line", shown == 3 and "half a line still being written" in txt and "Scheduled run, 2026-11-30" in txt, (shown, txt))
check("a line from a run shown earlier gets a 'continued' heading", "Scheduled run, 2026-11-29, continued:" in txt and "2026-11-29 (from" not in txt, txt)
rl.write_text(run_lines("2026-12-01", "03:30:00", [("     ", "Nothing new to download.")]))
app.clear_log(); shown = app.pull_run_log(); txt = app.log_text.get("1.0", "end")
check("a rotated (smaller) log is read from the start", shown == 2 and "Scheduled run, 2026-12-01" in txt, (shown, txt))
lines, off = mod.read_run_log(tmp / "missing.log", 5)
check("no log file: nothing, offset 0", lines == [] and off == 0)

app.quit_app(); pump(0.3)
check.done()
