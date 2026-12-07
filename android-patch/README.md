# Patched Android app (Tittle Light 2.2.25)

A test build of the official Android app with two additions and nothing else changed:

- **Find the cube without a reset or re-pairing.** The app's own device scan now also tries the IP you
  typed, the last IP that worked, the UDP `70 04` discovery packet, and a sweep of the local subnet for
  TCP 9999 (same order as the desktop app). A cube that answers is added to the app's device list.
  In an emulator (BlueStacks etc.) the emulator's own network is useless for a sweep, so it also tries
  common home networks; typing the IP is quickest.
- **Dump the stock presets.** After you log in (or sign up) in the app, *Tittle tools → Dump presets*
  reads every mood and emoji group from `app.tittlelight.com` with the app's own login token and saves
  them to `Download/TittleDump-<date>/`: the raw replies, `tittle_presets.json` (a preset pack the
  desktop app imports, r15+), a `report.txt`, and a copy of the app's own `tittle.db`.

Both live behind a small **Tittle tools** button at the bottom-left of the main screen.

## What is in this folder

Only our own code. The decompiled app is never committed here.

- `src/.../TittlePatch.java`: the add-on (finder, dump, dialog)
- `stubs/`: compile-only stand-ins for the Android classes it uses
- `tools/hooks.py`: adds two calls to the app's code (`MainActivity.onCreate` → `attach`,
  `ScanDevicesService.activeScan` → `onScan`)
- `tools/build.sh original.apk out.apk`: compile, dex, decode the app's code with apktool (`-r`, so
  resources and manifest stay byte-for-byte), hook, rebuild and sign with a debug key (v1 + v2)
- `signer/Sign.java`: tiny signer on top of Google's `apksig` 2.3.0

Because it's signed with a debug key, uninstall the Play Store version first.

The same preset dump also runs without a phone: `cloud-tools/tittle_cloud_dump.py` (Python 3, no extras).
