"""
Erome Suite v5: downloader, library manager and renamer in one window
=====================================================================
Replaces erome_grabber.pyw and erome_rename_tool.pyw. Double-click to run.

One-time setup (the app offers to do this for you on first launch):

    pip install requests beautifulsoup4 browser_cookie3 ttkbootstrap

ttkbootstrap is optional (it supplies the dark theme) and browser_cookie3
is only needed for "Fetch my liked". websocket-client is only needed for the
Log in button; the app offers to install it the first time you use it.

It reads the same erome_grabber_config.json and the same library files as
the old grabber, so your settings, archive and albums carry straight over:

    downloaded_archive.txt   every finished file, keyed albumId/filename
    completed_albums.txt     albums that finished clean
    failed_urls.txt          files that gave up after retries
    dead_files.txt           files Erome no longer has
    info.json (per album)    title, uploader, file order, on-disk names
    rename_log.csv           every rename, so the Undo tab can reverse it

What is new compared with grabber v4 + rename tool
  Download   Smart paste (links, profile names, or any text with links in
             it), clipboard watch, a queue you can add to while it runs,
             pause/resume, resumable partial files, adaptive back-off when
             the server says slow down, optional speed limit, disk-space
             guard, optional auto-rename of videos as each album finishes.
  Library    Browse, search and sort every downloaded album, see missing
             files at a glance, re-check albums for new files, and repair
             missing files in one click.
  Watchlist  Saved profiles you can re-check for new albums. Imports your
             favorites from the Enhancement Suite userscript backup.
  Rename     The rename tool and its Undo, now off the UI thread.
  Tools      Recovery scan, health check, duplicate finder, archive rebuild,
             CSV export.
  Safety     Windows-safe names everywhere, albums stay in their existing
             folder even if the uploader renames them, renamed files are
             never re-downloaded.

New in 5.1
  Login      Log in from inside the app (header button, or Settings > Login).
             Only the session cookie is kept. The password is stored only if
             you tick "Remember", and then only encrypted by Windows for your
             account; with it, an expired session renews itself.
  Schedule   erome_suite.pyw --run does a routine top-up with no window: the
             saved queue, new albums from your liked list, new albums from
             the watchlist. Settings > Background > daily run creates the Windows
             scheduled task for you. Progress goes to erome_suite_run.log.
             Flags: --no-liked  --no-watchlist  --no-queue
  Speed      Re-scans no longer wait the full album delay after albums that
             had nothing new.
  Userscript Press D on an album in the browser (Enhancement Suite 3.7+) and,
             with Watch clipboard on, it is queued here.

New in 5.3.0
  Data       Settings, the saved queue and watchlist, and the login window's
  folder     browser profile now live in a per-user folder instead of next to
             the app: %APPDATA%/erome-suite on Windows, ~/Library/Application
             Support/erome-suite on a Mac, ~/.config/erome-suite on Linux.
             Existing settings are copied there on first launch. Downloads are
             unchanged: they go wherever the Library field says. Put an empty
             file named erome_suite.portable next to the app to keep
             everything beside it instead (USB stick use).
  Builds     Can be packaged as a standalone app (no Python needed) for
             Windows, Mac and Linux; see build.py. Finds Chrome, Edge, Brave
             or Chromium for the login window on all three.

New in 5.2.1
  Login      Fixed the login window closing by itself a few seconds after it
             opened. The visitor cookie Erome sets before you log in was being
             taken for a login. A login now has to show a positive sign (a
             logout link, your liked albums, or staying on the liked page) and
             the session cookie has to change or a Remember Me cookie appear
             first. Each check is written to the activity log with its reason.

New in 5.1.1
  Config     The window no longer overwrites what a scheduled run saved (a
             renewed session, albums it finished, watchlist results).
  Login      "Remember me" is detected by name, id or label, and every login
             logs each Erome cookie with its lifetime.

New in 5.2
  Login      Erome's login form has a Cloudflare captcha, so Log in now opens
             a real Edge (or Chrome/Brave) window with its own profile, kept in
             erome_login_profile next to this app, and picks up the session as
             soon as you are logged in there. The app only reads that browser's
             cookie jar; it never touches the Erome page itself.
"""

import csv
import glob
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
import tkinter.font as tkfont
import webbrowser
import zlib
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote, urljoin, urlparse

REQUIRED_PKGS = "requests beautifulsoup4 browser_cookie3 ttkbootstrap"

# A packaged build (PyInstaller) has no separate .py file and no pip: every
# package is bundled, and the app lives next to its executable.
FROZEN = bool(getattr(sys, "frozen", False))
# A Linux AppImage runs from a temporary, read-only mount; the file the user
# actually has is in $APPIMAGE, so that is what "the app" means for a portable
# marker or a scheduled run.
APPIMAGE = os.environ.get("APPIMAGE", "") if FROZEN else ""
APP_DIR = (Path(APPIMAGE).resolve().parent if APPIMAGE else
           Path(sys.executable).resolve().parent if FROZEN
           else Path(os.path.abspath(__file__)).parent)


def _offer_install():
    """First launch on a fresh machine: offer to pip-install what is missing
    instead of making the user find a terminal."""
    if "--run" in sys.argv or "--self-test" in sys.argv:
        sys.exit(3)   # nobody to ask
    root = tk.Tk()
    if FROZEN:   # a build bundles every package; reaching here means a bad build
        root.withdraw()
        messagebox.showerror("Erome Suite", "This build is missing a required package. "
                                            "Download it again.")
        sys.exit(1)
    root.withdraw()
    go = messagebox.askyesno(
        "Erome Suite: one-time setup",
        "Some Python packages this app needs are not installed yet:\n\n"
        f"    {REQUIRED_PKGS}\n\n"
        "Install them now? This takes about a minute and only happens once.")
    if not go:
        messagebox.showinfo(
            "Erome Suite",
            "No problem. To install them yourself, run this in a terminal:\n\n"
            f"pip install {REQUIRED_PKGS}")
        sys.exit(1)
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", *REQUIRED_PKGS.split()],
            capture_output=True, text=True, creationflags=flags)
    except Exception as e:
        messagebox.showerror("Erome Suite", f"Could not run pip: {e}")
        sys.exit(1)
    if proc.returncode != 0:
        messagebox.showerror(
            "Erome Suite",
            "pip reported an error:\n\n" + (proc.stderr or proc.stdout)[-900:])
        sys.exit(1)
    messagebox.showinfo("Erome Suite", "Installed. The app will now restart.")
    root.destroy()
    subprocess.Popen([sys.executable, str(APP_DIR / Path(__file__).name)])
    sys.exit(0)


try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    _offer_install()

# EROME_SUITE_PLAIN is set when the app relaunches itself after the theme
# engine failed (see make_root): that run must not even import ttkbootstrap.
if os.environ.get("EROME_SUITE_PLAIN"):
    HAS_TB = False
else:
    try:
        import ttkbootstrap as tb
        HAS_TB = True
    except ImportError:
        HAS_TB = False

APP_NAME = "Erome Suite"
# Folder and file names never have spaces in them. Versions up to 5.5.0 used
# APP_NAME as the folder name on Windows and macOS; migrate_legacy_files()
# moves those over.
APP_SLUG = "erome-suite"
OLD_DIR_NAME = "Erome Suite"
VERSION = "5.8.0"

# Where this app's releases are published, as "owner/name" on GitHub. Used only
# to tell the user a newer version exists. A packaged build gets it from the
# build_info.json that build.py writes; fill it in here when running from source.
UPDATE_REPO = "5dollarponyrides/eromesuite"

# Optional donations. Leave both empty and the button does not exist.
# DONATE_URL: optional https link to a hosted checkout (pay by card or with any
# coin); shown as an extra button in the donate window.
# DONATE_ADDRESSES: (coin, address) pairs. The donate window shows each as a QR
# code a phone wallet can scan, a button that opens a wallet app on this
# computer with the address filled in, and Copy. Checked with each coin's own
# checksum when they were added.
DONATE_LABEL = "Buy me some lotion"
DONATE_URL = ""
DONATE_ADDRESSES = (
    ("Bitcoin (BTC)", "bc1qqw4y5z0xrvanze8d8qjdamwz3gwj9wvppjyteq"),
    ("Ethereum (ETH)", "0xC2d7Ebfb3E99a0877B3E5B68eDaE96e23e49B954"),
    ("Monero (XMR)", "42XTo8RPjYPDytkEHd6XPvXYmxgda4eKchuU2NnkUnVGQKaBbjKbFMSVwHr"
                     "kCaEN889ryXFbPhK6PeiQaRryVcLaEAYSjcx"),
)

BASE = "https://www.erome.com"
COOKIE_DOMAIN = "www.erome.com"


def default_user_agent():
    """A current Firefox on the OS this is actually running on."""
    if sys.platform.startswith("win"):
        os_part = "Windows NT 10.0; Win64; x64"
    elif sys.platform == "darwin":
        os_part = "Macintosh; Intel Mac OS X 10.15"
    else:
        os_part = "X11; Linux x86_64"
    return f"Mozilla/5.0 ({os_part}; rv:160.0) Gecko/20100101 Firefox/160.0"


HEADERS = {
    "User-Agent": default_user_agent(),
    "Referer": BASE + "/",
    "Accept-Language": "en-US,en;q=0.5",
}


PROXY = {"url": ""}      # one shared setting, read whenever a session is made
PROXY_SCHEMES = ("http", "https", "socks5", "socks5h", "socks4")


def clean_proxy(url):
    """Normalize what was typed in the Proxy field. '' means no proxy.
    'host:port' is taken as an http proxy. Raises ValueError with a sentence
    for the user when it cannot be a proxy address."""
    url = (url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    parts = urlparse(url)
    if parts.scheme.lower() not in PROXY_SCHEMES:
        raise ValueError(f"a proxy address starts with one of: {', '.join(PROXY_SCHEMES)}")
    try:
        port = parts.port
    except ValueError:
        port = None
    if not parts.hostname or not port:
        raise ValueError("a proxy address needs a host and a port, like "
                         "http://127.0.0.1:8080 or socks5://127.0.0.1:1080")
    return url


def set_proxy(url=""):
    """Use this proxy for every request to Erome from now on. Returns the
    address in use ('' for none); a bad address counts as none."""
    try:
        PROXY["url"] = clean_proxy(url)
    except ValueError:
        PROXY["url"] = ""
    return PROXY["url"]


def proxy_map():
    """requests' proxies argument, or None to leave the system settings alone."""
    url = PROXY["url"]
    return {"http": url, "https": url} if url else None


def proxy_for_browser():
    """The same proxy as a browser command-line flag value. A browser does not
    accept a user name and password there, so those are left out (it asks)."""
    url = PROXY["url"]
    if not url:
        return ""
    parts = urlparse(url)
    scheme = "socks5" if parts.scheme.lower() == "socks5h" else parts.scheme.lower()
    return f"{scheme}://{parts.hostname}:{parts.port}"


def use_proxy(session):
    proxies = proxy_map()
    if proxies:
        session.proxies.update(proxies)
    return session


def set_user_agent(ua=""):
    """Send the given browser ID from now on, or the default when it is empty
    or not a plausible one. A session made in the login window is used with
    that browser's own ID, so Erome sees one consistent browser."""
    ua = (ua or "").strip()
    ok = (ua.startswith("Mozilla/5.0 ") and len(ua) < 300 and ua.isprintable()
          and "Headless" not in ua)
    HEADERS["User-Agent"] = ua if ok else default_user_agent()
    return HEADERS["User-Agent"]
ALBUM_RE = re.compile(r"https?://(?:www\.)?erome\.com/a/([A-Za-z0-9]+)")
PROFILE_URL_RE = re.compile(r"https?://(?:www\.)?erome\.com/([^/?#\s]+)/?$")
USERNAME_RE = re.compile(r"[A-Za-z0-9_.\-]{2,40}")
RESERVED_PATHS = {"a", "user", "search", "explore", "login", "register", "videos"}

# ---- where the app keeps its own files (NOT the downloads: those go wherever
# the Library field points, and the library keeps its own bookkeeping files)
CONFIG_NAME = "erome_grabber_config.json"   # the old grabber's name, kept on purpose
PROFILE_NAME = "erome_login_profile"
PORTABLE_MARKER = "erome_suite.portable"


def data_dirs():
    """(settings folder, browser-profile folder) for this user on this OS.

    Windows keeps the login browser's profile under LOCALAPPDATA, because
    browser caches have no business roaming between PCs on a work network.
    An empty erome_suite.portable file next to the app keeps both beside it."""
    if (APP_DIR / PORTABLE_MARKER).exists():
        return APP_DIR, APP_DIR
    home = Path.home()
    if sys.platform.startswith("win"):
        roaming = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        return roaming / APP_SLUG, local / APP_SLUG
    if sys.platform == "darwin":
        d = home / "Library" / "Application Support" / APP_SLUG
        return d, d
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    share = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    return cfg / APP_SLUG, share / APP_SLUG


def old_data_dirs():
    """Where versions up to 5.5.0 kept things on Windows and macOS (folder
    names with a space). None elsewhere and in portable mode."""
    if DATA_DIR == APP_DIR:
        return None, None
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return DATA_DIR.with_name(OLD_DIR_NAME), LOCAL_DIR.with_name(OLD_DIR_NAME)
    return None, None


def move_old_dir(old, new):
    """Rename an old-named folder to its new name. If the new one already
    exists, nothing is touched. Falls back to copying the settings file when
    the rename fails (a file in use, usually the login browser)."""
    if old is None or old == new or not old.is_dir() or new.exists():
        return
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)
        STARTUP_NOTES.append(f"Folder moved from {old} to {new}.")
        return
    except OSError:
        pass
    old_cfg = old / CONFIG_NAME
    if old_cfg.is_file():
        try:
            new.mkdir(parents=True, exist_ok=True)
            for f in old.iterdir():
                if f.is_file():
                    shutil.copy2(f, new / f.name)
            STARTUP_NOTES.append(f"Settings copied from {old} to {new}. The old "
                                 f"folder could not be moved and is no longer used.")
        except OSError as e:
            STARTUP_NOTES.append(f"Could not copy settings to {new}: {e}")


DATA_DIR, LOCAL_DIR = data_dirs()
CONFIG_PATH = DATA_DIR / CONFIG_NAME
STARTUP_NOTES = []   # things to tell the user once the window is up


def migrate_legacy_files():
    """First launch after the move: bring settings (copied, so an older copy of
    the app still works) and the login browser profile (moved, it is large)
    over from beside the app. Never overwrites anything already moved.
    Also moves the folders versions up to 5.5.0 used on Windows and macOS,
    whose names had a space in them."""
    if DATA_DIR == APP_DIR:
        return
    old_data, old_local = old_data_dirs()
    move_old_dir(old_data, DATA_DIR)
    if old_local != old_data:
        move_old_dir(old_local, LOCAL_DIR)
    old_cfg = APP_DIR / CONFIG_NAME
    if old_cfg.is_file() and not CONFIG_PATH.exists():
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old_cfg, CONFIG_PATH)
            STARTUP_NOTES.append(f"Settings now live in {DATA_DIR}. They were copied "
                                 f"from {old_cfg}, which is no longer used.")
        except OSError as e:
            STARTUP_NOTES.append(f"Could not copy settings to {DATA_DIR}: {e}")
    old_prof = APP_DIR / PROFILE_NAME
    new_prof = LOCAL_DIR / PROFILE_NAME
    if old_prof.is_dir() and not new_prof.exists():
        try:
            LOCAL_DIR.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old_prof), str(new_prof))
        except (OSError, shutil.Error):
            pass   # in use, or another drive: the login window just starts fresh

FILE_DELAY = 1.5        # seconds between file downloads
ALBUM_DELAY = 3.0       # seconds between albums
PAGE_DELAY = 1.0        # seconds between listing-page fetches
MAX_LISTING_PAGES = 300
RETRY_DELAYS = (5, 15)  # backoff waits; total attempts = len + 1
MAX_THROTTLE_WAITS = 4  # times we will sit out a "slow down" per file
DISK_RESERVE = 200 << 20  # never fill the drive closer than this

ARCHIVE_NAME = "downloaded_archive.txt"
COMPLETED_NAME = "completed_albums.txt"
FAILED_NAME = "failed_urls.txt"
DEAD_NAME = "dead_files.txt"
FILTERED_NAME = "filtered_albums.json"
TRIMMED_NAME = "trimmed_albums.json"   # album id -> content filter it was completed under,
                                       # for albums the filter left some files out of
GONE_NAME = "gone_albums.json"   # album id -> the day Erome no longer had the album
LIKED_NAME = "liked_albums.json"   # the liked list as last read, so a fetch reads only what changed
LIKED_FULL_DAYS = 7      # read the whole liked list again after this many days
LEFT_OUT_NAME = "left_out_albums.json"   # album id -> {title, uploader, date}: left out by hand
RENAME_LOG = "rename_log.csv"
UNDO_LOG = "undo_log.csv"
DUP_LOG = "duplicates_log.csv"
DUP_DIR = "_duplicates"

VIDEO_EXT = {".mp4", ".m4v", ".mov", ".webm", ".avi", ".mkv", ".ts"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}
MEDIA_EXT = VIDEO_EXT | IMAGE_EXT

# Two-phase rename scratch files. Deliberately NOT a video extension, so a
# crashed run can't leave files that the next scan mistakes for album media.
TEMP_PREFIX = "__rn_"
TEMP_SUFFIX = ".rntmp"

# Clipboard text that starts with this is a login handed over by the userscript
# ("Send this login to Erome Suite"), not a list of album links.
COOKIE_MARKER = "EROME-SUITE-COOKIE "
# ...and this one asks to watch the album(s) that follow (userscript key W).
WATCH_MARKER = "EROME-SUITE-WATCH "
ALBUM_ID_RE = re.compile(r"[A-Za-z0-9]{1,32}")
WATCHED_KEYS = ("title", "uploader", "added", "checked", "new", "last_new", "result")


# ================================================================ utilities
def classify(url):
    ext = os.path.splitext(urlparse(url).path)[1].lower()
    if ext in VIDEO_EXT:
        return "video"
    if ext in IMAGE_EXT:
        return "image"
    return "other"


def parse_hms(text):
    """'06:12' -> 372 seconds. Accepts h:mm:ss, mm:ss, or bare seconds."""
    if not text:
        return None
    try:
        parts = [int(p) for p in text.strip().split(":")]
    except ValueError:
        return None
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 1:
        return parts[0]
    return None


def fmt_bytes(n):
    n = n or 0
    if n >= 1 << 40:
        return f"{n / (1 << 40):.2f} TB"
    if n >= 1 << 30:
        return f"{n / (1 << 30):.2f} GB"
    if n >= 1 << 20:
        return f"{n / (1 << 20):.1f} MB"
    return f"{n / 1024:.0f} KB"


def fmt_clock(seconds):
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def now_stamp(ms=False):
    """Sortable timestamp. Rename batches use the millisecond form so that two
    batches can never share a stamp and be mistaken for one."""
    now = datetime.now()
    stamp = now.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{now.microsecond // 1000:03d}" if ms else stamp


def album_url_for(album_id):
    return f"{BASE}/a/{album_id}"


def album_id_of(url):
    m = ALBUM_RE.match(url or "")
    return m.group(1) if m else None


def extract_album_urls(text):
    """Every album link in a blob of text, canonicalised and de-duplicated,
    in the order they appear. Works on a pasted page, chat log, anything."""
    seen, out = set(), []
    for m in ALBUM_RE.finditer(text or ""):
        url = album_url_for(m.group(1))
        if url not in seen:
            seen.add(url)
            out.append(url)
    return out


def parse_profile(token):
    """A username from a profile URL or a bare name, else None."""
    token = (token or "").strip().rstrip("/")
    if not token:
        return None
    m = PROFILE_URL_RE.match(token)
    name = m.group(1) if m else (token if USERNAME_RE.fullmatch(token) else None)
    if not name or name.lower() in RESERVED_PATHS:
        return None
    return name


def media_url_key(url):
    """Durable archive key: albumId/filename. CDN host (sNN.erome.com) can
    change when albums migrate between storage servers; the album id and
    filename in the path don't."""
    parts = [p for p in urlparse(url).path.split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return url


def read_lines(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return []
    return [l.strip() for l in text.splitlines() if l.strip()]


def write_text_atomic(path, text):
    """Write via a temp file + rename, so a crash mid-write can never leave a
    half-written state file behind."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def write_json_atomic(path, data):
    write_text_atomic(path, json.dumps(data, indent=2))


def open_path(path):
    """Open a folder or file in the system file manager."""
    path = str(path)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: only exists on Windows
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


# ================================================================ naming
# Illegal as a filename STEM on Windows even with an extension appended:
# CON.mp4 fails the same way CON does.
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
# Control chars, DEL, zero-width marks, bidi overrides, BOM. Legal on NTFS but
# they produce names that don't look like what they are.
# NOTE: tab/newline/CR/VT/FF are deliberately EXCLUDED: the \s+ collapse below
# turns those into a space. Deleting them outright would fuse words.
_INVISIBLE_RE = re.compile(r"[\x00-\x08\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\ufeff]")
# The nine characters Windows actually rejects.
_ILLEGAL_RE = re.compile(r'[<>:"/\\|?*]')
# Dots and every flavour of space, including NBSP and the ideographic space.
_TRIM_CHARS = " .\t\r\n\u00a0\u3000"


def sanitize(name, maxlen=80):
    """Make an arbitrary title safe as a Windows 11 file or FOLDER name.

    Order matters: truncate BEFORE the final trim, or the slice can put back a
    trailing dot the earlier strip removed. On a file that is merely ugly (the
    extension follows it); on a DIRECTORY, Windows silently eats the trailing
    dot, so the path we think we created is not the path that exists.
    """
    name = _INVISIBLE_RE.sub("", str(name))
    name = _ILLEGAL_RE.sub("-", name)      # replace, don't delete: "A/B" -> "A-B"
    name = re.sub(r"\s+", " ", name)       # collapses NBSP, tabs, newlines too
    name = name.strip(_TRIM_CHARS)
    name = name[:maxlen].strip(_TRIM_CHARS)
    if not name:
        return "album"
    # Windows resolves the reserved name from the segment before the FIRST dot,
    # so "CON.PART.mp4" is as illegal as "CON.mp4": the "_" has to go on that
    # first segment, not on the end of the whole name.
    head, dot, rest = name.partition(".")
    if head.upper() in RESERVED_NAMES:
        name = f"{head}_{dot}{rest}"
    return name


def sanitize_filename(name, maxlen=120):
    """sanitize() for a leaf filename: the extension is protected from the
    truncation, so a very long title can't produce an extensionless file."""
    stem, ext = os.path.splitext(name)
    ext = _ILLEGAL_RE.sub("-", _INVISIBLE_RE.sub("", ext))[:16]
    return sanitize(stem, max(1, maxlen - len(ext))) + ext


DEFAULT_TEMPLATE = "{title}_{id}/{file}"
TEMPLATE_CHOICES = [
    "{title}_{id}/{file}",
    "{title}_{id}/{title}_{n}{ext}",
    "{uploader}/{title}_{id}/{file}",
    "{uploader}_{id}_{file}",
    "{title}_{id}_{n}{ext}",
]


def build_rel_path(template, *, title, album_id, uploader, fname, n=1, total=1):
    """Turn a path template into a sanitized relative Path.

    Tokens: {title} {id} {uploader} {file} {n} {ext}. '/' creates subfolders.
    {n} is the file's 1-based position in the album, zero-padded; {ext}
    includes the dot. Bad templates fall back to the default."""
    template = (template or DEFAULT_TEMPLATE).strip()
    if not any(t in template for t in ("{file}", "{n}")):
        template = template.rstrip("/\\") + "/{file}"
    ext = os.path.splitext(fname)[1]
    width = max(2, len(str(total)))
    vals = {
        "title": sanitize(title),
        "id": album_id,
        "uploader": sanitize(uploader or "unknown"),
        "file": fname,
        "n": str(n).zfill(width),
        "ext": ext,
    }
    try:
        rel = template.format(**vals)
    except (KeyError, IndexError, ValueError):
        rel = DEFAULT_TEMPLATE.format(**vals)
    # {n} without {ext} or {file} would produce extensionless files: fix it
    if not os.path.splitext(rel)[1]:
        rel += ext
    parts = [p for p in rel.replace("\\", "/").split("/") if p.strip()]
    if not parts:
        return Path(sanitize_filename(fname))
    # directories get the folder rules; only the leaf protects its extension
    parts = [sanitize(p, 120) for p in parts[:-1]] + [sanitize_filename(parts[-1], 120)]
    return Path(*parts)


# ================================================================ info.json
def load_info(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def iter_info_files(root):
    """Every info.json the grabber may have written, in either layout:
    <album folder>/info.json, or _info/<album id>.json for flat layouts."""
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        if d.name == DUP_DIR:
            dirnames[:] = []
            continue
        if d.name == "_info":
            for f in filenames:
                if f.endswith(".json"):
                    yield d / f
        elif "info.json" in filenames:
            yield d / "info.json"


def info_base(root, info_path):
    """The folder an info.json's file names are relative to."""
    info_path = Path(info_path)
    return Path(root) if info_path.parent.name == "_info" else info_path.parent


def recorded_names(info):
    """{original CDN filename: name actually on disk}, from a prior info.json.

    Before anyone renames anything these are identical. After a rename,
    files[].name is the new on-disk name while source_name still holds the
    CDN original, which is what makes renaming invisible to the downloader."""
    out = {}
    for e in (info.get("files") or []):
        if isinstance(e, dict) and e.get("source_name") and e.get("name"):
            out[e["source_name"]] = e["name"]
    return out


def recorded_on_disk(album_parent, source_name, disk_names):
    """The on-disk name for this CDN file if info.json knows one AND it is
    really there. None otherwise."""
    rec = disk_names.get(source_name)
    if not rec:
        return None
    try:
        p = Path(album_parent) / rec
        if p.exists() and p.stat().st_size > 0:
            return rec
    except OSError:
        pass
    return None


def file_is_present(dest, album_parent, source_name, disk_names):
    """Has this file already been downloaded, under EITHER the name we would
    pick now or a name it was renamed to afterwards?"""
    try:
        if dest.exists() and dest.stat().st_size > 0:
            return True
    except OSError:
        pass
    return recorded_on_disk(album_parent, source_name, disk_names) is not None


def index_album_dirs(root):
    """{album_id: existing folder}. Lets a re-scan keep adding to the folder an
    album already lives in, even if the uploader has since renamed the album
    or the naming rules changed. Without it the album would split in two."""
    out = {}
    for info_path in iter_info_files(root):
        if info_path.parent.name == "_info":
            continue
        aid = load_info(info_path).get("album_id")
        if aid:
            out[aid] = info_path.parent
    return out


# ================================================================ state files
def migrate_archive(path, log):
    """One-time: rewrite full-URL archive entries to albumId/filename keys."""
    path = Path(path)
    lines = read_lines(path)
    if not any(l.startswith("http") for l in lines):
        return set(lines)
    migrated = {media_url_key(l) if l.startswith("http") else l for l in lines}
    write_text_atomic(path, "\n".join(sorted(migrated)) + "\n")
    log(f"Migrated archive to durable keys ({len(migrated)} entries).")
    return migrated


class Store:
    """The library's state files, loaded once and appended to under a lock.

    One Store lives for the length of a download run. Tools that rewrite these
    files (repair, rebuild, recovery) only run while no download is active."""

    def __init__(self, out_dir, log):
        self.dir = Path(out_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.archive = migrate_archive(self.dir / ARCHIVE_NAME, log)
        self.completed = set(read_lines(self.dir / COMPLETED_NAME))
        self.failed = set(read_lines(self.dir / FAILED_NAME))
        self.dead = set(read_lines(self.dir / DEAD_NAME))
        # album_id -> "filter|min_sec" for albums where nothing matched the
        # content filter, so the next run can skip them without a page fetch.
        self.filtered = load_info(self.dir / FILTERED_NAME)
        self._filtered_dirty = False
        # album_id -> filter signature, for completed albums the filter left
        # files out of: a different filter makes them worth reading again.
        self.trimmed = load_info(self.dir / TRIMMED_NAME)
        self._trimmed_dirty = False
        self._files = {}

    def _append(self, name, line):
        f = self._files.get(name)
        if f is None:
            f = self._files[name] = open(self.dir / name, "a", encoding="utf-8")
        f.write(line + "\n")
        f.flush()

    def has(self, key):
        with self.lock:
            return key in self.archive

    def add_archive(self, key):
        with self.lock:
            if key not in self.archive:
                self.archive.add(key)
                self._append(ARCHIVE_NAME, key)

    def add_completed(self, album_id):
        with self.lock:
            if album_id not in self.completed:
                self.completed.add(album_id)
                self._append(COMPLETED_NAME, album_id)

    def drop_completed(self, album_id):
        """It turned out to have files we do not have yet."""
        with self.lock:
            if album_id not in self.completed:
                return
            self.completed.discard(album_id)
            f = self._files.pop(COMPLETED_NAME, None)
            if f is not None:
                f.close()
            p = self.dir / COMPLETED_NAME
            write_text_atomic(p, "".join(l + "\n" for l in read_lines(p) if l != album_id))

    def add_failed(self, url):
        with self.lock:
            if url not in self.failed:
                self.failed.add(url)
                self._append(FAILED_NAME, url)

    def add_dead(self, url):
        with self.lock:
            if url not in self.dead:
                self.dead.add(url)
                self._append(DEAD_NAME, url)

    def set_filtered(self, album_id, signature):
        with self.lock:
            if self.filtered.get(album_id) != signature:
                self.filtered[album_id] = signature
                self._filtered_dirty = True

    def clear_filtered(self, album_id):
        with self.lock:
            if self.filtered.pop(album_id, None) is not None:
                self._filtered_dirty = True

    def set_trimmed(self, album_id, signature):
        with self.lock:
            if signature is None:
                if self.trimmed.pop(album_id, None) is not None:
                    self._trimmed_dirty = True
            elif self.trimmed.get(album_id) != signature:
                self.trimmed[album_id] = signature
                self._trimmed_dirty = True

    def close(self):
        with self.lock:
            if self._trimmed_dirty:
                try:
                    write_json_atomic(self.dir / TRIMMED_NAME, self.trimmed)
                except OSError:
                    pass
                self._trimmed_dirty = False
            for f in self._files.values():
                try:
                    f.close()
                except OSError:
                    pass
            self._files = {}
            if self._filtered_dirty:
                try:
                    write_json_atomic(self.dir / FILTERED_NAME, self.filtered)
                except OSError:
                    pass
                self._filtered_dirty = False


def forget_entries(out_dir, keys=(), album_ids=()):
    """Make the downloader willing to fetch things again.

    keys      archive keys (albumId/filename) to drop from the archive and
              from dead_files.txt
    album_ids albums to drop from the completed and filtered lists

    Returns the number of archive keys actually removed. Only call this while
    no download is running: a live Store holds these files open."""
    out_dir = Path(out_dir)
    keys, album_ids = set(keys), set(album_ids)
    removed = 0
    if keys:
        p = out_dir / ARCHIVE_NAME
        lines = read_lines(p)
        kept = [l for l in lines if media_url_key(l) not in keys and l not in keys]
        removed = len(lines) - len(kept)
        if removed:
            write_text_atomic(p, "\n".join(kept) + ("\n" if kept else ""))
        p = out_dir / DEAD_NAME
        lines = read_lines(p)
        kept = [l for l in lines if media_url_key(l) not in keys]
        if len(kept) != len(lines):
            write_text_atomic(p, "\n".join(kept) + ("\n" if kept else ""))
    if album_ids:
        p = out_dir / COMPLETED_NAME
        lines = read_lines(p)
        kept = [l for l in lines if l not in album_ids]
        if len(kept) != len(lines):
            write_text_atomic(p, "\n".join(kept) + ("\n" if kept else ""))
        p = out_dir / FILTERED_NAME
        data = load_info(p)
        if any(a in data for a in album_ids):
            for a in album_ids:
                data.pop(a, None)
            write_json_atomic(p, data)
    return removed


# ================================================================ config
class ConfigUnreadable(Exception):
    """The settings file is there but could not be read."""


def read_config():
    """The settings file as a dict, {} when there is none. Raises
    ConfigUnreadable when it exists but cannot be read, even after a few
    tries: on Windows another program can hold it for a moment. Whoever
    changes and saves the settings must not go on with {} then, that would
    wipe the library folder, the queue, the watchlist and the login."""
    err = None
    for attempt in range(6):
        if attempt:
            time.sleep(0.1)
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                return data
            err = ValueError("not a settings file")
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            err = e
    raise ConfigUnreadable(str(err))


def load_config():
    """read_config for starting up: an unreadable file is set aside as .bad
    and the defaults are used."""
    try:
        return read_config()
    except ConfigUnreadable:
        try:
            shutil.copy2(CONFIG_PATH, CONFIG_PATH.with_name(CONFIG_PATH.name + ".bad"))
        except OSError:
            pass
        return {}


def save_config(cfg):
    """Returns True when it was written."""
    for attempt in range(6):
        if attempt:
            time.sleep(0.1)
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(CONFIG_PATH, cfg)
            return True
        except OSError:
            continue
        except Exception:
            return False
    return False


def change_config(change):
    """Read the settings, let change(cfg) alter them, save. Nothing is saved
    when they cannot be read. Returns the settings, or None."""
    try:
        cfg = read_config()
    except ConfigUnreadable:
        return None
    change(cfg)
    save_config(cfg)
    return cfg


def donate_link():
    """DONATE_URL when it is a plain https link, else ''."""
    url = DONATE_URL.strip()
    return url if url.startswith("https://") and url.isprintable() and " " not in url else ""


def donate_target():
    """('addresses', [(coin, address), ...]) when there are addresses (the donate
    window, which also offers the link), ('url', link) when there is only a
    link, or () for no donate button at all."""
    pairs = [(str(c).strip(), str(a).strip()) for c, a in DONATE_ADDRESSES
             if str(a).strip() and str(a).strip().isprintable() and len(str(a)) < 200
             and " " not in str(a).strip()]
    if pairs:
        return "addresses", pairs
    return ("url", donate_link()) if donate_link() else ()


# the link scheme each coin's wallets register for, so one click (or one scan)
# opens a wallet with the address already filled in
PAY_SCHEMES = {"BTC": "bitcoin", "ETH": "ethereum", "XMR": "monero", "LTC": "litecoin",
               "DOGE": "dogecoin", "BCH": "bitcoincash"}


def coin_ticker(label):
    m = re.search(r"\(([A-Z]{2,6})\)", label)
    return m.group(1) if m else label.strip().upper()


def payment_uri(label, address):
    """bitcoin:..., ethereum:..., monero:... (BIP21, EIP-681 and Monero's own
    form). A note naming the app is added where the coin's format has one."""
    scheme = PAY_SCHEMES.get(coin_ticker(label))
    if not scheme:
        return address
    note = "Erome%20Suite"
    if scheme in ("bitcoin", "litecoin", "dogecoin", "bitcoincash"):
        return f"{scheme}:{address}?label={note}"
    if scheme == "monero":
        return f"monero:{address}?tx_description={note}"
    return f"{scheme}:{address}"


def qr_image(text, size=240):
    """A PIL image of text as a QR code, or None without the qrcode package."""
    try:
        import qrcode
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=3)
        qr.add_data(text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").get_image()
        from PIL import Image
        return img.convert("RGB").resize((size, size), Image.NEAREST)
    except Exception:
        return None


# ================================================================ export / import
# What a settings export carries. Never the Erome login (session cookie,
# remembered password, browser ID): those stay on the PC they were made on.
DEFAULT_SETTINGS = {
    "media_filter": "all", "min_video_sec": 0, "max_video_sec": 0, "skip_words": "",
    "only_words": "", "path_template": "{title}_{id}/{file}", "parallel": 1,
    "file_delay": 1.5, "album_delay": 3.0, "speed_limit_mbps": 0, "browser": "firefox",
    "auto_rename": False, "watch_clipboard": False, "ntfy_url": "", "theme": "darkly",
    "check_updates": True, "proxy": "", "schedule_time": "03:30",
    "desktop_on_finish": False, "desktop_on_new": False, "discreet_notify": True, "keep_running": False,
    "watch_every_hours": 0, "watch_auto_download": False, "album_watch_days": 0,
}
EXPORT_KIND = "erome-suite-settings"


def export_settings(cfg):
    """The parts of the settings worth carrying to another PC, as one dict."""
    return {
        "kind": EXPORT_KIND, "app": APP_NAME, "version": VERSION,
        "exported": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "settings": {k: cfg[k] for k in DEFAULT_SETTINGS if k in cfg},
        "library": cfg.get("out_dir", ""),
        "watchlist": cfg.get("watchlist") or {},
        "watched_albums": cfg.get("watched_albums") or {},
        "queue": cfg.get("queue") or [],
    }


def read_settings_export(path):
    """Read a file written by export_settings. Returns (settings, library,
    watchlist, queue, watched albums) holding only what this app understands: unknown keys,
    wrong types and anything that is not an Erome album or profile are dropped.
    Raises ValueError with a sentence for the user when it is not such a file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"the file could not be read ({e})")
    if not isinstance(data, dict) or data.get("kind") != EXPORT_KIND:
        raise ValueError("it is not a settings file exported by this app")
    settings = {}
    for key, default in DEFAULT_SETTINGS.items():
        val = (data.get("settings") or {}).get(key)
        if isinstance(default, bool):
            ok = isinstance(val, bool)
        elif isinstance(default, (int, float)):
            ok = isinstance(val, (int, float)) and not isinstance(val, bool) and val >= 0
        else:
            ok = isinstance(val, str) and len(val) < 2000
        if ok:
            settings[key] = val
    watch = {}
    for name, info in (data.get("watchlist") or {}).items() \
            if isinstance(data.get("watchlist"), dict) else ():
        if isinstance(name, str) and USERNAME_RE.fullmatch(name):
            watch[name] = {k: v for k, v in info.items() if k in ("known", "new", "checked")
                           and isinstance(v, (int, str))} if isinstance(info, dict) else {}
    queue_items = []
    for item in data.get("queue") if isinstance(data.get("queue"), list) else ():
        if isinstance(item, (list, tuple)) and item and isinstance(item[0], str) \
                and album_id_of(item[0]):
            rest = [x if isinstance(x, str) else None for x in list(item[1:3])]
            queue_items.append([album_url_for(album_id_of(item[0]))] + rest)
    library = data.get("library") if isinstance(data.get("library"), str) else ""
    watched = {}
    raw = data.get("watched_albums")
    for aid, info in raw.items() if isinstance(raw, dict) else ():
        if isinstance(aid, str) and ALBUM_ID_RE.fullmatch(aid):
            watched[aid] = {k: v for k, v in info.items() if k in WATCHED_KEYS
                            and isinstance(v, (int, str)) and not isinstance(v, bool)
                            and len(str(v)) < 500} if isinstance(info, dict) else {}
    return settings, library, watch, queue_items, watched


# ================================================================ updates
UPDATE_INTERVAL = 24 * 3600     # ask at most once a day
GITHUB_API = "https://api.github.com"
REPO_RE = re.compile(r"[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}")


def build_info():
    """What build.py recorded inside a packaged build (the repository it was
    built from). Empty when running from source."""
    base = Path(getattr(sys, "_MEIPASS", "") or APP_DIR)
    try:
        data = json.loads((base / "build_info.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def update_repo():
    """'owner/name' of the GitHub repository releases come from, or ''."""
    repo = str(UPDATE_REPO or build_info().get("repo") or "").strip()
    return repo if REPO_RE.fullmatch(repo) else ""


def version_tuple(text):
    """'v5.4.0' -> (5, 4, 0). Anything after the numbers ('-beta') is ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(text or ""))
    return tuple(int(n) for n in m.group(1).split(".")) if m else ()


def is_newer(candidate, current=None):
    a, b = version_tuple(candidate), version_tuple(current or VERSION)
    n = max(len(a), len(b))
    return bool(a) and a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def releases_url(repo):
    return f"https://github.com/{repo}/releases/latest"


def latest_release(repo, timeout=8):
    """Tag of the newest published release, or None when there is none yet (or
    the repository is private). Raises requests.RequestException when GitHub
    cannot be reached. The request carries nothing about the user."""
    r = requests.get(f"{GITHUB_API}/repos/{repo}/releases/latest", timeout=timeout,
                     proxies=proxy_map(), headers={"Accept": "application/vnd.github+json",
                              "User-Agent": f"erome-suite/{VERSION}"})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    tag = r.json().get("tag_name")
    return tag if isinstance(tag, str) and version_tuple(tag) else None


# ================================================================ crash log
CRASH_LOG = DATA_DIR / "crash.log"
CRASH_LOG_MAX = 200 << 10
_crash_seen = defaultdict(int)
_crash_lock = threading.Lock()
_SECRET_RE = re.compile(
    r"(?i)\b([\w\-]*(?:session|remember|token|clearance|secret|password)[\w\-]*)"
    r"(=)[^;\s'\"]+")


def scrub(text):
    """Mask what should not leave this PC when a log is shared: the home folder
    (it contains the account name) and anything shaped like a cookie or secret."""
    text = str(text)
    home = str(Path.home())
    if len(home) > 3:
        flags = re.I if sys.platform.startswith("win") else 0
        for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            text = re.sub(re.escape(h), "~", text, flags=flags)
    return _SECRET_RE.sub(r"\1\2<hidden>", text)


def record_crash(where, exc_type, exc, tb):
    """Append an unexpected error to crash.log. Returns (summary, first_time).
    The same error repeating (a timer failing on every tick) is written three
    times at most, so one bug cannot fill the disk."""
    frames = traceback.extract_tb(tb)
    sig = (exc_type.__name__, frames[-1].lineno if frames else 0)
    summary = scrub(f"{exc_type.__name__}: {exc}")[:300]
    with _crash_lock:
        _crash_seen[sig] += 1
        n = _crash_seen[sig]
        if n <= 3:
            entry = (f"--- {time.strftime('%Y-%m-%d %H:%M:%S')}  {APP_NAME} {VERSION}  "
                     f"{where}\n"
                     + "".join(traceback.format_exception(exc_type, exc, tb)) + "\n")
            try:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                if CRASH_LOG.exists() and CRASH_LOG.stat().st_size > CRASH_LOG_MAX:
                    old = CRASH_LOG.read_text(encoding="utf-8", errors="replace")
                    CRASH_LOG.write_text(old[-CRASH_LOG_MAX // 2:], encoding="utf-8")
                with open(CRASH_LOG, "a", encoding="utf-8") as f:
                    f.write(scrub(entry))
            except OSError:
                pass
    return summary, n == 1


def install_crash_hooks(notify=None):
    """Send errors nothing else caught to crash.log instead of nowhere (a
    packaged build has no console to print them on). notify(summary) is called,
    from whichever thread failed, the first time each distinct error happens.
    Returns the handler, for tkinter's report_callback_exception."""
    def handle(where, exc_type, exc, tb):
        if exc_type is None or issubclass(exc_type, (SystemExit, KeyboardInterrupt)):
            return
        summary, first = record_crash(where, exc_type, exc, tb)
        if first and notify:
            try:
                notify(summary)
            except Exception:
                pass
    def on_main(t, e, tb):
        handle("main thread", t, e, tb)
        try:    # still print it when there is a console to print on
            sys.__excepthook__(t, e, tb)
        except Exception:
            pass

    def on_thread(a):
        handle(f"thread {getattr(a.thread, 'name', '?')}", a.exc_type, a.exc_value,
               a.exc_traceback)
        try:
            getattr(threading, "__excepthook__", lambda _a: None)(a)
        except Exception:
            pass

    sys.excepthook, threading.excepthook = on_main, on_thread
    return handle


def crash_tail(limit=6000):
    try:
        return CRASH_LOG.read_text(encoding="utf-8", errors="replace")[-limit:].strip()
    except OSError:
        return ""


# settings that are safe and useful in a problem report. Never the cookie, the
# password, the notification address, the queue or the watchlist.
REPORT_KEYS = ("desktop_on_finish", "desktop_on_new", "discreet_notify", "keep_running", "watch_every_hours",
               "watch_auto_download", "media_filter", "min_video_sec", "max_video_sec",
               "path_template", "parallel", "file_delay",
               "album_delay", "speed_limit_mbps", "auto_rename", "watch_clipboard",
               "browser", "theme", "schedule_time", "check_updates")


def diagnostics(cfg, log_tail="", tk_version=""):
    """Everything worth knowing when something goes wrong, as text the user can
    read and paste into a problem report. Private details are masked."""
    import platform
    try:
        from importlib.metadata import version as _pkg_version
        tb_version = _pkg_version("ttkbootstrap")
    except Exception:
        tb_version = "version unknown"
    browser = find_cdp_browser()
    out_dir = str(cfg.get("out_dir") or "")
    try:
        lib = (f"exists, {shutil.disk_usage(out_dir).free / (1 << 30):.1f} GB free"
               if out_dir and Path(out_dir).is_dir() else "folder does not exist yet")
    except OSError as e:
        lib = f"cannot be read ({e})"
    lines = [
        f"{APP_NAME} {VERSION} ({'packaged build' if FROZEN else 'running from source'})",
        f"System: {platform.platform()}",
        f"Python {sys.version.split()[0]}, Tk {tk_version or tk.TkVersion}, "
        + (f"ttkbootstrap {tb_version}" if HAS_TB else "plain look (no ttkbootstrap)"),
        f"Data folder: {DATA_DIR}" + (" (portable mode)" if DATA_DIR == APP_DIR else ""),
        f"Library: {out_dir or '(not set)'}: {lib}",
        f"Login window browser: {Path(browser).name if browser else 'none found'}; "
        f"websocket-client: {'yes' if websocket_available() else 'no'}",
        f"Saved session: {'yes' if cfg.get('saved_cookie') else 'no'}; "
        f"remembered password: {'yes' if cfg.get('login_secret') else 'no'}",
        "Settings: " + ", ".join(f"{k}={cfg[k]!r}" for k in REPORT_KEYS if k in cfg),
        f"Queue: {len(cfg.get('queue') or [])} album(s). "
        f"Watchlist: {len(cfg.get('watchlist') or {})} profile(s), "
        f"{len(cfg.get('watched_albums') or {})} watched album(s). "
        f"Notifications: {len(split_notify_urls(cfg.get('ntfy_url')))} address(es), "
        f"apprise {'installed' if apprise_available() else 'not installed'}; "
        f"tray: {'available' if Tray.available() else 'not available'}.",
        f"Update check: {'release page known' if update_repo() else 'no release page set'}",
        f"Proxy: {'set (' + urlparse(PROXY['url']).scheme + ')' if PROXY['url'] else 'none'}; "
        f"word filters: {'on' if cfg.get('skip_words') or cfg.get('only_words') else 'off'}",
    ]
    crashes = crash_tail()
    lines += ["", "--- Unexpected errors (newest last)", crashes or "none recorded"]
    if log_tail:
        lines += ["", "--- Recent activity", log_tail]
    return scrub("\n".join(lines))


# ================================================================ scraping
BROWSERS = ("firefox", "chrome", "edge", "brave", "librewolf", "chromium", "opera", "vivaldi")


def load_browser_cookies(session, preferred="firefox", log=print):
    """Try the preferred browser's cookie store first, then the others.
    Returns the name of the browser whose cookies were loaded, or None.
    Reports the real reason each browser failed, because 'not found' and
    'could not decrypt' need completely different fixes."""
    try:
        import browser_cookie3
    except ImportError:
        log("browser_cookie3 is not installed, cannot read browser cookies.")
        return None
    order = [preferred] + [b for b in BROWSERS if b != preferred]
    reasons = []
    for name in order:
        getter = getattr(browser_cookie3, name, None)
        if getter is None:
            continue
        try:
            cj = getter(domain_name="erome.com")
            cookies = list(cj)
            if not cookies:
                reasons.append(f"{name}: readable, but no erome.com cookies stored "
                               f"(not logged in there, or logged in privately)")
                continue
            session.cookies.update(cj)
            log(f"Loaded {len(cookies)} Erome cookie(s) from {name}.")
            return name
        except Exception as e:
            msg = str(e) or type(e).__name__
            reasons.append(f"{name}: {msg[:140]}")
    log("Could not load Erome cookies. What each browser said:")
    for r in reasons:
        log(f"   {r}")
    if any("decrypt" in r.lower() or "dpapi" in r.lower() or "v20" in r.lower()
           or "padding" in r.lower() for r in reasons):
        log("   NOTE: recent Chrome/Edge on Windows use app-bound cookie encryption "
            "that browser_cookie3 cannot read. Use Firefox for automatic login, or "
            "paste a Cookie header as a fallback.")
    return None


def make_session(use_browser_cookies=False, cookie_string="", preferred_browser="firefox",
                 log=print):
    s = use_proxy(requests.Session())
    s.headers.update(HEADERS)
    cookie_string = (cookie_string or "").strip()
    if cookie_string:
        n = 0
        for part in cookie_string.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                s.cookies.set(k.strip(), v.strip(), domain=COOKIE_DOMAIN)
                n += 1
        log(f"Using {n} saved cookie(s).")
    elif use_browser_cookies:
        load_browser_cookies(s, preferred_browser, log)
    return s


def check_login(session):
    """Return (logged_in, detail). Cheap: fetch page 1 of the liked listing
    and see whether any albums come back."""
    try:
        r = session.get(f"{BASE}/user/liked", timeout=20)
    except Exception as e:
        return False, f"request failed: {e}"
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    soup = BeautifulSoup(r.text, "html.parser")
    albums = soup.select("a.album-link[href]")
    if albums:
        return True, f"{len(albums)} album(s) visible on page 1"
    if "login" in r.url or soup.select_one("form[action*='login'], input[name='password']"):
        return False, "redirected to the login page"
    return False, "no albums visible (session likely expired, or the list is empty)"


def fetch_listing_albums(session, listing_base, log, stop_event, problems=None):
    """Paginate a profile's album listing via ?page=N. When a page could not
    be read the reason is added to problems (a list).
    Never raises: a network error ends the listing and returns what it has."""
    found, page = [], 1
    seen = set()
    sep = "&" if "?" in listing_base else "?"
    while page <= MAX_LISTING_PAGES and not stop_event.is_set():
        url = f"{listing_base}{sep}page={page}"
        log(f"Fetching page {page}...")
        try:
            r = session.get(url, timeout=30)
        except Exception as e:
            log(f"Request failed on page {page}: {e}")
            if problems is not None:
                problems.append(str(e))
            break
        if r.status_code != 200:
            log(f"HTTP {r.status_code} on {url}, stopping."
                + (f" [{throttle_details(r)}]" if r.status_code in (429, 503) else ""))
            if problems is not None:
                problems.append(f"HTTP {r.status_code}")
            break
        soup = BeautifulSoup(r.text, "html.parser")
        links = [urljoin(BASE, a["href"]) for a in soup.select("a.album-link[href]")]
        links = [album_url_for(album_id_of(u)) for u in links if ALBUM_RE.match(u)]
        new = [u for u in links if u not in seen]
        if not new:
            if page == 1:
                log("No albums found: wrong username, empty profile, "
                    "or the site layout changed.")
            break
        seen.update(new)
        found.extend(new)
        log(f"  +{len(new)} albums (total {len(found)})")
        page += 1
        # interruptible politeness delay
        if stop_event.wait(PAGE_DELAY):
            break
    return found


class ListingError(Exception):
    """A listing page could not be read."""


def read_listing_page(session, listing_base, page):
    """(album ids on one listing page, highest page number it links to).
    Raises ListingError when the page does not load or is another page (a
    visitor who is not logged in gets sent elsewhere)."""
    url = f"{listing_base}{'&' if '?' in listing_base else '?'}page={page}"
    try:
        r = session.get(url, timeout=30)
    except Exception as e:
        raise ListingError(f"Request failed on page {page}: {e}") from e
    if r.status_code != 200:
        raise ListingError(f"HTTP {r.status_code} on {url}, stopping."
                           + (f" [{throttle_details(r)}]" if r.status_code in (429, 503) else ""))
    if r.history and (urlparse(r.url).path.rstrip("/")
                      != urlparse(r.history[0].url).path.rstrip("/")):
        raise ListingError("Erome sent us to another page. You are probably not logged in. "
                           "See Settings > Login.")
    soup = BeautifulSoup(r.text, "html.parser")
    ids = [album_id_of(urljoin(BASE, a["href"])) for a in soup.select("a.album-link[href]")]
    last = page
    for a in soup.select(".pagination a[href*='page=']"):
        m = re.search(r"[?&]page=(\d+)", a["href"])
        if m:
            last = max(last, int(m.group(1)))
    return list(dict.fromkeys(i for i in ids if i)), last


def read_liked(root):
    """The liked list as last read: {ids, total, per, full_at}, or {}."""
    data = load_info(Path(root) / LIKED_NAME)
    try:
        if not isinstance(data.get("ids"), list):
            return {}
        return {"ids": [i for i in data["ids"] if isinstance(i, str) and i],
                "total": int(data["total"]), "per": int(data["per"]),
                "full_at": float(data["full_at"])}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}


def fetch_liked_albums(session, root, log, stop_event, full=False, problems=None):
    """Album links on the liked list. The list is remembered in the library
    folder (root, or None for no memory), so usually only its first and last
    page are read: together they tell how long the list is now, and the fetch
    is finished as soon as the new albums seen account for the growth. That
    holds whichever end Erome adds new likes to. When the numbers do not add
    up (albums unliked, or added in the middle), on `full`, and once in
    LIKED_FULL_DAYS, the whole list is read. Albums remembered from earlier
    are returned as well: some may still be waiting to be downloaded.
    Never raises: an error ends the fetch and returns what it has."""
    base = f"{BASE}/user/liked"
    old = read_liked(root) if root else {}
    known = set(old.get("ids") or ())
    pages, last = {}, 1      # page number -> its album ids
    has_links = False        # the pages link to each other, so the last one is known

    def read(n):
        nonlocal last, has_links
        if n in pages:
            return pages[n]
        if pages and stop_event.wait(PAGE_DELAY):
            raise ListingError("Stopped.")
        log(f"Fetching page {n}...")
        pages[n], linked = read_listing_page(session, base, n)
        has_links = has_links or linked > n
        last = max(last, linked)
        return pages[n]

    def seen():
        return list(dict.fromkeys(i for n in sorted(pages) for i in pages[n]))

    def per():
        return max([old.get("per") or 0, *(len(ids) for ids in pages.values())])

    def total():
        """How long the list is, going by the last page."""
        return (last - 1) * per() + len(pages[last])

    def fresh():
        return [i for i in seen() if i not in known]

    def links(ids):
        return [album_url_for(i) for i in dict.fromkeys(ids)]

    def save(ids, full_at):
        if not root:
            return
        try:
            write_json_atomic(Path(root) / LIKED_NAME, {
                "ids": ids, "total": total(), "per": per(), "full_at": full_at})
        except OSError:
            pass      # not remembered: the next fetch reads the whole list

    try:
        if stop_event.is_set():
            return []
        if not read(1):
            log("No albums on page 1. You are probably not logged in. See Settings > Login.")
            return []
        quick = bool(known) and not full and 0 <= time.time() - old["full_at"] \
            < LIKED_FULL_DAYS * 86400
        if quick:
            while last not in pages:       # a last page may itself link further on
                read(last)
            settled = lambda: total() - old["total"] == len(fresh())   # noqa: E731
            # follow the new albums inward from whichever end has them
            for start, step in ((1, 1), (last, -1)):
                n = start
                while not settled() and 1 <= n <= last and any(
                        i not in known for i in read(n)):
                    n += step
            if settled():
                new = fresh()
                log(f"  {len(new)} new since last time (read {len(pages)} of {last} pages)")
                ids = new + old["ids"]
                save(ids, old["full_at"])
                return links(ids)
            log("  The list changed in other ways too, reading all of it.")
        for n in range(1, MAX_LISTING_PAGES + 1):
            if n not in pages:
                before = set(seen())
                if not set(read(n)) - before and n >= last:
                    del pages[n]       # past the end
                    break
            if has_links and n >= last:
                break
        last = max(pages)
        ids = seen()
        log(f"  {len(ids)} albums on {last} page(s)")
        save(ids, time.time())
        return links(ids)
    except ListingError as e:
        log(str(e))
        if problems is not None and not stop_event.is_set():
            problems.append(str(e))
        return links(fresh() + (old.get("ids") or [])) if seen() else []


# album id -> the picture Erome shows for it. parse_album fills it, the worker
# writes it into info.json as cover_url, and the Library grid uses it for
# albums that have no picture of their own on disk.
ALBUM_COVERS = {}


def find_cover(soup, album_url):
    """The album's preview picture: its share image, else the first video's
    poster frame, else nothing. Only http(s) addresses on Erome are kept."""
    cands = []
    meta = soup.select_one('meta[property="og:image"], meta[name="twitter:image"]')
    if meta and meta.get("content"):
        cands.append(meta["content"])
    vid = soup.select_one("video[poster]")
    if vid:
        cands.append(vid.get("poster"))
    for c in cands:
        url = urljoin(album_url, c or "")
        host = (urlparse(url).hostname or "").lower()
        if url.startswith(("https://", "http://")) and (host == "erome.com"
                                                        or host.endswith(".erome.com")):
            return url
    return None


def parse_album(session, album_url, log):
    m = ALBUM_RE.match(album_url)
    album_id = m.group(1) if m else "unknown"
    r = session.get(album_url, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")

    h1 = soup.select_one("h1.album-title-page") or soup.select_one("h1")
    title = (h1.get_text(strip=True) if h1 else "") or album_id

    cover = find_cover(soup, album_url)
    if cover:
        ALBUM_COVERS[album_id] = cover
    up = soup.select_one("a#user_name")
    uploader = up.get_text(strip=True) if up else None
    uploader_url = urljoin(BASE, up.get("href")) if up and up.get("href") else None

    items, seen = [], set()  # list of (candidate_urls[], duration_or_None)

    def add(u, dur=None):
        """u is a single URL or a best-first list of candidate URLs for one item."""
        cands = [u] if isinstance(u, str) else list(u)
        cands = [urljoin(album_url, c) for c in cands if c]
        cands = [c for c in cands if "/thumbs/" not in c]
        if not cands or cands[0] in seen:
            return
        seen.add(cands[0])
        items.append((cands, dur))

    groups = soup.select(".media-group")
    containers = groups if groups else [soup]
    for g in containers:
        sources = g.select("video source[src]")
        if sources:
            def res_of(tag):
                try:
                    return int(tag.get("res") or 0)
                except (TypeError, ValueError):
                    return 0
            dur_el = g.select_one("span.duration, .duration")
            dur = parse_hms(dur_el.get_text()) if dur_el else None
            # best rendition first, then the rest as fallbacks: Erome's HTML
            # sometimes advertises a _720p that the CDN never generated, while
            # a lower/base rendition of the same clip does exist.
            ordered = [s.get("src") for s in sorted(sources, key=res_of, reverse=True)]
            add(ordered, dur)
            if groups:
                continue
        for img in g.select("img.img-front, img.img-back"):
            add(img.get("data-src") or img.get("src"))

    return title, album_id, uploader, uploader_url, items


# ================================================================ downloading
class DeadFile(Exception):
    """A file the server permanently doesn't have (S3 NoSuchKey / 410 Gone).
    Distinct from a transient failure: never worth retrying or requeuing."""


class Throttled(Exception):
    """The server asked us to slow down (HTTP 429 / 503)."""

    def __init__(self, wait, detail=""):
        super().__init__(f"server asked us to slow down ({wait}s)")
        self.wait = wait
        self.detail = detail


THROTTLE_HEADER_RE = re.compile(
    r"^(retry-after|x-?ratelimit-.*|ratelimit.*|server|cf-ray|cf-mitigated|date)$", re.I)


def throttle_details(resp):
    """What the server said along with a 429 or 503: how long to wait, any
    rate-limit numbers, and who sent it (Cloudflare or Erome's own server).
    Goes into the log line so it can be copied and looked at later."""
    headers = getattr(resp, "headers", None)
    if not headers:
        return ""
    keep = [f"{k.lower()}: {v}" for k, v in headers.items() if THROTTLE_HEADER_RE.match(k)]
    if not headers.get("retry-after"):
        keep.insert(0, "no retry-after")
    return f"HTTP {resp.status_code}; " + "; ".join(keep)


class DiskFull(Exception):
    """Not enough free space to finish this file. Stops the whole run."""


class RestartDownload(Exception):
    """The partial file on disk can't be resumed; start that file over."""


class Ctl:
    """Stop and pause switches shared by every thread in a run."""

    def __init__(self):
        self.stop = threading.Event()
        self.running = threading.Event()
        self.running.set()

    @property
    def paused(self):
        return not self.running.is_set()

    def check(self):
        """Block while paused. Raise InterruptedError once stopped."""
        while not self.running.is_set():
            if self.stop.is_set():
                raise InterruptedError
            time.sleep(0.15)
        if self.stop.is_set():
            raise InterruptedError

    def sleep(self, seconds):
        """A sleep that wakes immediately on stop and holds while paused."""
        end = time.monotonic() + max(0.0, seconds)
        while True:
            self.check()
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.2, left))


class RateLimiter:
    """Shared across download threads: caps the COMBINED rate, not per file."""

    def __init__(self, bytes_per_sec=0):
        self.rate = max(0, int(bytes_per_sec or 0))
        self.lock = threading.Lock()
        self.next_free = time.monotonic()

    def consume(self, n):
        if not self.rate:
            return
        with self.lock:
            now = time.monotonic()
            self.next_free = max(self.next_free, now) + n / self.rate
            wait = self.next_free - now
        if wait > 0:
            time.sleep(min(wait, 5.0))


_CONTENT_RANGE_RE = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+|\*)")


def part_path(dest, url):
    """Where a file's partial download lives. Tagged with the source URL's key
    so that a half-finished 720p can never be 'resumed' with bytes from the
    480p fallback, which would produce a corrupt file."""
    tag = format(zlib.crc32(media_url_key(url).encode("utf-8")) & 0xFFFFFFFF, "08x")
    return dest.with_name(f"{dest.name}.{tag}.part")


def clean_parts(dest):
    """Remove leftover partials for a file that has now fully arrived."""
    pattern = glob.escape(str(dest)) + ".*.part"
    for p in glob.glob(pattern):
        try:
            os.unlink(p)
        except OSError:
            pass


def download_file(session, url, dest, ctl, progress_cb=None, limiter=None):
    """Fetch one URL to dest, resuming a previous partial download if there is
    one. The partial is kept on stop or failure so the next attempt continues
    from where this one ended."""
    tmp = part_path(dest, url)
    try:
        have = tmp.stat().st_size
    except OSError:
        have = 0

    # Erome's video host (vNN.erome.com) 404s a request with no Range header:
    # a media player always sends one, so we mimic it. bytes=0- means "whole
    # file"; bytes=N- continues a partial.
    headers = {"Range": f"bytes={have}-"}
    with session.get(url, stream=True, timeout=60, headers=headers) as r:
        # Erome's object store returns 404 with an XML <Code>NoSuchKey</Code>
        # body when the file was lost/never-transcoded: permanent, not transient.
        if r.status_code == 404:
            ct = r.headers.get("content-type", "")
            if "xml" in ct:
                snippet = r.text[:400]
                if "NoSuchKey" in snippet or "<Error>" in snippet:
                    raise DeadFile("server no longer has this file (NoSuchKey)")
        if r.status_code == 416 and have:
            # our partial is at or past the real end: it can't be trusted
            tmp.unlink(missing_ok=True)
            raise RestartDownload("partial file did not match the server copy")
        if r.status_code in (429, 503):
            ra = (r.headers.get("retry-after") or "").strip()
            wait = int(ra) if ra.isdigit() else 30
            raise Throttled(min(max(wait, 5), 300), throttle_details(r))
        r.raise_for_status()

        # size: prefer Content-Range total (206), fall back to Content-Length
        total, start = 0, 0
        m = _CONTENT_RANGE_RE.search(r.headers.get("content-range") or "")
        if r.status_code == 206 and m:
            start = int(m.group(1))
            if m.group(3) != "*":
                total = int(m.group(3))
        if have and (r.status_code != 206 or start != have):
            have = 0  # server ignored our offset: it is sending the whole file
        if not total:
            total = int(r.headers.get("content-length") or 0) + have

        if total:
            try:
                free = shutil.disk_usage(dest.parent).free
            except OSError:
                free = None
            if free is not None and (total - have) + DISK_RESERVE > free:
                raise DiskFull(f"{fmt_bytes(total - have)} needed, "
                               f"{fmt_bytes(free)} free")

        done = have
        last_report = 0.0
        chunk_size = (1 << 16) if (limiter and limiter.rate) else (1 << 18)
        with open(tmp, "ab" if have else "wb") as f:
            for chunk in r.iter_content(chunk_size=chunk_size):
                ctl.check()   # raises InterruptedError on stop; partial is kept
                if not chunk:
                    continue
                f.write(chunk)
                done += len(chunk)
                if limiter:
                    limiter.consume(len(chunk))
                now = time.monotonic()
                if progress_cb and (now - last_report > 0.25):
                    last_report = now
                    progress_cb(done, total)
        if progress_cb:
            progress_cb(done, total or done)
        if total and done < total:
            raise IOError(f"truncated ({done}/{total} bytes)")
        if total and done > total:
            # resumed onto a partial that was longer than it should be
            tmp.unlink(missing_ok=True)
            raise RestartDownload("partial file was larger than the server copy")
    tmp.replace(dest)
    clean_parts(dest)
    return done - have   # bytes actually transferred this call


def _status_code(err):
    resp = getattr(err, "response", None)
    return getattr(resp, "status_code", None)


def _basename(url):
    return os.path.basename(urlparse(url).path)


def download_candidates(session, candidates, dest, ctl, progress_cb, log,
                        limiter=None, on_throttle=None):
    """Try each candidate URL best-first. A 'not there' response (404/410, and
    403 which Erome returns for renditions that don't exist) moves to the next
    candidate immediately. Transient errors (timeout, 5xx, connection) retry
    the SAME candidate with backoff, resuming the partial file. A 'slow down'
    response waits and retries without using up an attempt.
    Returns (url that succeeded, bytes transferred)."""
    cands = candidates if isinstance(candidates, list) else [candidates]
    last_err = None
    passing = None       # an error that says nothing about whether the file exists
    for ci, url in enumerate(cands):
        is_last_candidate = ci == len(cands) - 1
        attempt = 0
        throttles = 0
        restarts = 0
        backoff_due = False
        while attempt <= len(RETRY_DELAYS):
            if backoff_due:
                backoff_due = False
                wait = RETRY_DELAYS[attempt - 1]
                log(f"  retrying in {wait}s "
                    f"(attempt {attempt + 1}/{len(RETRY_DELAYS) + 1})...")
                ctl.sleep(wait)
            try:
                moved = download_file(session, url, dest, ctl, progress_cb, limiter)
                if ci > 0:
                    log(f"  used fallback rendition: {_basename(url)}")
                return url, moved
            except (InterruptedError, DiskFull):
                raise
            except DeadFile as e:
                last_err = e
                if not is_last_candidate:
                    log(f"  {_basename(url)} gone from server, "
                        f"trying a lower rendition")
                break  # deterministic; next candidate
            except Throttled as e:
                last_err = e
                throttles += 1
                if on_throttle:
                    on_throttle()
                if throttles > MAX_THROTTLE_WAITS:
                    raise
                log(f"  server asked us to slow down, waiting {e.wait}s..."
                    + (f" [{e.detail}]" if e.detail else ""), "warn")
                ctl.sleep(e.wait)
                continue  # does not count as an attempt
            except RestartDownload as e:
                last_err = e
                restarts += 1
                if restarts > 1:
                    attempt += 1
                    backoff_due = True
                continue  # partial was discarded; go again from byte 0
            except Exception as e:
                last_err = e
                code = _status_code(e)
                # deterministic "not here": don't retry this URL, try next rendition
                if code in (403, 404, 410):
                    if not is_last_candidate:
                        log(f"  {code} on {_basename(url)}, trying a lower rendition")
                    break
                log(f"  attempt {attempt + 1} failed: {e}", "warn")
                attempt += 1
                backoff_due = True
                passing = e
    # A missing fallback does not make the file dead when the better rendition
    # only failed to answer: it may well be there next time.
    if passing is not None and isinstance(last_err, DeadFile):
        raise passing
    raise last_err


# ================================================================ renaming
FOLDER_ID_RE = re.compile(r"^(.*)_([A-Za-z0-9]{6,16})$")


def folder_title(folder):
    """Title from info.json if available, else folder name minus trailing _id."""
    data = load_info(folder / "info.json")
    if data.get("title"):
        return sanitize(str(data["title"])), data
    m = FOLDER_ID_RE.match(folder.name)
    # no usable title, but info.json may still know the page order
    return sanitize(m.group(1) if m else folder.name), (data or None)


def ordered_videos(folder, info_data):
    """Video files in original page order (via info.json) when known,
    unknown files appended alphabetically."""
    on_disk = sorted(p for p in folder.iterdir()
                     if p.is_file() and p.suffix.lower() in VIDEO_EXT
                     and not p.name.startswith(TEMP_PREFIX))
    if not info_data:
        return on_disk
    disk_set = set(on_disk)
    order, used = [], set()
    for entry in info_data.get("files", []):
        name = entry.get("name") if isinstance(entry, dict) else entry
        if not name:
            continue
        p = folder / name
        if p in disk_set and p not in used:
            used.add(p)
            order.append(p)
    return order + [p for p in on_disk if p not in used]


def plan_folder(folder):
    """Return list of (src Path, final name) for one album folder:
    Title.mp4 for a single video, Title_01.mp4, _02... for several."""
    title, info_data = folder_title(folder)
    vids = ordered_videos(folder, info_data)
    if not vids:
        return []
    if len(vids) == 1:
        targets = [f"{title}{vids[0].suffix.lower()}"]
    else:
        width = max(2, len(str(len(vids))))
        targets = [f"{title}_{str(i).zfill(width)}{v.suffix.lower()}"
                   for i, v in enumerate(vids, 1)]
    return [(src, tgt) for src, tgt in zip(vids, targets) if src.name != tgt]


def scan_renames(root, stop=None):
    """Walk the tree; any directory containing video files is an album folder.

    Returns (plans, orphans, loose): the planned renames, leftover scratch
    files from a run that died partway, and how many videos sit directly in
    the library root. Those loose videos are never renamed: in a flat layout
    they belong to many different albums, and naming them all after the
    library folder would destroy the only clue to which is which."""
    root = Path(root)
    plans, orphans, loose = [], [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        if stop is not None and stop.is_set():
            break
        d = Path(dirpath)
        if d.name in ("_info", DUP_DIR):
            dirnames[:] = []
            continue
        orphans.extend(d / f for f in filenames
                       if f.startswith(TEMP_PREFIX) and f.endswith(TEMP_SUFFIX))
        videos = sum(1 for f in filenames
                     if os.path.splitext(f)[1].lower() in VIDEO_EXT
                     and not f.startswith(TEMP_PREFIX))
        if not videos:
            continue
        if d == root:
            loose = videos
            continue
        try:
            plans.extend(plan_folder(d))
        except OSError:
            pass
    return plans, orphans, loose


def update_info_names(folder, mapping, stamp, log):
    """Rewrite files[].name in an album's info.json to the new on-disk names.

    source_name is left alone: it is the CDN original and the downloader's
    link back to its archive key. Written atomically so a crash mid-write
    can't leave a truncated info.json, which would lose the album's order."""
    info = folder / "info.json"
    if not info.exists() or not mapping:
        return
    try:
        data = json.loads(info.read_text(encoding="utf-8"))
    except Exception as e:
        log(f"  info.json unreadable in {folder.name}, not updated: {e}", "warn")
        return
    files = data.get("files")
    if not isinstance(files, list):
        return
    changed = 0
    for i, entry in enumerate(files):
        if isinstance(entry, dict):
            if entry.get("name") in mapping:
                entry["name"] = mapping[entry["name"]]
                changed += 1
        elif isinstance(entry, str) and entry in mapping:
            files[i] = mapping[entry]
            changed += 1
    if not changed:
        return
    history = data.get("rename_history")
    if not isinstance(history, list):
        history = []
    history.append({"at": stamp, "map": mapping})
    data["rename_history"] = history[-10:]   # keep it from growing forever
    try:
        write_json_atomic(info, data)
    except OSError as e:
        log(f"  could not update info.json in {folder.name}: {e}", "warn")


def write_rename_log(log_path, rows, stranded, stamp, log):
    new_file = not log_path.exists()
    try:
        with open(log_path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new_file:
                w.writerow(["folder", "old_name", "new_name", "renamed_at"])
            for folder, old, new in rows:
                w.writerow([folder, old, new, stamp])
            for folder, tmp_name, old in stranded:
                w.writerow([folder, old, f"STRANDED:{tmp_name}", stamp])
    except OSError as e:
        log(f"WARNING: could not write {log_path.name}: {e}", "warn")


def apply_renames(plans, root, log, log_name=RENAME_LOG, touch_info=True,
                  stamp=None, verbose=True, stop=None):
    """Rename one folder at a time, each finished with its info.json and log
    rows before the next begins, so an interruption costs at most one
    folder's log. Returns (done_rows, skipped)."""
    stamp = stamp or now_stamp(ms=True)
    folders = {}
    for src, tgt in plans:
        folders.setdefault(src.parent, []).append((src, tgt))
    rows, skipped = [], 0
    for plan in folders.values():
        if stop is not None and stop.is_set():
            log("Stopped. The folders not reached yet are unchanged.", "warn")
            break
        done, sk = _rename_folder(plan, root, log, log_name, touch_info, stamp, verbose)
        rows += done
        skipped += sk
    return rows, skipped


def _rename_folder(plans, root, log, log_name, touch_info, stamp, verbose):
    """Two-phase rename so in-set collisions (a source already holding a
    target name) can't clobber anything."""
    root = Path(root)
    done, skipped, stranded = [], 0, []

    # Path hashing is case-insensitive on Windows, so this set matches a target
    # that differs from a planned source only by case, which is what we want.
    sources = {s for s, _ in plans}

    # Phase 1: everything that changes moves to a unique scratch name
    temped = []
    for src, tgt in plans:
        final = src.parent / tgt
        if final.exists() and final not in sources:
            log(f"SKIP (target exists): {src.name} -> {tgt}", "warn")
            skipped += 1
            continue
        # the scratch name carries the real one, in case we never get to phase 2
        short = f"{TEMP_PREFIX}{stamp}_{len(temped)}"
        tmp = src.parent / f"{short}_{src.name}{TEMP_SUFFIX}"
        try:
            try:
                src.rename(tmp)
            except OSError:      # too long a name or path, perhaps
                tmp = src.parent / f"{short}{TEMP_SUFFIX}"
                src.rename(tmp)
            temped.append((tmp, final, src.name))
        except OSError as e:
            log(f"SKIP (locked?): {src.name}: {e}", "warn")
            skipped += 1

    # Phase 2: scratch -> final. Nothing in here is allowed to raise: an escape
    # would strand scratch files AND skip the CSV write, leaving no paper trail.
    for tmp, final, old_name in temped:
        try:
            if final.exists():   # its old holder stayed put; only Windows would refuse
                raise FileExistsError(f"{final.name} exists")
            tmp.rename(final)
        except OSError as e:
            skipped += 1
            try:
                tmp.rename(tmp.parent / old_name)
                log(f"FAILED, rolled back: {old_name}: {e}", "warn")
            except OSError as e2:
                stranded.append((str(tmp.parent), tmp.name, old_name))
                log(f"STRANDED: {tmp.name} should be {old_name} "
                    f"(rename failed: {e}; rollback failed: {e2})", "error")
            continue
        try:
            folder = str(final.parent.relative_to(root))
        except ValueError:
            folder = str(final.parent)
        done.append((folder, old_name, final.name, final.parent))
        if verbose:
            log(f"{old_name} -> {final.name}", "dim")

    # info.json: record the new names, so the downloader's "already on disk"
    # check still recognizes these files and never fetches them again.
    if touch_info:
        by_folder = {}
        for _folder, old, new, parent in done:
            by_folder.setdefault(parent, {})[old] = new
        for parent, mapping in by_folder.items():
            update_info_names(parent, mapping, stamp, log)

    rows = [(f, o, n) for f, o, n, _p in done]
    if rows or stranded:
        write_rename_log(root / log_name, rows, stranded, stamp, log)
    if stranded:
        log(f"{len(stranded)} file(s) left as {TEMP_SUFFIX} scratch files. "
            f"See {log_name} for their original names.", "error")
    return rows, skipped


def read_rename_log(root):
    """Rows from rename_log.csv. STRANDED rows are excluded: they record
    wreckage, not a completed rename."""
    path = Path(root) / RENAME_LOG
    if not path.exists():
        return []
    rows = []
    try:
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                new = (r.get("new_name") or "").strip()
                old = (r.get("old_name") or "").strip()
                if not new or not old or new.startswith("STRANDED:"):
                    continue
                rows.append({
                    "folder": (r.get("folder") or ".").strip() or ".",
                    "old_name": old,
                    "new_name": new,
                    "renamed_at": (r.get("renamed_at") or "").strip(),
                })
    except (OSError, csv.Error):
        return []
    return rows


def rename_batches(rows):
    """Group by run timestamp, newest first. The stamp format sorts lexically."""
    groups = {}
    for r in rows:
        groups.setdefault(r["renamed_at"], []).append(r)
    return sorted(groups.items(), key=lambda kv: kv[0], reverse=True)


def plan_undo(root, rows):
    """(src, target_name) pairs that put a batch back to its original names.
    Only reverses rows whose renamed file is actually on disk: a file the
    user has since moved or deleted is reported, not guessed at."""
    root = Path(root)
    plan, missing = [], []
    for r in rows:
        if r["new_name"] == r["old_name"]:
            continue
        src = root / r["folder"] / r["new_name"]
        if not src.exists():
            missing.append(r)
            continue
        plan.append((src, r["old_name"]))
    return plan, missing


def drop_log_rows(root, undone_keys):
    """Rewrite rename_log.csv without the rows we just reversed, so the log
    always describes the CURRENT disk state rather than a growing history."""
    path = Path(root) / RENAME_LOG
    if not path.exists() or not undone_keys:
        return
    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            kept = [row for row in reader
                    if len(row) < 4 or tuple(row[:4]) not in undone_keys]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header or ["folder", "old_name", "new_name", "renamed_at"])
            w.writerows(kept)
    except (OSError, csv.Error):
        pass


def undo_batch(root, rows, log, verbose=True, stop=None):
    """Reverse one batch and trim the rows that actually got reversed.

    Rows whose renamed file has since been deleted can never be reversed. If
    their album folder is still there they are retired to undo_log.csv, so a
    dead row can't sit at the top of the log blocking older batches. If the
    whole folder is absent (wrong library, drive not mounted) they are kept."""
    root = Path(root)
    plan, missing = plan_undo(root, rows)
    done, skipped = [], 0
    if plan:
        done, skipped = apply_renames(plan, root, log, log_name=UNDO_LOG,
                                      touch_info=True, verbose=verbose, stop=stop)
    # done rows are (folder, current_name, restored_name); match them back to
    # the log rows so a partially-applied batch only trims what it reversed.
    reversed_pairs = set(done)
    keys = {(r["folder"], r["old_name"], r["new_name"], r["renamed_at"])
            for r in rows
            if (r["folder"], r["new_name"], r["old_name"]) in reversed_pairs}
    stale = [r for r in missing if (root / r["folder"]).is_dir()]
    if stale:
        write_rename_log(root / UNDO_LOG,
                         [(r["folder"], r["new_name"], f"GONE:{r['old_name']}") for r in stale],
                         [], now_stamp(ms=True), log)
        keys |= {(r["folder"], r["old_name"], r["new_name"], r["renamed_at"]) for r in stale}
        log(f"  retired {len(stale)} log row(s) whose file no longer exists", "dim")
    drop_log_rows(root, keys)
    return len(done), skipped


# ================================================================ library
def scan_library(root, stop=None):
    """One record per downloaded album, built from the info.json files.
    This is what the Library tab shows and what Repair works from."""
    root = Path(root)
    dead_keys = {media_url_key(u) for u in read_lines(root / DEAD_NAME)}
    completed = set(read_lines(root / COMPLETED_NAME))
    gone = read_gone(root)
    albums = []
    for info_path in iter_info_files(root):
        if stop is not None and stop.is_set():
            break
        data = load_info(info_path)
        aid = data.get("album_id")
        if not aid:
            continue
        base = info_base(root, info_path)
        files = [e for e in (data.get("files") or []) if isinstance(e, dict)]
        present = dead = dup = size = 0
        missing = []
        for e in files:
            name = e.get("name")
            src = e.get("source_name") or name
            if not name:
                continue
            try:
                st = (base / name).stat()
                if st.st_size > 0:
                    present += 1
                    size += st.st_size
                    continue
            except OSError:
                pass
            if e.get("duplicate_of"):
                dup += 1
            elif f"{aid}/{src}" in dead_keys:
                dead += 1
            else:
                missing.append(src)
        albums.append({
            "id": aid,
            "title": str(data.get("title") or aid),
            "uploader": str(data.get("uploader") or ""),
            "url": data.get("source_url") or album_url_for(aid),
            "folder": base,
            "total": len(files),
            "present": present,
            "missing": missing,
            "dead": dead,
            "dup": dup,
            "size": size,
            "date": str(data.get("downloaded_at") or "")[:10],
            "when": str(data.get("downloaded_at") or ""),
            "gone": gone.get(aid, ""),
            "root": root,
            "completed": aid in completed,
            "cover_url": data.get("cover_url") if isinstance(data.get("cover_url"), str) else "",
            "names": [e.get("name") for e in files if e.get("name")],
        })
    return albums


# ================================================================ thumbnails
THUMB_DIR_NAME = "thumbnails"
THUMB_SIZE = (220, 165)       # 4:3 tiles
THUMB_MAX_FILES = 6000        # the cache trims itself back below this


def thumb_dir():
    return LOCAL_DIR / THUMB_DIR_NAME


def ffmpeg_path():
    """ffmpeg, if this PC has it. Only used to take a frame from video-only
    albums; everything works without it."""
    return shutil.which("ffmpeg")


SAVED_COVERS_DIR = "covers"   # inside thumbnails: kept for good, never trimmed
SAVED_COVER_WIDTH = 480


def saved_cover_path(album_id):
    """Where a copy of the album's Erome cover is kept, so it outlives the
    album if Erome deletes it."""
    safe = re.sub(r"[^A-Za-z0-9]", "", str(album_id))[:40] or "unknown"
    return thumb_dir() / SAVED_COVERS_DIR / f"{safe}.jpg"


def save_cover(album_id, img):
    """Keep a copy of a cover picture (a PIL image). Never raises."""
    try:
        from PIL import Image
        out = saved_cover_path(album_id)
        out.parent.mkdir(parents=True, exist_ok=True)
        copy = img.convert("RGB")
        copy.thumbnail((SAVED_COVER_WIDTH, SAVED_COVER_WIDTH), Image.LANCZOS)
        tmp = out.with_suffix(".part")
        copy.save(tmp, "JPEG", quality=85)
        os.replace(tmp, out)
        return out
    except Exception:
        return None


def fetch_cover_image(url, session, timeout=20):
    """The picture at a cover address, as a PIL image, or None."""
    from PIL import Image
    from io import BytesIO
    try:
        # Erome's file servers answer plain requests with 404; downloads
        # always ask for a byte range, so the cover request does too
        r = session.get(url, timeout=timeout, stream=True, headers={"Range": "bytes=0-"})
        r.raise_for_status()
        data = r.raw.read(8 << 20, decode_content=True)   # a cover is never this big
        img = Image.open(BytesIO(data))
        img.load()
        return img
    except Exception:
        return None


def keep_album_cover(album_id, url, session):
    """At download time: save the album's cover unless a copy is already kept."""
    if not url or saved_cover_path(album_id).is_file():
        return None
    img = fetch_cover_image(url, session)
    return save_cover(album_id, img) if img is not None else None


def cover_source(album):
    """Where this album's tile picture comes from, without fetching anything:
    ('image', path) for a picture on disk or a kept copy of its Erome cover,
    ('video', path) for a video a frame can be taken from, ('url', address)
    for the cover Erome showed, or None."""
    folder = Path(album["folder"])
    images, videos = [], []
    for name in album.get("names") or []:
        ext = Path(name).suffix.lower()
        (images if ext in IMAGE_EXT else videos if ext in VIDEO_EXT else []).append(
            folder / name)
    for path in images:
        if path.is_file():
            return "image", path
    if videos and ffmpeg_path():
        for path in videos:
            if path.is_file():
                return "video", path
    kept = saved_cover_path(album["id"])
    if kept.is_file():
        return "image", kept
    if album.get("cover_url"):
        return "url", album["cover_url"]
    return None


def thumb_key(album, source):
    """Cache file name: changes whenever the picture it was made from changes."""
    kind, where = source
    if kind == "url":
        stamp = where
    else:
        try:
            st = Path(where).stat()
            stamp = f"{where}|{st.st_size}|{st.st_mtime_ns}"
        except OSError:
            stamp = str(where)
    digest = hashlib.sha1(stamp.encode("utf-8", "replace")).hexdigest()[:16]
    safe_id = re.sub(r"[^A-Za-z0-9]", "", album["id"])[:20]
    return f"{safe_id}_{digest}.jpg"


COVER_CACHE_NAME = "covers.json"   # album id -> cover address looked up, "" = none
COVER_LOOKUP_GAP = 1.0             # seconds between album page loads for covers
_cover_lock = threading.Lock()
_cover_cache = None
_cover_last = [0.0]


def _cover_cache_path():
    return thumb_dir() / COVER_CACHE_NAME


def looked_up_cover(album_id):
    """The cover address found earlier on the album's page: a string ("" when
    the page had none or is gone), or None when it was never looked up."""
    global _cover_cache
    with _cover_lock:
        if _cover_cache is None:
            try:
                data = json.loads(_cover_cache_path().read_text(encoding="utf-8"))
                _cover_cache = {k: v for k, v in data.items()
                                if isinstance(k, str) and isinstance(v, str)}
            except (OSError, ValueError, AttributeError):
                _cover_cache = {}
        return _cover_cache.get(album_id)


def remember_cover(album_id, url):
    looked_up_cover(album_id)          # loads the cache
    with _cover_lock:
        _cover_cache[album_id] = url
        try:
            _cover_cache_path().parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(_cover_cache_path(), _cover_cache)
        except OSError:
            pass


def look_up_cover(album, session, timeout=20):
    """For albums downloaded before the app kept Erome's cover address (5.4.0
    and older), with only videos on disk and no ffmpeg: load the album page
    once and keep the cover it shows. A missing page is remembered so it is
    not asked again; a network problem is tried again next time."""
    aid = album["id"]
    known = looked_up_cover(aid)
    if known is not None:
        return known or None
    with _cover_lock:                  # one page at a time, spaced out
        wait = _cover_last[0] + COVER_LOOKUP_GAP - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _cover_last[0] = time.monotonic()
    url = album.get("url") or album_url_for(aid)
    try:
        r = session.get(url, timeout=timeout)
    except Exception:
        return None
    if r.status_code in (404, 410):
        remember_cover(aid, "")
        if album.get("root"):
            update_gone(album["root"], gone=[aid])
        return None
    if r.status_code != 200:
        return None
    cover = find_cover(BeautifulSoup(r.text, "html.parser"), url) or ""
    remember_cover(aid, cover)
    return cover or None


def make_thumbnail(album, session=None, timeout=20):
    """Path of a cached JPEG thumbnail for this album, or None when there is
    no picture to make one from. Runs on a background thread."""
    source = cover_source(album)
    if not source and album.get("names"):
        known = looked_up_cover(album["id"])
        if known:
            source = ("url", known)
        elif known is None:
            session = session or bare_session()
            found = look_up_cover(album, session, timeout)
            if found:
                source = ("url", found)
    if not source:
        return None
    out = thumb_dir() / thumb_key(album, source)
    if out.is_file():
        return out
    from PIL import Image, ImageOps
    kind, where = source
    tmp = out.with_suffix(".part")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if kind == "image":
            img = Image.open(where)
            img.seek(0)            # first frame of a GIF
        elif kind == "video":
            frame = out.with_suffix(".frame.jpg")
            cmd = [ffmpeg_path(), "-v", "error", "-y", "-ss", "3", "-i", str(where),
                   "-frames:v", "1", "-vf", "scale=440:-2", str(frame)]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(cmd, timeout=timeout, stdin=subprocess.DEVNULL,
                           capture_output=True, creationflags=flags)
            if not frame.is_file():   # shorter than 3 seconds: take the very first frame
                cmd[cmd.index("-ss") + 1] = "0"
                subprocess.run(cmd, timeout=timeout, stdin=subprocess.DEVNULL,
                               capture_output=True, creationflags=flags)
            if not frame.is_file():
                return None
            img = Image.open(frame)
            img.load()
            frame.unlink()
        else:
            img = fetch_cover_image(where, session or bare_session(), timeout)
            if img is None:
                return None
            save_cover(album["id"], img)     # kept, in case Erome deletes the album
        img = ImageOps.fit(img.convert("RGB"), THUMB_SIZE, Image.LANCZOS)
        img.save(tmp, "JPEG", quality=82)
        os.replace(tmp, out)
        return out
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        return None


def trim_thumb_cache(keep=THUMB_MAX_FILES, folder=None):
    """Delete the least recently made thumbnails once there are too many."""
    try:
        files = sorted((folder or thumb_dir()).glob("*.jpg"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return 0
    extra = files[:max(0, len(files) - keep)]
    for f in extra:
        try:
            f.unlink()
        except OSError:
            pass
    return len(extra)


PREVIEW_DIR = "previews"      # inside thumbnails: pictures for the Covers hover preview
PREVIEW_FRAMES = 10           # pictures shown for one album, at most
PREVIEW_PER_VIDEO = 4         # frames taken from one video, at most
PREVIEW_MAX_FILES = 8000      # trimmed back below this when the app closes
PREVIEW_WAIT_MS = 500         # the mouse rests on a cover this long before it starts
PREVIEW_STEP_MS = 900         # each picture stays this long
_video_len = {}


def _ffmpeg_run(cmd, timeout):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(cmd, timeout=timeout, stdin=subprocess.DEVNULL,
                          capture_output=True, creationflags=flags)


def video_seconds(path, timeout=15):
    """How long a video is, from what ffmpeg prints about the file. 0 when
    it cannot tell."""
    key = str(path)
    if key not in _video_len:
        length = 0.0
        try:
            r = _ffmpeg_run([ffmpeg_path(), "-hide_banner", "-i", key], timeout)
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)",
                          r.stderr.decode("utf-8", "replace"))
            if m:
                length = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
        except Exception:
            pass
        _video_len[key] = length
    return _video_len[key]


def preview_plan(album, limit=PREVIEW_FRAMES):
    """What the hover preview of an album shows: a list of (path, share),
    in the album's own order. share is None for a picture, and for a video
    how far into it the frame is taken (0 to 1). Videos only count when
    ffmpeg is installed. With more files than fit, they are spread evenly."""
    folder = Path(album["folder"])
    with_video = bool(ffmpeg_path())
    files = []
    for name in album.get("names") or []:
        ext = Path(name).suffix.lower()
        if ext in IMAGE_EXT or (with_video and ext in VIDEO_EXT):
            path = folder / name
            if path.is_file():
                files.append((path, ext in VIDEO_EXT))
    if not files:
        return []
    if len(files) > limit:
        step = (len(files) - 1) / (limit - 1)
        files = [files[round(i * step)] for i in range(limit)]
    per = max(1, min(PREVIEW_PER_VIDEO, limit // len(files)))
    plan = []
    for path, is_video in files:
        if is_video:
            plan.extend((path, (k + 1) / (per + 1)) for k in range(per))
        else:
            plan.append((path, None))
    return plan[:limit]


def preview_frame(album, path, share, timeout=20):
    """Path of the cached JPEG for one preview picture, made if it is not
    there yet. None when it cannot be made. Runs on a background thread."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    stamp = f"{path}|{st.st_size}|{st.st_mtime_ns}|{share}"
    digest = hashlib.sha1(stamp.encode("utf-8", "replace")).hexdigest()[:16]
    safe_id = re.sub(r"[^A-Za-z0-9]", "", album["id"])[:20]
    out = thumb_dir() / PREVIEW_DIR / f"{safe_id}_{digest}.jpg"
    if out.is_file():
        return out
    tmp = out.with_suffix(".part")
    try:
        from PIL import Image, ImageOps
        out.parent.mkdir(parents=True, exist_ok=True)
        if share is None:
            img = Image.open(path)
            img.seek(0)            # first frame of a GIF
        else:
            length = video_seconds(path)
            at = length * share if length else 20 * share
            frame = out.with_suffix(".frame.jpg")
            _ffmpeg_run([ffmpeg_path(), "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(path),
                         "-frames:v", "1", "-vf", "scale=440:-2", str(frame)], timeout)
            if not frame.is_file():
                return None
            img = Image.open(frame)
            img.load()
            frame.unlink()
        img = ImageOps.fit(img.convert("RGB"), THUMB_SIZE, Image.LANCZOS)
        img.save(tmp, "JPEG", quality=82)
        os.replace(tmp, out)
        return out
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        return None


def album_status(a):
    if a["missing"]:
        return f"{len(a['missing'])} missing"
    notes = []
    if a["dead"]:
        notes.append(f"{a['dead']} gone from Erome")
    if a["dup"]:
        notes.append(f"{a['dup']} deduplicated")
    return "complete" + (f" ({', '.join(notes)})" if notes else "")


# ---- watched albums: albums looked at again on every check, for new files
WATCH_STAMP = "%Y-%m-%d %H:%M"
ALBUM_WATCH_DAYS = ["0", "30", "60", "90", "180", "365"]


def watch_stamp():
    return datetime.now().strftime(WATCH_STAMP)


def new_watched_album(title="", uploader=""):
    return {"title": title or "", "uploader": uploader or "", "added": watch_stamp()}


def record_album_check(info, state, text, extra, stamp=None):
    """Update a watched album's record from the downloader's final word on it.
    Returns how many new files it got (0 when the check failed)."""
    new = int(extra.get("new") or 0) if state in ("done", "partial") else 0
    for k in ("title", "uploader"):
        if extra.get(k):
            info[k] = extra[k]
    stamp = stamp or watch_stamp()
    info["checked"] = stamp
    info["new"] = new
    info["result"] = text
    if new:
        info["last_new"] = stamp
    return new


def expired_watched(watched, days, now=None):
    """Album ids with no new files for more than `days` days (counted from the
    last new files, else from when the album was added). 0 days = never."""
    if not days or days <= 0:
        return []
    now = now or datetime.now()
    out = []
    for aid, info in watched.items():
        since = (info or {}).get("last_new") or (info or {}).get("added")
        try:
            base = datetime.strptime(str(since), WATCH_STAMP)
        except ValueError:
            continue
        if (now - base).days > days:
            out.append(aid)
    return out


def watched_label(aid, info):
    """How a watched album is named in messages: its title, else its id."""
    return (info or {}).get("title") or aid


def repair_plan(albums):
    """(archive keys to forget, album ids to reopen) for albums with missing
    files. Dead files are left alone: Erome no longer has them."""
    keys, ids = set(), set()
    for a in albums:
        if a["missing"]:
            ids.add(a["id"])
            keys.update(f"{a['id']}/{src}" for src in a["missing"])
    return keys, ids


def rebuild_archive(root, log):
    """Regenerate downloaded_archive.txt keys from the info.json files on disk.

    The archive key is albumId/originalFilename, and info.json records both
    album_id and source_name, so the archive is fully reconstructible from
    what is already on disk. Only files that actually exist are added; a
    missing file must stay downloadable."""
    root = Path(root)
    archive_path = root / ARCHIVE_NAME
    existing = set(read_lines(archive_path))
    before = len(existing)
    scanned = missing = 0
    for info_path in iter_info_files(root):
        data = load_info(info_path)
        album_id = data.get("album_id")
        files = data.get("files")
        if not album_id or not isinstance(files, list):
            continue
        base = info_base(root, info_path)
        for entry in files:
            if not isinstance(entry, dict):
                continue
            src_name = entry.get("source_name")
            disk_name = entry.get("name")
            if not src_name or not disk_name:
                continue
            scanned += 1
            try:
                ok = (base / disk_name).stat().st_size > 0
            except OSError:
                ok = False
            if not ok:
                missing += 1
                continue
            existing.add(f"{album_id}/{src_name}")
    added = len(existing) - before
    if added:
        try:
            write_text_atomic(archive_path, "\n".join(sorted(existing)) + "\n")
        except OSError as e:
            log(f"Could not write {ARCHIVE_NAME}: {e}", "error")
            return 0, scanned, missing
    return added, scanned, missing


def export_library_csv(albums, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["album_id", "title", "uploader", "url", "files_on_disk",
                    "files_recorded", "missing", "gone_from_erome", "size_bytes",
                    "downloaded", "folder", "album_deleted_from_erome"])
        for a in albums:
            w.writerow([a["id"], a["title"], a["uploader"], a["url"], a["present"],
                        a["total"], len(a["missing"]), a["dead"], a["size"],
                        a["date"], str(a["folder"]), a.get("gone", "")])


def health_check(root):
    """Things worth knowing about a library folder that nothing else reports."""
    root = Path(root)
    parts, scratch, zero, no_info = [], [], [], []
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        if d.name in ("_info", DUP_DIR):
            dirnames[:] = []
            continue
        has_media = False
        for f in filenames:
            if f.endswith(".part"):
                parts.append(d / f)
            elif f.startswith(TEMP_PREFIX) and f.endswith(TEMP_SUFFIX):
                scratch.append(d / f)
            elif os.path.splitext(f)[1].lower() in MEDIA_EXT:
                has_media = True
                try:
                    if (d / f).stat().st_size == 0:
                        zero.append(d / f)
                except OSError:
                    pass
        if has_media and d != root and "info.json" not in filenames:
            no_info.append(d)
    return {"parts": parts, "scratch": scratch, "zero": zero, "no_info": no_info}


# ================================================================ duplicates
_SAMPLE = 1 << 20


def _sample_hash(path, size):
    """Hash of the first, middle and last megabyte. Two same-size videos that
    agree on all three are the same file for every practical purpose; the
    full hash is still checked before anything is moved."""
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as f:
        if size <= 3 * _SAMPLE:
            h.update(f.read())
        else:
            for off in (0, size // 2, size - _SAMPLE):
                f.seek(off)
                h.update(f.read(_SAMPLE))
    return h.hexdigest()


def _full_hash(path, stop=None):
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as f:
        while True:
            if stop is not None and stop.is_set():
                raise InterruptedError
            chunk = f.read(4 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def find_duplicates(root, exts, progress=None, stop=None):
    """Groups of byte-identical media files. Returns [(size, [paths])], the
    path to keep first (oldest file), biggest waste first."""
    root = Path(root)
    by_size = defaultdict(list)
    for dirpath, dirnames, filenames in os.walk(root):
        if stop is not None and stop.is_set():
            return []
        d = Path(dirpath)
        if d.name == DUP_DIR:
            dirnames[:] = []
            continue
        for f in filenames:
            if f.startswith(TEMP_PREFIX) or os.path.splitext(f)[1].lower() not in exts:
                continue
            p = d / f
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size:
                by_size[size].append(p)
    cands = [(s, ps) for s, ps in by_size.items() if len(ps) > 1]
    total = sum(len(ps) for _, ps in cands)
    seen = 0
    groups = []
    for size, paths in cands:
        quick = defaultdict(list)
        for p in paths:
            if stop is not None and stop.is_set():
                return []
            try:
                quick[_sample_hash(p, size)].append(p)
            except OSError:
                pass
            seen += 1
            if progress and seen % 25 == 0:
                progress(seen, total)
        for ps in quick.values():
            if len(ps) > 1:
                def age(p):
                    try:
                        return (p.stat().st_mtime, len(str(p)))
                    except OSError:
                        return (float("inf"), len(str(p)))
                groups.append((size, sorted(ps, key=age)))
    groups.sort(key=lambda g: g[0] * (len(g[1]) - 1), reverse=True)
    return groups


def mark_duplicate(path, keeper_rel, root=None):
    """Note in the album's info.json that this file was deduplicated, so the
    Library does not report it as missing and Repair does not fetch it back."""
    infos = [path.parent / "info.json"]
    if root is not None and path.parent == Path(root):    # flat layout
        infos = sorted((Path(root) / "_info").glob("*.json"))
    for info in infos:
        data = load_info(info)
        files = data.get("files")
        for e in files if isinstance(files, list) else ():
            if isinstance(e, dict) and e.get("name") == path.name:
                if keeper_rel is None:
                    e.pop("duplicate_of", None)
                else:
                    e["duplicate_of"] = keeper_rel
                try:
                    write_json_atomic(info, data)
                except OSError:
                    pass
                return


def move_duplicates(root, groups, log, stop=None):
    """Move every extra copy into _duplicates/, mirroring its original path.
    Nothing is deleted. Each copy is fully hashed against the one being kept
    before it moves. Returns (moved, bytes_freed_from_library)."""
    root = Path(root)
    moved, freed, rows = 0, 0, []
    stamp = now_stamp()
    for size, paths in groups:
        keeper = paths[0]
        try:
            keeper_hash = _full_hash(keeper, stop)
        except InterruptedError:
            break
        except OSError as e:
            log(f"Could not read {keeper.name}, group skipped: {e}", "warn")
            continue
        for p in paths[1:]:
            try:
                if _full_hash(p, stop) != keeper_hash:
                    log(f"Not identical on a full check, left alone: {p.name}", "warn")
                    continue
                rel = p.relative_to(root)
                target = root / DUP_DIR / rel
                if target.exists():
                    target = target.with_name(f"{target.stem}_{stamp}{target.suffix}")
                target.parent.mkdir(parents=True, exist_ok=True)
                p.rename(target)
            except InterruptedError:
                break
            except (OSError, ValueError) as e:
                log(f"Could not move {p.name}: {e}", "warn")
                continue
            try:
                keeper_rel = str(keeper.relative_to(root))
            except ValueError:
                keeper_rel = str(keeper)
            mark_duplicate(p, keeper_rel, root)
            rows.append([str(rel), str(target.relative_to(root)), keeper_rel, stamp])
            moved += 1
            freed += size
        if stop is not None and stop.is_set():
            break
    if rows:
        log_path = root / DUP_LOG
        new_file = not log_path.exists()
        try:
            with open(log_path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new_file:
                    w.writerow(["original", "moved_to", "kept_copy", "moved_at"])
                w.writerows(rows)
        except OSError as e:
            log(f"Could not write {DUP_LOG}: {e}", "warn")
    return moved, freed


def restore_duplicates(root, log):
    """Put everything in duplicates_log.csv back where it came from."""
    root = Path(root)
    log_path = root / DUP_LOG
    if not log_path.exists():
        return 0, 0
    restored, kept_rows = 0, []
    try:
        with open(log_path, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            rows = [r for r in reader if len(r) >= 2]
    except (OSError, csv.Error):
        return 0, 0
    for r in rows:
        original, moved_to = root / r[0], root / r[1]
        try:
            if not moved_to.exists() or original.exists():
                kept_rows.append(r)
                continue
            original.parent.mkdir(parents=True, exist_ok=True)
            moved_to.rename(original)
            mark_duplicate(original, None, root)
            restored += 1
        except OSError as e:
            log(f"Could not restore {r[0]}: {e}", "warn")
            kept_rows.append(r)
    try:
        with open(log_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header or ["original", "moved_to", "kept_copy", "moved_at"])
            w.writerows(kept_rows)
    except OSError:
        pass
    return restored, len(kept_rows)


# ================================================================ recovery
MEDIA_URL_RE = re.compile(
    r"https://([sv]\d+)\.erome\.com/(\d+)/([A-Za-z0-9]+)/([^/?\s]+)$")


def probe_url(session, url, timeout=20):
    """Cheap existence check: ask for a single byte. Returns
    ('alive', size) | ('dead', reason) | ('error', reason)."""
    try:
        r = session.get(url, headers={"Range": "bytes=0-0"}, stream=True, timeout=timeout)
    except Exception as e:
        return "error", str(e)[:120]
    try:
        if r.status_code in (200, 206):
            cr = r.headers.get("content-range", "")
            size = 0
            if "/" in cr:
                try:
                    size = int(cr.rsplit("/", 1)[1])
                except ValueError:
                    size = 0
            return "alive", size
        if r.status_code in (404, 410):
            body = b""
            try:
                body = r.raw.read(400, decode_content=True) or b""
            except Exception:
                pass
            if b"NoSuchKey" in body:
                return "dead", "NoSuchKey (removed from storage)"
            return "dead", f"HTTP {r.status_code}"
        return "error", f"HTTP {r.status_code}"
    finally:
        r.close()


def collect_recovery_candidates(out_dir, log=print):
    """Build the list of (album_id, filename) -> url worth probing, from every
    URL this app has recorded: info.json entries, dead_files.txt and
    failed_urls.txt. Filenames with no recorded URL are rebuilt using the host
    and numeric directory of another file in the same album, which are constant
    per album. Returns (candidates, already_on_disk)."""
    out_dir = Path(out_dir)
    bases = {}       # album_id -> {"v": (host, dir), "s": (host, dir)}
    candidates = {}  # (album_id, source_filename) -> url or None
    on_disk = set()

    def note_url(u):
        m = MEDIA_URL_RE.match((u or "").strip())
        if not m:
            return
        host, ndir, album, fname = m.groups()
        bases.setdefault(album, {})[host[0]] = (host, ndir)
        candidates[(album, fname)] = u.strip()

    for listname in (DEAD_NAME, FAILED_NAME):
        for line in read_lines(out_dir / listname):
            note_url(line)

    pending = []
    for info_path in iter_info_files(out_dir):
        data = load_info(info_path)
        album = data.get("album_id")
        if not album:
            continue
        base_dir = info_base(out_dir, info_path)
        for entry in data.get("files") or []:
            if not isinstance(entry, dict):
                continue
            src_url = entry.get("source_url")
            src_name = entry.get("source_name") or entry.get("name")
            if src_url:
                note_url(src_url)
            elif src_name:
                pending.append((album, src_name))
            disk_name = entry.get("name")
            if src_name and disk_name and (
                    entry.get("duplicate_of") or (base_dir / disk_name).exists()):
                on_disk.add((album, src_name))

    rebuilt = unknown = 0
    for album, fname in pending:
        if (album, fname) in candidates:
            continue
        kind = "v" if os.path.splitext(fname)[1].lower() in VIDEO_EXT else "s"
        alb_bases = bases.get(album, {})
        base = alb_bases.get(kind) or alb_bases.get("v") or alb_bases.get("s")
        if not base:
            candidates[(album, fname)] = None
            unknown += 1
            continue
        host, ndir = base
        if host[1:].isdigit():
            host = kind + host[1:]
        candidates[(album, fname)] = f"https://{host}.erome.com/{ndir}/{album}/{fname}"
        rebuilt += 1

    if rebuilt:
        log(f"Rebuilt {rebuilt} URL(s) from each album's host and directory.")
    if unknown:
        log(f"{unknown} file(s) have no recorded URL and no sibling to rebuild from.")
    return candidates, on_disk


def recovery_scan(out_dir, session, log, stop, progress=None, only_missing=True):
    """Probe every recorded media URL that is not on disk, to find files that
    failed or went missing but are still sitting on Erome's servers.
    Returns the rows written to recovery_report.csv."""
    out_dir = Path(out_dir)
    candidates, on_disk = collect_recovery_candidates(out_dir, log)
    targets = [(album, fname, url) for (album, fname), url in sorted(candidates.items())
               if not (only_missing and (album, fname) in on_disk)]
    if not targets:
        log("Nothing to check: every recorded file is already on disk.", "ok")
        return []
    log(f"Probing {len(targets)} file(s) to see what Erome still has...")

    rows = []
    for i, (album, fname, url) in enumerate(targets, 1):
        if stop.is_set():
            log("Recovery scan stopped.", "warn")
            break
        if not url:
            rows.append([album, fname, "", "unknown", "no URL recorded or rebuildable"])
            continue
        state, detail = probe_url(session, url)
        if state == "alive":
            rows.append([album, fname, url, "alive",
                         fmt_bytes(detail) if detail else "size unknown"])
            log(f"  RECOVERABLE: {album}/{fname}"
                f"{' (' + fmt_bytes(detail) + ')' if detail else ''}", "ok")
        else:
            rows.append([album, fname, url, state, detail])
        if progress and i % 10 == 0:
            progress(i, len(targets))
        stop.wait(0.4)

    try:
        with open(out_dir / "recovery_report.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["album_id", "source_name", "url", "state", "detail"])
            w.writerows(rows)
    except OSError as e:
        log(f"Could not write recovery_report.csv: {e}", "warn")
    return rows


# ---- albums deleted from Erome
_gone_lock = threading.Lock()


def read_gone(root):
    """Album id -> the day its page was found gone (404), from the library."""
    data = load_info(Path(root) / GONE_NAME)
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def update_gone(root, gone=(), back=()):
    """Mark albums as deleted from Erome, or as there again. Writes only on a
    change. Returns the ids whose mark changed."""
    changed = []
    with _gone_lock:
        marks = read_gone(root)
        today = datetime.now().strftime("%Y-%m-%d")
        for aid in gone:
            if aid and aid not in marks:
                marks[aid] = today
                changed.append(aid)
        for aid in back:
            if marks.pop(aid, None) is not None:
                changed.append(aid)
        if changed:
            try:
                write_json_atomic(Path(root) / GONE_NAME, marks)
            except OSError:
                return []
    return changed


# ---- albums liked and watchlist fetches leave out of the queue
LEFT_OUT_WHY = {"you": "You left it out", "gone": "Deleted from Erome",
                "filter": "Your content filter skips it"}
LEFT_OUT_SHORT = {"you": "you left out", "gone": "deleted from Erome",
                  "filter": "skipped by your content filter"}


def read_left_out(root):
    """Album id -> {title, uploader, date} for albums left out by hand."""
    data = load_info(Path(root) / LEFT_OUT_NAME)
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}


def set_left_out(root, add=None, remove=()):
    """Leave albums out of liked and watchlist fetches (add: id -> {title,
    uploader}), or stop leaving them out. Returns True when the file changed."""
    with _gone_lock:
        marks = read_left_out(root)
        today = datetime.now().strftime("%Y-%m-%d")
        changed = False
        for aid, info in (add or {}).items():
            if aid and aid not in marks:
                marks[aid] = {"title": (info or {}).get("title") or "",
                              "uploader": (info or {}).get("uploader") or "", "date": today}
                changed = True
        for aid in remove:
            changed = marks.pop(aid, None) is not None or changed
        if changed:
            try:
                write_json_atomic(Path(root) / LEFT_OUT_NAME, marks)
            except OSError:
                return False
    return changed


def left_out_albums(root, signature):
    """Album id -> why ("you", "gone" or "filter") for albums that checking the
    liked list or a watchlist profile does not queue: left out by hand, deleted
    from Erome, or skipped whole by the content filter as it is now (a
    different filter makes those worth reading again). Albums already
    downloaded are not counted as deleted or filtered: they are done anyway."""
    root = Path(root)
    done = set(read_lines(root / COMPLETED_NAME))
    out = {aid: "you" for aid in read_left_out(root)}
    for aid in read_gone(root):
        if aid not in done:
            out.setdefault(aid, "gone")
    filtered = load_info(root / FILTERED_NAME)
    for aid, sig in (filtered.items() if isinstance(filtered, dict) else ()):
        if sig == signature and aid not in done:
            out.setdefault(aid, "filter")
    return out


def check_albums_on_erome(root, albums, session, log, stop, progress=None, gap=1.0):
    """Load each album's page, one a second, to see whether Erome still has
    it. A 404 or 410 marks it deleted; a page that loads clears the mark.
    Returns (gone ids, still there ids, ids that could not be checked)."""
    gone, there, errors = [], [], []
    for i, a in enumerate(albums, 1):
        if stop.is_set():
            log("Check for deleted albums stopped.", "warn")
            break
        url = a.get("url") or album_url_for(a["id"])
        code = None
        for attempt in range(3):
            try:
                resp = session.get(url, timeout=30)
                code = resp.status_code
            except Exception:
                resp = code = None
            if code in (429, 503) and attempt < 2:
                log(f"  Erome asked us to slow down, waiting 30s... [{throttle_details(resp)}]", "warn")
                if stop.wait(30):
                    break
                continue
            break
        if code in (404, 410):
            gone.append(a["id"])
            log(f"  deleted from Erome: {a.get('title') or a['id']}", "warn")
        elif code == 200:
            there.append(a["id"])
        else:
            errors.append(a["id"])
        if progress:
            progress(i, len(albums))
        if i < len(albums):
            stop.wait(gap)
    update_gone(root, gone, there)
    return gone, there, errors


# ================================================================ workers
class Worker(threading.Thread):
    """Downloads a queue of albums. The queue is live: the UI can add to it or
    remove from it while this runs. Talks to the UI only through app_queue."""

    def __init__(self, app_queue, album_urls, opts):
        super().__init__(daemon=True)
        self.q = app_queue
        self.o = opts
        self.out_dir = Path(opts["out_dir"])
        self.ctl = Ctl()
        self.lock = threading.Lock()
        self.pending = deque(album_urls)
        self.total = len(album_urls)
        self.index = 0
        self.file_delay = max(0.0, float(opts["file_delay"]))
        self.limiter = RateLimiter(opts.get("speed_limit", 0))
        self.run_stamp = now_stamp(ms=True)
        self.album_dirs = {}
        self.disk_full = False
        self.stats = {"albums_done": 0, "albums_failed": 0, "albums_skipped": 0,
                      "files": 0, "failed": 0, "dead": 0, "bytes": 0, "renamed": 0}

    # ---- called from the UI thread
    def add(self, urls):
        with self.lock:
            for u in urls:
                if u not in self.pending:
                    self.pending.append(u)
                    self.total += 1
        self.q.put(("overall", self.index, self.total))

    def remove(self, url):
        with self.lock:
            try:
                self.pending.remove(url)
                self.total -= 1
            except ValueError:
                return
        self.q.put(("overall", self.index, self.total))

    # ---- messaging
    def log(self, msg, level="info"):
        self.q.put(("log", msg, level))

    def album(self, url, state, text, **extra):
        self.q.put(("album", url, state, text, extra))

    def _slow_down(self):
        """The server pushed back: be gentler for the rest of this run."""
        with self.lock:
            new = min(max(self.file_delay * 2, 3.0), 30.0)
            changed = new > self.file_delay
            self.file_delay = new
        if changed:
            self.log(f"  raising the delay between files to {new:g}s "
                     f"for the rest of this run", "warn")

    # ---- thread body
    def run(self):
        stopped = False
        store = None
        lock = RunLock(self.out_dir)
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            other = lock.acquire()
            if other:
                self.log(f"Another {APP_NAME} download (process {other}) is already "
                         f"running on this library, probably a scheduled run. Not "
                         f"starting a second one.", "error")
                raise InterruptedError
            session = make_session(use_browser_cookies=True,
                                   cookie_string=self.o.get("cookie", ""),
                                   preferred_browser=self.o.get("browser", "firefox"),
                                   log=lambda m, level="dim": self.log(m, "dim"))
            store = Store(self.out_dir, self.log)
            self.album_dirs = index_album_dirs(self.out_dir)
            self.log(f"Library has {len(self.album_dirs)} album folder(s), "
                     f"{len(store.archive)} archived file(s).", "dim")
            while True:
                self.ctl.check()
                with self.lock:
                    if not self.pending:
                        break
                    album_url = self.pending.popleft()
                    self.index += 1
                self.q.put(("overall", self.index - 1, self.total))
                try:
                    touched = self._album(session, store, album_url)
                except InterruptedError:
                    self.album(album_url, "stopped", "stopped, will resume from here")
                    raise
                except Exception as e:      # one album must not end the whole run
                    touched = 1
                    self.stats["albums_failed"] += 1
                    self.album(album_url, "failed", f"unexpected error: {e}")
                    self.log(f"[{album_url}] unexpected error: {e!r}", "error")
                self.q.put(("overall", self.index, self.total))
                self.q.put(("stats", dict(self.stats)))
                with self.lock:
                    more = bool(self.pending)
                # Politeness scales with what we actually did: the full album
                # delay after downloading files, only a short page delay after
                # an album that had nothing new, nothing at all after a skip.
                # This is what makes a big re-scan take minutes instead of an hour.
                if more and touched == 2:
                    self.ctl.sleep(self.o["album_delay"])
                elif more and touched == 1:
                    self.ctl.sleep(min(self.o["album_delay"], PAGE_DELAY))
        except InterruptedError:
            stopped = True
        except Exception as e:
            self.log(f"FATAL: {e!r}", "error")
        finally:
            if store is not None:
                store.close()
            lock.release()
            self.q.put(("done", dict(self.stats), stopped, self.disk_full))

    def _album(self, session, store, album_url):
        """Process one album. Returns how hard it leaned on the site, so the
        caller can pick the right politeness delay: 0 (False) nothing fetched,
        1 (True) the album page only, 2 media files as well."""
        o = self.o
        album_id = album_id_of(album_url) or "unknown"
        signature = filter_signature(o)

        if not o["rescan"] and album_id not in o.get("rescan_ids", ()):
            if album_id in store.completed and \
                    store.trimmed.get(album_id, signature) == signature:
                self.album(album_url, "skipped", "completed earlier")
                self.stats["albums_skipped"] += 1
                return False
            if store.filtered.get(album_id) == signature:
                self.album(album_url, "skipped",
                           "nothing matched the content filter last time")
                self.stats["albums_skipped"] += 1
                return False

        self.album(album_url, "active", "reading album page...")
        for attempt in range(3):
            try:
                title, album_id, uploader, uploader_url, media = \
                    parse_album(session, album_url, self.log)
                break
            except Exception as e:
                code = _status_code(e)
                if code in (429, 503) and attempt < 2:
                    wait = 30 * (attempt + 1)
                    detail = throttle_details(getattr(e, "response", None))
                    self.log(f"  album page: server asked us to slow down, "
                             f"waiting {wait}s..." + (f" [{detail}]" if detail else ""), "warn")
                    self._slow_down()
                    self.ctl.sleep(wait)
                    continue
                if code in (404, 410) and album_id != "unknown":
                    update_gone(self.out_dir, gone=[album_id])
                reason = (f"deleted from Erome ({code})" if code in (404, 410)
                          else f"could not read album page: {e}")
                self.album(album_url, "failed", reason)
                self.log(f"[{album_url}] {reason}", "error")
                self.stats["albums_failed"] += 1
                return True

        update_gone(self.out_dir, back=[album_id])     # it is there after all
        word = album_word_filter(o, title, uploader)
        if word:
            store.set_filtered(album_id, signature)
            self.album(album_url, "skipped", word, title=title, uploader=uploader)
            self.log(f"[{self.index}/{self.total}] {title}: skipped, {word}", "dim")
            self.stats["albums_skipped"] += 1
            return True

        all_count = len(media)
        if all_count == 0:
            self.album(album_url, "failed",
                       "no media found on the page (removed, private, or layout changed)",
                       title=title, uploader=uploader)
            self.stats["albums_failed"] += 1
            return True

        if o["media_filter"] == "videos":
            media = [(c, d) for (c, d) in media if classify(c[0]) == "video"]
        elif o["media_filter"] == "images":
            media = [(c, d) for (c, d) in media if classify(c[0]) == "image"]
        type_skipped = all_count - len(media)

        dur_skipped = long_skipped = 0
        longest = o.get("max_video_sec", 0)
        if o["min_video_sec"] > 0 or longest > 0:
            kept, no_dur_warned = [], False
            for c, d in media:
                if classify(c[0]) == "video":
                    if d is None:
                        if not no_dur_warned:
                            self.log("  note: some videos have no duration "
                                     "in the page, keeping those.", "dim")
                            no_dur_warned = True
                    elif d < o["min_video_sec"]:
                        dur_skipped += 1
                        continue
                    elif longest > 0 and d > longest:
                        long_skipped += 1
                        continue
                kept.append((c, d))
            media = kept

        notes = []
        if type_skipped:
            notes.append(f"{type_skipped} filtered by type")
        if dur_skipped:
            notes.append(f"{dur_skipped} under {o['min_video_sec']}s")
        if long_skipped:
            notes.append(f"{long_skipped} over {longest}s")
        filtered_note = f" ({', '.join(notes)})" if notes else ""

        if not media:
            store.set_filtered(album_id, signature)
            self.album(album_url, "skipped",
                       f"nothing matches the content filter{filtered_note}",
                       title=title, uploader=uploader)
            self.stats["albums_skipped"] += 1
            return True
        store.clear_filtered(album_id)

        total_n = len(media)
        self.log(f"[{self.index}/{self.total}] {title}: {total_n} files{filtered_note}")
        self.album(album_url, "active", f"0/{total_n}", title=title, uploader=uploader,
                   files=total_n)

        # If this album already has a folder, keep using it. The uploader may
        # have renamed the album, or the folder may predate the current naming
        # rules; either way the files must not end up split across two folders.
        existing = self.album_dirs.get(album_id)
        if existing is not None and not existing.is_dir():
            existing = None

        def dest_for(url, n):
            fn = sanitize_filename(_basename(url), 120)
            dest = self.out_dir / build_rel_path(
                o["path_template"], title=title, album_id=album_id,
                uploader=uploader, fname=fn, n=n, total=total_n)
            if (existing is not None and dest.parent != self.out_dir
                    and dest.parent != existing):
                dest = existing / dest.name
            return dest

        album_parent = dest_for(media[0][0][0], 1).parent
        flat = album_parent == self.out_dir
        if flat:   # flat layout: no album folder to put info.json in
            info_path = self.out_dir / "_info" / f"{album_id}.json"
        else:
            info_path = album_parent / "info.json"
            self.album_dirs[album_id] = album_parent
        prior_info = load_info(info_path)
        # {cdn filename: name on disk}. These diverge once files are renamed;
        # consulting the map is what stops a rename looking like a missing file.
        disk_names = recorded_names(prior_info)

        counts = {"new": 0, "had": 0, "failed": 0, "dead": 0}
        # dest.exists() only proves "this file is already downloaded" when
        # filenames derive from the unique original name. With {n}-based names
        # an index shift could put a DIFFERENT file at that path, so there the
        # archive is the only trusted skip signal.
        trust_exists = "{file}" in o["path_template"]
        saved_as = {}     # CDN name -> Path picked for it, when that is not trusted

        def own_dest(dest, src_name):
            """A path no other file has: with {n}-based names a file added to
            the album shifts the numbers, and the path may be taken."""
            with self.lock:
                taken = {*saved_as.values(),
                         *(album_parent / v for k, v in disk_names.items() if k != src_name)}
                free, i = dest, 2
                while free in taken or free.exists():
                    free = dest.with_name(f"{dest.stem}_{i}{dest.suffix}")
                    i += 1
                saved_as[src_name] = free
            return free

        def missing_files():
            return any(not store.has(media_url_key(c[0])) for c, _d in media)

        def process_file(cands, n):
            """Download one item (best-first candidate list). Thread-safe."""
            primary = cands[0]
            key = media_url_key(primary)
            if store.has(key):
                with self.lock:
                    counts["had"] += 1
                return
            src_name = _basename(primary)
            fname = sanitize_filename(src_name, 120)
            dest = dest_for(primary, n)
            have = not trust_exists and recorded_on_disk(album_parent, src_name, disk_names)
            if not trust_exists and not have:
                dest = own_dest(dest, src_name)
            with self.lock:
                pos = sum(counts.values()) + 1
            self.album(album_url, "active", f"{pos}/{total_n}: {dest.name}")
            used_network = True
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                if have or (trust_exists and file_is_present(
                        dest, album_parent, src_name, disk_names)):
                    used_network = False   # already on disk under this or a renamed name
                    with self.lock:
                        counts["had"] += 1
                else:
                    _url, moved = download_candidates(
                        session, cands, dest, self.ctl,
                        lambda d, t, fn=fname: self.q.put(("progress", fn, d, t)),
                        self.log, self.limiter, self._slow_down)
                    with self.lock:
                        counts["new"] += 1
                        self.stats["files"] += 1
                        self.stats["bytes"] += moved
                store.add_archive(key)
            except InterruptedError:
                raise
            except DiskFull as e:
                self.log(f"DISK FULL: {e}. Stopping the run.", "error")
                self.disk_full = True
                self.ctl.stop.set()
                raise InterruptedError
            except DeadFile:
                # permanently gone from Erome's storage: record it as handled
                # (archived) so it never retries or requeues, and note it in
                # dead_files.txt for the Library and the recovery scan.
                store.add_archive(key)
                store.add_dead(primary)
                with self.lock:
                    counts["dead"] += 1
                    self.stats["dead"] += 1
                self.log(f"  DEAD (gone from server): {fname}", "warn")
            except Exception as e:
                store.add_failed(primary)
                with self.lock:
                    counts["failed"] += 1
                    self.stats["failed"] += 1
                self.log(f"  GAVE UP on {fname}: {e}", "error")
            finally:
                self.q.put(("progress_end", fname))
            self.q.put(("stats", dict(self.stats)))
            if used_network and self.file_delay:
                self.ctl.sleep(self.file_delay)

        stopped = False
        if o["parallel"] <= 1:
            for idx, (cands, _dur) in enumerate(media, 1):
                try:
                    self.ctl.check()
                    process_file(cands, idx)
                except InterruptedError:
                    stopped = True
                    break
        else:
            with ThreadPoolExecutor(max_workers=o["parallel"]) as ex:
                futures = [ex.submit(process_file, cands, idx)
                           for idx, (cands, _dur) in enumerate(media, 1)]
                for fut in as_completed(futures):
                    try:
                        fut.result()
                    except InterruptedError:
                        stopped = True
                    except Exception as e:   # a bug in one file must not kill the run
                        with self.lock:
                            counts["failed"] += 1
                            self.stats["failed"] += 1
                        self.log(f"  unexpected error: {e!r}", "error")
                    if self.ctl.stop.is_set():
                        stopped = True
                    if stopped:
                        for f in futures:
                            f.cancel()
        if album_id in store.completed and missing_files():
            store.drop_completed(album_id)    # or the next run would skip it
        if stopped or self.ctl.stop.is_set():
            raise InterruptedError

        # info.json: provenance for future-you, and the rename map
        try:
            entries = []
            for idx, (c, d) in enumerate(media, 1):
                src_name = _basename(c[0])
                # Keep the renamed name if one was recorded and that file is
                # still there. Overwriting it with the freshly computed CDN
                # name would erase the only link between the archive key and
                # the file on disk.
                kept = recorded_on_disk(album_parent, src_name, disk_names)
                name = kept or dest_for(c[0], idx).name
                if not kept and not trust_exists:
                    name = (saved_as[src_name].name if src_name in saved_as
                            else disk_names.get(src_name) or name)
                entry = {
                    "name": name,
                    "source_name": src_name,
                    "source_url": c[0],
                    "duration_sec": d,
                }
                entries.append(entry)
            prior_dupes = {e.get("source_name"): e.get("duplicate_of")
                           for e in (prior_info.get("files") or [])
                           if isinstance(e, dict) and e.get("duplicate_of")}
            for entry in entries:
                if entry["source_name"] in prior_dupes:
                    entry["duplicate_of"] = prior_dupes[entry["source_name"]]
            # Files an earlier read got that are not in this one (the filter
            # changed, or the uploader took them down): keep what is known
            # about them, or a renamed file would look missing later.
            listed = {e["source_name"] for e in entries}
            for e in prior_info.get("files") or []:
                if isinstance(e, dict) and e.get("source_name") not in listed and (
                        e.get("duplicate_of") or recorded_on_disk(
                            album_parent, e.get("source_name"), disk_names)):
                    entries.append(e)
            info = {
                "source_url": album_url,
                "album_id": album_id,
                "title": title,
                "uploader": uploader,
                "uploader_url": uploader_url,
                "downloaded_at": (prior_info.get("downloaded_at")
                                  or datetime.now(timezone.utc).isoformat()),
                "checked_at": datetime.now(timezone.utc).isoformat(),
                "media_filter": o["media_filter"],
                "min_video_sec": o["min_video_sec"],
                "file_count_total": all_count,
                "file_count_matched": total_n,
                "files": entries,
                "path_template": o["path_template"],
            }
            cover = ALBUM_COVERS.pop(album_id, None) or prior_info.get("cover_url")
            if cover:
                info["cover_url"] = cover
                if not any(Path(e.get("name") or "").suffix.lower() in IMAGE_EXT
                           for e in entries):
                    # no picture of its own: keep Erome's cover while it exists
                    keep_album_cover(album_id, cover, session)
            if prior_info.get("rename_history"):
                info["rename_history"] = prior_info["rename_history"]
            info_path.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(info_path, info)
        except Exception as e:
            self.log(f"  info.json write failed: {e}", "warn")

        if counts["failed"] == 0:
            store.add_completed(album_id)
            # remember the filter when it left files out, so changing it
            # makes the album worth reading again
            store.set_trimmed(album_id, signature if (type_skipped or dur_skipped
                                                      or long_skipped) else None)

        # Optional: name the videos after the album now, so there is no
        # separate rename pass later. Logged to rename_log.csv like any other
        # rename, so the Undo tab can reverse it.
        if o.get("auto_rename") and counts["failed"] == 0 and not flat:
            try:
                plan = plan_folder(album_parent)
                if plan:
                    rows, _sk = apply_renames(plan, self.out_dir, self.log,
                                              stamp=self.run_stamp, verbose=False)
                    if rows:
                        self.stats["renamed"] += len(rows)
                        self.log(f"  renamed {len(rows)} video(s) to the album title", "dim")
            except Exception as e:
                self.log(f"  auto-rename failed: {e}", "warn")

        bits = [f"{counts['new']} new", f"{counts['had']} already had"]
        if counts["dead"]:
            bits.append(f"{counts['dead']} gone from Erome")
        if counts["failed"]:
            bits.append(f"{counts['failed']} FAILED")
        state = "partial" if counts["failed"] else "done"
        self.album(album_url, state, ", ".join(bits), title=title, uploader=uploader,
                   files=total_n, folder=str(album_parent), new=counts["new"])
        if counts["failed"]:
            self.stats["albums_failed"] += 1
        else:
            self.stats["albums_done"] += 1
        return 2 if (counts["new"] or counts["failed"] or counts["dead"]) else 1


class ListingJob(threading.Thread):
    """Fetches one or more album listings (liked list, profiles, watchlist
    entries) one after another, off the UI thread."""

    def __init__(self, app_queue, sources, cookie="", browser="firefox"):
        super().__init__(daemon=True)
        self.q = app_queue
        self.sources = sources      # [{"kind": liked|profile|watch, "name": ..., "url": ...}]
        self.cookie = cookie
        self.browser = browser
        self.stop = threading.Event()

    def log(self, msg, level="info"):
        self.q.put(("log", msg, level))

    def run(self):
        try:
            need_login = any(s["kind"] == "liked" for s in self.sources)
            session = make_session(use_browser_cookies=need_login,
                                   cookie_string=self.cookie if need_login else "",
                                   preferred_browser=self.browser, log=self.log)
            for s in self.sources:
                if self.stop.is_set():
                    break
                label = "your liked albums" if s["kind"] == "liked" else f"profile '{s['name']}'"
                self.log(f"Fetching {label}...")
                self.q.put(("listing_status", f"Fetching {label}"))
                dim, problems = (lambda m: self.log(m, "dim")), []
                if s["kind"] == "liked":
                    albums = fetch_liked_albums(session, s.get("root"), dim, self.stop,
                                                full=bool(s.get("full")), problems=problems)
                else:
                    albums = fetch_listing_albums(session, s["url"], dim, self.stop,
                                                  problems=problems)
                if problems:
                    s = dict(s, problem=problems[0])
                if s["kind"] == "liked" and not albums and not self.stop.is_set():
                    # empty because nothing is liked, or because we are logged out?
                    s = dict(s, logged_in=session_logged_in(session))
                self.q.put(("listing", s, albums, self.stop.is_set()))
        except Exception as e:
            self.log(f"Listing fetch failed: {e!r}", "error")
        finally:
            self.q.put(("listing_done",))


def send_ntfy(url, title, message):
    """Push a notification to an ntfy topic. Best effort, never raises."""
    try:
        r = requests.post(url, data=message.encode("utf-8"),
                          headers={"Title": title, "Tags": "inbox_tray"}, timeout=10)
        return r.status_code < 400
    except Exception:
        return False


# ================================================================ notifications
# The setting is still stored as "ntfy_url" (older versions read that key), but
# it now holds any number of notification addresses separated by spaces. Each
# one goes through Apprise, which knows about a hundred services (ntfy, Discord,
# Telegram, email, Pushover, Gotify...). A plain http(s) address Apprise does not
# recognize is treated as an ntfy topic, which is what this field used to be,
# so a self-hosted ntfy keeps working unchanged.
def split_notify_urls(text):
    return [u for u in re.split(r"[\s,]+", str(text or "").strip()) if u]


def apprise_available():
    try:
        import apprise  # noqa: F401
        return True
    except Exception:
        return False


APPRISE_BUILDER_URL = "https://appriseit.com/url-builder/"
APPRISE_SERVICES_URL = "https://github.com/caronc/apprise/wiki"


def notify_label(url):
    """How an address is named in the log: the kind of service, plus the server
    when it is a real host name. Many services keep a token where the host would
    be (pover://user@token), so anything without a dot is left out."""
    if "://" not in url:
        return "an address without ://"
    kind = url.split("://", 1)[0].lower()
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        host = ""
    looks_like_host = re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", host) is not None
    if host and (kind in ("http", "https") or looks_like_host):
        return scrub(f"{kind}://{host}")
    return f"{kind}://"


def send_notifications(text, title, message):
    """Send to every address in text. Returns (sent, problems): how many went
    out, and one sentence per address that did not. Never raises."""
    sent, problems = 0, []
    try:
        import apprise
    except Exception:
        apprise = None
    for url in split_notify_urls(text):
        shown = notify_label(url)
        handled = False
        if apprise is not None:
            try:
                ap = apprise.Apprise()
                if ap.add(url):
                    handled = True
                    if ap.notify(title=title, body=message):
                        sent += 1
                    else:
                        problems.append(f"{shown}: the service did not accept it")
            except Exception as e:
                handled = True
                record_crash("sending a notification", type(e), e, e.__traceback__)
                problems.append(f"{shown}: {scrub(e)[:120]} (details in crash.log)")
        if not handled:
            if url.lower().startswith(("http://", "https://")):
                if send_ntfy(url, title, message):
                    sent += 1
                else:
                    problems.append(f"{shown}: could not reach it")
            elif apprise is None:
                problems.append(f"{shown}: the apprise package is not installed in the Python "
                                "running this app, so only ntfy addresses work. Install it with "
                                "python -m pip install apprise, then restart the app")
            else:
                problems.append(f"{shown}: not an address Apprise understands")
    return sent, problems


_DESKTOP_HOOK = {"fn": None}     # set by the window when its tray icon can show balloons

_WIN_TOAST = r"""
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$null = $t.Item(0).AppendChild($x.CreateTextNode($env:EST_TITLE))
$null = $t.Item(1).AppendChild($x.CreateTextNode($env:EST_BODY))
$toast = [Windows.UI.Notifications.ToastNotification]::new($x)
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show($toast)
"""


def desktop_notify(title, message):
    """A notification from the operating system itself. Best effort: returns
    False when this system has no way to show one. The text travels in
    environment variables, never inside a command line or a script."""
    hook = _DESKTOP_HOOK["fn"]
    if hook is not None:
        try:
            if hook(title, message):
                return True
        except Exception:
            pass
    env = dict(os.environ, EST_TITLE=str(title)[:120], EST_BODY=str(message)[:400])
    try:
        if sys.platform.startswith("win"):
            cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                   "-Command", _WIN_TOAST]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        elif sys.platform == "darwin":
            cmd = ["osascript", "-e", 'display notification (system attribute "EST_BODY") '
                                      'with title (system attribute "EST_TITLE")']
            flags = 0
        else:
            exe = shutil.which("notify-send")
            if not exe:
                return False
            cmd = [exe, "--app-name", env["EST_TITLE"], env["EST_TITLE"], env["EST_BODY"]]
            flags = 0
        subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=flags)
        return True
    except Exception:
        return False


# ================================================================ tray icon
def tray_image(size=64):
    """The tray icon, drawn here so no image file has to ship with the app."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((2, 2, size - 3, size - 3), radius=size // 5, fill=(55, 90, 127, 255))
    w = size // 9
    x0, y0, x1, y1 = size * 0.3, size * 0.24, size * 0.72, size * 0.76
    d.rectangle((x0, y0, x0 + w, y1), fill="white")
    for y in (y0, (y0 + y1) / 2 - w / 2, y1 - w):
        d.rectangle((x0, y, x1, y + w), fill="white")
    return img


class Tray:
    """A system-tray icon, when this system can show one. Menu clicks arrive
    on the tray's own thread, so each action is handed to on_action(name) and
    the window runs it on its own thread."""

    def __init__(self, on_action, title=lambda: APP_NAME):
        self.on_action = on_action
        self.title = title     # what the icon is called on hover; read on each start
        self.icon = None

    @staticmethod
    def available():
        if sys.platform == "darwin":
            return False   # macOS keeps the app in the Dock instead
        try:
            import pystray  # noqa: F401
            return True
        except Exception:
            return False

    def start(self):
        if self.icon is not None:
            return True
        try:
            import pystray
            act = lambda name: (lambda icon, item: self.on_action(name))   # noqa: E731
            menu = pystray.Menu(
                pystray.MenuItem("Show window", act("show"), default=True),
                pystray.MenuItem("Check watchlist now", act("check")),
                pystray.MenuItem("Start downloads", act("start")),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Quit", act("quit")))
            self.icon = pystray.Icon("erome-suite", tray_image(), self.title(), menu)
            self.icon.run_detached()
            return True
        except Exception:
            self.icon = None
            return False

    def notify(self, title, message):
        icon = self.icon
        if icon is None or not getattr(icon, "HAS_NOTIFICATION", False):
            return False
        icon.notify(message, title)
        return True

    def stop(self):
        icon, self.icon = self.icon, None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass


# ================================================================ one copy at a time
INSTANCE_FILE = "instance.json"


def hand_over_to_running_copy():
    """If this app is already open (perhaps hidden in the tray), ask it to come
    to the front and return True: this copy should then simply exit."""
    import socket
    try:
        info = json.loads((DATA_DIR / INSTANCE_FILE).read_text(encoding="utf-8"))
        port, token = int(info["port"]), str(info["token"])
    except Exception:
        return False
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
            c.sendall(f"{token} show\n".encode())
            c.settimeout(3)
            return c.recv(16).startswith(b"ok")
    except OSError:
        return False


def serve_instance(on_show):
    """Listen for a later launch asking this copy to come forward. Returns a
    function that stops listening."""
    import secrets
    import socket
    token = secrets.token_hex(16)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    stopped = threading.Event()
    path = DATA_DIR / INSTANCE_FILE
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        write_json_atomic(path, {"port": srv.getsockname()[1], "token": token,
                                 "pid": os.getpid()})
    except OSError:
        pass

    def loop():
        while not stopped.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.settimeout(3)
                    line = conn.recv(200).decode("utf-8", "replace").strip()
                    if line == f"{token} show":
                        on_show()
                        conn.sendall(b"ok\n")
                except OSError:
                    pass

    threading.Thread(target=loop, daemon=True, name="instance").start()

    def stop():
        stopped.set()
        try:    # on Linux close() alone leaves a thread blocked in accept() listening
            srv.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            srv.close()
        except OSError:
            pass
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("token") == token:
                path.unlink()
        except Exception:
            pass
    return stop


# ================================================================ run lock
LOCK_NAME = ".erome_suite.lock"


def pid_alive(pid):
    """Is a process with this id still running? Errs towards 'yes' when it
    cannot tell, because the cost of a wrong 'no' is two downloaders writing
    the same archive at once."""
    if pid <= 0:
        return False
    if sys.platform.startswith("win"):
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            handle = k32.OpenProcess(0x1000, False, pid)   # QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            code = ctypes.c_ulong()
            ok = k32.GetExitCodeProcess(handle, ctypes.byref(code))
            k32.CloseHandle(handle)
            return bool(ok) and code.value == 259          # STILL_ACTIVE
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def pid_started(pid):
    """When the process with this id started (seconds since 1970), or None."""
    try:
        if sys.platform.startswith("win"):
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32")
            k32.OpenProcess.restype = wintypes.HANDLE
            handle = k32.OpenProcess(0x1000, False, pid)
            if not handle:
                return None
            made, *rest = [wintypes.FILETIME() for _ in range(4)]
            ok = k32.GetProcessTimes(wintypes.HANDLE(handle), ctypes.byref(made),
                                     *(ctypes.byref(t) for t in rest))
            k32.CloseHandle(wintypes.HANDLE(handle))
            ticks = (made.dwHighDateTime << 32) + made.dwLowDateTime
            return ticks / 1e7 - 11644473600 if ok else None
        stat = Path(f"/proc/{pid}/stat").read_text()
        ticks = int(stat.rsplit(")", 1)[1].split()[19])
        boot = re.search(r"^btime (\d+)", Path("/proc/stat").read_text(), re.M)
        return int(boot.group(1)) + ticks / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


def foreign_run(out_dir):
    """PID of ANOTHER live process that is downloading into this library
    (the window, or a scheduled run), else None."""
    lines = read_lines(Path(out_dir) / LOCK_NAME)
    try:
        pid = int(lines[0])
    except (IndexError, ValueError):
        return None
    if pid == os.getpid() or not pid_alive(pid):
        return None
    # Left behind by a crash or shutdown, and its number now belongs to a
    # program that started later than the lock was written?
    started = pid_started(pid)
    try:
        if started and started > (Path(out_dir) / LOCK_NAME).stat().st_mtime + 60:
            return None
    except OSError:
        pass
    return pid


class RunLock:
    """One download run per library at a time, across processes. Without it a
    scheduled run and the window could both append to the same state files."""

    def __init__(self, out_dir):
        self.path = Path(out_dir) / LOCK_NAME
        self.held = False

    def acquire(self):
        """Returns None on success, or the PID of the process holding it."""
        other = foreign_run(self.path.parent)
        if other:
            return other
        try:
            self.path.write_text(f"{os.getpid()}\n{datetime.now().isoformat()}\n",
                                 encoding="utf-8")
            self.held = True
        except OSError:
            pass   # read-only or odd filesystem: run unlocked rather than not at all
        return None

    def release(self):
        if self.held:
            self.held = False
            try:
                self.path.unlink()
            except OSError:
                pass


def run_summary(stats, elapsed):
    """One line describing a finished run, shared by the window, the log file
    and the push notification."""
    text = (f"{stats.get('albums_done', 0)} album(s) done, "
            f"{stats.get('files', 0)} file(s), {fmt_bytes(stats.get('bytes', 0))} "
            f"in {fmt_clock(elapsed)}")
    extras = []
    if stats.get("albums_skipped"):
        extras.append(f"{stats['albums_skipped']} skipped")
    if stats.get("albums_failed"):
        extras.append(f"{stats['albums_failed']} album(s) with problems")
    if stats.get("failed"):
        extras.append(f"{stats['failed']} file(s) failed")
    if stats.get("dead"):
        extras.append(f"{stats['dead']} gone from Erome")
    if stats.get("renamed"):
        extras.append(f"{stats['renamed']} video(s) renamed")
    return text + (" (" + ", ".join(extras) + ")" if extras else "")


# Discreet wording: notifications can show on a lock screen or a shared
# computer, so with it on (the default) they carry a plain title and only
# counts: no app name, no site, no album, profile or uploader names.
DISCREET_TITLE = "Downloads"


def notify_title(discreet):
    return DISCREET_TITLE if discreet else APP_NAME


def discreet_done(stats, disk_full=False):
    """The discreet version of a finished run."""
    if disk_full:
        return "Downloads stopped: the disk is full."
    text = f"Downloads finished: {stats.get('files', 0)} new file(s)"
    if stats.get("failed"):
        text += f", {stats['failed']} failed"
    return text + "."


def parse_clock(text):
    """'03:30', '3:30', '15:30', '3:30 pm', '3pm', '12:15 AM' -> 'HH:MM' (24 hour),
    or None when it is not a time of day."""
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?\s*(?:m\.?)?",
                     str(text or "").strip().lower())
    if not m or (m.group(2) is None and not m.group(3)):
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if minute > 59:
        return None
    if m.group(3):
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if m.group(3) == "p" else 0)
    elif hour > 23:
        return None
    return f"{hour:02d}:{minute:02d}"


# ================================================================ login
class LoginError(Exception):
    pass


# Captchas that need a real browser to solve. An image captcha is different:
# that one can simply be shown to the user.
SCRIPT_CAPTCHAS = ("g-recaptcha", "h-captcha", "cf-turnstile", "hcaptcha.com",
                   "recaptcha/api.js", "challenges.cloudflare.com")

# Words that mark a "keep me logged in" checkbox, matched against its name, id
# and label text. Erome's is name="remember", label "Remember Me".
REMEMBER_HINTS = ("remember", "keep me", "keep_me", "stay", "persist")


def bare_session():
    s = use_proxy(requests.Session())
    s.headers.update(HEADERS)
    return s


def cookie_header(session):
    """The session's cookies as one Cookie header string, which is the form
    the rest of the app already knows how to store and reuse."""
    return "; ".join(f"{c.name}={c.value}" for c in session.cookies)


def describe_cookies(session):
    """One entry per Erome cookie: name, lifetime, HttpOnly. Shows at a glance
    whether 'remember me' produced a long-lived login cookie."""
    now, out = time.time(), []
    for c in session.cookies:
        if "erome" not in (c.domain or ""):
            continue
        life = f"{(c.expires - now) / 86400:.0f} days" if c.expires else "browser session"
        if c.has_nonstandard_attr("HttpOnly") or c.has_nonstandard_attr("httponly"):
            life += ", HttpOnly"
        out.append(f"{c.name} ({life})")
    return "; ".join(out) or "no Erome cookies"


def login_state(r):
    """(logged_in, reason) for a response to /user/liked.

    Needs a POSITIVE sign of a login. Merely 'no password box on the page' is
    not enough: a visitor who is bounced from the liked list to the home page
    sees no password box either, and treating that as a login is what made the
    login window close by itself."""
    if r.status_code in (408, 429) or r.status_code >= 500:
        return None, f"HTTP {r.status_code}"      # says nothing about the login
    if r.status_code != 200:
        return False, f"HTTP {r.status_code}"
    path = urlparse(r.url).path.rstrip("/")
    if "login" in path:
        return False, "Erome sent us to its login page"
    soup = BeautifulSoup(r.text, "html.parser")
    title = soup.title.get_text(" ", strip=True).lower() if soup.title else ""
    if "just a moment" in title or "attention required" in title:
        return False, "Cloudflare challenge page"
    if soup.select_one("input[type=password]"):
        return False, "the page shows a login form"
    if soup.select_one("a[href*='logout'], form[action*='logout']"):
        return True, "logout link present"
    if not path.endswith("/user/liked"):
        return False, f"Erome sent us to {path or '/'} instead of the liked list"
    if soup.select_one("a.album-link[href]"):
        return True, "liked albums visible"
    if soup.select_one("a[href*='/login'], a[href*='/register']"):
        return False, "the page offers a login link"
    return True, "the liked list opened (it is empty)"


def check_session(session):
    """(logged_in, reason) for a session, asking Erome's liked list.
    logged_in is None when Erome did not give an answer."""
    try:
        r = session.get(f"{BASE}/user/liked", timeout=20)
    except Exception as e:
        return None, f"request failed: {e}"
    return login_state(r)


def session_logged_in(session):
    """True only when Erome shows clear signs that this session is logged in,
    None when it could not be asked."""
    return check_session(session)[0]


def _label_text(form, inp):
    """The visible label of a form input, via <label for=id> or a wrapping label."""
    lab = form.find("label", attrs={"for": inp["id"]}) if inp.get("id") else None
    lab = lab or inp.find_parent("label")
    return lab.get_text(" ", strip=True) if lab else ""


def fetch_login_form(session):
    """Read Erome's login form as it is right now, rather than assuming its
    field names. Carries every hidden field (the CSRF token) along, finds the
    username and password fields, ticks "remember me", and works out whether
    a captcha is in the way and of which kind.

    Asking for the liked list first lets the site redirect us to wherever its
    login page currently lives."""
    r, pw, problem = None, None, "no password field on the page"
    for url in (f"{BASE}/user/liked", f"{BASE}/user/login", f"{BASE}/login"):
        try:
            r = session.get(url, timeout=20)
        except Exception as e:
            problem = str(e)
            continue
        if r.status_code != 200:
            problem = f"HTTP {r.status_code}"
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        pw = soup.select_one("form input[type=password]")
        if pw is not None:
            break
    if pw is None:
        raise LoginError(f"could not find Erome's login form ({problem})")

    form = pw.find_parent("form")
    fields, user_field, captcha_field, remember_field = {}, None, None, None
    for inp in form.find_all("input"):
        name = inp.get("name")
        kind = (inp.get("type") or "text").lower()
        if not name:
            continue
        if kind == "hidden":
            fields[name] = inp.get("value") or ""
        elif kind == "checkbox":
            hay = f"{name} {inp.get('id') or ''} {_label_text(form, inp)}".lower()
            if any(h in hay for h in REMEMBER_HINTS):   # ask for the long-lived session
                fields[name] = inp.get("value") or "on"
                remember_field = name
        elif kind in ("text", "email"):
            if "captcha" in name.lower():
                captcha_field = name
            elif user_field is None:
                user_field = name
    if not user_field:
        raise LoginError("the login form has no username field I recognize")

    page = r.text.lower()
    blocker = None
    if any(mark in page for mark in SCRIPT_CAPTCHAS):
        blocker = ("Erome's login page uses a script captcha, which only a real "
                   "browser can complete. Log in with Firefox instead.")
    captcha_image = None
    if captcha_field:
        imgs = form.find_all("img") + soup.find_all("img")
        src = next((i.get("src") for i in imgs
                    if "captcha" in (i.get("src") or "").lower()), None)
        if src:
            try:
                captcha_image = session.get(urljoin(r.url, src), timeout=20).content
            except Exception:
                captcha_image = None
    return {
        "url": r.url,
        "action": urljoin(r.url, form.get("action") or r.url),
        "fields": fields,
        "user_field": user_field,
        "pass_field": pw.get("name") or "password",
        "captcha_field": captcha_field,
        "captcha_image": captcha_image,
        "remember_field": remember_field,
        "blocker": blocker,
    }


def submit_login(session, form, user, password, captcha=""):
    """Post the login form. Returns (ok, detail). Success is judged by whether
    the liked list opens afterwards, not by guessing at the response page."""
    data = dict(form["fields"])
    data[form["user_field"]] = user
    data[form["pass_field"]] = password
    if form["captcha_field"]:
        data[form["captcha_field"]] = captcha
    r = session.post(form["action"], data=data, headers={"Referer": form["url"]}, timeout=30)
    if session_logged_in(session):
        return True, ""
    soup = BeautifulSoup(r.text, "html.parser")
    for sel in (".alert-danger", ".alert", ".help-block", ".invalid-feedback", ".error"):
        el = soup.select_one(sel)
        if el and el.get_text(strip=True):
            return False, el.get_text(" ", strip=True)[:200]
    return False, f"Erome did not accept the login (HTTP {r.status_code})"


SECRETS_AVAILABLE = sys.platform.startswith("win")


def _dpapi(data, encrypt):
    """Windows Data Protection API. The result can only be decrypted by the
    same Windows user account on the same PC, so the saved password is useless
    to anyone who copies the config file somewhere else."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("Windows could not protect the data")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def protect_secret(text):
    """Encrypt a password for storage. Returns '' if that is not possible, in
    which case the caller must NOT store it: there is no plain-text fallback."""
    if not SECRETS_AVAILABLE or not text:
        return ""
    try:
        import base64
        return base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")
    except Exception:
        return ""


def unprotect_secret(blob):
    if not SECRETS_AVAILABLE or not blob:
        return ""
    try:
        import base64
        return _dpapi(base64.b64decode(blob), False).decode("utf-8")
    except Exception:
        return ""


def auto_login(user, secret, log):
    """Log in again with the remembered credentials after a session expires.
    Returns a Cookie header string, or None when that is not possible (nothing
    remembered, a captcha in the way, or the site said no)."""
    password = unprotect_secret(secret)
    if not user or not password:
        return None
    session = bare_session()
    try:
        form = fetch_login_form(session)
        if form["blocker"] or form["captcha_field"]:
            log("Automatic login is not possible: Erome's login form asks for a "
                "captcha. Use the Log in button in the app; it opens a browser "
                "window for that.", "warn")
            return None
        ok, detail = submit_login(session, form, user, password)
    except Exception as e:
        log(f"Automatic login failed: {e}", "warn")
        return None
    if not ok:
        log(f"Automatic login was refused: {detail}", "warn")
        return None
    log("The Erome session had expired. Logged in again automatically. "
        f"Cookies: {describe_cookies(session)}", "ok")
    return cookie_header(session)


# ================================================================ browser login
# Erome's login form carries a Cloudflare Turnstile captcha, which a plain HTTP
# client cannot pass. So the Log in button opens a real browser window and only
# watches that browser's cookie jar. It never attaches to the Erome page itself:
# automation hooked into a page is exactly what Turnstile looks for.
LOGIN_PROFILE_DIR = LOCAL_DIR / PROFILE_NAME
BROWSER_LOGIN_TIMEOUT = 600   # seconds to wait for the user to finish logging in
_CDP_BROWSERS = (
    "Microsoft/Edge/Application/msedge.exe",
    "Google/Chrome/Application/chrome.exe",
    "BraveSoftware/Brave-Browser/Application/brave.exe",
    "Chromium/Application/chrome.exe",
)
_MAC_BROWSERS = (
    "Google Chrome.app/Contents/MacOS/Google Chrome",
    "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "Brave Browser.app/Contents/MacOS/Brave Browser",
    "Chromium.app/Contents/MacOS/Chromium",
)
_PATH_BROWSERS = ("msedge", "microsoft-edge", "microsoft-edge-stable", "chrome",
                  "google-chrome", "google-chrome-stable", "brave-browser", "brave",
                  "chromium", "chromium-browser")


def find_cdp_browser():
    """A Chromium-family browser for the login window (Edge, Chrome, Brave or
    Chromium). Edge first on Windows, where every 10/11 PC normally has it."""
    if sys.platform.startswith("win"):
        for rel in _CDP_BROWSERS:
            for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
                base = os.environ.get(env)
                if base and (Path(base) / rel).is_file():
                    return str(Path(base) / rel)
    elif sys.platform == "darwin":
        for apps in (Path("/Applications"), Path.home() / "Applications"):
            for rel in _MAC_BROWSERS:
                if (apps / rel).is_file():
                    return str(apps / rel)
    for name in _PATH_BROWSERS:
        found = shutil.which(name)
        if found:
            return found
    return None


def websocket_available():
    """websocket-client is importable. An unrelated older package is also
    called 'websocket' and lacks create_connection, hence the extra check."""
    try:
        import websocket
    except ImportError:
        return False
    return hasattr(websocket, "create_connection")


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class CdpBrowser:
    """The smallest possible DevTools client: one websocket to the BROWSER
    target, never to a page, so the Erome tab carries no automation hooks."""

    def __init__(self, ws_url):
        import websocket
        try:
            self.ws = websocket.create_connection(ws_url, timeout=15, suppress_origin=True)
        except TypeError:   # websocket-client too old for suppress_origin
            self.ws = websocket.create_connection(ws_url, timeout=15)
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        msg_id = self.n
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        while True:
            reply = json.loads(self.ws.recv())
            if reply.get("id") == msg_id:
                if "error" in reply:
                    err = reply["error"]
                    raise LoginError(f"the browser refused {method}: "
                                     f"{err.get('message', err) if isinstance(err, dict) else err}")
                return reply.get("result") or {}

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


def _on_login_page(cdp):
    """Is any tab in the login window still on Erome's login page? Asked of
    the browser target, which lists its tabs without attaching to them."""
    try:
        infos = cdp.call("Target.getTargets").get("targetInfos") or []
    except Exception:
        return True     # unknown: assume still logging in
    pages = [i for i in infos if i.get("type") == "page"]
    return any("login" in (i.get("url") or "") for i in pages) or not pages


def _cookies_to_session(cookies):
    """A requests session holding the browser's Erome cookies, lifetimes and
    HttpOnly flags included, so describe_cookies() can report them."""
    s = bare_session()
    for c in cookies:
        exp = c.get("expires")
        s.cookies.set(c["name"], c["value"], domain=c.get("domain") or COOKIE_DOMAIN,
                      path=c.get("path") or "/", secure=bool(c.get("secure")),
                      expires=int(exp) if exp and exp > 0 else None,
                      rest={"HttpOnly": None} if c.get("httpOnly") else {})
    return s


def browser_login(log, stop, timeout=BROWSER_LOGIN_TIMEOUT, info=None):
    """Open Erome's login page in a real browser window with its own profile,
    wait for the user to log in there, and return (cookie_header, cookie_report).
    If info is a dict, info["user_agent"] is set to that browser's own ID.

    The profile in LOGIN_PROFILE_DIR persists, so Remember Me survives and a
    later login is usually instant. Raises LoginError on failure and
    InterruptedError when stop is set. The window is closed again either way."""
    exe = find_cdp_browser()
    if not exe:
        raise LoginError("no Edge, Chrome or Brave found to open the login window in")
    LOGIN_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    proc = subprocess.Popen([
        exe, f"--remote-debugging-port={port}", f"--user-data-dir={LOGIN_PROFILE_DIR}",
        # lets this app's own DevTools client connect even if it sends an
        # Origin header; scoped to the control port itself, nothing wider
        f"--remote-allow-origins=http://127.0.0.1:{port}",
        "--no-first-run", "--no-default-browser-check", "--new-window",
        *([f"--proxy-server={proxy_for_browser()}"] if proxy_for_browser() else []),
        f"{BASE}/user/login"])
    local = requests.Session()
    local.trust_env = False        # never send the control-port request through a proxy
    cdp = None
    try:
        ws_url, deadline = None, time.monotonic() + 30
        while not ws_url:
            try:
                ws_url = local.get(f"http://127.0.0.1:{port}/json/version",
                                   timeout=2).json().get("webSocketDebuggerUrl")
            except (requests.RequestException, ValueError):
                ws_url = None
            if ws_url:
                break
            if time.monotonic() > deadline:
                raise LoginError("the browser did not open its control port. If a login "
                                 "window from an earlier try is still open, close it and "
                                 "try again.")
            if stop.wait(0.5):
                raise InterruptedError
        cdp = CdpBrowser(ws_url)
        if info is not None:
            try:
                info["user_agent"] = cdp.call("Browser.getVersion").get("userAgent") or ""
            except Exception:
                info["user_agent"] = ""
        log("Login window open. Waiting for you to log in there...", "dim")
        first_sid, tested, end = None, None, time.monotonic() + timeout
        while True:
            try:
                cookies = cdp.call("Storage.getCookies").get("cookies") or []
            except LoginError:
                raise
            except Exception:
                cdp.close()
                cdp = None      # the connection went away with the window
                raise LoginError("the login window was closed before the login finished")
            mine = [c for c in cookies if "erome" in (c.get("domain") or "")]
            sid = next((c.get("value") for c in mine if c.get("name") == "erome_session"),
                       None)
            if sid and first_sid is None:
                first_sid = sid     # the visitor session Erome hands out before login
            # Erome names it erome_remember_<hash>; stock Laravel uses remember_web_<hash>
            remembered = any("remember" in (c.get("name") or "").lower() for c in mine)
            # Erome sets a session cookie for every visitor, so its mere presence
            # proves nothing. A login replaces it (the session is regenerated) and,
            # with Remember Me, adds a remember_* cookie; leaving the login page
            # also counts. Only then is it worth asking Erome, and only once per
            # distinct state, which keeps the checks to a handful.
            left = sid is not None and not _on_login_page(cdp)
            key = (sid, remembered, left)
            if sid and (sid != first_sid or remembered or left) and key != tested:
                tested = key
                session = _cookies_to_session(mine)
                ok, why = check_session(session)
                log(f"Checked the login: {why}.", "dim")
                if ok:
                    return cookie_header(session), describe_cookies(session)
            if time.monotonic() > end:
                raise LoginError(f"no login within {timeout // 60} minutes")
            if stop.wait(2):
                raise InterruptedError
    finally:
        if cdp is not None:
            try:
                cdp.call("Browser.close")   # a clean exit, so the profile keeps its cookies
            except Exception:
                pass
            cdp.close()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.terminate()


# ================================================================ scheduled run
def split_words(text):
    """'beach, Road Trip ,' -> ['beach', 'road trip']: lower-cased, no blanks."""
    return [w for w in (part.strip().lower() for part in str(text or "").split(",")) if w]


def filter_signature(o):
    """Identifies the content filter an album was judged by, so 'nothing
    matched last time' is only trusted while the filter is still the same.
    Stays in the old short form until one of the newer filters is used."""
    sig = f"{o['media_filter']}|{o['min_video_sec']}"
    extra = (o.get("max_video_sec", 0), ",".join(o.get("skip_words") or []),
             ",".join(o.get("only_words") or []))
    return sig if extra == (0, "", "") else sig + "|" + "|".join(str(x) for x in extra)


def filter_changed_albums(out_dir, signature):
    """Album ids a different content filter than this one skipped entirely,
    or left files out of."""
    out = set()
    for name in (FILTERED_NAME, TRIMMED_NAME):
        for aid, sig in load_info(Path(out_dir) / name).items():
            if sig != signature:
                out.add(aid)
    return out


def album_word_filter(o, title, uploader):
    """Why this album is skipped by the word filters, or '' when it is wanted.
    Words are matched anywhere in the title or the uploader's name."""
    text = f"{title or ''}\n{uploader or ''}".lower()
    for w in o.get("skip_words") or []:
        if w in text:
            return f"title or uploader contains '{w}'"
    only = o.get("only_words") or []
    if only and not any(w in text for w in only):
        return "title and uploader contain none of the wanted words"
    return ""


TASK_NAME = "erome-suite-run"
OLD_TASK_NAME = "Erome Suite scheduled run"   # up to 5.5.0
RUN_LOG = "erome_suite_run.log"


def opts_from_config(cfg, out_dir):
    """Worker options straight from the saved settings, for runs with no window."""
    def num(key, default, cast, lo, hi=None):
        try:
            val = cast(cfg.get(key, default))
        except (TypeError, ValueError):
            val = default
        val = max(lo, val)
        return min(hi, val) if hi is not None else val
    return {
        "out_dir": str(out_dir),
        "media_filter": cfg.get("media_filter", "all"),
        "min_video_sec": num("min_video_sec", 0, int, 0),
        "max_video_sec": num("max_video_sec", 0, int, 0),
        "skip_words": split_words(cfg.get("skip_words")),
        "only_words": split_words(cfg.get("only_words")),
        "rescan": False,
        "path_template": (cfg.get("path_template") or DEFAULT_TEMPLATE).strip(),
        "parallel": num("parallel", 1, int, 1, 4),
        "file_delay": num("file_delay", FILE_DELAY, float, 0),
        "album_delay": num("album_delay", ALBUM_DELAY, float, 0),
        "speed_limit": int(num("speed_limit_mbps", 0, float, 0) * (1 << 20)),
        "cookie": cfg.get("saved_cookie", ""),
        "browser": cfg.get("browser", "firefox"),
        "auto_rename": bool(cfg.get("auto_rename", False)),
    }


class RunLogFile:
    """Plain log file for runs with no window. Kept to a sensible size."""

    def __init__(self, out_dir):
        self.path = Path(out_dir) / RUN_LOG
        try:
            if self.path.exists() and self.path.stat().st_size > (2 << 20):
                self.path.replace(self.path.with_name(RUN_LOG + ".old"))
        except OSError:
            pass

    def __call__(self, msg, level="info"):
        tag = {"error": "ERROR", "warn": "WARN "}.get(level, "     ")
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {tag}  {msg}"
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        if sys.stdout is not None:
            try:
                print(line, flush=True)
            except Exception:
                pass


RUN_LOG_LINE = re.compile(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)  (ERROR|WARN |     )  (.*)$")
RUN_LOG_START = "scheduled run starting"
RUN_LOG_ENDS = ("Scheduled run finished", "Disk full, run stopped", "Nothing new to download",
                "Skipping this run", "Interrupted")


def read_run_log(path, offset, limit=400):
    """Lines scheduled runs added to the run log after byte `offset`, as
    (date, time, message, level). Returns (lines, new offset). Only whole
    lines are read; a log that got smaller was rotated, so it is read from
    the start."""
    try:
        size = Path(path).stat().st_size
    except OSError:
        return [], 0
    if not 0 <= offset <= size:
        offset = 0
    if offset == size:
        return [], size
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read(size - offset)
    except OSError:
        return [], offset
    end = data.rfind(b"\n")
    if end < 0:
        return [], offset
    data = data[:end + 1]
    lines = []
    for raw in data.decode("utf-8", "replace").splitlines():
        m = RUN_LOG_LINE.match(raw)
        if m:
            level = {"ERROR": "error", "WARN ": "warn"}.get(m.group(3), "info")
            lines.append((m.group(1), m.group(2), m.group(4), level))
    return lines[-limit:], offset + len(data)


def headless_run(no_liked=False, no_watchlist=False, no_queue=False):
    """Everything the window would do for a routine top-up, with no window:
    the saved queue, new albums from your liked list, new albums from the
    watchlist. Meant for Windows Task Scheduler. Returns a process exit code."""
    install_crash_hooks()
    try:
        cfg = read_config()
    except ConfigUnreadable:
        return 2
    set_user_agent(cfg.get("cookie_user_agent"))
    set_proxy(cfg.get("proxy"))
    out = (cfg.get("out_dir") or "").strip()
    if not out:
        return 2
    out_dir = Path(out)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return 2
    log = RunLogFile(out_dir)
    dim = lambda m, level="info": log(m, level)   # noqa: E731
    log(f"{APP_NAME} {VERSION} scheduled run starting. Library: {out_dir}")

    other = foreign_run(out_dir)
    if other:
        log(f"Another {APP_NAME} download (process {other}) is already running on this "
            f"library. Skipping this run.", "warn")
        return 0

    stop = threading.Event()
    completed = set(read_lines(out_dir / COMPLETED_NAME)) - filter_changed_albums(
        out_dir, filter_signature(opts_from_config(cfg, out_dir)))
    left_out = left_out_albums(out_dir, filter_signature(opts_from_config(cfg, out_dir)))
    fresh = lambda found: [u for u in found if album_id_of(u) not in completed   # noqa: E731
                           and album_id_of(u) not in left_out]
    skipped = lambda found: sum(1 for u in found if album_id_of(u) in left_out   # noqa: E731
                                and album_id_of(u) not in completed)
    left_note = lambda found: (f", {skipped(found)} left out" if skipped(found)   # noqa: E731
                               else "")
    urls, problems = [], []

    if not no_queue:
        for item in cfg.get("queue") or []:
            if isinstance(item, (list, tuple)) and item and album_id_of(item[0]):
                urls.append(album_url_for(album_id_of(item[0])))
        if urls:
            log(f"Saved queue: {len(urls)} album(s).")

    if not no_liked:
        cookie = cfg.get("saved_cookie", "")
        session = make_session(True, cookie, cfg.get("browser", "firefox"), log=dim)
        found = fetch_liked_albums(session, out_dir, dim, stop)
        state = True if found else session_logged_in(session)
        if state is None:
            log("Liked list skipped: Erome did not answer. The next run tries again.", "warn")
        elif not state:
            new_cookie = auto_login(cfg.get("login_user", ""), cfg.get("login_secret", ""), log)
            if new_cookie:
                change_config(lambda c: c.update(saved_cookie=new_cookie))
                session = make_session(False, new_cookie, log=dim)
                found = fetch_liked_albums(session, out_dir, dim, stop)
            else:
                problems.append("Erome login has expired, open the app and log in")
                log("Liked list skipped: not logged in.", "warn")
        if found:
            new = fresh(found)
            urls += new
            log(f"Liked albums: {len(found)} found, {len(new)} not downloaded yet"
                f"{left_note(found)}.")

    watch = cfg.get("watchlist") or {}
    if not no_watchlist and watch:
        session = make_session(False, "", log=dim)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        results = {}
        for name in sorted(watch, key=str.lower):
            unread = []
            found = fetch_listing_albums(session, f"{BASE}/{name}", dim, stop, unread)
            if found:
                new = fresh(found)
                urls += new
                if not unread:
                    results[name] = {"known": len(found), "new": len(new), "checked": stamp}
                log(f"Profile '{name}': {len(found)} found, {len(new)} not downloaded "
                    f"yet{left_note(found)}.")
        if results:
            def note_results(c):
                for name, info in results.items():
                    if name in (c.get("watchlist") or {}):
                        c["watchlist"][name].update(info)
            change_config(note_results)

    # Watched albums: looked at again every run, for files added since.
    watched = cfg.get("watched_albums") or {}
    watched_ids = set()
    if not no_watchlist and watched:
        days = int(cfg.get("album_watch_days") or 0)
        expired = set(expired_watched(watched, days))
        if expired:
            for aid in expired:
                log(f"Stopped watching '{watched_label(aid, watched.get(aid))}': no new files "
                    f"for {days} days.")

            def drop_expired(c):
                for aid in expired:
                    (c.get("watched_albums") or {}).pop(aid, None)
            change_config(drop_expired)
        watched_ids = set(watched) - expired
        urls += [album_url_for(aid) for aid in sorted(watched_ids)]
        if watched_ids:
            log(f"Watched albums: {len(watched_ids)} to look at again.")

    urls = list(dict.fromkeys(urls))
    discreet = bool(cfg.get("discreet_notify", True))
    title = notify_title(discreet)
    ntfy = (cfg.get("ntfy_url") or "").strip()
    if not urls:
        log("Nothing new to download.")
        if problems and ntfy:
            _sent, bad = send_notifications(
                ntfy, title, "Scheduled run: something needs a look. Open the app for details."
                if discreet else "Scheduled run: " + "; ".join(problems) + ".")
            for b in bad:
                log(f"Notification not sent to {b}.", "warn")
        return 0

    log(f"Downloading {len(urls)} album(s).")
    events = queue.Queue()
    opts = opts_from_config(cfg, out_dir)
    opts["rescan_ids"] = watched_ids
    worker = Worker(events, urls, opts)
    checked = {}     # watched album id -> (state, text, extra)
    started = time.monotonic()
    worker.start()
    finished, done_urls = None, set()
    try:
        while finished is None:
            try:
                item = events.get(timeout=1.0)
            except queue.Empty:
                if not worker.is_alive():
                    break
                continue
            kind = item[0]
            if kind == "log":
                log(item[1], item[2] if len(item) > 2 else "info")
            elif kind == "album" and item[2] != "active":
                _k, url, state, text, extra = item
                log(f"{state.upper():8} {extra.get('title') or url}: {text}",
                    "warn" if state in ("failed", "partial") else "info")
                if state in ("done", "skipped"):
                    done_urls.add(url)
                aid = album_id_of(url)
                if aid in watched_ids and state not in ("queued", "stopped"):
                    checked[aid] = (state, text, extra)
            elif kind == "done":
                finished = item
    except KeyboardInterrupt:
        worker.ctl.stop.set()
        worker.join(30)
        log("Interrupted.", "warn")
        return 1

    stats = finished[1] if finished else worker.stats
    summary = run_summary(stats, time.monotonic() - started)
    head = "Disk full, run stopped" if (finished and finished[3]) else "Scheduled run finished"
    log(f"{head}: {summary}.", "warn" if stats.get("failed") else "info")

    # albums that finished no longer belong in the saved queue
    def drop_finished(c):
        c["queue"] = [item for item in (c.get("queue") or [])
                      if not (isinstance(item, (list, tuple)) and item
                              and album_url_for(album_id_of(item[0]) or "") in done_urls)]
    change_config(drop_finished)

    news = []
    if checked:
        def note_checks(c):
            wa, stamp = c.get("watched_albums") or {}, watch_stamp()
            for aid, (state, text, extra) in checked.items():
                if aid in wa:
                    n = record_album_check(wa[aid], state, text, extra, stamp)
                    if n:
                        news.append(f"{watched_label(aid, wa[aid])} ({n})")
        change_config(note_checks)
        if news:
            log("New files in watched albums: " + ", ".join(news) + ".")

    if ntfy and (stats.get("files") or stats.get("failed") or problems):
        if discreet:
            message = (discreet_done(stats, bool(finished and finished[3]))
                       + (" Something needs a look; open the app for details."
                          if problems else ""))
        else:
            message = (f"{head}: {summary}."
                       + (" New files in watched albums: " + ", ".join(news) + "." if news else "")
                       + (" Also: " + "; ".join(problems) + "." if problems else ""))
        _sent, bad = send_notifications(ntfy, title, message)
        for b in bad:
            log(f"Notification not sent to {b}.", "warn")
    return 0


def headless_command():
    """argv that runs this app with no window. A build is its own executable.
    A script prefers pythonw.exe so the scheduled task never flashes a console."""
    if APPIMAGE:
        return [APPIMAGE]
    if FROZEN:
        return [sys.executable]
    exe = Path(sys.executable or "pythonw")
    if exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")
    return [str(exe), os.path.abspath(__file__)]


def rename_old_task():
    """Windows: a daily run made by version 5.5.0 or older is named with
    spaces. Make the same task under the new name, then delete the old one.
    Checked once; the old task keeps working if anything here fails."""
    if not sys.platform.startswith("win"):
        return
    try:
        cfg = read_config()
    except ConfigUnreadable:
        return
    if cfg.get("task_renamed"):
        return
    code, _out = schtasks("/Query", "/TN", OLD_TASK_NAME)
    when = cfg.get("schedule_time")
    if code == 0 and when:
        command = " ".join(f'"{a}"' for a in headless_command()) + " --run"
        made, _out = schtasks("/Create", "/F", "/SC", "DAILY", "/ST", when,
                              "/TN", TASK_NAME, "/TR", command)
        if made != 0:
            return   # try again next launch
        schtasks("/Delete", "/F", "/TN", OLD_TASK_NAME)
    elif code == 0:
        return   # no saved time to copy: leave it, the user can remake it
    change_config(lambda c: c.update(task_renamed=True))


def schtasks(*args):
    """Run Windows' schtasks. Returns (exit code, combined output)."""
    try:
        proc = subprocess.run(["schtasks", *args], capture_output=True, text=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return 1, str(e)
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


# ---- macOS and Linux: the same daily run, with each system's own scheduler
LAUNCHD_LABEL = "local.erome-suite.run"
SYSTEMD_UNIT = "erome-suite-run"
CRON_MARK = "# erome-suite scheduled run"


def _run(cmd, stdin_text=None):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, input=stdin_text,
                              timeout=30)
    except Exception as e:
        return 1, str(e)
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip()


def launchd_plist_path():
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def launchd_plist(argv, hour, minute):
    import plistlib
    return plistlib.dumps({
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": list(argv),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "ProcessType": "Background",
        "StandardOutPath": "/dev/null", "StandardErrorPath": "/dev/null",
    })


def systemd_dir():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"


def systemd_quote(arg):
    """One ExecStart word, quoted the way systemd reads it."""
    return '"' + str(arg).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def systemd_units(argv, hour, minute):
    service = ("[Unit]\nDescription=Erome Suite scheduled run\n\n[Service]\nType=oneshot\n"
               "ExecStart=" + " ".join(systemd_quote(a) for a in argv) + "\n")
    timer = ("[Unit]\nDescription=Erome Suite scheduled run, daily\n\n[Timer]\n"
             f"OnCalendar=*-*-* {hour:02d}:{minute:02d}:00\nPersistent=true\n\n"
             "[Install]\nWantedBy=timers.target\n")
    return service, timer


def cron_line(argv, hour, minute):
    import shlex
    cmd = " ".join(shlex.quote(str(a)) for a in argv).replace("%", "\\%")
    return f"{minute} {hour} * * * {cmd} >/dev/null 2>&1 {CRON_MARK}"


def systemd_user_ok():
    return bool(shutil.which("systemctl")) and \
        _run(["systemctl", "--user", "show-environment"])[0] == 0


def schedule_install(when, argv):
    """Run argv every day at when ('HH:MM') on macOS or Linux. Returns
    (ok, how, detail): how names the mechanism, for the log."""
    hour, minute = (int(x) for x in when.split(":"))
    if sys.platform == "darwin":
        path = launchd_plist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        uid = os.getuid()
        _run(["launchctl", "bootout", f"gui/{uid}/{LAUNCHD_LABEL}"])   # replace an old one
        path.write_bytes(launchd_plist(argv, hour, minute))
        code, out = _run(["launchctl", "bootstrap", f"gui/{uid}", str(path)])
        if code != 0:   # older macOS
            code, out = _run(["launchctl", "load", "-w", str(path)])
        return code == 0, "launchd", out
    if systemd_user_ok():
        d = systemd_dir()
        d.mkdir(parents=True, exist_ok=True)
        service, timer = systemd_units(argv, hour, minute)
        (d / f"{SYSTEMD_UNIT}.service").write_text(service, encoding="utf-8")
        (d / f"{SYSTEMD_UNIT}.timer").write_text(timer, encoding="utf-8")
        _run(["systemctl", "--user", "daemon-reload"])
        code, out = _run(["systemctl", "--user", "enable", "--now", f"{SYSTEMD_UNIT}.timer"])
        return code == 0, "a systemd timer", out
    if shutil.which("crontab"):
        _code, old = _run(["crontab", "-l"])
        lines = [l for l in (old.splitlines() if _code == 0 else []) if CRON_MARK not in l]
        lines.append(cron_line(argv, hour, minute))
        code, out = _run(["crontab", "-"], "\n".join(lines) + "\n")
        return code == 0, "cron", out
    return False, "", "this system has neither systemd user timers nor cron"


def schedule_uninstall():
    """Undo schedule_install. Returns (removed_something, detail)."""
    if sys.platform == "darwin":
        path = launchd_plist_path()
        _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LAUNCHD_LABEL}"])
        if path.exists():
            path.unlink()
            return True, ""
        return False, "no scheduled run found"
    removed = False
    d = systemd_dir()
    if (d / f"{SYSTEMD_UNIT}.timer").exists():
        if shutil.which("systemctl"):
            _run(["systemctl", "--user", "disable", "--now", f"{SYSTEMD_UNIT}.timer"])
        for ext in ("timer", "service"):
            try:
                (d / f"{SYSTEMD_UNIT}.{ext}").unlink()
                removed = True
            except OSError:
                pass
        if shutil.which("systemctl"):
            _run(["systemctl", "--user", "daemon-reload"])
    if shutil.which("crontab"):
        code, old = _run(["crontab", "-l"])
        if code == 0 and CRON_MARK in old:
            kept = [l for l in old.splitlines() if CRON_MARK not in l]
            _run(["crontab", "-"], "\n".join(kept) + ("\n" if kept else ""))
            removed = True
    return removed, "" if removed else "no scheduled run found"


# ================================================================ GUI
def uploader_totals(albums):
    """Library albums grouped by uploader, whatever the capitals: one row per
    uploader with the number of albums, files, bytes, missing files and the
    latest download date."""
    rows = {}
    for a in albums:
        name = a["uploader"] or ""
        r = rows.setdefault(name.lower(), {"uploader": name, "albums": 0, "files": 0,
                                           "size": 0, "missing": 0, "date": ""})
        r["albums"] += 1
        r["files"] += a["present"]
        r["size"] += a["size"]
        r["missing"] += len(a["missing"])
        r["date"] = max(r["date"], a["date"] or "")
    return list(rows.values())


FINISHED_STATES = {"done", "skipped"}
RETRY_STATES = {"queued", "stopped", "failed", "partial"}
LIB_FILTERS = ["All albums", "Missing files", "Complete", "Has files gone from Erome",
               "Watched for new files", "Deleted from Erome"]
SETTINGS_PAGES = ["Downloads", "Background", "Notifications", "Login", "App"]
# Library sort menu: label, column, largest/latest first
LIB_SORTS = [
    ("Newest first", "date", True),
    ("Oldest first", "date", False),
    ("Biggest first", "size", True),
    ("Smallest first", "size", False),
    ("Most files", "files", True),
    ("Fewest files", "files", False),
    ("Title A to Z", "title", False),
    ("Title Z to A", "title", True),
    ("Uploader A to Z", "uploader", False),
    ("Missing files first", "status", True),
    ("Deleted from Erome first", "gone", True),
]
MAX_LOG_LINES = 4000
MAX_TREE_ROWS = 3000


def _s(widget, style):
    """Give a ttk widget one of this app's own styles (Muted.TLabel,
    Ghost.TButton...). Goes straight to Tk on purpose: ttkbootstrap 1.x
    rewrites any style name it does not recognize when it is passed through
    the normal constructor, silently turning it back into the default."""
    widget.tk.call(widget._w, "configure", "-style", style)
    return widget


class ScrollArea(ttk.Frame):
    """A tab body that scrolls when the window is too short for it: large
    system fonts, or Windows display scaling at 125% or 150%, make the
    Settings and Tools tabs taller than the window. The scrollbar only shows
    when it is actually needed. Put content in .body."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.body = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._sync)

    def _sync(self, _event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        need = self.body.winfo_reqheight()
        self.canvas.itemconfigure(self._win, width=width)
        self.canvas.configure(scrollregion=(0, 0, width, max(need, height)))
        if need > height + 1:
            if not self.vbar.winfo_ismapped():
                self.vbar.pack(side="right", fill="y", before=self.canvas)
        elif self.vbar.winfo_ismapped():
            self.vbar.pack_forget()
            self.canvas.yview_moveto(0)

    def scroll(self, units):
        if self.vbar.winfo_ismapped():
            self.canvas.yview_scroll(units, "units")


class LibraryGrid(ttk.Frame):
    """The Library as a grid of album covers. Drawn on one canvas, and only
    the rows on screen are drawn, so a library of thousands stays quick.
    Thumbnails are made on background threads and cached on disk. The list
    view's selection is the single source of truth: the grid reads and sets
    it, so every Library button works the same in both views."""

    TW, TH = THUMB_SIZE
    GAP = 14
    TEXT_H = 44

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self._yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="left", fill="y")
        self.albums = []
        self.cols = 1
        self.photos = {}            # thumbnail path -> PhotoImage (kept so Tk shows it)
        self.thumb_of = {}          # album id -> cached thumbnail path, or None = none
        self.pending = set()
        self.pool = None
        self.epoch = 0
        self.anchor = None
        self.preview = None         # the album cycling under the mouse: {"aid", "frames", "n"}
        self.preview_photos = {}
        self.preview_pool = None
        self.preview_token = 0      # changes whenever a preview starts or stops
        self._hover_aid = None
        self._hover_job = None
        self._tick_job = None
        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Leave>", lambda e: self._hover(None))
        self.canvas.bind("<Configure>", lambda e: self.redraw(relayout=True))
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Control-Button-1>", lambda e: self._click(e, toggle=True))
        self.canvas.bind("<Shift-Button-1>", lambda e: self._click(e, extend=True))
        self.canvas.bind("<Double-1>", lambda e: self.app.lib_play())
        for seq in ("<Button-3>", "<Button-2>" if sys.platform == "darwin" else "<Button-3>"):
            self.canvas.bind(seq, self._menu)

    # ---- data
    def set_albums(self, albums):
        self.albums = albums
        self.anchor = None      # a position in the old list
        self.epoch += 1
        self.pending.clear()
        self.stop_preview(redraw=False)
        self.redraw(relayout=True)

    def selected(self):
        out = set()
        for iid in self.app.lib_tree.selection():
            try:
                out.add(int(iid))
            except ValueError:
                pass
        return out

    def _select(self, indices):
        self.app.lib_tree.selection_set([str(i) for i in sorted(indices)])
        self.redraw()

    # ---- geometry
    def _cell(self):
        return self.TW + self.GAP, self.TH + self.TEXT_H + self.GAP

    def _index_at(self, x, y):
        cw, ch = self._cell()
        x, y = self.canvas.canvasx(x) - self.GAP, self.canvas.canvasy(y) - self.GAP
        col, row = int(x // cw), int(y // ch)
        if x < 0 or y < 0 or col >= self.cols or x - col * cw > self.TW \
                or y - row * ch > self.TH + self.TEXT_H:
            return None
        i = row * self.cols + col
        return i if i < len(self.albums) else None

    def _yview(self, *args):
        self.canvas.yview(*args)
        self.stop_preview(redraw=False)   # another cover is under the mouse now
        self.redraw()

    def scroll(self, units):
        self.canvas.yview_scroll(units, "units")
        self.stop_preview(redraw=False)
        self.redraw()

    # ---- drawing
    def redraw(self, relayout=False):
        c = self.canvas
        pal = self.app.pal or {}
        cw, ch = self._cell()
        width = max(c.winfo_width(), cw)
        if relayout:
            self.cols = max(1, (width - self.GAP) // cw)
            rows = -(-len(self.albums) // self.cols)
            c.configure(scrollregion=(0, 0, width, self.GAP + rows * ch),
                        yscrollincrement=ch // 4, background=pal.get("bg", "#222"))
        c.delete("tile")
        top = c.canvasy(0)
        first = max(0, int((top - self.GAP) // ch)) * self.cols
        last = min(len(self.albums), (int((top + c.winfo_height()) // ch) + 2) * self.cols)
        sel = self.selected()
        font = tkfont.nametofont("TkDefaultFont")
        small = (font.actual("family"), max(8, abs(int(font.actual("size"))) - 1))
        for i in range(first, last):
            self._draw_tile(i, sel, font, small, pal)
        # get the next screenful ready too, so scrolling finds them done
        for i in range(last, min(len(self.albums), last + self.cols * 3)):
            self._want(self.albums[i])
        if not self.albums:
            c.create_text(width // 2, 60, text="No albums to show.", tags="tile",
                          fill=pal.get("muted", "#999"))

    def _fit(self, text, font, width):
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "...") > width:
            text = text[:-1]
        return text + "..."

    def _draw_tile(self, i, sel, font, small, pal):
        a = self.albums[i]
        c = self.canvas
        cw, ch = self._cell()
        x = self.GAP + (i % self.cols) * cw
        y = self.GAP + (i // self.cols) * ch
        chosen = i in sel
        if chosen:
            c.create_rectangle(x - 5, y - 5, x + self.TW + 5, y + self.TH + self.TEXT_H + 1,
                               fill=pal.get("selectbg", "#375a7f"), outline="", tags="tile")
        photo = self._photo_for(a)
        shown = self._preview_photo(a)
        if shown is not None:
            photo = shown
        if photo is not None:
            c.create_image(x, y, image=photo, anchor="nw", tags="tile")
        else:
            c.create_rectangle(x, y, x + self.TW, y + self.TH, fill=pal.get("inputbg", "#333"),
                               outline=pal.get("line", "#555"), tags="tile")
            letter = (a["title"].strip()[:1] or "?").upper()
            c.create_text(x + self.TW // 2, y + self.TH // 2 - 8, text=letter,
                          font=(font.actual("family"), 34, "bold"),
                          fill=pal.get("faint", "#777"), tags="tile")
            c.create_text(x + self.TW // 2, y + self.TH - 18, tags="tile",
                          text="loading..." if a["id"] in self.pending else "no picture",
                          font=small, fill=pal.get("muted", "#999"))
        badges = []                   # top left, one under the other
        if a["missing"]:
            badges.append(("missing", pal.get("warn", "#f39c12"), "#000000"))
        if a.get("gone"):
            badges.append(("deleted from Erome", pal.get("error", "#e74c3c"), "#ffffff"))
        elif a["dead"]:
            badges.append((f"{a['dead']} file(s) gone from Erome",
                           "#5d646e", "#ffffff"))
        for n, (text, bg, fg_) in enumerate(badges):
            top = y + 6 + n * 24
            c.create_rectangle(x + 6, top, x + 6 + font.measure(f" {text} ") + 6, top + 20,
                               fill=bg, outline="", tags="tile")
            c.create_text(x + 12, top + 10, text=text, anchor="w", font=small,
                          fill=fg_, tags="tile")
        right = x + self.TW - 6       # top right: file count, then "watched" left of it
        count = str(a["present"])
        w = font.measure(f" {count} ") + 6
        c.create_rectangle(right - w, y + 6, right, y + 26,
                           fill="#000000", outline="", tags=("tile", "count"))
        c.create_text(right - w // 2, y + 16, text=count, anchor="center",
                      font=small, fill="#ffffff", tags=("tile", "count"))
        right -= w + 4
        if a["id"] in self.app.watched_albums:
            w = font.measure(" watched ") + 6
            c.create_rectangle(right - w, y + 6, right, y + 26,
                               fill=pal.get("info", "#3498db"), outline="", tags="tile")
            c.create_text(right - w + 6, y + 16, text="watched", anchor="w",
                          font=small, fill="#ffffff", tags="tile")
        if shown is not None:         # bottom edge: one mark per picture, like on Erome
            total = len(self.preview["frames"])
            seg = (self.TW - 12) / total
            for k in range(total):
                left = x + 6 + k * seg
                c.create_rectangle(left, y + self.TH - 9, left + seg - 2, y + self.TH - 5,
                                   fill="#ffffff" if k == self.preview["n"] else "#6b6b6b",
                                   outline="#000000", tags=("tile", "pvbar"))
        fg = "#ffffff" if chosen else pal.get("fg", "#eee")
        c.create_text(x, y + self.TH + 6, anchor="nw", tags="tile", font=font, fill=fg,
                      text=self._fit(a["title"], font, self.TW))
        sub = f"{a['uploader']}  ·  {a['present']} file(s)" if a["uploader"] \
            else f"{a['present']} file(s)"
        c.create_text(x, y + self.TH + 25, anchor="nw", tags="tile", font=small,
                      fill="#ffffff" if chosen else pal.get("muted", "#999"),
                      text=self._fit(sub, tkfont.Font(font=small), self.TW))

    # ---- thumbnails
    def _photo_for(self, album):
        path = self.thumb_of.get(album["id"])
        if path is None:
            self._want(album)
            return None
        photo = self.photos.get(path)
        if photo is None:
            try:
                from PIL import Image, ImageTk
                with Image.open(path) as img:
                    photo = ImageTk.PhotoImage(img.copy(), master=self.canvas)
            except Exception:
                self.thumb_of[album["id"]] = None
                return None
            self.photos[path] = photo
            if len(self.photos) > 500:       # plenty for a few screens; drop the oldest
                for old in list(self.photos)[:100]:
                    self.photos.pop(old, None)
        return photo

    def _want(self, album):
        aid = album["id"]
        if aid in self.thumb_of or aid in self.pending:
            return
        self.pending.add(aid)
        if self.pool is None:
            self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="thumbs")
        epoch, q = self.epoch, self.app.q

        def job():
            path = make_thumbnail(album)
            q.put(("call", self._ready, (aid, path, epoch)))
        self.pool.submit(job)

    def _ready(self, aid, path, epoch):
        self.pending.discard(aid)
        self.thumb_of[aid] = path            # None means: no picture for this one
        if epoch == self.epoch and self.winfo_ismapped():
            self.redraw()

    def retry_thumbnails(self):
        """Covers that could not be made get another chance (offline, busy)."""
        self.thumb_of = {k: v for k, v in self.thumb_of.items() if v}

    def close(self):
        self.stop_preview(redraw=False)
        for pool in (self.pool, self.preview_pool):
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)

    # ---- hover preview: rest the mouse on a cover and it cycles through the album
    def _motion(self, event):
        i = self._index_at(event.x, event.y)
        self._hover(self.albums[i] if i is not None else None)

    def _hover(self, album):
        aid = album["id"] if album else None
        if aid == self._hover_aid:
            return
        self.stop_preview()
        self._hover_aid = aid
        if album is not None and self.app.cover_preview:
            self._hover_job = self.after(PREVIEW_WAIT_MS, lambda: self.start_preview(album))

    def stop_preview(self, redraw=True):
        for name in ("_hover_job", "_tick_job"):
            job = getattr(self, name)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, name, None)
        self._hover_aid = None
        was_on = self.preview is not None
        self.preview = None
        self.preview_token += 1          # a job still making pictures stops at the next one
        self.preview_photos.clear()
        if was_on and redraw:
            self.redraw()

    def start_preview(self, album):
        self._hover_job = None
        self.preview_token += 1
        token = self.preview_token
        self.preview = {"aid": album["id"], "frames": [], "n": 0}
        if self.preview_pool is None:
            self.preview_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="preview")
        q = self.app.q

        def job():
            plan = preview_plan(album)
            if len(plan) < 2:
                return                   # one picture: nothing to cycle through
            if cover_source(album) == ("image", plan[0][0]):
                plan = plan[1:] + plan[:1]     # the cover is already showing: start after it
            for path, share in plan:
                if token != self.preview_token:
                    return               # the mouse moved on
                made = preview_frame(album, path, share)
                if made is not None:
                    q.put(("call", self._preview_made, (token, made)))
        self.preview_pool.submit(job)

    def _preview_made(self, token, path):
        p = self.preview
        if p is None or token != self.preview_token:
            return
        p["frames"].append(path)
        if len(p["frames"]) == 1:        # show the first at once, then keep stepping
            self.redraw()
            self._tick_job = self.after(PREVIEW_STEP_MS, self._tick)

    def _tick(self):
        self._tick_job = None
        p = self.preview
        if p is None:
            return
        if not self.winfo_ismapped():
            self.stop_preview(redraw=False)
            return
        if len(p["frames"]) > 1:
            p["n"] = (p["n"] + 1) % len(p["frames"])
            self.redraw()
        self._tick_job = self.after(PREVIEW_STEP_MS, self._tick)

    def _preview_photo(self, album):
        p = self.preview
        if p is None or p["aid"] != album["id"] or not p["frames"]:
            return None
        path = p["frames"][p["n"] % len(p["frames"])]
        photo = self.preview_photos.get(path)
        if photo is None:
            try:
                from PIL import Image, ImageTk
                with Image.open(path) as img:
                    photo = ImageTk.PhotoImage(img.copy(), master=self.canvas)
            except Exception:
                return None
            self.preview_photos[path] = photo
        return photo

    # ---- mouse
    def _click(self, event, toggle=False, extend=False):
        self.canvas.focus_set()
        i = self._index_at(event.x, event.y)
        sel = self.selected()
        if i is None:
            if not (toggle or extend):
                self._select(set())
            return
        if toggle:
            sel ^= {i}
            self.anchor = i
        elif extend and self.anchor is not None:
            lo, hi = sorted((self.anchor, i))
            sel |= set(range(lo, hi + 1))
        else:
            sel = {i}
            self.anchor = i
        self._select(sel)

    def _menu(self, event):
        i = self._index_at(event.x, event.y)
        if i is not None and i not in self.selected():
            self._select({i})
        self.app._lib_popup(event)


class Tip:
    """Small hover tooltip. Works the same with or without ttkbootstrap."""

    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.win, self.job = None, None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _e):
        self.job = self.widget.after(550, self._show)

    def _leave(self, _e):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.win:
            self.win.destroy()
            self.win = None

    def _show(self):
        self.job = None
        try:
            x = self.widget.winfo_rootx() + 10
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            self.win = w = tk.Toplevel(self.widget)
            w.wm_overrideredirect(True)
            w.wm_geometry(f"+{x}+{y}")
            tk.Label(w, text=self.text, justify="left", wraplength=380,
                     background="#0f172a", foreground="#e2e8f0",
                     relief="solid", borderwidth=1, padx=9, pady=6).pack()
        except tk.TclError:
            self.win = None


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.cfg = load_config()
        # no settings at all means a brand-new user, who gets the welcome dialog
        self._new_user = not self.cfg
        set_user_agent(self.cfg.get("cookie_user_agent"))
        set_proxy(self.cfg.get("proxy"))
        # mtime of the config file as this window last read or wrote it, so a
        # change made by a scheduled run can be noticed and merged in
        self._cfg_seen = self._cfg_mtime()
        cfg = self.cfg

        self.worker = None
        self.listing = None
        self.task = None            # one background tool task at a time
        self.task_stop = threading.Event()
        self.task_name = ""
        self._login_win = None
        self._relogin_at = -1e9
        self.plan_root = self.undo_root = None
        self._known_done = set()
        self._ticks = 0
        self._run_log_open = False      # a scheduled run shown in the activity log has not ended yet
        self.rows = {}              # queue: album url -> {state, title, uploader, folder, files}
        self.lib_albums = []
        self.lib_view = []
        saved = self.cfg.get("library_sort")
        ok = (isinstance(saved, list) and len(saved) == 2 and isinstance(saved[1], bool)
              and saved[0] in ("title", "uploader", "files", "size", "date", "status",
                               "gone"))
        self.lib_sort = (saved[0], saved[1]) if ok else ("date", True)
        self._lib_stale = False     # files changed since lib_albums was read
        self.lib_loading = False
        self.lib_uploader = None        # Library shows only this uploader's albums
        self.cover_preview = bool(self.cfg.get("cover_preview", True))   # Covers: cycle on hover
        self.lib_up_rows = []           # the Uploaders view, as shown
        self.lib_up_sort = ("albums", True)
        self.plans = []
        self.undo_rows = []
        self.watch = dict(cfg.get("watchlist") or {})
        # album id -> {title, uploader, added, checked, new, last_new, result}
        self.watched_albums = {k: dict(v) for k, v in (cfg.get("watched_albums") or {}).items()
                               if isinstance(v, dict) and ALBUM_ID_RE.fullmatch(str(k))}
        self._watch_hits = []       # watched albums that got new files this run
        self._streams = {}
        self._save_job = None
        self._lib_job = None
        self._clip_last = None
        self._run_started = None
        self._stats = {}
        self._overall = (0, 0)
        self._log_lines = 0
        self._login_state = None

        root.title(f"{APP_NAME} {VERSION}")
        try:    # the same picture as the tray icon, for the taskbar and title bar
            from PIL import ImageTk
            self._icon = ImageTk.PhotoImage(tray_image(64), master=root)
            root.iconphoto(True, self._icon)
        except Exception:
            self._icon = None
        root.geometry(self._sane_geometry(cfg.get("geometry")))
        root.minsize(940, 660)

        # ---- settings live on the App so every tab and thread reads one source
        v = tk.StringVar
        self.out_var = v(value=cfg.get("out_dir", str(Path.home() / "Downloads" / "erome")))
        self.filter_var = v(value=cfg.get("media_filter", "all"))
        self.mindur_var = v(value=str(cfg.get("min_video_sec", 0)))
        self.maxdur_var = v(value=str(cfg.get("max_video_sec", 0)))
        self.skipwords_var = v(value=cfg.get("skip_words", ""))
        self.onlywords_var = v(value=cfg.get("only_words", ""))
        self.proxy_var = v(value=cfg.get("proxy", ""))
        self.desk_done_var = tk.BooleanVar(value=bool(cfg.get("desktop_on_finish", False)))
        self.desk_watch_var = tk.BooleanVar(value=bool(cfg.get("desktop_on_new", False)))
        self.tray_var = tk.BooleanVar(value=bool(cfg.get("keep_running", False)))
        self.autowatch_var = v(value=str(cfg.get("watch_every_hours", 0)))
        self.autodl_var = tk.BooleanVar(value=bool(cfg.get("watch_auto_download", False)))
        self.album_days_var = v(value=str(cfg.get("album_watch_days", 0)))
        self.watch_album_var = v()
        self.discreet_var = tk.BooleanVar(value=bool(cfg.get("discreet_notify", True)))
        self.tray = Tray(lambda name: self.q.put(("call", self._tray_action, (name,))),
                         title=lambda: notify_title(self.discreet_var.get()))
        self._hidden = False
        self._auto_check = None      # {"new": n, "names": [...]} while one runs
        self._stop_instance = None
        self.rescan_var = tk.BooleanVar(value=False)
        self.layout_var = v(value=cfg.get("path_template", DEFAULT_TEMPLATE))
        self.cookie_var = v(value=cfg.get("saved_cookie", ""))
        self.remember_cookie_var = tk.BooleanVar(value=bool(cfg.get("saved_cookie")))
        self.browser_var = v(value=cfg.get("browser", "firefox"))
        self.parallel_var = v(value=str(cfg.get("parallel", 1)))
        self.fdelay_var = v(value=str(cfg.get("file_delay", FILE_DELAY)))
        self.adelay_var = v(value=str(cfg.get("album_delay", ALBUM_DELAY)))
        self.speed_var = v(value=str(cfg.get("speed_limit_mbps", 0)))
        self.auto_rename_var = tk.BooleanVar(value=bool(cfg.get("auto_rename", False)))
        self.clip_var = tk.BooleanVar(value=bool(cfg.get("watch_clipboard", False)))
        self.ntfy_var = v(value=cfg.get("ntfy_url", ""))
        self.theme_var = v(value=cfg.get("theme", "darkly"))
        self.lib_search_var = v()
        self.lib_filter_var = v(value=LIB_FILTERS[0])
        self.watch_entry_var = v()
        self.dup_images_var = tk.BooleanVar(value=False)
        self.sched_var = v(value=cfg.get("schedule_time") or "03:30")
        page = cfg.get("settings_page")
        self.settings_page_var = v(value=page if page in SETTINGS_PAGES else SETTINGS_PAGES[0])
        self.updates_var = tk.BooleanVar(value=bool(cfg.get("check_updates", True)))
        self._banner = None
        self._diag_win = None

        self.style = tb.Style() if HAS_TB else ttk.Style()
        self.pal = {}
        self._trees = []
        self._scroll_areas = []

        self._build_header()
        self._build_statusbar()
        self.paned = ttk.PanedWindow(root, orient="vertical")
        self.paned.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        self.nb = ttk.Notebook(self.paned)
        self.paned.add(self.nb, weight=5)
        self._build_download_tab()
        self._build_library_tab()
        self._build_watch_tab()
        self._build_rename_tab()
        self._build_tools_tab()
        self._build_settings_tab()
        self._build_log()
        self._apply_styles()

        # ---- restore the queue from last time
        for item in cfg.get("queue") or []:
            if isinstance(item, (list, tuple)) and item and album_id_of(item[0]):
                self._add_row(item[0], title=item[1] if len(item) > 1 else None,
                              uploader=item[2] if len(item) > 2 else None)
        self._refresh_counts()
        self._refresh_watch_tree()
        self._refresh_watched_albums()
        self._refresh_left_out()
        self._update_template_preview()
        self._update_login_note()

        # ---- autosave settings shortly after any of them changes
        for var in (self.out_var, self.filter_var, self.mindur_var, self.layout_var,
                    self.browser_var, self.parallel_var, self.fdelay_var,
                    self.adelay_var, self.speed_var, self.auto_rename_var,
                    self.clip_var, self.ntfy_var, self.remember_cookie_var,
                    self.cookie_var, self.updates_var, self.maxdur_var,
                    self.skipwords_var, self.onlywords_var, self.proxy_var,
                    self.desk_done_var, self.desk_watch_var, self.discreet_var, self.tray_var,
                    self.autowatch_var, self.autodl_var, self.album_days_var):
            var.trace_add("write", lambda *_: self._schedule_save())
        self.layout_var.trace_add("write", lambda *_: self._update_template_preview())
        self.out_var.trace_add("write", lambda *_: self._on_library_changed())
        self.lib_search_var.trace_add("write", lambda *_: self._schedule_lib_render())

        root.bind("<F5>", lambda e: self.refresh_library())
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(seq, self._on_wheel, add="+")
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._timers = {}
        self._closing = False
        self._later("poll", 60, self.poll)
        self._later("clip", 900, self._clip_tick)
        self._later("tick", 1000, self._tick)

        if not HAS_TB:
            self.log("Tip: pip install ttkbootstrap for the dark theme.", "dim")
        self.log(f"{APP_NAME} {VERSION} ready. Library: {self.out_var.get()}", "dim")
        for note in STARTUP_NOTES:
            self.log(note, "ok")
        self._update_free_space()

        # ---- errors nothing else caught: into crash.log and the activity log
        self._crash = install_crash_hooks(self._crash_notice)
        root.report_callback_exception = (
            lambda t, e, tb: self._crash("the window", t, e, tb))

    def _crash_notice(self, summary):
        """Called from whichever thread failed, once per distinct error."""
        self.post(f"Something went wrong: {summary}. The details were saved. To report "
                  "it, use Settings > App > Copy diagnostics.", "error")

    def _sane_geometry(self, saved):
        """The saved size and position, unless it would open off-screen (a
        monitor was unplugged, the resolution changed)."""
        default = "1160x860"
        m = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", str(saved or ""))
        if not m:
            return default
        w, h, x, y = (int(g) for g in m.groups())
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if w < 600 or h < 400 or x < -50 or y < -50 or x > sw - 200 or y > sh - 150:
            return default
        return f"{min(w, sw)}x{min(h, sh)}+{x}+{y}"

    def _later(self, name, ms, fn):
        """Schedule a recurring timer, remembering its id so shutdown can
        cancel it instead of letting it fire into a destroyed window."""
        if not self._closing:
            self._timers[name] = self.root.after(ms, fn)

    # ------------------------------------------------------------ widgets
    def _btn(self, parent, text, command, style=None, state="normal", width=None):
        kw = {"text": text, "command": command, "state": state}
        if width:
            kw["width"] = width
        if style == "ghost" or not HAS_TB:
            # neutral actions: a quiet outlined button that follows the theme
            btn = ttk.Button(parent, **kw)
            return _s(btn, "Ghost.TButton") if style == "ghost" else btn
        return tb.Button(parent, bootstyle=style, **kw)

    def _check(self, parent, text, variable, command=None):
        kw = {"text": text, "variable": variable}
        if command:
            kw["command"] = command
        if HAS_TB:
            return tb.Checkbutton(parent, bootstyle="round-toggle", **kw)
        return ttk.Checkbutton(parent, **kw)

    def _muted(self, parent, text, wrap=None, **kw):
        lbl = _s(ttk.Label(parent, text=text, justify="left", **kw), "Muted.TLabel")
        if wrap:
            lbl.configure(wraplength=wrap)
        return lbl

    def _link(self, parent, text, url, tip=None):
        """A label that looks and acts like a web link."""
        link = _s(ttk.Label(parent, text=text, cursor="hand2"), "Link.TLabel")
        link.bind("<Button-1>", lambda e: webbrowser.open(url))
        link.bind("<Enter>", lambda e: _s(link, "LinkHover.TLabel"))
        link.bind("<Leave>", lambda e: _s(link, "Link.TLabel"))
        link.url = url
        if tip:
            Tip(link, f"{tip}\n{url}")
        return link

    def _tree(self, parent, columns, height=8, selectmode="extended", name=None):
        """columns: [(id, heading, width, anchor, stretch)]. With a name, the
        widths the user drags the columns to are kept in the config."""
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                            height=height, selectmode=selectmode)
        saved = {}
        if name:
            saved = (self.cfg.get("column_widths") or {}).get(name)
            saved = saved if isinstance(saved, dict) else {}
        for cid, heading, width, anchor, stretch in columns:
            try:
                width = max(50, min(3000, int(saved.get(cid, width))))
            except (TypeError, ValueError):
                pass
            tree.heading(cid, text=heading, anchor=anchor)
            tree.column(cid, width=width, minwidth=50, anchor=anchor, stretch=stretch)
        self._resizable_columns(tree, [c[0] for c in columns],
                                {c[0]: c[4] for c in columns}, name)
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        self._trees.append(tree)
        return frame, tree

    def _resizable_columns(self, tree, cols, stretchy, name):
        """Let a dragged column keep its width. Tk gives the change back to the
        stretching column the next time the tree is laid out, unless a column
        to the right of the dragged edge can stretch to take it. So while an
        edge is dragged, the columns to its right stretch, and afterwards the
        usual one does again."""
        state = {"on": False}

        def press(event):
            if tree.identify_region(event.x, event.y) != "separator":
                return
            col = tree.identify_column(event.x)
            try:
                i = int(col.lstrip("#")) - 1
            except ValueError:
                return
            if i >= len(cols) - 1:
                return      # the last column's edge: the stretching column gives way
            state["on"] = True
            for j, cid in enumerate(cols):
                tree.column(cid, stretch=j > i)

        def settle():
            for cid in cols:
                tree.column(cid, stretch=stretchy[cid])
            if name:
                widths = self.cfg.get("column_widths")
                widths = dict(widths) if isinstance(widths, dict) else {}
                widths[name] = {cid: int(tree.column(cid, "width")) for cid in cols}
                self.cfg["column_widths"] = widths
                self._schedule_save()

        def release(_event):
            if state["on"]:
                state["on"] = False
                tree.after_idle(settle)     # after Tk's own release handling

        tree.bind("<ButtonPress-1>", press, add="+")
        tree.bind("<ButtonRelease-1>", release, add="+")

    def _apply_styles(self):
        """(Re)apply everything that depends on the theme. Called at start-up
        and again whenever the theme changes."""
        st = self.style
        if HAS_TB:
            c = st.colors
            # ttkbootstrap 2 calls it mode and will drop type; version 1 only has type
            dark = (getattr(st.theme, "mode", None) or st.theme.type) == "dark"
            self.pal = {
                "bg": c.bg, "fg": c.fg, "inputbg": c.inputbg, "selectbg": c.selectbg,
                "ok": c.success, "error": c.danger, "warn": c.warning, "info": c.info,
                "muted": "#9aa4b2" if dark else "#6b7280",
                "line": "#4a5058" if dark else "#c9ced6",
                "hover": "#363b42" if dark else "#e9ecf0",
                "faint": "#5d646e" if dark else "#a8aeb8",
            }
        else:
            try:
                st.theme_use("clam")
            except tk.TclError:
                pass
            self.pal = {"bg": st.lookup("TFrame", "background") or "#dcdad5",
                        "fg": "#1f2933", "inputbg": "#ffffff",
                        "selectbg": "#2563eb", "ok": "#15803d", "error": "#b91c1c",
                        "warn": "#b45309", "info": "#0369a1", "muted": "#6b7280",
                        "line": "#c9ced6", "hover": "#e9ecf0", "faint": "#a8aeb8"}
        p = self.pal
        base = tkfont.nametofont("TkDefaultFont")
        fam, size = base.actual("family"), abs(int(base.actual("size"))) or 10
        self.font_h1 = (fam, size + 5, "bold")
        self.font_h2 = (fam, size + 1, "bold")
        st.configure("H1.TLabel", font=self.font_h1)
        st.configure("H2.TLabel", font=self.font_h2)
        st.configure("Muted.TLabel", foreground=p["muted"])
        st.configure("Link.TLabel", foreground=p["info"])
        st.configure("LinkHover.TLabel", foreground=p["info"],
                     font=(fam, size, "underline"))
        st.configure("Ok.TLabel", foreground=p["ok"])
        st.configure("Error.TLabel", foreground=p["error"])
        st.configure("Warn.TLabel", foreground=p["warn"])
        st.configure("Treeview", rowheight=base.metrics("linespace") + 12)
        # Visible edges between the column headings, so it is clear they can
        # be dragged wider or narrower.
        st.configure("Treeview.Heading", relief="raised", borderwidth=1,
                     bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"])
        st.configure("TNotebook.Tab", padding=(10, 7))
        st.configure("TLabelframe", bordercolor=p["line"], lightcolor=p["bg"],
                     darkcolor=p["bg"])
        st.configure("TLabelframe.Label", font=self.font_h2, foreground=p["fg"])
        st.configure("Ghost.TButton", background=p["bg"], foreground=p["fg"],
                     bordercolor=p["line"], darkcolor=p["bg"], lightcolor=p["bg"],
                     focuscolor=p["muted"], relief="raised", padding=(10, 5))
        st.map("Ghost.TButton",
               background=[("disabled", p["bg"]), ("pressed", p["hover"]), ("active", p["hover"])],
               foreground=[("disabled", p["faint"])],
               bordercolor=[("disabled", p["hover"]), ("focus", p["muted"])],
               darkcolor=[("disabled", p["bg"]), ("pressed", p["hover"]), ("active", p["hover"])],
               lightcolor=[("disabled", p["bg"]), ("pressed", p["hover"]), ("active", p["hover"])])
        for tree in self._trees:
            tree.tag_configure("queued", foreground=p["fg"])
            tree.tag_configure("active", foreground=p["info"])
            tree.tag_configure("done", foreground=p["ok"])
            tree.tag_configure("skipped", foreground=p["muted"])
            tree.tag_configure("failed", foreground=p["error"])
            tree.tag_configure("partial", foreground=p["warn"])
            tree.tag_configure("stopped", foreground=p["warn"])
            tree.tag_configure("missing", foreground=p["warn"])
            tree.tag_configure("muted", foreground=p["muted"])
            tree.tag_configure("group", foreground=p["info"])
        for area in self._scroll_areas:
            area.canvas.configure(background=p["bg"])
        if getattr(self, "lib_grid", None) is not None:
            self.lib_grid.canvas.configure(background=p["bg"])
            self.lib_grid.redraw()
        for text in (self.log_text, self.add_text):
            text.configure(background=p["inputbg"], foreground=p["fg"], font=base,
                           insertbackground=p["fg"], selectbackground=p["selectbg"])
        for level in ("ok", "error", "warn", "info"):
            self.log_text.tag_configure(level, foreground=p[level])
        self.log_text.tag_configure("dim", foreground=p["muted"])
        self.log_text.tag_configure("time", foreground=p["muted"])
        self._set_login_pill(self._login_state)

    # ------------------------------------------------------------ header
    def _build_header(self):
        head = ttk.Frame(self.root, padding=(14, 12, 14, 8))
        head.pack(fill="x")
        _s(ttk.Label(head, text=APP_NAME), "H1.TLabel").pack(side="left")
        _s(ttk.Label(head, text=f"v{VERSION}"), "Muted.TLabel").pack(
            side="left", padx=(6, 18), pady=(6, 0))
        ttk.Label(head, text="Library").pack(side="left")
        ent = ttk.Entry(head, textvariable=self.out_var)
        ent.pack(side="left", fill="x", expand=True, padx=8)
        Tip(ent, "The folder albums are downloaded into. Every tab works on this folder.")
        self._btn(head, "Browse...", self.browse, "ghost").pack(side="left")
        self._btn(head, "Open", lambda: self._open_folder(self.out_var.get()),
                  "ghost").pack(side="left", padx=(6, 14))
        self.login_btn = self._btn(head, "Login: not checked", self.login_click, "secondary")
        self.login_btn.pack(side="left")
        Tip(self.login_btn, "Only 'My liked albums' needs a login. Click to test it, "
                            "or to log in when it has expired.")

    def _build_statusbar(self):
        bar = ttk.Frame(self.root, padding=(14, 2, 14, 8))
        bar.pack(fill="x", side="bottom")
        self.status_lbl = _s(ttk.Label(bar, text="Idle"), "Muted.TLabel")
        self.status_lbl.pack(side="left")
        self.free_lbl = _s(ttk.Label(bar, text=""), "Muted.TLabel")
        self.free_lbl.pack(side="right")
        self.tip_link = None
        if donate_target():
            link = self.tip_link = _s(ttk.Label(bar, text=DONATE_LABEL, cursor="hand2"),
                                      "Link.TLabel")
            link.pack(side="right", padx=(0, 18))
            link.bind("<Button-1>", lambda e: self.donate())
            link.bind("<Enter>", lambda e: _s(link, "LinkHover.TLabel"))
            link.bind("<Leave>", lambda e: _s(link, "Link.TLabel"))
            Tip(link, "Donate to the developer in Bitcoin, Ethereum or Monero.")

    # ------------------------------------------------------------ Download tab
    def _build_download_tab(self):
        tab = ttk.Frame(self.nb, padding=(12, 10))
        self.nb.add(tab, text="  Download  ")
        self.tab_download = tab

        _s(ttk.Label(tab, text="Add to queue"), "H2.TLabel").pack(anchor="w")
        self.add_text = tk.Text(tab, height=2, wrap="word", relief="flat",
                                highlightthickness=1, undo=True, padx=8, pady=6)
        self.add_text.pack(fill="x", pady=(4, 6))
        self.add_text.bind("<Control-Return>", lambda e: (self.smart_add(), "break")[1])

        row = ttk.Frame(tab)
        row.pack(fill="x")
        self._btn(row, "Add to queue", self.smart_add, "primary").pack(side="left")
        self._btn(row, "Paste and add", self.paste_add, "ghost").pack(side="left", padx=6)
        self.liked_btn = self._btn(row, "My liked albums", self.fetch_liked, "info")
        self.liked_btn.pack(side="left")
        Tip(self.liked_btn, "Queue the albums you have liked on Erome and not downloaded "
                            "yet. Only reads what changed since last time; turn on "
                            "Re-scan to read the whole list. Needs a login.")
        self.fetch_status = _s(ttk.Label(row, text=""), "Muted.TLabel")
        self.fetch_status.pack(side="left", padx=10)
        clip = self._check(row, "Watch clipboard", self.clip_var)
        clip.pack(side="right")
        Tip(clip, "While this is on, any album link you copy anywhere is added to "
                  "the queue automatically.")
        self._muted(tab, "Paste album links, profile links or usernames. Any text with "
                         "album links in it works. Ctrl+Enter adds.").pack(anchor="w", pady=(6, 0))

        # Controls and progress are packed against the bottom FIRST, so when
        # the window is short it is the queue that gives up space, never these.
        foot = ttk.Frame(tab)
        foot.pack(side="bottom", fill="x")
        ctl = ttk.Frame(foot)
        ctl.pack(fill="x", pady=(10, 6))
        self.start_btn = self._btn(ctl, "\u25B6  Start", self.start, "success", width=12)
        self.start_btn.pack(side="left")
        self.pause_btn = self._btn(ctl, "Pause", self.toggle_pause, "warning-outline",
                                   state="disabled", width=9)
        self.pause_btn.pack(side="left", padx=6)
        self.stop_btn = self._btn(ctl, "Stop", self.stop, "danger-outline",
                                  state="disabled", width=9)
        self.stop_btn.pack(side="left")
        Tip(self.stop_btn, "Stops after the current chunk. Partial files are kept "
                           "and resume from where they left off next time.")
        rescan = self._check(ctl, "Re-scan completed albums", self.rescan_var)
        rescan.pack(side="right")
        Tip(rescan, "Normally albums that finished cleanly are skipped without even "
                    "loading their page. Turn this on to check them for new files.")
        self.overall_lbl = _s(ttk.Label(foot, text="Nothing running."), "Muted.TLabel")
        self.overall_lbl.pack(fill="x")
        self.overall_bar = self._bar(foot, "success")
        self.overall_bar.pack(fill="x", pady=(3, 6))
        self.file_lbl = _s(ttk.Label(foot, text=" "), "Muted.TLabel")
        self.file_lbl.pack(fill="x")
        self.file_bar = self._bar(foot, "info-striped")
        self.file_bar.pack(fill="x", pady=(3, 0))

        qhead = ttk.Frame(tab)
        qhead.pack(fill="x", pady=(12, 4))
        _s(ttk.Label(qhead, text="Queue"), "H2.TLabel").pack(side="left")
        self.count_lbl = _s(ttk.Label(qhead, text=""), "Muted.TLabel")
        self.count_lbl.pack(side="left", padx=10)
        self._btn(qhead, "Clear all", self.clear_queue, "ghost").pack(side="right")
        self._btn(qhead, "Clear finished", self.clear_finished,
                  "ghost").pack(side="right", padx=6)
        self._btn(qhead, "Remove", self.remove_selected, "ghost").pack(side="right")

        frame, self.tree = self._tree(tab, [
            ("album", "Album", 520, "w", True),
            ("files", "Files", 70, "center", False),
            ("status", "Status", 360, "w", False),
        ], height=5, name="queue")
        frame.pack(fill="both", expand=True)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self.tree.bind("<Control-v>", lambda e: self.paste_add())
        self.tree.bind("<Double-1>", lambda e: self._queue_open())
        self.tree.bind("<Button-3>", self._queue_menu)

    def _bar(self, parent, style):
        if HAS_TB:
            return tb.Progressbar(parent, mode="determinate", maximum=1000, bootstyle=style)
        return ttk.Progressbar(parent, mode="determinate", maximum=1000)

    # ------------------------------------------------------------ Library tab
    def _build_library_tab(self):
        tab = ttk.Frame(self.nb, padding=(12, 10))
        self.nb.add(tab, text="  Library  ")
        self.tab_library = tab

        top = ttk.Frame(tab)
        top.pack(fill="x", pady=(0, 6))
        ttk.Label(top, text="Search").pack(side="left")
        ent = ttk.Entry(top, textvariable=self.lib_search_var, width=24)
        ent.pack(side="left", padx=(6, 12))
        Tip(ent, "Filters by title, uploader or album id as you type.")
        cb = ttk.Combobox(top, textvariable=self.lib_filter_var, values=LIB_FILTERS,
                          state="readonly", width=26)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self._render_library())
        ttk.Label(top, text="Sort").pack(side="left", padx=(12, 0))
        self.lib_sort_var = tk.StringVar(value=self._lib_sort_label())
        sb = ttk.Combobox(top, textvariable=self.lib_sort_var, state="readonly", width=18,
                          values=[label for label, *_ in LIB_SORTS])
        sb.pack(side="left", padx=(6, 0))
        sb.bind("<<ComboboxSelected>>", lambda e: self._lib_sort_picked())
        self.lib_sort_box = sb
        Tip(sb, "Applies to List and Covers. In List you can also click a column heading.")
        self._btn(top, "Refresh", self.refresh_library, "ghost").pack(
            side="left", padx=8)
        self.lib_mode_var = tk.StringVar(value=self.cfg.get("library_view", "list"))
        if self.lib_mode_var.get() not in ("list", "grid", "uploaders"):
            self.lib_mode_var.set("list")
        self._lib_album_view = "grid" if self.lib_mode_var.get() == "grid" else "list"
        self._lib_prev_mode = self.lib_mode_var.get()
        for text, val in (("List", "list"), ("Covers", "grid"), ("Uploaders", "uploaders")):
            if HAS_TB:
                rb = tb.Radiobutton(top, text=text, value=val, variable=self.lib_mode_var,
                                    bootstyle="info-outline-toolbutton",
                                    command=self._lib_mode_changed)
            else:
                rb = ttk.Radiobutton(top, text=text, value=val, variable=self.lib_mode_var,
                                     command=self._lib_mode_changed)
            rb.pack(side="left", padx=(8 if val == "list" else 0, 0))
            if val == "uploaders":
                Tip(rb, "One line per uploader with their albums, files and size. "
                        "Double-click one to see only their albums.")
        # on its own line: the toolbar has no room left for it on a normal window
        self.lib_summary = _s(ttk.Label(tab, text="Open this tab to scan your library."), "Muted.TLabel")
        self.lib_summary.pack(fill="x", pady=(0, 6))

        cols = [
            ("title", "Title", 380, "w", True),
            ("uploader", "Uploader", 150, "w", False),
            ("files", "Files", 80, "center", False),
            ("size", "Size", 90, "e", False),
            ("date", "Downloaded", 115, "center", False),
            ("status", "Status", 210, "w", False),
        ]
        # shown while the Library is narrowed to one uploader
        self.lib_up_bar = ttk.Frame(tab)
        self.lib_up_label = ttk.Label(self.lib_up_bar, text="")
        self.lib_up_label.pack(side="left")
        self._btn(self.lib_up_bar, "All uploaders", self.lib_all_uploaders, "ghost").pack(
            side="left", padx=8)
        self.lib_body = ttk.Frame(tab)
        self.lib_body.pack(fill="both", expand=True)
        frame, self.lib_tree = self._tree(self.lib_body, cols, height=10, name="library")
        self.lib_list_frame = frame
        self.lib_grid = LibraryGrid(self.lib_body, self)
        up_cols = [
            ("uploader", "Uploader", 300, "w", True),
            ("albums", "Albums", 90, "center", False),
            ("files", "Files", 90, "center", False),
            ("size", "Size", 100, "e", False),
            ("date", "Latest download", 130, "center", False),
            ("status", "Status", 220, "w", False),
        ]
        self.lib_up_frame, self.lib_up_tree = self._tree(self.lib_body, up_cols, height=10,
                                                         name="uploaders")
        for cid, *_ in up_cols:
            self.lib_up_tree.heading(cid, command=lambda c=cid: self._sort_uploaders(c))
        self.lib_up_tree.bind("<Double-1>", lambda e: self.lib_show_uploader())
        self.lib_up_tree.bind("<Button-3>", self._lib_up_menu)
        {"grid": self.lib_grid, "uploaders": self.lib_up_frame}.get(
            self.lib_mode_var.get(), frame).pack(fill="both", expand=True)
        for cid, *_ in cols:
            self.lib_tree.heading(cid, command=lambda c=cid: self._sort_library(c))
        self.lib_tree.bind("<Double-1>", lambda e: self.lib_open_folder())
        self.lib_tree.bind("<Button-3>", self._lib_menu)

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(10, 0))
        self._btn(row, "Play", self.lib_play, "ghost").pack(side="left")
        self._btn(row, "Open folder", self.lib_open_folder, "ghost").pack(side="left", padx=6)
        self._btn(row, "Open on Erome", self.lib_open_page, "ghost").pack(side="left")
        b = self._btn(row, "Watch", self.lib_toggle_watch, "ghost")
        b.pack(side="left", padx=6)
        Tip(b, "Watch the selected albums for files the uploader adds later (or stop "
               "watching them). Watched albums are listed on the Watchlist tab and "
               "looked at again on every watchlist check.")
        self.lib_more_btn = self._btn(row, "More \u25be", self._lib_more, "ghost")
        self.lib_more_btn.pack(side="left")
        Tip(self.lib_more_btn, "Re-check for new files, repair missing files, check if "
                               "still on Erome, export the list.")
        # only shown when there is something to repair
        self.lib_repair_btn = self._btn(row, "Repair missing files", self.lib_repair, "warning")
        Tip(self.lib_repair_btn, "For albums with files missing from disk: clears those "
                                 "files from the archive and queues the albums, so the next "
                                 "run downloads exactly what is missing. Works on the "
                                 "selection, or on every album with missing files if nothing "
                                 "is selected.")
        self.lib_tree.bind("<<TreeviewSelect>>", lambda e: self._lib_update_repair(), add="+")

    # ------------------------------------------------------------ Watchlist tab
    def _build_watch_tab(self):
        tab = ttk.Frame(self.nb, padding=(12, 10))
        self.nb.add(tab, text="  Watchlist  ")
        self.tab_watch = tab

        # Two sub-tabs, each list with the full height. In each, the buttons
        # and the note are packed first (at the bottom), so on a short window
        # it is the list that gets shorter, never the buttons that disappear.
        self.watch_nb = ttk.Notebook(tab)
        self.watch_nb.pack(fill="both", expand=True)
        pf = ttk.Frame(self.watch_nb, padding=(8, 10))
        self.watch_nb.add(pf, text="  Profiles  ")
        self.watch_profiles_tab = pf
        top = ttk.Frame(pf)
        top.pack(side="top", fill="x", pady=(0, 6))
        ttk.Label(top, text="Profile").pack(side="left")
        ent = ttk.Entry(top, textvariable=self.watch_entry_var, width=30)
        ent.pack(side="left", padx=(6, 6))
        ent.bind("<Return>", lambda e: self.watch_add())
        self._btn(top, "Add", self.watch_add, "primary").pack(side="left")
        b = self._btn(top, "Import favorites from userscript backup...",
                      self.watch_import, "ghost")
        b.pack(side="left", padx=10)
        Tip(b, "Pick an ees-backup-*.json exported from the Enhancement Suite "
               "userscript. Every user you starred there is added here.")
        self._muted(pf, "Profiles you want to keep up with. A check lists each profile's "
                        "albums and queues only the ones you have not downloaded yet.",
                    wrap=1000).pack(side="bottom", anchor="w", pady=(6, 0))
        row = ttk.Frame(pf)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        self.watch_check_btn = self._btn(row, "Check all for new albums",
                                         lambda: self.watch_check(True), "info")
        self.watch_check_btn.pack(side="left")
        self._btn(row, "Check selected", lambda: self.watch_check(False),
                  "info-outline").pack(side="left", padx=6)
        self._btn(row, "Open profile", self.watch_open, "ghost").pack(side="left")
        self._btn(row, "Remove", self.watch_remove, "ghost").pack(side="right")
        frame, self.watch_tree = self._tree(pf, [
            ("profile", "Profile", 260, "w", True),
            ("known", "Albums on profile", 140, "center", False),
            ("new", "New last check", 130, "center", False),
            ("checked", "Last checked", 170, "center", False),
        ], height=8)
        frame.pack(side="top", fill="both", expand=True)
        self.watch_tree.bind("<Delete>", lambda e: self.watch_remove())
        self.watch_tree.bind("<Double-1>", lambda e: self.watch_open())

        # --- watched albums: single albums looked at again for added files
        af = ttk.Frame(self.watch_nb, padding=(8, 10))
        self.watch_nb.add(af, text="  Watched albums  ")
        self.watch_albums_tab = af
        top = ttk.Frame(af)
        top.pack(side="top", fill="x", pady=(0, 6))
        ttk.Label(top, text="Album link").pack(side="left")
        ent = ttk.Entry(top, textvariable=self.watch_album_var, width=40)
        ent.pack(side="left", padx=(6, 6))
        ent.bind("<Return>", lambda e: self.watch_album_add())
        self._btn(top, "Watch", self.watch_album_add, "primary").pack(side="left")
        self._muted(top, "or select albums in the Library and click Watch.").pack(
            side="left", padx=10)
        self._muted(af, "Albums whose uploader may add files later, looked at again on "
                        "every watchlist check and scheduled run; only new files download. "
                        "The album ID (the part after /a/ in its link) tells apart albums "
                        "with the same title.",
                    wrap=1000).pack(side="bottom", anchor="w", pady=(6, 0))
        row = ttk.Frame(af)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        b = self._btn(row, "Check watched albums now", self.watch_album_check, "info")
        b.pack(side="left")
        Tip(b, "Looks at every watched album again and downloads files added since. "
               "Files you already have are not downloaded twice.")
        b = self._btn(row, "Show in Library", self.watch_album_show, "ghost")
        b.pack(side="left", padx=6)
        Tip(b, "Finds the album in the Library tab, where Covers view shows its "
               "picture. Double-click does the same.")
        self._btn(row, "Open on Erome", self.watch_album_open, "ghost").pack(side="left")
        self._btn(row, "Stop watching", self.watch_album_remove, "ghost").pack(side="right")
        frame, self.walb_tree = self._tree(af, [
            ("title", "Album", 240, "w", True),
            ("uploader", "Uploader", 120, "w", False),
            ("id", "Album ID", 100, "center", False),
            ("added", "Watched since", 150, "center", False),
            ("checked", "Last checked", 150, "center", False),
            ("last_new", "Last new files", 150, "center", False),
        ], height=8)
        frame.pack(side="top", fill="both", expand=True)
        self.walb_tree.bind("<Delete>", lambda e: self.watch_album_remove())
        self.walb_tree.bind("<Double-1>", lambda e: self.watch_album_show())
        self.walb_tree.bind("<Button-3>", self._walb_menu)

        # --- albums that checking the liked list or a profile does not queue
        lf = ttk.Frame(self.watch_nb, padding=(8, 10))
        self.watch_nb.add(lf, text="  Left out  ")
        self.left_out_tab = lf
        self._muted(lf, "Albums that checking your liked list or a watchlist profile does not "
                        "queue, here and in the daily run: ones you left out (right-click an "
                        "album in the queue), ones Erome deleted, and ones your content filter "
                        "skipped. Change the filter and those are checked again. An album "
                        "you add yourself, by its link, always downloads.",
                    wrap=1000).pack(side="bottom", anchor="w", pady=(6, 0))
        row = ttk.Frame(lf)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        b = self._btn(row, "Download after all", self.left_out_restore, "info")
        b.pack(side="left")
        Tip(b, "Stops leaving the selected albums out and adds them to the queue.")
        self._btn(row, "Open on Erome", self.left_out_open, "ghost").pack(side="left", padx=6)
        self._btn(row, "Refresh", self._refresh_left_out, "ghost").pack(side="right")
        frame, self.left_tree = self._tree(lf, [
            ("title", "Album", 300, "w", True),
            ("uploader", "Uploader", 140, "w", False),
            ("id", "Album ID", 110, "center", False),
            ("why", "Why", 220, "w", False),
            ("since", "Since", 120, "center", False),
        ], height=8, name="left_out")
        frame.pack(side="top", fill="both", expand=True)
        self.left_tree.bind("<Double-1>", lambda e: self.left_out_open())
        self._left_view = {}

    # ------------------------------------------------------------ Rename tab
    def _build_rename_tab(self):
        tab = ttk.Frame(self.nb, padding=(12, 10))
        self.nb.add(tab, text="  Rename  ")
        inner = ttk.Notebook(tab)
        inner.pack(fill="both", expand=True)

        rt = ttk.Frame(inner, padding=(8, 10))
        inner.add(rt, text="  Rename to album titles  ")
        rb = ttk.Frame(rt)
        rb.pack(fill="x", pady=(0, 8))
        self.scan_btn = self._btn(rb, "Scan (dry run)", self.do_scan, "info")
        self.scan_btn.pack(side="left")
        self.apply_btn = self._btn(rb, "Apply renames", self.do_apply, "success", "disabled")
        self.apply_btn.pack(side="left", padx=6)
        self.plan_lbl = _s(ttk.Label(rb, text=""), "Muted.TLabel")
        self.plan_lbl.pack(side="left", padx=8)
        frame, self.plan_tree = self._tree(rt, [
            ("cur", "Current", 520, "w", True),
            ("new", "New name", 420, "w", True),
        ], height=8, selectmode="browse")
        frame.pack(fill="both", expand=True)
        self._muted(rt, "Renames video files from the site's random names to the album "
                        "title: Title.mp4 for a single video, Title_01.mp4, Title_02.mp4... "
                        "in page order for several. Nothing changes until you click Apply, "
                        "every change is logged, and renamed files are never downloaded "
                        "again.", wrap=900).pack(anchor="w", pady=(8, 0))

        ut = ttk.Frame(inner, padding=(8, 10))
        inner.add(ut, text="  Undo  ")
        ub = ttk.Frame(ut)
        ub.pack(fill="x", pady=(0, 8))
        self._btn(ub, "Scan undo (dry run)", self.do_undo_scan, "info").pack(side="left")
        self.uapply_btn = self._btn(ub, "Undo this batch", self.do_undo_apply,
                                    "warning", "disabled")
        self.uapply_btn.pack(side="left", padx=6)
        self.uall_btn = self._btn(ub, "Undo everything", self.do_undo_all,
                                  "danger-outline", "disabled")
        self.uall_btn.pack(side="left")
        self.undo_lbl = _s(ttk.Label(ub, text=""), "Muted.TLabel")
        self.undo_lbl.pack(side="left", padx=8)
        frame, self.undo_tree = self._tree(ut, [
            ("cur", "Current", 520, "w", True),
            ("new", "Restore to", 420, "w", True),
        ], height=8, selectmode="browse")
        frame.pack(fill="both", expand=True)
        self._muted(ut, f"Reverses renames using {RENAME_LOG}, newest batch first. Undone "
                        f"rows move to {UNDO_LOG}, so {RENAME_LOG} always reflects what is "
                        "on disk right now.", wrap=900).pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------ Tools tab
    def _scroll_tab(self, title):
        """A notebook tab whose content scrolls if it does not fit."""
        area = ScrollArea(self.nb)
        self.nb.add(area, text=title)
        self._scroll_areas.append(area)
        area.body.configure(padding=(12, 10))
        return area.body

    def _on_wheel(self, event):
        """Mouse wheel over a scrolling tab scrolls it, wherever inside it the
        pointer is. Elsewhere (lists, the log) the wheel keeps its own job."""
        try:
            w = self.root.winfo_containing(event.x_root, event.y_root)
        except (KeyError, tk.TclError):
            # over a drop-down list: Tk made that window itself and Python
            # has no widget for it, so let the list scroll on its own
            return
        while w is not None and not isinstance(w, (ScrollArea, LibraryGrid)):
            w = getattr(w, "master", None)
        if w is None:
            return
        if event.num in (4, 5):                          # X11
            w.scroll(-1 if event.num == 4 else 1)
        elif event.delta:                                # Windows and macOS
            step = event.delta // 120 if abs(event.delta) >= 120 else event.delta
            w.scroll(-step if step else (-1 if event.delta > 0 else 1))

    def _build_tools_tab(self):
        tab = self._scroll_tab("  Tools  ")
        tab.columnconfigure(0, weight=1, uniform="tools")
        tab.columnconfigure(1, weight=1, uniform="tools")

        # shown only while a tool runs
        bar = self.task_bar = ttk.Frame(tab, padding=(4, 0, 4, 6))
        bar.grid(row=0, column=0, columnspan=2, sticky="ew", padx=5)
        self.task_lbl = ttk.Label(bar, text="No tool running.")
        self.task_lbl.pack(side="left")
        self._btn(bar, "Cancel", self.cancel_task, "ghost").pack(side="right")
        self.task_prog = self._bar(bar, "info")
        self.task_prog.configure(mode="indeterminate")
        self.task_prog.pack(side="left", fill="x", expand=True, padx=12)
        bar.grid_remove()

        def heading(r, text):
            _s(ttk.Label(tab, text=text), "H2.TLabel").grid(
                row=r, column=0, columnspan=2, sticky="w", padx=5, pady=(8 if r else 0, 0))

        def card(r, c, title, desc):
            f = ttk.LabelFrame(tab, text=title, padding=(12, 8))
            f.grid(row=r, column=c, sticky="nsew", padx=5, pady=5)
            self._muted(f, desc, wrap=440).pack(anchor="w", fill="x")
            row = ttk.Frame(f)
            row.pack(anchor="w", pady=(8, 0), fill="x")
            return row

        heading(1, "Check your library")
        row = card(2, 0, "Health check",
                   "Looks for partial downloads, leftover rename scratch files, empty "
                   "files, folders without info.json and albums with missing files, and "
                   "reports what it finds in the activity log.")
        self._btn(row, "Run health check", self.run_health, "info").pack(side="left")
        self._btn(row, "Delete partial downloads", self.clean_parts,
                  "danger-outline").pack(side="left", padx=6)

        row = card(2, 1, "Deleted albums",
                   "Loads every album's page, one a second, to see which ones Erome no "
                   "longer has. They get a \"deleted from Erome\" mark in the Library. "
                   "Your copies are not touched.")
        self._btn(row, "Check for deleted albums", self.check_gone_all, "info").pack(side="left")

        row = card(3, 0, "Recover lost files",
                   "Checks every recorded file that is not on disk (failed, gone from "
                   "Erome, or deleted) to see whether Erome still has it, then offers to "
                   "queue what can be recovered. Writes recovery_report.csv.")
        self.recover_btn = self._btn(row, "Check recoverable", self.check_recoverable, "info")
        self.recover_btn.pack(side="left")

        row = card(3, 1, "Duplicate finder",
                   "Finds byte-identical files across albums (reuploads are common). Extra "
                   "copies are moved to a _duplicates folder, never deleted, and can be "
                   "put back.")
        self._btn(row, "Find duplicates", self.find_dupes, "info").pack(side="left")
        self._btn(row, "Put duplicates back", self.restore_dupes,
                  "ghost").pack(side="left", padx=6)
        self._check(row, "Include images", self.dup_images_var).pack(side="left", padx=6)

        heading(4, "Fix the records")
        row = card(5, 0, "Rebuild archive",
                   f"Regenerates {ARCHIVE_NAME} from the info.json files on disk. Run it "
                   "if the archive is lost or you move the library, so nothing downloads "
                   "twice.")
        self._btn(row, "Rebuild from info.json", self.do_rebuild, "info-outline").pack(side="left")

        row = card(5, 1, "Failed files",
                   f"Queues the albums behind every entry in {FAILED_NAME} and clears the "
                   "list. Files that already arrived are skipped.")
        self._btn(row, "Requeue failed", self.requeue_failed, "info-outline").pack(side="left")

        self._muted(tab, "Looking for the daily run? It is under Settings > Background.",
                    wrap=900).grid(row=6, column=0, columnspan=2, sticky="w", padx=5,
                                   pady=(8, 0))

    def _settings_page_changed(self, scroll=True):
        want = self.settings_page_var.get()
        if want not in self.settings_pages:
            want = SETTINGS_PAGES[0]
            self.settings_page_var.set(want)
        for name, page in self.settings_pages.items():
            if name == want:
                page.grid()
            else:
                page.grid_remove()
        if scroll:
            self.settings_area.canvas.yview_moveto(0)
            self.cfg["settings_page"] = want
            self._schedule_save()

    def show_settings(self, page):
        """Open the Settings tab on one of its sections."""
        self.settings_page_var.set(page)
        self._settings_page_changed()
        self.nb.select(self.settings_area)

    def _build_schedule(self, f, W):
        """Run on a schedule, built into a Settings frame."""
        self._muted(f, "Once a day, with no window, this PC downloads whatever is new: your "
                       "saved queue, your liked list, every watchlist profile and your "
                       "watched albums. It uses "
                       "the settings saved here, sends your notifications if any are set, and "
                       f"writes {RUN_LOG} in the library folder; the activity log here shows "
                       "it too. The PC has to be on and "
                       "you have to be signed in at that time."
                       + ("" if sys.platform.startswith("win") else
                          " Uses launchd." if sys.platform == "darwin" else
                          " Uses a systemd timer, or cron where there is no systemd."),
                    wrap=W).pack(anchor="w", fill="x")
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(8, 0), fill="x")
        ttk.Label(row, text="Every day at").pack(side="left")
        ttk.Entry(row, textvariable=self.sched_var, width=7, justify="center").pack(
            side="left", padx=6)
        self._btn(row, "Create or update schedule", self.schedule_create,
                  "primary").pack(side="left")
        self._muted(row, "24 hour, or add am / pm: 03:30, 15:30, 3:30 pm").pack(
            side="left", padx=(10, 0))
        row = ttk.Frame(f)
        row.pack(anchor="w", pady=(6, 0), fill="x")
        self._btn(row, "Remove", self.schedule_remove, "ghost").pack(side="left")
        self._btn(row, "Open run log", self.open_run_log, "ghost").pack(side="left", padx=6)
        saved = self.cfg.get("schedule_time")
        self.sched_lbl = _s(ttk.Label(
            row, text=f"Last set here: every day at {saved}." if saved else "Not scheduled."),
            "Muted.TLabel")
        self.sched_lbl.pack(side="left", padx=6)

    # ------------------------------------------------------------ Settings tab
    def _build_settings_tab(self):
        tab = self._scroll_tab("  Settings  ")
        self.settings_area = self._scroll_areas[-1]
        tab.columnconfigure(1, weight=1)
        W = 420

        # a list of sections on the left, one page at a time on the right
        nav = ttk.Frame(tab)
        nav.grid(row=0, column=0, sticky="nw", padx=(0, 14))
        self.settings_pages = {}
        cols = {}
        for name in SETTINGS_PAGES:
            page = ttk.Frame(tab)
            page.grid(row=0, column=1, sticky="nsew")
            page.columnconfigure(0, weight=1, uniform="setpage")
            page.columnconfigure(1, weight=1, uniform="setpage")
            page.grid_remove()
            self.settings_pages[name] = page
            for c in (0, 1):
                col = ttk.Frame(page)
                col.grid(row=0, column=c, sticky="nsew", padx=(0, 6) if c == 0 else (6, 0))
                cols[name, c] = col
            if HAS_TB:
                rb = tb.Radiobutton(nav, text=name, value=name, width=14,
                                    variable=self.settings_page_var,
                                    bootstyle="info-outline-toolbutton",
                                    command=self._settings_page_changed)
            else:
                rb = ttk.Radiobutton(nav, text=name, value=name, width=14,
                                     variable=self.settings_page_var,
                                     command=self._settings_page_changed)
            rb.pack(fill="x", pady=(0, 4))

        # --- Content
        cf = ttk.LabelFrame(cols["Downloads", 0], text="Content", padding=(12, 8))
        cf.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(cf)
        row.pack(fill="x")
        ttk.Label(row, text="Download").pack(side="left", padx=(0, 6))
        for text, val in (("Everything", "all"), ("Videos only", "videos"),
                          ("Images only", "images")):
            if HAS_TB:
                rb = tb.Radiobutton(row, text=text, value=val, variable=self.filter_var,
                                    bootstyle="info-outline-toolbutton")
            else:
                rb = ttk.Radiobutton(row, text=text, value=val, variable=self.filter_var)
            rb.pack(side="left", padx=2)
        row = ttk.Frame(cf)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Skip videos shorter than").pack(side="left")
        ttk.Entry(row, textvariable=self.mindur_var, width=6, justify="center").pack(
            side="left", padx=6)
        ttk.Label(row, text="seconds (0 = off)").pack(side="left")
        row = ttk.Frame(cf)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Skip videos longer than").pack(side="left")
        ttk.Entry(row, textvariable=self.maxdur_var, width=6, justify="center").pack(
            side="left", padx=6)
        ttk.Label(row, text="seconds (0 = off)").pack(side="left")
        grid = ttk.Frame(cf)
        grid.pack(fill="x", pady=(8, 0))
        grid.columnconfigure(1, weight=1)
        ttk.Label(grid, text="Skip albums containing").grid(row=0, column=0, sticky="w")
        ent = ttk.Entry(grid, textvariable=self.skipwords_var)
        ent.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=2)
        Tip(ent, "Words or phrases, separated by commas. An album is skipped when its "
                 "title or its uploader's name contains any of them.")
        ttk.Label(grid, text="Only albums containing").grid(row=1, column=0, sticky="w")
        ent = ttk.Entry(grid, textvariable=self.onlywords_var)
        ent.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=2)
        Tip(ent, "Words or phrases, separated by commas. When this is filled in, an album "
                 "is downloaded only if its title or uploader contains at least one.")
        self._muted(cf, "Words are separated by commas and matched in the album title and "
                        "the uploader's name, ignoring capitals.", wrap=W).pack(
            anchor="w", pady=(4, 0))

        # --- Layout
        lf = ttk.LabelFrame(cols["Downloads", 0], text="File layout", padding=(12, 8))
        lf.pack(fill="x", pady=(0, 10))
        ttk.Combobox(lf, textvariable=self.layout_var, values=TEMPLATE_CHOICES).pack(fill="x")
        self.preview_lbl = _s(ttk.Label(lf, text="", wraplength=W), "Ok.TLabel")
        self.preview_lbl.pack(anchor="w", pady=(6, 2))
        self._muted(lf, "Tokens: {title} {id} {uploader} {file} {n} {ext}. A '/' makes a "
                        "subfolder. Keep {id} in flat layouts. Albums that already have a "
                        "folder keep using it.", wrap=W).pack(anchor="w")
        ar = self._check(lf, "Rename videos to the album title as each album finishes",
                         self.auto_rename_var)
        ar.pack(anchor="w", pady=(8, 0))
        Tip(ar, "Does what the Rename tab does, automatically, for each album that "
                "downloads cleanly. Reversible from Rename > Undo.")

        # --- Notifications / appearance
        WIDE = 860   # sections with one column use the whole width
        nf = ttk.LabelFrame(cols["Notifications", 0], text="Notifications", padding=(12, 8))
        nf.pack(fill="x", pady=(0, 10))
        self._check(nf, "Desktop notification when downloads finish",
                    self.desk_done_var).pack(anchor="w")
        self._check(nf, "Desktop notification when the watchlist has new albums",
                    self.desk_watch_var).pack(anchor="w", pady=(4, 0))
        dw = self._check(nf, "Discreet wording: a plain \"Downloads\" title and counts only",
                         self.discreet_var)
        dw.pack(anchor="w", pady=(4, 8))
        Tip(dw, "For desktop and phone / chat notifications alike. Leaves out the app's "
                "name, the site, and album, profile and uploader names, so nothing "
                "telling shows on a lock screen or a shared computer. For example: "
                "\"Downloads finished: 12 new file(s).\"")
        row = ttk.Frame(nf)
        row.pack(fill="x")
        ttk.Label(row, text="Phone / chat").pack(side="left")
        ttk.Entry(row, textvariable=self.ntfy_var).pack(side="left", fill="x",
                                                        expand=True, padx=6)
        self._btn(row, "Test", self.test_ntfy, "ghost").pack(side="left")
        self._muted(nf, "Optional. Sends the same messages to your phone or a chat, "
                        "whether or not the desktop ones above are on, so nothing pops up "
                        "on this computer. Put in one address per service, separated by "
                        "spaces, then click Test.\n"
                        "ntfy: https://ntfy.sh/your-topic, or your own ntfy server's address.\n"
                        "Pushover, Discord, Telegram, email, Gotify and about 100 more: an "
                        "Apprise address, such as pover://user_key@app_token or "
                        "discord://webhook_id/webhook_token.",
                    wrap=WIDE).pack(anchor="w", pady=(4, 0))
        row = ttk.Frame(nf)
        row.pack(anchor="w", pady=(4, 0))
        self.notify_links = [
            self._link(row, "Build an address", APPRISE_BUILDER_URL,
                       "Pick a service, fill in its fields, and copy the address it makes."),
            self._link(row, "Every service and its format", APPRISE_SERVICES_URL,
                       "The Apprise wiki: one page per service with what each part means."),
        ]
        for i, link in enumerate(self.notify_links):
            link.pack(side="left", padx=(0 if i == 0 else 18, 0))
        if not apprise_available():
            self._muted(nf, "Only ntfy addresses work right now: the apprise package is not "
                            "installed in the Python running this app. Install it with "
                            "python -m pip install apprise, then restart the app.",
                        wrap=WIDE).pack(anchor="w", pady=(6, 0))
        tf = ttk.LabelFrame(cols["App", 0], text="Look", padding=(12, 8))
        tf.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(tf)
        row.pack(fill="x")
        ttk.Label(row, text="Theme").pack(side="left")
        themes = sorted(self.style.theme_names()) if HAS_TB else ["(install ttkbootstrap)"]
        cb = ttk.Combobox(row, textvariable=self.theme_var, values=themes,
                          state="readonly" if HAS_TB else "disabled", width=16)
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.change_theme())

        # --- Background
        kf = ttk.LabelFrame(cols["Background", 0], text="While the app is open",
                            padding=(12, 8))
        kf.pack(fill="x", pady=(0, 10))
        where = ("in the Dock" if sys.platform == "darwin" else
                 "in the system tray" if Tray.available() else "minimized")
        self._check(kf, f"Keep running {where} when the window is closed",
                    self.tray_var).pack(anchor="w")
        if where == "minimized":
            self._muted(kf, "There is no tray icon because pystray is not installed, so "
                            "closing the window minimizes it to the taskbar. For a tray "
                            "icon: python -m pip install pystray, then restart the app.",
                        wrap=WIDE).pack(anchor="w", pady=(2, 0))
        row = ttk.Frame(kf)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Check the watchlist every").pack(side="left")
        ttk.Combobox(row, textvariable=self.autowatch_var, width=5, justify="center",
                     values=["0", "1", "3", "6", "12", "24"], state="readonly").pack(
            side="left", padx=6)
        ttk.Label(row, text="hours (0 = off)").pack(side="left")
        self._check(kf, "Download what it finds straight away",
                    self.autodl_var).pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(kf)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="Stop watching an album after").pack(side="left")
        ttk.Combobox(row, textvariable=self.album_days_var, width=5, justify="center",
                     values=ALBUM_WATCH_DAYS, state="readonly").pack(side="left", padx=6)
        ttk.Label(row, text="days with no new files (0 = never)").pack(side="left")
        self._muted(kf, "Works while the app is open, including in the tray. New "
                        "albums go to the queue either way. For checks while the app is "
                        "closed, set a daily run below.", wrap=WIDE).pack(anchor="w", pady=(4, 0))
        sf = ttk.LabelFrame(cols["Background", 0], text="While the app is closed: a daily run",
                            padding=(12, 8))
        sf.pack(fill="x", pady=(0, 10))
        self._build_schedule(sf, WIDE)

        # --- Login
        gf = ttk.LabelFrame(cols["Login", 0], text="Login (only needed for My liked albums)",
                            padding=(12, 8))
        gf.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(gf)
        row.pack(fill="x")
        self._btn(row, "Log in...", self.open_login, "success").pack(side="left")
        self._btn(row, "Test login", self.test_login, "info-outline").pack(side="left", padx=6)
        self._btn(row, "Forget", self.forget_login, "ghost").pack(side="left")
        self.login_note = self._muted(gf, "", wrap=WIDE)
        self.login_note.pack(anchor="w", pady=(6, 0))
        self._muted(gf, "Log in opens a separate Edge (or Chrome) window with its own "
                        "profile, kept in the app's data folder, so it "
                        "never touches your normal browsing. If you would rather not, the "
                        "app can also read the session of a normal (non-private) browser "
                        "window:", wrap=WIDE).pack(anchor="w", pady=(8, 2))
        row = ttk.Frame(gf)
        row.pack(fill="x")
        ttk.Label(row, text="Read cookies from").pack(side="left")
        ttk.Combobox(row, textvariable=self.browser_var, values=list(BROWSERS),
                     width=11, state="readonly").pack(side="left", padx=6)
        self._muted(gf, "Or paste a Cookie header (DevTools > Network > any Erome request > "
                        "Request Headers > Cookie):", wrap=WIDE).pack(anchor="w", pady=(8, 2))
        ttk.Entry(gf, textvariable=self.cookie_var, show="*").pack(fill="x")
        self._check(gf, "Remember this cookie between launches (stored in plain text)",
                    self.remember_cookie_var).pack(anchor="w", pady=(6, 0))

        # --- Speed
        xf = ttk.LabelFrame(cols["Downloads", 1], text="Speed and politeness", padding=(12, 8))
        xf.pack(fill="x", pady=(0, 10))
        grid = ttk.Frame(xf)
        grid.pack(fill="x")
        fields = [
            ("Parallel downloads", self.parallel_var, "1 to 4 files at once"),
            ("Delay between files", self.fdelay_var, "seconds"),
            ("Delay between albums", self.adelay_var, "seconds"),
            ("Speed limit", self.speed_var, "MB/s, 0 = unlimited"),
        ]
        for i, (label, var, unit) in enumerate(fields):
            ttk.Label(grid, text=label).grid(row=i, column=0, sticky="w", pady=3)
            if i == 0:
                w = ttk.Combobox(grid, values=["1", "2", "3", "4"], width=6,
                                 textvariable=var, justify="center", state="readonly")
            else:
                w = ttk.Entry(grid, textvariable=var, width=8, justify="center")
            w.grid(row=i, column=1, padx=8, pady=3)
            _s(ttk.Label(grid, text=unit), "Muted.TLabel").grid(row=i, column=2, sticky="w")
        self._muted(xf, "If the server pushes back (HTTP 429), the app waits, then doubles "
                        "the file delay for the rest of that run by itself. Parallel above 1 "
                        "only helps if per-file speed holds up as you add streams.",
                    wrap=W).pack(anchor="w", pady=(8, 0))

        # --- Network
        pf = ttk.LabelFrame(cols["Downloads", 1], text="Network", padding=(12, 8))
        pf.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(pf)
        row.pack(fill="x")
        ttk.Label(row, text="Proxy").pack(side="left")
        ttk.Entry(row, textvariable=self.proxy_var).pack(side="left", fill="x",
                                                         expand=True, padx=6)
        self._btn(row, "Test", self.test_proxy, "ghost").pack(side="left")
        self._muted(pf, "Leave empty unless Erome is blocked where you are. Examples: "
                        "http://127.0.0.1:8080 or socks5://127.0.0.1:1080. Used for "
                        "Erome and for the login window; it is stored as typed, so a "
                        "password in it is stored in plain text.", wrap=W).pack(
            anchor="w", pady=(4, 0))

        # --- Backup
        bf = ttk.LabelFrame(cols["App", 0], text="Move or reset your settings", padding=(12, 8))
        bf.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(bf)
        row.pack(fill="x")
        self._btn(row, "Export...", self.export_settings_file, "ghost").pack(side="left")
        self._btn(row, "Import...", self.import_settings_file, "ghost").pack(
            side="left", padx=6)
        self._btn(row, "Reset to defaults", self.reset_settings, "ghost").pack(side="left")
        self._muted(bf, "Export saves your settings, watchlist, watched albums and queue "
                        "to one file, for a new PC or as a backup. Your Erome login is never in it. Reset "
                        "keeps your library, login, watchlist and queue.", wrap=W).pack(
            anchor="w", pady=(4, 0))

        # --- Updates and help
        uf = ttk.LabelFrame(cols["App", 1], text="Updates and help", padding=(12, 8))
        uf.pack(fill="x", pady=(0, 10))
        chk = self._check(uf, "Tell me when a newer version is available", self.updates_var)
        chk.pack(anchor="w")
        if update_repo():
            note = ("Asks GitHub once a day which version is the newest. Nothing about "
                    "you or your library is sent, and nothing installs by itself.")
        else:
            chk.configure(state="disabled")
            note = ("This copy does not know where its releases are published, so it "
                    "cannot check. Downloaded builds do.")
        self._muted(uf, note, wrap=W).pack(anchor="w", pady=(4, 8))
        row = ttk.Frame(uf)
        row.pack(fill="x")
        self._btn(row, "Check now", lambda: self.start_update_check(force=True),
                  "ghost", state="normal" if update_repo() else "disabled").pack(side="left")
        self._btn(row, "Copy diagnostics...", self.show_diagnostics, "ghost").pack(
            side="left", padx=6)
        if donate_target():
            self._btn(row, DONATE_LABEL, self.donate, "ghost").pack(side="left")
        self._muted(uf, "Diagnostics is the text to send when you report a problem. You "
                        "see it before anything is copied.", wrap=W).pack(anchor="w",
                                                                           pady=(8, 0))

        for name in SETTINGS_PAGES:     # a section with one column gets the whole width
            if not cols[name, 1].winfo_children():
                cols[name, 0].grid_configure(columnspan=2, padx=0)
                cols[name, 1].grid_remove()
        self._settings_page_changed(scroll=False)

        foot = ttk.Frame(tab)
        foot.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        self._muted(foot, "Settings save automatically and apply to the next Start. "
                          f"They are stored in {CONFIG_PATH.parent}. Downloads go to the "
                          "Library folder at the top.", wrap=760).pack(side="left")
        self._btn(foot, "Open settings folder",
                  lambda: (CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True),
                           self._open_folder(str(CONFIG_PATH.parent))),
                  "ghost").pack(side="right")

    # ------------------------------------------------------------ log panel
    def _build_log(self):
        lf = ttk.Frame(self.paned, padding=(2, 6, 2, 0))
        self.paned.add(lf, weight=2)
        head = ttk.Frame(lf)
        head.pack(fill="x", pady=(0, 4))
        _s(ttk.Label(head, text="Activity"), "H2.TLabel").pack(side="left")
        self._btn(head, "Clear", self.clear_log, "ghost").pack(side="right")
        self._btn(head, "Save...", self.save_log, "ghost").pack(side="right", padx=6)
        self._btn(head, "Copy", self.copy_log, "ghost").pack(side="right")
        body = ttk.Frame(lf)
        body.pack(fill="both", expand=True)
        self.log_text = tk.Text(body, height=8, wrap="word", relief="flat",
                                highlightthickness=0, padx=8, pady=6, state="disabled")
        ys = ttk.Scrollbar(body, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=ys.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")

    # ------------------------------------------------------------ logging
    def log(self, msg, level="info", when=None):
        """UI thread only. Other threads use self.post(). `when` replaces the
        time shown (for lines copied from the scheduled run's log)."""
        t = self.log_text
        at_end = t.yview()[1] >= 0.999
        t.configure(state="normal")
        t.insert("end", (when or time.strftime("%H:%M:%S")) + "  ", ("time",))
        t.insert("end", f"{msg}\n", (level,) if level in ("ok", "error", "warn", "dim") else ())
        self._log_lines += 1
        if self._log_lines > MAX_LOG_LINES:
            cut = self._log_lines - MAX_LOG_LINES
            t.delete("1.0", f"{cut + 1}.0")
            self._log_lines = MAX_LOG_LINES
        t.configure(state="disabled")
        if at_end:
            t.see("end")

    def post(self, msg, level="info"):
        """Thread-safe log."""
        self.q.put(("log", msg, level))

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self._log_lines = 0

    def copy_log(self):
        self._copy(self.log_text.get("1.0", "end-1c"))
        self.status_lbl.configure(text="Activity log copied to the clipboard.")

    def save_log(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", initialfile=f"erome_suite_log_{now_stamp()}.txt",
            filetypes=[("Text", "*.txt"), ("All files", "*.*")])
        if path:
            try:
                Path(path).write_text(self.log_text.get("1.0", "end-1c"), encoding="utf-8")
                self.log(f"Log saved to {path}", "ok")
            except OSError as e:
                self.log(f"Could not save the log: {e}", "error")

    # ------------------------------------------------------------ config
    def _num(self, var, default, cast=float, lo=0, hi=None):
        try:
            val = cast(str(var.get()).strip())
        except (ValueError, TypeError):
            val = default
        val = max(lo, val)
        if hi is not None:
            val = min(hi, val)
        return val

    def _collect_config(self):
        cfg = dict(self.cfg)   # keep any keys this version doesn't know about
        cfg.update({
            "out_dir": self.out_var.get().strip(),
            "media_filter": self.filter_var.get(),
            "min_video_sec": self._num(self.mindur_var, 0, int, 0),
            "max_video_sec": self._num(self.maxdur_var, 0, int, 0),
            "skip_words": ", ".join(split_words(self.skipwords_var.get())),
            "only_words": ", ".join(split_words(self.onlywords_var.get())),
            "proxy": self.proxy_var.get().strip(),
            "desktop_on_finish": bool(self.desk_done_var.get()),
            "desktop_on_new": bool(self.desk_watch_var.get()),
            "discreet_notify": bool(self.discreet_var.get()),
            "keep_running": bool(self.tray_var.get()),
            "watch_every_hours": self._num(self.autowatch_var, 0, int, 0, 168),
            "watch_auto_download": bool(self.autodl_var.get()),
            "path_template": self.layout_var.get().strip() or DEFAULT_TEMPLATE,
            "parallel": self._num(self.parallel_var, 1, int, 1, 4),
            "file_delay": self._num(self.fdelay_var, FILE_DELAY, float, 0),
            "album_delay": self._num(self.adelay_var, ALBUM_DELAY, float, 0),
            "speed_limit_mbps": self._num(self.speed_var, 0, float, 0),
            "browser": self.browser_var.get(),
            "auto_rename": bool(self.auto_rename_var.get()),
            "watch_clipboard": bool(self.clip_var.get()),
            "ntfy_url": self.ntfy_var.get().strip(),
            "theme": self.theme_var.get(),
            "check_updates": bool(self.updates_var.get()),
            "library_view": self.lib_mode_var.get(),
            "cover_preview": bool(self.cover_preview),
            "settings_page": self.settings_page_var.get(),
            "library_sort": [self.lib_sort[0], bool(self.lib_sort[1])],
            "watchlist": self.watch,
            # a copy: _sync_from_disk compares against what was last written
            "watched_albums": {k: dict(v) for k, v in self.watched_albums.items()},
            "album_watch_days": self._num(self.album_days_var, 0, int, 0, 3650),
            "queue": [[u, self.rows[u].get("title"), self.rows[u].get("uploader")]
                      for u in self.tree.get_children()
                      if self.rows[u]["state"] not in FINISHED_STATES],
            "geometry": self.root.geometry(),
        })
        if self.remember_cookie_var.get() and self.cookie_var.get().strip():
            cfg["saved_cookie"] = self.cookie_var.get().strip()
        else:
            cfg.pop("saved_cookie", None)
        return cfg

    def _cfg_mtime(self):
        try:
            return CONFIG_PATH.stat().st_mtime_ns
        except OSError:
            return None

    def _sync_from_disk(self):
        """Adopt what a scheduled run changed in the config file since this
        window last read or wrote it: a renewed session, albums it finished,
        newer watchlist results. Everything else stays as the window has it."""
        mtime = self._cfg_mtime()
        if mtime is None or mtime == self._cfg_seen:
            return
        try:
            disk = read_config()
        except ConfigUnreadable:
            return       # not an empty queue: try again on the next tick
        self._cfg_seen = mtime
        base = self.cfg    # what this window last read or wrote

        # Session: take the renewed one, unless a different cookie was typed here.
        new_cookie = (disk.get("saved_cookie") or "").strip()
        old_cookie = (base.get("saved_cookie") or "").strip()
        if new_cookie and new_cookie != old_cookie \
                and self.cookie_var.get().strip() == old_cookie:
            base["saved_cookie"] = new_cookie
            if disk.get("cookie_user_agent"):
                base["cookie_user_agent"] = disk["cookie_user_agent"]
            else:
                base.pop("cookie_user_agent", None)
            set_user_agent(base.get("cookie_user_agent"))
            self.cookie_var.set(new_cookie)
            self.remember_cookie_var.set(True)
            self.log("Picked up the Erome session a scheduled run renewed.", "dim")

        # Queue: albums the run removed from the saved queue are ones it finished.
        def ids(q):
            return {album_id_of(i[0]) for i in (q or [])
                    if isinstance(i, (list, tuple)) and i and album_id_of(i[0])}
        finished = 0
        for aid in ids(base.get("queue")) - ids(disk.get("queue")):
            url = album_url_for(aid)
            row = self.rows.get(url)
            if row and row["state"] == "queued":
                if self._downloading():
                    self.worker.remove(url)
                self._set_row(url, "done", "downloaded by the scheduled run")
                finished += 1
        base["queue"] = disk.get("queue") or []
        if finished:
            self._refresh_counts()
            self.log(f"The scheduled run finished {finished} album(s) from this queue.", "dim")

        # Watchlist: newer check results win; profiles added or removed here stay as they are.
        changed = False
        for name, info in (disk.get("watchlist") or {}).items():
            mine = self.watch.get(name)
            if isinstance(info, dict) and mine is not None \
                    and str(info.get("checked", "")) > str(mine.get("checked", "")):
                mine.update({k: info[k] for k in ("known", "new", "checked") if k in info})
                changed = True
        if changed:
            self._refresh_watch_tree()

        # Watched albums: the same rule. Albums the run stopped watching
        # (no new files for too long) go here too.
        disk_wa = disk.get("watched_albums") or {}
        changed = False
        for aid, info in disk_wa.items():
            mine = self.watched_albums.get(aid)
            if isinstance(info, dict) and mine is not None \
                    and str(info.get("checked", "")) > str(mine.get("checked", "")):
                mine.update(info)
                changed = True
        for aid in set(base.get("watched_albums") or {}) - set(disk_wa):
            if aid in self.watched_albums:
                self.watched_albums.pop(aid)
                changed = True
        base["watched_albums"] = disk_wa
        if changed:
            self._refresh_watched_albums()

    def _save_config(self):
        self._save_job = None
        self._sync_from_disk()
        self.cfg = self._collect_config()
        set_proxy(self.cfg.get("proxy"))
        save_config(self.cfg)
        self._cfg_seen = self._cfg_mtime()

    def _schedule_save(self):
        if self._save_job:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(800, self._save_config)

    # ------------------------------------------------------------ small helpers
    def browse(self):
        d = filedialog.askdirectory(initialdir=self.out_var.get() or str(Path.home()))
        if d:
            self.out_var.set(d)

    def _open_folder(self, path):
        if not path or not Path(path).exists():
            self.log(f"Folder does not exist: {path}", "warn")
            return
        if not open_path(path):
            self.log(f"Could not open {path}", "warn")

    def _library_dir(self, must_exist=True):
        text = self.out_var.get().strip()
        if not text:
            messagebox.showinfo(APP_NAME, "Pick a library folder first (top of the window).")
            return None
        root = Path(text)
        if must_exist and not root.is_dir():
            messagebox.showinfo(APP_NAME, f"This folder does not exist yet:\n\n{root}")
            return None
        return root

    def _downloading(self):
        return bool(self.worker and self.worker.is_alive())

    def _require_idle(self, what):
        """Tools that rewrite the library's state files must not run while a
        download holds them open."""
        if self._downloading():
            messagebox.showinfo(APP_NAME, f"Stop the download first, then {what}.")
            return False
        other = foreign_run(self.out_var.get().strip() or ".")
        if other:
            messagebox.showinfo(APP_NAME, f"A scheduled run (process {other}) is downloading "
                                          f"into this library right now. Wait for it to "
                                          f"finish, then {what}.")
            return False
        return True

    def _library_stale(self):
        """Files changed: read the library again, now when it is on screen,
        otherwise when its tab is opened. What is shown stays until then."""
        self._lib_stale = True
        if self.nb.select() == str(self.tab_library):
            self.refresh_library()

    def _on_library_changed(self):
        if self.lib_albums:      # nothing may act on the old folder's albums
            self.lib_albums = []
            self._render_library()
        self.lib_summary.configure(text="Library folder changed. Press Refresh.")
        self._update_free_space()

    def _update_free_space(self):
        try:
            p = Path(self.out_var.get().strip())
            while not p.exists() and p.parent != p:
                p = p.parent
            self.free_lbl.configure(text=f"{fmt_bytes(shutil.disk_usage(p).free)} free")
        except Exception:
            self.free_lbl.configure(text="")

    def _on_tab_changed(self, _e=None):
        try:
            current = self.nb.nametowidget(self.nb.select())
        except Exception:
            return
        if current is self.tab_library and not self.lib_loading \
                and (self._lib_stale or not self.lib_albums):
            if Path(self.out_var.get().strip()).is_dir():
                self.refresh_library()
        if current is self.tab_watch:
            self._refresh_left_out()

    def _popup(self, event, entries):
        menu = tk.Menu(self.root, tearoff=0)
        for entry in entries:
            if entry is None:
                menu.add_separator()
            else:
                menu.add_command(label=entry[0], command=entry[1])
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _copy(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._clip_last = text   # don't let clipboard watch re-add our own copy

    # ------------------------------------------------------------ background tools
    def run_task(self, name, fn, done=None):
        """Run fn(stop_event) off the UI thread, one tool at a time, and hand
        its return value to done() back on the UI thread."""
        if self.task and self.task.is_alive():
            self.log(f"'{self.task_name}' is still running. Wait for it, or cancel it "
                     f"on the Tools tab.", "warn")
            return False
        self.task_stop = stop = threading.Event()
        self.task_name = name

        def job():
            result, ok = None, True
            try:
                result = fn(stop)
            except Exception as e:
                ok = False
                self.post(f"{name} failed: {e!r}", "error")
            self.q.put(("task_end", done, result, ok))

        self.task = threading.Thread(target=job, daemon=True)
        self.task.start()
        self.task_lbl.configure(text=f"Running: {name}...")
        self.task_prog.configure(mode="indeterminate", value=0)
        self.task_prog.start(15)
        self.task_bar.grid()
        if not self._downloading():
            self.status_lbl.configure(text=f"{name}...")
        return True

    @staticmethod
    def _unless(stop, result):
        """None for a job that was canceled: what it has is not the whole answer."""
        return None if stop.is_set() else result

    def cancel_task(self):
        if self.task and self.task.is_alive():
            self.task_stop.set()
            self.log(f"Canceling '{self.task_name}'...", "warn")
        else:
            self.log("No tool is running.", "dim")

    # ------------------------------------------------------------ queue
    def _display(self, url, row):
        if row.get("title"):
            return f"{row['title']}   ·   {row['uploader']}" if row.get("uploader") else row["title"]
        return url

    def _add_row(self, url, title=None, uploader=None):
        row = {"state": "queued", "title": title, "uploader": uploader,
               "folder": None, "files": ""}
        self.rows[url] = row
        self.tree.insert("", "end", iid=url, values=(self._display(url, row), "", "queued"),
                         tags=("queued",))

    def _set_row(self, url, state, text, **extra):
        row = self.rows.get(url)
        if row is None:
            return
        row["state"] = state
        for k in ("title", "uploader", "folder", "files"):
            if extra.get(k) is not None:
                row[k] = extra[k]
        self.tree.item(url, values=(self._display(url, row), row.get("files") or "", text),
                       tags=(state,))

    def _refresh_counts(self):
        tally = defaultdict(int)
        for row in self.rows.values():
            tally[row["state"]] += 1
        order = [("queued", "queued"), ("active", "active"), ("done", "done"),
                 ("skipped", "skipped"), ("partial", "incomplete"), ("failed", "failed"),
                 ("stopped", "stopped")]
        bits = [f"{tally[k]} {label}" for k, label in order if tally[k]]
        self.count_lbl.configure(text="   ·   ".join(bits) if bits else "empty")

    def add_urls(self, urls):
        """Queue album URLs. Returns how many were added (or re-queued)."""
        fresh = []
        for u in urls:
            aid = album_id_of(u)
            if not aid:
                continue
            u = album_url_for(aid)
            row = self.rows.get(u)
            if row is None:
                self._add_row(u)
                fresh.append(u)
            elif row["state"] not in ("queued", "active"):
                self._set_row(u, "queued", "queued")
                fresh.append(u)
        if fresh:
            if self._downloading():
                self.worker.add(fresh)
            self._refresh_counts()
            self._schedule_save()
        return len(fresh)

    def smart_add(self, text=None):
        """One box for everything: album links, profile links, usernames, or a
        blob of text that happens to contain album links."""
        from_box = text is None
        if from_box:
            text = self.add_text.get("1.0", "end")
        text = text or ""
        if self._take_cookie(text.strip()):
            if from_box:
                self.add_text.delete("1.0", "end")
            return
        albums = extract_album_urls(text)
        profiles = []
        for token in re.split(r"[\s,]+", text):
            if token.lower().startswith("http") and not ALBUM_RE.match(token):
                name = parse_profile(token)
                if name:
                    profiles.append(name)
        if not albums and not profiles:
            # bare usernames only count when that is ALL there is, otherwise
            # every word of a pasted sentence would be treated as a profile
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            if lines and len(lines) <= 25 and all(parse_profile(l) for l in lines):
                profiles = [parse_profile(l) for l in lines]
        if not albums and not profiles:
            self.log("Nothing recognizable to add. Paste album links, profile links "
                     "or usernames.", "warn")
            return
        if albums:
            n = self.add_urls(albums)
            dupes = len(albums) - n
            self.log(f"Added {n} album(s) to the queue"
                     + (f" ({dupes} already there)." if dupes else "."), "ok" if n else "dim")
        if profiles:
            profiles = list(dict.fromkeys(profiles))
            self._start_listing([{"kind": "profile", "name": p, "url": f"{BASE}/{p}"}
                                 for p in profiles])
        if from_box:
            self.add_text.delete("1.0", "end")

    def paste_add(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.log("The clipboard has no text in it.", "warn")
            return
        self._clip_last = text
        self.smart_add(text)

    def remove_selected(self):
        removed = 0
        for u in self.tree.selection():
            row = self.rows.get(u)
            if row is None:
                continue
            if row["state"] == "active":
                self.log("The album being downloaded right now can't be removed. "
                         "Stop first.", "warn")
                continue
            if self._downloading():
                self.worker.remove(u)
            self.tree.delete(u)
            del self.rows[u]
            removed += 1
        if removed:
            self._refresh_counts()
            self._schedule_save()

    def clear_finished(self):
        for u in list(self.rows):
            if self.rows[u]["state"] in FINISHED_STATES:
                self.tree.delete(u)
                del self.rows[u]
        self._refresh_counts()
        self._schedule_save()

    def clear_queue(self):
        if self._downloading():
            messagebox.showinfo(APP_NAME, "Stop the download first.")
            return
        if len(self.rows) > 20 and not messagebox.askyesno(
                APP_NAME, f"Remove all {len(self.rows)} albums from the queue?"):
            return
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        self._refresh_counts()
        self._schedule_save()

    def _queue_focus(self, event=None):
        if event is not None:
            iid = self.tree.identify_row(event.y)
            if iid and iid not in self.tree.selection():
                self.tree.selection_set(iid)
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _queue_open(self):
        u = self._queue_focus()
        if not u:
            return
        folder = self.rows[u].get("folder")
        if folder and Path(folder).exists():
            self._open_folder(folder)
        else:
            webbrowser.open(u)

    def _queue_top(self):
        for u in reversed(self.tree.selection()):
            self.tree.move(u, "", 0)
        self._schedule_save()

    def _queue_menu(self, event):
        u = self._queue_focus(event)
        if not u:
            return
        folder = self.rows[u].get("folder")
        entries = [("Open album page", lambda: webbrowser.open(u))]
        if folder and Path(folder).exists():
            entries.append(("Open folder", lambda: self._open_folder(folder)))
        entries += [("Copy link", lambda: self._copy("\n".join(self.tree.selection()))),
                    None]
        if not self._downloading():
            entries.append(("Move to top", self._queue_top))
        entries.append(("Remove from queue", self.remove_selected))
        entries.append(("Leave out of future fetches", self.leave_out_selected))
        self._popup(event, entries)

    def leave_out_selected(self):
        """Remove the selected albums from the queue and keep liked and
        watchlist fetches (here and in the scheduled run) from adding them again."""
        picked = {}
        for u in self.tree.selection():
            row, aid = self.rows.get(u), album_id_of(u)
            if row is None or not aid or row["state"] == "active":
                continue
            picked[aid] = {"title": row.get("title") or "", "uploader": row.get("uploader") or ""}
        if not picked:
            self.log("Select albums in the queue first (not the one downloading).", "warn")
            return
        root = self._library_dir(must_exist=False)
        if root is None:
            return
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            self.log(f"Could not record it in the library folder: {e}", "error")
            return
        set_left_out(root, add=picked)
        self.tree.selection_set([album_url_for(a) for a in picked
                                 if album_url_for(a) in self.rows])
        self.remove_selected()
        self.log(f"Left out {len(picked)} album(s): checking your liked list or the "
                 f"watchlist will not queue them again. Watchlist > Left out lists them.", "ok")
        self._refresh_left_out()

    # ------------------------------------------------------------ listings
    def _start_listing(self, sources):
        self._sync_from_disk()   # a scheduled run may have renewed the session
        if self.listing and self.listing.is_alive():
            self.log("A fetch is already running. Wait for it to finish.", "warn")
            return False
        root = Path(self.out_var.get().strip() or ".")
        # completed albums a different content filter left files out of are not done
        signature = filter_signature(self._opts(str(root)))
        self._known_done = set(read_lines(root / COMPLETED_NAME)) - filter_changed_albums(
            root, signature)
        self._left_out = left_out_albums(root, signature)
        self.listing = ListingJob(self.q, sources, self.cookie_var.get(),
                                  self.browser_var.get())
        self.liked_btn.configure(state="disabled")
        self.watch_check_btn.configure(state="disabled")
        self.listing.start()
        return True

    def fetch_liked(self):
        """Reads what changed on the liked list; all of it with Re-scan on."""
        self._start_listing([{"kind": "liked", "name": "liked", "url": f"{BASE}/user/liked",
                              "root": self.out_var.get().strip(),
                              "full": bool(self.rescan_var.get())}])

    def _on_listing(self, source, albums, stopped):
        kind, name = source["kind"], source["name"]
        if kind == "liked" and not albums and not stopped and source.get("logged_in") is False:
            self._set_login_pill(False)
            self.log("Liked albums: not logged in.", "warn")
            self._relogin(then=self.fetch_liked)
            return
        problem = source.get("problem")
        if problem and not albums:
            self.log(f"{'Liked albums' if kind == 'liked' else name}: could not be read, "
                     f"try again later. {problem}", "warn")
            return
        # Albums that already finished cleanly would only be skipped by the
        # downloader, so leave them out of the queue unless a re-scan is wanted.
        # Albums left out (by hand, deleted from Erome, or skipped whole by the
        # content filter as it is now) stay out too.
        wanted, have, left = [], 0, {}
        for u in albums:
            aid = album_id_of(u)
            if self.rescan_var.get():
                wanted.append(u)
            elif aid in self._known_done:
                have += 1
            elif aid in self._left_out:
                why = self._left_out[aid]
                left[why] = left.get(why, 0) + 1
            else:
                wanted.append(u)
        added = self.add_urls(wanted)
        label = "Liked albums" if kind == "liked" else f"Profile '{name}'"
        note = ""
        if left:
            note = (" Left out: " + ", ".join(f"{n} {LEFT_OUT_SHORT[w]}" for w, n in
                                              sorted(left.items()))
                    + " (see Watchlist > Left out).")
        self.log(f"{label}: {len(albums)} found, {have} already downloaded, "
                 f"{added} added to the queue." + note + (" (stopped early)" if stopped else "")
                 + (" Not all of it could be read." if problem else ""),
                 "ok" if albums else "warn")
        if kind == "liked" and albums:
            self._set_login_pill(True)
        if kind == "watch" and self._auto_check is not None and added:
            self._auto_check["new"] += added
            self._auto_check["names"].append(name)
        if kind == "watch" and name in self.watch and not stopped and not problem:
            self.watch[name].update({
                "known": len(albums), "new": len(wanted),
                "checked": datetime.now().strftime("%Y-%m-%d %H:%M")})
            self._refresh_watch_tree()
            self._schedule_save()

    # ------------------------------------------------------------ download control
    def _opts(self, out):
        template = self.layout_var.get().strip() or DEFAULT_TEMPLATE
        return {
            "out_dir": out,
            "media_filter": self.filter_var.get(),
            "min_video_sec": self._num(self.mindur_var, 0, int, 0),
            "max_video_sec": self._num(self.maxdur_var, 0, int, 0),
            "skip_words": split_words(self.skipwords_var.get()),
            "only_words": split_words(self.onlywords_var.get()),
            "rescan": bool(self.rescan_var.get()),
            "path_template": template,
            "parallel": self._num(self.parallel_var, 1, int, 1, 4),
            "file_delay": self._num(self.fdelay_var, FILE_DELAY, float, 0),
            "album_delay": self._num(self.adelay_var, ALBUM_DELAY, float, 0),
            "speed_limit": int(self._num(self.speed_var, 0, float, 0) * (1 << 20)),
            "cookie": self.cookie_var.get(),
            "browser": self.browser_var.get() or "firefox",
            "auto_rename": bool(self.auto_rename_var.get()),
            # live: albums watched while this run goes are looked at again too
            "rescan_ids": self.watched_albums,
        }

    def start(self):
        self._sync_from_disk()   # pick up a renewed session and albums a run finished
        if self._downloading():
            return
        out = self._library_dir(must_exist=False)
        if out is None:
            return
        eligible = RETRY_STATES | (FINISHED_STATES if self.rescan_var.get() else set())
        urls = [u for u in self.tree.get_children() if self.rows[u]["state"] in eligible]
        # albums the content filter skipped, or left files out of, are worth
        # another go once the filter has changed
        refiltered = filter_changed_albums(out, filter_signature(self._opts(str(out))))
        again = [u for u in self.tree.get_children()
                 if self.rows[u]["state"] in FINISHED_STATES and u not in urls
                 and album_id_of(u) in refiltered]
        if again:
            self.log(f"The content filter changed: {len(again)} finished album(s) in the "
                     "queue are looked at again.", "info")
            urls += again
        if not urls:
            messagebox.showinfo(APP_NAME, "Nothing to download. Add some albums to the "
                                          "queue first.")
            return
        if self.task and self.task.is_alive():
            messagebox.showinfo(APP_NAME, f"'{self.task_name}' is still running. Let it "
                                          f"finish or cancel it on the Tools tab first.")
            return
        other = foreign_run(out)
        if other:
            messagebox.showinfo(APP_NAME, f"A scheduled run (process {other}) is already "
                                          "downloading into this library. Let it finish first.")
            return
        opts = self._opts(str(out))
        if "/" not in opts["path_template"] and "{id}" not in opts["path_template"]:
            self.log("Warning: flat layout without {id}. Files from different albums "
                     "can collide. Adding {id} is strongly recommended.", "warn")
        if opts["parallel"] > 1 and opts["file_delay"] < 0.5:
            self.log("Warning: parallel downloads with almost no file delay is how you "
                     "get rate-limited.", "warn")
        for u in urls:
            self._set_row(u, "queued", "queued")
        self._save_config()
        self._streams.clear()
        self._stats = {}
        self._overall = (0, len(urls))
        self._run_started = time.monotonic()
        self.worker = Worker(self.q, urls, opts)
        self.worker.start()
        self.start_btn.configure(state="disabled")
        self.pause_btn.configure(state="normal", text="Pause")
        self.stop_btn.configure(state="normal")
        self._refresh_counts()
        self.log(f"Starting {len(urls)} album(s): content={opts['media_filter']}, "
                 f"re-scan {'on' if opts['rescan'] else 'off'}, into {out}", "info")

    def toggle_pause(self):
        if not self._downloading():
            return
        ctl = self.worker.ctl
        if ctl.paused:
            ctl.running.set()
            self.pause_btn.configure(text="Pause")
            self.log("Resumed.", "dim")
        else:
            ctl.running.clear()
            self.pause_btn.configure(text="Resume")
            self.log("Paused. Files in flight hold their place.", "dim")

    def stop(self):
        if self._downloading():
            self.worker.ctl.stop.set()
            self.stop_btn.configure(state="disabled")
            self.pause_btn.configure(state="disabled")
            self.log("Stopping. Partial files are kept and will resume next time.", "warn")
        if self.listing and self.listing.is_alive():
            self.listing.stop.set()

    def _on_done(self, stats, stopped, disk_full):
        self.start_btn.configure(state="normal")
        self.pause_btn.configure(state="disabled", text="Pause")
        self.stop_btn.configure(state="disabled")
        self.file_bar.configure(value=0)
        self.file_lbl.configure(text=" ")
        self._streams.clear()
        elapsed = time.monotonic() - (self._run_started or time.monotonic())
        self._run_started = None
        for u, row in self.rows.items():
            if row["state"] == "active":
                self._set_row(u, "stopped", "stopped")
        self._refresh_counts()
        self._schedule_save()
        summary = run_summary(stats, elapsed)
        head = "Disk full, run stopped" if disk_full else ("Stopped" if stopped else "Finished")
        self.log(f"{head}: {summary}.",
                 "error" if disk_full else ("warn" if stopped or stats.get("failed") else "ok"))
        self.overall_lbl.configure(text=f"{head}: {summary}.")
        self.status_lbl.configure(text="Idle")
        if not stopped:
            self.overall_bar.configure(value=1000)
        if stats.get("failed"):
            self.log("Some files failed. Tools > Requeue failed will try them again.", "dim")
        self._update_free_space()
        self._library_stale()
        self.root.bell()
        self.notify(f"{head}: {summary}.", desktop=self.desk_done_var.get() and not stopped,
                    remote=not stopped, quiet=discreet_done(stats, disk_full))
        hits, self._watch_hits = self._watch_hits, []
        if hits:
            msg = "New files in watched albums: " + ", ".join(hits[:5]) \
                + (f" and {len(hits) - 5} more" if len(hits) > 5 else "") + "."
            self.log(msg, "ok")
            self.notify(msg, desktop=self.desk_watch_var.get(),
                        quiet=f"New files in {len(hits)} watched album(s).")

    # ------------------------------------------------------------ event pump
    def poll(self):
        try:
            for _ in range(500):
                item = self.q.get_nowait()
                try:
                    self._handle(item)
                except Exception as e:   # one bad event must not stall the UI
                    self.log(f"Internal error handling {item[0]!r}: {e!r}", "error")
        except queue.Empty:
            pass
        self._later("poll", 60, self.poll)

    def _handle(self, item):
        kind = item[0]
        if kind == "log":
            self.log(item[1], item[2] if len(item) > 2 else "info")
        elif kind == "progress":
            self._on_progress(*item[1:])
        elif kind == "progress_end":
            self._streams.pop(item[1], None)
            if not self._streams:
                self.file_bar.configure(value=0)
                self.file_lbl.configure(text=" ")
        elif kind == "album":
            _, url, state, text, extra = item
            self._set_row(url, state, text, **extra)
            aid = album_id_of(url)
            if aid in self.watched_albums and state not in ("active", "queued", "stopped"):
                info = self.watched_albums[aid]
                if record_album_check(info, state, text, extra):
                    self._watch_hits.append(f"{watched_label(aid, info)} ({info['new']})")
                self._refresh_watched_albums()
                self._schedule_save()
            if state == "active" and self.tree.exists(url):
                self.tree.see(url)
            if state != "active":
                self._refresh_counts()
        elif kind == "overall":
            self._overall = (item[1], item[2])
            self._render_overall()
        elif kind == "stats":
            self._stats = item[1]
        elif kind == "done":
            self._on_done(item[1], item[2], item[3])
        elif kind == "listing":
            self._on_listing(item[1], item[2], item[3])
        elif kind == "listing_status":
            self.fetch_status.configure(text=item[1] + "...")
        elif kind == "listing_done":
            self.fetch_status.configure(text="")
            self.liked_btn.configure(state="normal")
            self.watch_check_btn.configure(state="normal")
            self._auto_check_done()
            self._refresh_left_out()
        elif kind == "task_progress":
            text = f"Running: {self.task_name}, {item[1].rstrip('.').lower()}"
            self.task_lbl.configure(text=text)
            if len(item) >= 4 and item[3]:
                if str(self.task_prog.cget("mode")) != "determinate":
                    self.task_prog.stop()
                    self.task_prog.configure(mode="determinate")
                self.task_prog.configure(maximum=item[3], value=item[2])
            if not self._downloading():
                self.status_lbl.configure(text=text)
        elif kind == "task_end":
            _, done, result, ok = item
            self.task_lbl.configure(text="No tool running.")
            self.task_prog.stop()
            self.task_bar.grid_remove()
            if not self._downloading():
                self.status_lbl.configure(text="Idle")
            if done and ok:
                done(result)
        elif kind == "call":
            item[1](*item[2])

    def _on_progress(self, fname, done, total):
        now = time.monotonic()
        st = self._streams.get(fname)
        if st is None or done < st["done"]:
            st = self._streams[fname] = {"done": done, "total": total, "t": now, "ema": 0.0}
        else:
            dt = now - st["t"]
            if dt > 0.05:
                inst = (done - st["done"]) / dt
                st["ema"] = inst if not st["ema"] else (0.3 * inst + 0.7 * st["ema"])
                st["done"] = done
                st["t"] = now
            st["total"] = total
        # drop streams that went quiet (finished ones are removed explicitly)
        for k in [k for k, s in self._streams.items() if now - s["t"] > 30 and k != fname]:
            del self._streams[k]
        active = self._streams
        if len(active) == 1:
            speed = f"  @ {st['ema'] / (1 << 20):.1f} MB/s" if st["ema"] > 0 else ""
            if total:
                eta = ""
                if st["ema"] > 0:
                    eta = f", {fmt_clock((total - done) / st['ema'])} left"
                self.file_bar.configure(value=int(done / total * 1000))
                self.file_lbl.configure(
                    text=f"{fname}   {done / total * 100:.0f}%  "
                         f"({fmt_bytes(done)} of {fmt_bytes(total)}){speed}{eta}")
            else:
                self.file_bar.configure(value=0)
                self.file_lbl.configure(text=f"{fname}   {fmt_bytes(done)}{speed}")
        else:
            done_b = sum(s["done"] for s in active.values())
            total_b = sum(s["total"] for s in active.values() if s["total"])
            rate = sum(s["ema"] for s in active.values())
            if total_b:
                self.file_bar.configure(value=int(min(1.0, done_b / total_b) * 1000))
            self.file_lbl.configure(
                text=f"{len(active)} files in flight   {fmt_bytes(done_b)} of "
                     f"{fmt_bytes(total_b)}  @ {rate / (1 << 20):.1f} MB/s combined")

    def _render_overall(self):
        if not self._downloading():
            return
        i, n = self._overall
        s = self._stats
        elapsed = time.monotonic() - (self._run_started or time.monotonic())
        paused = self.worker.ctl.paused
        text = (f"{'Paused at' if paused else 'Album'} {min(i + 1, max(n, 1))} of {n}"
                f"   ·   {s.get('files', 0)} file(s), {fmt_bytes(s.get('bytes', 0))} "
                f"this run   ·   {fmt_clock(elapsed)} elapsed")
        self.overall_lbl.configure(text=text)
        self.overall_bar.configure(value=int(i / n * 1000) if n else 0)
        self.status_lbl.configure(
            text=("Paused" if paused else "Downloading") + f": album {min(i + 1, max(n, 1))} of {n}")

    def _tick(self):
        """Once a second: keep the clock moving and the free-space reading fresh."""
        self._ticks += 1
        if self._downloading():
            self._render_overall()
        if self._ticks % 20 == 0:
            self._update_free_space()
        if self._ticks % 15 == 0 and not self._save_job:
            self._sync_from_disk()
        self._later("tick", 1000, self._tick)

    def _clip_tick(self):
        """Clipboard watch: queue any album link the user copies."""
        if self.clip_var.get():
            try:
                text = self.root.clipboard_get()
            except tk.TclError:
                text = None
            if self._clip_last is None:
                # just switched on: ignore whatever was already on the clipboard
                self._clip_last = text or ""
            elif text and text != self._clip_last and len(text) < 500_000:
                self._clip_last = text
                if text.startswith(WATCH_MARKER):
                    self.watch_album_add(text[len(WATCH_MARKER):])
                    self._later("clip", 900, self._clip_tick)
                    return
                if self._take_cookie(text):
                    self._later("clip", 900, self._clip_tick)
                    return
                n = self.add_urls(extract_album_urls(text))
                if n:
                    self.log(f"Clipboard: added {n} album(s) to the queue.", "ok")
        else:
            self._clip_last = None
        self._later("clip", 900, self._clip_tick)

    # ------------------------------------------------------------ library
    def refresh_library(self):
        if self.lib_loading:
            return
        root = Path(self.out_var.get().strip())
        if not root.is_dir():
            self.lib_summary.configure(text="The library folder does not exist yet.")
            return
        self.lib_loading = True
        self._lib_stale = False
        self.lib_summary.configure(text="Scanning library...")

        def job():
            try:
                albums = scan_library(root)
            except Exception as e:
                self.post(f"Library scan failed: {e!r}", "error")
                albums = []
            self.q.put(("call", self._library_loaded, (albums, root)))

        threading.Thread(target=job, daemon=True).start()

    def _library_loaded(self, albums, root):
        self.lib_loading = False
        if self._lib_stale or root != Path(self.out_var.get().strip()):
            self.refresh_library()     # out of date already, or another folder by now
            return
        self.lib_albums = albums
        self.lib_grid.retry_thumbnails()
        self._render_library()

    def _schedule_lib_render(self):
        if self._lib_job:
            self.root.after_cancel(self._lib_job)
        self._lib_job = self.root.after(220, self._render_library)

    def _sort_library(self, col):
        cur, rev = self.lib_sort
        self._set_lib_sort(col, not rev if cur == col else col in ("size", "date", "files"))

    def _lib_sort_label(self):
        for label, col, rev in LIB_SORTS:
            if (col, rev) == tuple(self.lib_sort):
                return label
        return ""

    def _lib_sort_picked(self):
        for label, col, rev in LIB_SORTS:
            if label == self.lib_sort_var.get():
                self._set_lib_sort(col, rev)
                return

    def _set_lib_sort(self, col, rev):
        self.lib_sort = (col, bool(rev))
        if getattr(self, "lib_sort_var", None) is not None:
            self.lib_sort_var.set(self._lib_sort_label())
        self.cfg["library_sort"] = [col, bool(rev)]
        self._schedule_save()
        self._render_library()

    def _render_library(self):
        if self._lib_job:    # a direct call: a delayed one would only redo this
            try:
                self.root.after_cancel(self._lib_job)
            except tk.TclError:
                pass
        self._lib_job = None
        needle = self.lib_search_var.get().strip().lower()
        mode = self.lib_filter_var.get()
        view = []
        for a in self.lib_albums:
            if mode == LIB_FILTERS[1] and not a["missing"]:
                continue
            if mode == LIB_FILTERS[2] and a["missing"]:
                continue
            if mode == LIB_FILTERS[3] and not a["dead"]:
                continue
            if mode == LIB_FILTERS[4] and a["id"] not in self.watched_albums:
                continue
            if mode == LIB_FILTERS[5] and not a.get("gone"):
                continue
            if needle and needle not in a["title"].lower() \
                    and needle not in a["uploader"].lower() and needle not in a["id"].lower():
                continue
            view.append(a)
        self._render_uploaders(view)
        if self.lib_uploader is not None:
            view = [a for a in view if a["uploader"].lower() == self.lib_uploader.lower()]
            self.lib_up_label.configure(
                text=f"Showing only albums from {self.lib_uploader or '(no uploader)'}")
            if not self.lib_up_bar.winfo_manager():
                self.lib_up_bar.pack(fill="x", pady=(0, 6), before=self.lib_body)
        else:
            self.lib_up_bar.pack_forget()
        col, rev = self.lib_sort
        keys = {
            "title": lambda a: a["title"].lower(),
            "uploader": lambda a: a["uploader"].lower(),
            "files": lambda a: a["present"],
            "size": lambda a: a["size"],
            "date": lambda a: a.get("when") or a["date"],
            "status": lambda a: (len(a["missing"]), a["dead"]),
            "gone": lambda a: (bool(a.get("gone")), a["dead"]),
        }
        view.sort(key=lambda a: a["title"].lower())     # ties stay in title order
        view.sort(key=keys.get(col, keys["title"]), reverse=rev)
        for cid, text in (("title", "Title"), ("uploader", "Uploader"), ("files", "Files"),
                          ("size", "Size"), ("date", "Downloaded"), ("status", "Status")):
            mark = (" \u25bc" if rev else " \u25b2") if cid == col else ""
            self.lib_tree.heading(cid, text=text + mark)
        self.lib_view = view
        tree = self.lib_tree
        tree.delete(*tree.get_children())
        self.lib_grid.set_albums(view[:MAX_TREE_ROWS])
        for i, a in enumerate(view[:MAX_TREE_ROWS]):
            files = (f"{a['present']}" if a["present"] == a["total"]
                     else f"{a['present']} / {a['total']}")
            tag = "missing" if a["missing"] else ("muted" if a["dead"] or a["dup"] else "queued")
            tree.insert("", "end", iid=str(i), tags=(tag,), values=(
                a["title"], a["uploader"], files, fmt_bytes(a["size"]), a["date"],
                album_status(a) + ("  ·  deleted from Erome" if a.get("gone") else "")
                + ("  ·  watched" if a["id"] in self.watched_albums else "")))
        total_size = sum(a["size"] for a in view)
        total_files = sum(a["present"] for a in view)
        missing = sum(len(a["missing"]) for a in view)
        text = f"{len(view)} album(s)"
        if self.lib_mode_var.get() == "uploaders":
            text = f"{len(self.lib_up_rows)} uploader(s)   ·   " + text
        if len(view) != len(self.lib_albums):
            text += f" of {len(self.lib_albums)}"
        text += f"   ·   {total_files} files   ·   {fmt_bytes(total_size)}"
        if missing:
            text += f"   ·   {missing} missing"
        if len(view) > MAX_TREE_ROWS:
            text += f"   ·   showing first {MAX_TREE_ROWS}"
        self.lib_summary.configure(text=text if self.lib_albums else
                                   "No downloaded albums found in this folder.")
        self._lib_update_repair()

    def _render_uploaders(self, albums):
        """Fill the Uploaders view from the albums the search and filter leave."""
        rows = uploader_totals(albums)
        col, rev = self.lib_up_sort
        keys = {"uploader": lambda r: r["uploader"].lower(), "albums": lambda r: r["albums"],
                "files": lambda r: r["files"], "size": lambda r: r["size"],
                "date": lambda r: r["date"], "status": lambda r: r["missing"]}
        rows.sort(key=lambda r: r["uploader"].lower())      # ties stay in name order
        rows.sort(key=keys.get(col, keys["albums"]), reverse=rev)
        tree = self.lib_up_tree
        for cid, text in (("uploader", "Uploader"), ("albums", "Albums"), ("files", "Files"),
                          ("size", "Size"), ("date", "Latest download"), ("status", "Status")):
            mark = (" \u25bc" if rev else " \u25b2") if cid == col else ""
            tree.heading(cid, text=text + mark)
        tree.delete(*tree.get_children())
        self.lib_up_rows = rows[:MAX_TREE_ROWS]
        watched = {str(k).lower() for k in self.watch}
        for i, r in enumerate(self.lib_up_rows):
            status = []
            if r["missing"]:
                status.append(f"{r['missing']} missing")
            if r["uploader"].lower() in watched:
                status.append("in Watchlist")
            tree.insert("", "end", iid=str(i), tags=("missing" if r["missing"] else "queued",),
                        values=(r["uploader"] or "(no uploader)", r["albums"], r["files"],
                                fmt_bytes(r["size"]), r["date"], "  ·  ".join(status)))

    def _sort_uploaders(self, col):
        cur, rev = self.lib_up_sort
        self.lib_up_sort = (col, not rev if cur == col else col != "uploader")
        self._render_library()

    def _lib_up_selected(self):
        out = []
        for iid in self.lib_up_tree.selection():
            try:
                out.append(self.lib_up_rows[int(iid)]["uploader"])
            except (ValueError, IndexError):
                pass
        return out

    def lib_show_uploader(self):
        """From the Uploaders view: the List or Covers view with only this uploader."""
        names = self._lib_up_selected()
        if not names:
            return
        self.lib_uploader = names[0]
        self.lib_mode_var.set(self._lib_album_view)
        self._lib_mode_changed()

    def lib_all_uploaders(self):
        self.lib_uploader = None
        self._render_library()

    def _lib_up_menu(self, event):
        iid = self.lib_up_tree.identify_row(event.y)
        if iid and iid not in self.lib_up_tree.selection():
            self.lib_up_tree.selection_set(iid)
        names = self._lib_up_selected()
        if not names:
            return
        entries = [("Show their albums", self.lib_show_uploader)]
        if names[0]:
            entries.append(("Open profile on Erome", lambda: [
                webbrowser.open(f"https://www.erome.com/{quote(n)}") for n in names[:5] if n]))
            entries.append(("Copy name", lambda: self._copy("\n".join(n for n in names if n))))
        self._popup(event, entries)

    def _lib_selected(self):
        if self.lib_mode_var.get() == "uploaders":   # every album of the chosen uploaders
            names = {n.lower() for n in self._lib_up_selected()}
            return [a for a in self.lib_view if a["uploader"].lower() in names]
        out = []
        for iid in self.lib_tree.selection():
            try:
                out.append(self.lib_view[int(iid)])
            except (ValueError, IndexError):
                pass
        return out

    def lib_open_folder(self):
        sel = self._lib_selected()
        if sel:
            self._open_folder(sel[0]["folder"])

    def lib_open_page(self):
        for a in self._lib_selected()[:5]:
            webbrowser.open(a["url"])

    def _lib_mode_changed(self):
        mode = self.lib_mode_var.get()
        grid = mode == "grid"
        frames = {"list": self.lib_list_frame, "grid": self.lib_grid,
                  "uploaders": self.lib_up_frame}
        for f in frames.values():
            f.pack_forget()
        frames[mode].pack(fill="both", expand=True)
        self.cfg["library_view"] = mode
        self._schedule_save()
        if mode == "uploaders":
            self.lib_uploader = None        # this view is about all of them
        else:
            self._lib_album_view = mode
        if "uploaders" in (mode, self._lib_prev_mode):
            self._render_library()          # the count line and the one-uploader bar differ
        self._lib_prev_mode = mode
        if mode == "uploaders":
            return
        if grid:
            self.root.after_idle(lambda: self.lib_grid.redraw(relayout=True))
        else:
            sel = self.lib_tree.selection()
            if sel:
                self.lib_tree.see(sel[0])

    def _lib_menu(self, event):
        iid = self.lib_tree.identify_row(event.y)
        if iid and iid not in self.lib_tree.selection():
            self.lib_tree.selection_set(iid)
        self._lib_popup(event)

    def _lib_more_entries(self, sel):
        return [
            ("Re-check for new files", self.lib_recheck),
            ("Repair missing files", self.lib_repair),
            ("Check if still on Erome", self.lib_check_gone),
            None,
            ("Export CSV...", self.lib_export),
            None,
            ("Turn off preview on hover" if self.cover_preview
             else "Turn on preview on hover", self.lib_toggle_preview),
        ]

    def lib_toggle_preview(self):
        """Covers view: whether resting the mouse on a cover cycles through
        the album's pictures and video frames."""
        self.cover_preview = not self.cover_preview
        self.cfg["cover_preview"] = self.cover_preview
        self._schedule_save()
        if not self.cover_preview:
            self.lib_grid.stop_preview()
        self.log("Covers: preview on hover is " + ("on." if self.cover_preview else "off."))

    def _lib_more(self):
        b = self.lib_more_btn

        class At:
            x_root = b.winfo_rootx()
            y_root = b.winfo_rooty() + b.winfo_height()
        self._popup(At, self._lib_more_entries(self._lib_selected()))

    def _lib_update_repair(self):
        """The orange Repair button shows only when it has something to do:
        the selected albums, or with nothing selected the whole list, have
        files missing from disk."""
        btn = getattr(self, "lib_repair_btn", None)
        if btn is None:
            return
        sel = self._lib_selected()
        need = any(a["missing"] for a in (sel or self.lib_view))
        if need and not btn.winfo_manager():
            btn.pack(side="left", padx=6)
        elif not need and btn.winfo_manager():
            btn.pack_forget()

    def _lib_popup(self, event):
        sel = self._lib_selected()
        if not sel:
            return
        self._popup(event, [
            ("Play first video", self.lib_play),
            ("Open folder", self.lib_open_folder),
            ("Open on Erome", self.lib_open_page),
            ("Copy link", lambda: self._copy("\n".join(a["url"] for a in sel))),
            None,
            ("Re-check for new files", self.lib_recheck),
            ("Stop watching for new files" if all(a["id"] in self.watched_albums for a in sel)
             else "Watch for new files", self.lib_toggle_watch),
            ("Repair missing files", self.lib_repair),
            ("Check if still on Erome", self.lib_check_gone),
        ])

    def lib_toggle_watch(self):
        """Watch the selected albums, or stop watching them if all already are."""
        sel = self._lib_selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "Select one or more albums first.")
            return
        if all(a["id"] in self.watched_albums for a in sel):
            for a in sel:
                self.watched_albums.pop(a["id"], None)
            self.log(f"Stopped watching {len(sel)} album(s).", "ok")
        else:
            added = 0
            for a in sel:
                if a["id"] not in self.watched_albums:
                    self.watched_albums[a["id"]] = new_watched_album(a["title"], a["uploader"])
                    added += 1
            self.log(f"Watching {added} album(s) for new files. They are looked at again "
                     f"on every watchlist check (Watchlist tab).", "ok")
        self._refresh_watched_albums()
        self._render_library()
        self._schedule_save()

    def lib_recheck(self):
        sel = self._lib_selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "Select one or more albums first.")
            return
        if not self._require_idle("re-check albums"):
            return
        root = self._library_dir()
        if root is None:
            return
        forget_entries(root, album_ids={a["id"] for a in sel})
        n = self.add_urls([a["url"] for a in sel])
        self.log(f"Queued {n} album(s) for a re-check. Press Start on the Download tab.", "ok")

    def lib_repair(self):
        if not self.lib_albums:
            messagebox.showinfo(APP_NAME, "Refresh the library first.")
            return
        sel = self._lib_selected()
        scope = [a for a in (sel or self.lib_albums) if a["missing"]]
        if not scope:
            messagebox.showinfo(APP_NAME, "No missing files in "
                                + ("the selected albums." if sel else "this library."))
            return
        if not self._require_idle("repair missing files"):
            return
        root = self._library_dir()
        if root is None:
            return
        keys, ids = repair_plan(scope)
        if not messagebox.askyesno(
                "Repair missing files",
                f"{len(keys)} file(s) across {len(ids)} album(s) are recorded but not on "
                "disk.\n\nClear them from the archive and queue those albums, so the next "
                "run downloads exactly what is missing?\n\n"
                "If you deleted these files on purpose, choose No."):
            return
        forget_entries(root, keys=keys, album_ids=ids)
        n = self.add_urls([album_url_for(i) for i in sorted(ids)])
        self.log(f"Repair: {len(keys)} file(s) cleared from the archive, {n} album(s) "
                 f"queued. Press Start on the Download tab.", "ok")

    def lib_export(self):
        if not self.lib_albums:
            messagebox.showinfo(APP_NAME, "Refresh the library first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv", initialfile="erome_library.csv",
            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            export_library_csv(self.lib_view or self.lib_albums, path)
            self.log(f"Exported {len(self.lib_view or self.lib_albums)} album(s) to {path}", "ok")
        except OSError as e:
            self.log(f"Export failed: {e}", "error")

    # ------------------------------------------------------------ watchlist
    def _refresh_watch_tree(self):
        tree = self.watch_tree
        tree.delete(*tree.get_children())
        for name in sorted(self.watch, key=str.lower):
            w = self.watch[name]
            new = w.get("new")
            tree.insert("", "end", iid=name, values=(
                name, w.get("known", ""), new if new is not None else "",
                w.get("checked", "never")), tags=("done",) if new else ())
        self.watch_nb.tab(self.watch_profiles_tab, text=f"  Profiles ({len(self.watch)})  ")

    def _watch_put(self, name):
        if name and name not in self.watch:
            self.watch[name] = {}
            return True
        return False

    def watch_add(self):
        raw = self.watch_entry_var.get().strip()
        added = 0
        for token in re.split(r"[\s,]+", raw):
            name = parse_profile(token)
            if name:
                added += self._watch_put(name)
            elif token:
                self.log(f"'{token}' does not look like a username or profile link.", "warn")
        if added:
            self.watch_entry_var.set("")
            self._refresh_watch_tree()
            self._schedule_save()

    def watch_import(self):
        path = filedialog.askopenfilename(
            title="Pick an Enhancement Suite backup",
            filetypes=[("EES backup", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            users = data.get("favoriteUsers") if isinstance(data, dict) else None
        except Exception as e:
            self.log(f"Could not read that file: {e}", "error")
            return
        if not isinstance(users, list):
            self.log("That file has no favoriteUsers list. Is it an EES backup?", "warn")
            return
        added = sum(self._watch_put(parse_profile(str(u))) for u in users)
        self._refresh_watch_tree()
        self._schedule_save()
        self.log(f"Imported {added} new profile(s) from {len(users)} favorite(s).", "ok")

    def watch_remove(self):
        for name in self.watch_tree.selection():
            self.watch.pop(name, None)
        self._refresh_watch_tree()
        self._schedule_save()

    def watch_open(self):
        for name in self.watch_tree.selection()[:5]:
            webbrowser.open(f"{BASE}/{name}")

    def watch_check(self, everything):
        names = sorted(self.watch) if everything else list(self.watch_tree.selection())
        if not names:
            messagebox.showinfo(APP_NAME, "Add a profile first." if everything
                                else "Select one or more profiles first.")
            return
        self._start_listing([{"kind": "watch", "name": n, "url": f"{BASE}/{n}"}
                             for n in names])

    # ------------------------------------------------------------ left out
    def _refresh_left_out(self):
        tree = self.left_tree
        tree.delete(*tree.get_children())
        text = self.out_var.get().strip()
        self._left_view = {}
        if text and Path(text).is_dir():
            root = Path(text)
            self._left_view = left_out_albums(root, filter_signature(self._opts(text)))
            manual, gone = read_left_out(root), read_gone(root)
            rows = []
            for aid, why in self._left_view.items():
                info = manual.get(aid) or {}
                row = self.rows.get(album_url_for(aid)) or {}
                title = info.get("title") or row.get("title") or "(title not known)"
                uploader = info.get("uploader") or row.get("uploader") or ""
                since = info.get("date", "") if why == "you" else gone.get(aid, "") \
                    if why == "gone" else ""
                rows.append((title.lower(), aid, (title, uploader, aid, LEFT_OUT_WHY[why],
                                                  since)))
            for _key, aid, values in sorted(rows):
                tree.insert("", "end", iid=aid, values=values)
        self.watch_nb.tab(self.left_out_tab, text=f"  Left out ({len(self._left_view)})  ")

    def left_out_open(self):
        for aid in list(self.left_tree.selection())[:5]:
            webbrowser.open(album_url_for(aid))

    def left_out_restore(self):
        sel = [a for a in self.left_tree.selection() if a in self._left_view]
        if not sel:
            messagebox.showinfo(APP_NAME, "Select an album first.")
            return
        root = self._library_dir()
        if root is None:
            return
        by = {w: [a for a in sel if self._left_view[a] == w] for w in ("you", "gone", "filter")}
        set_left_out(root, remove=by["you"])
        update_gone(root, back=by["gone"])
        back = by["you"] + by["gone"]
        added = self.add_urls([album_url_for(a) for a in back]) if back else 0
        if back:
            self.log(f"{len(back)} album(s) are no longer left out; {added} added to the queue.",
                     "ok")
        if by["filter"]:
            self.log(f"{len(by['filter'])} album(s) are skipped by your content filter, so "
                     f"they would be skipped again. Change the filter under Settings > "
                     f"Downloads and the next check reads them again.", "warn")
        self._refresh_left_out()

    # ------------------------------------------------------------ watched albums
    def _refresh_watched_albums(self):
        tree = self.walb_tree
        tree.delete(*tree.get_children())
        order = sorted(self.watched_albums.items(),
                       key=lambda kv: (kv[1].get("title") or kv[0]).lower())
        for aid, info in order:
            tree.insert("", "end", iid=aid, values=(
                info.get("title") or "(not checked yet)", info.get("uploader", ""), aid,
                info.get("added", ""), info.get("checked", "never"),
                info.get("last_new", "")), tags=("done",) if info.get("new") else ())
        self.watch_nb.tab(self.watch_albums_tab,
                          text=f"  Watched albums ({len(self.watched_albums)})  ")

    def _walb_menu(self, event):
        iid = self.walb_tree.identify_row(event.y)
        if iid and iid not in self.walb_tree.selection():
            self.walb_tree.selection_set(iid)
        if not self.walb_tree.selection():
            return
        self._popup(event, [
            ("Show in Library", self.watch_album_show),
            ("Open on Erome", self.watch_album_open),
            ("Copy link", lambda: self._copy("\n".join(
                album_url_for(a) for a in self.walb_tree.selection()))),
            None,
            ("Stop watching", self.watch_album_remove),
        ])

    def watch_album_add(self, text=None):
        raw = self.watch_album_var.get() if text is None else text
        ids = list(dict.fromkeys(
            album_id_of(t) for t in re.split(r"[\s,]+", raw.strip()) if album_id_of(t)))
        if not ids:
            if raw.strip():
                self.log("Paste an album link (https://www.erome.com/a/...) to watch it.",
                         "warn")
            return 0
        known = {a["id"]: a for a in self.lib_albums}
        added = 0
        for aid in ids:
            if aid not in self.watched_albums:
                a = known.get(aid) or {}
                self.watched_albums[aid] = new_watched_album(a.get("title"), a.get("uploader"))
                added += 1
        if text is None:
            self.watch_album_var.set("")
        self._refresh_watched_albums()
        if self.lib_albums:
            self._render_library()
        self._schedule_save()
        self.log(f"Watching {added} more album(s) for new files." if added
                 else "Already watching that album.", "ok" if added else "dim")
        return added

    def watch_album_remove(self):
        sel = list(self.walb_tree.selection())
        for aid in sel:
            self.watched_albums.pop(aid, None)
        if sel:
            self._refresh_watched_albums()
            if self.lib_albums:
                self._render_library()
            self._schedule_save()

    def watch_album_open(self):
        for aid in list(self.walb_tree.selection())[:5]:
            webbrowser.open(album_url_for(aid))

    def watch_album_show(self):
        sel = list(self.walb_tree.selection())
        if not sel:
            messagebox.showinfo(APP_NAME, "Select an album first.")
            return
        self.lib_filter_var.set(LIB_FILTERS[0])
        self.lib_search_var.set(sel[0])      # the id is unique; titles may not be
        self.lib_uploader = None
        if self.lib_mode_var.get() == "uploaders":
            self.lib_mode_var.set(self._lib_album_view)
            self._lib_mode_changed()
        self.nb.select(self.tab_library)
        if self._lib_job:    # the search box queued a render that would drop the selection
            self.root.after_cancel(self._lib_job)
        if self.lib_albums and not self.lib_loading:
            self._render_library()
            kids = self.lib_tree.get_children()
            if kids:
                self.lib_tree.selection_set(kids[0])
                self.lib_tree.see(kids[0])
                self.lib_grid._select({0})
        else:
            self.refresh_library()

    def queue_watched_albums(self):
        """Put every watched album in the queue (stopping the ones past the
        'no new files for N days' limit first). Returns how many are queued."""
        days = self._num(self.album_days_var, 0, int, 0, 3650)
        for aid in expired_watched(self.watched_albums, days):
            info = self.watched_albums.pop(aid)
            self.log(f"Stopped watching '{watched_label(aid, info)}': no new files for "
                     f"{days} days.", "dim")
        self._refresh_watched_albums()
        self._schedule_save()
        return self.add_urls([album_url_for(aid) for aid in sorted(self.watched_albums)])

    def watch_album_check(self):
        if not self.watched_albums:
            messagebox.showinfo(APP_NAME, "Watch an album first: paste its link above, or "
                                          "select it in the Library and click Watch.")
            return
        n = self.queue_watched_albums()
        if self._downloading():
            self.log(f"{n} watched album(s) added to the running download.", "ok")
        else:
            self.log(f"Looking at {len(self.watched_albums)} watched album(s) again.", "ok")
            self.start()

    # ------------------------------------------------------------ rename
    def _fill_plan(self, tree, plan, root):
        tree.delete(*tree.get_children())
        for src, tgt in plan[:MAX_TREE_ROWS]:
            try:
                shown = str(src.relative_to(root))
            except ValueError:
                shown = str(src)
            tree.insert("", "end", values=(shown, tgt))

    def do_scan(self):
        root = self._library_dir()
        if root is None:
            return
        self.apply_btn.configure(state="disabled")
        self.plan_lbl.configure(text="Scanning...")
        self.run_task("Rename scan", lambda stop: self._unless(
                          stop, (root, *scan_renames(root, stop))),
                      self._scan_done)

    def _scan_done(self, result):
        if result is None:
            self.plan_lbl.configure(text="Scan canceled.")
            return
        root, plans, orphans, loose = result
        self.plans, self.plan_root = plans, root
        if loose:
            self.log(f"{loose} video(s) sit directly in the library folder (flat layout). "
                     "They are left alone: there is no album folder to name them after.",
                     "dim")
        self._fill_plan(self.plan_tree, plans, root)
        more = f" (showing first {MAX_TREE_ROWS})" if len(plans) > MAX_TREE_ROWS else ""
        self.plan_lbl.configure(text=f"{len(plans)} rename(s) planned{more}")
        self.apply_btn.configure(state="normal" if plans else "disabled")
        if orphans:
            self.log(f"WARNING: {len(orphans)} leftover {TEMP_SUFFIX} scratch file(s) from "
                     "an interrupted rename. The original name is the last part of the file "
                     f"name, or in {RENAME_LOG}:",
                     "warn")
            for p in orphans[:10]:
                self.log(f"    {p}", "warn")
        if plans:
            self.log(f"Dry run: {len(plans)} file(s) would be renamed. Review the list, "
                     "then Apply.")
        else:
            self.log("Nothing to rename: no videos found, or everything already matches.",
                     "dim")

    def do_apply(self):
        if not self.plans or not self._require_idle("rename files"):
            return
        plans, root = self.plans, self.plan_root
        if not messagebox.askyesno(
                "Apply renames",
                f"Rename {len(plans)} file(s)?\n\n{RENAME_LOG} records every change and "
                "the Undo tab can reverse it."):
            return
        self.apply_btn.configure(state="disabled")
        self.run_task("Rename",
                      lambda stop: apply_renames(plans, root, self.post,
                                                 verbose=len(plans) <= 300, stop=stop),
                      self._apply_done)

    def _apply_done(self, result):
        rows, skipped = result
        self.log(f"Renamed {len(rows)} file(s), {skipped} skipped.", "ok" if rows else "warn")
        self.plans = []
        self.plan_tree.delete(*self.plan_tree.get_children())
        self.plan_lbl.configure(text="")
        self._library_stale()

    def do_undo_scan(self):
        root = self._library_dir()
        if root is None:
            return
        self.undo_tree.delete(*self.undo_tree.get_children())
        self.undo_rows = []
        self.uapply_btn.configure(state="disabled")
        self.uall_btn.configure(state="disabled")
        groups = rename_batches(read_rename_log(root))
        if not groups:
            self.undo_lbl.configure(text="")
            self.log(f"No usable {RENAME_LOG} in that folder. Nothing to undo.", "dim")
            return
        stamp, rows = groups[0]
        plan, missing = plan_undo(root, rows)
        self._fill_plan(self.undo_tree, plan, root)
        self.undo_rows, self.undo_root = rows, root
        self.undo_lbl.configure(text=f"{len(plan)} reversal(s) in batch {stamp}"
                                     + (f", {len(groups) - 1} older batch(es)"
                                        if len(groups) > 1 else ""))
        self.uapply_btn.configure(state="normal" if (plan or missing) else "disabled")
        self.uall_btn.configure(state="normal")
        self.log(f"{len(groups)} batch(es) in {RENAME_LOG}. Newest is {stamp}: "
                 f"{len(plan)} file(s) would be restored.")
        if missing:
            self.log(f"  {len(missing)} row(s) point at files that are no longer where "
                     "the log says (moved, deleted, or renamed by hand). Undoing this "
                     "batch retires those rows.", "warn")

    def do_undo_apply(self):
        if not self.undo_rows or not self._require_idle("undo renames"):
            return
        rows, root = self.undo_rows, self.undo_root
        if not messagebox.askyesno("Undo batch", f"Restore {len(rows)} file(s) to their "
                                                 "original names?"):
            return
        self.run_task("Undo renames",
                      lambda stop: undo_batch(root, rows, self.post,
                                              verbose=len(rows) <= 300, stop=stop),
                      self._undo_done)

    def do_undo_all(self):
        if not self._require_idle("undo renames"):
            return
        root = self._library_dir()
        if root is None:
            return
        groups = rename_batches(read_rename_log(root))
        if not groups:
            return
        if not messagebox.askyesno("Undo everything",
                                   f"Reverse all {len(groups)} batch(es) in {RENAME_LOG}, "
                                   "newest first?"):
            return

        def job(stop):
            total = skipped = 0
            for _stamp, rows in groups:      # already newest-first; order matters
                if stop.is_set():
                    break
                d, s = undo_batch(root, rows, self.post, verbose=False, stop=stop)
                total += d
                skipped += s
            return total, skipped

        self.run_task("Undo renames", job, self._undo_done)

    def _undo_done(self, result):
        done, skipped = result
        self.log(f"Restored {done} file(s) to their original names, {skipped} skipped.",
                 "ok" if done else "warn")
        self._library_stale()
        self.do_undo_scan()

    # ------------------------------------------------------------ tools
    def lib_check_gone(self):
        sel = self._lib_selected()
        if not sel:
            messagebox.showinfo(APP_NAME, "Select one or more albums first.")
            return
        self._check_gone(sel)

    def check_gone_all(self, scanned=False):
        if not self.lib_albums and not scanned:
            root = self._library_dir()
            if root is None:
                return

            def done(albums):
                self.task.join(2)      # it has reported, so it is as good as over
                if albums is None or root != Path(self.out_var.get().strip()):
                    return
                self.lib_albums = albums
                self._render_library()
                self.check_gone_all(scanned=True)
            self.run_task("Library scan", lambda stop: self._unless(stop, scan_library(root, stop)),
                          done)
            return
        if not self.lib_albums:
            self.log("No downloaded albums to check.", "dim")
            return
        n = len(self.lib_albums)
        if n > 60 and not messagebox.askyesno(
                "Check for deleted albums",
                f"This loads {n} album pages, one a second, so it takes about "
                f"{max(1, round(n / 60))} minute(s). You can keep using the app, and "
                "cancel it on the Tools tab.\n\nStart?"):
            return
        self._check_gone(list(self.lib_albums))

    def _check_gone(self, albums):
        root = self._library_dir()
        if root is None:
            return
        cookie, browser = self.cookie_var.get(), self.browser_var.get()

        def job(stop):
            session = make_session(use_browser_cookies=True, cookie_string=cookie,
                                   preferred_browser=browser,
                                   log=lambda m: self.post(m, "dim"))
            return check_albums_on_erome(
                root, albums, session, self.post, stop,
                progress=lambda i, n: self.q.put(("task_progress", f"Checked {i} of {n}...", i, n)))

        if self.run_task("Check for deleted albums", job, self._check_gone_done):
            self.log(f"Checking whether Erome still has {len(albums)} album(s)...")

    def _check_gone_done(self, result):
        if not result:
            return
        gone, there, errors = result
        text = (f"Check for deleted albums: {len(gone)} deleted from Erome, "
                f"{len(there)} still there")
        if errors:
            text += f", {len(errors)} could not be checked (try again later)"
        self.log(text + ".", "warn" if gone else "ok")
        marks = read_gone(self._library_dir() or ".")
        for a in self.lib_albums:
            a["gone"] = marks.get(a["id"], "")
        self._render_library()
        if self.lib_mode_var.get() == "grid":
            self.lib_grid.redraw()

    def check_recoverable(self):
        root = self._library_dir()
        if root is None or not self._require_idle("run a recovery scan"):
            return
        cookie, browser = self.cookie_var.get(), self.browser_var.get()

        def job(stop):
            session = make_session(use_browser_cookies=True, cookie_string=cookie,
                                   preferred_browser=browser,
                                   log=lambda m: self.post(m, "dim"))
            return recovery_scan(
                root, session, self.post, stop,
                progress=lambda i, n: self.q.put(("task_progress", f"Checked {i} of {n}...", i, n)))

        if self.run_task("Recovery scan", job, lambda rows: self._recovery_done(root, rows)):
            self.log("Checking which recorded files Erome still has...")

    def _recovery_done(self, root, rows):
        if not rows:
            return
        tally = defaultdict(int)
        for r in rows:
            tally[r[3]] += 1
        self.log(f"Recovery scan: {tally['alive']} still on the server, {tally['dead']} "
                 f"gone for good, {tally['error']} error(s), {tally['unknown']} uncheckable. "
                 f"Details in recovery_report.csv.", "ok" if tally["alive"] else "info")
        alive = [r for r in rows if r[3] == "alive"]
        if not alive:
            return
        ids = sorted({r[0] for r in alive})
        if self._downloading() or not messagebox.askyesno(
                "Recover files",
                f"{len(alive)} file(s) in {len(ids)} album(s) are still on erome.\n\n"
                "Clear them from the archive and queue those albums so they download?"):
            return
        forget_entries(root, keys={f"{r[0]}/{r[1]}" for r in alive}, album_ids=ids)
        n = self.add_urls([album_url_for(a) for a in ids])
        self.log(f"Queued {n} album(s) holding recoverable files. Press Start.", "ok")

    def run_health(self):
        root = self._library_dir()
        if root is None:
            return
        self.run_task("Health check",
                      lambda stop: self._unless(
                          stop, (health_check(root), scan_library(root, stop), root)),
                      self._health_done)

    def _health_done(self, result):
        if result is None:
            self.log("Health check canceled.", "warn")
            return
        h, albums, root = result
        missing = sum(len(a["missing"]) for a in albums)
        with_missing = sum(1 for a in albums if a["missing"])
        dead = sum(a["dead"] for a in albums)
        size = sum(a["size"] for a in albums)
        part_bytes = 0
        for p in h["parts"]:
            try:
                part_bytes += p.stat().st_size
            except OSError:
                pass
        self.log("Health check", "info")
        self.log(f"  {len(albums)} album(s), {sum(a['present'] for a in albums)} file(s), "
                 f"{fmt_bytes(size)} on disk")
        self.log(f"  {missing} file(s) missing across {with_missing} album(s)"
                 + ("  -> Library > Repair missing files" if missing else ""),
                 "warn" if missing else "ok")
        self.log(f"  {dead} file(s) Erome no longer has", "dim" if dead else "ok")
        self.log(f"  {len(h['parts'])} partial download(s), {fmt_bytes(part_bytes)}"
                 + ("  (they resume automatically, or delete them from this tab)"
                    if h["parts"] else ""), "warn" if h["parts"] else "ok")
        self.log(f"  {len(h['scratch'])} leftover rename scratch file(s)",
                 "error" if h["scratch"] else "ok")
        for p in h["scratch"][:10]:
            self.log(f"      {p}", "error")
        self.log(f"  {len(h['zero'])} empty media file(s)", "warn" if h["zero"] else "ok")
        for p in h["zero"][:10]:
            self.log(f"      {p}", "warn")
        self.log(f"  {len(h['no_info'])} folder(s) with media but no info.json"
                 + ("  (older downloads; rename falls back to the folder name)"
                    if h["no_info"] else ""), "dim" if h["no_info"] else "ok")
        if root == Path(self.out_var.get().strip()):
            self.lib_albums = albums
            self._render_library()

    def clean_parts(self):
        root = self._library_dir()
        if root is None or not self._require_idle("delete partial downloads"):
            return
        self.run_task("Looking for partial downloads",
                      lambda stop: health_check(root)["parts"], self._clean_parts_done)

    def _clean_parts_done(self, parts):
        if not parts:
            self.log("No partial downloads found.", "ok")
            return
        size = 0
        for p in parts:
            try:
                size += p.stat().st_size
            except OSError:
                pass
        if not messagebox.askyesno(
                "Delete partial downloads",
                f"Delete {len(parts)} partial download(s), {fmt_bytes(size)}?\n\n"
                "They would otherwise resume from where they stopped."):
            return
        gone = 0
        for p in parts:
            try:
                p.unlink()
                gone += 1
            except OSError:
                pass
        self.log(f"Deleted {gone} partial download(s), freed {fmt_bytes(size)}.", "ok")
        self._update_free_space()

    def do_rebuild(self):
        root = self._library_dir()
        if root is None or not self._require_idle("rebuild the archive"):
            return
        self.run_task("Archive rebuild", lambda stop: rebuild_archive(root, self.post),
                      self._rebuild_done)

    def _rebuild_done(self, result):
        added, scanned, missing = result
        self.log(f"Archive rebuild: {scanned} file(s) recorded across all info.json, "
                 f"{added} key(s) added to {ARCHIVE_NAME}.", "ok")
        if missing:
            self.log(f"  {missing} recorded file(s) are not on disk. They were left OUT "
                     "of the archive on purpose, so they can still be downloaded.", "dim")
        if not scanned:
            self.log("  No info.json found. Either this isn't a library folder, or these "
                     "albums predate info.json.", "warn")

    def requeue_failed(self):
        root = self._library_dir()
        if root is None or not self._require_idle("requeue failed files"):
            return
        lines = read_lines(root / FAILED_NAME)
        if not lines:
            self.log(f"No entries in {FAILED_NAME}. Nothing to requeue.", "dim")
            return
        ids = set()
        for line in lines:
            parts = [p for p in urlparse(line).path.split("/") if p]
            if len(parts) >= 2:
                ids.add(parts[-2])
        forget_entries(root, album_ids=ids)
        n = self.add_urls([album_url_for(i) for i in sorted(ids)])
        try:
            write_text_atomic(root / FAILED_NAME, "")
        except OSError:
            pass
        self.log(f"Requeued {n} album(s) from {len(lines)} failed file(s); {FAILED_NAME} "
                 "cleared. Files that already arrived are skipped.", "ok")

    def find_dupes(self):
        root = self._library_dir()
        if root is None:
            return
        exts = MEDIA_EXT if self.dup_images_var.get() else VIDEO_EXT

        def job(stop):
            return self._unless(stop, find_duplicates(
                root, exts, stop=stop,
                progress=lambda i, n: self.q.put(("task_progress", f"Compared {i} of {n}...", i, n))))

        if self.run_task("Duplicate scan", job, lambda g: self._dupes_done(root, g)):
            self.log("Looking for identical files. Only same-size files are compared, "
                     "so this is quick.")

    def _dupes_done(self, root, groups):
        if groups is None:
            self.log("Duplicate scan canceled.", "warn")
            return
        if not groups:
            self.log("No duplicate files found.", "ok")
            return
        waste = sum(size * (len(paths) - 1) for size, paths in groups)
        extra = sum(len(paths) - 1 for _s, paths in groups)
        copies = "copy" if extra == 1 else "copies"
        self.log(f"Found {extra} extra {copies} in {len(groups)} group(s), "
                 f"{fmt_bytes(waste)} reclaimable.", "warn")

        win = tk.Toplevel(self.root)
        win.title("Duplicate files")
        win.geometry("900x520")
        win.transient(self.root)
        top = ttk.Frame(win, padding=12)
        top.pack(fill="both", expand=True)
        _s(ttk.Label(top, text=f"{extra} extra {copies}, {fmt_bytes(waste)} reclaimable"), "H2.TLabel").pack(anchor="w")
        self._muted(top, "In each group the oldest copy is kept where it is. The others "
                         f"move to the {DUP_DIR} folder inside your library (nothing is "
                         "deleted) and their albums remember that, so they are not "
                         "reported missing or downloaded again.", wrap=850).pack(
            anchor="w", pady=(4, 8))
        frame = ttk.Frame(top)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=("action",), show="tree headings", height=12)
        tree.heading("#0", text="File", anchor="w")
        tree.heading("action", text="Action", anchor="w")
        tree.column("#0", width=700, stretch=True)
        tree.column("action", width=120, stretch=False)
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=ys.set)
        tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        tree.tag_configure("group", foreground=self.pal["info"])
        tree.tag_configure("move", foreground=self.pal["warn"])
        for gi, (size, paths) in enumerate(groups[:500]):
            node = tree.insert("", "end", iid=f"g{gi}", open=gi < 30, tags=("group",),
                               text=f"{len(paths)} copies, {fmt_bytes(size)} each",
                               values=(f"frees {fmt_bytes(size * (len(paths) - 1))}",))
            for pi, p in enumerate(paths):
                try:
                    shown = str(p.relative_to(root))
                except ValueError:
                    shown = str(p)
                tree.insert(node, "end", text=shown, values=("keep" if pi == 0 else "move",),
                            tags=() if pi == 0 else ("move",))
        row = ttk.Frame(top)
        row.pack(fill="x", pady=(10, 0))

        def move():
            if not self._require_idle("move duplicates"):
                return
            if not messagebox.askyesno(
                    "Move duplicates", f"Move {extra} extra {copies} into {DUP_DIR}?",
                    parent=win):
                return
            win.destroy()
            self.run_task("Moving duplicates",
                          lambda stop: move_duplicates(root, groups, self.post, stop),
                          self._dupes_moved)

        self._btn(row, f"Move extra copies to {DUP_DIR}", move, "warning").pack(side="left")
        self._btn(row, "Close", win.destroy, "ghost").pack(side="right")

    def _dupes_moved(self, result):
        moved, freed = result
        self.log(f"Moved {moved} duplicate(s) into {DUP_DIR}, {fmt_bytes(freed)}. Delete "
                 f"that folder to reclaim the space, or use 'Put duplicates back'.", "ok")
        self._library_stale()

    def restore_dupes(self):
        root = self._library_dir()
        if root is None or not self._require_idle("put duplicates back"):
            return
        if not (root / DUP_LOG).exists():
            self.log(f"No {DUP_LOG} in this library. Nothing to put back.", "dim")
            return
        self.run_task("Restoring duplicates", lambda stop: restore_duplicates(root, self.post),
                      lambda r: self.log(f"Put back {r[0]} file(s)"
                                         + (f", {r[1]} could not be restored." if r[1] else "."),
                                         "ok" if r[0] else "dim"))

    # ------------------------------------------------------------ settings actions
    def _set_login_pill(self, state):
        self._login_state = state
        text, style = {
            None: ("Login: not checked", "ghost"),
            "checking": ("Checking login...", "ghost"),
            True: ("Logged in", "success"),
            False: ("Not logged in", "danger"),
        }[state]
        self.login_btn.configure(text=text)
        if HAS_TB:
            # bootstyle= is only reliable on tb.* widgets across ttkbootstrap
            # versions, which is why this button is always created as one
            if style == "ghost":
                _s(self.login_btn, "Ghost.TButton")
            else:
                self.login_btn.configure(bootstyle=style)

    def test_login(self):
        if self._login_state == "checking":
            return
        self._set_login_pill("checking")
        cookie, browser = self.cookie_var.get(), self.browser_var.get()

        def job():
            try:
                s = make_session(use_browser_cookies=True, cookie_string=cookie,
                                 preferred_browser=browser, log=lambda m: self.post(m, "dim"))
                ok, detail = check_login(s)
            except Exception as e:
                ok, detail = False, repr(e)
            self.q.put(("call", self._login_result, (ok, detail)))

        threading.Thread(target=job, daemon=True).start()

    def _login_result(self, ok, detail):
        self._set_login_pill(bool(ok))
        self.log(("Login check passed: " if ok else "Login check FAILED: ") + detail,
                 "ok" if ok else "error")
        if not ok:
            self.log("Click the login button again (or Settings > Login > Log in...) to "
                     "sign in from here.", "dim")

    def test_ntfy(self):
        """Test every notification: the desktop one, and each address."""
        text = self.ntfy_var.get().strip()
        if self.desk_done_var.get() or self.desk_watch_var.get():
            shown = desktop_notify(notify_title(self.discreet_var.get()),
                                   "Test notification. It works.")
            self.log("Desktop notification sent." if shown else
                     "This system has no way to show desktop notifications"
                     + ("" if sys.platform.startswith(("win", "darwin")) else
                        " (install notify-send, often in a package called libnotify-bin)")
                     + ".", "ok" if shown else "warn")
        elif not text:
            self.log("Nothing to test: desktop notifications are off and there is no "
                     "phone / chat address.", "warn")
        if not text:
            return
        title = notify_title(self.discreet_var.get())

        def job():
            sent, problems = send_notifications(text, title, "Test notification. It works.")
            if sent:
                self.post(f"Test sent to {sent} address(es).", "ok")
            for p in problems:
                self.post(f"Test not sent to {p}.", "error")

        threading.Thread(target=job, daemon=True).start()

    def change_theme(self):
        if not HAS_TB:
            return
        try:
            self.style.theme_use(self.theme_var.get())
        except tk.TclError as e:
            self.log(f"Could not switch theme: {e}", "warn")
            return
        self._apply_styles()
        self._schedule_save()

    def _update_template_preview(self):
        template = self.layout_var.get().strip() or DEFAULT_TEMPLATE
        try:
            rel = build_rel_path(template, title="Example Album Title", album_id="AbCd1234",
                                 uploader="someuser", fname="wsGgFXVH_720p.mp4", n=3, total=12)
            text = "Example:  " + str(rel).replace("\\", "/")
            style = "Ok.TLabel"
            if "/" not in template and "{id}" not in template:
                text += "     (flat layout without {id}: albums can collide)"
                style = "Warn.TLabel"
        except Exception as e:
            text, style = f"Template error: {e}", "Error.TLabel"
        self.preview_lbl.configure(text=text)
        _s(self.preview_lbl, style)

    # ------------------------------------------------------------ login
    def login_click(self):
        """The header button: test the session, or go straight to the login
        dialog when we already know it is dead."""
        if self._login_state is False:
            self.open_login()
        else:
            self.test_login()

    def _apply_login(self, cookie, user_agent=None):
        """Adopt a working session cookie and keep it for next launch.
        user_agent is the ID of the browser the session was made in: a string
        (empty for "the default") replaces the saved one, None leaves it alone."""
        if user_agent is not None:
            if user_agent:
                self.cfg["cookie_user_agent"] = user_agent
            else:
                self.cfg.pop("cookie_user_agent", None)
            set_user_agent(user_agent)
        self.cookie_var.set(cookie)
        self.remember_cookie_var.set(True)
        self._set_login_pill(True)
        self._save_config()

    def forget_login(self):
        self.cookie_var.set("")
        self.remember_cookie_var.set(False)
        self.cfg.pop("login_secret", None)
        self.cfg.pop("cookie_user_agent", None)
        set_user_agent("")
        self._set_login_pill(None)
        self._save_config()
        shutil.rmtree(LOGIN_PROFILE_DIR, ignore_errors=True)
        self._update_login_note()
        self.log("Saved session, remembered password and the login window's browser "
                 "profile removed from this PC.", "ok")

    def _update_login_note(self):
        user = self.cfg.get("login_user")
        if self.cfg.get("login_secret") and user:
            text = (f"Password for {user} is remembered (encrypted by Windows). An expired "
                    "session is renewed automatically when Erome allows it.")
        elif self.cfg.get("saved_cookie"):
            text = "A session is saved on this PC. Log in again only when it expires."
        elif user:
            text = f"Last logged in as {user}. The password is not stored."
        else:
            text = "Not logged in from the app yet."
        self.login_note.configure(text=text)

    def _relogin(self, then=None):
        """The session is dead. Renew it silently if a password is remembered,
        otherwise ask. 'then' runs after a successful login."""
        user, secret = self.cfg.get("login_user", ""), self.cfg.get("login_secret", "")
        recently = time.monotonic() - self._relogin_at < 120
        if not (user and secret) or recently:
            self.open_login(after=then, note="Your Erome session has expired."
                            + (" Automatic login did not fix it." if recently else ""))
            return
        self._relogin_at = time.monotonic()
        self.log("Session expired. Logging in again with the remembered password...", "dim")

        def job():
            cookie = auto_login(user, secret, self.post)
            self.q.put(("call", finish, (cookie,)))

        def finish(cookie):
            if cookie:
                self._apply_login(cookie)
                if then:
                    then()
            else:
                self.open_login(after=then, note="Your Erome session has expired and "
                                                 "automatic login did not work.")

        threading.Thread(target=job, daemon=True).start()

    def open_login(self, after=None, note=""):
        """Log in to Erome. Erome's login form has a Cloudflare captcha, so this
        opens a real browser window when one is available. The built-in form is
        only a fallback, and can only work if Erome ever drops the captcha."""
        if self._login_win is not None and self._login_win.winfo_exists():
            self._login_win.lift()
            return
        if not find_cdp_browser():
            self.log("No Edge, Chrome, Brave or Chromium found for the login window, "
                     "so the built-in form is used instead, and Erome's captcha will "
                     "probably block it. Either install one of those browsers, or log in "
                     "to Erome in a normal Firefox window and pick firefox under Settings "
                     "> Login > Read cookies from.", "warn")
            self._form_login(after, note)
        elif not websocket_available():
            self._offer_websocket(lambda: self.open_login(after, note),
                                  lambda: self._form_login(after, note))
        else:
            self._browser_login(after, note)

    def _offer_websocket(self, then, otherwise):
        """The browser login needs websocket-client. Offer to install it."""
        if FROZEN:
            self.log("This build is missing websocket-client, so the login window "
                     "cannot be used. Download the app again.", "error")
            otherwise()
            return
        if not messagebox.askyesno(
                "Log in to Erome",
                "Erome's login page has a Cloudflare captcha that only a real browser "
                "can pass, so logging in happens in a separate browser window.\n\n"
                "That needs one small Python package:\n\n    websocket-client\n\n"
                "Install it now? It takes a few seconds."):
            otherwise()
            return

        def job(stop):
            proc = subprocess.run(
                [sys.executable, "-m", "pip", "install", "websocket-client"],
                capture_output=True, text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return proc.returncode, (proc.stderr or proc.stdout or "")[-600:]

        def done(result):
            code, out = result
            if code != 0:
                self.log(f"pip could not install websocket-client: {out}", "error")
                return
            import importlib
            importlib.invalidate_caches()
            if not websocket_available():
                self.log("websocket-client installed, but Python still cannot load it. "
                         "Restart the app and try again.", "error")
                return
            self.log("Installed websocket-client.", "ok")
            then()

        self.run_task("Installing websocket-client", job, done)

    def _browser_login(self, after=None, note=""):
        """Log in through a real browser window. Only the session cookies are
        taken from it; the window and its profile stay separate from your own
        browsing."""
        win = self._login_win = tk.Toplevel(self.root)
        win.title("Log in to Erome")
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=18)
        body.pack(fill="both", expand=True)
        if note:
            _s(ttk.Label(body, text=note, wraplength=380, justify="left"),
               "Warn.TLabel").pack(anchor="w", pady=(0, 10))
        ttk.Label(body, text="A browser window is opening on Erome's login page.",
                  wraplength=380, justify="left").pack(anchor="w")
        self._muted(body, "Log in there and tick Remember Me. If a captcha appears, "
                          "complete it. This window closes by itself as soon as the "
                          "login works. The login window has its own browser profile, "
                          "separate from your normal browsing.",
                    wrap=380).pack(anchor="w", pady=(6, 10))
        status = _s(ttk.Label(body, text="Opening the browser...", wraplength=380,
                              justify="left"), "Muted.TLabel")
        status.pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(12, 0))
        stop = threading.Event()

        def cancel():
            stop.set()
            if win.winfo_exists():
                win.destroy()

        def retry():
            if win.winfo_exists():
                win.destroy()
            self.open_login(after, note)

        self._btn(row, "Cancel", cancel, "ghost").pack(side="right")
        retry_btn = self._btn(row, "Try again", retry, "success")
        win.protocol("WM_DELETE_WINDOW", cancel)
        win.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 3)
        win.geometry(f"+{x}+{y}")

        def job():
            try:
                extra = {}
                header, info = browser_login(self.post, stop, info=extra)
                result = ("ok", header, (info, extra.get("user_agent", "")))
            except InterruptedError:
                result = ("canceled", "", "")
            except LoginError as e:
                result = ("failed", str(e), "")
            except Exception as e:
                result = ("failed", repr(e), "")
            self.q.put(("call", finish, result))

        def finish(outcome, a, b):
            if outcome == "ok":
                report, agent = b
                self._apply_login(a, user_agent=agent)
                self._update_login_note()
                if win.winfo_exists():
                    win.destroy()
                self.log("Logged in through the browser window. Session saved.", "ok")
                self.log(f"  cookies: {report}", "dim")
                if after:
                    after()
            elif outcome == "canceled":
                self.log("Login canceled.", "dim")
            else:
                self.log(f"Login failed: {a}", "error")
                if win.winfo_exists():
                    status.configure(text=f"Login failed: {a}")
                    _s(status, "Error.TLabel")
                    retry_btn.pack(side="right", padx=8)

        threading.Thread(target=job, daemon=True).start()
        status.configure(text="Waiting for you to log in in the browser window...")

    def _form_login(self, after=None, note=""):
        """The built-in login form. Only cookies are kept, plus the password if
        (and only if) the user asks for it to be remembered and Windows can
        encrypt it. Blocked while Erome's login has a script captcha."""
        if self._login_win is not None and self._login_win.winfo_exists():
            self._login_win.lift()
            return
        win = self._login_win = tk.Toplevel(self.root)
        win.title("Log in to Erome")
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=18)
        body.pack(fill="both", expand=True)
        if note:
            _s(ttk.Label(body, text=note, wraplength=380, justify="left"),
               "Warn.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        user_var = tk.StringVar(value=self.cfg.get("login_user", ""))
        pass_var, cap_var = tk.StringVar(), tk.StringVar()
        keep_var = tk.BooleanVar(value=bool(self.cfg.get("login_secret")))
        ttk.Label(body, text="Username or email").grid(row=1, column=0, sticky="w", pady=4)
        user_ent = ttk.Entry(body, textvariable=user_var, width=34)
        user_ent.grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=4)
        ttk.Label(body, text="Password").grid(row=2, column=0, sticky="w", pady=4)
        pass_ent = ttk.Entry(body, textvariable=pass_var, show="*", width=34)
        pass_ent.grid(row=2, column=1, sticky="ew", padx=(10, 0), pady=4)

        cap_lbl = ttk.Label(body, text="Type the characters")
        cap_img = ttk.Label(body)
        cap_ent = ttk.Entry(body, textvariable=cap_var, width=34)

        keep = self._check(body, "Remember my password on this PC", keep_var)
        keep.grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))
        if SECRETS_AVAILABLE:
            hint = ("Encrypted by Windows for your account, so an expired session can be "
                    "renewed without asking. Leave it off and only the session cookie is kept.")
        else:
            keep.configure(state="disabled")
            keep_var.set(False)
            hint = "Password storage needs Windows. Only the session cookie is kept."
        self._muted(body, hint, wrap=380).grid(row=6, column=0, columnspan=2, sticky="w",
                                               pady=(2, 10))
        status = _s(ttk.Label(body, text="Contacting erome...", wraplength=380,
                              justify="left"), "Muted.TLabel")
        status.grid(row=7, column=0, columnspan=2, sticky="w")
        row = ttk.Frame(body)
        row.grid(row=8, column=0, columnspan=2, sticky="e", pady=(12, 0))
        go = self._btn(row, "Log in", lambda: submit(), "success", state="disabled", width=10)
        go.pack(side="right")
        self._btn(row, "Cancel", win.destroy, "ghost").pack(side="right", padx=8)

        state = {"session": bare_session(), "form": None, "image": None}

        def say(text, style="Muted.TLabel"):
            if win.winfo_exists():
                status.configure(text=text)
                _s(status, style)

        def load_form():
            say("Contacting erome...")
            state["session"] = session = bare_session()

            def job():
                try:
                    form, err = fetch_login_form(session), None
                except Exception as e:
                    form, err = None, str(e)
                self.q.put(("call", on_form, (form, err)))

            threading.Thread(target=job, daemon=True).start()

        def on_form(form, err):
            if not win.winfo_exists():
                return
            if form is None:
                say(f"Could not load the login form: {err}", "Error.TLabel")
                return
            state["form"] = form
            if form["blocker"]:
                say(form["blocker"], "Error.TLabel")
                return
            if form["captcha_field"]:
                image = None
                data = form["captcha_image"]
                if data:
                    try:
                        import io
                        from PIL import Image, ImageTk
                        image = ImageTk.PhotoImage(Image.open(io.BytesIO(data)))
                    except Exception:
                        try:
                            import base64
                            image = tk.PhotoImage(data=base64.b64encode(data))
                        except Exception:
                            image = None
                if image is None:
                    say("Erome asks for an image captcha here and it could not be "
                        "displayed. Log in with Firefox instead.", "Error.TLabel")
                    return
                state["image"] = image          # keep a reference or Tk drops it
                cap_img.configure(image=image)
                cap_img.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=(8, 2))
                cap_lbl.grid(row=4, column=0, sticky="w", pady=4)
                cap_ent.grid(row=4, column=1, sticky="ew", padx=(10, 0), pady=4)
                cap_var.set("")
            go.configure(state="normal")
            say("")

        def submit():
            user, password = user_var.get().strip(), pass_var.get()
            form = state["form"]
            if not form or not user or not password:
                say("Enter your username and password.", "Warn.TLabel")
                return
            if form["captcha_field"] and not cap_var.get().strip():
                say("Type the characters from the picture.", "Warn.TLabel")
                return
            go.configure(state="disabled")
            say("Logging in...")
            session, captcha, remember = state["session"], cap_var.get().strip(), keep_var.get()

            def job():
                try:
                    ok, detail = submit_login(session, form, user, password, captcha)
                except Exception as e:
                    ok, detail = False, str(e)
                cookie = cookie_header(session) if ok else ""
                secret = protect_secret(password) if (ok and remember) else ""
                info = describe_cookies(session) if ok else ""
                self.q.put(("call", on_result,
                            (ok, detail, cookie, user, secret, remember, info)))

            threading.Thread(target=job, daemon=True).start()

        def on_result(ok, detail, cookie, user, secret, remember, info):
            if not ok:
                if win.winfo_exists():
                    pass_var.set("")
                    load_form()     # the token (and any captcha) is single use
                    say(f"Login failed: {detail}", "Error.TLabel")
                return
            self.cfg["login_user"] = user
            if secret:
                self.cfg["login_secret"] = secret
            else:
                self.cfg.pop("login_secret", None)
            self._apply_login(cookie)
            self._update_login_note()
            if win.winfo_exists():
                win.destroy()
            extra = ""
            if remember and not secret:
                extra = " Windows could not encrypt the password, so it was NOT stored."
            elif secret:
                extra = " Password remembered (encrypted)."
            self.log(f"Logged in as {user}. Session saved." + extra, "ok")
            self.log(f"  cookies: {info}", "dim")
            if not (state["form"] or {}).get("remember_field"):
                self.log("  Erome's form had no 'remember me' box I could recognize, so "
                         "this session may expire quickly.", "warn")
            if after:
                after()

        for ent in (user_ent, pass_ent, cap_ent):
            ent.bind("<Return>", lambda e: submit())
        (pass_ent if user_var.get() else user_ent).focus_set()
        win.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 3)
        win.geometry(f"+{x}+{y}")
        load_form()

    def _take_cookie(self, text):
        """A login handed over by the userscript (clipboard text that starts
        with the marker). Returns True if the text was one, whatever happened
        next: the caller must not treat it as album links."""
        if not text or not text.startswith(COOKIE_MARKER):
            return False
        cookie = text[len(COOKIE_MARKER):].strip()
        try:    # a session cookie should not sit on the clipboard
            self.root.clipboard_clear()
            self.root.clipboard_append("")
        except tk.TclError:
            pass
        self._clip_last = ""
        if not cookie:
            return True
        self.log("Login received from the userscript. Checking it...", "dim")

        def job():
            session = make_session(False, cookie, log=lambda m: None)
            self.q.put(("call", finish, (session_logged_in(session),)))

        def finish(ok):
            if ok:
                self._apply_login(cookie)
                self.log("That session works. Saved; you can close the private window.", "ok")
            else:
                self._set_login_pill(False)
                self.log("The cookies the userscript could read do not log in. Erome's "
                         "session cookie is almost certainly marked HttpOnly, which no "
                         "userscript can read. Use the Log in button instead.", "error")

        threading.Thread(target=job, daemon=True).start()
        return True

    # ------------------------------------------------------------ background
    def notify(self, message, desktop=True, remote=True, quiet=None):
        """Tell the user something happened: a desktop notification (if asked
        for) and the phone / chat addresses (if any), without blocking. quiet
        is the wording used when Discreet wording is on: counts, no names."""
        discreet = self.discreet_var.get()
        title = notify_title(discreet)
        if discreet and quiet is not None:
            message = quiet
        if desktop:
            desktop_notify(title, message)
        text = self.ntfy_var.get().strip()
        if remote and text:
            def job():
                _sent, problems = send_notifications(text, title, message)
                for p in problems:
                    self.post(f"Notification not sent to {p}.", "warn")
            threading.Thread(target=job, daemon=True).start()

    def hide_window(self):
        """Close to the tray (Windows, Linux), the Dock (Mac), or the taskbar."""
        if sys.platform == "darwin":
            self.root.withdraw()
            how = "Click its icon in the Dock to bring it back."
        elif self.tray.start():
            _DESKTOP_HOOK["fn"] = self.tray.notify
            self.root.withdraw()
            how = "Use the tray icon to bring it back or quit."
        else:
            self.root.iconify()
            how = ("Minimized to the taskbar: there is no tray icon because "
                   + ("this desktop has no tray area." if Tray.available() else
                      "pystray is not installed (python -m pip install pystray)."))
        if not self._hidden:
            self._hidden = True
            self.log("Still running in the background. Watchlist checks and downloads "
                     "carry on. " + how, "dim")
            if not self.cfg.get("told_hidden") and (self.desk_done_var.get()
                                                    or self.desk_watch_var.get()):
                self.cfg["told_hidden"] = True
                self._schedule_save()
                desktop_notify(notify_title(self.discreet_var.get()),
                               "Still running in the background. " + how)

    def show_window(self):
        self._hidden = False
        self.tray.stop()
        _DESKTOP_HOOK["fn"] = None
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            pass

    def _tray_action(self, name):
        if name == "show":
            self.show_window()
        elif name == "check":
            self.auto_check(force=True)
        elif name == "start":
            self.show_window()      # start() may need to ask or explain something
            self.start()
        elif name == "quit":
            self.show_window()
            self.quit_app()

    def start_background(self):
        """Things that only make sense in a real session, so they start from
        main() and not from building the window: answering a second launch,
        and on macOS, the Dock icon bringing a hidden window back."""
        try:
            self._stop_instance = serve_instance(
                lambda: self.q.put(("call", self.show_window, ())))
        except OSError:
            self._stop_instance = None
        if sys.platform == "darwin":
            try:
                self.root.createcommand("::tk::mac::ReopenApplication", self.show_window)
            except tk.TclError:
                pass
        self._later("autowatch", 60_000, self._auto_tick)
        self._later("runlog", 2000, self._run_log_tick)

    def _run_log_tick(self):
        try:
            self.pull_run_log()
        finally:
            self._later("runlog", 30_000, self._run_log_tick)

    def pull_run_log(self):
        """Copy what scheduled runs wrote to the run log into the activity log:
        everything since this window last looked, or, the first time for a
        library, the most recent run. Returns the number of lines shown."""
        out = self.out_var.get().strip()
        if not out:
            return 0
        path = Path(out) / RUN_LOG
        seen = self.cfg.get("run_log_seen") or {}
        known = isinstance(seen, dict) and seen.get("path") == str(path)
        try:
            offset = int(seen.get("offset") or 0) if known else 0
        except (TypeError, ValueError):
            offset = 0
        lines, new = read_run_log(path, offset)
        if not known:
            starts = [i for i, ln in enumerate(lines) if RUN_LOG_START in ln[2]]
            lines = lines[starts[-1]:] if starts else []
        if not known or new != offset:
            self.cfg["run_log_seen"] = {"path": str(path), "offset": new}
            self._schedule_save()
        for date, clock, msg, level in lines:
            if RUN_LOG_START in msg:
                self._run_log_open = True
                self.log(f"Scheduled run, {date} (from {RUN_LOG}):", "dim", when=clock)
                continue
            if not self._run_log_open:
                self._run_log_open = True
                self.log(f"Scheduled run, {date}, continued:", "dim", when=clock)
            self.log("   " + msg, level, when=clock)
            if msg.startswith(RUN_LOG_ENDS):
                self._run_log_open = False
        return len(lines)

    def _auto_tick(self):
        try:
            self.auto_check()
        finally:
            self._later("autowatch", 60_000, self._auto_tick)

    def auto_check(self, force=False):
        """The watchlist check that runs by itself every N hours (or from the
        tray menu). Quietly does nothing when it is not due or is busy."""
        every = self._num(self.autowatch_var, 0, int, 0, 168)
        anything = bool(self.watch or self.watched_albums)
        if not anything or (not force and not every):
            if force and not anything:
                self.log("The watchlist is empty.", "warn")
            return False
        try:
            last = float(self.cfg.get("watch_auto_at") or 0)
        except (TypeError, ValueError):
            last = 0
        if not force and 0 <= time.time() - last < every * 3600:
            return False
        if self.listing and self.listing.is_alive():
            return False
        self._auto_check = {"new": 0, "names": []}
        if self.watch and not self._start_listing(
                [{"kind": "watch", "name": n, "url": f"{BASE}/{n}"}
                 for n in sorted(self.watch, key=str.lower)]):
            self._auto_check = None
            return False
        self.cfg["watch_auto_at"] = int(time.time())
        self._schedule_save()
        self.log("Checking the watchlist" + (" (automatic)." if not force else "."), "dim")
        if not self.watch:     # only watched albums: nothing to list first
            self._auto_check_done()
        return True

    def _auto_check_done(self):
        found, self._auto_check = self._auto_check, None
        if found is None:
            return
        rechecks = self.queue_watched_albums() if self.watched_albums else 0
        if not found["new"]:
            if rechecks:
                starting = (self.autodl_var.get() and not self._downloading()
                            and not (self.task and self.task.is_alive())
                            and bool(self.out_var.get().strip())
                            and not foreign_run(self.out_var.get().strip()))
                self.log(f"{rechecks} watched album(s) queued to look at again."
                         + (" Starting." if starting else ""), "dim")
                if starting:
                    self.start()
            return
        names = ", ".join(found["names"][:4]) + (" and more" if len(found["names"]) > 4 else "")
        # only start when nothing could make start() stop to ask a question,
        # because the window may be hidden and nobody would see it
        starting = (self.autodl_var.get() and not self._downloading()
                    and not (self.task and self.task.is_alive())
                    and bool(self.out_var.get().strip())
                    and not foreign_run(self.out_var.get().strip()))
        then = "Downloading now." if starting else "Added to the queue."
        msg = f"{found['new']} new album(s) from {names}. {then}"
        self.log(msg, "ok")
        self.notify(msg, desktop=self.desk_watch_var.get(),
                    quiet=f"{found['new']} new album(s) found. {then}")
        if starting:
            self.start()

    # ------------------------------------------------------------ donations
    def donate(self):
        kind, target = donate_target()
        if kind == "url":
            webbrowser.open(target)
            self.log("Opened the donation page in your browser. Thank you!", "ok")
        elif kind == "addresses":
            self._tip_window(target)

    def _open_wallet(self, label, address):
        uri = payment_uri(label, address)
        if uri == address or not open_path(uri):
            self.log(f"No wallet app on this computer opens {coin_ticker(label)} links. "
                     "Scan the code with your phone instead, or copy the address.", "warn")
            return False
        self.log(f"Asked your wallet app to send {coin_ticker(label)}. Thank you!", "ok")
        return True

    def _tip_window(self, pairs):
        win = getattr(self, "_tip_win", None)
        if win is not None and win.winfo_exists():
            win.lift()
            return
        win = self._tip_win = tk.Toplevel(self.root)
        win.title(DONATE_LABEL)
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=18)
        body.pack(fill="both", expand=True)
        _s(ttk.Label(body, text=DONATE_LABEL), "H1.TLabel").pack(anchor="w")
        self._muted(body, f"{APP_NAME} is free. If it saves you time, a donation keeps things "
                          "running smoothly. Thank you!", wrap=520).pack(anchor="w",
                                                                         pady=(2, 12))
        coin_var = tk.StringVar(value=pairs[0][0])
        row = ttk.Frame(body)
        row.pack(anchor="w")
        for label, _addr in pairs:
            if HAS_TB:
                rb = tb.Radiobutton(row, text=label, value=label, variable=coin_var,
                                    bootstyle="info-outline-toolbutton",
                                    command=lambda: show())
            else:
                rb = ttk.Radiobutton(row, text=label, value=label, variable=coin_var,
                                     command=lambda: show())
            rb.pack(side="left", padx=(0, 4))

        mid = ttk.Frame(body)
        mid.pack(fill="x", pady=(12, 0))
        qr_lbl = tk.Label(mid, borderwidth=0, highlightthickness=0)
        qr_lbl.pack(side="left", anchor="n")
        side = ttk.Frame(mid)
        side.pack(side="left", fill="both", expand=True, padx=(16, 0))
        how = self._muted(side, "", wrap=250)
        how.pack(anchor="w")
        addr_ent = ttk.Entry(side, width=34)
        addr_ent.pack(fill="x", pady=(10, 6))
        btns = ttk.Frame(side)
        btns.pack(fill="x")
        wallet_btn = self._btn(btns, "Open my wallet app", lambda: self._open_wallet(
            coin_var.get(), dict(pairs)[coin_var.get()]), "success")
        wallet_btn.pack(side="left")
        status = self._muted(side, " ", wrap=250)

        def copy():
            self._copy(dict(pairs)[coin_var.get()])
            status.configure(text=f"{coin_ticker(coin_var.get())} address copied.")
        self._btn(btns, "Copy address", copy, "ghost").pack(side="left", padx=6)
        status.pack(anchor="w", pady=(8, 0))

        def show():
            label = coin_var.get()
            addr = dict(pairs)[label]
            uri = payment_uri(label, addr)
            img = qr_image(uri)
            if img is not None:
                from PIL import ImageTk
                win._qr = ImageTk.PhotoImage(img, master=win)   # keep it, or Tk shows nothing
                qr_lbl.configure(image=win._qr)
                qr_lbl.pack(side="left", anchor="n")
                first = f"Scan the code with the wallet on your phone. Most wallet and " \
                        f"exchange apps have a Scan or Send button that reads it."
            else:
                qr_lbl.pack_forget()
                first = "Copy the address into your wallet's Send screen."
            how.configure(text=f"{first} Or open a {coin_ticker(label)} wallet on this "
                               "computer with the address already filled in.")
            addr_ent.configure(state="normal")
            addr_ent.delete(0, "end")
            addr_ent.insert(0, addr)
            addr_ent.configure(state="readonly")
            wallet_btn.configure(state="normal" if uri != addr else "disabled")
            status.configure(text=" ")

        bottom = ttk.Frame(body)
        bottom.pack(fill="x", pady=(14, 0))
        self._muted(bottom, "Send each coin only to its own address.", wrap=300).pack(
            side="left")
        self._btn(bottom, "Close", win.destroy, "ghost").pack(side="right")
        if donate_link():
            self._btn(bottom, "Pay by card or another coin", lambda: (
                webbrowser.open(donate_link()),
                self.log("Opened the donation page in your browser. Thank you!", "ok")),
                "info-outline").pack(side="right", padx=6)
        show()
        self._center(win)

    # ------------------------------------------------------------ proxy
    def test_proxy(self):
        """Fetch Erome's front page through the proxy (or directly, when the
        field is empty) and say what happened."""
        try:
            url = clean_proxy(self.proxy_var.get())
        except ValueError as e:
            self.log(f"That proxy address will not work: {e}.", "error")
            return
        set_proxy(url)
        how = f"through {urlparse(url).scheme} proxy {urlparse(url).hostname}" if url \
            else "directly (no proxy set)"
        self.log(f"Contacting Erome {how}...", "dim")

        def job():
            t0 = time.monotonic()
            try:
                r = bare_session().get(BASE + "/", timeout=20)
                msg = (f"Erome answered {how} in {time.monotonic() - t0:.1f}s "
                       f"(HTTP {r.status_code}).", "ok" if r.status_code < 400 else "warn")
            except Exception as e:
                text = str(e)
                if "SOCKS" in text and "dependencies" in text:
                    text = ("SOCKS proxies need one more package: pip install "
                            "\"requests[socks]\"")
                msg = (f"Could not reach Erome {how}: {scrub(text)[:300]}", "error")
            self.post(*msg)

        threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------ export / import
    def _setting_vars(self):
        return {"media_filter": self.filter_var, "min_video_sec": self.mindur_var,
                "max_video_sec": self.maxdur_var, "skip_words": self.skipwords_var,
                "only_words": self.onlywords_var, "path_template": self.layout_var,
                "parallel": self.parallel_var, "file_delay": self.fdelay_var,
                "album_delay": self.adelay_var, "speed_limit_mbps": self.speed_var,
                "browser": self.browser_var, "auto_rename": self.auto_rename_var,
                "watch_clipboard": self.clip_var, "ntfy_url": self.ntfy_var,
                "theme": self.theme_var, "check_updates": self.updates_var,
                "proxy": self.proxy_var, "schedule_time": self.sched_var,
                "desktop_on_finish": self.desk_done_var, "desktop_on_new": self.desk_watch_var,
                "discreet_notify": self.discreet_var,
                "keep_running": self.tray_var, "watch_every_hours": self.autowatch_var,
                "watch_auto_download": self.autodl_var, "album_watch_days": self.album_days_var}

    def _apply_settings(self, settings):
        """Put a set of settings into the window, then save them."""
        old_theme = self.theme_var.get()
        for key, var in self._setting_vars().items():
            if key in settings:
                val = settings[key]
                var.set(bool(val) if isinstance(var, tk.BooleanVar) else str(val))
        if HAS_TB and self.theme_var.get() != old_theme:
            if self.theme_var.get() in self.style.theme_names():
                self.change_theme()
            else:
                self.theme_var.set(old_theme)
        self._save_config()

    def export_settings_file(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json", initialfile=f"erome_suite_settings_{now_stamp()}.json",
            filetypes=[("Erome Suite settings", "*.json"), ("All files", "*.*")])
        if not path:
            return
        self._save_config()
        try:
            write_json_atomic(Path(path), export_settings(self.cfg))
        except OSError as e:
            self.log(f"Could not write the export: {e}", "error")
            return
        self.log(f"Settings, watchlist and queue exported to {path}. Your Erome login is "
                 "not in it. Notification addresses and a proxy are, and those can "
                 "contain passwords, so keep the file to yourself.", "ok")

    def import_settings_file(self):
        if not self._require_idle("import settings"):
            return
        path = filedialog.askopenfilename(
            filetypes=[("Erome Suite settings", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            settings, library, watch, queue_items, watched = read_settings_export(path)
        except ValueError as e:
            self.log(f"Nothing was imported: {e}.", "error")
            return
        self._apply_settings(settings)
        added = [n for n in watch if n not in self.watch]
        for name in added:
            self.watch[name] = watch[name]
        new_albums = [a for a in watched if a not in self.watched_albums]
        for aid in new_albums:
            self.watched_albums[aid] = watched[aid]
        before = len(self.rows)
        for item in queue_items:
            if item[0] not in self.rows:
                self._add_row(item[0], title=item[1] if len(item) > 1 else None,
                              uploader=item[2] if len(item) > 2 else None)
        if library and Path(library).is_dir() and library != self.out_var.get():
            self.out_var.set(library)
            lib_note = f" Library set to {library}."
        elif library and library != self.out_var.get():
            lib_note = (f" The library folder in the file ({library}) does not exist on "
                        "this PC, so yours was kept.")
        else:
            lib_note = ""
        self._refresh_watch_tree()
        self._refresh_watched_albums()
        self._refresh_counts()
        self._save_config()
        self.log(f"Imported {len(settings)} setting(s), {len(added)} new watchlist "
                 f"profile(s), {len(new_albums)} new watched album(s) and "
                 f"{len(self.rows) - before} queued album(s).{lib_note} "
                 "Log in again on this PC if you use My liked albums.", "ok")

    def reset_settings(self):
        if not self._require_idle("reset the settings"):
            return
        if not messagebox.askyesno(
                APP_NAME, "Put every setting back to its default?\n\nYour library, "
                          "login, watchlist and queue are kept.", parent=self.root):
            return
        self._apply_settings(dict(DEFAULT_SETTINGS, theme=self.theme_var.get()))
        self.log("Settings are back to their defaults.", "ok")

    # ------------------------------------------------------------ updates
    def start_update_check(self, force=False):
        """Look for a newer release in the background. Automatic checks happen
        at most once a day and can be turned off; force is the Check now button."""
        repo = update_repo()
        if not repo:
            if force:
                self.log("This copy does not know where its releases are published, "
                         "so it cannot check for updates.", "warn")
            return
        if not force:
            if not self.updates_var.get():
                return
            known = self.cfg.get("update_latest") or ""
            if is_newer(known):     # found by an earlier check, still not installed
                self._show_update(known)
            try:
                last = float(self.cfg.get("update_checked_at") or 0)
            except (TypeError, ValueError):
                last = 0
            if 0 <= time.time() - last < UPDATE_INTERVAL:
                return

        def job():
            try:
                result = (latest_release(repo), None)
            except Exception as e:
                result = (None, e)
            self.q.put(("call", done, result))

        def done(tag, err):
            if err is not None:
                if force:
                    self.log(f"Could not check for updates: {err}", "warn")
                return      # an automatic check fails quietly and tries next launch
            self.cfg["update_checked_at"] = int(time.time())
            self.cfg["update_latest"] = tag or ""
            self._save_config()
            if tag and is_newer(tag):
                self._show_update(tag, force)
            elif force:
                self.log(f"You have the newest version ({VERSION}).", "ok")

        threading.Thread(target=job, daemon=True).start()

    def _show_update(self, tag, force=False):
        """A bar under the header saying a newer version exists."""
        if tag == self.cfg.get("update_skipped") and not force:
            return
        self._hide_update()
        new = tag.lstrip("vV")
        bar = self._banner = ttk.Frame(self.root, padding=(14, 0, 14, 8))
        bar.pack(fill="x", before=self.paned)
        _s(ttk.Label(bar, text=f"Version {new} is available. You have {VERSION}."),
           "Warn.TLabel").pack(side="left")
        self._btn(bar, "Get it", lambda: webbrowser.open(releases_url(update_repo())),
                  "success").pack(side="left", padx=(12, 6))
        self._btn(bar, "Not now", self._hide_update, "ghost").pack(side="left")

        def skip():
            self.cfg["update_skipped"] = tag
            self._save_config()
            self._hide_update()
        self._btn(bar, "Skip this version", skip, "ghost").pack(side="left", padx=6)
        self.log(f"Version {new} is available. You have {VERSION}.", "warn")

    def _hide_update(self):
        if self._banner is not None:
            self._banner.destroy()
            self._banner = None

    # ------------------------------------------------------------ diagnostics
    def _center(self, win):
        win.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - win.winfo_width()) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - win.winfo_height()) // 3)
        win.geometry(f"+{x}+{y}")

    def diagnostics_text(self):
        tail = self.log_text.get("1.0", "end-1c").splitlines()[-80:]
        try:
            tkv = str(self.root.tk.call("info", "patchlevel"))
        except tk.TclError:
            tkv = ""
        return diagnostics(self._collect_config(), "\n".join(tail), tkv)

    def show_diagnostics(self):
        """Show the problem-report text, so the user reads it before sharing it."""
        if self._diag_win is not None and self._diag_win.winfo_exists():
            self._diag_win.lift()
            return
        text = self.diagnostics_text()
        win = self._diag_win = tk.Toplevel(self.root)
        win.title("Diagnostics")
        win.transient(self.root)
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="This is what to send when you report a problem.",
                  justify="left").pack(anchor="w")
        self._muted(body, "Your login, password, notification address, queue and "
                          "watchlist are never included, and your account name is "
                          "masked. The recent activity at the bottom can contain album "
                          "titles and file names, so read it before you post it "
                          "anywhere public.", wrap=660).pack(anchor="w", pady=(4, 8))
        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        box = tk.Text(frame, width=96, height=22, wrap="word", relief="flat",
                      highlightthickness=0, padx=8, pady=6,
                      background=self.pal["inputbg"], foreground=self.pal["fg"],
                      insertbackground=self.pal["fg"],
                      selectbackground=self.pal["selectbg"],
                      font=tkfont.nametofont("TkDefaultFont"))
        ys = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=ys.set)
        box.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        box.insert("1.0", text)
        box.configure(state="disabled")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(10, 0))
        status = self._muted(row, "")

        def copy():
            self._copy(text)
            status.configure(text="Copied to the clipboard.")
        self._btn(row, "Close", win.destroy, "ghost").pack(side="right")
        self._btn(row, "Copy", copy, "success").pack(side="right", padx=6)
        status.pack(side="right", padx=6)
        self._center(win)

    # ------------------------------------------------------------ first run
    def first_run(self):
        """Welcome a brand-new user once. Someone who already has settings
        (including ones carried over from an older version) never sees it."""
        if self.cfg.get("welcomed"):
            return
        if not self._new_user:
            self.cfg["welcomed"] = True
            self._save_config()
            return
        self._welcome()

    def _welcome(self):
        win = tk.Toplevel(self.root)
        win.title(f"Welcome to {APP_NAME}")
        win.transient(self.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=20)
        body.pack(fill="both", expand=True)
        W = 460
        _s(ttk.Label(body, text=f"Welcome to {APP_NAME}"), "H1.TLabel").pack(anchor="w")
        self._muted(body, "Two things to settle, then you can start. Both can be changed "
                          "later.", wrap=W).pack(anchor="w", pady=(2, 14))

        _s(ttk.Label(body, text="1. Where should downloads go?"), "H2.TLabel").pack(anchor="w")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(6, 2))
        ttk.Entry(row, textvariable=self.out_var).pack(side="left", fill="x", expand=True)
        self._btn(row, "Browse...", self.browse, "ghost").pack(side="left", padx=(6, 0))
        self._muted(body, "This is your Library. Each album gets its own folder inside it.",
                    wrap=W).pack(anchor="w", pady=(0, 14))

        _s(ttk.Label(body, text="2. Log in to Erome (optional)"), "H2.TLabel").pack(anchor="w")
        self._muted(body, "Albums and profiles download without an account. A login is "
                          "only needed for My liked albums. It opens a separate browser "
                          "window that does not touch your normal browsing.",
                    wrap=W).pack(anchor="w", pady=(6, 14))

        self._muted(body, "For adults only (18+). This app is not affiliated with Erome. "
                          "Keep what you download to yourself: it belongs to the people "
                          f"who posted it. Your settings are stored in {DATA_DIR}.",
                    wrap=W).pack(anchor="w")

        def finish(login):
            self.cfg["welcomed"] = True
            self._save_config()
            if win.winfo_exists():
                win.grab_release()
                win.destroy()
            if login:
                self.open_login()

        row = ttk.Frame(body)
        row.pack(fill="x", pady=(16, 0))
        self._btn(row, "Log in now", lambda: finish(True), "success").pack(side="right")
        self._btn(row, "Start without logging in", lambda: finish(False), "ghost").pack(
            side="right", padx=6)
        win.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        self._center(win)
        self._welcome_win = win
        try:
            win.grab_set()
        except tk.TclError:
            pass    # another window holds the grab; the dialog still works
        win.focus_set()

    # ------------------------------------------------------------ schedule
    def _schedule_time(self):
        when = parse_clock(self.sched_var.get())
        if when is None:
            messagebox.showinfo(APP_NAME, "Enter a time such as 03:30, 15:30 or 3:30 pm.")
            return None
        self.sched_var.set(when)
        return when

    def schedule_create(self):
        when = self._schedule_time()
        if when is None:
            return
        command = " ".join(f'"{a}"' for a in headless_command()) + " --run"
        self._save_config()   # the scheduled run reads the saved settings
        windows = sys.platform.startswith("win")

        def job(stop):
            if windows:
                result = schtasks("/Create", "/F", "/SC", "DAILY", "/ST", when,
                                  "/TN", TASK_NAME, "/TR", command)
                if result[0] == 0:
                    schtasks("/Delete", "/F", "/TN", OLD_TASK_NAME)
                return result
            ok, how, out = schedule_install(when, headless_command() + ["--run"])
            if ok:
                self.post(f"The schedule uses {how}.", "dim")
            return (0 if ok else 1), out

        def done(result):
            code, out = result
            if code != 0 and not windows:
                self.log(f"Could not create the schedule ({out}). Schedule this command "
                         f"yourself instead: {command}", "error")
                return
            if code == 0:
                self.cfg["schedule_time"] = when
                self._save_config()
                self.sched_lbl.configure(text=f"Scheduled every day at {when}.")
                self.log(f"Scheduled: every day at {when} this PC will fetch new albums "
                         f"from your liked list and watchlist, with no window. Progress "
                         f"goes to {RUN_LOG} in the library folder.", "ok")
            else:
                self.log(f"Windows refused to create the scheduled task: {out}", "error")

        self.run_task("Creating the schedule", job, done)

    def schedule_remove(self):
        def done(result):
            code, out = result
            self.cfg.pop("schedule_time", None)
            self._save_config()
            self.sched_lbl.configure(text="Not scheduled.")
            self.log("Scheduled run removed." if code == 0
                     else f"No scheduled run to remove ({out}).", "ok" if code == 0 else "dim")

        def job(stop):
            if sys.platform.startswith("win"):
                old = schtasks("/Delete", "/F", "/TN", OLD_TASK_NAME)
                result = schtasks("/Delete", "/F", "/TN", TASK_NAME)
                return old if result[0] != 0 and old[0] == 0 else result
            removed, detail = schedule_uninstall()
            return (0 if removed else 1), detail

        self.run_task("Removing the schedule", job, done)

    def open_run_log(self):
        root = self._library_dir()
        if root is None:
            return
        path = root / RUN_LOG
        if not path.exists():
            self.log(f"No {RUN_LOG} yet. It appears after the first scheduled run.", "dim")
            return
        open_path(path)

    def lib_play(self):
        """Open the album's first video in the default player."""
        sel = self._lib_selected()
        if not sel:
            return
        folder = Path(sel[0]["folder"])
        try:
            videos = ordered_videos(folder, load_info(folder / "info.json") or None)
        except OSError:
            videos = []
        if videos:
            open_path(videos[0])
        else:
            self.log("No video files in that album folder.", "dim")

    # ------------------------------------------------------------ shutdown
    def on_close(self):
        """The window's close button: hide when Keep running is on, else quit."""
        if self.tray_var.get() and not self._closing:
            self.hide_window()
            return
        self.quit_app()

    def quit_app(self):
        if self._downloading():
            if not messagebox.askyesno(
                    APP_NAME, "A download is running. Stop it and close?\n\n"
                              "Partial files are kept and resume next time."):
                return
            self.stop()
        if self.task and self.task.is_alive():
            self.task_stop.set()
        if self._save_job:
            self.root.after_cancel(self._save_job)
        try:
            self._save_config()
        except Exception:
            pass
        self._finish_close(0)

    def _finish_close(self, tries):
        """Give the download thread a moment to close its files cleanly, and a
        rename or move time to finish its folder and write its log."""
        if self.task and self.task.is_alive() and tries < 300 and self.task_name in (
                "Rename", "Undo renames", "Moving duplicates", "Restoring duplicates"):
            self.status_lbl.configure(text=f"Finishing: {self.task_name.lower()}...")
            self.root.after(100, lambda: self._finish_close(tries + 1))
            return
        if self._downloading() and tries < 30:
            self.root.after(100, lambda: self._finish_close(tries + 1))
            return
        self._closing = True
        for job in self._timers.values():
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self.tray.stop()
        self.lib_grid.close()
        threading.Thread(target=trim_thumb_cache, daemon=True).start()
        threading.Thread(target=trim_thumb_cache, daemon=True,
                         args=(PREVIEW_MAX_FILES, thumb_dir() / PREVIEW_DIR)).start()
        _DESKTOP_HOOK["fn"] = None
        if self._stop_instance:
            self._stop_instance()
        self.root.destroy()


def _drop_default_root():
    """Destroy whatever root a failed tb.Window() left behind. ttkbootstrap 2
    refuses a second root while the first is alive, so a retry without this
    fails with an unrelated-looking error that hides the real one."""
    r = getattr(tk, "_default_root", None)
    if r is not None:
        try:
            r.destroy()
        except Exception:
            pass


def make_root(theme=None, relaunch=True):
    """The main window, themed if possible. Returns (root, note), where note is
    a sentence for the activity log or None.

    If the theme engine fails, a theming bug must cost looks, never the app.
    The fallback is a fresh process that never imports ttkbootstrap: version 1
    rewires every ttk widget at import, so a plain window in THIS process would
    still go through the broken engine. relaunch=False (the self-test) raises
    instead, so a build with a broken theme is caught rather than hidden."""
    if HAS_TB:
        errors = []
        for name in dict.fromkeys([theme or "darkly", "darkly"]):
            try:
                return tb.Window(themename=name), None
            except Exception as e:
                errors.append(f"{name}: {e!r}")
                _drop_default_root()
        problem = ("The dark theme could not be loaded, so the plain look is used. "
                   "Details: " + "; ".join(errors)[:400])
        if not relaunch:
            raise RuntimeError(problem)
        env = dict(os.environ, EROME_SUITE_PLAIN="1", EROME_SUITE_NOTE=problem)
        subprocess.Popen(headless_command() + sys.argv[1:], env=env)
        sys.exit(0)
    try:   # crisp text on scaled Windows displays (ttkbootstrap does this itself)
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    return tk.Tk(), os.environ.pop("EROME_SUITE_NOTE", None)


def self_test(out_path):
    """Used by the build: prove every bundled piece imports and the data folder
    resolves, without opening a window. Exit code 0 only if all of it worked."""
    report, ok = {"version": VERSION, "frozen": FROZEN, "platform": sys.platform,
                  "python": sys.version.split()[0], "app_dir": str(APP_DIR),
                  "data_dir": str(DATA_DIR), "profile_dir": str(LOGIN_PROFILE_DIR),
                  "browser": find_cdp_browser(), "update_repo": update_repo(),
                  "crash_log": str(CRASH_LOG),
                  "scheduled_run_command": headless_command() + ["--run"]}, True
    for mod in ("requests", "bs4", "tkinter", "ttkbootstrap", "browser_cookie3",
                "websocket", "PIL", "PIL.ImageTk", "PIL._tkinter_finder", "apprise",
                "qrcode"):
        try:
            m = __import__(mod)
            report[mod] = getattr(m, "__version__", "ok")
        except Exception as e:
            report[mod], ok = f"MISSING: {e!r}", False
    try:
        import pystray
        report["pystray"] = "ok, " + pystray.Icon.__module__
    except Exception as e:
        if sys.platform == "darwin":
            report["pystray"] = "not used on macOS"          # the Dock does that job
        elif "display" in repr(e).lower():
            report["pystray"] = "skipped, no display"
        else:
            report["pystray"], ok = f"MISSING: {e!r}", False
    try:
        import apprise
        report["apprise_services"] = len(apprise.Apprise().details().get("schemas", []))
        ok = ok and report["apprise_services"] > 50     # its plugins were bundled
    except Exception as e:
        report["apprise_services"], ok = f"FAILED: {e!r}", False
    # Apprise has to actually send, not just load: a local json:// hook, and a
    # Pushover address with made-up keys (Pushover refuses it; what matters is
    # that nothing in the packaged app breaks on the way there).
    try:
        import apprise
        import traceback
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        got = []

        class _Hook(BaseHTTPRequestHandler):
            def do_POST(self):
                got.append(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Hook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        results = {}
        for label, url in (("json", f"json://127.0.0.1:{srv.server_port}/hook"),
                           ("pushover", "pover://" + "u" * 30 + "@" + "a" * 30)):
            try:
                ap = apprise.Apprise()
                added = ap.add(url)
                sent = ap.notify(title="Self-test", body="Self-test") if added else None
                results[label] = f"added={added} sent={sent}"
            except Exception:
                results[label] = "RAISED: " + traceback.format_exc()[-1500:]
        # the way the window's Test button runs: a background thread, and (in
        # the packaged Windows app started by double-click) no stdout or stderr
        def no_console():
            saved = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = None
            try:
                ap = apprise.Apprise()
                ap.add("pover://" + "u" * 30 + "@" + "a" * 30 + "/somephone")
                results["no_console"] = f"sent={ap.notify(title='Self-test', body='Self-test')}"
            except Exception:
                results["no_console"] = "RAISED: " + traceback.format_exc()[-3000:]
            finally:
                sys.stdout, sys.stderr = saved
        t = threading.Thread(target=no_console)
        t.start()
        t.join(60)
        srv.shutdown()
        report["apprise_send"] = results
        ok = ok and bool(got) and not any(v.startswith("RAISED") for v in results.values())
    except Exception as e:
        report["apprise_send"], ok = f"FAILED: {e!r}", False
    report["donate_qr"] = "ok" if qr_image("bitcoin:test") is not None else "FAILED"
    ok = ok and report["donate_qr"] == "ok"
    report["websocket_client"] = websocket_available()
    ok = ok and report["websocket_client"]
    try:
        report["tk"] = str(tk.TkVersion)
    except Exception as e:
        report["tk"], ok = f"MISSING: {e!r}", False
    # Build the whole window, offscreen. Several bundling mistakes (theme
    # assets, lazily imported helpers) only show up at this point.
    try:
        root, _note = make_root("darkly", relaunch=False)
        root.withdraw()
        App(root)
        root.update_idletasks()
        root.destroy()
        report["window"] = "ok, themed" if HAS_TB else "ok, plain (no ttkbootstrap)"
    except RuntimeError as e:          # the theme engine failed: a broken build
        report["window"], ok = f"FAILED: {e}", False
    except tk.TclError as e:
        if "display" in str(e).lower():
            report["window"] = f"skipped, no display: {e}"
        else:
            report["window"], ok = f"FAILED: {e!r}", False
    except Exception as e:
        report["window"], ok = f"FAILED: {e!r}", False
    report["ok"] = ok
    Path(out_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if ok else 1


def main():
    import argparse
    ap = argparse.ArgumentParser(prog="erome_suite", description=f"{APP_NAME} {VERSION}")
    ap.add_argument("--run", action="store_true",
                    help="no window: download the saved queue plus anything new from "
                         "your liked list and watchlist, then exit")
    ap.add_argument("--no-liked", action="store_true", help="with --run: skip the liked list")
    ap.add_argument("--no-watchlist", action="store_true", help="with --run: skip the watchlist")
    ap.add_argument("--no-queue", action="store_true", help="with --run: skip the saved queue")
    ap.add_argument("--self-test", metavar="FILE",
                    help="check this build: write what it finds to FILE and exit")
    args, _unknown = ap.parse_known_args()
    if args.self_test:
        sys.exit(self_test(args.self_test))
    install_crash_hooks()
    migrate_legacy_files()
    try:
        rename_old_task()
    except Exception:
        pass
    if args.run:
        sys.exit(headless_run(args.no_liked, args.no_watchlist, args.no_queue))

    if hand_over_to_running_copy():
        sys.exit(0)     # the copy already open has been brought to the front
    try:
        root, problem = make_root(load_config().get("theme"))
        if problem:
            STARTUP_NOTES.append(problem)
        app = App(root)
    except Exception as e:
        # A packaged build has no console, so without this a failed start is
        # a window that never appears and no clue why.
        record_crash("startup", type(e), e, e.__traceback__)
        try:
            messagebox.showerror(
                APP_NAME, f"{APP_NAME} could not start.\n\n{type(e).__name__}: {e}\n\n"
                          f"The details were saved to:\n{CRASH_LOG}")
        except Exception:
            pass
        sys.exit(1)
    app.start_background()
    root.after(400, app.first_run)
    root.after(1500, app.start_update_check)
    root.mainloop()


if __name__ == "__main__":
    main()