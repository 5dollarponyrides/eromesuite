"""5.5.0 part 5: folder and task names without spaces, and moving the old ones."""
import os, sys, json, tempfile
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app, Checker
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
REAL_PLATFORM = sys.platform

print("=== names ===")
check("the folder name has no spaces", " " not in mod.APP_SLUG)
check("the Windows task name has no spaces", " " not in mod.TASK_NAME)
check("the window title still says Erome Suite", mod.APP_NAME == "Erome Suite")


def setup(platform, separate_local):
    """A fresh fake user: the new folders under base, nothing in them yet."""
    base = Path(tempfile.mkdtemp(dir=tmp))
    mod.sys.platform = platform
    mod.APP_DIR = base / "app"; mod.APP_DIR.mkdir()
    mod.DATA_DIR = base / "Roaming" / mod.APP_SLUG
    mod.LOCAL_DIR = (base / "Local" / mod.APP_SLUG) if separate_local else mod.DATA_DIR
    mod.CONFIG_PATH = mod.DATA_DIR / mod.CONFIG_NAME
    mod.STARTUP_NOTES.clear()
    return base


print("=== Windows: both old folders are moved ===")
base = setup("win32", True)
old_roam = base / "Roaming" / "Erome Suite"; old_roam.mkdir(parents=True)
(old_roam / mod.CONFIG_NAME).write_text(json.dumps({"out_dir": "D:/lib", "welcomed": True}))
(old_roam / "queue.json").write_text("[]")
old_local = base / "Local" / "Erome Suite"; (old_local / mod.PROFILE_NAME).mkdir(parents=True)
(old_local / mod.PROFILE_NAME / "Cookies").write_text("x")
mod.migrate_legacy_files()
check("settings are in the new folder", mod.load_config().get("out_dir") == "D:/lib")
check("other files came along", (mod.DATA_DIR / "queue.json").exists())
check("the old settings folder is gone", not old_roam.exists())
check("the browser profile moved too", (mod.LOCAL_DIR / mod.PROFILE_NAME / "Cookies").exists() and not old_local.exists())
check("the user is told once", any("moved" in n for n in mod.STARTUP_NOTES), mod.STARTUP_NOTES)

print("=== an existing new folder is never overwritten ===")
base = setup("win32", True)
old_roam = base / "Roaming" / "Erome Suite"; old_roam.mkdir(parents=True)
(old_roam / mod.CONFIG_NAME).write_text(json.dumps({"out_dir": "OLD"}))
mod.DATA_DIR.mkdir(parents=True); mod.CONFIG_PATH.write_text(json.dumps({"out_dir": "NEW"}))
mod.migrate_legacy_files()
check("the new settings win", mod.load_config().get("out_dir") == "NEW")
check("the old folder is left alone", (old_roam / mod.CONFIG_NAME).exists())

print("=== a folder that cannot be renamed: settings are copied ===")
base = setup("win32", True)
old_roam = base / "Roaming" / "Erome Suite"; old_roam.mkdir(parents=True)
(old_roam / mod.CONFIG_NAME).write_text(json.dumps({"out_dir": "D:/lib"}))
real_rename = mod.Path.rename
def refuse(self, target):
    raise PermissionError("in use")
mod.Path.rename = refuse
try:
    mod.migrate_legacy_files()
finally:
    mod.Path.rename = real_rename
check("settings were copied", mod.load_config().get("out_dir") == "D:/lib")
check("the old folder is still there", old_roam.exists())
check("the note says it was copied", any("copied" in n for n in mod.STARTUP_NOTES), mod.STARTUP_NOTES)

print("=== macOS: one folder ===")
base = setup("darwin", False)
old = base / "Roaming" / "Erome Suite"; old.mkdir(parents=True)
(old / mod.CONFIG_NAME).write_text(json.dumps({"out_dir": "/Volumes/lib"}))
mod.migrate_legacy_files()
check("moved on a Mac", mod.load_config().get("out_dir") == "/Volumes/lib" and not old.exists())

print("=== Linux and portable mode are left alone ===")
base = setup("linux", True)
odd = base / "Roaming" / "Erome Suite"; odd.mkdir(parents=True)
mod.migrate_legacy_files()
check("Linux never had the old name, nothing is touched", odd.exists() and not mod.DATA_DIR.exists())
base = setup("win32", True)
mod.DATA_DIR = mod.LOCAL_DIR = mod.APP_DIR
check("portable mode has no old folders", mod.old_data_dirs() == (None, None))

print("=== Windows scheduled task is renamed once ===")
base = setup("win32", True)
mod.DATA_DIR.mkdir(parents=True)
mod.save_config({"schedule_time": "03:30"})
calls = []
tasks = {mod.OLD_TASK_NAME}
def fake_schtasks(*args):
    calls.append(args)
    name = args[args.index("/TN") + 1]
    if args[0] == "/Query":
        return (0, "") if name in tasks else (1, "not found")
    if args[0] == "/Create":
        tasks.add(name); return 0, ""
    if args[0] == "/Delete":
        if name in tasks:
            tasks.discard(name); return 0, ""
        return 1, "not found"
    return 1, "?"
mod.schtasks = fake_schtasks
mod.rename_old_task()
check("the new task exists and the old one is gone", tasks == {mod.TASK_NAME}, tasks)
made = [c for c in calls if c[0] == "/Create"][0]
check("same time as before", made[made.index("/ST") + 1] == "03:30")
check("remembered, so it is not checked every launch", mod.load_config().get("task_renamed") is True)
calls.clear(); mod.rename_old_task()
check("second launch: no schtasks calls", calls == [])

base = setup("win32", True)
mod.DATA_DIR.mkdir(parents=True); mod.save_config({})
tasks.clear(); tasks.add(mod.OLD_TASK_NAME)
mod.rename_old_task()
check("no saved time: the old task is left working", tasks == {mod.OLD_TASK_NAME})
check("...and checked again next time", not mod.load_config().get("task_renamed"))

base = setup("win32", True)
mod.DATA_DIR.mkdir(parents=True); mod.save_config({"schedule_time": "01:00"})
tasks.clear()
mod.rename_old_task()
check("no old task: nothing made", tasks == set())

base = setup("linux", True)
calls.clear(); mod.rename_old_task()
check("not Windows: nothing runs", calls == [])

mod.sys.platform = REAL_PLATFORM
check.done()
