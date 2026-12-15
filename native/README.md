# Native presets (on-cube programs) · Experimental

Most of the original Tittle presets are not videos: they are small ARM programs that run on the cube's
own processor (an STM32, Cortex-M3) and work out every LED's colour many times a second. That is why
they look smoother and softer than anything streamed frame by frame. This folder makes new presets the
same way.

| File | What it is |
| --- | --- |
| `tittle_sdk.h` | The cube's drawing functions, worked out from the 126 stock programs, plus small colour/maths helpers |
| `start.c`, `link.ld` | The program layout the stock programs use (entry at offset 0, vector table at 0x3C, RAM 0x2000D800-0x2000EB48) |
| `lib.c` | `sin8`, `hsv` (rainbow wheel), `rnd`, `blend`, `dim` |
| `presets/*.c` | One preset each: `preset_init()`, `preset_tick(frame)` and `preset_timer` |
| `fx.h`, `fx.c` | A frame buffer with soft dots, balls and lines (linked only into presets that include `fx.h`) |
| `audio.h`, `audio.c` | Sound input for music presets: level smoothing, auto gain and a beat detector |
| `music/*.c` | Sound-reactive music presets (IDs 9201+, opcode 0x41), after [cube-light](https://github.com/organisciak/cube-light) by Peter Organisciak (MIT) |
| `player/formula.c` | The Preset Generator's formula player: a tiny checked bytecode machine; the app writes a formula into it |
| `build.py` | Compiles every preset and runs it in the emulator (`cloud-tools/tittle_emu.py`) before it is accepted |

```
pip install ziglang unicorn
python build.py            # -> build/*.bin and build/native_presets.json
python ../cloud-tools/make_stock_bundle.py <TittleDump folder> build   # bundle into the desktop app
python ../cloud-tools/make_stock_bundle.py --rebuild build             # or: re-bundle and re-make every preview
```

`build.py` refuses a program that writes outside its own RAM or draws nothing. Every preset has an ID and
version in `PRESETS` (9101+). **Bump the version whenever a program changes**, or a cube that already
holds the old one keeps playing it.

Coordinates in programs: x left→right, y bottom→top, z front→back (0..7). Colours: `RGB(r, g, b)`.
Keep most voxels dim (10-60%): the LEDs are bright and the stock presets rely on soft gradients.

**Safety.** The first four were tried on a real cube in r17 and worked; the r18 ones have only run in the
emulator so far. The worst case on a real cube is that it freezes until it is unplugged for a few seconds. The app marks them *Experimental*; try one by playing it
before putting it in a schedule.

**Timing (r19).** A tick on the cube takes about 10 ms per timer step plus about 10 ms for each frame shown
(and longer if the program does a lot of work). A preset's `preset_timer` is also written into a `TSPD` block
so the app's speed slider can patch it; each speed is sent with its own version number (16 and up).

**Formula player (r19, format 2).** The app splits a formula into a per-frame part (anything that only uses
`t`) and a per-LED part, merges repeated sub-expressions, and copies the code into RAM. `t` counts real
seconds: the app works out how long a frame takes on the cube and writes the step into the block.

**Music presets** read the eight sound bands from the cube's state (`+8`, about 0-400 each). Credit for the
ideas: cube-light, Copyright (c) 2026 Peter Organisciak, MIT licence. The code here is new C written for
the cube, not a copy.
