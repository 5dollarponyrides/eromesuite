"""Covers view: resting the mouse on a cover cycles through the album."""
import io, os, sys, json, shutil, subprocess, tempfile, time
from pathlib import Path
plain = len(sys.argv) > 1 and sys.argv[1] == "plain"
if plain: sys.modules["ttkbootstrap"] = None
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
check = Checker(); mod = load_app()
tmp = Path(tempfile.mkdtemp())
mod.DATA_DIR = mod.LOCAL_DIR = tmp / "data"; mod.CONFIG_PATH = mod.DATA_DIR / "cfg.json"; mod.CRASH_LOG = mod.DATA_DIR / "crash.log"
fake = start_fake(); patch_network(mod, fake)
lib = tmp / "lib"; lib.mkdir(parents=True)
from PIL import Image


def jpeg(color):
    buf = io.BytesIO(); Image.new("RGB", (400, 300), color).save(buf, "JPEG"); return buf.getvalue()


def make_album(aid, title, uploader, files):
    d = lib / f"{title}_{aid}"; d.mkdir(parents=True, exist_ok=True)
    for name, data in files: (d / name).write_bytes(data)
    (d / "info.json").write_text(json.dumps({"album_id": aid, "title": title, "uploader": uploader,
                                             "files": [{"name": n, "source_name": n} for n, _ in files],
                                             "downloaded_at": "2026-12-01T10:00:00"}))
    return d


HAVE_FFMPEG = bool(shutil.which("ffmpeg"))
vid = tmp / "clip.mp4"
if HAVE_FFMPEG:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=5", "-pix_fmt", "yuv420p", str(vid)], check=True)
else:
    print("  (ffmpeg not installed: the video-frame checks are skipped)")
    vid.write_bytes(os.urandom(2000))
three = make_album("PVAA0001", "Three", "anna", [("a.jpg", jpeg((200, 20, 20))), ("b.jpg", jpeg((20, 200, 20))), ("c.jpg", jpeg((20, 20, 200)))])
make_album("PVBB0001", "One", "bob", [("only.jpg", jpeg((90, 90, 90)))])
make_album("PVCC0001", "Many", "cat", [(f"p{n:02}.jpg", jpeg((n * 10, 0, 0))) for n in range(25)] + [("notes.txt", b"x")])
make_album("PVDD0001", "Clip", "dan", [("clip.mp4", vid.read_bytes())])
make_album("PVEE0001", "Mix", "eve", [("a.jpg", jpeg((1, 2, 3))), ("clip.mp4", vid.read_bytes()), ("z.jpg", jpeg((3, 2, 1)))])
albums = {a["id"]: a for a in mod.scan_library(lib)}

print("=== what a preview shows ===")
real_ff = mod.ffmpeg_path
mod.ffmpeg_path = lambda: None
plan = mod.preview_plan(albums["PVAA0001"])
check("pictures in the album's order", [(p.name, s) for p, s in plan] == [("a.jpg", None), ("b.jpg", None), ("c.jpg", None)], plan)
plan = mod.preview_plan(albums["PVCC0001"])
check("a big album is spread out, first and last included", len(plan) == mod.PREVIEW_FRAMES and plan[0][0].name == "p00.jpg" and plan[-1][0].name == "p24.jpg" and len({p for p, _ in plan}) == mod.PREVIEW_FRAMES, [p.name for p, _ in plan])
check("without ffmpeg a video gives nothing", mod.preview_plan(albums["PVDD0001"]) == [])
check("without ffmpeg a mixed album shows its pictures", [p.name for p, _ in mod.preview_plan(albums["PVEE0001"])] == ["a.jpg", "z.jpg"])
mod.ffmpeg_path = lambda: "ffmpeg"
plan = mod.preview_plan(albums["PVDD0001"])
check("one video gives frames spread along it", [round(s, 2) for _, s in plan] == [0.2, 0.4, 0.6, 0.8], plan)
plan = mod.preview_plan(albums["PVEE0001"])
check("a mixed album keeps its order and takes fewer frames per video", [(p.name, s is None) for p, s in plan] == [("a.jpg", True)] + [("clip.mp4", False)] * 3 + [("z.jpg", True)], plan)
mod.ffmpeg_path = real_ff
gone = dict(albums["PVAA0001"], names=["a.jpg", "missing.jpg"])
check("files not on disk are left out", [p.name for p, _ in mod.preview_plan(gone)] == ["a.jpg"])

print("=== the pictures ===")
f1 = mod.preview_frame(albums["PVAA0001"], three / "b.jpg", None)
check("a picture is made in its own folder", f1 is not None and f1.parent == mod.thumb_dir() / mod.PREVIEW_DIR and Image.open(f1).size == mod.THUMB_SIZE, f1)
stamp = f1.stat().st_mtime_ns
check("and reused the next time", mod.preview_frame(albums["PVAA0001"], three / "b.jpg", None) == f1 and f1.stat().st_mtime_ns == stamp)
check("a file that is gone gives nothing", mod.preview_frame(albums["PVAA0001"], three / "nope.jpg", None) is None)
(three / "bad.jpg").write_bytes(b"not a picture")
check("neither does a broken picture", mod.preview_frame(albums["PVAA0001"], three / "bad.jpg", None) is None)
if HAVE_FFMPEG:
    clip = Path(albums["PVDD0001"]["folder"]) / "clip.mp4"
    check("the length of a video is read", 4.5 < mod.video_seconds(clip) < 5.5, mod.video_seconds(clip))
    made = [mod.preview_frame(albums["PVDD0001"], clip, s) for s in (0.2, 0.8)]
    check("frames are taken from a video", all(made) and made[0] != made[1] and Image.open(made[0]).size == mod.THUMB_SIZE, made)
before = len(list((mod.thumb_dir() / mod.PREVIEW_DIR).glob("*.jpg")))
mod.preview_frame(albums["PVAA0001"], three / "c.jpg", None)
mod.trim_thumb_cache(1, mod.thumb_dir() / mod.PREVIEW_DIR)
check("the preview folder is trimmed", before >= 1 and len(list((mod.thumb_dir() / mod.PREVIEW_DIR).glob("*.jpg"))) == 1)

print("=== the window ===")
mod.PREVIEW_WAIT_MS, mod.PREVIEW_STEP_MS = 60, 150
mod.save_config({"out_dir": str(lib), "welcomed": True, "library_view": "grid"})
import tkinter as tk
mod.messagebox.showinfo = lambda *a, **k: None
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
app.nb.select(app.tab_library); app.refresh_library()
check("library scanned", wait(lambda: len(app.lib_albums) == 5), len(app.lib_albums))
pump(0.5)
g = app.lib_grid
by = {a["id"]: a for a in g.albums}
bars = lambda: len(g.canvas.find_withtag("pvbar"))
check("Covers is showing and preview is on by default", g.winfo_ismapped() and app.cover_preview is True and len(by) == 5)
class Ev: x = y = g.GAP + 5
g._motion(Ev()); first = g.albums[0]["id"]
check("the mouse over a cover picks that album", g._hover_aid == first, g._hover_aid)
check("nothing changes before the mouse has rested", g.preview is None and bars() == 0)
g._hover(None)
g._hover(by["PVAA0001"])
check("resting on a cover starts the preview", wait(lambda: g.preview is not None and len(g.preview["frames"]) == 3), g.preview)
want = [mod.preview_frame(by["PVAA0001"], three / n, None) for n in ("b.jpg", "c.jpg", "a.jpg")]
check("it starts after the cover and comes round to it", g.preview["frames"] == want, g.preview["frames"])
pump(0.2)
check("one mark per picture along the bottom", bars() == 3, bars())
seen = set()
wait(lambda: seen.add(g.preview["n"]) or len(seen) == 3, 5)
check("it steps through all of them", seen == {0, 1, 2}, seen)
g._hover(by["PVAA0001"]); n = g.preview_token
check("staying on the same cover does not restart it", g.preview is not None and g.preview_token == n)
g._hover(None); pump(0.1)
check("moving off puts the cover back", g.preview is None and bars() == 0 and g._tick_job is None)
g._hover(by["PVBB0001"]); pump(0.6)
check("an album with one picture does not cycle", bars() == 0 and not (g.preview or {}).get("frames"), g.preview)
g._hover(by["PVAA0001"]); wait(lambda: g.preview is not None and len(g.preview["frames"]) == 3)
g.scroll(1); pump(0.1)
check("scrolling stops it", g.preview is None and bars() == 0)
g._hover(by["PVAA0001"]); wait(lambda: g.preview is not None and len(g.preview["frames"]) == 3)
app.lib_mode_var.set("list"); app._lib_mode_changed(); pump(0.5)
check("leaving Covers stops it", g.preview is None and g._tick_job is None, g.preview)
app.lib_mode_var.set("grid"); app._lib_mode_changed(); pump(0.3)
labels = lambda: [e[0] for e in app._lib_more_entries([]) if e]
check("More offers to turn it off", "Turn off preview on hover" in labels(), labels())
g._hover(by["PVAA0001"]); wait(lambda: g.preview is not None and len(g.preview["frames"]) >= 1)
app.lib_toggle_preview(); pump(0.2)
check("turning it off stops the one running", app.cover_preview is False and g.preview is None and bars() == 0)
g._hover(None); g._hover(by["PVAA0001"]); pump(0.5)
check("and no cover cycles any more", g.preview is None and bars() == 0 and "Turn on preview on hover" in labels())
app._save_now() if hasattr(app, "_save_now") else pump(1.5)
app.quit_app(); pump(0.3)
check("the choice is remembered", json.loads(mod.CONFIG_PATH.read_text()).get("cover_preview") is False)
check.done()
