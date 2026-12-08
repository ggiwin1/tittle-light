# Tittle Light Kit

Everything you need to run your Tittle Light cube now that the official cloud app is dead.
Your computer and the cube must be on the same Wi-Fi.

## Start here: the desktop app

**Easiest:** download the app from the [Releases page](https://github.com/ggiwin1/tittle-light/releases/latest) (`TittleLight-Windows.zip`, or the Mac zip for Apple Silicon or Intel), or use the `apps/` folder if this kit has one:
- **Windows:** right-click `TittleLight-Windows.zip`, choose **Extract All**, open the `TittleLight`
  folder and double-click `TittleLight.exe`. Keep the files in that folder together. If Windows says
  "Windows protected your PC", click **More info**, then **Run anyway**.
- **Mac:** unzip the Mac zip. The first time, right-click `TittleLight.app` and
  choose **Open**. The app isn't signed, so a plain double-click gets blocked.

**Or run the Python file** in `desktop-app/` (always works, and gets updates first):
1. Install Python 3 from https://www.python.org/downloads/. On Windows, tick
   **"Add python.exe to PATH"** in the installer.
2. Double-click `desktop-app/tittle_desktop.py`, or open a terminal in that folder and run
   `python tittle_desktop.py`.
3. Optional: for the 🖼️ Picture tab, run `pip install pillow` once.

The app looks for the cube on its own. If it can't find it, type the cube's IP address
next to **IP:** and press **Sniff / Connect**. Your router's list of connected devices
shows the cube's IP.

### What's in the app

| Tab | What it does |
| --- | --- |
| 💡 Lamp | Any solid colour. The red **Off** button is at the top, next to the ☀ **brightness** slider, which works for everything the cube is showing. |
| ⭐ Stock Presets | **All 138 original presets**, built in: Mood, Soothe, Game, Expression, Festive, Food & Drinks, Weather, Others and Constellations. Click to preview, double-click to play. Also **🌦 Weather mode**. |
| 🧪 Experimental | New on-cube programs made by Claude and Chad the same way as the stock moods (Aurora, Campfire, Glowworms, Plasma Flow). Not part of the original set. |
| 🎨 Look-alikes | Fireplace, Wave, Rain, Snow, Sparkle, Fireworks, Vortex, plus Sunset, Constellation, Snow Globe and Confetti (names from the original Indiegogo campaign). These are **not** the real originals, only look-alikes (see "Original animations" below). |
| ✨ 3D Presets | New 3D effects (not originals): Tesseract, Fairies, Jellyfish, DNA, Matrix Rain, Acoustic Ripple, Aurora, Lava Lamp, Spiral Galaxy, Heartbeat, Warp Speed, Plasma, Bouncing Balls, Rainbow Spin. |
| ⏰ Schedule | Timers like the official app's: turn off, lamp colour, a preset or the clock, at set times (12-hour AM/PM or 24-hour) on chosen weekdays. They're saved on the cube and run on its own clock, so they work with the app closed. |
| 🖼️ Preset Generator | Turns a photo into a light mode directly, or has any AI (ChatGPT, Gemini, Claude…) design one from your idea in words, with or without a picture. |
| 📁 Files | Opens animations from the web editor (`.json`, `.bin`) and MagicaVoxel `.vox` files, and saves them as JSON. |
| ♻️ Originals | Tools for finding the original animations (see below). |
| 🕒 Clock | **The cube's own clock faces** (they keep time by themselves, with the computer off), or the app-drawn **live clock** in 12-hour or 24-hour time. The faces come from a cloud dump: see "Clock faces and music visualizers" below. |
| 🎵 Music | **Music visualizers** that run on the cube and listen with its own microphone, with a sensitivity slider. Same source as the clock faces. |
| ⚙️ Settings | **Wi-Fi setup** for a new or reset cube (join its `Tittle-AP` network first). **Cube orientation:** if animations look tipped over, turned, upside down or mirrored, fix it here once. Each change shows a test pattern (blue floor, green wall facing you, red edge on the left). |
| 🔍 Debug | Shows every message sent to and from the cube. If something doesn't work, press **📋 Copy log** and paste it to Chad, or **💾 Save log…** and send him the file. |

### The 3D preview

Every preset tab has a 3D preview of the cube: glowing LEDs in an acrylic box on its base, playing at the
real speed. Drag it to turn it, scroll to zoom, and double-click to make it spin slowly. Only the preview
on the tab you're looking at is drawn, so it stays smooth.

### Remembering what's playing

The app remembers what it sent. When it starts, it asks the cube what it's playing and shows the preset's
name (stock, experimental, saved or one you made), and the brightness slider and the tray's **On** carry
on with it.

### Clock faces and music visualizers

The official clock faces and music visualizers were downloads from the Tittle server, like the moods.
Run `cloud-tools/tittle_cloud_dump.py` (r17 or newer saves them too), then in the 🕒 Clock or 🎵 Music tab
press **📂 Import TittleDump folder…** and pick the `TittleDump-…` folder it made. The app keeps them for
next time and sends a face or visualizer to the cube when the cube asks for it.

### Smoothness and speed

The 🎨 and ✨ tabs have a **Smoothness** choice and a **Speed** slider. **Smooth** (the default) sends 60 to
100 frames per animation. If uploads feel slow or fail, pick **Light**. If the cube copes, try **Ultra**.
The Debug log shows how long each upload took.

## Original animations

**They're back:** all 138 original moods and emojis are built into the app (⭐ Stock Presets), taken
from the Tittle server, which still answered in December 2026. The tools below are only needed for
anything else the cube or an old phone may hold:

1. **The cube.** In ♻️ Originals, press **What is it playing now?**. If the cube is playing
   an old mood, this shows the mood's number, and **Play stored** brings it back. **Scan**
   searches a range of numbers (IDs 1 to 6000, versions 1 to 6 by default) for other moods the
   cube has saved. Each one it finds is added to ⭐ Saved presets. A full scan takes a while, so
   after *What is it playing now?* the range is narrowed to the numbers around the current mood.
2. **An old phone that had the Tittle app.** It kept a copy of everything it downloaded.
   - **Mac (Apple Silicon) with the iPhone app installed:** see [`MAC_GUIDE.md`](MAC_GUIDE.md). This is the
     best chance, because the Mac keeps the app's downloaded files, which backups leave out.
   - **iPhone:** see [`IPHONE_GUIDE.md`](IPHONE_GUIDE.md) for where to look in a backup yourself. This app never reads backups.
   - **Android:** the app's `tittle.db` needs a rooted phone or an adb backup.

   Once you've copied the app's folder out, open it with **📂 Open copied folder…** (or a single
   database with **📂 One database…**) to play the animations, then **💾 Save all…** to keep them as JSON.

## Other things in this kit

- `native/`: the source of the new on-cube presets, and how to make more (needs `pip install ziglang unicorn`).
- `cloud-tools/`: the cloud dump script, the emulator of the cube's programs and the script that bundles the stock presets.
- `image-tool/`: the picture tool on its own (`python tittle_image.py`, needs `pip install
  pillow`), plus `AI_PROMPT.md`, the text to paste into any AI to design a new light mode.
  The desktop app's 🖼️ Preset Generator tab does the same thing.
- `web-app/`: a browser version with a 3D voxel editor for drawing your own animations
  frame by frame. It needs Node.js 20 or newer:
  1. Open a terminal in `web-app/` and run `npm install` (only the first time).
  2. Run `npm run dev` and open http://localhost:3000.
  3. To use it from a phone on the same Wi-Fi, start it with `HOST=0.0.0.0 npm run dev`
     instead, then open `http://<this computer's IP>:3000` on the phone.
- `desktop-app/build_windows.bat` and `desktop-app/build_mac.sh`: these rebuild the
  double-click apps from the Python file. Run the `.bat` on Windows or `bash build_mac.sh`
  on a Mac. The result appears in `desktop-app/dist/`.

## Windows tips

- Closing the window hides the app to the **system tray** (by the clock). Right-click its icon to
  show it again, turn the cube **On** or **Off**, set the brightness, play any preset or saved preset, or **Quit**.

## Windows Defender

Apps made from Python files are sometimes flagged as a "Trojan" by mistake, because malware
authors use the same packaging tool. Since r7 the Windows app is a folder built in a way that avoids
most of these false alarms. The old single-file `.exe` from r6 is the one Defender flagged, so don't use it. If Defender still quarantines it:
- run the Python file instead (see above), which never triggers this, or
- restore it from **Windows Security → Protection history → Allow**, and report the false
  positive to Microsoft at https://www.microsoft.com/wdsi/filesubmission so it gets cleared for everyone.

## Good to know

- The window title shows the app version. This kit is **2026.12.07-r16**. See `CHANGELOG.md` for what changed in each version. If you see no ⏰ Schedule tab,
  you are running an older copy: delete it and use the one in this kit.
- Nothing here has been tested on a real cube yet, only on a simulator. If something
  misbehaves, the 🔍 Debug tab shows what the cube replied.
- Animations you play are uploaded into the cube and loop there on their own, so you can
  close the app afterwards.
- Psst: click the small credit in the bottom-right corner of the desktop app. 🍕
