"""Run the whole test suite and print one line per test file.

    python tests/run_all.py            every automatic test
    python tests/run_all.py --quick    skip the slow window tests
    python tests/run_all.py --chrome   also the real-Chrome login test

On Linux without a screen, each test is started under xvfb-run when that is
installed (sudo apt-get install xvfb). The tests were written and run on
Linux; on Windows or macOS some platform-specific checks may need adjusting.

Optional tools that unlock a few more checks when installed: ffmpeg (video
frames for library covers), zbarimg from zbar-tools (reads the donate QR codes
back), crontab (a real crontab round trip), google-chrome (--chrome).
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "erome_suite.pyw"

# (file, extra arguments, needs a window)
TESTS = [
    ("test_download.py", [], False),
    ("test_worker.py", [], False),
    ("test_extras.py", [], True),
    ("test_cdp_login.py", [], False),
    ("test_theme_fallback.py", [], True),
    ("test_scroll.py", [], True),
    ("test_scroll.py", ["plain"], True),
    ("ui_flow.py", [], True),
    ("ui_flow.py", ["plain"], True),
    ("ui_flow2.py", [], True),
    ("ui_flow3.py", [], True),
    ("test_54.py", [], True),
    ("test_54.py", ["plain"], True),
    ("test_55.py", [], True),
    ("test_55.py", ["plain"], True),
    ("test_55b.py", [], True),
    ("test_55c.py", [], True),
    ("test_55d.py", [], False),
    ("test_55e.py", [], False),
    ("test_55f.py", [], True),
    ("test_55f.py", ["plain"], True),
    ("test_55g.py", [], True),
    ("test_55h.py", [], True),
    ("test_56.py", [], True),
    ("test_56.py", ["plain"], True),
    ("test_57.py", [], True),
    ("test_57.py", ["plain"], True),
    ("test_58.py", [], True),
    ("test_58.py", ["plain"], True),
    ("test_59.py", [], True),
    ("test_59.py", ["plain"], True),
    ("test_60.py", [], False),
    ("test_61.py", [], False),
    ("test_62.py", [], True),
    ("test_62.py", ["plain"], True),
]
SLOW = {"ui_flow.py", "ui_flow2.py", "ui_flow3.py"}


def command(script, args, window):
    cmd = [sys.executable, str(HERE / script), *args]
    if window and sys.platform.startswith("linux") and not os.environ.get("DISPLAY") \
            and shutil.which("xvfb-run"):
        cmd = ["xvfb-run", "-a", *cmd]
    return cmd


def main():
    quick, chrome = "--quick" in sys.argv, "--chrome" in sys.argv
    plan = [t for t in TESTS if not (quick and t[0] in SLOW)]
    if chrome:
        plan.append(("real_chrome_login.py", [str(APP)], True))
    failed, total = [], 0
    for script, args, window in plan:
        name = " ".join([script, *[a for a in args if a == "plain"]])
        t0 = time.time()
        proc = subprocess.run(command(script, args, window), capture_output=True, text=True,
                              cwd=HERE.parent, timeout=900)
        out = proc.stdout + proc.stderr
        summary = next((line.strip() for line in reversed(out.splitlines())
                        if "CHECKS PASS" in line or "FAILURES" in line), "")
        if script == "real_chrome_login.py":
            ok = "LOGGED IN, cookie has authed session: True" in out and "STILL OPEN" not in out
            summary = "logged in through real Chrome" if ok else "did not log in"
        else:
            ok = proc.returncode == 0 and "CHECKS PASS" in summary
        try:
            total += int(summary.split()[1]) if summary.startswith("ALL") else 0
        except (IndexError, ValueError):
            pass
        print(f"{'ok  ' if ok else 'FAIL'}  {name:<28} {summary or 'no summary'}  "
              f"({time.time() - t0:.0f}s)", flush=True)
        if not ok:
            failed.append(name)
            fails = [l for l in out.splitlines() if "[FAIL]" in l or "Error" in l][:8]
            for line in fails or out.splitlines()[-8:]:
                print("        " + line)
    print(f"\n{total} checks passed in {len(plan) - len(failed)} file(s)"
          + (f"; FAILED: {', '.join(failed)}" if failed else "; nothing failed"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
