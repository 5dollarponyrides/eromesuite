import os, sys, tempfile, time, subprocess
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app
mod = load_app(); tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp; mod.CONFIG_PATH = tmp / "cfg.json"
mod.save_config({"out_dir": str(tmp / "lib"), "welcomed": True})
root, _ = mod.make_root("darkly"); app = mod.App(root); root.geometry("1160x860+20+20")
def pump(s):
    end = time.time() + s
    while time.time() < end: root.update(); time.sleep(0.01)
pump(0.8)
subprocess.run(["import", "-window", "root", sys.argv[1].replace(".png", "_bar.png")], check=True)
app.donate(); pump(0.8)
subprocess.run(["import", "-window", "root", sys.argv[1]], check=True); root.destroy()
