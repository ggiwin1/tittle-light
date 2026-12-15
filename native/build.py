"""Build the native presets in presets/*.c into cube programs (.bin) and check each one in the emulator.

Needs: pip install ziglang unicorn.   Usage: python build.py [out_dir]
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cloud-tools"))
ZIG = [sys.executable, "-m", "ziglang"]
CFLAGS = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_m3", "-mfloat-abi=soft", "-Os", "-ffreestanding",
          "-fno-builtin", "-nostdlib", "-fno-pic", "-ffunction-sections", "-Wall", "-Werror"]


def build(src, out_dir, opt=None):
    name = os.path.splitext(os.path.basename(src))[0]
    elf = os.path.join(out_dir, name + ".elf")
    binp = os.path.join(out_dir, name + ".bin")
    if opt:                      # this file alone at another optimisation level (the start-up code must stay small)
        obj = os.path.join(out_dir, name + ".o")
        subprocess.check_call(ZIG + ["cc", "-c"] + [opt if f == "-Os" else f for f in CFLAGS] + [src, "-o", obj])
        src_in = obj
    else:
        src_in = src
    subprocess.check_call(ZIG + ["cc"] + CFLAGS + ["-T", os.path.join(HERE, "link.ld"), "-Wl,--gc-sections", "-Wl,-e,tittle_entry",
                                                   os.path.join(HERE, "start.c"), os.path.join(HERE, "lib.c"), src_in]
                          + ([os.path.join(HERE, "fx.c")] if '"../fx.h"' in open(src).read() else [])
                          + ([os.path.join(HERE, "audio.c")] if '"../audio.h"' in open(src).read() else [])
                          + ["-o", elf])
    open(binp, "wb").write(elf_to_flash_image(open(elf, "rb").read()))
    return binp


def elf_to_flash_image(elf):
    """The bytes that go into flash at 0x08060000 (every PT_LOAD segment with file data, by load address)."""
    import struct
    assert elf[:4] == b"\x7fELF" and elf[4] == 1, "not a 32-bit ELF"
    phoff, = struct.unpack_from("<I", elf, 28)
    phentsize, phnum = struct.unpack_from("<HH", elf, 42)
    image = bytearray()
    for i in range(phnum):
        p_type, off, vaddr, paddr, filesz, memsz, flags, align = struct.unpack_from("<8I", elf, phoff + i * phentsize)
        if p_type != 1 or filesz == 0:
            continue
        if not 0x08060000 <= paddr < 0x08080000:
            raise RuntimeError(f"segment with data outside flash at {paddr:#x}")
        start = paddr - 0x08060000
        if len(image) < start + filesz:
            image.extend(b"\0" * (start + filesz - len(image)))
        image[start:start + filesz] = elf[off:off + filesz]
    return bytes(image)


def check(blob, ticks=300, music=False):
    """Run the program in the emulator; every write must stay in the program's own RAM.
    (r19: checked by comparing the rest of RAM before and after, instead of a write hook: unicorn's write hooks
    upset some Thumb code, see beatfireworks.c.)"""
    import tittle_emu
    bad = []
    inputs = {"bands": [0] * 8} if music else None
    p = tittle_emu.CubeProgram(blob, max_steps=5_000_000, inputs=inputs)
    lo = (0x20000000, 0xD800)
    hi = (0x2000EB48, 0x2003E000 - 0x2000EB48)
    before = bytes(p.mu.mem_read(*lo)) + bytes(p.mu.mem_read(*hi))
    shown = 0
    lit = 0
    for k in range(ticks):
        if music:
            inputs["bands"] = tittle_emu.fake_music(k * 30.0)
        for f in p.tick():
            shown += 1
            lit = max(lit, sum(1 for i in range(512) if any(f[i * 3:i * 3 + 3])))
        if k % 25 == 24 or k == ticks - 1:
            if bytes(p.mu.mem_read(*lo)) + bytes(p.mu.mem_read(*hi)) != before:
                bad.append(f"tick {k}")
                break
    if bad:
        raise RuntimeError(f"writes outside the program's RAM: {sorted(set(bad))[:5]}")
    if shown < ticks // 10 or lit == 0:
        raise RuntimeError(f"draws nothing ({shown} frames shown, {lit} voxels lit)")
    return shown, lit, p.timer


# anim_id / version the cube caches each program under. Bump the version whenever a program changes,
# or a cube that already holds the old one keeps playing it. r19: every native preset went to version 2 (start.c gained
# the speed block the app's speed slider patches); the app uses versions 16 and up for speed variants.
PRESETS = {
    "aurora":    (9101, 2, "Aurora", "Green-to-violet northern lights rippling over the top of the cube"),
    "campfire":  (9102, 2, "Campfire", "Embers and flickering flames rising from the floor, with sparks"),
    "fireflies": (9103, 2, "Glowworms", "Warm glowing dots drifting and pulsing, leaving soft trails"),
    "plasma":    (9104, 2, "Plasma Flow", "Soft rainbow plasma flowing through the whole cube"),
    # r18
    "ocean": (9105, 2, "Ocean Swell", "Deep blue water with rolling swells, a lighter cyan surface and white foam on the crests"),
    "rainstorm": (9106, 2, "Rainstorm", "Blue raindrops fall and splash into rings on the floor; now and then lightning lights the cube"),
    "snowfall": (9107, 2, "Snowfall", "Soft white flakes drift and sway down and settle on the floor, where a blanket of snow builds and slowly melts"),
    "lavaflow": (9108, 2, "Lava Flow", "Glowing blobs of molten rock rise and sink, merging like a lava lamp, red through orange"),
    "starfield": (9109, 2, "Starfield", "Stars rush out of the back of the cube toward you, as if flying through space"),
    "heartbeat": (9110, 2, "Heartbeat 2.0", "A red heart in the middle of the cube beats with a double thump, glowing out on every beat"),
    "neonrain": (9111, 2, "Neon Rain", "Streaks of every colour of the rainbow pour down the cube with glowing trails"),
    "helix": (9112, 2, "Double Helix", "Two strands of a DNA spiral twist round each other, joined by coloured rungs"),
    "tornado": (9113, 2, "Tornado 2.0", "A whirling funnel of grey and blue debris, narrow at the floor and wide at the top, wandering about"),
    "ripple": (9114, 2, "Pond Ripple", "Drops land on a calm pool in the middle of the cube and send rings of colour out to the edges"),
    "breathe": (9115, 2, "Breathing Glow", "The whole cube slowly breathes in and out, drifting through soft pastel colours"),
    "galaxy": (9116, 2, "Spiral Galaxy", "A slowly turning spiral of stars with a bright golden core, seen edge-on and tilted"),
    "fireworks": (9117, 2, "Fireworks Show", "Rockets climb from the floor and burst into spheres of coloured sparks that fall and fade"),
    "coderain": (9118, 2, "Digital Rain", "Green code streams down every column at its own pace, with a bright leading glyph"),
    "sunrise": (9119, 2, "Sunrise 2.0", "A glowing sun climbs through a sky that turns from deep night blue to warm morning gold, then sets again"),
    "bubbles": (9120, 2, "Bubbles 2.0", "See-through bubbles in soft colours wobble up through the water and pop at the top"),
    "pinwheel": (9121, 2, "Pinwheel", "Rainbow blades spin around the middle of the cube, sweeping colour through every layer"),
    "nested": (9122, 2, "Nested Cubes", "Wire-frame cubes grow out of the centre one inside the other, each a new colour"),
    "orbits": (9123, 2, "Orbits", "A yellow sun in the middle with three coloured planets circling it on tilted orbits, leaving faint trails"),
    "comets": (9124, 2, "Comets", "Three bright comets loop through the cube on curving paths, dragging long fading tails"),
    "thunder": (9125, 2, "Thunderclouds", "Dark rolling clouds fill the top of the cube and flicker with lightning that forks to the floor"),
    "twinkle": (9126, 2, "Twinkle", "Hundreds of tiny stars fade in and out at random in warm and cool white, like a clear night sky"),
    "candy": (9127, 2, "Candy Stripes", "Diagonal pink, white and mint stripes wind around the cube like a spinning candy cane"),
    "jellyfish": (9128, 2, "Jellyfish", "A glowing violet jellyfish pulses its bell and drifts upward, trailing wavy tentacles, then sinks back down"),
    "meteors": (9129, 2, "Meteor Shower", "Streaks of light slant across the cube from the top corner, each with a short glowing tail"),
    "sinesheet": (9130, 2, "Sine Surface", "A rainbow sheet ripples like a flag in the wind through the middle of the cube"),
    "gyroscope": (9131, 2, "Gyroscope", "Three coloured rings spin about different axes around a white centre, crossing and weaving"),
    "hourglass": (9132, 2, "Hourglass", "Golden sand trickles from the top half into the bottom, then the glass turns over and it starts again"),
    "blocks": (9133, 2, "Falling Blocks", "Coloured blocks drop from the sky and stack up on the floor; when a layer is full it flashes and clears"),
    "plasmaball": (9134, 2, "Lightning Ball", "Like a plasma globe, violet sparks crackle out from a glowing core to the glass"),
    "colorwash": (9135, 2, "Colour Wash", "Soft bands of colour flow upward from the floor, one layer at a time, endlessly blending"),
    "snake3d": (9136, 2, "Rainbow Snake", "A long rainbow snake slithers through all three dimensions, turning before it hits the walls"),
}


# Music presets (music/*.c): played in music mode (0x41), they read the cube's eight sound levels (audio.h).
# Ported to the Tittle cube from patterns in organisciak/cube-light (MIT licence, Copyright (c) 2026 Peter Organisciak).
MUSIC = {
    "eqbars": (9201, 1, "EQ Bars", "A 4x4 grid of light columns, bass in one corner and treble in the other, jumping with the music"),
    "discs": (9202, 1, "Spectrum Discs", "Eight stacked discs, bass on the floor and treble at the top, each growing with its part of the music"),
    "beatrings": (9203, 1, "Beat Rings", "Every beat sends a glowing sphere out from the centre, coloured by the mix of bass and treble"),
    "floorwaves": (9204, 1, "Floor Waves", "A rippling sheet of light near the floor: loud music makes taller waves and each beat throws up a bump"),
    "planes": (9205, 1, "Plane Sweep", "Two planes of colour turn and sweep through the cube, faster and thicker when the music is loud"),
    "beatdrops": (9206, 1, "Beat Drops", "Drops of light fall with glowing trails; every beat lets a shower of them go"),
    "beatcube": (9207, 1, "Beat Cube", "A wire-frame cube tumbles in the middle, kicking outwards on every beat"),
    "beatfireworks": (9208, 1, "Beat Fireworks", "A rocket goes up on the beat and bursts into sparks; louder music, bigger bursts"),
}
MUSIC_CREDIT = "Adapted from organisciak/cube-light (MIT licence)."


def build_player(out_dir):
    """The Preset Generator's formula player: build it, check it draws exactly what the app's preview draws,
    and put it in desktop-app/stock/formula_player.bin."""
    import shutil
    sys.path.insert(0, os.path.join(HERE, "..", "desktop-app"))
    import tittle_formula as F
    import tittle_emu
    with open(os.path.join(HERE, "player", "formula_tables.h"), "w", newline="\n") as fh:
        fh.write(F.c_tables())
    b = build(os.path.join(HERE, "player", "formula.c"), out_dir, "-O2")
    player = open(b, "rb").read()
    check(player, ticks=20)
    for name, _d, text in F.EXAMPLES:
        mode, code = F.parse(text)
        p = tittle_emu.CubeProgram(F.pack(player, mode, code))
        emu = []
        while len(emu) < 4:
            emu += p.tick()
        for k, want in enumerate(F.render(mode, code, 4)):
            got = bytearray(1536)
            for x in range(8):
                for y in range(8):
                    for z in range(8):
                        got[(y * 64 + z * 8 + x) * 3:(y * 64 + z * 8 + x) * 3 + 3] = emu[k][(x * 64 + y * 8 + z) * 3:(x * 64 + y * 8 + z) * 3 + 3]
            if bytes(got) != want:
                raise SystemExit(f"formula player and app preview differ on '{name}' frame {k}")
        print(f"formula player: '{name}' matches the app preview, about {p.insns // len(emu)} instructions a frame")
    shutil.copy(b, os.path.join(HERE, "..", "desktop-app", "stock", "formula_player.bin"))
    print(f"formula_player.bin: {len(player)} bytes -> desktop-app/stock/")


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "build")
    os.makedirs(out_dir, exist_ok=True)
    srcs = sorted(os.path.join(HERE, "presets", f) for f in os.listdir(os.path.join(HERE, "presets")) if f.endswith(".c"))
    import base64, json
    anims = []
    for s in srcs:
        name = os.path.splitext(os.path.basename(s))[0]
        if name not in PRESETS:
            raise SystemExit(f"{name}.c has no entry in PRESETS (anim_id, version, title, description)")
        b = build(s, out_dir)
        blob = open(b, "rb").read()
        shown, lit, timer = check(blob)
        print(f"{os.path.basename(b)}: {len(blob)} bytes, timer {timer}, {shown} frames in 300 ticks, up to {lit} voxels lit")
        aid, ver, title, desc = PRESETS[name]
        anims.append({"format": "tittle-animation", "version": 1, "name": title, "description": desc,
                      "interval_ms": 5000, "intensity": 255, "opcode": "0x50", "anim_id": aid, "anim_version": ver,
                      "raw_interval": 244, "group_name": "Experimental", "group_kind": "Native", "timer": timer,
                      "raw_binary_b64": base64.b64encode(blob).decode(), "frames": 1})
    msrcs = sorted(os.path.join(HERE, "music", f) for f in os.listdir(os.path.join(HERE, "music")) if f.endswith(".c"))
    for s in msrcs:
        name = os.path.splitext(os.path.basename(s))[0]
        if name not in MUSIC:
            raise SystemExit(f"music/{name}.c has no entry in MUSIC")
        b = build(s, out_dir)
        blob = open(b, "rb").read()
        shown, lit, timer = check(blob, music=True)
        print(f"music/{os.path.basename(b)}: {len(blob)} bytes, timer {timer}, {shown} frames in 300 ticks, up to {lit} voxels lit")
        aid, ver, title, desc = MUSIC[name]
        anims.append({"format": "tittle-animation", "version": 1, "name": title, "description": f"{desc}. {MUSIC_CREDIT}",
                      "interval_ms": 5000, "intensity": 255, "opcode": "0x41", "anim_id": aid, "anim_version": ver,
                      "raw_interval": 244, "group_name": "Experimental (cube-light)", "group_kind": "Native",
                      "kind": "music", "raw_binary_b64": base64.b64encode(blob).decode(), "frames": 1})
    build_player(out_dir)
    json.dump({"format": "tittle-animation-pack", "version": 1, "source": "native/ (made for Tittle by Claude and Chad)",
               "animations": anims}, open(os.path.join(out_dir, "native_presets.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
