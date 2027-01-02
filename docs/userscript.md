# Erome Enhancement Suite (userscript)

A userscript for erome.com in your browser: infinite scroll, filters,
blacklists, favorites, keyboard navigation, better video controls, and a
direct line to the Erome Suite app. It works on its own; the app is optional.

- [Installing](#installing)
- [What it adds](#what-it-adds)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Working with the app](#working-with-the-app)
- [Your data](#your-data)
- [Upgrading from 3.7.0 or older](#upgrading-from-370-or-older)

## Installing

1. Add a userscript manager to your browser:
   [Tampermonkey](https://www.tampermonkey.net/) (Chrome, Edge, Firefox,
   Safari) or [Violentmonkey](https://violentmonkey.github.io/) (Chrome, Edge,
   Firefox).
2. Open
   [the script](https://raw.githubusercontent.com/5dollarponyrides/eromesuite/main/userscript/erome-enhancement-suite.user.js).
   The manager shows an install page: click **Install**.
3. Open erome.com. A round ⚙ button appears in the corner: that is the
   settings panel.

The script updates itself from this repository, so new versions arrive on their
own.

## What it adds

**On listing pages** (home, search, profiles, your liked list):

- **Infinite scroll**: the next page loads as you reach the bottom, and keeps
  going past the point where the site's own loader stops.
- **Show**: all albums, only albums with videos, or only albums with images.
- **Sort albums by** the site's order, most or least viewed, or most or least
  media. Favorite users always sort to the top.
- **Viewed albums** fade out once you have opened them, or can be hidden
  altogether (**Hide viewed albums**). V marks or unmarks one by hand.
- **Hide verified users**.
- **Keyword blacklist**: albums with any of these words in the title are
  hidden (comma-separated). Whole words only: "ai" does not hide "hair".
- **Favorites and blocks**: hover an album card and click ☆ to favorite its
  uploader or ✕ to block them (with Undo). Blocked users' albums disappear
  everywhere. The ⚙ button shows how many albums are hidden on the page.
- **People you follow on Erome**: when you are logged in, albums from
  uploaders on your [Following](https://www.erome.com/user/following) list
  show the uploader's name in teal with a ✓ before it, so you can spot them
  as you scroll. The script reads that list about once a day, and again when you
  open it or press a Follow button. The ⚙ panel (Users) shows how many it
  knows, has **Read my Following list again**, and can turn the highlight off.
- **Scroll position** is remembered when you open an album and come back.

**On album pages**:

- **Shortest video**: videos shorter than a set length are hidden. T shows
  everything on this album for now.
- **Video controls**: seek and speed keys (below), and the speed you pick is
  remembered.

**Everywhere**:

- **History**: the clock button above ⚙ (or H) lists the albums and profiles
  you opened and the searches you ran, newest first, grouped by day. Filter to
  albums, profiles or searches, search titles and uploaders, send an album to Erome Suite with ⬇, or remove
  an entry with ✕. Opening a page again moves it to the top. It keeps the last
  300, and albums you sent to the app say so.

**On touch screens**: the ✕ and ☆ buttons are always visible, and a ▶ button
plays a preview of the album's thumbnails. **Tap-preview shows** picks videos,
images or both; **Preview buttons** can be set to always show if they vanish on
your phone.

## Keyboard shortcuts

On listing pages:

| Key | Does |
|-----|------|
| J / K | Next / previous album |
| Enter | Open the selected album |
| Shift+Enter | Open it in a new tab |
| V | Mark the selected album viewed, or not |
| F | Favorite or unfavorite the uploader |
| X | Block the uploader (Undo in the message that appears) |
| D | Send the album to Erome Suite (the selected one, or the one under the mouse) |
| Shift+D | Send every visible album to Erome Suite |
| W | Have Erome Suite watch the album for new files (selected, or under the mouse) |
| H | Open or close History |

On album pages:

| Key | Does |
|-----|------|
| ← / → | Seek 5 seconds (Shift: 30 seconds) |
| [ / ] | Slower / faster, in steps of 0.25× |
| R | Back to normal speed |
| T | Show everything on this album for now, ignoring the filters |
| D | Send this album to Erome Suite |
| W | Have Erome Suite watch this album for new files |
| H | Open or close History |

The same list is in the ⚙ panel.

## Working with the app

The script talks to [Erome Suite](../README.md) through the clipboard. Turn on
**Watch clipboard** on the app's Download tab once, then:

| In the browser | In the app |
|----------------|------------|
| **D** on an album | The album is added to the queue |
| **Shift+D** on a listing page | Every album on the page is queued |
| **W** on an album | The album is added to [watched albums](guide.md#watched-albums): the app looks at it again on every watchlist check and downloads files the uploader adds later |
| Menu > **Send this login to Erome Suite** | The app takes over your browser's Erome login, for **My liked albums**. The app says whether it was enough |
| ⚙ > **Export settings** | The app's **Import favorites from userscript backup...** (Watchlist tab) adds every user you starred |

The menu items are in your userscript manager's menu (the Tampermonkey or
Violentmonkey icon) while you are on erome.com: **Watch this album in Erome
Suite** and **Send visible albums to Erome Suite** do the same as W and D.

Albums sent with D get a mark on their card, so you can see what you already
sent.

## Your data

Everything the script remembers (settings, favorites, blocked users, viewed
albums, history) stays in your browser, in the userscript manager's storage. Nothing is
sent anywhere.

The ⚙ panel's **Data Management** section has **Export settings** and
**Import settings** (a backup file, also how you move to another browser),
**Clear viewed** (older than 90 days, or all), **Clear blocked** and **Reset
all**. The backup includes your history; **Clear history** is at the bottom of
the History panel.

All of this is lost if you remove the userscript manager or the browser
profile, so the script reminds you to export a backup: once you have a fair
amount saved and the last backup is more than 30 days old (or there is none),
a message offers **Back up now**. Ignore it and it asks again a week later.
**Remind me to back up every ... days** in Data Management changes how often;
0 turns it off.

Something not working? Long-press the ⚙ button (or use the manager's menu >
**Copy debug report**) and paste the report into a problem report on GitHub.
It describes the page layout, not you, but read it before posting.

## Upgrading from 3.7.0 or older

Version 3.7.1 changed the script's name, so your manager installs it as a
separate script and your settings stay with the old one. To move them:

1. In the old script, click ⚙ > **Export settings**.
2. Install the new one from the link above.
3. In the new one, click ⚙ > **Import settings** and pick that file.
4. Remove the old script in your userscript manager.
