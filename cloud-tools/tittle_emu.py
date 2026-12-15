"""Run a Tittle on-cube preset program (ET_STM32.bin, data_type 1) on this computer.

The stock moods and most emoji are small ARM Thumb programs that the cube runs itself. This module emulates
one with the Unicorn CPU emulator (pip install unicorn) and records what it draws, so the desktop app can
preview them and so new programs can be tested before they go near a real cube.

What the programs expect (worked out from the 126 stock programs):
- loaded at 0x08060000; the function at offset 0 is the entry: entry(0) = start, entry(1) = one tick.
  A Cortex-M vector table sits at offset 0x3C; its reset handler sets up the program's RAM (.data/.bss).
- every call registers two structs with the firmware: 0x08004351(state) and 0x08004371(cube).
  The firmware fills `cube` with function pointers; the program then calls them:
    +0x650 int  cube size (8)
    +0x654 set_voxel(int x, int y, int z, rgb)        rgb = r | g << 8 | b << 16
    +0x658 set_voxel_f(float x, float y, float z, rgb)
    +0x65C get_voxel(int x, int y, int z) -> rgb
    +0x660 get_voxel_f(float x, float y, float z) -> rgb
    +0x664 line(x1, y1, z1, x2, [sp] y2, z2, rgb)
    +0x678 sphere(float x, y, z, r, [sp] ?, rgb)
    +0x684 fill(rgb)          +0x690 begin()          +0x694 show()
  Program coordinates: x left->right, y bottom->top, z front->back.
- 0x08004341(6, n) arms the redraw timer (n = ticks), 0x08004331(6) returns 0 once it has run out.
- 0x08004351(state): the firmware's state struct, filled in before every call. Known fields (from the 19 clock
  and music programs): +5 hour, +6 minute, +7 second (clock faces); +8..+0x17 eight u16 sound levels, bass first,
  about 0-400 (music visualisers); +0x1D sensitivity; +0x20 intensity.
- The cube struct's function table ends at +0x694: programs keep their own globals right after it (r18 fix: the
  emulator used to write past it and wreck those, which broke Radiant, Atom, Color Ball and others).
Helpers we don't know (a handful of programs use them) return 0.
"""
import math
import struct

BLOB = 0x08060000
_STUB = 0x08008000
_RET = 0x0800F000
_FIX = (0x08004331, 0x08004341, 0x08004351, 0x08004371)


def _f(u):
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def _s(u):
    return u - (1 << 32) if u & 0x80000000 else u


class CubeProgram:
    """Emulate one program. frames() yields 1536-byte frames in program order (x*64 + y*8 + z)."""

    def __init__(self, blob, max_steps=50_000_000, inputs=None):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ_UNMAPPED, \
            UC_HOOK_MEM_WRITE_UNMAPPED
        from unicorn import arm_const as A
        self.A, self.max_steps = A, max_steps
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0x08000000, 0x100000)
        mu.mem_map(0x20000000, 0x40000)
        mu.mem_write(BLOB, bytes(blob))
        for a in _FIX + (_RET,):
            mu.mem_write(a & ~1, b"\x70\x47")                       # bx lr
        mu.mem_write(_STUB, b"\x70\x47" * 0x400)

        def unmapped(mu, acc, addr, size, val, ud):              # debug (ITM printf) and peripheral registers
            page = addr & ~0xFFF
            if page >= 0xE0000000 or 0x40000000 <= page < 0x60000000:
                mu.mem_map(page, 0x1000)
                return True
            return False
        mu.hook_add(UC_HOOK_MEM_READ_UNMAPPED | UC_HOOK_MEM_WRITE_UNMAPPED, unmapped)
        mu.hook_add(UC_HOOK_CODE, self._hook, begin=0x08004000, end=0x08009000)
        self.buf = bytearray(1536)
        self.shown = []
        self.timer = 10
        self.inputs = inputs or {}       # {"time": (h, m, s), "bands": [8 levels], "intensity": n, "sensitivity": n}
        self.insns = 0                  # rough instruction count, for how long a tick takes on the cube's 72 MHz CPU
        from unicorn import UC_HOOK_BLOCK
        mu.hook_add(UC_HOOK_BLOCK, self._count, begin=BLOB, end=BLOB + 0x40000)
        self._reset()
        self._call(0)

    def _count(self, mu, addr, size, ud):
        self.insns += max(1, size // 3)

    def _fill_state(self, addr):
        inp, mu = self.inputs, self.mu
        if "time" in inp:
            mu.mem_write(addr + 5, bytes(int(v) & 0xFF for v in inp["time"]))
        if "bands" in inp:
            mu.mem_write(addr + 8, struct.pack("<8H", *[max(0, min(65535, int(v))) for v in inp["bands"]]))
        if "sensitivity" in inp:
            mu.mem_write(addr + 0x1D, bytes([int(inp["sensitivity"]) & 0xFF]))
        if "intensity" in inp:
            mu.mem_write(addr + 0x20, bytes([int(inp["intensity"]) & 0xFF]))

    # ---- firmware side ----
    def _inb(self, x, y, z):
        return 0 <= x < 8 and 0 <= y < 8 and 0 <= z < 8

    def _set(self, x, y, z, c):
        if self._inb(x, y, z):
            i = (x * 64 + y * 8 + z) * 3
            self.buf[i:i + 3] = bytes((c & 255, (c >> 8) & 255, (c >> 16) & 255))

    def _get(self, x, y, z):
        if not self._inb(x, y, z):
            return 0
        i = (x * 64 + y * 8 + z) * 3
        return self.buf[i] | self.buf[i + 1] << 8 | self.buf[i + 2] << 16

    def _stack(self, n):
        sp = self.mu.reg_read(self.A.UC_ARM_REG_SP)
        return struct.unpack("<%dI" % n, self.mu.mem_read(sp, 4 * n))

    def _hook(self, mu, addr, size, ud):
        A = self.A
        r = [mu.reg_read(x) for x in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3)]
        if addr in (0x08004330, 0x08004340, 0x08004350, 0x08004370):
            if addr == 0x08004370:                                  # register the cube: fill in our functions
                for off in range(0x640, 0x698, 4):     # the struct ends here: programs keep globals right after it
                    mu.mem_write(r[0] + off, struct.pack("<I", (_STUB + off) | 1))
                mu.mem_write(r[0] + 0x650, struct.pack("<I", 8))
            elif addr == 0x08004350:
                self._fill_state(r[0])
            elif addr == 0x08004340 and r[0] == 6:
                self.timer = r[1]
            mu.reg_write(A.UC_ARM_REG_R0, 0)
            return
        if not (_STUB <= addr < _STUB + 0x800):
            return
        op, ret = addr - _STUB, 0
        if op == 0x654:
            self._set(_s(r[0]), _s(r[1]), _s(r[2]), r[3])
        elif op == 0x658:
            self._set(round(_f(r[0])), round(_f(r[1])), round(_f(r[2])), r[3])
        elif op == 0x65C:
            ret = self._get(_s(r[0]), _s(r[1]), _s(r[2]))
        elif op == 0x660:
            ret = self._get(round(_f(r[0])), round(_f(r[1])), round(_f(r[2])))
        elif op == 0x664:
            x1, y1, z1, x2 = (_s(v) for v in r)
            y2, z2, c = self._stack(3)
            y2, z2 = _s(y2), _s(z2)
            n = max(abs(x2 - x1), abs(y2 - y1), abs(z2 - z1), 1)
            for k in range(n + 1):
                self._set(round(x1 + (x2 - x1) * k / n), round(y1 + (y2 - y1) * k / n),
                          round(z1 + (z2 - z1) * k / n), c)
        elif op == 0x678:
            cx, cy, cz, rad = (_f(v) for v in r)
            c = self._stack(2)[1]
            for x in range(8):
                for y in range(8):
                    for z in range(8):
                        if (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2 <= rad * rad:
                            self._set(x, y, z, c)
        elif op == 0x688:                                          # guess: sine over a period (Wave, Tower, Twist, Rotate)
            v, lo, hi = _f(r[0]), _f(r[1]), _f(r[2])
            ret = struct.unpack("<I", struct.pack("<f", math.sin(2 * math.pi * (v - lo) / (hi - lo or 1))))[0]
        elif op == 0x684:
            c = r[0]
            self.buf[:] = bytes((c & 255, (c >> 8) & 255, (c >> 16) & 255)) * 512
        elif op == 0x694:
            self.shown.append(bytes(self.buf))
        mu.reg_write(A.UC_ARM_REG_R0, ret)

    # ---- program side ----
    def _reset(self):
        from unicorn import UC_HOOK_CODE, UcError
        A, mu = self.A, self.mu
        reset_vec = struct.unpack("<I", mu.mem_read(BLOB + 0x40, 4))[0]

        def stop_at_idle(mu, addr, size, ud):                     # `b .` after main() returns
            if bytes(mu.mem_read(addr, 2)) == b"\xfe\xe7":
                mu.emu_stop()
        h = mu.hook_add(UC_HOOK_CODE, stop_at_idle, begin=BLOB, end=BLOB + 0x20000)
        mu.reg_write(A.UC_ARM_REG_SP, 0x2003F000)
        mu.reg_write(A.UC_ARM_REG_LR, _RET | 1)
        try:
            mu.emu_start(reset_vec, _RET, count=500_000)
        except UcError:
            pass
        mu.hook_del(h)

    def _call(self, cmd):
        A, mu = self.A, self.mu
        mu.reg_write(A.UC_ARM_REG_SP, 0x2003F000)
        mu.reg_write(A.UC_ARM_REG_LR, _RET | 1)
        mu.reg_write(A.UC_ARM_REG_R0, cmd)
        mu.reg_write(A.UC_ARM_REG_R1, 0)
        mu.emu_start(BLOB | 1, _RET, count=self.max_steps)

    def tick(self):
        """One redraw tick. Returns the frames shown during it (usually 0 or 1)."""
        self.shown = []
        self._call(1)
        return self.shown


def program_to_app_order(frame):
    """Program order (x*64 + y*8 + z, y up, z back) -> the desktop app's z-up order (z*64 + y*8 + x)."""
    out = bytearray(1536)
    for x in range(8):
        for up in range(8):
            for depth in range(8):
                s = (x * 64 + up * 8 + depth) * 3
                d = (up * 64 + depth * 8 + x) * 3
                out[d:d + 3] = frame[s:s + 3]
    return bytes(out)


def fake_clock(t_ms, start=(10, 8, 30)):
    """A clock for previews: starts at 10:08:30 and runs."""
    secs = start[0] * 3600 + start[1] * 60 + start[2] + int(t_ms // 1000)
    return ((secs // 3600) % 24, (secs // 60) % 60, secs % 60)


def fake_music(t_ms, bpm=118):
    """Eight sound levels (bass first, 0-~400) of a made-up song: a kick on every beat, a snare on 2 and 4,
    a wandering melody in the middle and hi-hats on top, with phrases that build up and drop."""
    beat = t_ms / (60000.0 / bpm)
    ph = beat % 1.0
    bar = int(beat) % 4
    phrase = (beat / 16.0) % 1.0
    energy = 0.55 + 0.45 * math.sin(math.pi * phrase) ** 2
    kick = math.exp(-ph * 6.0)
    snare = math.exp(-ph * 9.0) if bar in (1, 3) else 0.0
    hat = math.exp(-((beat * 2) % 1.0) * 12.0)
    mel = [0.5 + 0.5 * math.sin(t_ms / 900.0 + k * 1.3) * math.sin(t_ms / 2300.0 + k) for k in range(8)]
    rnd = [((int(t_ms / 50) * 2654435761 + k * 40503) >> 7) % 100 / 100.0 for k in range(8)]
    out = []
    for k in range(8):
        v = (kick * max(0.0, 1.0 - k / 3.0) * 1.0 + snare * (0.6 if 2 <= k <= 5 else 0.2)
             + hat * (0.7 if k >= 6 else 0.0) + mel[k] * (0.45 if 2 <= k <= 6 else 0.15) + rnd[k] * 0.12)
        out.append(int(380 * energy * min(1.0, v)))
    return out


def _loop_length(frames, fps):
    """Frames before the animation repeats itself exactly (after its first second), or None."""
    n, w, s = len(frames), max(4, fps), fps
    if n < s + 2 * w:
        return None
    probe = frames[s:s + w]
    if len(set(probe)) < 2:
        return None
    for p in range(fps, n - s - w + 1):
        if frames[s + p:s + p + w] == probe:
            return p
    return None


def tick_ms(timer, insns, shows):
    """How long one tick takes on the real cube (r19 timing model).
    The timer counts in 10 ms steps and runs while the program computes; every frame shown costs another 10 ms.
    Fitted to two observations on a real cube (r18 previews: Fairies, timer 1 with 2 frames a tick, looked 25 %
    slow; Aurora, timer 3, looked 2x fast). About 50 000 instructions per ms."""
    return max(10.0 * timer, insns / 50000.0, 1.0) + SHOW_MS * shows


SHOW_MS = 10.0


def preview(blob, seconds=20.0, fps=20, kind=None, time_budget=300.0):
    """Frames (app order) for a preview at `fps` and the frame time in ms (timing: tick_ms()).
    kind "clock" feeds a running clock, "music" a made-up song. Stops early at an exact loop."""
    import time
    t0 = time.time()
    inputs = {"intensity": 255, "sensitivity": 50}
    if kind == "clock":
        inputs["time"] = fake_clock(0)
    elif kind == "music":
        inputs["bands"] = fake_music(0)
    prog = CubeProgram(blob, max_steps=60_000_000, inputs=inputs)
    want = int(seconds * fps)
    frames, t_ms, next_ms, last = [], 0.0, 0.0, bytes(1536)
    events = []
    while len(frames) < want and time.time() - t0 < time_budget:
        if kind == "clock":
            inputs["time"] = fake_clock(t_ms)
        elif kind == "music":
            inputs["bands"] = fake_music(t_ms)
        prog.insns = 0
        shown = prog.tick()
        cost = tick_ms(prog.timer, prog.insns, len(shown))
        for k, f in enumerate(shown):
            events.append((t_ms + (k + 1) * cost / len(shown), f))
        t_ms += cost
        while events and events[0][0] <= next_ms:
            last = events.pop(0)[1]
        while next_ms <= t_ms and len(frames) < want:
            while events and events[0][0] <= next_ms:
                last = events.pop(0)[1]
            frames.append(program_to_app_order(last))
            next_ms += 1000.0 / fps
    if kind is None:
        p = _loop_length(frames, fps)
        if p:
            frames = frames[fps:fps + p]
    return frames, int(round(1000 / fps))
