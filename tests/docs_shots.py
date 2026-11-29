"""Screenshots for the docs, made from a made-up library so they show nothing
personal. Needs a screen (xvfb-run) and ImageMagick's `import`.

    xvfb-run -s "-screen 0 1200x860x24" python tests/docs_shots.py OUT_DIR LIBRARY_DIR

Not part of run_all.py: the Docs screenshots workflow runs it on GitHub."""
import os, sys, json, time, subprocess, tempfile, random, colorsys
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import load_app
from PIL import Image, ImageDraw

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
lib = Path(sys.argv[2]); lib.mkdir(parents=True, exist_ok=True)
mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = Path("/tmp/erome-suite")   # shown on the Settings tab; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"
mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
random.seed(7)
W, H = 1200, 860


def cover(path, hue):
    """An abstract picture: a soft two-colour gradient with a few circles."""
    img = Image.new("RGB", (640, 480))
    d = ImageDraw.Draw(img)
    a = [int(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.55, 0.75)]
    b = [int(c * 255) for c in colorsys.hsv_to_rgb((hue + 0.12) % 1, 0.65, 0.35)]
    for y in range(480):
        t = y / 479
        d.line([(0, y), (640, y)], fill=tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3)))
    for _ in range(4):
        x, y, r = random.randint(40, 600), random.randint(40, 440), random.randint(30, 110)
        c = [int(v * 255) for v in colorsys.hsv_to_rgb((hue + 0.5) % 1, 0.35, 0.9)]
        d.ellipse([x - r, y - r, x + r, y + r], outline=tuple(c), width=6)
    img.save(path, "JPEG", quality=85)


ALBUMS = [
    ("SUNS1234", "Sunset hike", "wanderers", 6, "2026-11-20"),
    ("BEAC5678", "Beach day", "nightowl", 3, "2026-11-22"),
    ("STUD0003", "Studio session 3", "studio_k", 12, "2026-11-18"),
    ("WEEK4411", "Weekend getaway", "wanderers", 4, "2026-11-25"),
    ("CITY9001", "City lights", "nightowl", 8, "2026-11-10"),
    ("FORE2020", "Forest trail", "trailmix", 5, "2026-10-30"),
    ("POOL7788", "Pool party", "sunny_side", 9, "2026-11-26"),
    ("SNOW3141", "Snow cabin", "trailmix", 2, "2026-11-02"),
    ("ROAD0003", "Road trip", "wanderers", 7, "2026-11-12"),
    ("GARD5555", "Garden", "sunny_side", 3, "2026-11-08"),
    ("NEWS1111", "New set", "studio_k", 5, "2026-11-27"),
    ("NEWS2222", "New set", "nightowl", 4, "2026-11-21"),
]
for n, (aid, title, up, count, date) in enumerate(ALBUMS):
    d = lib / f"{title.replace(' ', '_')}_{aid}"; d.mkdir(parents=True, exist_ok=True)
    files = []
    cover(d / f"{aid.lower()}01.jpg", n / len(ALBUMS))
    files.append({"name": f"{aid.lower()}01.jpg", "source_name": f"{aid.lower()}01.jpg"})
    for i in range(2, count + 1):
        name = f"{aid.lower()}{i:02d}_720p.mp4"
        # sparse files: realistic sizes, no disk used
        with open(d / name, "wb") as fh:
            fh.truncate(random.randint(40, 380) << 20)
        files.append({"name": name, "source_name": name, "duration_sec": random.randint(20, 900)})
    if aid == "CITY9001":
        files.append({"name": "gone_720p.mp4", "source_name": "gone_720p.mp4"})   # shows as missing
    (d / "info.json").write_text(json.dumps({
        "album_id": aid, "title": title, "uploader": up, "files": files,
        "source_url": mod.album_url_for(aid), "downloaded_at": f"{date}T12:00:00+00:00"}))

mod.save_config({
    "out_dir": str(lib), "welcomed": True, "check_updates": True, "library_view": "list",
    "watch_every_hours": 6, "keep_running": True, "watch_auto_download": True,
    "skip_words": "compilation, teaser", "max_video_sec": 1800, "album_watch_days": 90,
    "ntfy_url": "https://ntfy.sh/your-topic",
    "watchlist": {
        "nightowl": {"known": 48, "new": 2, "checked": "2026-11-28 09:00"},
        "studio_k": {"known": 131, "new": 0, "checked": "2026-11-28 09:00"},
        "wanderers": {"known": 22, "new": 1, "checked": "2026-11-28 09:00"},
        "trailmix": {"known": 9, "new": 0, "checked": "2026-11-28 09:00"},
    },
    "watched_albums": {
        "NEWS1111": {"title": "New set", "uploader": "studio_k", "added": "2026-11-20 18:02",
                     "checked": "2026-11-28 09:00", "new": 3, "last_new": "2026-11-28 09:00"},
        "NEWS2222": {"title": "New set", "uploader": "nightowl", "added": "2026-11-21 10:40",
                     "checked": "2026-11-28 09:00", "new": 0},
        "STUD0003": {"title": "Studio session 3", "uploader": "studio_k", "added": "2026-11-18 21:15",
                     "checked": "2026-11-28 09:00", "new": 0, "last_new": "2026-11-24 09:00"},
    },
})

root, _ = mod.make_root("darkly")
app = mod.App(root)
root.geometry(f"{W}x{H}+0+0")


def pump(s=0.5):
    end = time.time() + s
    while time.time() < end:
        root.update(); time.sleep(0.01)


def wait(cond, s=20):
    end = time.time() + s
    while time.time() < end:
        root.update()
        if cond():
            return True
        time.sleep(0.02)
    return False


def shot(name):
    pump(0.6)
    subprocess.run(["import", "-window", "root", "-crop", f"{W}x{H}+0+0", "+repage",
                    str(OUT / name)], check=True)
    print("saved", name)


app.clear_log()

# --- Download: a queue part way through a run
rows = [("SUNS1234", "done", "6 new, 0 already had", 6), ("BEAC5678", "done", "3 new, 0 already had", 3),
        ("POOL7788", "active", "4/9: pool7788_05_720p.mp4", 9), ("ROAD0003", "queued", "queued", ""),
        ("GARD5555", "queued", "queued", ""), ("FORE2020", "skipped", "completed earlier", 5)]
meta = {a[0]: a for a in ALBUMS}
for aid, state, text, files in rows:
    url = mod.album_url_for(aid)
    app._add_row(url, title=meta[aid][1], uploader=meta[aid][2])
    app._set_row(url, state, text, files=files)
app._refresh_counts()
app.overall_lbl.configure(text="Album 3 of 6   ·   12 files   ·   1.4 GB   ·   about 2 min left")
app.overall_bar.configure(value=430)
app.file_lbl.configure(text="pool7788_05_720p.mp4   ·   61%   ·   8.2 MB/s")
app.file_bar.configure(value=610)
app.status_lbl.configure(text="Downloading")
for msg, lvl in (("Erome Suite ready. Library: " + str(lib), "dim"),
                 ("Profile 'wanderers': 22 found, 21 already downloaded, 1 added to the queue.", "ok"),
                 ("Starting 6 album(s): content=all, re-scan off", "info"),
                 ("[1/6] Sunset hike: 6 files", "info"), ("[2/6] Beach day: 3 files", "info"),
                 ("[3/6] Pool party: 9 files", "info")):
    app.log(msg, lvl)
app.nb.select(0); shot("download.png")
app.status_lbl.configure(text="Idle")

# --- Library: list, then covers
app.nb.select(app.tab_library); app.refresh_library()
wait(lambda: len(app.lib_albums) == len(ALBUMS))
app.lib_sort = ("date", True); app._render_library()
kids = app.lib_tree.get_children()
app.lib_tree.selection_set(kids[1])
shot("library-list.png")
app.lib_mode_var.set("grid"); app._lib_mode_changed()
wait(lambda: not app.lib_grid.pending, 20); pump(1.5)
app.lib_grid._select({1})
shot("library-covers.png")
app.lib_mode_var.set("list"); app._lib_mode_changed()

# --- Watchlist and watched albums
app.nb.select(2); app.watch_tree.selection_set("nightowl")
shot("watchlist.png")
app.watch_nb.select(app.watch_albums_tab); app.walb_tree.selection_set("NEWS1111")
shot("watched-albums.png")
app.watch_nb.select(app.watch_profiles_tab)

# --- Rename: a dry run on the made-up library
app.nb.select(3); app.do_scan()
wait(lambda: app.plans, 20)
shot("rename.png")

# --- Tools, and (for review only, not used in the docs) a tool running
app.nb.select(4); shot("tools.png")
app.task_name = "Check for deleted albums"; app.task_bar.grid()
app.task_lbl.configure(text="Running: Check for deleted albums, checked 126 of 895")
app.task_prog.configure(mode="determinate", maximum=895, value=126)
shot("review-tools-running.png")
app.task_bar.grid_remove()

# --- Settings, one section at a time
for page in mod.SETTINGS_PAGES:
    app.show_settings(page); shot(f"settings-{page.lower()}.png")

root.destroy()
print("done")
