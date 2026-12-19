# Erome Suite

Downloader, library manager and renamer for Erome albums, in one window. Free,
for Windows, Mac and Linux.

![The Library tab in Covers view](docs/images/library-covers.png)

For adults only (18+). This project is not affiliated with or endorsed by
Erome. It is meant for keeping personal copies: what you download belongs to
the people who posted it, so do not repost or redistribute it.

## Download

Get the file for your system from the
[Releases page](https://github.com/5dollarponyrides/eromesuite/releases/latest).
Nothing else needs to be installed.

| System | File |
|--------|------|
| Windows | `EromeSuite-…-windows-x64.zip`: unzip it, run `EromeSuite.exe` |
| Mac (Apple silicon) | `EromeSuite-…-macos-arm64.zip`: unzip, drag `EromeSuite.app` to Applications |
| Mac (Intel) | `EromeSuite-…-macos-x64.zip`: the same |
| Linux | `EromeSuite-…-linux-x64.AppImage`: make it executable, run it |

The app is not code-signed, so Windows and macOS warn the first time you open
it. [Installing](docs/install.md) shows how to get past that, and how to check
that your download really came from this repository.

Rather not run a downloaded program? Every release also has **Source code
(zip)**, the app's own code, which runs with Python:
[Running from source](docs/install.md#running-from-source) walks through it.

## First run

1. Choose where downloads go. This folder is your **Library**: each album gets
   its own folder inside it.
2. Log in to Erome, or skip it. A login is only needed for **My liked albums**;
   albums and profiles download without one.
3. Paste album links, profile links or usernames on the **Download** tab and
   press **Start**.

## What it does

- **[Download](docs/guide.md#download)** albums, whole profiles or your liked
  list. Broken downloads resume, and the app slows down by itself when Erome
  asks it to.
- **[Library](docs/guide.md#library)**: everything you have, as a list, as
  covers or by uploader, with search, missing-file repair and re-checks for
  new files. Rest the mouse on a cover to flip through the album.
- **[Watchlist](docs/guide.md#watchlist)**: profiles to keep up with, and
  **watched albums** whose uploader may add more files later. Checked every few
  hours while the app is open, or once a day by a schedule.
- **[Rename](docs/guide.md#rename)** videos to the album's title, with Undo.
- **[Tools](docs/guide.md#tools)**: a health check, deleted-album check,
  recovery of lost files and a duplicate finder.
- **[Settings](docs/guide.md#settings)**: videos or pictures only, length and
  keyword filters, folder layout, a daily run with no window, notifications to
  your desktop or phone, a proxy, and moving your settings to another PC.

The full walkthrough, one tab at a time, is in the **[guide](docs/guide.md)**.

## Browser userscript

The **Erome Enhancement Suite** userscript adds infinite scroll, filters,
blacklists, favorites, keyboard navigation and better video controls to
erome.com, plus a history of the albums, profiles and searches you open. It
marks albums from people you follow on Erome, and reminds you to back up its
data. It works with the
app too: press **D** on an album to queue it here, or **W** to have the app
watch it for new files.

[Install the userscript](https://raw.githubusercontent.com/5dollarponyrides/eromesuite/main/userscript/erome-enhancement-suite.user.js)
(needs [Tampermonkey](https://www.tampermonkey.net/) or
[Violentmonkey](https://violentmonkey.github.io/)). Everything it does, and
every shortcut, is on the **[userscript page](docs/userscript.md)**.

## Buy me some lotion

Erome Suite is free. If it saves you time, donations are welcome. In the app,
click **Buy me some lotion** at the bottom of the window to scan a QR code with
your phone's wallet or open a wallet app on your computer. Send each coin only
to its own address:

| Coin | Address |
|------|---------|
| Bitcoin (BTC) | `bc1qqw4y5z0xrvanze8d8qjdamwz3gwj9wvppjyteq` |
| Ethereum (ETH) | `0xC2d7Ebfb3E99a0877B3E5B68eDaE96e23e49B954` |
| Monero (XMR) | `42XTo8RPjYPDytkEHd6XPvXYmxgda4eKchuU2NnkUnVGQKaBbjKbFMSVwHrkCaEN889ryXFbPhK6PeiQaRryVcLaEAYSjcx` |

## More

- [Guide](docs/guide.md): every tab, scheduling and notifications
- [Userscript](docs/userscript.md): install, features, shortcuts
- [Installing](docs/install.md): per system, checking your download, where
  things are kept, privacy, updates, reporting a problem, removing it, running
  from source and building
