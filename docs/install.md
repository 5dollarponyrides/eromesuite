# Installing Erome Suite

- [Windows](#windows), [Mac](#mac), [Linux](#linux)
- [Checking your download](#checking-your-download)
- [Logging in](#logging-in)
- [Where things are kept](#where-things-are-kept)
- [Keep your settings file private](#keep-your-settings-file-private)
- [Updates](#updates)
- [Reporting a problem](#reporting-a-problem)
- [Removing it](#removing-it)
- [Running from source](#running-from-source)
- [Building](#building)

Every download is on the
[Releases page](https://github.com/5dollarponyrides/eromesuite/releases/latest).
Nothing else needs to be installed.

## Windows

`EromeSuite-…-windows-x64.zip`: unzip it anywhere and run `EromeSuite.exe`
inside the folder.

The app is not code-signed, so the first time Windows may say "Windows
protected your PC": click **More info**, then **Run anyway**. Some antivirus
programs flag unsigned apps built this way. That is a false alarm, but only
trust a copy you downloaded from the Releases page, and
[check it](#checking-your-download) if you want to be sure.
If you would rather not run it at all, you can
[run the app from its source code](#running-from-source) instead.

## Mac

`EromeSuite-…-macos-arm64.zip` for Apple silicon (M1 and later),
`EromeSuite-…-macos-x64.zip` for Intel Macs. Unzip it and drag
`EromeSuite.app` to Applications.

The app is not notarized, so the first time macOS refuses to open it. Open
**System Settings > Privacy & Security**, scroll down and click **Open
Anyway**.

## Linux

`EromeSuite-…-linux-x64.AppImage`: make it executable
(`chmod +x EromeSuite-*.AppImage`, or tick "Allow executing" in its properties)
and run it. If it complains about FUSE, install `libfuse2` or run it with
`--appimage-extract-and-run`.

The `.tar.gz` is the same app as a plain folder: unpack it and run
`erome-suite/erome-suite`.

## Checking your download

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

## Logging in

A login is optional: albums and profiles download without an account. Only
**My liked albums** needs one.

To log in, the app opens a separate browser window with its own profile, which
needs Edge, Chrome, Brave or Chromium installed. You log in there yourself and
the window closes once the app sees you are in. Your normal browsing is never
touched. Without one of those browsers, log in to Erome in a normal Firefox
window and pick `firefox` under Settings > Login, or use the
[userscript](userscript.md)'s **Send this login to Erome Suite**.

## Where things are kept

Downloads go to the **Library** folder you choose at the top of the window.
That folder also holds the library's own records (the list of downloaded files,
each album's `info.json`, the rename log), so it can be moved or backed up on
its own.

Settings, the queue, the watchlist, watched albums and the login window's
browser profile are kept per user:

| System  | Folder |
|---------|--------|
| Windows | `%APPDATA%\erome-suite` (browser profile: `%LOCALAPPDATA%\erome-suite`) |
| Mac     | `~/Library/Application Support/erome-suite` |
| Linux   | `~/.config/erome-suite` (browser profile: `~/.local/share/erome-suite`) |

Versions up to 5.5.0 used a folder named `Erome Suite` on Windows and Mac. The
app moves it to the new name by itself the first time it starts.

To keep everything beside the app instead (for example on a USB stick), put an
empty file named `erome_suite.portable` next to the app.

The cover pictures are cached in a `thumbnails` folder next to the browser
profile. Its `covers` folder keeps a copy of Erome's cover for albums with no
picture of their own, so their tiles keep a picture if Erome deletes the album.
Everything else in `thumbnails` is safe to delete: it is made again when
needed.

## Keep your settings file private

`erome_grabber_config.json` in the settings folder contains your Erome login
session. Anyone who has that file is logged in as you. Never send it to anyone
and never attach it to a problem report. The same goes for the
`erome_login_profile` folder.

A settings export (Settings > App > Export...) carries your settings, watchlist,
watched albums and queue to another PC. It never contains your Erome login. It
does contain your notification addresses and proxy, which can hold passwords of
their own, so keep exports to yourself too.

## Updates

Once a day the app asks GitHub which version is the newest and shows a bar at
the top when there is one. Nothing about you or your library is sent, and
nothing is downloaded or installed by itself: **Get it** opens the Releases
page. Turn it off under Settings > App.

The userscript updates itself through your userscript manager.

## Reporting a problem

Open **Settings > App > Copy diagnostics...**. It shows the text to send (version,
system, recent errors, recent activity) before anything is copied. Your login,
password, notification address, queue and watchlist are never in it and your
account name is masked, but the recent activity can contain album titles and
file names, so read it before posting it anywhere public.

Unexpected errors are also saved to `crash.log` in the settings folder.

Report problems on the
[Issues page](https://github.com/5dollarponyrides/eromesuite/issues).

## Removing it

If you set a daily run, click **Remove** under Settings > Background
first. Then delete the app, and the settings folders in the table above.
**Settings > Login > Forget** removes the saved login and the login browser
profile without removing anything else. Your Library folder is never touched:
delete it yourself if you want it gone.

## Running from source

If you would rather not run a downloaded program, run the app's own code
instead. It is the same app with the same features, and it is the code you
can read on this page. Python itself is signed, so Windows and macOS do not
warn about it, and antivirus programs rarely object to it.

Your settings, library, watchlist and daily run are shared with the packaged
app, so you can switch between the two at any time.

### Windows

1. Install Python 3.12 or newer from
   [python.org](https://www.python.org/downloads/windows/). On the first
   screen of the installer, tick **Add python.exe to PATH**.
2. On the [Releases page](https://github.com/5dollarponyrides/eromesuite/releases/latest),
   scroll to the bottom of the files and download **Source code (zip)**.
   Unzip it wherever you want the app to live, for example `D:\Apps\erome-suite`.
3. Open that folder in File Explorer, click the address bar, type `cmd` and
   press Enter. In the black window that opens, run:

       py -m pip install -r requirements.txt

4. Double-click `erome_suite.pyw` to start the app. For a shortcut, right-click
   it and pick **Show more options > Create shortcut**.

### Mac

1. Install Python 3.12 or newer from
   [python.org](https://www.python.org/downloads/macos/). (Python from Homebrew
   also works, with `brew install python-tk` as well.)
2. Download **Source code (zip)** from the bottom of the
   [Releases page](https://github.com/5dollarponyrides/eromesuite/releases/latest)
   and unzip it.
3. Open Terminal, type `cd ` (with a space), drag the unzipped folder onto the
   Terminal window, press Enter, then run:

       python3 -m pip install -r requirements.txt
       python3 erome_suite.pyw

### Linux

Install Python with Tk (`sudo apt install python3-tk python3-venv` on
Debian and Ubuntu), then in the unzipped folder:

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python erome_suite.pyw

### Updating a copy you run from source

The app tells you when there is a new version, just like the packaged one.
Download the new **Source code (zip)**, replace the old folder with it, and
run the `pip install` line again, because a new version can need new
packages. Nothing else changes.

## Building

    python -m pip install -r requirements-build.txt
    python build.py

builds and self-tests the app for the system you run it on. On GitHub, the
**Build** workflow (Actions tab) builds all four (Windows, Mac Apple silicon,
Mac Intel, Linux), and pushing a tag such as `v5.5.0` also publishes a release
with checksums and build records.

To run the tests (on Linux they need `xvfb` for the window tests):

    python tests/run_all.py

They also run on GitHub on every push (the **Tests** workflow).
`requirements-build.txt` pins the exact versions the apps are built with, so a
new release of one of those packages cannot change a build until the number is
raised on purpose.

The update notice in a build you make yourself needs to know its repository:
GitHub Actions supplies it, and for a build on your own PC set
`EROME_SUITE_REPO=owner/repository` first.
