"""5.8.0: the Library's Uploaders view."""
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

print("=== the totals ===")
rows = {r["uploader"].lower(): r for r in mod.uploader_totals(mod.scan_library(lib))}
check("one row per uploader, whatever the capitals", sorted(rows) == ["", "anna", "bob"], sorted(rows))
a = rows["anna"]
check("albums, files, size, missing and latest day are added up",
      (a["albums"], a["files"], a["size"], a["missing"], a["date"]) == (2, 3, 3500, 1, "2026-12-05"), a)
check("an empty library gives no rows", mod.uploader_totals([]) == [])

print("=== the window ===")
mod.save_config({"out_dir": str(lib), "welcomed": True, "watchlist": {"bob": {}}})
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
up = app.lib_up_tree
def table(): return [tuple(str(v) for v in up.item(i, "values")) for i in up.get_children()]
app.lib_mode_var.set("uploaders"); app._lib_mode_changed(); pump(0.3)
check("Uploaders shows its own list", app.lib_up_frame.winfo_ismapped() and not app.lib_list_frame.winfo_ismapped() and not app.lib_grid.winfo_ismapped())
t = table()
check("most albums first", [r[0] for r in t][0].lower() == "anna" and len(t) == 3, t)
check("the row has the totals and what is missing", t[0][1:3] == ("2", "3") and t[0][4] == "2026-12-05" and "1 missing" in t[0][5], t[0])
check("an uploader on the Watchlist says so", any(r[0] == "bob" and "in Watchlist" in r[5] for r in t), t)
check("albums with no uploader get a line", any(r[0] == "(no uploader)" for r in t), t)
check("the count line counts uploaders", app.lib_summary.cget("text").startswith("3 uploader(s)"), app.lib_summary.cget("text"))
app._sort_uploaders("uploader"); pump(0.1)
check("a heading click sorts by name", [r[0].lower() for r in table()] == ["(no uploader)", "anna", "bob"], table())
app.lib_search_var.set("city"); app._render_library()
check("the search narrows the uploaders too", [r[0] for r in table()] == ["bob"], table())
app.lib_search_var.set(""); app._render_library()
row = next(i for i in up.get_children() if up.item(i, "values")[0].lower() == "anna")
up.selection_set(row)
check("the buttons act on all of that uploader's albums", sorted(x["id"] for x in app._lib_selected()) == ["UPAA0001", "UPAA0002"], [x["id"] for x in app._lib_selected()])
popped = []; app._popup = lambda event, entries: popped.append([x[0] for x in entries if x])
class Ev: x = y = x_root = y_root = 0
up.identify_row = lambda y: row
app._lib_up_menu(Ev())
check("right-click offers the albums and the profile", popped and popped[-1][:2] == ["Show their albums", "Open profile on Erome"], popped)
app.lib_show_uploader(); pump(0.3)
check("double-click goes to the list with only their albums", app.lib_mode_var.get() == "list" and app.lib_list_frame.winfo_ismapped() and sorted(x["id"] for x in app.lib_view) == ["UPAA0001", "UPAA0002"], [x["id"] for x in app.lib_view])
check("a bar says whose albums these are", app.lib_up_bar.winfo_ismapped() and "anna" in app.lib_up_label.cget("text").lower(), app.lib_up_label.cget("text"))
app.lib_mode_var.set("grid"); app._lib_mode_changed(); pump(0.3)
check("Covers keeps the uploader", len(app.lib_grid.albums) == 2 and app.lib_up_bar.winfo_ismapped())
app.lib_all_uploaders(); pump(0.2)
check("All uploaders shows everything again", len(app.lib_view) == 4 and not app.lib_up_bar.winfo_ismapped())
app.lib_mode_var.set("uploaders"); app._lib_mode_changed(); pump(0.2)
up.selection_set(up.get_children()[0]); app.lib_show_uploader(); pump(0.3)
check("it goes back to the view used last (Covers)", app.lib_mode_var.get() == "grid" and app.lib_grid.winfo_ismapped())
app.lib_mode_var.set("uploaders"); app._lib_mode_changed(); pump(0.2)
check("back on Uploaders nobody is singled out", app.lib_uploader is None and len(app.lib_view) == 4 and not app.lib_up_bar.winfo_ismapped())
app._save_now() if hasattr(app, "_save_now") else pump(1.5)
app.quit_app(); pump(0.3)
check("the view is remembered", json.loads(mod.CONFIG_PATH.read_text()).get("library_view") == "uploaders")
check.done()
