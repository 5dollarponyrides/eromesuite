"""Liked list: only what changed is read, whichever end Erome adds new likes to."""
import os, sys, json, time, tempfile, threading
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
from harness import *
mod = load_app(); fake = start_fake(); patch_network(mod, fake); check = Checker()
PER = 4
ids = lambda a, b: [f"L{i:07d}" for i in range(a, b)]

def publish(likes, links=True):
    """Erome's liked list: PER albums a page, page links at the bottom."""
    for k in [k for k in fake.pages if k.startswith("/www/user/liked")]:
        del fake.pages[k]
    chunks = [likes[i:i + PER] for i in range(0, len(likes), PER)] or [[]]
    nav = '<ul class="pagination">' + "".join(
        f'<li><a class="page-link" href="http://www.erome.com/user/liked?page={n}">{n}</a></li>'
        for n in range(1, len(chunks) + 1)) + "</ul>"
    for n, chunk in enumerate(chunks, 1):
        fake.pages[f"/www/user/liked?page={n}"] = fake.listing_html(chunk).replace(
            "</body>", (nav if links and len(chunks) > 1 else "") + "</body>")
    fake.pages["/www/user/liked"] = fake.listing_html([])     # any page past the end

def fetch(root, **kw):
    fake.hits.clear()
    got = mod.fetch_liked_albums(mod.make_session(), root, logs.append,
                                 kw.pop("stop", None) or threading.Event(), **kw)
    return [mod.album_id_of(u) for u in got], [h[0].split("page=")[1] for h in fake.hits if "page=" in h[0]]

logs = []
for name, grow in (("newest first", lambda new, old: new[::-1] + old),
                   ("newest last", lambda new, old: old + new)):
    print(f"=== {name} ===")
    root = Path(tempfile.mkdtemp())
    likes = ids(0, 30)
    publish(likes)
    got, pages = fetch(root)
    check("the first fetch reads every page once", got == likes and pages == list("12345678"), (got, pages))
    got, pages = fetch(root)
    check("nothing new: the first and last page only", set(got) == set(likes) and pages == ["1", "8"], pages)
    likes = grow(ids(30, 31), likes); publish(likes)
    got, pages = fetch(root)
    check("one new like: found, two pages", got[0] == "L0000030" and len(got) == 31 and len(pages) == 2, (got, pages))
    likes = grow(ids(31, 41), likes); publish(likes)
    got, pages = fetch(root)
    check("ten new likes: all found, not the whole list", set(got) == set(likes) and len(pages) < 6, pages)
    likes = [x for x in likes if x != "L0000003"]; publish(likes)
    got, pages = fetch(root)
    check("an unliked album: the whole list is read and it is dropped",
          set(got) == set(likes) and len(pages) == len(set(pages)) == 10, pages)
    likes = likes[:18] + ["MIDDLE01"] + likes[18:]; publish(likes)
    got, _ = fetch(root)
    check("a new one in the middle is found too", "MIDDLE01" in got and len(got) == len(likes))
    got, pages = fetch(root, full=True)
    check("full reads everything", got == likes and len(pages) == 11, pages)
    saved = json.loads((root / mod.LIKED_NAME).read_text())
    saved["full_at"] = time.time() - 8 * 86400
    (root / mod.LIKED_NAME).write_text(json.dumps(saved))
    _, pages = fetch(root)
    check("so does the first fetch after a week", len(pages) == 11, pages)

print("=== awkward lists ===")
root = Path(tempfile.mkdtemp()); publish(ids(0, 10), links=False)
got, pages = fetch(root)
check("no page links: read until nothing new", got == ids(0, 10) and pages == list("1234"), (got, pages))
publish(ids(0, 11), links=False)
check("...and a new like is still found", "L0000010" in fetch(root)[0])
root = Path(tempfile.mkdtemp()); publish(ids(0, 3)); fetch(root)
publish(ids(0, 5))
check("growing from one page to two", set(fetch(root)[0]) == set(ids(0, 5)))
publish([])
check("an empty list gives nothing and keeps the memory", fetch(root)[0] == [] and len(mod.read_liked(root)["ids"]) == 5)
(root / mod.LIKED_NAME).write_text('{"ids": 5}'); publish(ids(0, 9))
check("a damaged memory file is ignored", fetch(root)[0] == ids(0, 9))
check("without a library folder it reads everything", fetch(None)[0] == ids(0, 9))

print("=== errors and stopping ===")
root = Path(tempfile.mkdtemp()); publish(ids(0, 30))
fake.behave["/www/user/liked"] = [None, None, "throttle"]
got, pages = fetch(root)
check("slowed down half way: what was read is returned, nothing remembered",
      got == ids(0, 8) and not (root / mod.LIKED_NAME).exists(), got)
fetch(root); publish(["NEW00001"] + ids(0, 30))
fake.behave["/www/user/liked"] = [None, "throttle"]
got, _ = fetch(root)
check("same with a remembered list: new and waiting albums are returned", got == ["NEW00001"] + ids(0, 30), got)
logs.clear(); fetch(root)
check("the interrupted fetch did not hide the new album", any("1 new since" in m for m in logs), logs)
stop = threading.Event(); stop.set()
check("stopped before it starts", fetch(root, stop=stop) == ([], []))

print("=== logged out ===")
fake.login = {"user": "a", "password": "b", "captcha": None}
fake.guest_redirect = "/www/explore"
fake.pages["/www/explore"] = fake.listing_html(["NOTLIKED1"])
check("sent to a page full of other albums: none of them are taken", fetch(root)[0] == [])
s = mod.make_session()
check("and that does not count as logged in", mod.session_logged_in(s) is False)
check.done()
