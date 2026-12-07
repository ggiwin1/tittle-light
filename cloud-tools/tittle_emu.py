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

    def __init__(self, blob, max_steps=50_000_000):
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
        self._reset()
        self._call(0)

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
                for off in range(0x640, 0x700, 4):
                    mu.mem_write(r[0] + off, struct.pack("<I", (_STUB + off) | 1))
                mu.mem_write(r[0] + 0x650, struct.pack("<I", 8))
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


def preview(blob, seconds=6.0, fps=25, min_tick_ms=10, max_ticks=4000, time_budget=90.0):
    """Frames (app order) for a preview at `fps`, assuming the cube redraws every max(timer, min_tick_ms) ms.
    Returns (frames, frame_ms)."""
    import time
    t0 = time.time()
    prog = CubeProgram(blob, max_steps=5_000_000)
    want = int(seconds * fps)
    frames, t_ms, next_ms, last = [], 0.0, 0.0, bytes(1536)
    ticks = 0
    while len(frames) < want and ticks < max_ticks and time.time() - t0 < time_budget:
        for f in prog.tick():
            last = f
        ticks += 1
        t_ms += max(prog.timer, min_tick_ms)
        while t_ms >= next_ms and len(frames) < want:
            frames.append(program_to_app_order(last))
            next_ms += 1000.0 / fps
    return frames, int(round(1000 / fps))
