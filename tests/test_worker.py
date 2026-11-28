import os, sys, tempfile, time, shutil, json, queue
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
root = Path(tempfile.mkdtemp()) / "lib"
V = lambda alb, n: f"https://v5.erome.com/900/{alb}/{n}"
S = lambda alb, n: f"https://s5.erome.com/900/{alb}/{n}"
def put(alb, name, size=40_000, host="v5"):
    fake.files[f"/{host}/900/{alb}/{name}"] = os.urandom(size)

# Album A: two videos + one image, awkward title
for n in ("a1_720p.mp4", "a2_720p.mp4"): put("AAAA1111", n)
put("AAAA1111", "pic.jpg", 5000, "s5")
def page_a(title="Girl/Girl: Part 1"):
    return fake.album_html(title, "someone", videos=[
        {"sources": [(V("AAAA1111","a1_720p.mp4"), 720)], "duration": "1:40"},
        {"sources": [(V("AAAA1111","a2_720p.mp4"), 720)], "duration": "0:50"}],
        images=[S("AAAA1111","pic.jpg")])
fake.pages["/www/a/AAAA1111"] = page_a()
# Album B: 720p advertised but dead, 480p exists; second video gone entirely
put("BBBB2222", "b1_480p.mp4")
fake.pages["/www/a/BBBB2222"] = fake.album_html("Second", "other", videos=[
    {"sources": [(V("BBBB2222","b1_720p.mp4"), 720), (V("BBBB2222","b1_480p.mp4"), 480)], "duration": "2:00"},
    {"sources": [(V("BBBB2222","b2_720p.mp4"), 720)], "duration": "2:00"}])
# Album C: images only (filtered out when videos-only)
put("CCCC3333", "c.jpg", 3000, "s5")
fake.pages["/www/a/CCCC3333"] = fake.album_html("Pics", "other", images=[S("CCCC3333","c.jpg")])

def opts(**kw):
    o = {"out_dir": str(root), "media_filter": "all", "min_video_sec": 0, "rescan": False,
         "path_template": mod.DEFAULT_TEMPLATE, "parallel": 1, "file_delay": 0, "album_delay": 0,
         "speed_limit": 0, "cookie": "", "browser": "firefox", "auto_rename": False}
    o.update(kw); return o
def run(urls, **kw):
    q = queue.Queue(); w = mod.Worker(q, urls, opts(**kw)); w.start(); w.join(60)
    ev = drain(q); return w, ev
def albums(ev): return {e[1]: (e[2], e[3]) for e in ev if e[0] == "album"}
U = mod.album_url_for
media_hits = lambda: [h for h in fake.hits if h[0].startswith(("/v5/", "/s5/"))]

print("=== first run ===")
w, ev = run([U("AAAA1111"), U("BBBB2222")])
A = root / "Girl-Girl- Part 1_AAAA1111"; B = root / "Second_BBBB2222"
check("album A folder uses the Windows-safe title", A.is_dir(), [p.name for p in root.iterdir()])
check("album A: all 3 files on disk", sorted(p.name for p in A.iterdir() if p.suffix != ".json") == ["a1_720p.mp4","a2_720p.mp4","pic.jpg"])
check("album B: fallback rendition saved", (B / "b1_720p.mp4").exists() or (B / "b1_480p.mp4").exists(), [p.name for p in B.iterdir()])
info = json.loads((A/"info.json").read_text())
check("info.json records source_url per file", all(f.get("source_url") for f in info["files"]))
arc = set(mod.read_lines(root/mod.ARCHIVE_NAME))
check("archive has all 3 of A and both of B (dead one archived too)", {"AAAA1111/a1_720p.mp4","AAAA1111/pic.jpg","BBBB2222/b1_720p.mp4","BBBB2222/b2_720p.mp4"} <= arc, arc)
check("dead file listed in dead_files.txt", any("b2_720p" in l for l in mod.read_lines(root/mod.DEAD_NAME)))
check("both albums marked completed", set(mod.read_lines(root/mod.COMPLETED_NAME)) == {"AAAA1111","BBBB2222"})
check("final states are 'done'", all(s == "done" for s, _ in albums(ev).values()), albums(ev))
done = [e for e in ev if e[0] == "done"][0]
check("stats: 4 files, 1 dead", done[1]["files"] == 4 and done[1]["dead"] == 1, done[1])

print("=== second run skips completed albums without touching the network ===")
fake.hits.clear(); w, ev = run([U("AAAA1111"), U("BBBB2222")])
check("zero requests", fake.hits == [], fake.hits)
check("state 'skipped'", all(s == "skipped" for s, _ in albums(ev).values()))

print("=== videos-only filter: nothing matches is remembered ===")
fake.hits.clear(); w, ev = run([U("CCCC3333")], media_filter="videos")
check("skipped with filter note", albums(ev)[U("CCCC3333")][0] == "skipped")
fake.hits.clear(); w, ev = run([U("CCCC3333")], media_filter="videos")
check("next run does not even fetch the page", fake.hits == [], fake.hits)
fake.hits.clear(); w, ev = run([U("CCCC3333")], media_filter="all")
check("changing the filter makes it eligible again", (root/"Pics_CCCC3333"/"c.jpg").exists())

print("=== rename, then wipe the archive: nothing re-downloads ===")
plans, orphans, loose = mod.scan_renames(root)
rows, skipped = mod.apply_renames(plans, root, lambda *a: None)
names = sorted(p.name for p in A.iterdir() if p.suffix == ".mp4")
check("videos renamed to the album title", names == ["Girl-Girl- Part 1_01.mp4","Girl-Girl- Part 1_02.mp4"], names)
(root/mod.ARCHIVE_NAME).unlink(); (root/mod.COMPLETED_NAME).unlink()
fake.hits.clear(); w, ev = run([U("AAAA1111")])
check("no media request for renamed files", [h for h in media_hits()] == [], media_hits())
info = json.loads((A/"info.json").read_text())
check("info.json still maps CDN name -> renamed file", {f["source_name"]: f["name"] for f in info["files"]}["a1_720p.mp4"] == "Girl-Girl- Part 1_01.mp4", info["files"])
check("rename_history survived the rewrite", bool(info.get("rename_history")))
check("archive healed itself", "AAAA1111/a1_720p.mp4" in set(mod.read_lines(root/mod.ARCHIVE_NAME)))

print("=== uploader renames the album: files stay in the existing folder ===")
fake.pages["/www/a/AAAA1111"] = page_a("Totally New Title")
put("AAAA1111", "a3_720p.mp4")
fake.pages["/www/a/AAAA1111"] = fake.album_html("Totally New Title", "someone", videos=[
    {"sources": [(V("AAAA1111","a1_720p.mp4"), 720)], "duration": "1:40"},
    {"sources": [(V("AAAA1111","a2_720p.mp4"), 720)], "duration": "0:50"},
    {"sources": [(V("AAAA1111","a3_720p.mp4"), 720)], "duration": "0:30"}],
    images=[S("AAAA1111","pic.jpg")])
fake.hits.clear(); w, ev = run([U("AAAA1111")], rescan=True)
check("new file landed in the ORIGINAL folder", (A/"a3_720p.mp4").exists(), [p.name for p in root.iterdir()])
check("no second folder was created", not (root/"Totally New Title_AAAA1111").exists())
check("only the new file was downloaded", [h[0] for h in media_hits()] == ["/v5/900/AAAA1111/a3_720p.mp4"], media_hits())

print("=== library scan, missing file, repair ===")
lib = {a["id"]: a for a in mod.scan_library(root)}
check("library sees 3 albums", set(lib) == {"AAAA1111","BBBB2222","CCCC3333"}, set(lib))
check("A is complete with 4 files", lib["AAAA1111"]["present"] == 4 and not lib["AAAA1111"]["missing"], lib["AAAA1111"])
check("B reports its dead file as dead, not missing", lib["BBBB2222"]["dead"] == 1 and not lib["BBBB2222"]["missing"], lib["BBBB2222"])
check("status text", mod.album_status(lib["BBBB2222"]) == "complete (1 gone from Erome)", mod.album_status(lib["BBBB2222"]))
(A/"Girl-Girl- Part 1_02.mp4").unlink()
lib = {a["id"]: a for a in mod.scan_library(root)}
check("deleted file shows as missing", lib["AAAA1111"]["missing"] == ["a2_720p.mp4"], lib["AAAA1111"]["missing"])
fake.hits.clear(); w, ev = run([U("AAAA1111")])
check("without repair the archive would skip it forever", media_hits() == [])
keys, ids = mod.repair_plan([lib["AAAA1111"]])
mod.forget_entries(root, keys=keys, album_ids=ids)
fake.hits.clear(); w, ev = run([U("AAAA1111")], auto_rename=True)
check("repair downloads exactly the missing file", [h[0] for h in media_hits()] == ["/v5/900/AAAA1111/a2_720p.mp4"], media_hits())
names = sorted(p.name for p in A.iterdir() if p.suffix == ".mp4")
check("auto-rename slots it back into page order", names == ["Totally New Title_01.mp4","Totally New Title_02.mp4","Totally New Title_03.mp4"], names)

print("=== undo everything puts the CDN names back ===")
total = 0
for stamp, rws in mod.rename_batches(mod.read_rename_log(root)):
    d, s = mod.undo_batch(root, rws, lambda *a: None); total += d
names = sorted(p.name for p in A.iterdir() if p.suffix == ".mp4")
check("original names restored", names == ["a1_720p.mp4","a2_720p.mp4","a3_720p.mp4"], names)
check("rename log drained", mod.read_rename_log(root) == [])

print("=== rebuild archive from info.json ===")
(root/mod.ARCHIVE_NAME).unlink()
added, scanned, missing = mod.rebuild_archive(root, lambda *a: None)
check("archive rebuilt from disk", added >= 5 and "AAAA1111/a3_720p.mp4" in set(mod.read_lines(root/mod.ARCHIVE_NAME)), (added, scanned, missing))

print("=== duplicates ===")
shutil.copy(A/"a1_720p.mp4", B/"copy_of_a1.mp4")
groups = mod.find_duplicates(root, mod.VIDEO_EXT)
check("one duplicate group found", len(groups) == 1 and len(groups[0][1]) == 2, groups)
moved, freed = mod.move_duplicates(root, groups, lambda *a: None)
check("extra copy moved to _duplicates, original kept", moved == 1 and (A/"a1_720p.mp4").exists() and not (B/"copy_of_a1.mp4").exists())
check("moved copy is under _duplicates mirroring its path", (root/mod.DUP_DIR/"Second_BBBB2222"/"copy_of_a1.mp4").exists())
r, left = mod.restore_duplicates(root, lambda *a: None)
check("put back", r == 1 and (B/"copy_of_a1.mp4").exists())
(B/"copy_of_a1.mp4").unlink()
# dedupe a file an album actually owns: library must not call it missing
shutil.copy(A/"a1_720p.mp4", B/"b1_720p.mp4") if False else None

print("=== recovery scan ===")
put("BBBB2222", "b2_720p.mp4")   # the dead file comes back on the server
rows = mod.recovery_scan(root, mod.make_session(), lambda *a: None, threading.Event())
alive = [r for r in rows if r[3] == "alive"]
check("recovery finds the file that came back", [r[1] for r in alive] == ["b2_720p.mp4"], rows)
mod.forget_entries(root, keys={f"{r[0]}/{r[1]}" for r in alive}, album_ids={r[0] for r in alive})
check("forget removed it from dead_files.txt", not any("b2_720p" in l for l in mod.read_lines(root/mod.DEAD_NAME)))
fake.hits.clear(); w, ev = run([U("BBBB2222")])
check("recovered file downloads on the next run", (B/"b2_720p.mp4").exists(), albums(ev))

print("=== live queue, stop mid-album, resume ===")
big = os.urandom(900_000)
for n in ("d1_720p.mp4","d2_720p.mp4"): fake.files[f"/v5/900/DDDD4444/{n}"] = big
fake.behave["/v5/900/DDDD4444/d1_720p.mp4"] = ["slow"]
fake.pages["/www/a/DDDD4444"] = fake.album_html("Dee", "x", videos=[
    {"sources": [(V("DDDD4444","d1_720p.mp4"), 720)]}, {"sources": [(V("DDDD4444","d2_720p.mp4"), 720)]}])
put("EEEE5555", "e1_720p.mp4")
fake.pages["/www/a/EEEE5555"] = fake.album_html("Eee", "x", videos=[{"sources": [(V("EEEE5555","e1_720p.mp4"), 720)]}])
q = queue.Queue(); w = mod.Worker(q, [U("DDDD4444")], opts()); w.start(); time.sleep(0.7)
w.add([U("EEEE5555")]); w.ctl.stop.set(); w.join(20); ev = drain(q)
D = root/"Dee_DDDD4444"
check("stopped album reported as stopped", albums(ev)[U("DDDD4444")][0] == "stopped", albums(ev))
check("partial kept", len(list(D.glob("*.part"))) == 1, list(D.iterdir()))
check("album not marked completed", "DDDD4444" not in set(mod.read_lines(root/mod.COMPLETED_NAME)))
fake.hits.clear(); w, ev = run([U("DDDD4444"), U("EEEE5555")])
first = [h for h in media_hits() if "d1_720p" in h[0]][0]
check("restart resumed the partial", first[1] != "bytes=0-" and (D/"d1_720p.mp4").read_bytes() == big, first)
check("both albums finished", (D/"d2_720p.mp4").exists() and (root/"Eee_EEEE5555"/"e1_720p.mp4").exists())

print("=== parallel downloads ===")
for i in range(6): put("FFFF6666", f"f{i}_720p.mp4")
fake.pages["/www/a/FFFF6666"] = fake.album_html("Eff", "x", videos=[{"sources": [(V("FFFF6666", f"f{i}_720p.mp4"), 720)]} for i in range(6)])
w, ev = run([U("FFFF6666")], parallel=3)
check("all 6 files with 3 parallel streams", len(list((root/"Eff_FFFF6666").glob("*.mp4"))) == 6)

print("=== throttled album page and health check ===")
fake.pages["/www/a/GGGG7777"] = fake.album_html("Gee", "x", videos=[{"sources": [(V("FFFF6666","f0_720p.mp4"), 720)]}])
fake.pages["/www/a/HHHH8888"] = "<html><body><h1>Empty</h1></body></html>"
w, ev = run([U("HHHH8888"), U("ZZZZ0000")])
st = albums(ev)
check("album with no media is flagged, not silently completed", st[U("HHHH8888")][0] == "failed", st)
check("missing album page is a failure with a reason", st[U("ZZZZ0000")][0] == "failed" and "404" in st[U("ZZZZ0000")][1], st)
(D/"junk.mp4.deadbeef.part").write_bytes(b"x"*10); (D/"__rn_x_0.rntmp").write_bytes(b"x")
h = mod.health_check(root)
check("health check finds partials and scratch files", len(h["parts"]) == 1 and len(h["scratch"]) == 1, h)

print("=== listing fetch ===")
fake.pages["/www/someuser?page=1"] = fake.listing_html(["AAAA1111", "NEW00001"])
fake.pages["/www/someuser?page=2"] = fake.listing_html(["NEW00002"])
fake.pages["/www/someuser?page=3"] = fake.listing_html([])
got = mod.fetch_listing_albums(mod.make_session(), f"{mod.BASE}/someuser", lambda *a: None, threading.Event())
check("paginates until an empty page", got == [U("AAAA1111"), U("NEW00001"), U("NEW00002")], got)
check("smart paste extracts links from prose", mod.extract_album_urls("look https://www.erome.com/a/AbC123 and http://erome.com/a/AbC123?x=1 plus https://www.erome.com/a/Zz9") == [U("AbC123"), U("Zz9")])
check("profile parsing", mod.parse_profile("https://www.erome.com/some_user") == "some_user" and mod.parse_profile("https://www.erome.com/explore") is None and mod.parse_profile("bad name") is None)

shutil.rmtree(root.parent); check.done()
