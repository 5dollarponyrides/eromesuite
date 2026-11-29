import os, sys, tempfile, time
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app, Checker
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp()); mod.CONFIG_PATH = tmp / "cfg.json"
mod.save_config({"out_dir": str(tmp / "lib")})
import tkinter as tk
root, note = mod.make_root("darkly"); app = mod.App(root)
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
settings = app._scroll_areas[1]
root.geometry("1160x640+0+0"); app.nb.select(5); pump(0.6)
check("short window: Settings shows a scrollbar", settings.vbar.winfo_ismapped())
before = settings.canvas.yview()[0]
x = settings.body.winfo_rootx() + 200; y = settings.body.winfo_rooty() + 150
class Ev: pass
e = Ev(); e.x_root, e.y_root, e.num, e.delta = x, y, 5, 0
for _ in range(30): app._on_wheel(e)
pump(0.2)
check("mouse wheel over the tab scrolls it", settings.canvas.yview()[0] > before, (before, settings.canvas.yview()))
check("can reach the very bottom (settings folder footer)", settings.canvas.yview()[1] >= 0.999, settings.canvas.yview())
e2 = Ev(); lt = app.log_text; e2.x_root, e2.y_root, e2.num, e2.delta = lt.winfo_rootx() + 20, lt.winfo_rooty() + 10, 4, 0
pos = settings.canvas.yview()[0]; app._on_wheel(e2); pump(0.1)
check("wheel over the activity log leaves the tab alone", settings.canvas.yview()[0] == pos)
def over_dropdown(x, y): raise KeyError("popdown")   # what Tk does over an open drop-down list
real_containing = root.winfo_containing; root.winfo_containing = over_dropdown
try:
    app._on_wheel(e2); ok = True
except Exception as ex:
    ok = ex
root.winfo_containing = real_containing
check("wheel over an open drop-down list: no error", ok is True, ok)
root.geometry("1160x2000+0+0"); pump(0.6)
check("tall window: no scrollbar, back at the top", not settings.vbar.winfo_ismapped() and settings.canvas.yview()[0] == 0.0)
if not plain:
    app.theme_var.set("flatly"); app.change_theme(); pump(0.3)
    check("canvas follows a theme change", settings.canvas.cget("background").lower() == str(app.pal["bg"]).lower(),
          (settings.canvas.cget("background"), app.pal["bg"]))
root.destroy(); check.done()
