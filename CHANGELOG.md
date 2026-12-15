# Changelog

The version is shown in the desktop app's window title. Newest first.

## 2026.12.15-r19

- **Previews run at the cube's speed.** The preview now times each step the way the cube does (10 ms per timer
  step plus about 10 ms to show a frame), so Fairies, Aurora, the clock faces and the rest play at the same pace
  as on the cube instead of too slow or too fast. Every preview was made again with the new timing.
- **🧮 Formula presets play smoothly on the cube.** The formula player was rewritten: work that's the same for
  every LED is done once a frame, repeated parts of a formula are worked out once, and time in a formula is now
  real seconds. Gyro Hoops goes from about 2.5 frames a second to about 19. Formula previews are a minute long
  and keep growing in the background.
- **The speed slider changes on-cube presets.** For the 🧪 on-cube and 🧮 formula presets the slider changes
  the program's own pace (from half to double speed); each speed is stored on the cube separately. Stock
  presets can't be changed, and a note under the slider says so.
- **Clock shows the right time.** After a clock face is sent, the app sends the computer's time again, since
  the cube started new faces at 12:01.
- **★ Favourites** replace *Add to Saved Presets*: press ☆ Favourite on any preset (stock, custom, formula,
  picture). Favourites have their own group, a tray / menu bar menu, and a *★ Favourites only* shuffle choice.
  Your old saved presets were moved over; presets saved by ID live in *Saved presets (by ID)*.
- **🔀 Shuffle fixes.** The time to the next preset now counts from when the cube starts playing (no more
  random-looking gaps while a preset uploads), there's a progress bar with "next in m:ss", the *from* menu
  shows the whole name, and *Blank* is never shuffled. Shuffle no longer keeps the computer awake: the app
  stops drawing previews while its window is hidden and tells Windows it may sleep.
- **Every preset has its own name.** Made-for-the-app presets that shared a name with a stock preset are now
  "… 2.0" (for example *Fairies 2.0*, *Sunset 2.0*); a few others got new names (*Beating Heart*, *Northern
  Lights*, *Galaxy Swirl*, and gradients like *Sunset Glow*). Saving a new preset with a taken name adds 2.0,
  3.0 and so on. Stock names are unchanged.
- **🌈 Animated gradients.** A gradient can flow through the cube or fade between its colours as a seamless
  loop. Animated gradients run on the cube as a formula preset, so they're smooth.
- **🖼 Pictures and animated GIFs are back** in the Preset Generator, as their own mode (amber, so it's easy to
  tell from 🧮 Formula). Open a picture or GIF, choose how it's laid into the cube, preview, play and save to
  🎨 Custom Presets → 🖼 My pictures.
- **8 new music visualizers** that react to sound on the cube: EQ Bars, Spectrum Discs, Beat Rings, Floor
  Waves, Plane Sweep, Beat Drops, Beat Cube and Beat Fireworks (🎵 Music tab, *Experimental*). They're
  rewritten for the cube from the ideas in [cube-light](https://github.com/organisciak/cube-light) by Peter
  Organisciak (MIT licence).
- **New preview look:** smaller, sharper LEDs with a softer glow, so you can see through the cube.
- **Mac:** buttons no longer show white text on white, and Quit no longer crashes.

## 2026.12.08-r18

- **Two preset views instead of four.** ⭐ **Stock Presets** has all the original presets; 🎨 **Custom Presets**
  has everything made for this app (🧪 on-cube presets, 🧮 your formulas, ✨ 3D animations, 🎨 look-alikes).
  Both work the same way: groups on the left, presets in the middle, the preview on the right, and a
  description for every preset underneath.
- **32 new on-cube presets** (36 in all), from Ocean Swell, Lava Flow and Spiral Galaxy to Fireworks Show,
  Hourglass, Falling Blocks and Rainbow Snake. They're in 🎨 Custom Presets → 🧪 On-cube.
- **🔀 Shuffle.** Plays a random preset every 1 minute to 4 hours, from stock, custom or both. **🚫 Leave out
  of shuffle** skips presets you don't like. Also in the tray / menu bar menu.
- **🧮 Preset Generator makes on-cube presets.** Any AI chat (or you) writes a short colour formula; the app
  packs it into a small player program that runs on the cube, like the stock presets. The preview runs the
  formula exactly as the cube will. Save them to 🎨 Custom Presets → 🧮 My formulas. Experimental.
- **🌈 Lamp gradients.** Lay a colour gradient through the cube: ten presets, your own colour stops, six
  directions, and save your own.
- **Clock faces and music visualizers are built in** (7 faces, 12 visualizers), each with a 3D preview. The
  clock preview runs a simulated clock and the music preview plays along to a made-up song.
- **Run at startup** (⚙ Settings) on Windows and Mac, optionally hidden in the tray / menu bar.
- **Mac menu bar icon** with the same menu as the Windows tray icon; closing the window keeps the app running.
- **Preview fixes:** on-cube presets no longer play about twice too fast; Color Ball no longer freezes; Atom no
  longer shows 5 yellow dots at the top; Radiant is red turning slowly to pink; Ping Pong plays. Slow presets
  (Radiant, Sunrise, Sunset, Lava Lamp, Colorpallets) get a ten-minute preview, since they take minutes on
  the cube.

## 2026.12.08-r17

- **New 3D preview.** Every preview now shows the cube in 3D like the AI Studio version: glowing LEDs
  (an opaque core plus a soft additive glow), the acrylic box, the 64 vertical wires and the base. Drag to
  turn it, scroll to zoom, double-click to make it spin. It's drawn with Pillow, so there's nothing new to
  install and the Windows and Mac builds stay the same kind of app.
- **Previews play in real time.** They used to show one frame every 2 to 3 seconds: the preview waited the
  preset's on-cube interval between frames instead of the preview's, and redrew every tab's preview each
  frame. Now only the visible preview is drawn, and frames follow the clock.
- **🧪 Experimental tab.** Our own on-cube programs moved out of ⭐ Stock Presets into their own tab (and tray
  menu). *Fireflies* is now called **Glowworms**, so it isn't confused with the stock *Fairies*.
- **Clock faces and music visualizers are back.** The 🕒 Clock and 🎵 Music tabs list the official faces and
  visualizers, and the app sends one to the cube when the cube asks for it, the way the phone app did. They
  come from a cloud dump: run the dump script again and press *📂 Import TittleDump folder…*. The Music tab
  is always shown now, and timers can pick a clock face by name.
- **The app remembers what's playing.** At start-up it asks the cube what it's showing and names it (stock,
  experimental, saved or made in the app), and brightness and the tray's On carry on with it. Schedule-started
  presets are named too.
- **Schedule: 12-hour times with AM/PM** (the default; untick *12-hour times* for 24-hour).
- **Drop-down menus look like drop-downs** (Preset Generator's Effect and Background, the preview's layer
  choice, the timer's preset): an outlined box with an arrow button.
- ⚙ Settings no longer has *Old app tools*.
- Fixed: a weather lookup error showed nothing instead of the reason.

## 2026.12.07-r16

- **⭐ Stock Presets tab: all 138 original presets are built in.** Nothing to import any more. They are
  grouped like the old app (Mood, Soothe, Game, Expression, Festive, Food & Drinks, Weather, Others,
  Constellations). Click to preview, double-click or Play to send. Saved presets that are built in are
  re-sent in full if the cube has lost them. The tray menu has *Stock moods* too.
- **Previews of the on-cube programs.** The stock moods are small programs that run on the cube, so the
  app now simulates them (an emulator of the cube's processor, `cloud-tools/tittle_emu.py`) and ships
  the result. 121 of the 126 programs preview; the speed is approximate. Previews now also look like the
  LEDs do: dim colours show up as on the cube instead of as black.
- **Preview before you play** on the Look-alikes and 3D Presets tabs: click a card to see it, Play to send.
- **New native presets (Experimental):** Aurora, Campfire, Fireflies (now Glowworms) and Plasma Flow are real on-cube
  programs made the same way as the originals (`native/`). They were checked in the emulator only, so if
  the cube freezes, unplug it for a few seconds.
- **Nicer generated presets.** The Preset Generator now draws moving shapes smoothly between voxels, keeps
  dark shades, adds a soft glow and uses softer brightness and more frames (72 at 50 ms instead of 40 at
  80 ms). New **Light formula** style: the AI writes a colour formula for every voxel (like the stock
  moods) instead of an 8x8 sprite, so it fills the whole cube.
- **Schedule works like the official app:** any number of timers, each for chosen weekdays, that turn the
  cube off, show a lamp colour, play a preset (stock, native or saved) or show the clock between two times.
  They're stored and run by the cube on its own clock. The old night-off and morning-on timers move into
  the list automatically.
- **🌦 Weather mode** (Stock Presets tab): plays the stock weather animation for the weather in your town,
  updated every 30 minutes while the app is open (free weather from open-meteo.com).
- **Rename the cube** (Settings).
- Fixed: importing a cloud dump's preset pack failed on the on-cube programs.

## 2026.12.07-r15

- **Stock presets are back:** app.tittlelight.com still serves them. New `cloud-tools/tittle_cloud_dump.py`
  logs in like the phone app and saves all of them (Chad's first run: 138 = 50 moods incl. Game and
  Soothe, 88 emojis), plus a preset pack for the desktop app. Clock, music and preview groups are saved
  raw for later.
- Most stock presets are small programs that run on the cube (sent as 0x24 binary packets, the same way
  the phone app did). They're marked *on-cube program* in the list and their preview stays dark.
- **Import a cloud dump** (♻ Originals): *📂 Open copied folder…* reads a TittleDump folder, and
  *📂 One database…* now also opens a `.json` dump. Moods and emojis keep their original name, ID,
  version and timing.
- **Patched Android app:** `android-patch/` builds a test version of the official app that finds the
  cube without a reset and can dump the presets. See its README.

## 2026.11.11-r14

- **Old Tittle app on a Mac:** new `MAC_GUIDE.md` explains where an Apple Silicon Mac keeps the iPhone
  app's data, what to copy (including its download cache, which iPhone backups leave out) and what to
  look for. You do it yourself, and nothing leaves your computer.
- **📂 Open copied folder…** (♻ Originals): pick the folder you copied and the app reads every file in
  it. That covers databases, cached downloads (also gzip-compressed ones and Apple's `Cache.db`), JSON
  and plists. It lists each animation with its original name, ID and version when the file has them.
  Pictures and sounds are skipped, and duplicates are shown once. *📂 One database…* still opens a
  single file.

## 2026.11.11-r13

- **One brightness everywhere:** the ☀ slider, the Lamp tab's brightness and the tray menu now
  share one value. A change in any of them shows in the others straight away, and the tray tick
  moves on the first click.
- **Brightness works on presets a schedule started:** the app asks the cube what it's playing and
  re-sends that at the new brightness. The saved morning-on timer also follows the slider, so
  tomorrow's preset comes on at the brightness you last chose.
- **The status bar follows the cube:** about once a minute the app checks what the cube is showing.
  If a schedule turned it off or started something, the top bar says so, using the saved preset's
  name when it has one.
- **Old app tools hidden:** the 🎵 Music tab and the clock's stored faces only work with content
  from the old Tittle server, which a cube normally doesn't have. They're now behind ⚙ Settings →
  *Old app tools* (off by default).
- **Bigger Bouncing Balls** (soft balls about 3 LEDs across) and **brighter Plasma**.
- Removed the outdated "not yet tried on a real cube" note from ⏰ Schedule.

## 2026.11.11-r12

- **Waking the cube during a scheduled off:** when the cube doesn't answer, the app now tries to
  wake it before giving up. It sends the discovery message, which also finds the cube if its address
  changed, and keeps trying to connect for about 15 seconds. Then it repeats what you asked for.
  The status bar says "Waking the cube…" meanwhile. If it still fails, **🔍 Debug → 🧪 Wake test**
  runs the same steps on their own and logs exactly what the cube does. Please send that log.
- **Clearer message:** a stored ID that gets no answer now says "no answer from the cube" instead of
  "not stored on the cube".
- **Brightness in the tray menu:** 100%, 75%, 50%, 25% or 10%. The tray's On no longer freezes the
  window while the cube answers.
- **Picture tab renamed 🖼 Preset Generator.** The AI part now says *Describe it in words* (text,
  not a link) and has a tick box *I'll also attach a picture in the AI chat*. The copied prompt only
  mentions a picture when that box is ticked. Otherwise it asks for a design based on your words.

## 2026.11.11-r11

- **Wi-Fi setup for a new or reset cube:** ⚙ Settings → *Connect a reset cube to Wi-Fi*. Join this
  computer to the cube's own `Tittle-AP` network, type your home Wi-Fi name and password, and press
  **Send to cube**. It uses the same steps as the official app's standard setup. The password goes only
  to the cube: it isn't saved and doesn't appear in the Debug log. Not yet tried on a real reset cube.
- **Originals tidied up:** *What is it playing now?*, *Play a stored ID* and *Scan* are now three
  separate boxes. ⭐ Saved presets moved to the right column. Every list is taller, has a scroll bar,
  and plays the selected item when you press **Enter**.
- **Tesseract is bigger:** the outer cube now fills the whole 8×8×8, with the inner cube inside it.
- **Tab names:** removed the hidden character that left a gap after the 🖼 Picture, ♻ Originals and
  ⚙ Settings icons on Windows.
- **Schedule:** removed *Ask the cube for its timers*, because the cube can't answer it.

## 2026.11.10-r10

- **Loading screen:** the Windows app shows a *Tittle Light / Loading…* window straight away, so you
  know it's starting during the few seconds it takes to open.
- **Brightness for everything:** the ☀ slider at the top changes the brightness of whatever is
  playing (presets, saved presets, clock, lamp). Animations the cube already has only get a short
  message, so it's quick. It doesn't switch the cube on if it's off.
- **Tray menu:** right-click the tray icon for **On** (brings back what was playing before Off),
  **Off**, every look-alike and 3D preset, and your ⭐ Saved presets.
- **4D Tesseract rebuilt:** it's now a real hypercube wireframe turning slowly in 4D, with soft
  lines. It changes about a third as much from frame to frame, so it no longer flickers.
- **Saved presets show their name:** the top bar says *Playing 'Name'* instead of the ID.
- **Scan finds more:** the defaults are now IDs 1 to 6000 and versions 1 to 6 (the stored mood found on a real cube is
  ID 5284 version 4). The scan shows its progress and the time left, and adds every hit to
  ⭐ Saved presets. After **What is it playing now?** the range is set to the 1000 IDs around it.
- **Timers:** the button is now *Ask the cube for its timers*. Real cubes don't answer this
  question (the official app never asked it either), so it now gives up after 1.5 seconds and says
  so. The saved schedule still works: the cube confirms each timer when it's saved.

## 2026.11.09-r9

- **New ⚙️ Settings tab with cube orientation:** tilt forward 0/90/180/270°, turn 0/90/180/270°,
  upside down and mirror. Every change shows the test pattern on the cube right away and is
  remembered. The default is the r8 layout confirmed on a real cube, and *Reset to default* gets back to it.
- **Sharp on high-DPI Windows screens:** both the Windows app and the Python file now tell Windows
  they handle scaling themselves, so the window is no longer blurry. The cube preview scales with it.
- **System tray (Windows app):** closing the window hides it to the tray, and the cube and live
  clock keep running. Right-click the tray icon for *Show*, *Turn the cube off* or *Quit*. The footer
  has *Close to tray* (on by default) and a *Quit* button. The Python file gets the tray too if
  `pip install pystray pillow` is installed.
- **Fairies toned down:** it's now a normal card in **✨ 3D Presets** (renamed from "3D & Fairies").
- **The cube's memory across sessions:** the app now remembers which animations the cube confirmed
  it stored. If the cube later asks for one again, the Debug log says the cube dropped it (the cube
  decides what it keeps, for example after a power cut or once it is full). It doesn't happen because
  the app changed.
- **No more iPhone backup reading:** the *Open iPhone backup* button is gone. `IPHONE_GUIDE.md`
  explains where to look yourself. **📂 Open app database…** opens a single database file you copied
  out, and works with Core Data `.sqlite` files as well as Android's `tittle.db`.

## 2026.11.08-r8

- **Live clock no longer takes over:** playing any preset, colour, stored mood or Off now stops the
  live clock. Before, it came back at the next minute.
- **Why the live clock works this way:** Clock A uses the computer's clock and sends the time
  to the cube every minute, so the app has to stay open. The cube has its own clock (Clock B), but
  it can only draw a clock face it still has stored, because those faces came from the old Tittle
  server. New **🔍 Find stored faces** button in 🕒 Clock tries face IDs 1 to 100. If it finds one,
  the cube shows it and keeps time by itself, with no app needed.

## 2026.11.08-r7

- **Orientation, take two:** r6 stood everything upright but upside down. The vertical axis is
  now flipped, so Pizza, Jellyfish and the clock face the right way. The 🔍 Debug tab's
  **🧭 Show test pattern** still checks it: blue floor, green wall facing you, red edge on the
  left, white dot top right. If your cube differs, tick *Upside down* or *Mirror left/right*.
  Settings saved by r6 are ignored, because they were made with the wrong default.
- **Save the cube's stored moods:** ♻️ Originals has a new **⭐ Saved presets** list. Press
  **What is it playing now?** while the cube shows an original mood (for example one started by an
  old schedule), then **⭐ Save ID above** and give it a name. One click plays it again later.
  The animation itself stays on the cube, so a factory reset would still erase it.
- **Windows Defender false alarm:** the Windows app is now a folder (`TittleLight-Windows.zip`)
  built with its own compiled PyInstaller bootloader, instead of a single self-extracting `.exe`.
  Single-file Python apps are a common false positive. If Defender still complains, see
  "Windows Defender" in the README.
- Added this changelog. Each GitHub release now shows its section.

## 2026.11.08-r6

- **Orientation:** the cube stores its LEDs front to back first, so presets lay on their backs.
  Frames are now converted for the cube when they are sent. Added the test pattern and the
  Upside down / Mirror / Old layout switches in 🔍 Debug.
- **No more slow reloads:** the app only recognised the cube's "I already have this" reply for
  emojis, so it re-sent presets in full every time. It now follows the official app's rule for
  every type.
- **12-hour clock:** the live clock has a 12-hour option, on by default. A purple bar on top means PM.
- **iPhone backups:** ♻️ Originals → **📱 Open iPhone backup…** reads an unencrypted Finder/iTunes
  backup, finds the Tittle app's files, plays what it can read and can copy the raw files out.
- The web app got the same orientation and reload fixes.
- First GitHub release with Windows and Mac apps.

## 2026.11.08-r5

- **Smooth animations:** presets are now 60 to 100 frames instead of 16, with dots gliding between
  LEDs and seamless loops. Added Smoothness (Light / Smooth / Ultra) and Speed controls.
- Added look-alikes of moods named in the original launch press: Sunset, Constellation,
  Snow Globe and Confetti. Fire is now "Fireplace".

## 2026.11.08-r4

- **Clock and music:** the official clock faces and visualizers came from the Tittle server, so
  asking for them timed out. Added a live clock that the app draws itself. The stored faces and
  visualizers only play if the cube kept a copy.
- "Official Presets" renamed **Look-alikes**, because they are not the originals.
- Uploads default to the raw chunk format that worked on the real cube.
- App version in the title bar; **📋 Copy log** and **💾 Save log…** in 🔍 Debug.

## Earlier (r1 to r3)

- Desktop app finished from Gemini's start: lamp, presets, 3D & Fairies with 8 new presets,
  ⏰ Schedule (cube-side overnight off and morning on), ♻️ Originals tools (stored IDs, scan,
  tittle.db import), 📁 Files (JSON, `.bin`, MagicaVoxel `.vox`), 🖼️ Picture tool, pizza easter egg.
