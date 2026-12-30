# YARG-NX2

An **unofficial** port of [YARG](https://github.com/YARC-Official/YARG) (Yet Another Rhythm Game) **v0.15.0** to the
Nintendo Switch 2, as a homebrew program (NRO) and a folder for the SD card.

**Version 0.1 is a prerelease.** The game opens and songs can be played, but it does not hold 60 frames per second yet and
much of YARG has not been tried on the console. See [What works](#what-works) and [Not tested yet](#not-tested-yet).

- It is not made, supported or endorsed by the YARG team or by Nintendo. Do not report problems with it to the YARG team.
- **It contains no YARG files.** You bring your own copy of the official Windows build.
- It runs that Windows build: [Autorun](https://github.com/autorunhq/autorun) (Wine for the Switch) supplies Windows,
  [FEX](https://github.com/FEX-Emu/FEX) translates the PC code, and YARG draws with Vulkan.

## Contents

[Requirements](#requirements) · [Installing](#installing) · [Folder structure](#folder-structure) · [Songs](#songs) ·
[Buttons](#buttons) · [First start and settings](#first-start-and-settings) · [What works](#what-works) ·
[Not tested yet](#not-tested-yet) · [Known issues](#known-issues) ·
[Sending logs](#sending-logs) · [Building from source](#building-from-source) · [Credits and licences](#credits-and-licences)

## Requirements

- A Nintendo Switch 2 that runs homebrew through [kaiHEN](https://github.com/ouncebrew/kaihen). The port was developed on
  firmware 23.0.1; no other firmware has been tried. The original Switch is not supported.
- A game to open the homebrew menu over. Over an applet, such as the album, there is too little memory.
- About 2 GB free on the SD card for the port (0.8 GB) and YARG (0.5 GB), and room for your songs.
- `YARG_v0.15.0-Windows-x64.zip`, YARG's official Windows build.
- Songs of your own.

## Installing

1. Unpack `YARG-NX2-0.1.zip`. Copy its `switch` folder to the **root** of the SD card and let it merge with the one there.
2. Download `YARG_v0.15.0-Windows-x64.zip` from
   [YARG's v0.15.0 release page](https://github.com/YARC-Official/YARG/releases/tag/v0.15.0). Use this version and the
   **Windows** build: the Linux and macOS builds do not work.
   (SHA-256 of the file the port was made with:
   `a2eac765a190e34a8acbda5b1351844704b427349d6d36b8cf1096f575055e41`)
3. Unpack that zip **into** `switch/yarg-nx2/drive_c/YARG/` on the SD card. `YARG.exe` must end up exactly here, with no
   folder in between:

   ```
   sdmc:/switch/yarg-nx2/drive_c/YARG/YARG.exe
   ```

   Keep the two files that are already there, `YARG.args.txt` and `YARG.wine-nx.txt`.
4. Put your songs into `switch/yarg-nx2/drive_c/YARG-Songs/Setlists/`. See [Songs](#songs).
5. Start kaiHEN, start any game, open the homebrew menu over it, and start `switch/yarg-nx2/wine-nx-runtime.nro`
   (shown as **YARG**, version 0.1, by fernandocrl).
6. The first start tests something in the console and **may close by itself. Start it again.**

If a launcher named Autorun opens instead of YARG, `YARG.exe` is not where step 3 says.

## Folder structure

`(you)` marks what you add. `(made)` marks what the port or YARG makes when it runs. The rest is in the zip.

```
SD card
└── switch/
    └── yarg-nx2/
        ├── wine-nx-runtime.nro         the program to start
        ├── config/
        │   ├── settings.json           settings of the port itself
        │   ├── yarg-*.txt              (made) notes that a one-time change to YARG's settings was done
        │   └── yarg-no-boost.txt       (you, optional) an empty file: never use the faster processor mode
        ├── drive_c/                    the "C:" drive that YARG sees
        │   ├── YARG/                   YARG goes here
        │   │   ├── put YARG here.txt   a reminder
        │   │   ├── YARG.args.txt       how YARG is started: Vulkan, 1280x720, where the songs are
        │   │   ├── YARG.wine-nx.txt    options and buttons
        │   │   ├── YARG.exe            (you) from the official Windows zip, with everything beside it:
        │   │   ├── UnityPlayer.dll     (you)
        │   │   ├── YARG_Data/          (you)
        │   │   ├── MonoBleedingEdge/   (you)
        │   │   ├── D3D12/              (you)
        │   │   └── Player.log          (made) YARG's own log
        │   ├── YARG-Songs/
        │   │   ├── Setlists/           (you) your songs
        │   │   └── Venues/             (you, optional) YARG venues; may stay empty
        │   ├── users/steamuser/AppData/LocalLow/YARC/YARG/release/
        │   │   ├── settings.json       (made) YARG's settings
        │   │   ├── profiles/           (made) players
        │   │   └── scores/             (made) scores
        │   ├── windows/                Wine's Windows files, the CPU translator, fonts
        │   │   ├── system32/           the 64-bit files, which YARG uses
        │   │   └── syswow64/           three 32-bit files that the port looks for when it starts
        │   └── dxvk64/, vkd3d64/       Direct3D for Windows programs, part of Autorun; YARG here uses Vulkan
        ├── horizon-dlls/               Autorun's list of the Windows files
        ├── share/wine/                 fonts and language tables for Wine
        ├── licenses/                   licences of everything in the zip
        ├── registry/                   (made) the Windows registry
        └── logs/                       (made) logs, see "Sending logs"
```

The program's file is still called `wine-nx-runtime.nro`, its name in Autorun. Do not rename it or the `yarg-nx2` folder: the
program looks for its files under these names.

## Songs

Put songs here, each one in its own folder. Folders inside folders are fine:

```
switch/yarg-nx2/drive_c/YARG-Songs/Setlists/
├── Artist - Song/
│   ├── song.ini
│   ├── notes.mid        or notes.chart
│   ├── song.ogg         and guitar.ogg, bass.ogg, vocals.ogg, drums.ogg ... if the song has them
│   └── album.png        optional
├── A setlist/
│   └── Another song/ ...
└── Packed song.sng
```

This is what YARG 0.15.0 itself reads, according to its source code. **On the console, only scanning and playing the author's
own songs is confirmed; not each format was tried.**

| Kind | What it looks like |
|---|---|
| Song folder (Clone Hero style) | `song.ini` with `notes.mid`, `notes.midi` or `notes.chart`, and at least one audio file |
| Audio in a song folder | `.opus`, `.ogg`, `.mp3`, `.wav`, `.aiff`, named `song`, `guitar`, `bass`, `rhythm`, `keys`, `vocals`, `drums`, `crowd`, ... |
| Packed song | `.sng`, `.yargsong` |
| Rock Band songs | CON files, and unpacked ones with `songs.dta` |

YARG scans the folder when it starts. After adding songs while it runs, scan again in YARG. A song needs a vocals
chart to be sung. The project does not supply songs.

## Buttons

The controller works as a keyboard, so the player's device in YARG must be **Keyboard**. These are the settings in
`YARG.wine-nx.txt`:

| Button | In a song | In menus |
|---|---|---|
| **ZL** | Green | Green / confirm |
| **L** | Red | Red / back |
| **R** | Yellow | Yellow |
| **ZR** | Blue | Blue |
| **B** | Orange | Orange |
| **A** | Green, same as ZL | Green / confirm |
| **−** | Star power | Select |
| **X** | Star power, same as − | Select |
| **+** | Start / pause | Start |
| **Right stick**, any direction | Whammy | |
| **Y** | Whammy | |
| **Left stick**, **D-pad** | Strum (not needed, see below) | Move |

- **There is no need to strum.** The port gives each five-fret guitar player YARG's own modifier **All Taps**, once. A new
  player gets it the next time YARG starts. You can switch it under Modifiers when you choose the difficulty. Leave the left
  stick and the D-pad alone during a song: they still strum.
- **Pointer:** touch the screen to point and click. The arrow is only visible for a moment after a touch.
- **Pointer without the touchscreen:** hold the **left stick** pressed in for about a second (0.7 s). The right stick then moves
  the pointer and pressing it clicks. Hold the left stick again to go back to whammy.
- **Typing:** the console's own keyboard opens when you select a text box, such as the song search. What you type replaces what
  was in the box; cancel leaves it as it was. **− and the left stick pressed in** together open a simple on-screen keyboard anywhere.
- **Closing YARG:** hold **+** and **−** together for one second.

To change a button, edit the `key.` lines in `YARG.wine-nx.txt`. The values are Windows virtual-key codes.

| Key YARG sees | 1 | 2 | 3 | 4 | 5 | Backspace | Enter | ; | Arrows |
|---|---|---|---|---|---|---|---|---|---|
| Code | `0x31` | `0x32` | `0x33` | `0x34` | `0x35` | `0x08` | `0x0d` | `0xba` | `0x25` to `0x28` |
| Use | Green | Red | Yellow | Blue | Orange | Star power | Start | Whammy | Move, strum |

## First start and settings

**Making a player:** open **Profiles** in YARG, make a player and give it the **Keyboard**.

**Singing:** the player's Game Mode must be **Vocals**. Give that player the **Microphone**, and the Keyboard too so that the
buttons work. Take the microphone away from a player who plays guitar: listening to it costs speed.

The port changes some of YARG's settings, **once each**. YARG has to have made its settings file first, so on a new install this
happens at the start after the first one that got that far. Whatever you change later in YARG stays.

| Setting in YARG | Changed to | Why |
|---|---|---|
| Normalize Audio | Off | It reads every song a second time while it plays |
| Low Quality Mode | On | Speed |
| Venue FPS Cap | 30 (from 60) | Speed; the notes are not affected |
| Disable Bloom, Disable Film Grain | On | Speed |
| Vocal Monitoring Volume | 0 | You would hear your own voice late |
| Use Whammy SFX | Off | It costs sound processing all the time. Whammy still counts for score, it is just not heard |

For more speed you can also try YARG's "Disable Per-Song Backgrounds" and "Disable Default Background".

## What works

The author tested this 0.1 release on their own Switch 2 and it worked. Confirmed there or during development:

- the game opens;
- scanning songs;
- playing a guitar song to the end, with the score saved;
- the button mapping above;
- the console's keyboard for the song search;
- the microphone: it is picked up and recognised.

Speed: about **35 to 40 frames per second** with guitar and vocals together, measured during development.

## Not tested yet

Nobody has confirmed any of these. They may work or not:

- drums, keys, pro instruments and any player other than five-fret guitar and vocals;
- several players at once, apart from guitar with vocals;
- online features of any kind;
- USB or Bluetooth instruments (guitars, drum kits), USB microphones and headsets;
- docked play in detail: picture size, the pointer without the touchscreen, microphone;
- each of the song formats, custom venues, song videos, replays, practice mode;
- long sessions, sleep mode in the middle of a song;
- very large song libraries;
- firmware other than 23.0.1, and versions of YARG other than 0.15.0;
- the original Switch: this program is not built for it.

## Known issues

- **Frames drop**, most of all with guitar and vocals together, and **when a song starts**.
- **The very first start may close by itself.** Start it again; it remembers the result.
- **Do not use the launcher's "Check for update" or "Quick setup".** They belong to Autorun: the update replaces this port's own
  files with ones that look for another folder and do not run on Switch 2, and the setup is for the original Switch.
- YARG's window for choosing a song folder has not been tested. Use `YARG-Songs/Setlists`.
- The left stick and D-pad strum during songs, which can break a streak.

## Sending logs

Copy these from the card right after the problem, before starting the program again, since each start writes them anew:

| File | What it says |
|---|---|
| `switch/yarg-nx2/logs/autorun_runtime.log` | **the most important one:** what the port did, and picture times |
| `switch/yarg-nx2/logs/YARG-37.map` | which code was translated; needed for crashes and slow spots |
| `switch/yarg-nx2/drive_c/YARG/Player.log` | YARG's own log |

Say also: the firmware, handheld or docked, the song and its format, which instruments, and what you did just before. Logs can
contain song names, player names and folder names; look through them before you post them in public.

## Building from source

The source is in the project's repository and in `YARG-NX2-0.1-source.zip`. It holds the port's own work only; the projects it changes are downloaded at the exact
revisions below, and `port/apply.py` and `port/fex/apply.py` make the changes. Both stop without writing if the text they expect is
not there.

You need x86-64 Linux or WSL (Debian 13 was used) with git, curl, python3, cmake, ninja, gcc, make and `dkp-pacman`, and
the Switch 2 devkit in `/opt/devkitpro` from [ounce-devkit](https://github.com/ouncebrew/ounce-devkit):
`sudo dkp-pacman -S devkitA64 switch-sdl2 libounce ouncevk libkaihen`. Then:

```
bash port/build-all.sh ~/yarg-nx2 ~/yarg-nx2-out
```

It downloads the sources, builds the program and the CPU translator, and writes the two zips, `README.md` and `SHA256SUMS.txt`. The
work folder needs about 4 GB. Nothing is installed in the system.

| Project | Revision | Use |
|---|---|---|
| [autorunhq/autorun](https://github.com/autorunhq/autorun) | `19945cb65bf28a13173b7db3564eafbe00f47c9d` | Wine and the program; changed by `port/apply.py` |
| [FEX-Emu/FEX](https://github.com/FEX-Emu/FEX) | `89de358992ff7d14a789010f320d067866d9697d` (FEX-2612.1) | CPU translator; Autorun's `horizon.patch`, then `port/fex/apply.py` |
| [autorunhq/autorun-horizon-dlls](https://github.com/autorunhq/autorun-horizon-dlls) | `67e2303dee9191b7ce4e2d1ccb47957d15c8a98b` | Windows files, unchanged. Built from Autorun at `97422507a2bc8100c6ba32a13828109a340e9131` |
| [ouncebrew/kaihen](https://github.com/ouncebrew/kaihen) | `94ad64a5ee27e68bcd3e2f5610e97c1947a8873f` | headers of libkaihen |
| [ptitSeb/box64](https://github.com/ptitSeb/box64) | `76a690cf67ccdfd45900751873d972954001b12c` | part of Autorun's program |
| [FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg) | `3a0867c2bfda4a4d4309ca1a8cbdc6175e67f587` | part of Autorun's program |
| [mstorsjo/llvm-mingw](https://github.com/mstorsjo/llvm-mingw/releases/tag/20260505) | `20260505` | compiler for the translator |
| devkit packages | devkitA64 r30-1, libounce 20261127-1, ouncevk 20261123.1-1, libkaihen 20261201.1-1 | compiler and console libraries |

What is in `port/`:

| Path | What it is |
|---|---|
| `apply.py`, `src/` | the changes to Autorun, and the new files for it |
| `fex/apply.py` | the changes to FEX |
| `build-all.sh`, `fetch-*.sh`, `rebuild.sh`, `rebuild-fex.sh`, `build*.sh`, `cmake/` | building |
| `package.py`, `card/`, `licenses/` | the release files |
| `tests/` | tests that run on the PC; `tests/check_release.py` checks the finished zips |
| `crash-reader/`, `trace-helper/`, `read-*.py` | tools for finding faults. They are not in the release |

## Credits and licences

This port is by **fernandocrl**. It stands on the work of others:

- [YARG](https://github.com/YARC-Official/YARG) by the YARC team and contributors: LGPL-3.0-or-later. **Not included.**
- [Autorun](https://github.com/autorunhq/autorun), and [Wine](https://www.winehq.org) by the Wine project authors: LGPL-2.1-or-later.
- [FEX](https://github.com/FEX-Emu/FEX): MIT. [Box64](https://github.com/ptitSeb/box64): MIT.
- [kaiHEN](https://github.com/ouncebrew/kaihen)'s libkaihen, and [libounce](https://github.com/ouncebrew/libounce), from libnx: ISC.
- [OunceVK](https://github.com/ouncebrew/ouncevk), from [Mesa](https://mesa3d.org) (NVK, Zink): mostly MIT.
- [FFmpeg](https://ffmpeg.org), configured without its GPL parts: LGPL-2.1-or-later.
- [DXVK](https://github.com/doitsujin/dxvk): zlib. [VKD3D-Proton](https://github.com/HansKristian-Work/vkd3d-proton): LGPL-2.1.
- [devkitPro](https://devkitpro.org), SDL2, FreeType, HarfBuzz, curl, Mbed TLS, libpng, libjpeg-turbo, zlib, bzip2, Zstandard, Expat.

The port's own changes and files are under the **GNU Lesser General Public License, version 2.1 or later**, as Wine and Autorun are;
the text is in `LICENSE`, beside this file in the source. The licences of everything in the release are in `switch/yarg-nx2/licenses/`. The source of
the changed parts is `YARG-NX2-0.1-source.zip`, and that of the unchanged parts is at the revisions above.

Nintendo Switch is a trademark of Nintendo. This project is not affiliated with Nintendo and contains no Nintendo files, keys or
firmware. It comes with no warranty; use it at your own risk.
