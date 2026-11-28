import os, sys, json, tempfile, subprocess, time
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app, Checker, APP
check = Checker()
mod = load_app()
tmp = Path(tempfile.mkdtemp()); mod.CONFIG_PATH = tmp / "cfg.json"
real_window = mod.tb.Window
def broken_window(*a, **k):
    real_window(*a, **k)   # root created and Style bound: the half-built state
    raise ModuleNotFoundError("No module named 'PIL._tkinter_finder'")
mod.tb.Window = broken_window

print("=== startup with a broken theme engine ===")
spawned = []
real_popen = subprocess.Popen
mod.subprocess.Popen = lambda cmd, env=None, **k: spawned.append((cmd, env))
try:
    mod.make_root("darkly"); exited = False
except SystemExit as e:
    exited = e.code == 0
finally:
    mod.subprocess.Popen = real_popen     # same module object the test uses
check("the themed attempt fails cleanly and hands over (no double-window crash)", exited)
cmd, env = spawned[0]
check("it relaunches itself, same command, in plain mode", env.get("EROME_SUITE_PLAIN") == "1" and cmd == mod.headless_command() + sys.argv[1:], cmd)
check("and passes the real reason along", "_tkinter_finder" in env.get("EROME_SUITE_NOTE", ""))

print("=== the relaunched plain process ===")
probe = tmp / "probe.py"
probe.write_text(f'''
import sys, importlib.util
from importlib.machinery import SourceFileLoader
ld = SourceFileLoader("app", {str(APP)!r}); mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("app", ld)); ld.exec_module(mod)
from pathlib import Path
mod.CONFIG_PATH = Path({str(tmp / "cfg2.json")!r})
root, note = mod.make_root("darkly")
app = mod.App(root); root.update_idletasks()
if note: app.log(note, "warn")
print("HAS_TB", mod.HAS_TB, "| ttkbootstrap imported:", "ttkbootstrap" in sys.modules, "| tabs:", app.nb.index("end"))
print("LOG", note)
root.destroy()
''')
r = subprocess.run([sys.executable, str(probe)], env=dict(env), capture_output=True, text=True, timeout=60)
check("plain process never imports ttkbootstrap and builds all 6 tabs", "HAS_TB False | ttkbootstrap imported: False | tabs: 6" in r.stdout, (r.stdout, r.stderr[-400:]))
check("the reason shows in its activity log", "LOG The dark theme could not be loaded" in r.stdout and "_tkinter_finder" in r.stdout)

print("=== self-test ===")
report = tmp / "st.json"
code = mod.self_test(str(report)); rpt = json.loads(report.read_text())
check("self-test FAILS a build whose theme is broken, instead of relaunching", code == 1 and rpt["window"].startswith("FAILED") and "_tkinter_finder" in rpt["window"], rpt.get("window"))
# a healthy self-test, in a fresh process exactly as the build runs it
r = subprocess.run([sys.executable, str(APP), "--self-test", str(report)],
                   env={k: v for k, v in os.environ.items() if not k.startswith("EROME_SUITE")},
                   capture_output=True, text=True, timeout=120)
rpt = json.loads(report.read_text())
check("self-test passes a healthy setup (fresh process, as the build runs it)",
      r.returncode == 0 and rpt["window"] == "ok, themed", (r.returncode, rpt.get("window"), r.stderr[-300:]))
check.done()
