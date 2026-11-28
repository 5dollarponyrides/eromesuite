"""5.5.0 part 4: scheduling on macOS (launchd) and Linux (systemd timer, cron)."""
import os, sys, json, tempfile, plistlib, subprocess, shlex
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app, Checker
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
home = tmp / "home"; home.mkdir()
mod.Path.home = staticmethod(lambda: home)
os.environ["XDG_CONFIG_HOME"] = str(home / ".config")
argv = ["/opt/Erome Suite/erome-suite", "--run"]
REAL_PLATFORM = sys.platform

print("=== the files it writes ===")
pl = plistlib.loads(mod.launchd_plist(argv, 3, 30))
check("launchd: program and arguments kept apart (spaces are safe)", pl["ProgramArguments"] == argv and pl["Label"] == mod.LAUNCHD_LABEL)
check("launchd: every day at 03:30", pl["StartCalendarInterval"] == {"Hour": 3, "Minute": 30})
svc, tmr = mod.systemd_units(argv + ['50% "odd"'], 3, 5)
check("systemd: the command quoted the way systemd reads it", 'ExecStart="/opt/Erome Suite/erome-suite" "--run" "50%% \\"odd\\""' in svc, svc)
check("systemd: daily at 03:05, catches up after the PC was off", "OnCalendar=*-*-* 03:05:00" in tmr and "Persistent=true" in tmr)
line = mod.cron_line(argv + ["a%b"], 3, 30)
check("cron: shell-quoted, % escaped, marked as ours", line.startswith("30 3 * * * '/opt/Erome Suite/erome-suite' --run a\\%b") and line.endswith(mod.CRON_MARK), line)

print("=== Linux with systemd ===")
calls = []
def fake_run(cmd, stdin_text=None):
    calls.append((cmd, stdin_text))
    if cmd[:3] == ["systemctl", "--user", "show-environment"]: return (0, "PATH=/usr/bin")
    if cmd == ["crontab", "-l"]: return (0, CRON[0])
    if cmd == ["crontab", "-"]: CRON[0] = stdin_text; return (0, "")
    return (0, "")
CRON = ["MAILTO=me\n0 1 * * * backup.sh\n"]
mod._run = fake_run
real_which = mod.shutil.which; mod.shutil.which = lambda n: f"/usr/bin/{n}"
mod.sys.platform = "linux"
ok, how, _ = mod.schedule_install("03:30", argv)
d = home / ".config" / "systemd" / "user"
check("a systemd timer is used when systemd is there", ok and how == "a systemd timer" and (d / "erome-suite-run.timer").is_file() and (d / "erome-suite-run.service").is_file())
check("...and switched on", (["systemctl", "--user", "enable", "--now", "erome-suite-run.timer"], None) in calls)
check("cron is left alone", not any(c[0][0] == "crontab" for c in calls))
calls.clear(); removed, _ = mod.schedule_uninstall()
check("remove: switched off and the files deleted", removed and not (d / "erome-suite-run.timer").exists() and (["systemctl", "--user", "disable", "--now", "erome-suite-run.timer"], None) in calls)

print("=== Linux without systemd: cron ===")
def no_systemd(cmd, stdin_text=None):
    if cmd[:2] == ["systemctl", "--user"]: return (1, "Failed to connect to bus")
    return fake_run(cmd, stdin_text)
mod._run = no_systemd
ok, how, _ = mod.schedule_install("03:30", argv)
check("cron is used instead", ok and how == "cron" and mod.CRON_MARK in CRON[0])
check("your other cron lines are kept", "MAILTO=me" in CRON[0] and "backup.sh" in CRON[0])
mod.schedule_install("04:45", argv)
check("scheduling again replaces it, never doubles it", CRON[0].count(mod.CRON_MARK) == 1 and "45 4 * * *" in CRON[0])
removed, _ = mod.schedule_uninstall()
check("remove takes out only our line", removed and mod.CRON_MARK not in CRON[0] and "backup.sh" in CRON[0])
check("remove again: says there was nothing", mod.schedule_uninstall() == (False, "no scheduled run found"))
mod.shutil.which = lambda n: None
check("neither systemd nor cron: says so", mod.schedule_install("03:30", argv)[0] is False)

print("=== macOS ===")
mod.sys.platform = "darwin"; mod.shutil.which = lambda n: f"/usr/bin/{n}"
mod.os.getuid = lambda: 501
calls.clear(); mod._run = fake_run
ok, how, _ = mod.schedule_install("07:10", argv)
plist = home / "Library" / "LaunchAgents" / f"{mod.LAUNCHD_LABEL}.plist"
check("launchd: the agent is written and loaded for this user", ok and how == "launchd" and plist.is_file() and (["launchctl", "bootstrap", "gui/501", str(plist)], None) in calls)
check("...at 07:10", plistlib.loads(plist.read_bytes())["StartCalendarInterval"] == {"Hour": 7, "Minute": 10})
calls.clear()
def old_mac(cmd, stdin_text=None):
    calls.append((cmd, stdin_text))
    return (5, "Bootstrap failed") if cmd[1] == "bootstrap" else (0, "")
mod._run = old_mac
ok, _, _ = mod.schedule_install("07:10", argv)
check("older macOS: falls back to launchctl load", ok and (["launchctl", "load", "-w", str(plist)], None) in calls)
mod._run = fake_run
removed, _ = mod.schedule_uninstall()
check("remove: unloaded and deleted", removed and not plist.exists())
mod.sys.platform = REAL_PLATFORM; mod.shutil.which = real_which

print("=== for real: this machine's crontab ===")
if real_which("crontab"):
    import importlib
    r = subprocess.run(["crontab", "-l"], capture_output=True, text=True); before = r.stdout if r.returncode == 0 else ""
    mod2 = load_app(); mod2.systemd_user_ok = lambda: False
    ok, how, out = mod2.schedule_install("02:15", ["/usr/bin/true", "--run"])
    now = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    check("a real crontab entry is made", ok and "15 2 * * * /usr/bin/true --run" in now, (ok, out, now))
    mod2.schedule_uninstall()
    after = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    check("...and removed again, leaving the rest as it was", mod2.CRON_MARK not in after.stdout and after.stdout.strip() == before.strip())
else:
    print("  (no crontab here; skipped)")
check.done()
