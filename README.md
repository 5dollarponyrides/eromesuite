# Erome Suite

Downloader, library manager and renamer for Erome albums, in one window.

Free to use. If it saves you time, [donations are welcome](#buy-me-some-lotion)
(Bitcoin, Ethereum or Monero).

For adults only (18+). This project is not affiliated with or endorsed by
Erome. It is meant for keeping personal copies: what you download belongs to
the people who posted it, so do not repost or redistribute it.

## Running it

Download the file for your system from the Releases page. Nothing else needs
to be installed.

**Windows** (`EromeSuite-…-windows-x64.zip`): unzip it anywhere and run
`EromeSuite.exe` inside the folder. The app is not code-signed, so the first
time Windows may say "Windows protected your PC": click **More info**, then
**Run anyway**. Some antivirus programs flag unsigned apps built this way; that
is a false alarm, but only trust a copy you downloaded from this page.

**Mac** (`EromeSuite-…-macos-arm64.zip` for Apple silicon, `…-macos-x64.zip`
for Intel Macs): unzip it and drag `EromeSuite.app` to Applications. The app is not notarized, so the first time
macOS will refuse to open it. Open **System Settings > Privacy & Security**,
scroll down and click **Open Anyway**.

**Linux** (`EromeSuite-…-linux-x64.AppImage`): make it executable
(`chmod +x EromeSuite-*.AppImage`, or tick "Allow executing" in its
properties) and run it. If it complains about FUSE, either install `libfuse2`
or run it with `--appimage-extract-and-run`. The `.tar.gz` is the same app as a
plain folder: unpack it and run `erome-suite/erome-suite`.

### Checking your download

Every file on the Releases page is built by this repository's own GitHub
workflow, never on someone's PC. Two ways to check yours is untouched:

- **Checksum:** each release has a `SHA256SUMS.txt`. Compare your file's line
  with what your system prints (upper or lower case does not matter):
  - Windows (PowerShell): `Get-FileHash EromeSuite-*.zip`
  - Mac: `shasum -a 256 EromeSuite-*.zip`
  - Linux: `sha256sum EromeSuite-*`
- **Build record:** GitHub keeps a signed record of which workflow run and
  commit built each file. With the [GitHub CLI](https://cli.github.com/)
  installed, run this in the folder with the download:

  ```
  gh attestation verify EromeSuite-<file> --repo 5dollarponyrides/eromesuite
  ```

  It prints "Verification succeeded!" only for a file this repository built.
  The same records are listed under
  [Attestations](https://github.com/5dollarponyrides/eromesuite/attestations).

The first launch asks where downloads should go and whether you want to log
in. Logging in is optional: albums and profiles download without an account,
only **My liked albums** needs one.

To log in, the app opens a separate browser window, which needs Edge, Chrome,
Brave or Chromium installed. Without one of those, log in to Erome in a normal
Firefox window and pick `firefox` under Settings > Login.

## What it does

- **Download:** paste album links, profile links or usernames; resumes broken
  downloads; slows down by itself when Erome asks it to.
- **Library:** every album you have, as a list or as covers, with search,
  missing-file repair and a duplicate finder. Covers come from a picture in the
  album, else a frame from the first video if
  [ffmpeg](https://ffmpeg.org/download.html) is installed, else the preview
  Erome shows for the album (remembered for albums downloaded with 5.5.0 or
  later).
- **Watchlist:** profiles to keep an eye on. The app can check them every few
  hours while it is open, including from the system tray, and download what is
  new.
- **Watched albums:** single albums whose uploader may add files later. Pick
  them in the Library (**Watch**), paste their link on the Watchlist tab, or
  press **W** on the album in your browser with the userscript. They
  are looked at again on every watchlist check and the scheduled run, and only
  the new files download. The list shows each album's uploader and ID, so two
  albums with the same title are easy to tell apart.
- **Rename:** gives videos the album's title, and can undo it.
- **Filters:** videos only or pictures only, shortest and longest video,
  skip albums containing certain words, or only take albums with certain words.
- **Notifications:** a desktop notification when downloads finish or the
  watchlist finds something, and optionally the same message on your phone or in
  a chat: ntfy, Discord, Telegram, email, Pushover and the
  [other services Apprise supports](https://github.com/caronc/apprise/wiki).
- **Runs on a schedule:** once a day with no window, using Task Scheduler on
  Windows, launchd on macOS, and a systemd timer or cron on Linux.
- **Proxy:** for places where Erome is blocked.

## Where things are kept

Downloads go to the **Library** folder you choose at the top of the window.
That folder also holds the library's own records (the archive, each album's
`info.json`, the rename log), so it can be moved or backed up on its own.

Settings, the queue, the watchlist and the login window's browser profile are
kept per user:

| System  | Folder |
|---------|--------|
| Windows | `%APPDATA%\erome-suite` (browser profile: `%LOCALAPPDATA%\erome-suite`) |
| Mac     | `~/Library/Application Support/erome-suite` |
| Linux   | `~/.config/erome-suite` (browser profile: `~/.local/share/erome-suite`) |

To keep everything beside the app instead (for example on a USB stick), put an
empty file named `erome_suite.portable` next to the app.

The cover thumbnails are cached in a `thumbnails` folder next to the browser
profile. Deleting it is safe: they are made again when needed.

**Settings > Move or reset your settings** exports your settings, watchlist and
queue to one file for another PC, imports such a file, or puts every setting
back to its default.

## Keep your settings file private

`erome_grabber_config.json` in the folder above contains your Erome login
session. Anyone who has that file is logged in as you. Never send it to anyone
and never attach it to a problem report. The same goes for the
`erome_login_profile` folder.

A settings export (Settings > Export...) carries your settings,
watchlist, watched albums and queue to another PC. It never contains your
Erome login. It does contain your
notification addresses and proxy, which can hold passwords of their own, so
keep exports to yourself too.

## Updates

Once a day the app asks GitHub which version is the newest and shows a bar at
the top when there is one. Nothing about you or your library is sent, and
nothing is downloaded or installed by itself: **Get it** opens the Releases
page. Turn it off under Settings > Updates and help.

## Reporting a problem

Open **Settings > Copy diagnostics**. It shows the text to send (version,
system, recent errors, recent activity) before anything is copied. Your login,
password, notification address, queue and watchlist are never in it and your
account name is masked, but the recent activity can contain album titles and
file names, so read it before posting it anywhere public.

Unexpected errors are also saved to `crash.log` in the settings folder.

## Removing it

If you used **Run on a schedule**, click **Remove schedule** on the Tools tab
first. Then delete the app, and the settings folders in the table above.
**Settings > Login > Forget** removes the saved session, the remembered
password and the login browser profile without removing anything else. Your
Library folder is never touched: delete it yourself if you want it gone.

## Browser userscript

`userscript/erome-enhancement-suite.user.js` adds infinite scroll, filters,
blacklists, favourites, keyboard navigation and better video controls to
erome.com in your browser. It works on its own, and also feeds the app:

- **D** on an album (or on a hovered or selected card in a list) copies it for
  Erome Suite; **Shift+D** copies every visible album. With **Watch clipboard**
  on in the app, they are queued straight away.
- **W** does the same for watching: the app adds that album to its watched
  albums, so files the uploader adds later get downloaded (needs **Watch
  clipboard** on, and userscript 3.8.0 or later).
- **Send this login to Erome Suite** (in the userscript manager's menu) hands
  your browser's login to the app.
- Its **Export settings** backup can be imported in the app's Watchlist tab to
  add every user you starred.

To install it, add a userscript manager such as
[Tampermonkey](https://www.tampermonkey.net/) or
[Violentmonkey](https://violentmonkey.github.io/), then open
[the script](https://raw.githubusercontent.com/5dollarponyrides/eromesuite/main/userscript/erome-enhancement-suite.user.js)
and click Install. It updates itself from this repository.

Upgrading from version 3.7.0 or older: 3.7.1 installs as a separate script,
so first click **Export settings** in the old one's settings panel,
install this one, click **Import settings** and pick that file, then remove
the old script.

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

## Running from source

Python 3.9 or newer:

    python -m pip install -r requirements.txt
    python erome_suite.pyw

For the update notice when running from source, set `UPDATE_REPO` near the top
of `erome_suite.pyw` to the repository the releases are in, for example
`"yourname/erome-suite"`.

## Building

    python -m pip install -r requirements-build.txt
    python build.py

builds and self-tests the app for the system you run it on. To build all three
at once, push this folder to a GitHub repository and either run the **Build**
workflow from the Actions tab, or push a tag such as `v5.5.0` to also publish
a release.

To run the tests (about 700 checks; on Linux they need `xvfb` for the window
tests):

    python tests/run_all.py

They also run on GitHub on every push (the **Tests** workflow).

`requirements-build.txt` pins the exact versions the apps are built with, so a
new release of one of those packages cannot change or break a build until you
raise the number on purpose.

The update notice needs two things. The build has to know its repository:
GitHub Actions supplies that automatically, and for a build on your own PC you
set `EROME_SUITE_REPO=yourname/erome-suite` first. And the repository has to
be public: GitHub does not show the releases of a private repository to an app
that is not logged in, so there the notice simply never appears.
