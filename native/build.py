"""Build the native presets in presets/*.c into cube programs (.bin) and check each one in the emulator.

Needs: pip install ziglang unicorn.   Usage: python build.py [out_dir]
"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cloud-tools"))
ZIG = [sys.executable, "-m", "ziglang"]
CFLAGS = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_m3", "-mfloat-abi=soft", "-Os", "-ffreestanding",
          "-fno-builtin", "-nostdlib", "-fno-pic", "-ffunction-sections", "-Wall", "-Werror"]


def build(src, out_dir):
    name = os.path.splitext(os.path.basename(src))[0]
    elf = os.path.join(out_dir, name + ".elf")
    binp = os.path.join(out_dir, name + ".bin")
    subprocess.check_call(ZIG + ["cc"] + CFLAGS + ["-T", os.path.join(HERE, "link.ld"), "-Wl,--gc-sections", "-Wl,-e,tittle_entry",
                                                   os.path.join(HERE, "start.c"), os.path.join(HERE, "lib.c"), src,
                                                   "-o", elf])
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


def check(blob, ticks=300):
    """Run the program in the emulator; every write must stay in the program's own RAM."""
    import tittle_emu
    from unicorn import UC_HOOK_MEM_WRITE
    bad = []

    class Checked(tittle_emu.CubeProgram):
        def _reset(self):
            def w(mu, acc, addr, size, val, ud):
                if not (0x2000D800 <= addr < 0x2000EB48 or addr >= 0x2003E000):
                    bad.append(hex(addr))
            self.mu.hook_add(UC_HOOK_MEM_WRITE, w)
            super()._reset()
    p = Checked(blob, max_steps=5_000_000)
    shown = 0
    lit = 0
    for _ in range(ticks):
        for f in p.tick():
            shown += 1
            lit = max(lit, sum(1 for i in range(512) if any(f[i * 3:i * 3 + 3])))
    if bad:
        raise RuntimeError(f"writes outside the program's RAM: {sorted(set(bad))[:5]}")
    if shown < ticks // 10 or lit == 0:
        raise RuntimeError(f"draws nothing ({shown} frames shown, {lit} voxels lit)")
    return shown, lit, p.timer


# anim_id / version the cube caches each program under. Bump the version whenever a program changes,
# or a cube that already holds the old one keeps playing it.
PRESETS = {
    "aurora":    (9101, 1, "Aurora", "Green-to-violet northern lights rippling over the top of the cube"),
    "campfire":  (9102, 1, "Campfire", "Embers and flickering flames rising from the floor, with sparks"),
    "fireflies": (9103, 1, "Fireflies", "Warm glowing dots drifting and pulsing, leaving soft trails"),
    "plasma":    (9104, 1, "Plasma Flow", "Soft rainbow plasma flowing through the whole cube"),
}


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
                      "raw_interval": 244, "group_name": "Native (Experimental)", "group_kind": "Native",
                      "raw_binary_b64": base64.b64encode(blob).decode(), "frames": 1})
    json.dump({"format": "tittle-animation-pack", "version": 1, "source": "native/ (made for Tittle by Claude and Chad)",
               "animations": anims}, open(os.path.join(out_dir, "native_presets.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
