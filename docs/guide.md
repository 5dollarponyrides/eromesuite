# Erome Suite guide

One section per tab, in the order they appear in the window. New here? The
[README](../README.md) has the download links and the first-run steps.

- [Around the window](#around-the-window)
- [Download](#download)
- [Library](#library)
- [Watchlist](#watchlist) and [watched albums](#watched-albums)
- [Rename](#rename)
- [Tools](#tools)
- [Settings](#settings)
- [Running on a schedule](#running-on-a-schedule)
- [Notifications](#notifications)

## Around the window

- **Library** (top): the folder downloads go to. **Browse...** picks another,
  **Open** shows it in your file manager.
- **Login** (top right): whether the app is logged in to Erome. Click it to log
  in or check again. A login is only needed for **My liked albums**.
- **Activity** (bottom): what the app is doing, in plain words. **Copy** and
  **Save...** are handy when something goes wrong. Drag the small handle above
  it to give it more room.
- **Status bar**: what is running, free space on the Library drive, and the
  **Buy me some lotion** link for donations.

## Download

![Download tab](images/download.png)

**Add to queue.** Paste album links, profile links or usernames into the box
and click **Add to queue** (or press Ctrl+Enter). Any text that has album links
in it works, so you can paste a whole page or message. **Paste and add** does it
straight from the clipboard. A profile link or username queues every album on
that profile you do not have yet.

**My liked albums** queues the albums you have liked on Erome and not downloaded
yet. It needs a login. The first time it reads your whole liked list; after that
it reads only what changed, usually two pages. It reads the whole list again once
a week, when you have unliked albums, or when **Re-scan completed albums** is on.

**Watch clipboard**: while this is on, any album link you copy anywhere is
added to the queue. This is also how the [userscript](userscript.md) hands
albums to the app (keys D and W).

**The queue** shows each album with its uploader, file count and status.
Right-click an album to open its page or folder, copy its link, move it to the
top or remove it. **Remove**, **Clear finished** and **Clear all** tidy it up.
The queue is saved, so it is still there next time.

An album that can never be downloaded (a broken one, or one you just do not
want) would otherwise come back every time **My liked albums** or a watchlist
check runs. Right-click it > **Leave out of future fetches** to stop that. It
then shows under Watchlist > [Left out](#left-out), where you can change your
mind.

Drag the edge between two column headings to make a column wider or narrower,
here and in the Library list. The app remembers the widths.

**Start, Pause, Stop.** Stop waits for the current piece of a file to finish;
partial files are kept and resume next time. The two bars show the whole run
and the current file.

**Re-scan completed albums**: normally an album that finished cleanly is
skipped without even loading its page. Turn this on to look at every queued
album again for new files. For albums you want looked at again every time, use
[watched albums](#watched-albums) instead.

Files already in your Library are never downloaded twice, even after they are
renamed.

## Library

![Library tab, list view](images/library-list.png)

Everything you have downloaded, read from the `info.json` file the app keeps in
each album folder. The tab scans your Library the first time you open it;
**Refresh** (or F5) scans again.

- **Search** matches title, uploader or album ID as you type.
- **The filter** shows all albums, only those with missing files, only complete
  ones, those with files Erome no longer has, only
  [watched albums](#watched-albums), or albums
  [deleted from Erome](#deleted-albums).
- **Sort**: newest or oldest download, biggest or smallest, most or fewest
  files, title, uploader, albums with missing files first, or albums deleted
  from Erome first. It applies to
  both views and is remembered.
- **List** shows title, uploader, files, size, download date and status.
  Clicking a column heading sorts by it too. **Covers** shows a picture for each album (the
  screenshot at the top of the README): a picture from the album, else a frame
  from the first video if [ffmpeg](https://ffmpeg.org/download.html) is
  installed, else the preview Erome shows for the album. The number in the top right
  corner of each cover is how many files you have from that album. Rest the
  mouse on a cover and it cycles through the album: its pictures, and with
  ffmpeg installed a few frames from each video. The marks along the bottom
  show where it is. The first time takes a moment per album while the
  pictures are made; after that they are kept. **More** has **Turn off
  preview on hover**.
- **Uploaders** shows one line per uploader: how many albums, files and how
  much space you have from them, the latest download, and whether files are
  missing or the uploader is on your Watchlist. The search and the filter apply
  here too. Double-click an uploader to see only their albums in List or
  Covers; **All uploaders** above the list goes back. The buttons under the
  list work on every album of the uploaders you select.

The buttons under the list work on the selected albums. The less common ones
are under **More**, and right-click gives everything:

| Button | What it does |
|--------|--------------|
| **Play** | Opens the album's first video in your video player |
| **Open folder** | Shows the album's folder (double-click does the same) |
| **Open on Erome** | Opens the album's page in your browser |
| **Watch** | Adds the album to your [watched albums](#watched-albums), or removes it if it is already watched |
| More > **Re-check for new files** | Queues the album so the downloader looks at it again, in case the uploader added files. Files you have are not downloaded again |
| More > **Repair missing files** | For files that are recorded but no longer on disk: forgets them and queues the album, so the next run downloads exactly what is missing. With nothing selected it repairs the whole library. It also appears as an orange button whenever there is something to repair |
| More > **Check if still on Erome** | Loads the album's page to see whether Erome still has it. See [Deleted albums](#deleted-albums) |
| More > **Export CSV...** | Saves the list as a spreadsheet |

Watched albums say "watched" in the Status column, and on their cover.

### Deleted albums

When Erome no longer has an album, it says "deleted from Erome" in the Status
column and on its cover. Your copy is not touched. An album that only lost some
of its files says how many on its cover instead ("2 file(s) gone from Erome").

The app notices on its own when a download, a re-check or a watched album check
finds the album's page gone, and when it looks up a cover for an older album.
To check your whole library, use **Check for deleted albums** on the Tools tab
(it loads one album page a second), or right-click albums > **Check if still on
Erome** (also under **More**). If an album comes back, the mark goes away the next time it is
checked. The marks are kept in `gone_albums.json` in the Library folder.

## Watchlist

The Watchlist has three sub-tabs, each showing how many it holds: Profiles,
Watched albums and Left out.

### Profiles

![Watchlist tab, Profiles](images/watchlist.png)

Profiles you want to keep up with. Type a username or paste a profile link and
click **Add**. **Import favorites from userscript backup...** adds every user
you starred in the userscript (pick its `ees-backup-*.json` file).

**Check all for new albums** (or **Check selected**) lists each profile's
albums and queues only the ones you have not downloaded yet. The list shows how
many albums each profile has, how many were new last time, and when it was
checked. **Open profile** opens it in your browser.

The app can check by itself every few hours while it is open, and download
what it finds: see Settings > [Background](#background). To check while the
app is closed, use [Running on a schedule](#running-on-a-schedule).

### Watched albums

![Watchlist tab, Watched albums](images/watched-albums.png)

Single albums whose uploader may add more files later. Each one is looked at
again on every watchlist check (the button, the timer in the background, and
the daily scheduled run), and only files you do not have yet are downloaded.

Three ways to watch an album:

- In the **Library**, select it and click **Watch** (or right-click >
  **Watch for new files**). In Covers view you pick it by its picture.
- Paste its link into **Album link** here and click **Watch**.
- On the album in your browser, press **W** with the [userscript](userscript.md).

Album titles are often generic, so the list shows more than the title: the
uploader, the **album ID** (the part after `/a/` in its link, different for
every album), when you started watching it, when it was last checked and when
it last had new files. **Show in Library** (or double-click) jumps to that
exact album in the Library, where Covers view shows its picture. **Open on
Erome** opens its page.

**Check watched albums now** looks at all of them straight away. When one has
new files, the Activity log and a notification say which album and how many,
for example "New files in watched albums: New set (3)".

To keep the list from growing forever, Settings > Background can stop
watching an album after a number of days with no new files.

### Left out

Albums that **My liked albums**, a watchlist check and the daily run do not
queue, with the reason:

- **You left it out**: right-click > **Leave out of future fetches** in the
  queue.
- **Deleted from Erome**: its page is gone (Erome answers 404 or 410). The app
  notes this the first time it tries.
- **Your content filter skips it**: nothing in it matched the filter under
  Settings > Downloads. This only lasts while the filter stays the same: change
  it and the next check reads those albums again, since they may qualify now.

**Download after all** stops leaving the selected albums out and queues them
(for filtered ones, change the filter instead). **Open on Erome** opens the
album's page. An album you add yourself, by pasting its link, always
downloads, left out or not.

## Rename

![Rename tab](images/rename.png)

Erome's file names are random. This tab renames videos to the album's title:
`Title.mp4` for an album with one video, `Title_01.mp4`, `Title_02.mp4` and so
on in page order for several.

1. **Scan (dry run)** lists every rename it would make, without changing
   anything.
2. **Apply renames** does it. Every change is written to `rename_log.csv` in
   the Library.

Renamed files are never downloaded again. To rename each album automatically as
it finishes, turn on **Rename videos to the album title as each album
finishes** under Settings > Downloads > File layout.

The **Undo** tab reverses renames, newest batch first: **Scan undo (dry run)**
shows what would be put back, then **Undo this batch** or **Undo everything**.

## Tools

![Tools tab](images/tools.png)

While a tool runs, a bar at the top shows what it is doing and how far it got,
with **Cancel** to stop it. Downloads have their own Stop button.

**Check your library**

| Tool | What it does |
|------|--------------|
| **Health check** | Looks for partial downloads, leftover rename scratch files, empty files, folders without `info.json` and albums with missing files. **Delete partial downloads** clears the half-finished files |
| **Deleted albums** | Loads every album's page, one a second, and marks the albums Erome no longer has. See [Deleted albums](#deleted-albums) |
| **Recover lost files** | Checks every recorded file that is not on disk (failed, gone from Erome, or deleted) to see whether Erome still has it, then offers to queue what can be recovered. Writes `recovery_report.csv` |
| **Duplicate finder** | Finds files that are byte for byte identical across albums (reuploads are common). Extra copies move to a `_duplicates` folder, never deleted, and **Put duplicates back** undoes it. Videos only unless **Include images** is on |

**Fix the records**

| Tool | What it does |
|------|--------------|
| **Rebuild archive** | Rebuilds the list of downloaded files from the `info.json` files on disk. Run it if that list is lost or you moved the Library, so nothing downloads twice |
| **Failed files** | Queues the albums behind every file that failed, and clears the list |

The daily run with no window is under Settings > [Background](#background).

## Settings

Settings save by themselves and apply to the next **Start**. Pick a section on
the left; the app remembers which one you had open.

### Downloads

![Settings, Downloads](images/settings-downloads.png)

**Content**
- **Download**: everything, videos only or images only.
- **Skip videos shorter than / longer than** a number of seconds (0 = off).
- **Skip albums containing** / **Only albums containing**: words or phrases,
  separated by commas, matched in the album title and the uploader's name,
  ignoring capitals.

Change a filter and press **Start**: albums it skipped, or left files out of,
are looked at again under the new one, including finished albums still in the
queue. Files you already have are not downloaded again.

**File layout**: how folders and files are named, built from `{title}`, `{id}`,
`{uploader}`, `{file}`, `{n}` and `{ext}`. A `/` makes a subfolder. The line
under it shows an example. Keep `{id}` in flat layouts so albums with the same
title do not collide. An album that already has a folder keeps using it.

**Speed and politeness**: parallel downloads (1 to 4), the pause between files
and between albums, and a speed limit. If Erome pushes back, the app waits and
then doubles the pause between files for the rest of that run by itself.

**Network**: a proxy, for places where Erome is blocked, for example
`socks5://127.0.0.1:1080`. **Test** checks it.

### Background

![Settings, Background](images/settings-background.png)

**While the app is open**
- **Keep running in the system tray** (the Dock on a Mac) when the window is
  closed.
- **Check the watchlist every** 1 to 24 hours (0 = off), and **Download what it
  finds straight away**.
- **Stop watching an album after** a number of days with no new files
  (0 = never).

**While the app is closed**: a daily run. See
[Running on a schedule](#running-on-a-schedule).

### Notifications

Desktop notifications when downloads finish and when the watchlist finds
something, and the same messages to your phone or a chat. See
[Notifications](#notifications).

### Login

Only needed for My liked albums.
- **Log in...** opens a separate Edge, Chrome, Brave or Chromium window with
  its own profile, so it never touches your normal browsing. You log in there
  yourself, including the "I am human" check.
- Or the app can read the login of a normal (not private) browser window:
  pick the browser under **Read cookies from**.
- Or paste a Cookie header, for example from the
  [userscript](userscript.md)'s **Send this login to Erome Suite**.
- **Test login** checks it, **Forget** removes the saved login and the login
  window's profile.

### App

- **Look**: the color theme.
- **Move or reset your settings**: **Export...** saves your settings,
  watchlist, watched albums and queue to one file, for a new PC or as a backup
  (never your login). **Import...** reads such a file. **Reset to defaults**
  keeps your Library, login, watchlist and queue.
- **Updates and help**: whether to be told about new versions, **Copy
  diagnostics...** for reporting a problem (see
  [Installing](install.md#reporting-a-problem)), and the donation window.

## Running on a schedule

Settings > Background > **While the app is closed** makes this PC download whatever is new once a
day, with no window: your saved queue, your liked list, every watchlist profile
and your watched albums. Pick a time and click **Create or update schedule**.

- It uses the settings saved in the app, and sends your notifications if any
  are set.
- It writes `erome_suite_run.log` in the Library; **Open run log** shows it. The activity
  log at the bottom of the window shows the same lines: a run that happened while the app
  was closed appears there the next time you open it, and one that happens while it is
  open appears within half a minute.
- The PC has to be on, and you signed in, at that time.
- It uses Task Scheduler on Windows (a task named `erome-suite-run`), launchd
  on a Mac, and a systemd timer or cron on Linux.

**Remove** takes the schedule away again. Do that before you delete the app.

## Notifications

A desktop notification can pop up when downloads finish and when the watchlist
(or a watched album) has something new. Both are off until you turn them on
under Settings > Notifications, so nothing pops up on a shared computer unless
you want it to.

**Discreet wording** (on unless you turn it off) applies to both the desktop and
the phone / chat messages: they come with a plain "Downloads" title and counts
only, such as "Downloads finished: 12 new file(s)." or "New files in 2 watched
album(s).", never the app's name, the site, or album, profile and uploader
names. The tray icon is called "Downloads" too. The details stay in the app's
log. Turn it off to get the full text.

To get the same messages on your phone or in a chat, put one or more addresses
in **Phone / chat**, separated by spaces, and click **Test**. These are sent
whether or not the desktop ones are on, so you can get messages on your phone
with nothing showing on the computer:

- [ntfy](https://ntfy.sh/): `https://ntfy.sh/your-topic`, or your own ntfy
  server's address. Install the ntfy app on your phone and subscribe to the
  same topic.
- Pushover, Discord, Telegram, email, Gotify and about 100 more, as an Apprise
  address, for example `pover://user_key@app_token` or
  `discord://webhook_id/webhook_token`. The easiest way to get one right is the
  [Apprise URL builder](https://appriseit.com/url-builder/): pick the service,
  fill in its fields and copy the address. The
  [Apprise wiki](https://github.com/caronc/apprise/wiki) has a page per service.
  Both are linked under the field.

The downloaded app includes Apprise. Running from source, it needs
`python -m pip install apprise` (or `python -m pip install -r requirements.txt`
for everything); until then only ntfy addresses work, and Settings >
Notifications says so.

The scheduled run sends its summary to the same addresses.
