"""5.5.0 part 3: covers grid in the Library."""
import os, sys, json, tempfile, time, queue, subprocess
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
fake = start_fake(); patch_network(mod, fake)
from PIL import Image
from io import BytesIO
def jpeg(color, size=(640, 480)):
    b = BytesIO(); Image.new("RGB", size, color).save(b, "JPEG"); return b.getvalue()

print("=== the cover is remembered when an album downloads ===")
lib = tmp / "lib"
fake.files["/v5/900/COVR0001/c_720p.mp4"] = os.urandom(3000)
fake.files["/s5/thumbs/COVR0001.jpg"] = jpeg((200, 30, 30))
html = fake.album_html("Cover test", "someone", videos=[{"sources": [("https://v5.erome.com/900/COVR0001/c_720p.mp4", 720)], "duration": "1:00"}])
fake.pages["/www/a/COVR0001"] = html.replace("<html>", '<html><head><meta property="og:image" content="https://s5.erome.com/thumbs/COVR0001.jpg"></head>')
o = {"out_dir": str(lib), "media_filter": "all", "min_video_sec": 0, "rescan": False, "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1,
     "file_delay": 0, "album_delay": 0, "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}
q = queue.Queue(); w = mod.Worker(q, [mod.album_url_for("COVR0001")], o); w.start(); w.join(60)
info = json.loads(next(lib.glob("*COVR0001*/info.json")).read_text())
check("info.json keeps the album's cover address", info.get("cover_url") == "https://s5.erome.com/thumbs/COVR0001.jpg", info.get("cover_url"))
kept = mod.saved_cover_path("COVR0001")
check("a video-only album: its cover is kept at download time", kept.is_file() and Image.open(kept).convert("RGB").getpixel((5, 5))[0] > 150, kept)
check("kept in the app's own folder, not the library", mod.thumb_dir() in kept.parents and lib not in kept.parents)
from bs4 import BeautifulSoup
bad = BeautifulSoup('<meta property="og:image" content="https://evil.example/x.jpg"><video poster="/thumbs/p.jpg"></video>', "html.parser")
check("a cover from another site is ignored (the poster on erome is used)", mod.find_cover(bad, "https://www.erome.com/a/X") == "https://www.erome.com/thumbs/p.jpg")
check("no cover at all: none", mod.find_cover(BeautifulSoup("<p>x</p>", "html.parser"), "https://www.erome.com/a/X") is None)

print("=== where each tile's picture comes from ===")
def make_album(aid, title, files, cover_url=""):
    d = lib / f"{title}_{aid}"; d.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, data in files:
        if data is not None: (d / name).write_bytes(data)
        entries.append({"name": name, "source_name": name})
    (d / "info.json").write_text(json.dumps({"album_id": aid, "title": title, "uploader": "up", "files": entries,
                                             **({"cover_url": cover_url} if cover_url else {})}))
make_album("PICS0001", "Pictures", [("v.mp4", os.urandom(100)), ("b.jpg", jpeg((20, 200, 20)))])
import shutil
HAVE_FFMPEG = bool(shutil.which("ffmpeg"))
vid = tmp / "clip.mp4"
if HAVE_FFMPEG:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=5", "-pix_fmt", "yuv420p", str(vid)], check=True)
else:
    print("  (ffmpeg not installed: the video-frame checks are skipped)")
    vid.write_bytes(os.urandom(2000))
make_album("VIDS0001", "Video only", [("clip.mp4", vid.read_bytes())])
make_album("NONE0001", "Nothing to show", [("gone.mp4", None)])
albums = {a["id"]: a for a in mod.scan_library(lib)}
check("an album with a picture uses the picture", mod.cover_source(albums["PICS0001"])[0] == "image")
if HAVE_FFMPEG:
    check("video only, ffmpeg installed: a frame from the video", mod.cover_source(albums["VIDS0001"])[0] == "video")
real_ff = mod.ffmpeg_path; mod.ffmpeg_path = lambda: None
check("video only, no ffmpeg: the cover kept at download time", mod.cover_source(albums["COVR0001"]) == ("image", mod.saved_cover_path("COVR0001")))
kept = mod.saved_cover_path("COVR0001"); kept_bytes = kept.read_bytes(); kept.unlink()
check("video only, no ffmpeg, no kept copy: erome's cover address", mod.cover_source(albums["COVR0001"]) == ("url", "https://s5.erome.com/thumbs/COVR0001.jpg"))
kept.write_bytes(kept_bytes)
check("video only, no ffmpeg, no cover: no picture", mod.cover_source(albums["VIDS0001"]) is None)
mod.ffmpeg_path = real_ff
check("nothing on disk and no cover: no picture", mod.cover_source(albums["NONE0001"]) is None)

print("=== thumbnails ===")
for aid, color in (("PICS0001", (20, 200, 20)), ("VIDS0001", (0, 0, 255)), ("COVR0001", (200, 30, 30))):
    if aid == "VIDS0001" and not HAVE_FFMPEG:
        continue
    if aid == "COVR0001": mod.ffmpeg_path = lambda: None
    t = mod.make_thumbnail(albums[aid])
    mod.ffmpeg_path = real_ff
    ok = t is not None and t.is_file()
    px = Image.open(t).convert("RGB").getpixel((110, 80)) if ok else None
    near = ok and all(abs(a - b) < 40 for a, b in zip(px, color))
    check(f"{aid}: made, right size, right picture", ok and Image.open(t).size == mod.THUMB_SIZE and near, (t, px))
    check(f"{aid}: kept in the app's own folder, not the library", ok and mod.thumb_dir() in t.parents and lib not in t.parents)
check("no frame files left lying around", not list(mod.thumb_dir().glob("*.frame.jpg")) and not list(mod.thumb_dir().glob("*.part")))
fake.hits.clear(); mod.ffmpeg_path = lambda: None
again = mod.make_thumbnail(albums["COVR0001"]); mod.ffmpeg_path = real_ff
check("second time: from the cache, nothing fetched", again and not fake.hits, fake.hits)
before = mod.make_thumbnail(albums["PICS0001"])
time.sleep(0.01); (albums["PICS0001"]["folder"] / "b.jpg").write_bytes(jpeg((250, 250, 0)))
check("the picture changes: a new thumbnail", mod.make_thumbnail(albums["PICS0001"]) != before)
check("no picture: None, no crash", mod.make_thumbnail(albums["NONE0001"]) is None)
fake.files["/s5/thumbs/broken.jpg"] = b"not an image"
check("a broken cover download: None, no crash", mod.make_thumbnail(dict(albums["NONE0001"], cover_url="https://s5.erome.com/thumbs/broken.jpg")) is None)

print("=== albums from before covers were kept: looked up on the album page ===")
mod.COVER_LOOKUP_GAP = 0
mod.ffmpeg_path = lambda: None
fake.files["/s5/thumbs/OLDV0001.jpg"] = jpeg((240, 140, 0))
page = fake.album_html("Old album", "someone", videos=[{"sources": [("https://v5.erome.com/900/OLDV0001/o_720p.mp4", 720)], "duration": "1:00"}])
fake.pages["/www/a/OLDV0001"] = page.replace("<html>", '<html><head><meta property="og:image" content="https://s5.erome.com/thumbs/OLDV0001.jpg"></head>')
make_album("OLDV0001", "Old album", [("o.mp4", os.urandom(500))])
make_album("GONE0001", "Deleted on Erome", [("g.mp4", os.urandom(500))])
albums = {a["id"]: a for a in mod.scan_library(lib)}
check("old video-only album: no cover on disk", mod.cover_source(albums["OLDV0001"]) is None)
fake.hits.clear()
t = mod.make_thumbnail(albums["OLDV0001"])
px = Image.open(t).convert("RGB").getpixel((110, 80)) if t else None
check("old video-only album: the cover from its Erome page", t is not None and all(abs(a - b) < 40 for a, b in zip(px, (240, 140, 0))), (t, px))
check("the page address is remembered", mod.looked_up_cover("OLDV0001") == "https://s5.erome.com/thumbs/OLDV0001.jpg")
mod._cover_cache = None
check("remembered across restarts", mod.looked_up_cover("OLDV0001") == "https://s5.erome.com/thumbs/OLDV0001.jpg")
(mod.thumb_dir() / mod.thumb_key(albums["OLDV0001"], ("url", "https://s5.erome.com/thumbs/OLDV0001.jpg"))).unlink()
fake.hits.clear()
check("made again later without loading the page", mod.make_thumbnail(albums["OLDV0001"]) and not any("/a/OLDV0001" in h for h in map(str, fake.hits)), fake.hits)
fake.hits.clear()
check("album gone from Erome: no picture", mod.make_thumbnail(albums["GONE0001"]) is None)
check("a gone album is remembered as having none", mod.looked_up_cover("GONE0001") == "")
fake.hits.clear()
mod.make_thumbnail(albums["GONE0001"])
check("and its page is not asked for again", not any("/a/GONE0001" in h for h in map(str, fake.hits)), fake.hits)
make_album("BUSY0001", "Erome busy", [("b.mp4", os.urandom(500))])
fake.pages["/www/a/BUSY0001"] = fake.pages["/www/a/OLDV0001"].replace("OLDV0001", "BUSY0001")
fake.files["/s5/thumbs/BUSY0001.jpg"] = jpeg((0, 200, 200))
fake.behave["/www/a/BUSY0001"] = ["throttle"]
busy = {a["id"]: a for a in mod.scan_library(lib)}["BUSY0001"]
check("Erome says slow down: no picture this time", mod.make_thumbnail(busy) is None)
check("and nothing remembered, so it is tried again", mod.looked_up_cover("BUSY0001") is None)
check("next time it works", mod.make_thumbnail(busy) is not None)
mod.ffmpeg_path = real_ff

print("=== a kept cover outlives the album ===")
del fake.files["/s5/thumbs/COVR0001.jpg"]
for f in mod.thumb_dir().glob("*.jpg"): f.unlink()
mod.ffmpeg_path = lambda: None
t = mod.make_thumbnail(albums["COVR0001"])
px = Image.open(t).convert("RGB").getpixel((110, 80)) if t else None
check("cover gone from Erome: the tile still has its picture", t is not None and all(abs(a - b) < 40 for a, b in zip(px, (200, 30, 30))), (t, px))
mod.ffmpeg_path = real_ff
check("a cover fetched for the grid is kept too", mod.saved_cover_path("OLDV0001").is_file())
for i in range(30): (mod.thumb_dir() / f"old{i}.jpg").write_bytes(b"x")
check("the cache trims itself", mod.trim_thumb_cache(keep=10) > 0 and len(list(mod.thumb_dir().glob("*.jpg"))) == 10)
check("but never the kept covers", mod.saved_cover_path("COVR0001").is_file() and mod.saved_cover_path("OLDV0001").is_file())

print("=== the grid ===")
for i in range(1500):
    make_album(f"BULK{i:04d}", f"Album {i:04d}", [("v.mp4", None)])
mod.save_config({"out_dir": str(lib), "welcomed": True})
import tkinter as tk
rt, _ = mod.make_root("darkly"); app = mod.App(rt); rt.geometry("1160x860+0+0")
def pump(s=0.3):
    end = time.time() + s
    while time.time() < end: rt.update(); time.sleep(0.01)
def wait(cond, s=15):
    end = time.time() + s
    while time.time() < end:
        rt.update()
        if cond(): return True
        time.sleep(0.02)
    return False
app.nb.select(1); app.refresh_library()
check("library scanned", wait(lambda: len(app.lib_albums) >= 1500), len(app.lib_albums))
check("the list is the default view", app.lib_list_frame.winfo_ismapped() and not app.lib_grid.winfo_ismapped())
app.lib_search_var.set("")
app.lib_sort = ("title", False); app._render_library()
app.lib_mode_var.set("grid"); t0 = time.time(); app._lib_mode_changed(); pump(0.5)
g = app.lib_grid
check("Covers shows the grid", g.winfo_ismapped() and not app.lib_list_frame.winfo_ismapped())
tiles = len(g.canvas.find_withtag("tile"))
check("1500 albums: only the visible rows are drawn", 0 < tiles < 400, tiles)
check("...and it is quick", time.time() - t0 < 2, time.time() - t0)
check("several columns fit", g.cols >= 4, g.cols)
app.lib_search_var.set("Pictures"); app._render_library(); pump(0.2)
check("search narrows the grid too", len(g.albums) == 1 and g.albums[0]["id"] == "PICS0001")
check("its thumbnail arrives and is drawn", wait(lambda: g.thumb_of.get("PICS0001")) and (pump(0.3) or True) and g.canvas.find_withtag("tile") and any(g.canvas.type(i) == "image" for i in g.canvas.find_withtag("tile")))
app.lib_search_var.set(""); app._render_library(); pump(0.3)
cw, ch = g._cell()
class E: pass
def ev(col, row):
    e = E(); e.x = g.GAP + col * cw + 30; e.y = g.GAP + row * ch + 30 - int(g.canvas.canvasy(0)); return e
g.canvas.yview_moveto(0); g.redraw(); pump(0.1)
g._click(ev(0, 0)); pump(0.1)
check("click selects one album, and the list's selection follows", app.lib_tree.selection() == ("0",) and [a["id"] for a in app._lib_selected()] == [g.albums[0]["id"]])
g._click(ev(2, 0), toggle=True); pump(0.1)
check("ctrl-click adds one", app.lib_tree.selection() == ("0", "2"))
g._click(ev(1, 1), extend=True); pump(0.1)
check("shift-click selects the range", len(app.lib_tree.selection()) == 1 + g.cols + 1 - 2 + 1, app.lib_tree.selection())
e = E(); e.x = g.canvas.winfo_width() - 3; e.y = 3
g._click(e); pump(0.1)
check("click on empty space clears it", app.lib_tree.selection() == ())
played = []; app.lib_play = lambda: played.append(app._lib_selected()[0]["id"])
g._click(ev(1, 0)); g.app.lib_play(); 
check("double-click plays the clicked album", played == [g.albums[1]["id"]])
popped = []; app._popup = lambda event, entries: popped.append([x[0] for x in entries if x])
g._menu(ev(3, 0))
check("right-click selects it and opens the same menu as the list", app.lib_tree.selection() == ("3",) and popped and "Open folder" in popped[0], popped)
top = g.canvas.canvasy(0)
e = E(); e.x_root = g.canvas.winfo_rootx() + 50; e.y_root = g.canvas.winfo_rooty() + 50; e.num, e.delta = 5, 0
for _ in range(10): app._on_wheel(e)
pump(0.2)
check("the mouse wheel scrolls the grid", g.canvas.canvasy(0) > top, (top, g.canvas.canvasy(0)))
check("...and draws the rows that come into view", 0 < len(g.canvas.find_withtag("tile")) < 400)
app._save_config()
check("the chosen view is remembered", json.loads(mod.CONFIG_PATH.read_text()).get("library_view") == "grid")
app.lib_mode_var.set("list"); app._lib_mode_changed(); pump(0.2)
check("back to the list", app.lib_list_frame.winfo_ismapped() and not g.winfo_ismapped())

print("=== sorting ===")
base = app.lib_albums[0]
def alb(aid, title, up, size, files, when, missing=()):
    return dict(base, id=aid, title=title, uploader=up, size=size, present=files, total=files + len(missing),
                missing=list(missing), dead=0, date=when[:10], when=when)
real_albums = app.lib_albums
app.lib_albums = [dict(alb("S1", "beta", "zed", 500, 2, "2026-01-05T10:00:00"), gone="2026-11-29"),
                  alb("S2", "Alpha", "amy", 9000, 1, "2026-01-05T18:00:00"),
                  alb("S3", "gamma", "bob", 20, 7, "2025-06-01T09:00:00", missing=["m.mp4"])]
app.lib_search_var.set(""); app.lib_filter_var.set(mod.LIB_FILTERS[0])
order = lambda: [a["id"] for a in app.lib_view]
expect = {"Newest first": ["S2", "S1", "S3"], "Oldest first": ["S3", "S1", "S2"],
          "Biggest first": ["S2", "S1", "S3"], "Smallest first": ["S3", "S1", "S2"],
          "Most files": ["S3", "S1", "S2"], "Fewest files": ["S2", "S1", "S3"],
          "Title A to Z": ["S2", "S1", "S3"], "Title Z to A": ["S3", "S1", "S2"],
          "Uploader A to Z": ["S2", "S3", "S1"], "Missing files first": ["S3", "S2", "S1"],
          "Deleted from Erome first": ["S1", "S2", "S3"]}
check("every sort in the menu is tested", set(expect) == {l for l, *_ in mod.LIB_SORTS})
for label, want in expect.items():
    app.lib_sort_var.set(label); app._lib_sort_picked(); pump(0.05)
    check(f"sort: {label}", order() == want, order())
check("same day: the time of day decides", (app.lib_sort_var.set("Newest first"), app._lib_sort_picked(), order()[:2])[2] == ["S2", "S1"])
check("the grid shows the same order", [a["id"] for a in g.albums] == order())
check("the sorted column is marked", app.lib_tree.heading("date")["text"].endswith("\u25bc") and app.lib_tree.heading("size")["text"] == "Size")
app._sort_library("size")
check("a column click updates the menu", app.lib_sort == ("size", True) and app.lib_sort_var.get() == "Biggest first")
app._sort_library("size")
check("clicking again reverses it", app.lib_sort_var.get() == "Smallest first" and order() == ["S3", "S1", "S2"])
app._sort_library("status")
check("an order the menu does not have: the menu goes blank", app.lib_sort == ("status", False) and app.lib_sort_var.get() == "")
app.lib_sort_var.set("Oldest first"); app._lib_sort_picked(); app._save_config()
check("the sort is remembered", json.loads(mod.CONFIG_PATH.read_text()).get("library_sort") == ["date", False])
app.lib_albums = real_albums; app._render_library()
app.quit_app(); pump(0.3)
check.done()
