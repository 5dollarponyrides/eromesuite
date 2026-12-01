import os, sys, tempfile, threading, time, shutil
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
tmp = Path(tempfile.mkdtemp()); logs = []
log = lambda m, level="info": logs.append((level, m))
s = mod.make_session()
blob = os.urandom(600_000)
def url(name): return f"https://v9.erome.com/111/ALB1/{name}"
def path(name): return f"/v9/111/ALB1/{name}"
for n in ("a_720p.mp4","b_720p.mp4","b_480p.mp4","c_720p.mp4","d_720p.mp4","e_720p.mp4","f_720p.mp4","g_720p.mp4"):
    fake.files[path(n)] = blob

print("=== plain download ===")
ctl = mod.Ctl(); dest = tmp/"a.mp4"
u, moved = mod.download_candidates(s, [url("a_720p.mp4")], dest, ctl, None, log)
check("file arrives intact", dest.read_bytes() == blob)
check("reports bytes moved", moved == len(blob))
check("no .part left behind", not list(tmp.glob("*.part")))

print("=== resume from a partial ===")
dest = tmp/"c.mp4"; part = mod.part_path(dest, url("c_720p.mp4")); part.write_bytes(blob[:250_000])
fake.hits.clear()
u, moved = mod.download_candidates(s, [url("c_720p.mp4")], dest, ctl, None, log)
check("resumed file is byte-identical", dest.read_bytes() == blob)
check("asked the server for the remainder only", fake.hits[0][1] == "bytes=250000-", fake.hits[0])
check("only the missing bytes were transferred", moved == len(blob) - 250_000, moved)

print("=== partial from a DIFFERENT rendition is not reused ===")
dest = tmp/"b.mp4"; mod.part_path(dest, url("b_720p.mp4")).write_bytes(b"X" * 100_000)
fake.behave[path("b_720p.mp4")] = ["dead"]
u, moved = mod.download_candidates(s, [url("b_720p.mp4"), url("b_480p.mp4")], dest, ctl, None, log)
check("fell back to the lower rendition", u.endswith("b_480p.mp4"))
check("fallback file is clean (no bytes from the other partial)", dest.read_bytes() == blob)
check("stale partial cleaned up after success", not list(tmp.glob("b.mp4*.part")))

print("=== truncated transfer retries and resumes ===")
dest = tmp/"d.mp4"; fake.behave[path("d_720p.mp4")] = ["truncate"]; fake.hits.clear()
u, moved = mod.download_candidates(s, [url("d_720p.mp4")], dest, ctl, None, log)
ranges = [h[1] for h in fake.hits]
check("file intact after a mid-transfer drop", dest.read_bytes() == blob)
check("second request continued from the cut, not from zero", len(ranges) == 2 and ranges[1] != "bytes=0-", ranges)

print("=== server says slow down (429) ===")
dest = tmp/"e.mp4"; fake.behave[path("e_720p.mp4")] = ["throttle"]; slowed = []
t0 = time.time()
u, moved = mod.download_candidates(s, [url("e_720p.mp4")], dest, ctl, None, log, None, lambda: slowed.append(1))
check("waited, then succeeded", dest.read_bytes() == blob and time.time() - t0 >= 4.5)
check("told the worker to slow down", slowed == [1])
warned = [m for lv, m in logs if "slow down" in m]
check("the log line carries what the server said", warned and "retry-after: 1" in warned[-1] and "HTTP 429" in warned[-1], warned)
class R:   # a refusal with no Retry-After, from Cloudflare
    status_code = 429
    headers = {"Server": "cloudflare", "CF-RAY": "8a1b-AMS", "Set-Cookie": "erome_session=secret", "Content-Type": "text/html"}
d = mod.throttle_details(R())
check("headers that explain a refusal are kept, cookies are not", "no retry-after" in d and "server: cloudflare" in d and "cf-ray: 8a1b-AMS" in d and "secret" not in d and "Content-Type" not in d, d)
check("nothing to say without a response", mod.throttle_details(None) == "")

print("=== server ignores Range on a resume ===")
dest = tmp/"f.mp4"; mod.part_path(dest, url("f_720p.mp4")).write_bytes(blob[:100_000])
fake.behave[path("f_720p.mp4")] = ["ignore_range"]
u, moved = mod.download_candidates(s, [url("f_720p.mp4")], dest, ctl, None, log)
check("rewrote from scratch instead of appending", dest.read_bytes() == blob)

print("=== bogus oversized partial (416) ===")
dest = tmp/"g.mp4"; mod.part_path(dest, url("g_720p.mp4")).write_bytes(b"Z" * (len(blob) + 50))
u, moved = mod.download_candidates(s, [url("g_720p.mp4")], dest, ctl, None, log)
check("discarded the bad partial and re-downloaded", dest.read_bytes() == blob)

print("=== dead file ===")
try:
    mod.download_candidates(s, [url("nope_720p.mp4")], tmp/"n.mp4", ctl, None, log); dead = False
except mod.DeadFile: dead = True
check("NoSuchKey raises DeadFile without retries", dead)

print("=== stop keeps the partial, next run resumes ===")
big = os.urandom(1_500_000); fake.files[path("slow.mp4")] = big; fake.behave[path("slow.mp4")] = ["slow"]
dest = tmp/"slow.mp4"; ctl2 = mod.Ctl(); res = {}
def run():
    try: mod.download_candidates(s, [url("slow.mp4")], dest, ctl2, None, log)
    except InterruptedError: res["stopped"] = True
th = threading.Thread(target=run); th.start(); time.sleep(0.8); ctl2.stop.set(); th.join(10)
part = mod.part_path(dest, url("slow.mp4"))
check("stop raised InterruptedError", res.get("stopped"))
check("partial kept on stop", part.exists() and 0 < part.stat().st_size < len(big), part.stat().st_size if part.exists() else None)
have = part.stat().st_size; fake.hits.clear()
mod.download_candidates(s, [url("slow.mp4")], dest, mod.Ctl(), None, log)
check("resumed exactly where it stopped", fake.hits[0][1] == f"bytes={have}-" and dest.read_bytes() == big)

print("=== pause holds, resume continues ===")
fake.files[path("p.mp4")] = big; fake.behave[path("p.mp4")] = ["slow"]
dest = tmp/"p.mp4"; ctl3 = mod.Ctl(); seen = []
th = threading.Thread(target=lambda: mod.download_candidates(s, [url("p.mp4")], dest, ctl3, lambda d, t: seen.append(d), log))
th.start(); time.sleep(0.5); ctl3.running.clear(); time.sleep(0.4); a = mod.part_path(dest, url("p.mp4")).stat().st_size
time.sleep(0.6); b = mod.part_path(dest, url("p.mp4")).stat().st_size
ctl3.running.set(); th.join(20)
check("no bytes written while paused", a == b, (a, b))
check("completed after resume", dest.exists() and dest.read_bytes() == big)

print("=== speed limit ===")
fake.files[path("r.mp4")] = os.urandom(400_000); t0 = time.time()
mod.download_candidates(s, [url("r.mp4")], tmp/"r.mp4", mod.Ctl(), None, log, mod.RateLimiter(200_000))
el = time.time() - t0
check(f"400 KB at 200 KB/s took about 2s ({el:.1f}s)", 1.5 <= el <= 3.5)

shutil.rmtree(tmp); check.done()
