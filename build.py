"""Package Erome Suite as a standalone app for the OS this runs on.

    python -m pip install -r requirements-build.txt
    python build.py

Output: dist/EromeSuite-<version>-<os>-<arch>.zip (Windows, macOS) or .tar.gz
(Linux), with Python, Tk and every package inside, so the person running it
needs nothing installed. On Linux an .AppImage is made as well when
appimagetool is on PATH or named in $APPIMAGETOOL. PyInstaller cannot cross-compile: build each OS on that OS. The
GitHub workflow in .github/workflows/build.yml does all three for you.

Before packaging, the freshly built app is run with --self-test, and the build
fails if any bundled package is missing. A broken build never gets zipped.

The app tells its user when a newer release exists. For that it has to know
which GitHub repository its releases are in: on GitHub Actions that is picked
up automatically; for a build on your own PC, set EROME_SUITE_REPO=owner/name
first (without it the build works, it just never checks for updates).
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "erome_suite.pyw"
VERSION = re.search(r'^VERSION = "([^"]+)"', SRC.read_text(encoding="utf-8"), re.M).group(1)
WIN, MAC = sys.platform.startswith("win"), sys.platform == "darwin"
# no space in the file name: easier to type, script and schedule
NAME = "EromeSuite" if (WIN or MAC) else "erome-suite"
OS_TAG = "windows" if WIN else "macos" if MAC else "linux"
_m = platform.machine().lower()
ARCH = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(_m, _m)
DIST, WORK = HERE / "dist", HERE / "build"
APP_TITLE = "Erome Suite"
STEM = f"EromeSuite-{VERSION}-{OS_TAG}-{ARCH}"
REPO = (os.environ.get("EROME_SUITE_REPO") or os.environ.get("GITHUB_REPOSITORY") or "").strip()


def built_executable():
    if MAC:
        return DIST / f"{NAME}.app" / "Contents" / "MacOS" / NAME
    return DIST / NAME / (f"{NAME}.exe" if WIN else NAME)


def load_app_module():
    """The app itself, imported without running it, to reuse its icon drawing."""
    import importlib.util
    from importlib.machinery import SourceFileLoader
    loader = SourceFileLoader("erome_suite_build", str(SRC))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(mod)
    return mod


def write_icons():
    """The app icon in each system's format, drawn by the app's own code."""
    WORK.mkdir(parents=True, exist_ok=True)
    img = load_app_module().tray_image(512)
    png = WORK / "erome-suite.png"
    img.resize((256, 256)).save(png)
    ico = WORK / "erome-suite.ico"
    img.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128),
                         (256, 256)])
    icns = WORK / "erome-suite.icns"
    img.save(icns)
    return {"png": png, "ico": ico, "icns": icns}


def write_build_info():
    """A small file bundled into the app: which repository to ask for updates."""
    WORK.mkdir(parents=True, exist_ok=True)
    path = WORK / "build_info.json"
    path.write_text(json.dumps({"repo": REPO, "version": VERSION}), encoding="utf-8")
    print(f"Update checks: {'releases of ' + REPO if REPO else 'off (no repository known)'}")
    return path


def run_pyinstaller():
    info = write_build_info()
    icons = write_icons()
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--onedir",        # a folder, not one self-extracting file: starts much faster
                           # and trips antivirus heuristics far less often
        "--windowed",      # no console window on Windows; a real .app on macOS
        "--name", NAME,
        "--distpath", str(DIST), "--workpath", str(WORK), "--specpath", str(WORK),
        "--collect-all", "ttkbootstrap",      # its themes and assets are data files
        "--collect-all", "apprise",           # loads its ~100 services as plugins
        "--hidden-import", "browser_cookie3",
        "--hidden-import", "websocket",       # imported lazily by the login window
        # imported lazily by PIL when ttkbootstrap draws its theme images; without
        # it the window fails to open at all
        "--hidden-import", "PIL._tkinter_finder",
        "--hidden-import", "PIL.ImageTk",
        "--add-data", f"{info}{os.pathsep}.",
        "--hidden-import", "pystray",
        "--hidden-import", "qrcode",           # the donate window's QR codes
        "--icon", str(icons["icns"] if MAC else icons["ico"]),
    ]
    if WIN:
        args += ["--hidden-import", "pystray._win32"]
    elif not MAC:
        args += ["--hidden-import", "pystray._xorg", "--hidden-import", "pystray._appindicator",
                 "--hidden-import", "pystray._gtk"]
    if MAC:
        args += ["--osx-bundle-identifier", "local.erome-suite"]
    args.append(str(SRC))
    subprocess.run(args, check=True, cwd=HERE)


def self_test():
    exe = built_executable()
    report_path = WORK / "self-test.json"
    proc = subprocess.run([str(exe), "--self-test", str(report_path)], timeout=120)
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    print(json.dumps(report, indent=2))
    if proc.returncode != 0 or not report.get("ok"):
        sys.exit(f"Self-test of the built app failed (exit {proc.returncode}). Not packaging.")
    if report.get("update_repo", "") != REPO:
        sys.exit(f"The built app reports update repository {report.get('update_repo')!r}, "
                 f"expected {REPO!r}. Not packaging.")
    if WIN:
        self_test_as_downloaded()


def self_test_as_downloaded():
    """Windows: run it again the way people do: unzipped from a browser download
    (every file marked as from the internet) into a folder with a space in it."""
    where = WORK / "Downloads" / "eme tools" / NAME
    shutil.rmtree(where.parent, ignore_errors=True)
    shutil.copytree(DIST / NAME, where)
    for f in where.rglob("*"):
        if f.is_file():
            try:
                with open(f"{f}:Zone.Identifier", "w") as ads:
                    ads.write("[ZoneTransfer]\nZoneId=3\n")
            except OSError:
                pass
    report_path = WORK / "self-test-downloaded.json"
    proc = subprocess.run([str(where / f"{NAME}.exe"), "--self-test", str(report_path)],
                          timeout=120, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL)
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    print("From a downloaded copy in a folder with a space:")
    print(json.dumps(report, indent=2))
    if proc.returncode != 0 or not report.get("ok"):
        sys.exit(f"Self-test of the downloaded-style copy failed (exit {proc.returncode}). "
                 "Not packaging.")
    shutil.rmtree(where.parent, ignore_errors=True)


def make_appimage():
    """Linux: one file people can download, mark executable and run. Needs
    appimagetool; skipped (with a note) when it is not available."""
    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool")
    if not tool:
        print("appimagetool not found: no AppImage this time (the .tar.gz is still made).")
        return None
    appdir = WORK / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    shutil.copytree(DIST / NAME, appdir / "usr" / "lib" / NAME, symlinks=True)
    shutil.copy2(WORK / "erome-suite.png", appdir / "erome-suite.png")
    (appdir / "erome-suite.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=" + APP_TITLE + "\nExec=erome-suite\n"
        "Icon=erome-suite\nCategories=Network;FileTransfer;\nTerminal=false\n",
        encoding="utf-8")
    apprun = appdir / "AppRun"
    apprun.write_text('#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\n'
                      f'exec "$HERE/usr/lib/{NAME}/{NAME}" "$@"\n', encoding="utf-8")
    apprun.chmod(0o755)
    out = DIST / f"{STEM}.AppImage"
    env = dict(os.environ, ARCH="x86_64" if ARCH == "x64" else "aarch64",
               APPIMAGE_EXTRACT_AND_RUN="1")     # no FUSE needed on the build machine
    subprocess.run([tool, "--no-appstream", str(appdir), str(out)], check=True, env=env)
    # the AppImage is the thing people run, so it gets its own self-test
    report_path = WORK / "self-test-appimage.json"
    proc = subprocess.run([str(out), "--self-test", str(report_path)], timeout=180,
                          env=dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1"))
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    if proc.returncode != 0 or not report.get("ok"):
        print(json.dumps(report, indent=2))
        sys.exit("Self-test of the AppImage failed. Not keeping it.")
    if report.get("scheduled_run_command", [""])[0] != str(out):
        sys.exit("The AppImage would schedule its temporary copy instead of itself: "
                 f"{report.get('scheduled_run_command')}")
    print(f"Built {out} ({out.stat().st_size / (1 << 20):.1f} MB)")
    return out


def package():
    if MAC:
        out = DIST / f"{STEM}.zip"
        # ditto keeps the bundle's symlinks and signatures intact; zipfile would not
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(DIST / f"{NAME}.app"),
                        str(out)], check=True)
    elif WIN:
        out = DIST / f"{STEM}.zip"
        root = DIST / NAME
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(root.rglob("*")):
                z.write(f, Path(NAME) / f.relative_to(root))
    else:
        out = DIST / f"{STEM}.tar.gz"
        with tarfile.open(out, "w:gz") as tar:   # tar keeps the executable bit
            tar.add(DIST / NAME, arcname=NAME)
    print(f"\nBuilt {out} ({out.stat().st_size / (1 << 20):.1f} MB)")
    return out


if __name__ == "__main__":
    for d in (DIST, WORK):
        shutil.rmtree(d, ignore_errors=True)
    run_pyinstaller()
    self_test()
    package()
    if not (WIN or MAC):
        make_appimage()
