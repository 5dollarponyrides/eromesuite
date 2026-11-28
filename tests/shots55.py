import os, sys, tempfile, time, subprocess, json
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app
mod = load_app()
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True); stage = sys.argv[2]
tmp = Path(sys.argv[3]) if len(sys.argv) > 3 else Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"
def pump(root, s=0.4):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
def shot(name): subprocess.run(["import", "-window", "root", str(OUT / name)], check=True)
lib = tmp / "lib"
mod.save_config({"out_dir": str(lib), "welcomed": True, "library_view": "grid" if stage == "grid" else "list",
                 "ntfy_url": "https://ntfy.sh/my-topic discord://webhook_id/token", "watch_every_hours": 6, "keep_running": True,
                 "skip_words": "compilation, teaser", "max_video_sec": 1800})
root, _ = mod.make_root("darkly"); app = mod.App(root); root.geometry(sys.argv[4] if len(sys.argv) > 4 else "1160x900+20+20"); pump(root, 0.8)
if stage == "settings":
    app.nb.select(5); pump(root, 0.6); shot("settings_top.png")
    app._scroll_areas[1].canvas.yview_moveto(1.0); pump(root, 0.6); shot("settings_bottom.png")
elif stage == "grid":
    app.nb.select(1); app.refresh_library(); pump(root, 6); shot("library_grid.png")
root.destroy()
