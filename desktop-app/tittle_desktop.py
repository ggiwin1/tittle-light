"""
================================================================================
Tittle Light Desktop Control Center (Windows Native App)
Reverse-Engineered for SPIN-R LTD / Clarity Labs 8x8x8 RGB Wi-Fi Cube
================================================================================
Fixes & Enhancements:
- Single-socket persistent connection for Header + 3D Frame Chunks (0x21, 0x22, 0x23)
- Resolves "Data Not Ready" (01 01) handshake: automatically uploads animation frames
- Cube loops uploaded 3D animations automatically in hardware
- Safe 0..255 byte clamping on all procedural math generators
- Includes: Solid Lamp, Official Presets, Fairies 2.0, Novel 3D Presets, 3D Clock, Music Visualizer
- Real-time Raw Hex Debug Packet Inspector
- Custom animation import/export: JSON (Export/Import) and MagicaVoxel .vox (Import)
- Local 3D preview of the current animation, raw hex sender, Status / Mode queries
================================================================================

Run:
    python tittle_desktop.py                # auto-discovers the cube on start
    python tittle_desktop.py --ip 192.168.1.42

Protocol summary (TCP 9999, every packet ends with 0D 0A):
    0x10 solid colour / off      0x34 clock      0x41 music visualiser
    0x50 mood animation header   0x90 paint (custom 3D) header
    0x60 01 00 status query      0x70 05 query playing mode
    0x70 04 IP[4] UDP discovery broadcast to port 10000
Frames are 512 voxels x RGB = 1536 bytes, voxel index = z*64 + y*8 + x
(x left->right, y front->back, z bottom->top). Each frame is sent as three
chunks 0x21 / 0x22 / 0x23 [frameHi, frameLo] + payload + 0D 0A on the same
socket as the header, after the cube answers "data not ready" (byte 4 = 01).

Custom animation file format (.json), written by "Export JSON":
    {
      "format": "tittle-animation",
      "version": 1,
      "name": "My animation",
      "interval_ms": 100,
      "intensity": 255,
      "opcode": "0x90",                  # "0x90" paint or "0x50" mood header
      "voxel_index": "z*64 + y*8 + x",
      "encoding": "hex",
      "frames": ["<3072 hex chars = 1536 bytes>", ...]
    }
"Import JSON" is lenient. Each entry of "frames" may be any of:
    - a hex string of 1536 bytes (spaces allowed)
    - a flat list of 1536 ints (R0, G0, B0, R1, ...)
    - a list of 512 [r, g, b] triples
    - a sparse voxel list, either [[x, y, z, r, g, b], ...] or
      [{"x": 0, "y": 0, "z": 0, "color": "#ff8800"}, ...] (or r/g/b keys),
      optionally wrapped as {"voxels": [...]}
Frame strings may also be base64, and "intervalMs" is accepted for "interval_ms",
so files from the web voxel editor (.tittle.json) import directly. The top level
may also be just the list of frames.

"Import JSON / BIN" also reads .bin wire dumps: the 18-byte 0x90/0x50 header
followed by the 0x21/0x22/0x23 chunks for every frame.

"Import VOX" reads MagicaVoxel .vox files. Every model in the file becomes one
frame (a multi-model file plays as an animation). Voxels outside 8x8x8 are
cropped. MagicaVoxel's z axis is up, the same as the cube.
"""

import sys
import os
import re
import json
import time
import math
import queue
import random
import socket
import struct
import zlib
import argparse
import base64
import threading
from datetime import datetime, timedelta
import colorsys
import sqlite3
from concurrent.futures import ThreadPoolExecutor

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, colorchooser, filedialog
except ImportError:  # lets the protocol / file code be imported without a display
    tk = None

if tk is not None and sys.platform == "darwin":
    class _FlatButton(tk.Label):
        """macOS draws tk.Button in its own style and ignores the background colour, so the app's white text sat on
        white buttons (r18). On a Mac every button is this instead: a label that looks and clicks like a button."""
        _DROP = ("command", "default", "overrelief", "repeatdelay", "repeatinterval")

        def __init__(self, master=None, cnf=None, **kw):
            cnf = dict(cnf or {}, **kw)
            self._command = cnf.get("command")
            for k in self._DROP:
                cnf.pop(k, None)
            cnf.setdefault("cursor", "hand2")
            cnf.setdefault("bg", "#334155")
            cnf.setdefault("fg", "white")
            cnf.setdefault("padx", 8)
            cnf.setdefault("pady", 3)
            super().__init__(master, **cnf)
            self._base_bg = cnf.get("bg") or cnf.get("background")
            self._pressed = False
            self.bind("<ButtonPress-1>", self._press, add="+")
            self.bind("<ButtonRelease-1>", self._release, add="+")
            self.bind("<Enter>", lambda e: self._shade(True), add="+")
            self.bind("<Leave>", lambda e: (self._shade(False), setattr(self, "_pressed", False)), add="+")

        def _shade(self, on):
            try:
                if str(super().cget("state")) == "disabled" or not self._base_bg:
                    return
                if on:
                    r, g, b = (v // 256 for v in self.winfo_rgb(self._base_bg))
                    super().configure(bg="#%02x%02x%02x" % (min(255, r + 24), min(255, g + 24), min(255, b + 24)))
                else:
                    super().configure(bg=self._base_bg)
            except Exception:
                pass

        def _press(self, _e):
            self._pressed = True

        def _release(self, e):
            inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
            if self._pressed and inside:
                self.invoke()
            self._pressed = False

        def invoke(self):
            if str(super().cget("state")) != "disabled" and self._command:
                return self._command()

        def flash(self):
            pass

        def configure(self, cnf=None, **kw):
            cnf = dict(cnf or {}, **kw)
            if "command" in cnf:
                self._command = cnf["command"]
            for k in self._DROP:
                cnf.pop(k, None)
            if "bg" in cnf or "background" in cnf:
                self._base_bg = cnf.get("bg") or cnf.get("background")
            return super().configure(cnf) if cnf else super().configure()

        config = configure

        def cget(self, key):
            return self._command if key == "command" else super().cget(key)

        __getitem__ = cget

        def __setitem__(self, key, value):
            self.configure({key: value})

    tk.Button = _FlatButton

if getattr(sys, "frozen", False):   # packaged .exe / .app: keep settings in the user's home folder
    CONFIG_FILE = os.path.join(os.path.expanduser("~"), ".tittle_light_config.json")
else:
    CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tittle_config.json")

APP_VERSION = "2026.12.15-r19"
FRAME_BYTES = 512 * 3
LED_GAMMA = [0] + [max(24, int(round(255 * (v / 255) ** 0.45))) for v in range(1, 256)]   # preview only
OPCODE_PAINT = 0x90
OPCODE_MOOD = 0x50


def read_config(path=None):
    try:
        with open(path or CONFIG_FILE, "r") as f:
            return json.load(f)
    except Exception:
        return {}


def update_config(path=None, **values):
    cfg = read_config(path)
    cfg.update(values)
    try:
        with open(path or CONFIG_FILE, "w") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


def clamp(v):
    """Ensures value is an integer strictly within valid byte range 0..255."""
    return max(0, min(255, int(v)))


def voxel_index(x, y, z):
    return (z * 64) + (y * 8) + x


def hexdump(data):
    return " ".join(f"{b:02X}" for b in data)


def is_cached_ack(resp):
    """True when the cube says it already has this animation and starts playing it.
    The official app treats byte 3 == 0 as 'OK' and byte 4 == 1 as 'data not ready' for every
    animation type. (Older versions of this app only accepted 00 00 20 ..., so paint uploads the cube
    already had were sent again in full.)"""
    return bool(resp) and len(resp) > 5 and resp[0] == 0x00 and resp[3] == 0x00 and resp[4] != 0x01


def is_data_not_ready(resp):
    return bool(resp) and len(resp) > 5 and resp[4] == 0x01


# ─── Orientation ───
# Everything in this app (presets, clock, previews, JSON/VOX files, the web editor) uses
# x = left→right, y = front→back, z = bottom→top, index z*64 + y*8 + x.
# The real cube showed that the cube's own order is different: its slowest axis runs front→back and
# the middle axis is vertical. Frames are converted only at the wire (to_device / from_device), and the
# Debug tab has a test pattern plus flip/mirror switches in case a cube is wired differently.
ORIENTATION = {"layout": "upright", "flip_v": False, "mirror_x": False, "tilt": 0, "turn": 0}
_PERM_CACHE = {}


def _orient_xyz(x, y, z, tilt, turn, mirror):
    """User orientation on top of the base mapping: mirror left/right, tilt forward around the
    left-right axis, then turn around the vertical axis, each in 90-degree steps."""
    cx, cy, cz = x - 3.5, y - 3.5, z - 3.5
    if mirror:
        cx = -cx
    for _ in range((tilt // 90) % 4):          # tilt forward: the top goes to the front
        cy, cz = -cz, cy
    for _ in range((turn // 90) % 4):          # turn clockwise seen from above
        cx, cy = cy, -cx
    return int(round(cx + 3.5)), int(round(cy + 3.5)), int(round(cz + 3.5))


def _device_perm():
    key = (ORIENTATION.get("layout"), bool(ORIENTATION.get("flip_v")), bool(ORIENTATION.get("mirror_x")),
           int(ORIENTATION.get("tilt", 0)), int(ORIENTATION.get("turn", 0)))
    if key not in _PERM_CACHE:
        perm = []
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    xx, yy, zz = _orient_xyz(x, y, z, key[3], key[4], key[2])
                    if key[0] == "legacy":
                        v = 7 - zz if key[1] else zz
                        perm.append(v * 64 + yy * 8 + xx)      # the old (r5 and earlier) layout
                    else:
                        # Real cube (r6-r8 tests): front->back slowest, then height counted from the TOP, then x.
                        v = zz if key[1] else 7 - zz
                        perm.append(yy * 64 + v * 8 + xx)
        _PERM_CACHE[key] = perm
    return _PERM_CACHE[key]


def to_device(frame):
    """App (z-up) frame -> the byte order the cube expects."""
    perm, out = _device_perm(), bytearray(FRAME_BYTES)
    for li, di in enumerate(perm):
        out[di * 3:di * 3 + 3] = frame[li * 3:li * 3 + 3]
    return out


def from_device(frame):
    """Frame in the cube's byte order (tittle.db, .bin dumps) -> app (z-up) frame."""
    perm, out = _device_perm(), bytearray(FRAME_BYTES)
    for li, di in enumerate(perm):
        out[li * 3:li * 3 + 3] = frame[di * 3:di * 3 + 3]
    return out


def frame_chunks(frame_buf, frame_idx):
    """Split one 1536-byte frame into the three 0x21/0x22/0x23 packets."""
    hi, lo = (frame_idx >> 8) & 0xFF, frame_idx & 0xFF
    crlf = bytes([0x0D, 0x0A])
    return [
        bytes([0x21, hi, lo]) + bytes(frame_buf[0:510]) + crlf,      # LEDs 0..169
        bytes([0x22, hi, lo]) + bytes(frame_buf[510:1020]) + crlf,   # LEDs 170..339
        bytes([0x23, hi, lo]) + bytes(frame_buf[1020:1536]) + crlf,  # LEDs 340..511
    ]


def normalize_frame(raw_buf):
    frame = bytearray(clamp(b) for b in raw_buf[:FRAME_BYTES])
    if len(frame) < FRAME_BYTES:
        frame.extend(b"\x00" * (FRAME_BYTES - len(frame)))
    return frame


def rle_decompress(data):
    """BCL RLE decoder (Marcus Geelnard's Basic Compression Library), which the app's encoder
    targets: a long run is stored as count-1 and expands to count+1 copies of the symbol.
    (The decompiled Java uncompressData uses '< count', which disagrees with the app's own encoder.)"""
    data = bytes(data)
    if not data:
        return b""
    marker, out, pos = data[0], bytearray(), 1
    while pos < len(data):
        sym = data[pos]; pos += 1
        if sym != marker:
            out.append(sym)
            continue
        count = data[pos]; pos += 1
        if count <= 2:
            out.extend([marker] * (count + 1))
        else:
            if count & 0x80:
                count = ((count & 0x7F) << 8) + data[pos]; pos += 1
            out.extend([data[pos]] * (count + 1)); pos += 1
    return bytes(out)


def rle_compress(data):
    """BCL-style RLE, byte-compatible with the app's CompressUtil.encodeRepeatingByte:
    [marker] + stream; runs over 3 become marker, count-1 (15-bit), symbol."""
    data = bytes(data)
    counts = [0] * 256
    for b in data:
        counts[b] += 1
    marker = counts.index(min(counts))
    out = bytearray([marker])

    def count_bytes(n):
        return bytes([n]) if n < 128 else bytes([0x80 | (n >> 8), n & 0xFF])

    i = 0
    while i < len(data):
        sym, run = data[i], 1
        while i + run < len(data) and data[i + run] == sym and run < 0x8000:
            run += 1
        if sym == marker:
            out += bytes([marker, run - 1]) if run <= 3 else bytes([marker]) + count_bytes(run - 1) + bytes([marker])
        elif run <= 3:
            out += bytes([sym]) * run
        else:
            out += bytes([marker]) + count_bytes(run - 1) + bytes([sym])
        i += run
    return bytes(out)


def compressed_packets(frames):
    """Firmware 2.5+ upload format (AnimationBinaryFrameHolder): every frame RLE-compressed
    and followed by FF FF FF FF, the whole stream cut into 512-byte 0x25 packets."""
    stream = b"".join(rle_compress(f) + b"\xff\xff\xff\xff" for f in frames)
    total = (len(stream) + 511) // 512
    checksum = sum(stream) & 0xFF          # the app checksums the whole stream, not each packet
    packets = []
    for i in range(total):
        payload = stream[i * 512:(i + 1) * 512]
        packets.append(bytes([0x25, total >> 8, total & 0xFF, i >> 8, i & 0xFF,
                              len(payload) >> 8, len(payload) & 0xFF]) + payload +
                       bytes([checksum, 0x0D, 0x0A]))
    return packets


def binary_packets(blob):
    """0x24 packets (AnimationBinaryHolder) for an animation stored as one binary blob."""
    total = (len(blob) + 511) // 512
    packets = []
    for i in range(total):
        payload = blob[i * 512:(i + 1) * 512]
        packets.append(bytes([0x24, total >> 8, total & 0xFF, i >> 8, i & 0xFF,
                              len(payload) >> 8, len(payload) & 0xFF]) + payload +
                       bytes([sum(payload) & 0xFF, 0x0D, 0x0A]))
    return packets


def frames_from_blob(blob):
    """Try to turn an app binary blob (compressed frames separated by FF FF FF FF) into frames."""
    frames = []
    for part in bytes(blob).split(b"\xff\xff\xff\xff"):
        if not part:
            continue
        raw = rle_decompress(part)
        if len(raw) != FRAME_BYTES:
            return None
        frames.append(bytearray(raw))
    return frames or None


MODE_NAMES = {0x10: "Lamp", 0x20: "Emoji", 0x90: "Paint", 0x30: "Clock", 0x34: "Clock", 0x40: "Music", 0x41: "Music", 0x50: "Mood"}
EVERY_DAY = 0x7F   # all seven weekday bits, as the app sends when every day is ticked


def content_anim_id(frames):
    """Animation ID derived from the frame data, so an edited animation never
    collides with a stale copy the cube has cached under the same ID."""
    crc = 0
    for f in frames:
        crc = zlib.crc32(bytes(f), crc)
    return (crc & 0x7FFFFFFF) or 1


class TittleClient:
    TCP_PORT = 9999
    UDP_DISCOVERY_PORT = 10000

    def __init__(self, log_callback=None, status_callback=None, config_file=CONFIG_FILE):
        self.ip = None
        self.is_connected = False
        self.config_file = config_file
        self.log_callback = log_callback or (lambda msg: None)
        self.status_callback = status_callback or (lambda status, color: None)
        self.active_worker = None
        self.stop_flag = threading.Event()
        self.lock = threading.Lock()
        self.fw_version = None          # (high, low) from the 60 02 status reply
        self.last_action = None         # (method name, args, kwargs) of the last thing shown on the cube
        self.on_user_action = None      # called with (method, args) whenever something new is shown
        self.last_on_action = None      # the last thing shown that wasn't "off" (for the tray's On)
        self.last_anim_id = None        # ID of the animation this app last started (to spot schedule-started ones)
        self.on_played = None           # called with (name, anim_id, version, opcode) when an animation is started
        # "chunks" (0x21-0x23) is what worked on the real cube in the first real test (2026-11-08).
        # "compressed" (0x25) is what the official app uses on firmware 2.5+; "auto" follows the app's rule.
        self.upload_format = read_config(config_file).get("upload_format", "chunks")
        self.load_saved_ip()

    def log(self, text):
        timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.log_callback(f"[{timestamp}] {text}")

    def _tx(self, s, data):
        self.log(f"TX ──▶ {hexdump(data[:24])}{' …' if len(data) > 24 else ''} ({len(data)} bytes)")
        s.sendall(data)

    def _rx(self, s, size=64, quiet=False):
        try:
            data = s.recv(size)
        except socket.timeout:
            if not quiet:
                self.log("RX ◀── [No response / timeout]")
            return None
        if data and not quiet:
            self.log(f"RX ◀── {hexdump(data)}")
        return data

    def load_saved_ip(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f:
                    cfg = json.load(f)
                    self.ip = cfg.get("last_ip")
            except Exception:
                pass

    def save_ip(self, ip):
        self.ip = ip
        update_config(self.config_file, last_ip=ip, last_seen=datetime.now().isoformat())

    @staticmethod
    def get_local_ip():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        except Exception:
            return "127.0.0.1"
        finally:
            s.close()

    def _set_connected(self, ip):
        self.ip = ip
        self.save_ip(ip)
        self.is_connected = True
        self.status_callback(f"Connected to {self.ip}", "#10b981")

    def sniff_and_connect(self, forced_ip=None):
        self.status_callback("Searching for Tittle Light on local network...", "#f59e0b")

        if forced_ip and forced_ip.strip():
            target = forced_ip.strip()
            self.log(f"Attempting manual IP: {target}...")
            if self.test_ip(target):
                self._set_connected(target)
                self.log(f"[+] Connected to manual IP {target}")
                return True
            self.log(f"[-] No answer from {target}, falling back to auto-discovery")

        if self.ip:
            self.log(f"[Tier 1] Checking cached IP: {self.ip}...")
            if self.test_ip(self.ip):
                self._set_connected(self.ip)
                self.log(f"[Tier 1] Successfully reconnected to cached IP {self.ip}")
                return True

        self.log("[Tier 2] Broadcasting UDP discovery ping to 255.255.255.255:10000...")
        discovered_ip = self._udp_broadcast_discover(timeout=3)
        if discovered_ip and self.test_ip(discovered_ip):
            self._set_connected(discovered_ip)
            self.log(f"[Tier 2] Discovered via UDP broadcast at {self.ip}")
            return True

        self.log("[Tier 3] Sniffing local subnet for Tittle Light port 9999...")
        sniffed_ip = self._subnet_port_sniffer()
        if sniffed_ip:
            self._set_connected(sniffed_ip)
            self.log(f"[Tier 3] Found via subnet port sniffer at {self.ip}")
            return True

        self.is_connected = False
        self.status_callback("Light not found (Ensure it is powered on & on same Wi-Fi)", "#ef4444")
        self.log("[-] Light not found. If this is a brand new light, connect it to your Wi-Fi first.")
        self.log("    Tier 4: type the cube's IP (see your router's client list) and press Connect.")
        return False

    def test_ip(self, ip, timeout=1.5):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect((ip, self.TCP_PORT))
            s.send(bytes([0x60, 0x01, 0x00, 0x0D, 0x0A]))
            res = s.recv(32)
            s.close()
            return res is not None and len(res) > 0
        except Exception:
            return False

    def _udp_broadcast_discover(self, timeout=3):
        local_ip = self.get_local_ip()
        parts = [int(p) for p in local_ip.split(".")]
        if len(parts) != 4:
            return None

        tcp_server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp_server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            tcp_server.bind(("0.0.0.0", self.TCP_PORT))
            tcp_server.listen(1)
            tcp_server.settimeout(timeout)

            pkt = bytes([0x70, 0x04, parts[0], parts[1], parts[2], parts[3], 0x0D, 0x0A])
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            udp.sendto(pkt, ("255.255.255.255", self.UDP_DISCOVERY_PORT))
            udp.close()

            client_sock, addr = tcp_server.accept()
            client_sock.settimeout(1.0)
            try:
                client_sock.recv(128)
            except Exception:
                pass
            client_sock.close()
            return addr[0]
        except Exception:
            return None
        finally:
            tcp_server.close()

    def _subnet_port_sniffer(self):
        local_ip = self.get_local_ip()
        prefix = ".".join(local_ip.split(".")[:3])
        found_ip = []

        def probe(host_num):
            ip = f"{prefix}.{host_num}"
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(0.25)
                res = s.connect_ex((ip, self.TCP_PORT))
                if res == 0:
                    s.send(bytes([0x60, 0x01, 0x00, 0x0D, 0x0A]))
                    resp = s.recv(16)
                    if resp:
                        found_ip.append(ip)
                s.close()
            except Exception:
                pass

        with ThreadPoolExecutor(max_workers=30) as executor:
            executor.map(probe, range(1, 255))

        return found_ip[0] if found_ip else None

    def wake_cube(self, test=False):
        """During a scheduled off period the cube stops answering (connections time out). Try to get it back:
        the discovery packet (which also finds it if its IP changed), then keep trying to connect for ~15 s."""
        if not self.ip:
            return False
        self.log("[*] " + ("Wake test: " if test else "No answer from the cube. It may be in a scheduled off period; ")
                 + "trying to wake it…")
        self.status_callback("Waking the cube…", "#3b82f6")
        started = time.time()
        try:
            parts = [int(p) for p in self.get_local_ip().split(".")]
            pkt = bytes([0x70, 0x04] + parts + [0x0D, 0x0A])
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            u.sendto(pkt, (self.ip, self.UDP_DISCOVERY_PORT))
            u.close()
            self.log(f"TX ──▶ UDP {hexdump(pkt)} to {self.ip}:{self.UDP_DISCOVERY_PORT}")
        except Exception as e:
            self.log(f"[i] UDP to the cube failed: {e}")
        found = self._udp_broadcast_discover(timeout=3)
        if found:
            self.log(f"[+] The cube answered the discovery broadcast from {found} after {time.time() - started:.1f} s")
            if found != self.ip:
                self.log(f"[!] The cube's address changed from {self.ip} to {found}; using the new one.")
                self.ip = found
                self.save_ip(found)
        else:
            self.log("[-] No answer to the discovery broadcast")
        attempt = 0
        while time.time() - started < 18:
            attempt += 1
            t0 = time.time()
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(5)
                s.connect((self.ip, self.TCP_PORT))
                self.log(f"[+] Connected on attempt {attempt}, {time.time() - started:.1f} s after the first try")
                self._tx(s, bytes([0x60, 0x01, 0x00, 0x0D, 0x0A]))
                s.settimeout(6)
                r = self._rx(s, 64)
                s.close()
                self.log("[+] The cube is awake and answering." if r else
                         "[i] The cube accepted the connection but didn't answer the status question.")
                return True
            except Exception as e:
                self.log(f"[-] Connect attempt {attempt}: {e}")
                time.sleep(max(0.0, 1.0 - (time.time() - t0)))
        self.log("[-] Couldn't wake the cube. If it's in a scheduled off period, press 🔍 Debug → 🧪 Wake test "
                 "and send the log to Chad.")
        self.status_callback("The cube isn't answering (scheduled off?)", "#f59e0b")
        return False

    def send_packet(self, packet_bytes, expect_response=True, _retry=True):
        if not self.ip:
            self.log("[ERROR] Cannot send packet: No IP address configured.")
            return None

        self.stop_current_action()

        with self.lock:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(3.0)
                s.connect((self.ip, self.TCP_PORT))
                self._tx(s, packet_bytes)
                response = self._rx(s, 128) if expect_response else None
                s.close()
                self.is_connected = True
                self.status_callback(f"Connected to {self.ip}", "#10b981")
                return response
            except Exception as e:          # can't connect: the cube may be in a scheduled off period
                failed = str(e)
        if _retry and self.wake_cube():
            return self.send_packet(packet_bytes, expect_response, _retry=False)
        self.log(f"[ERROR] Socket communication failed: {failed}")
        self.is_connected = False
        self.status_callback("Connection lost", "#ef4444")
        return None

    def _note_cached(self, anim_id):
        """Remember (in the config file) which animation IDs the cube has confirmed, across app sessions."""
        try:
            cache = read_config(self.config_file).get("cube_cache", {})
            cache[str(anim_id)] = datetime.now().strftime("%Y-%m-%d %H:%M")
            if len(cache) > 300:
                cache = dict(sorted(cache.items(), key=lambda kv: kv[1])[-300:])
            update_config(self.config_file, cube_cache=cache)
        except Exception:
            pass

    def peek_mode(self, timeout=1.5):
        """Quietly ask what the cube is showing (70 05): no wake-up, no log spam, skipped if the app is busy."""
        if not self.ip or not self.lock.acquire(blocking=False):
            return False
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(timeout)
            s.connect((self.ip, self.TCP_PORT))
            s.sendall(bytes([0x70, 0x05, 0x0D, 0x0A]))
            resp = s.recv(64)
            s.close()
        except Exception:
            return None
        finally:
            self.lock.release()
        if resp and len(resp) >= 12 and resp[0] == 0x70 and resp[1] == 0x05:
            return {"mode": resp[2], "mode_name": MODE_NAMES.get(resp[2], f"0x{resp[2]:02X}"),
                    "anim_id": int.from_bytes(bytes(resp[6:10]), "big"), "version": resp[10] or 1,
                    "intensity": resp[11], "raw": bytes(resp)}
        return None

    def _remember(self, method, *args, **kwargs):
        self.last_action = (method, args, kwargs)
        if method == "play_stored":
            self.last_anim_id = args[0]
        elif method in ("sync_clock", "set_music_mode"):
            self.last_anim_id = args[0]
        elif method != "upload_frames":
            self.last_anim_id = None
        if not (method == "set_solid_color" and (not any(args[:3]) or (len(args) > 3 and not args[3]))):
            self.last_on_action = self.last_action
        if self.on_user_action:
            try:
                self.on_user_action(method, args)
            except Exception:
                pass

    def _played(self, name, anim_id, version, opcode):
        if self.on_played and anim_id is not None:
            try:
                self.on_played(name, anim_id, version, opcode)
            except Exception:
                pass

    def restore_last(self):
        """Replay whatever was last shown (used after the pizza easter egg)."""
        if not self.last_action:
            return False
        method, args, kwargs = self.last_action
        getattr(self, method)(*args, **kwargs)
        return True

    def set_solid_color(self, r, g, b, intensity=255):
        self._remember("set_solid_color", r, g, b, intensity)
        pkt = bytes([0x10, clamp(r), clamp(g), clamp(b), clamp(intensity), 0x0D, 0x0A])
        return self.send_packet(pkt)

    def turn_off(self):
        return self.set_solid_color(0, 0, 0, 0)

    def _parse_status(self, resp):
        """60 reply: [1]/[2] = firmware version (as the app reads it), device name from byte 6 to the first 00."""
        if resp and len(resp) > 3 and resp[0] == 0x60:
            self.fw_version = (resp[1], resp[2])
            name = bytes(resp[6:]).split(b"\x00")[0].decode("ascii", "replace") if len(resp) > 6 else ""
            self.log(f"[+] Firmware {resp[1]}.{resp[2]}" + (f", device name '{name}'" if name else "") +
                     f" -> uploads use the {'compressed 0x25' if self.fw_version >= (2, 5) else 'raw 0x21-0x23'} format")
            return True
        return False

    def query_status(self):
        resp = self.send_packet(bytes([0x60, 0x01, 0x00, 0x0D, 0x0A]))
        self._parse_status(resp)
        return resp

    def _probe_version(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2.0)
            s.connect((self.ip, self.TCP_PORT))
            s.sendall(bytes([0x60, 0x01, 0x00, 0x0D, 0x0A]))
            resp = s.recv(64)
            s.close()
            self._parse_status(resp)
        except Exception:
            pass

    def pick_upload_format(self):
        """Same rule as the official app: raw chunks only for firmware older than 2.5."""
        if self.upload_format in ("compressed", "chunks"):
            return self.upload_format
        if self.fw_version is None:
            self._probe_version()
        if self.fw_version is not None and self.fw_version < (2, 5):
            return "chunks"
        return "compressed"

    def query_mode(self):
        """70 05: reply [70 05 mode ? ? ? id(4) ? intensity ...] tells what the cube is playing."""
        resp = self.send_packet(bytes([0x70, 0x05, 0x0D, 0x0A]))
        if resp and len(resp) >= 12 and resp[0] == 0x70 and resp[1] == 0x05:
            info = {"mode": resp[2], "mode_name": MODE_NAMES.get(resp[2], f"0x{resp[2]:02X}"),
                    "anim_id": int.from_bytes(bytes(resp[6:10]), "big"), "intensity": resp[11],
                    "raw": bytes(resp)}
            self.log(f"[+] Cube is in {info['mode_name']} mode, animation ID {info['anim_id']}, "
                     f"intensity {info['intensity']} (byte 10 = {resp[10]}, maybe the version)")
            return info
        return None

    def stop_current_action(self):
        if self.active_worker and self.active_worker.is_alive() \
                and self.active_worker is not threading.current_thread():
            self.stop_flag.set()
            self.active_worker.join(timeout=1.0)
        self.stop_flag.clear()

    @staticmethod
    def interval_byte(opcode, interval_ms):
        if opcode == OPCODE_PAINT:
            return max(1, min(255, interval_ms // 8))    # 8 ms units (app: time_interval / 8)
        return max(1, min(255, interval_ms // 10))       # 10 ms units (Gemini's reading for 0x50)

    @staticmethod
    def build_anim_header(opcode, num_frames, interval_ms, anim_id, intensity, version=1, raw_interval=None, sf_opt=0):
        id_bytes = [(anim_id >> 24) & 0xFF, (anim_id >> 16) & 0xFF, (anim_id >> 8) & 0xFF, anim_id & 0xFF]
        nf = [(num_frames >> 8) & 0xFF, num_frames & 0xFF]
        interval_param = (raw_interval & 0xFF) if raw_interval is not None \
            else TittleClient.interval_byte(opcode, interval_ms)
        opt = (sf_opt & 0xFF) if opcode == OPCODE_PAINT else 0
        return bytes([opcode & 0xFF] + nf + [interval_param] + id_bytes +
                     [version & 0xFF, clamp(intensity), opt, 0, 0, 0, 0, 0, 0x0D, 0x0A])

    def _stream_frames(self, s, frames, fmt, name, raw_binary=None, progress=True):
        """Send animation data on an open socket after the cube said 'data not ready'."""
        if frames and not raw_binary:
            frames = [to_device(normalize_frame(f)) for f in frames]
        if raw_binary:
            packets, label = binary_packets(raw_binary), "0x24 binary"
        elif fmt == "compressed":
            packets, label = compressed_packets(frames), "0x25 compressed"
        else:
            packets, label = [c for i, f in enumerate(frames) for c in frame_chunks(f, i)], "0x21-0x23 chunk"
        self.log(f"[*] Streaming {len(packets)} {label} packets for '{name}'")
        s.settimeout(1.0)
        started, silent = time.time(), 0
        for i, pkt in enumerate(packets):
            if self.stop_flag.is_set():
                self.log(f"[!] Upload of '{name}' cancelled.")
                return False
            if i < 3 or i == len(packets) - 1:
                self._tx(s, pkt)
                reply = self._rx(s, 32)
            else:
                s.sendall(pkt)
                reply = self._rx(s, 32, quiet=True)
            if reply is None:
                silent += 1
                if silent == 3:      # the cube is not answering each packet: stop waiting a full second each
                    self.log("[i] The cube is not replying to each packet, sending the rest without waiting.")
                    s.settimeout(0.03)
            else:
                silent = 0
            if pkt[0] in (0x24, 0x25):
                time.sleep(0.05)              # the app waits 50 ms between binary packets
            if progress:
                pct = int((i + 1) / len(packets) * 100)
                self.status_callback(f"Loading '{name}' ({pct}%)...", "#3b82f6")
        self.log(f"[i] Sent {len(frames)} frames in {time.time() - started:.1f} s")
        return True

    def upload_frames(self, name, frames, interval_ms=100, intensity=255, anim_id=None, opcode=OPCODE_PAINT,
                      version=1, raw_interval=None, raw_binary=None, remember=True, on_done=None):
        """Upload pre-rendered frames (list of 1536-byte buffers) and start them looping."""
        if remember:
            self._remember("upload_frames", name, frames, interval_ms, intensity, anim_id, opcode,
                           version, raw_interval, raw_binary)
        self.stop_current_action()
        if not self.ip:
            self.log("[ERROR] Cannot upload: No IP configured.")
            return
        frames = [normalize_frame(f) for f in frames]
        if not frames:
            self.log("[ERROR] Nothing to upload: animation has no frames.")
            return
        num_frames = len(frames)
        if anim_id is None:      # hash what the cube will store, so a change of orientation gets a new ID
            anim_id = content_anim_id([to_device(f) for f in frames]) if not raw_binary else content_anim_id(frames)
        if remember:
            self.last_anim_id = anim_id
            self._played(name, anim_id, version, opcode)

        def _worker(retry=True):
            failed = []
            self.log(f"[*] Connecting to {self.ip} to upload '{name}' "
                     f"({num_frames} frames @ {interval_ms}ms, ID {anim_id}, version {version})...")
            self.status_callback(f"Loading '{name}' (0%)...", "#3b82f6")

            with self.lock:
                try:
                    fmt = self.pick_upload_format()
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(4.0)
                    s.connect((self.ip, self.TCP_PORT))

                    # 1. Header
                    self._tx(s, self.build_anim_header(opcode, num_frames, interval_ms, anim_id, intensity,
                                                       version, raw_interval))

                    # 2. Handshake: 01 01 = data not ready (send frames), 00 00 = cached
                    resp = self._rx(s, 64)
                    if resp is None and retry:
                        s.close()
                        raise TimeoutError("no reply to the header")
                    known = read_config(self.config_file).get("cube_cache", {})
                    if is_cached_ack(resp):
                        self._note_cached(anim_id)
                        s.close()
                        self.log(f"[+] Cube already has animation ID 0x{anim_id:08X}, playing it without re-uploading.")
                        self.status_callback(f"Playing '{name}' (cached on cube)", "#10b981")
                        if on_done:
                            on_done()
                        return

                    if str(anim_id) in known:
                        self.log(f"[i] This app saw the cube store ID {anim_id} on {known[str(anim_id)]}, but the cube "
                                 f"asked for the data again, so it has dropped it since (it keeps only a limited number "
                                 f"of animations, or it was switched off). Uploading again.")
                    # 3. Stream the frames on the same persistent socket
                    if not self._stream_frames(s, frames, fmt, name, raw_binary):
                        s.close()
                        return
                    time.sleep(0.2)
                    s.close()
                    self.is_connected = True
                    self._note_cached(anim_id)
                    self.status_callback(f"Playing '{name}' (Looping on Cube)", "#10b981")
                    self.log(f"[+] '{name}' loaded into the cube ({num_frames} frames). "
                             f"Animation is now looping in hardware.")
                    if on_done:
                        on_done()

                except Exception as e:
                    if retry and not self.stop_flag.is_set():
                        failed.append(e)
                    else:
                        self.log(f"[ERROR] Failed to upload '{name}': {e}")
                        self.status_callback("Animation upload failed - check connection", "#ef4444")
            if failed:
                if self.wake_cube():
                    return _worker(retry=False)
                self.log(f"[ERROR] Failed to upload '{name}': {failed[0]}")

        self.active_worker = threading.Thread(target=_worker, daemon=True)
        self.active_worker.start()

    def upload_and_play_animation(self, name, generator_func, num_frames=16, interval_ms=100,
                                  intensity=255, anim_id=None, opcode=OPCODE_PAINT):
        frames = render_frames(generator_func, num_frames, interval_ms)
        self.upload_frames(name, frames, interval_ms, intensity, anim_id, opcode)

    def _header_expect_stored(self, label, header, done_text, done_color, raw_binary=None, frames=None):
        """Clock (0x34) and music (0x41) play a face / visualizer by ID. If the cube asks for its data
        ("data not ready") we stream it on the same socket when we have it (raw_binary / frames, from a
        TittleDump); otherwise we stop and explain instead of hanging."""
        if not self.ip:
            self.log(f"[ERROR] Cannot start {label}: No IP configured.")
            return
        self.stop_current_action()

        has_data = bool(raw_binary or frames)

        def _worker(retry=True):
            streamed = False
            with self.lock:
                try:
                    fmt = self.pick_upload_format() if frames and not raw_binary else None
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(3.5)
                    s.connect((self.ip, self.TCP_PORT))
                    self._tx(s, header)
                    res = self._rx(s, 64)
                    if has_data and res and len(res) > 5 and res[4] == 1:
                        self.log(f"[*] {label}: the cube asked for the data, sending it.")
                        streamed = self._stream_frames(s, frames or [], fmt, label, raw_binary)
                        time.sleep(0.2)
                    s.close()
                    if streamed and header[:1] == b"\x34":
                        # r19: after a clock face upload the cube starts the face from midnight (r18 showed 12:01),
                        # so set the time again now that it holds the face.
                        time.sleep(0.8)
                        self._resend_clock_time(header)
                except Exception as e:
                    res, err = None, e
                else:
                    err = None
            if res is None and retry and self.wake_cube():
                return _worker(retry=False)
            with self.lock:
                try:
                    if err:
                        raise err
                    if streamed:
                        self.is_connected = True
                        self.status_callback(done_text, done_color)
                        return
                    if res and len(res) > 5 and res[4] == 1:
                        self.log(f"[-] {label}: the cube does not have this ID/version stored and asked for its data. "
                                 f"This app doesn't have that face/visualizer's data yet. Pick one from the list "
                                 f"instead, or import a TittleDump folder that includes clock and music.")
                        self.status_callback(f"{label}: ID not stored on cube (see Debug)", "#f59e0b")
                        return
                    if res is None:
                        self.log(f"[-] {label}: no answer from the cube.")
                        self.status_callback(f"{label}: no answer", "#f59e0b")
                        return
                    self.is_connected = True
                    self.status_callback(done_text, done_color)
                except Exception as e:
                    self.log(f"[ERROR] {label} failed: {e}")
                    self.status_callback(f"{label} failed - check connection", "#ef4444")

        self.active_worker = threading.Thread(target=_worker, daemon=True)
        self.active_worker.start()

    def _resend_clock_time(self, header):
        """Send a clock header again with the time right now (the face is stored on the cube by then)."""
        now = datetime.now()
        h = bytearray(header)
        h[1:4] = bytes([now.hour, now.minute, now.second])
        h[10:13] = bytes([(now.year - 2000) & 0xFF, now.month, now.day])
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(3.5)
            s.connect((self.ip, self.TCP_PORT))
            self._tx(s, bytes(h))
            res = self._rx(s, 64)
            s.close()
            self.log(f"[+] Clock time set again after the upload: {now.strftime('%H:%M:%S')}"
                     + ("" if res is None else f" (cube replied {hexdump(res)})"))
        except Exception as e:                                 # noqa: BLE001
            self.log(f"[-] Couldn't set the clock time again after the upload: {e}")

    # ---------------- recovering animations the cube already stores ----------------
    def _try_stored(self, anim_id, version, opcode, intensity, frames=1):
        """Send a header for an ID the cube may already have. True if it starts playing (cached ACK)."""
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2.0)
        try:
            s.connect((self.ip, self.TCP_PORT))
            if opcode == 0x34:     # clock face: the cube's own clock, if it still has this face stored
                s.sendall(self.build_clock_header(anim_id, intensity, version))
            else:
                s.sendall(self.build_anim_header(opcode, frames, 100, anim_id, intensity, version, raw_interval=10))
            resp = s.recv(64)
            return is_cached_ack(resp), resp
        except Exception:
            return False, None
        finally:
            s.close()

    def play_stored(self, anim_id, version=1, opcode=OPCODE_MOOD, intensity=255, name=None):
        self._remember("play_stored", anim_id, version, opcode, intensity, name=name)
        if name:
            self._played(name, anim_id, version, opcode)
        if not self.ip:
            self.log("[ERROR] No IP configured.")
            return
        self.stop_current_action()

        def _worker():
            with self.lock:
                hdr = self.build_anim_header(opcode, 1, 100, anim_id, intensity, version, raw_interval=10)
                self.log(f"TX ──▶ {hexdump(hdr)} (try stored ID {anim_id} v{version})")
                ok, resp = self._try_stored(anim_id, version, opcode, intensity)
                self.log(f"RX ◀── {hexdump(resp) if resp else '[no reply]'}")
            if resp is None and self.wake_cube():
                with self.lock:
                    ok, resp = self._try_stored(anim_id, version, opcode, intensity)
                    self.log(f"RX ◀── {hexdump(resp) if resp else '[no reply]'}")
            with self.lock:
                if resp is None:
                    self.log(f"[-] No answer from the cube, so ID {anim_id} v{version} wasn't tried.")
                    self.status_callback("The cube isn't answering", "#f59e0b")
                elif ok:
                    self.log(f"[+] The cube has ID {anim_id} v{version} stored and is playing it.")
                    self.status_callback(f"Playing '{name}'" if name else f"Playing stored animation {anim_id}", "#10b981")
                else:
                    self.log(f"[-] ID {anim_id} v{version} is not stored on the cube (it asked for the data).")
                    self.status_callback(f"ID {anim_id} not stored on cube", "#f59e0b")

        self.active_worker = threading.Thread(target=_worker, daemon=True)
        self.active_worker.start()

    def scan_stored(self, first, last, versions=(1,), opcode=OPCODE_MOOD, intensity=255, on_hit=None):
        """Walk a range of IDs looking for animations still kept in the cube's memory."""
        if not self.ip:
            self.log("[ERROR] No IP configured.")
            return
        self.stop_current_action()

        def _worker():
            hits = []
            total = (last - first + 1) * len(versions)
            self.log(f"[*] Scanning IDs {first}-{last}, versions {list(versions)}, type 0x{opcode:02X} ({total} probes)")
            started = time.time()
            with self.lock:
                n = 0
                for anim_id in range(first, last + 1):
                    for ver in versions:
                        if self.stop_flag.is_set():
                            self.log("[!] Scan stopped.")
                            self.status_callback(f"Scan stopped, {len(hits)} found", "#f59e0b")
                            return
                        ok, _ = self._try_stored(anim_id, ver, opcode, intensity)
                        n += 1
                        if ok:
                            hits.append((anim_id, ver))
                            self.log(f"[+] Found stored animation: ID {anim_id}, version {ver}")
                            if on_hit:
                                on_hit(anim_id, ver)
                        if n % 25 == 0:
                            rate = n / max(0.1, time.time() - started)
                            left = int((total - n) / max(rate, 0.1))
                            self.status_callback(f"Scanning stored IDs... ID {anim_id} ({n}/{total}), {len(hits)} found, "
                                                 f"about {left // 60} min {left % 60} s left", "#3b82f6")
                        time.sleep(0.01)
            self.log(f"[+] Scan finished: {len(hits)} stored animation(s) found: {hits}")
            self.status_callback(f"Scan finished, {len(hits)} found", "#10b981")

        self.active_worker = threading.Thread(target=_worker, daemon=True)
        self.active_worker.start()

    # ---------------- hardware timers (0x80) ----------------
    @staticmethod
    def _next_at(hh, mm, after=None):
        base = after or datetime.now()
        t = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if t <= base:
            t = t + timedelta(days=1)
        return t

    @staticmethod
    def _timer_prefix(timer_id, when, enabled, action, weekday):
        now = datetime.now()
        return [0x80, (timer_id >> 24) & 0xFF, (timer_id >> 16) & 0xFF, (timer_id >> 8) & 0xFF, timer_id & 0xFF,
                (now.year - 2000) & 0xFF, now.month, now.day, now.hour, now.minute, now.second,
                when.month, when.day, when.hour, when.minute,
                1 if enabled else 0, action & 0xFF, weekday & 0xFF]

    @classmethod
    def build_switch_off_timer(cls, timer_id, hh, mm, weekday=EVERY_DAY, enabled=True):
        """22-byte packet: switch the cube off at hh:mm (onCreateScheduleSwitchOffPacket)."""
        pkt = cls._timer_prefix(timer_id, cls._next_at(hh, mm), enabled, 0, weekday) + [0, 0, 0x0D, 0x0A]
        return bytes(pkt)

    @classmethod
    def build_lamp_timer(cls, timer_id, start, end, rgb, intensity, weekday=EVERY_DAY, enabled=True):
        """30-byte packet: solid colour from start to end (onCreateScheduleLampOnPacket)."""
        st = cls._next_at(*start)
        en = cls._next_at(*end, after=st)
        pkt = cls._timer_prefix(timer_id, st, enabled, 1, weekday) + \
            [clamp(rgb[0]), clamp(rgb[1]), clamp(rgb[2]), clamp(intensity),
             en.month, en.day, en.hour, en.minute, 0, 0, 0x0D, 0x0A]
        return bytes(pkt)

    @classmethod
    def build_animation_timer(cls, timer_id, start, end, num_frames, interval_param, anim_id, version,
                              intensity, weekday=EVERY_DAY, enabled=True, action=2):
        """38-byte packet: play a mood animation from start to end (onCreateScheduleAnimationOnPacket)."""
        st = cls._next_at(*start)
        en = cls._next_at(*end, after=st)
        pkt = cls._timer_prefix(timer_id, st, enabled, action, weekday) + \
            [(num_frames >> 8) & 0xFF, num_frames & 0xFF, interval_param & 0xFF,
             (anim_id >> 24) & 0xFF, (anim_id >> 16) & 0xFF, (anim_id >> 8) & 0xFF, anim_id & 0xFF,
             version & 0xFF, clamp(intensity), en.month, en.day, en.hour, en.minute,
             0, 0, 0, 0, 0, 0x0D, 0x0A]
        return bytes(pkt)

    def send_timer(self, packet, label, frames=None, raw_binary=None):
        """Send one timer packet; an animation timer streams its frames if the cube asks."""
        self.send_timers([(packet, label, frames, raw_binary)])

    def send_timers(self, items, on_done=None):
        """Send timer packets one after another: items = [(packet, label, frames, raw_binary)].
        Every packet also carries this computer's date and time, which sets the cube's own clock."""
        if not self.ip:
            self.log("[ERROR] No IP configured.")
            return
        self.stop_current_action()

        def _one(packet, label, frames, raw_binary):
            fmt = self.pick_upload_format() if (frames or raw_binary) else None
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(3.5)
            s.connect((self.ip, self.TCP_PORT))
            try:
                self._tx(s, packet)
                resp = self._rx(s, 64)
                if (frames or raw_binary) and resp and len(resp) > 5 and resp[4] == 1:
                    self._stream_frames(s, frames, fmt, label, raw_binary, progress=False)
                time.sleep(0.2)
            finally:
                s.close()
            positive = bool(resp) and (resp[3] == 0 if len(resp) > 4 else resp[1] == 0)
            return positive or bool((frames or raw_binary) and resp and len(resp) > 5 and resp[4] == 1)

        def _worker():
            ok_all = True
            with self.lock:
                for packet, label, frames, raw_binary in items:
                    try:
                        if _one(packet, label, frames, raw_binary):
                            self.log(f"[+] Timer saved on the cube: {label}")
                        else:
                            ok_all = False
                            self.log(f"[-] Cube did not confirm the timer ({label}); see the RX bytes above.")
                    except Exception as e:
                        ok_all = False
                        self.log(f"[ERROR] Timer failed ({label}): {e}")
            n = len(items)
            if ok_all:
                self.status_callback(f"{n} timer(s) saved on the cube" if n > 1 else f"Timer saved: {items[0][1]}",
                                     "#10b981")
            else:
                self.status_callback("A timer was not confirmed - see the Debug tab", "#f59e0b")
            if on_done:
                on_done(ok_all)

        self.active_worker = threading.Thread(target=_worker, daemon=True)
        self.active_worker.start()

    SETUP_AP_SSID = "Tittle-AP"
    SETUP_AP_IP = "192.168.1.1"
    SETUP_CALLBACK_PORT = None          # the cube calls back on 9999 (tests use another port)

    @staticmethod
    def build_wifi_config_packet(ssid, password, my_ip):
        """70 07 <ssid> 00 <password> 00 <this computer's IP, 4 bytes> 0D 0A (official app: onCreateStandardConfigPacket)."""
        ip = bytes(int(p) & 0xFF for p in my_ip.split("."))
        return bytes([0x70, 0x07]) + ssid.encode("utf-8") + b"\x00" + password.encode("utf-8") + b"\x00" + ip + b"\r\n"

    def wifi_setup(self, ssid, password, wait_s=40):
        """Give a reset cube the home Wi-Fi. This computer must be connected to the cube's own open network
        'Tittle-AP' first. Same steps as the official app: send the Wi-Fi name and password to 192.168.1.1, wait
        for the cube to call back with its details, then tell it setup is finished (70 09)."""
        ap, port = self.SETUP_AP_IP, self.TCP_PORT
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.connect((ap, port))
            my_ip = probe.getsockname()[0]
            probe.close()
        except Exception as e:
            self.log(f"[ERROR] Can't reach {ap}: {e}")
            return False, "This computer isn't connected to the cube's 'Tittle-AP' Wi-Fi."
        self.log(f"[*] Wi-Fi setup: this computer is {my_ip}, sending '{ssid}' to the cube at {ap}")
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(("0.0.0.0", self.SETUP_CALLBACK_PORT or port))
            server.listen(1)
        except Exception as e:
            self.log(f"[!] Couldn't listen on port {port} for the cube's reply ({e}); carrying on anyway")
            server.close()
            server = None
        try:
            ack = None
            for attempt in range(3):
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(10)
                    s.connect((ap, port))
                    self.log(f"TX ──▶ 70 07 <Wi-Fi name> 00 <password hidden> 00 <{my_ip}> 0D 0A")
                    s.sendall(self.build_wifi_config_packet(ssid, password, my_ip))
                    ack = self._rx(s, 64)
                    s.close()
                    break
                except Exception as e:
                    self.log(f"[!] Attempt {attempt + 1}: {e}")
                    time.sleep(1)
            if not ack:
                return False, "The cube didn't answer. Check this computer is on 'Tittle-AP' and try again."
            if not (ack[3] == 0 if len(ack) > 4 else len(ack) > 1 and ack[1] == 0):
                return False, "The cube refused the Wi-Fi details. Check the name and password."
            info = None
            if server:
                server.settimeout(wait_s)
                try:
                    c, addr = server.accept()
                    c.settimeout(3)
                    info = self._rx(c, 1024)
                    c.close()
                    self.log(f"[+] The cube called back from {addr[0]}")
                except socket.timeout:
                    self.log("[!] The cube didn't call back; finishing setup anyway")
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(5)
                s.connect((ap, port))
                self._tx(s, bytes([0x70, 0x09, 0x0D, 0x0A]))
                self._rx(s, 64)
                s.close()
            except Exception as e:
                self.log(f"[i] Finish message not answered ({e}); the cube may already be joining your Wi-Fi")
            name = ""
            if info and len(info) > 6:
                name = info[6:26].split(b"\x00")[0].decode("utf-8", "replace").strip()
            if info is None:
                return True, f"The cube accepted the details for '{ssid}' but didn't confirm; give it a minute."
            return True, (f"'{name}' " if name else "The cube ") + f"has your Wi-Fi details and is joining '{ssid}'."
        finally:
            if server:
                server.close()

    def query_timers(self, count=10):
        """81 00 idx asks for stored timers. The official app has this packet but never sends it, and
        Real cubes have not answered it, so: ask slot 0 with a short wait and stop at the first silence."""
        found = []
        if not self.ip:
            self.log("[ERROR] No IP configured.")
            return found
        for idx in range(count):
            resp = None
            with self.lock:
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    s.settimeout(1.5)
                    s.connect((self.ip, self.TCP_PORT))
                    self._tx(s, bytes([0x81, 0x00, idx & 0xFF, 0x0D, 0x0A]))
                    resp = self._rx(s, 64)
                    s.close()
                except Exception as e:
                    self.log(f"[ERROR] {e}")
            if not resp or resp[0] != 0x81:
                break
            if len(resp) >= 15:
                tid = int.from_bytes(bytes(resp[3:7]), "big")
                desc = f"slot {idx}: ID {tid}, {resp[7]:02d}-{resp[8]:02d} {resp[9]:02d}:{resp[10]:02d}, enabled {resp[11]}"
                if len(resp) >= 29:
                    desc += (f", type {resp[12]}, repeat 0x{resp[13]:02X}, intensity {resp[14]}, "
                             f"RGB {resp[15]},{resp[16]},{resp[17]}, until {resp[19]:02d}-{resp[20]:02d} "
                             f"{resp[21]:02d}:{resp[22]:02d}")
                self.log(f"[+] Timer {desc}")
                found.append(desc)
        if not found:
            self.log("[i] This cube doesn't report its timers (the official app never asked either). That does not "
                     "mean the timers are missing: the cube said OK when they were saved, and they keep working "
                     "with the app closed.")
            timers = read_config(self.config_file).get("timers")
            if timers:
                self.log(f"[i] What this app last saved to the cube: {timers}")
        return found

    @staticmethod
    def build_clock_header(face_id, intensity=255, version=1, now=None):
        """0x34: current time + the clock face ID/version. The cube then keeps time on its own."""
        now = now or datetime.now()
        return bytes([0x34, now.hour, now.minute, now.second,
                      (face_id >> 24) & 0xFF, (face_id >> 16) & 0xFF, (face_id >> 8) & 0xFF, face_id & 0xFF,
                      clamp(intensity), version & 0xFF,
                      (now.year - 2000) & 0xFF, now.month, now.day,
                      0, 0, 0, 0, 0, 0x0D, 0x0A])

    def sync_clock(self, face_id=1, intensity=255, version=1, raw_binary=None, frames=None, name=None):
        """0x34: set the time and show a clock face (ID + version). If the cube doesn't hold the face it asks for
        its data, which is sent when we have it (like the official app did from the Tittle server)."""
        self._remember("sync_clock", face_id, intensity, version, raw_binary, frames, name=name)
        self._played(name or f"Clock face {face_id}", face_id, version, 0x34)
        now = datetime.now()
        header = self.build_clock_header(face_id, intensity, version, now)
        self._header_expect_stored("Clock", header, f"Clock synced: {now.strftime('%H:%M:%S')}", "#10b981",
                                   raw_binary, frames)

    @staticmethod
    def build_music_header(style_id, sensitivity, intensity, version):
        return bytes([0x41, (style_id >> 24) & 0xFF, (style_id >> 16) & 0xFF, (style_id >> 8) & 0xFF, style_id & 0xFF,
                      clamp(intensity), max(0, min(100, int(sensitivity))), version & 0xFF,
                      0, 0, 0, 0, 0, 0x0D, 0x0A])

    def set_music_mode(self, style_id=1, sensitivity=50, intensity=255, version=1, raw_binary=None, frames=None,
                       name=None):
        """0x41: start the cube's microphone visualizer (ID + version), sending its data if the cube asks."""
        self._remember("set_music_mode", style_id, sensitivity, intensity, version, raw_binary, frames, name=name)
        self._played(name or f"Visualizer {style_id}", style_id, version, 0x41)
        header = self.build_music_header(style_id, sensitivity, intensity, version)
        self._header_expect_stored("Music mode", header, "Music visualizer active (listening)", "#8b5cf6",
                                   raw_binary, frames)


class All3DGenerators:

    # 9. JELLYFISH (Pulsing dome locomotion)
    @staticmethod
    def jellyfish(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        jz = 2.0 + 3.5 * (1.0 + math.sin(phase)) * 0.5
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    dx = x - 3.5; dy = y - 3.5
                    r = math.hypot(dx, dy)
                    idx = (z * 64) + (y * 8) + x
                    if abs(z - jz) < 1.1 and r < 3.2:
                        buf[idx*3] = 40; buf[idx*3 + 1] = 210; buf[idx*3 + 2] = 255
                    elif z < jz and 1.5 < r < 3.2 and (x % 2 == 0 or y % 2 == 0):
                        fade = max(0.0, 1.0 - (jz - z) / 4.0)
                        buf[idx*3] = clamp(160 * fade); buf[idx*3 + 1] = clamp(60 * fade); buf[idx*3 + 2] = clamp(240 * fade)
        return buf

    # 13. CLOCK FACE (Static 3D Digits)
    @staticmethod
    def clock_face(hh, mm):
        """Analog clock on the front face (y = 0..1): rim, 12 o'clock marker, hour and minute hands."""
        buf = bytearray(512 * 3)

        def put(x, z, c, depth=(0,)):
            if 0 <= x < 8 and 0 <= z < 8:
                for y in depth:
                    idx = voxel_index(x, y, z)
                    buf[idx*3], buf[idx*3 + 1], buf[idx*3 + 2] = c

        for i in range(8):
            for x, z in ((i, 0), (i, 7), (0, i), (7, i)):
                put(x, z, (10, 60, 140))
        put(3, 7, (255, 255, 255)); put(4, 7, (255, 255, 255))

        def hand(angle, length, color):
            steps = int(length / 0.2)
            for s in range(steps + 1):
                d = s * 0.2
                put(int(math.floor(3.5 + d * math.sin(angle) + 0.5)),
                    int(math.floor(3.5 + d * math.cos(angle) + 0.5)), color, depth=(0, 1))

        hour_angle = ((hh % 12) + mm / 60.0) / 12.0 * 2 * math.pi
        min_angle = (mm / 60.0) * 2 * math.pi
        hand(min_angle, 3.4, (40, 255, 160))
        hand(hour_angle, 2.0, (255, 150, 30))
        put(3, 3, (255, 220, 50), depth=(0, 1))
        return buf

    # ------------------------------------------------------------------
    # New presets (designed with Claude). Each loops seamlessly over `total` frames.
    # ------------------------------------------------------------------
    @staticmethod
    def _put(buf, x, y, z, rgb, scale=1.0):
        if 0 <= x < 8 and 0 <= y < 8 and 0 <= z < 8:
            i = ((z * 64) + (y * 8) + x) * 3
            buf[i] = clamp(rgb[0] * scale); buf[i + 1] = clamp(rgb[1] * scale); buf[i + 2] = clamp(rgb[2] * scale)

    @staticmethod
    def _hsv(h, s=1.0, v=1.0):
        r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
        return (r * 255, g * 255, b * 255)

    @staticmethod
    def vortex(t, f, total):
        """Swirling plasma funnel: three spiral arms widening towards the top."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for z in range(8):
            rz = 0.8 + z * 0.42
            for y in range(8):
                for x in range(8):
                    dx, dy = x - 3.5, y - 3.5
                    r = math.hypot(dx, dy)
                    if abs(r - rz) < 0.75:
                        arm = math.sin(3 * math.atan2(dy, dx) - z * 0.7 - phase)
                        if arm > 0.1:
                            hue = 0.75 - 0.25 * (z / 7.0)
                            All3DGenerators._put(buf, x, y, z, All3DGenerators._hsv(hue, 0.85, 1.0), arm)
        return buf

    @staticmethod
    def aurora(t, f, total):
        """Northern lights: green-to-violet curtains rippling across the top half."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for y in range(8):
            for x in range(8):
                h = 5.0 + 1.3 * math.sin(x * 0.7 + phase) + 0.9 * math.cos(y * 0.55 - phase)
                curtain = 0.55 + 0.45 * math.sin(x * 0.9 - y * 0.4 + 2 * phase)
                for z in range(8):
                    v = math.exp(-((z - h) ** 2) / 1.6) * curtain
                    if v > 0.08:
                        hue = 0.36 + 0.42 * max(0.0, (z - 3) / 4.0)
                        All3DGenerators._put(buf, x, y, z, All3DGenerators._hsv(hue, 0.9, 1.0), v)
        return buf

    @staticmethod
    def lava_lamp(t, f, total):
        """Three warm blobs rising, merging and sinking inside a dim purple glass."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        blobs = [(3.5 + 1.6 * math.sin(phase), 3.5 + 1.2 * math.cos(phase), 3.5 + 3.0 * math.sin(phase), 2.2),
                 (3.0 + 1.4 * math.cos(phase), 4.0 + 1.5 * math.sin(phase), 3.5 - 3.0 * math.sin(phase), 1.9),
                 (4.5 + 1.0 * math.sin(2 * phase), 3.0, 3.5 + 2.5 * math.cos(phase), 1.6)]
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    field = sum(r * r / ((x - bx) ** 2 + (y - by) ** 2 + (z - bz) ** 2 + 0.3) for bx, by, bz, r in blobs)
                    if field > 1.0:
                        heat = min(1.0, (field - 1.0) / 2.0)
                        All3DGenerators._put(buf, x, y, z, (255, 60 + 150 * heat, 20 * heat))
                    elif x in (0, 7) or y in (0, 7):
                        All3DGenerators._put(buf, x, y, z, (25, 0, 35))
        return buf

    @staticmethod
    def galaxy(t, f, total):
        """A spiral galaxy turning slowly, thin at the edges with a bright core."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    dx, dy, dz = x - 3.5, y - 3.5, z - 3.5
                    r = math.hypot(dx, dy)
                    thickness = 1.6 - r * 0.25
                    if abs(dz) > max(0.45, thickness):
                        continue
                    if r < 1.0:
                        All3DGenerators._put(buf, x, y, z, (255, 230, 170))
                        continue
                    arm = math.cos(2 * math.atan2(dy, dx) - r * 1.3 + phase)
                    if arm > 0.35:
                        All3DGenerators._put(buf, x, y, z, All3DGenerators._hsv(0.62 + 0.1 * arm, 0.7, 1.0), arm)
        return buf

    @staticmethod
    def heartbeat(t, f, total):
        """A 3D heart that beats twice, then rests."""
        buf = bytearray(512 * 3)
        p = f / total
        beat = math.exp(-((p - 0.1) ** 2) / 0.002) + 0.7 * math.exp(-((p - 0.28) ** 2) / 0.002)
        scale = 3.0 * (1.0 + 0.18 * beat)
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    X, Y, Z = (x - 3.5) / scale * 1.2, (y - 3.5) / scale * 1.2, (z - 3.2) / scale * 1.2
                    v = (X * X + 2.25 * Y * Y + Z * Z - 1) ** 3 - X * X * Z ** 3 - 0.1125 * Y * Y * Z ** 3
                    if v < 0:
                        All3DGenerators._put(buf, x, y, z, (255, 20, 60), 0.55 + 0.45 * beat)
        return buf

    @staticmethod
    def plasma(t, f, total):
        """Soft rainbow plasma flowing through the whole cube."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    v = (math.sin(x * 0.6 + phase) + math.sin(y * 0.5 - phase) +
                         math.sin((x + y + z) * 0.35 + phase) + math.sin(math.hypot(x - 3.5, z - 3.5) * 0.8 - phase))
                    All3DGenerators._put(buf, x, y, z, All3DGenerators._hsv(v / 8.0 + f / total, 1.0, 0.9))
        return buf

    @staticmethod
    def rainbow_spin(t, f, total):
        """A rainbow wheel spinning around the vertical axis, hue rising with height."""
        buf = bytearray(512 * 3)
        phase = f / total
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    ang = math.atan2(y - 3.5, x - 3.5) / (2 * math.pi)
                    if math.hypot(x - 3.5, y - 3.5) > 1.2:
                        All3DGenerators._put(buf, x, y, z, All3DGenerators._hsv(ang + phase + z * 0.03, 1.0, 0.8))
        return buf

    # ------------------------------------------------------------------
    # Smooth rendering helpers (r5): sub-voxel splatting so moving points glide
    # between LEDs instead of jumping a whole voxel per frame.
    # ------------------------------------------------------------------
    @staticmethod
    def _splat(buf, fx, fy, fz, rgb, scale=1.0):
        """Draw a point at a fractional position, spreading it over the 8 nearest voxels."""
        x0, y0, z0 = math.floor(fx), math.floor(fy), math.floor(fz)
        ax, ay, az = fx - x0, fy - y0, fz - z0
        for dx, wx in ((0, 1 - ax), (1, ax)):
            for dy, wy in ((0, 1 - ay), (1, ay)):
                for dz, wz in ((0, 1 - az), (1, az)):
                    w = wx * wy * wz
                    x, y, z = x0 + dx, y0 + dy, z0 + dz
                    if w <= 0.02 or not (0 <= x < 8 and 0 <= y < 8 and 0 <= z < 8):
                        continue
                    w = w ** 0.8                     # LEDs look dim at low values, lift them a bit
                    i = ((z * 64) + (y * 8) + x) * 3
                    for k in range(3):
                        buf[i + k] = max(buf[i + k], clamp(rgb[k] * scale * w))

    @staticmethod
    def _smooth(v, lo, hi):
        """0 below lo, 1 above hi, a soft ramp in between (avoids voxels popping on/off)."""
        if v <= lo:
            return 0.0
        if v >= hi:
            return 1.0
        u = (v - lo) / (hi - lo)
        return u * u * (3 - 2 * u)

    # 1. FAIRIES 2.0: 8 glowing points on closed Lissajous paths, so the loop has no jump
    FAIRY_PATHS = [((255, 120, 200), (1, 2, 1), (0.0, 1.1, 2.0)), ((80, 220, 255), (2, 1, 1), (1.3, 0.2, 0.7)),
                   ((255, 230, 80), (1, 1, 2), (2.6, 1.9, 0.4)), ((180, 100, 255), (2, 1, 2), (3.9, 2.8, 1.6)),
                   ((100, 255, 180), (1, 2, 2), (5.2, 0.6, 2.9)), ((255, 160, 80), (1, 1, 1), (0.8, 4.1, 3.3)),
                   ((240, 90, 140), (2, 2, 1), (4.4, 3.5, 5.0)), ((120, 200, 255), (1, 2, 1), (3.1, 5.3, 4.2))]

    @staticmethod
    def fairies(t, f, total):
        buf = bytearray(512 * 3)
        for c, (kx, ky, kz), (ox, oy, oz) in All3DGenerators.FAIRY_PATHS:
            for back, fade in ((0.0, 1.0), (0.012, 0.45), (0.024, 0.2)):     # head + stardust trail
                ph = ((f / total) - back) * 2 * math.pi
                All3DGenerators._splat(buf, 3.5 + 3.2 * math.sin(kx * ph + ox), 3.5 + 3.2 * math.sin(ky * ph + oy),
                                       3.5 + 3.2 * math.sin(kz * ph + oz), c, fade)
        return buf

    # 2. FIRE: flames that rise and flicker, soft edges
    @staticmethod
    def fire(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    flick = (math.sin(x * 1.1 + phase * 3 - z * 0.6) * math.cos(y * 1.1 - phase * 2 - z * 0.5)
                             + 0.5 * math.sin((x + y) * 0.7 + phase * 5))
                    heat = (8 - z) / 8.0 + 0.28 * flick
                    v = All3DGenerators._smooth(heat, 0.3, 0.55)
                    if v > 0:
                        All3DGenerators._put(buf, x, y, z, (255 * min(1.0, heat * 1.3), 170 * max(0.0, heat - 0.3),
                                                            40 * max(0.0, heat - 0.8)), v)
        return buf

    # 3. WAVE: ocean swell with a soft surface
    @staticmethod
    def wave(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for y in range(8):
            for x in range(8):
                h = 3.5 + 2.6 * math.sin(x * 0.7 + phase) * math.cos(y * 0.4 + phase)
                for z in range(8):
                    v = math.exp(-((z - h) ** 2) / 1.2) if z > h else (0.35 if z < h - 1 else 0.7)
                    if v > 0.05:
                        All3DGenerators._put(buf, x, y, z, (20 + z * 15, 110 + z * 16, 255), v)
        return buf

    @staticmethod
    def _drops(buf, f, total, count, seed, color, trail_color, trail=2, speeds=(2, 3), splash=False):
        """Falling drops at sub-voxel positions. Each drop falls a whole number of times per loop."""
        rnd = random.Random(seed)
        p = f / total
        for _ in range(count):
            x, y = rnd.randrange(8), rnd.randrange(8)
            k, off = rnd.choice(speeds), rnd.random()
            s = (p * k + off) % 1.0
            fz = 8.5 - s * 10.0                       # from above the top to below the floor
            All3DGenerators._splat(buf, x, y, fz, color)
            for j in range(1, trail + 1):
                All3DGenerators._splat(buf, x, y, fz + j, trail_color, 1.0 - j / (trail + 1.0))
            if splash and -1.2 < fz < 0.3:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    All3DGenerators._put(buf, x + dx, y + dy, 0, trail_color, 0.6)

    # 4. RAIN: blue drops with a little splash on the floor
    @staticmethod
    def rain(t, f, total):
        buf = bytearray(512 * 3)
        All3DGenerators._drops(buf, f, total, 18, 7, (200, 230, 255), (30, 90, 230), trail=1, splash=True)
        return buf

    # 5. SNOW: slow flakes drifting side to side
    @staticmethod
    def snow(t, f, total):
        buf = bytearray(512 * 3)
        rnd = random.Random(11)
        p = f / total
        for _ in range(16):
            ox, oy, off, k = rnd.uniform(1, 6), rnd.uniform(1, 6), rnd.random(), rnd.choice((1, 2))
            ph = 2 * math.pi * (p * k + off)
            s = (p * k + off) % 1.0
            All3DGenerators._splat(buf, ox + 1.1 * math.sin(ph * 2), oy + 1.1 * math.cos(ph), 8.0 - s * 9.0,
                                   (235, 240, 255))
        return buf

    # 6. SPARKLE: stars that fade in and out, then reappear somewhere else
    @staticmethod
    def sparkle(t, f, total):
        buf = bytearray(512 * 3)
        p = f / total
        for i in range(22):
            k = 2 + i % 3
            u = p * k + (i * 0.618) % 1.0
            cycle, local = int(math.floor(u)) % k, u % 1.0
            pos = random.Random(i * 100 + cycle).randrange(512)
            b = math.sin(math.pi * local) ** 2
            All3DGenerators._put(buf, pos % 8, (pos // 8) % 8, pos // 64, (255, 235, 200 + 55 * (i % 2)), b)
        return buf

    # 7. FIREWORKS: two rockets per loop, each bursting into a fading shell
    @staticmethod
    def fireworks(t, f, total):
        buf = bytearray(512 * 3)
        p = f / total
        for n, (cx, cy, top, hue) in enumerate(((3.5, 3.5, 5.5, 0.85), (2.5, 4.5, 6.0, 0.12))):
            u = (p + n * 0.5) % 1.0
            if u < 0.3:                                               # rocket climbing
                z = u / 0.3 * top
                All3DGenerators._splat(buf, cx, cy, z, (255, 255, 230))
                All3DGenerators._splat(buf, cx, cy, z - 0.9, (255, 140, 30), 0.5)
            else:                                                     # burst
                b = (u - 0.3) / 0.7
                radius, fade = 0.5 + 3.6 * (1 - (1 - b) ** 2), (1 - b) ** 1.5
                col = All3DGenerators._hsv(hue + 0.08 * math.sin(b * 6), 0.8, 1.0)
                for z in range(8):
                    for y in range(8):
                        for x in range(8):
                            d = math.sqrt((x - cx) ** 2 + (y - cy) ** 2 + (z - top + b * 1.5) ** 2)
                            v = math.exp(-((d - radius) ** 2) / 0.35) * fade
                            if v > 0.05:
                                All3DGenerators._put(buf, x, y, z, col, v)
        return buf

    # 8. 4D TESSERACT: a real hypercube wireframe rotating in 4D, drawn with soft sub-voxel lines
    TESS_VERTS = [tuple((1 if (n >> k) & 1 else -1) for k in range(4)) for n in range(16)]
    TESS_EDGES = [(a, b) for a in range(16) for b in range(a + 1, 16) if bin(a ^ b).count("1") == 1]

    @staticmethod
    def tesseract(t, f, total):
        buf = bytearray(512 * 3)
        a = (f / total) * 2 * math.pi                  # one full 4D turn per loop, so the loop is seamless
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(a * 2), math.sin(a * 2)
        pts = []
        for x, y, z, w in All3DGenerators.TESS_VERTS:
            x, w = x * ca - w * sa, x * sa + w * ca     # rotate in the XW plane
            y, z = y * cb - z * sb, y * sb + z * cb     # and slowly in YZ
            k = 2.4 / (3.2 - w)                         # 4D -> 3D perspective
            pts.append((3.5 + x * k * 1.9, 3.5 + y * k * 1.9, 3.5 + z * k * 1.9, w))   # outer cube fills the 8x8x8
        for i, j in All3DGenerators.TESS_EDGES:
            p, q = pts[i], pts[j]
            depth = (p[3] + q[3]) / 2                   # inner (far in 4D) cube violet, outer cyan
            col = (int(110 + 70 * depth), int(110 - 60 * depth), 255)
            for s in range(9):
                u = s / 8.0
                All3DGenerators._splat(buf, p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u,
                                       p[2] + (q[2] - p[2]) * u, col, 0.85)
        return buf

    # 10. DNA DOUBLE HELIX
    @staticmethod
    def dna(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for zi in range(15):
            z = zi * 0.5
            theta = z * 0.85 + phase
            c, s_ = math.cos(theta), math.sin(theta)
            All3DGenerators._splat(buf, 3.5 + 2.8 * c, 3.5 + 2.8 * s_, z, (255, 30, 140))
            All3DGenerators._splat(buf, 3.5 - 2.8 * c, 3.5 - 2.8 * s_, z, (20, 220, 255))
            if zi % 4 == 0:
                for r in (-1.4, 0.0, 1.4):
                    All3DGenerators._splat(buf, 3.5 + r * c, 3.5 + r * s_, z, (255, 220, 80), 0.7)
        return buf

    # 11. ACOUSTIC RIPPLE
    @staticmethod
    def acoustic(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    dist = math.sqrt((x - 3.5) ** 2 + (y - 3.5) ** 2 + (z - 3.5) ** 2)
                    v = All3DGenerators._smooth(math.sin(dist * 1.4 - phase * 2), 0.2, 0.8)
                    if v > 0.03:
                        All3DGenerators._put(buf, x, y, z, (120 + 130 * math.sin(dist + phase), 180 + 70 * math.cos(dist), 255), v)
        return buf

    # 12. MATRIX 3D RAIN: green code streams with long tails
    @staticmethod
    def matrix_rain(t, f, total):
        buf = bytearray(512 * 3)
        All3DGenerators._drops(buf, f, total, 30, 23, (220, 255, 220), (0, 230, 60), trail=3, speeds=(1, 2))
        return buf

    @staticmethod
    def warp_speed(t, f, total):
        """Starfield rushing towards the front face with streaks."""
        buf = bytearray(512 * 3)
        rnd = random.Random(42)
        for _ in range(22):
            sx, sz, off, speed = rnd.randrange(8), rnd.randrange(8), rnd.random(), rnd.choice((1, 2))
            yy = 9.0 - ((f / total * speed + off) % 1.0) * 11.0
            for k in range(3):
                All3DGenerators._splat(buf, sx, yy + k, sz, (200, 220, 255), 1.0 - 0.33 * k)
        return buf

    @staticmethod
    def bouncing_balls(t, f, total):
        """Three coloured balls bouncing off the floor, leaving short trails."""
        buf = bytearray(512 * 3)
        balls = [((255, 60, 60), 2, 0.0, 1), ((60, 255, 120), 3, 1.3, 2), ((80, 140, 255), 2, 2.6, 3)]
        for color, k, off, m in balls:
            for back, fade in ((0.03, 0.3), (0.0, 1.0)):
                ph = (f / total - back) * 2 * math.pi
                cx, cy = 3.5 + 2.6 * math.sin(m * ph + off), 3.5 + 2.6 * math.cos(ph + off * 2)
                cz = 1.0 + 5.0 * abs(math.sin(k * ph + off))
                for z in range(8):                       # a soft ball about 3 LEDs across
                    for y in range(8):
                        for x in range(8):
                            d2 = (x - cx) ** 2 + (y - cy) ** 2 + (z - cz) ** 2
                            if d2 < 2.6:
                                All3DGenerators._put(buf, x, y, z, color, fade * min(1.0, 1.25 - d2 / 2.6))
        return buf

    # ---- Moods named in the original Indiegogo campaign (look-alikes, not the real data) ----
    @staticmethod
    def sunset(t, f, total):
        """A warm sun sinking and rising behind a gradient sky."""
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        sun_z = 3.0 + 2.5 * math.cos(phase)
        for z in range(8):
            sky = All3DGenerators._hsv(0.02 + 0.07 * (z / 7.0) - 0.04 * (1 - math.cos(phase)) / 2, 0.9, 0.25 + 0.06 * z)
            for y in range(8):
                for x in range(8):
                    d = math.sqrt((x - 3.5) ** 2 + (y * 0.5) ** 2 + (z - sun_z) ** 2)
                    sun = math.exp(-(d ** 2) / 3.0)
                    All3DGenerators._put(buf, x, y, z, (sky[0] + 255 * sun, sky[1] + 170 * sun, sky[2] + 40 * sun))
        return buf

    @staticmethod
    def constellation(t, f, total):
        """Fixed stars that twinkle, with lines that slowly light up between neighbours."""
        buf = bytearray(512 * 3)
        rnd = random.Random(5)
        stars = [(rnd.randrange(8), rnd.randrange(8), rnd.randrange(8)) for _ in range(12)]
        p = f / total
        for i, (a, b) in enumerate(zip(stars, stars[1:] + stars[:1])):
            glow = math.sin(math.pi * ((p * 2 + i / len(stars)) % 1.0)) ** 4
            for s in range(1, 8):
                u = s / 8.0
                All3DGenerators._splat(buf, a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u,
                                       a[2] + (b[2] - a[2]) * u, (60, 90, 200), 0.6 * glow)
        for i, (x, y, z) in enumerate(stars):
            tw = 0.6 + 0.4 * math.sin(2 * math.pi * (p * (2 + i % 3)) + i)
            All3DGenerators._put(buf, x, y, z, (255, 250, 220), tw)
        return buf

    @staticmethod
    def snow_globe(t, f, total):
        """Snow swirling round a sphere, then settling on a white floor."""
        buf = bytearray(512 * 3)
        rnd = random.Random(19)
        p = f / total
        for _ in range(26):
            r, a0, off, k = rnd.uniform(1.2, 3.4), rnd.uniform(0, 6.28), rnd.random(), rnd.choice((1, 2))
            u = (p * k + off) % 1.0
            ang = a0 + 2 * math.pi * p * 2
            All3DGenerators._splat(buf, 3.5 + r * math.cos(ang), 3.5 + r * math.sin(ang), 7.5 - u * 7.5,
                                   (230, 240, 255), 0.9)
        for y in range(8):
            for x in range(8):
                if math.hypot(x - 3.5, y - 3.5) < 3.8:
                    All3DGenerators._put(buf, x, y, 0, (120, 140, 170))
        return buf

    @staticmethod
    def confetti(t, f, total):
        """Bright confetti pieces in every colour, tumbling down."""
        buf = bytearray(512 * 3)
        rnd = random.Random(31)
        p = f / total
        for _ in range(30):
            x0, y0, off, k, hue = rnd.uniform(0, 7), rnd.uniform(0, 7), rnd.random(), rnd.choice((1, 2)), rnd.random()
            u = (p * k + off) % 1.0
            ph = 2 * math.pi * (p * k * 3 + off)
            All3DGenerators._splat(buf, x0 + 0.8 * math.sin(ph), y0 + 0.8 * math.cos(ph), 8.0 - u * 9.0,
                                   All3DGenerators._hsv(hue, 1.0, 1.0))
        return buf

    DIGITS = {  # 3x5 font, rows top to bottom
        "0": ["111", "101", "101", "101", "111"], "1": ["010", "110", "010", "010", "111"],
        "2": ["111", "001", "111", "100", "111"], "3": ["111", "001", "011", "001", "111"],
        "4": ["101", "101", "111", "001", "001"], "5": ["111", "100", "111", "001", "111"],
        "6": ["111", "100", "111", "101", "111"], "7": ["111", "001", "010", "010", "010"],
        "8": ["111", "101", "111", "101", "111"], "9": ["111", "101", "111", "001", "111"]}

    @staticmethod
    def time_frames(hh, mm, twelve_hour=False):
        """Two frames for the app-drawn clock: hours (warm) then minutes (cool), on the front two layers.
        In 12-hour mode the hour has no leading zero and a purple bar on top means PM."""
        frames = []
        pm = hh >= 12
        hour_text = f"{(hh % 12) or 12:>2d}" if twelve_hour else f"{hh:02d}"
        for text, color, marker in ((hour_text, (255, 140, 30), (0, 6)), (f"{mm:02d}", (40, 200, 255), (7, 6))):
            buf = bytearray(512 * 3)
            for d, ch in enumerate(text):
                x0 = 0 if d == 0 else 5
                if ch == " ":
                    continue
                for row, bits in enumerate(All3DGenerators.DIGITS[ch]):
                    for col, bit in enumerate(bits):
                        if bit == "1":
                            for y in (0, 1):
                                All3DGenerators._put(buf, x0 + col, y, 6 - row, color, 1.0 if y == 0 else 0.35)
            # small marker in the top corner tells hours (left) from minutes (right)
            All3DGenerators._put(buf, marker[0], 0, 7, (255, 255, 255))
            if twelve_hour and pm:
                for x in (3, 4):
                    All3DGenerators._put(buf, x, 0, 7, (190, 60, 255))
            frames.append(buf)
        return frames

    @staticmethod
    def pizza(t, f, total):
        """Easter egg: an upright pepperoni pizza slice spinning around the vertical axis."""
        buf = bytearray(512 * 3)
        theta = (f / total) * 2 * math.pi
        c, s_ = math.cos(theta), math.sin(theta)
        pepperoni = [(-1.0, 4.6), (0.9, 3.0), (1.2, 5.6), (-0.3, 2.0)]
        for z in range(8):
            for y in range(8):
                for x in range(8):
                    dx, dy = x - 3.5, y - 3.5
                    u, w = dx * c + dy * s_, -dx * s_ + dy * c
                    if abs(w) > 0.75 or abs(u) > 0.48 * (z + 0.8):
                        continue
                    if z >= 7:
                        col = (190, 95, 20)                                  # crust
                    elif any((u - pu) ** 2 + (z - pz) ** 2 < 0.8 for pu, pz in pepperoni):
                        col = (230, 25, 10)                                  # pepperoni
                    else:
                        col = (255, 185, 30)                                 # cheese
                    All3DGenerators._put(buf, x, y, z, col)
        return buf

    @staticmethod
    def music_equalizer(t, f, total):
        buf = bytearray(512 * 3)
        phase = (f / total) * 2 * math.pi
        for col_x in range(8):
            h = int(round(3.5 + 3.0 * math.sin(col_x * 0.8 + phase * 2)))
            for z in range(clamp(h) + 1):
                idx = (z * 64) + (3 * 8) + col_x
                buf[idx*3] = clamp(40 + z * 30)
                buf[idx*3 + 1] = clamp(255 - z * 20)
                buf[idx*3 + 2] = 120
        return buf


# ==============================================================================
# TKINTER GRAPHICAL USER INTERFACE
# ==============================================================================
# Smoothness (r5). Each preset has a natural loop length; the app fits as many frames into it as the
# chosen smoothness allows. More frames = smoother motion but a longer upload.
LOOP_SECONDS = {"fairies": 8.0, "fire": 3.0, "wave": 4.0, "rain": 3.0, "snow": 8.0, "sparkle": 4.0,
                "fireworks": 4.0, "vortex": 3.0, "matrix_rain": 4.0, "tesseract": 8.0, "jellyfish": 4.0,
                "dna": 4.0, "acoustic": 3.0, "aurora": 6.0, "lava_lamp": 10.0, "galaxy": 8.0, "heartbeat": 1.6,
                "warp_speed": 2.0, "plasma": 8.0, "bouncing_balls": 6.0, "rainbow_spin": 4.0, "pizza": 2.0,
                "sunset": 10.0, "constellation": 6.0, "snow_globe": 8.0, "confetti": 5.0}
SMOOTHNESS = {"light": (100, 40), "smooth": (50, 100), "ultra": (40, 150)}   # (target ms per frame, max frames)


def motion_plan(gen_func, smoothness="smooth", speed=1.0, fallback_s=2.0):
    """Return (num_frames, interval_ms) for a generator at the chosen smoothness and speed."""
    loop_s = LOOP_SECONDS.get(getattr(gen_func, "__name__", ""), fallback_s) / max(0.25, speed)
    frame_ms, max_frames = SMOOTHNESS.get(smoothness, SMOOTHNESS["smooth"])
    frames = max(12, min(max_frames, int(round(loop_s * 1000 / frame_ms))))
    interval = max(16, int(round(loop_s * 1000 / frames / 8.0)) * 8)   # the cube counts in 8 ms steps
    return frames, interval


def render_frames(generator_func, num_frames, interval_ms=100):
    return [normalize_frame(generator_func(i * (interval_ms / 1000.0), i, num_frames))
            for i in range(num_frames)]


# ─────────────────────────── Animation files (JSON / VOX) ───────────────────────────

class Animation:
    def __init__(self, name, frames, interval_ms=100, intensity=255, opcode=OPCODE_PAINT,
                 anim_id=None, version=1, raw_interval=None, raw_binary=None):
        self.name = name
        self.frames = [normalize_frame(f) for f in frames] or [bytearray(FRAME_BYTES)]
        self.interval_ms = int(interval_ms)
        self.intensity = clamp(intensity)
        self.opcode = opcode
        # Set for animations recovered from the official app, so the cube sees the original
        # ID / version / interval byte (and, for binary ones, the original data blob).
        self.anim_id = anim_id
        self.version = version
        self.raw_interval = raw_interval
        self.raw_binary = raw_binary
        # What the preview shows when it differs from what is sent: an on-cube program has no frames of its own,
        # so its preview comes from the emulator (bundled in stock/previews.bin).
        self.preview_frames = None
        self.preview_ms = None
        self.description = ""
        self.group = ""

    def __len__(self):
        return len(self.frames)

    @property
    def shown_frames(self):
        return self.preview_frames or self.frames

    @property
    def shown_ms(self):
        return self.preview_ms or self.interval_ms


# ---------------- built-in stock presets (bundled from the Tittle cloud dump, see cloud-tools/) ----------------
def data_path(*parts):
    """A file shipped next to the app (or inside the frozen Windows/Mac app)."""
    for base in (getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))):
        p = os.path.join(base, *parts)
        if base and os.path.exists(p):
            return p
    return None


class PreviewStore:
    """Emulated preview frames of on-cube programs: stock/previews.bin, made by cloud-tools/make_stock_bundle.py.
    Format TPV2: b"TPV2", u16 count, then per program u32 id, u16 version, u16 ms, u16 frames, u32 size, zlib(frames)."""

    def __init__(self, path=None):
        self.index = {}
        self.blob = b""
        path = path or data_path("stock", "previews.bin")
        if not path:
            return
        try:
            with open(path, "rb") as f:
                self.blob = f.read()
            if self.blob[:4] != b"TPV2":
                self.blob = b""
                return
            n, = struct.unpack_from("<H", self.blob, 4)
            pos = 6
            for _ in range(n):
                aid, ver, ms, nf, size = struct.unpack_from("<IHHHI", self.blob, pos)
                pos += 14
                self.index[(aid, ver)] = (ms, nf, pos, size)
                pos += size
        except Exception:
            self.index, self.blob = {}, b""

    def get(self, anim_id, version):
        e = self.index.get((anim_id, version))
        if not e:
            return None
        ms, nf, pos, size = e
        raw = zlib.decompress(self.blob[pos:pos + size])
        return ms, [bytearray(raw[i * FRAME_BYTES:(i + 1) * FRAME_BYTES]) for i in range(nf)]


def attach_preview(anim, store):
    """Give an on-cube program its emulated preview, if the store has one."""
    if anim is not None and anim.raw_binary and anim.preview_frames is None and anim.anim_id is not None:
        got = store.get(anim.anim_id, anim.version or 1) if store else None
        if got:
            anim.preview_ms, anim.preview_frames = got
    return anim


STOCK_GROUP_ORDER = ["Mood", "Soothe", "Game", "Expression", "Festive", "Food & Drinks",
                     "Weather", "Others", "Constellations"]


# r19: presets made for this app that had the same name as another preset (Chad: every name unique; stock names stay)
RENAMED_R19 = {"gen:🧚 Fairies": "gen:🧚 Fairies 2.0", "gen:🌊 Wave": "gen:🌊 Wave 2.0", "gen:🌅 Sunset": "gen:🌅 Sunset 2.0", "gen:🫧 Lava Lamp": "gen:🫧 Lava Lamp 2.0", "gen:🔥 Fireplace": "gen:🔥 Fireplace 2.0", "gen:🎊 Confetti": "gen:🎊 Confetti 2.0", "gen:🌧️ Rain": "gen:🌧️ Rain 2.0", "gen:❄️ Snow": "gen:❄️ Snow 2.0", "gen:❤️ Heartbeat": "gen:❤️ Beating Heart", "gen:🌌 Aurora": "gen:🌌 Northern Lights", "gen:🌀 Spiral Galaxy": "gen:🌀 Galaxy Swirl"}
RENAMED_GRADIENTS_R19 = {"Sunset": "Sunset Glow", "Ocean": "Ocean Deep", "Aurora": "Aurora Sky", "Candy": "Candy Floss", "Twilight": "Twilight Sky", "Rainbow": "Full Rainbow"}

FAV_GROUP = "★ Favourites"               # first group in both preset views
EXPERIMENTAL_GROUP = "Experimental"     # our own on-cube programs (native/), kept apart from the stock ones


_DESCRIPTIONS = None


def stock_description(anim_id, name, emoji=False):
    """The built-in description of a stock preset (stock/descriptions.json; the cloud had none)."""
    global _DESCRIPTIONS
    if _DESCRIPTIONS is None:
        _DESCRIPTIONS = {}
        p = data_path("stock", "descriptions.json")
        try:
            if p:
                with open(p, encoding="utf-8") as fh:
                    _DESCRIPTIONS = json.load(fh)
        except Exception:
            _DESCRIPTIONS = {}
    d = _DESCRIPTIONS.get("by_id", {}).get(str(anim_id))
    if not d and emoji:
        d = _DESCRIPTIONS.get("by_name", {}).get(name)
    return d or ""


def load_stock_presets():
    """All bundled presets: [(group name, Animation)], the 138 stock ones plus our native programs."""
    import gzip
    out = []
    for fname in ("stock_presets.json.gz", "native_presets.json.gz"):
        path = data_path("stock", fname)
        if not path:
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                pack = json.load(fh)
        except Exception:
            continue
        anims = cloud_animations_from_json(pack) or []
        raw = [a for a in pack.get("animations", []) if isinstance(a, dict)]
        by_key = {(a.get("anim_id"), a.get("anim_version") or 1): a for a in raw}
        for an in anims:
            meta = by_key.get((an.anim_id, an.version), {})
            if meta.get("kind") in ("clock", "music"):          # our music presets live on the Music tab
                continue
            group = meta.get("group_name") or ("Mood" if an.opcode == OPCODE_MOOD else "Emoji")
            if meta.get("group_kind") == "Native" or group.startswith("Native"):
                group = EXPERIMENTAL_GROUP
            if "constellation" in group.lower():
                group = "Constellations"
            an.group = group
            is_emoji = an.name.startswith("Emoji · ")
            an.name = re.sub(r"^(Mood|Emoji) · ", "", an.name)
            an.description = meta.get("description", "") or stock_description(an.anim_id, an.name, is_emoji)
            an.native_timer = meta.get("timer")            # our own programs: the speed slider can change it
            out.append((group, an))
    rank = {g: i for i, g in enumerate(STOCK_GROUP_ORDER)}
    out.sort(key=lambda ga: (rank.get(ga[0], 99), ga[0]))
    return out


def _parse_color(v):
    if isinstance(v, str):
        h = v.strip().lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
            raise ValueError(f"bad colour {v!r}")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    if isinstance(v, (list, tuple)) and len(v) >= 3:
        return clamp(v[0]), clamp(v[1]), clamp(v[2])
    if isinstance(v, int):
        return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF
    raise ValueError(f"bad colour {v!r}")


def _parse_voxel_list(voxels):
    buf = bytearray(FRAME_BYTES)
    for v in voxels:
        if isinstance(v, dict):
            x, y, z = int(v["x"]), int(v["y"]), int(v["z"])
            if "color" in v or "colour" in v or "c" in v:
                rgb = _parse_color(v.get("color", v.get("colour", v.get("c"))))
            else:
                rgb = (clamp(v.get("r", 0)), clamp(v.get("g", 0)), clamp(v.get("b", 0)))
        else:
            x, y, z = int(v[0]), int(v[1]), int(v[2])
            rgb = _parse_color(v[3]) if len(v) == 4 else (clamp(v[3]), clamp(v[4]), clamp(v[5]))
        if 0 <= x < 8 and 0 <= y < 8 and 0 <= z < 8:
            i = voxel_index(x, y, z) * 3
            buf[i:i + 3] = bytes(rgb)
    return buf


def _parse_frame(fr):
    if isinstance(fr, str):
        compact = re.sub(r"\s", "", fr)
        if re.fullmatch(r"[0-9a-fA-F]*", compact) and len(compact) == FRAME_BYTES * 2:
            return bytearray(bytes.fromhex(compact))           # hex
        try:
            data = base64.b64decode(compact, validate=True)      # base64 (web editor)
        except Exception:
            data = None
        if data is None or len(data) != FRAME_BYTES:
            raise ValueError(f"frame string is neither {FRAME_BYTES}-byte hex nor base64")
        return bytearray(data)
    if isinstance(fr, dict):
        if "voxels" in fr:
            return _parse_voxel_list(fr["voxels"])
        if "data" in fr:
            return _parse_frame(fr["data"])
        raise ValueError("frame object needs 'voxels' or 'data'")
    if isinstance(fr, list):
        if len(fr) == FRAME_BYTES and all(isinstance(b, (int, float)) for b in fr):
            return bytearray(clamp(b) for b in fr)
        if len(fr) == 512 and all(isinstance(p, (list, tuple)) and len(p) == 3 for p in fr):
            return bytearray(clamp(c) for p in fr for c in p)
        return _parse_voxel_list(fr)
    raise ValueError(f"unrecognised frame of type {type(fr).__name__}")


def _parse_opcode(v):
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("paint", "custom"):
            return OPCODE_PAINT
        if s == "mood":
            return OPCODE_MOOD
        return int(s, 0)
    return int(v)


def animation_from_json(obj, fallback_name="Imported"):
    if isinstance(obj, list):
        obj = {"frames": obj}
    if "frames" not in obj:
        raise ValueError("JSON has no 'frames' list")
    frames = [_parse_frame(fr) for fr in obj["frames"]]
    if not frames:
        raise ValueError("'frames' is empty")
    return Animation(
        name=obj.get("name", fallback_name),
        frames=frames,
        interval_ms=obj.get("interval_ms", obj.get("intervalMs", 100)),
        intensity=obj.get("intensity", 255),
        opcode=_parse_opcode(obj.get("opcode", OPCODE_PAINT)),
    )


def animation_to_json(anim):
    return {
        "format": "tittle-animation",
        "version": 1,
        "name": anim.name,
        "interval_ms": anim.interval_ms,
        "intensity": anim.intensity,
        "opcode": f"0x{anim.opcode:02X}",
        "voxel_index": "z*64 + y*8 + x",
        "encoding": "hex",
        "frames": [bytes(f).hex() for f in anim.frames],
    }


def load_json_animation(path):
    with open(path, "r", encoding="utf-8") as f:
        obj = json.load(f)
    return animation_from_json(obj, os.path.splitext(os.path.basename(path))[0])


def load_bin_animation(path):
    """Read a raw wire dump: 18-byte 0x90/0x50 header followed by 0x21/0x22/0x23 chunks."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 18 or data[0] not in (OPCODE_PAINT, OPCODE_MOOD):
        raise ValueError("file does not start with a 0x90 or 0x50 animation header")
    opcode = data[0]
    num_frames = (data[1] << 8) | data[2]
    interval_ms = data[3] * (8 if opcode == OPCODE_PAINT else 10)
    intensity = data[9]
    frames = [bytearray(FRAME_BYTES) for _ in range(num_frames)]
    offsets = {0x21: (0, 515), 0x22: (510, 515), 0x23: (1020, 521)}
    pos = 18
    while pos < len(data):
        kind = data[pos]
        if kind not in offsets:
            raise ValueError(f"unexpected byte 0x{kind:02X} at offset {pos}")
        start, length = offsets[kind]
        fi = (data[pos + 1] << 8) | data[pos + 2]
        if fi >= num_frames:
            raise ValueError(f"chunk for frame {fi} but header says {num_frames} frames")
        payload = data[pos + 3:pos + length - 2]
        frames[fi][start:start + len(payload)] = payload
        pos += length
    name = os.path.splitext(os.path.basename(path))[0]
    return Animation(name, [from_device(f) for f in frames], interval_ms, intensity, opcode)


def save_json_animation(anim, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(animation_to_json(anim), f, indent=1)


def _magicavoxel_default_palette():
    """MagicaVoxel's built-in palette (index 0 unused), used when a .vox has no RGBA chunk."""
    pal = [(0, 0, 0)]
    steps = [0xFF, 0xCC, 0x99, 0x66, 0x33, 0x00]
    for r in steps:
        for g in steps:
            for b in steps:
                if (r, g, b) != (0, 0, 0):
                    pal.append((r, g, b))
    ramp = [0xEE, 0xDD, 0xBB, 0xAA, 0x88, 0x77, 0x55, 0x44, 0x22, 0x11]
    pal += [(v, 0, 0) for v in ramp] + [(0, v, 0) for v in ramp] + \
           [(0, 0, v) for v in ramp] + [(v, v, v) for v in ramp]
    return pal


def load_vox_animation(path, interval_ms=150):
    """Read a MagicaVoxel .vox file. Returns (Animation, warnings list)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"VOX ":
        raise ValueError("not a MagicaVoxel .vox file")

    models, sizes, palette = [], [], None
    pos = 8
    # MAIN chunk header, then its children are a flat list of chunks
    if data[pos:pos + 4] != b"MAIN":
        raise ValueError("missing MAIN chunk")
    _, main_content, main_children = data[pos:pos + 4], *struct.unpack_from("<II", data, pos + 4)
    pos += 12 + main_content
    end = min(len(data), pos + main_children)
    while pos + 12 <= end:
        cid = data[pos:pos + 4]
        csize, chsize = struct.unpack_from("<II", data, pos + 4)
        body = data[pos + 12:pos + 12 + csize]
        if cid == b"SIZE":
            sizes.append(struct.unpack_from("<III", body, 0))
        elif cid == b"XYZI":
            (n,) = struct.unpack_from("<I", body, 0)
            models.append([tuple(body[4 + i * 4:8 + i * 4]) for i in range(n)])
        elif cid == b"RGBA":
            palette = [(0, 0, 0)] + [tuple(body[i * 4:i * 4 + 3]) for i in range(255)]
        pos += 12 + csize + chsize

    if not models:
        raise ValueError("no voxel models in file")
    if palette is None:
        palette = _magicavoxel_default_palette()

    warnings = []
    for i, size in enumerate(sizes):
        if any(s > 8 for s in size):
            warnings.append(f"model {i} is {size[0]}x{size[1]}x{size[2]}; voxels outside 8x8x8 were cropped")
    frames, dropped = [], 0
    for voxels in models:
        buf = bytearray(FRAME_BYTES)
        for x, y, z, ci in voxels:
            if x < 8 and y < 8 and z < 8:
                j = voxel_index(x, y, z) * 3
                buf[j:j + 3] = bytes(palette[ci])
            else:
                dropped += 1
        frames.append(buf)
    if dropped:
        warnings.append(f"{dropped} voxel(s) outside the cube were dropped")
    name = os.path.splitext(os.path.basename(path))[0]
    return Animation(name, frames, interval_ms=interval_ms), warnings


def load_app_database(path):
    """Read animations cached by the official Android app (tittle.db, an ORMLite SQLite file).
    Returns (animations, notes). Mood group = 1 (header 0x50), other groups are emoji (0x20)."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]

        def cols(t):
            return {r[1].lower(): r[1] for r in con.execute(f'PRAGMA table_info("{t}")')}
        anim_t = next((t for t in tables if {"time_interval", "version", "group_id"} <= set(cols(t))), None)
        frame_t = next((t for t in tables if {"frame_order", "data"} <= set(cols(t))), None)
        if not anim_t:
            con.close()
            return generic_sqlite_animations(path)
        fc = cols(frame_t) if frame_t else {}
        fk = fc.get("animation_id") or fc.get("animationid")
        animations, notes = [], []
        for row in con.execute(f'SELECT * FROM "{anim_t}" ORDER BY group_id, id'):
            keys = {k.lower(): k for k in row.keys()}
            get = lambda k, d=None: row[keys[k]] if k in keys and row[keys[k]] is not None else d
            aid, name, group = get("id", 0), get("name") or f"Animation {get('id')}", get("group_id", 0)
            opcode = OPCODE_MOOD if group == 1 else 0x20
            frames, blob = [], get("binarybyte")
            if frame_t and fk:
                for fr in con.execute(f'SELECT data FROM "{frame_t}" WHERE "{fk}" = ? ORDER BY frame_order', (aid,)):
                    buf = bytearray(FRAME_BYTES)
                    try:
                        for idx, rgb in json.loads(fr[0] or "{}").items():
                            i = int(idx)
                            if 0 <= i < 512:
                                buf[i * 3:i * 3 + 3] = bytes(clamp(c) for c in rgb[:3])
                    except Exception:
                        continue
                    frames.append(buf)
            if not frames and blob:
                frames = frames_from_blob(blob) or []
                if not frames:
                    notes.append(f"'{name}': binary data kept as-is (no preview)")
            frames = [from_device(f) for f in frames]
            if not frames and not blob:
                notes.append(f"'{name}': no frame data cached, skipped")
                continue
            ti = get("time_interval", 50)
            animations.append(Animation(
                f"{'Mood' if group == 1 else 'Emoji'} · {name}", frames,
                interval_ms=ti * 10 if opcode != OPCODE_PAINT else ti, intensity=255, opcode=opcode,
                anim_id=aid, version=get("version", 1), raw_interval=ti & 0xFF,
                raw_binary=bytes(blob) if (blob and not get("data_type") == 0) else None))
        return animations, notes
    finally:
        con.close()



# ─── Recovering the originals from other places (iPhone backups, unknown databases) ───
def _frames_from_value(value, depth=0):
    """Best-effort: turn one stored value (JSON text, binary blob, plist) into device-order frames."""
    if value is None or depth > 4:
        return []
    if isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
        if data.startswith(b"bplist") or data.startswith(b"<?xml"):
            try:
                import plistlib
                return _frames_from_value(plistlib.loads(data), depth + 1)
            except Exception:
                return []
        if b"\xff\xff\xff\xff" in data:
            fr = frames_from_blob(data)
            if fr:
                return fr
        if len(data) >= FRAME_BYTES and len(data) % FRAME_BYTES == 0:
            return [bytearray(data[i:i + FRAME_BYTES]) for i in range(0, len(data), FRAME_BYTES)]
        try:
            fr = rle_decompress(data)
            if len(fr) == FRAME_BYTES:
                return [bytearray(fr)]
        except Exception:
            pass
        try:
            value = data.decode("utf-8")
        except Exception:
            return []
    if isinstance(value, str):
        t = value.strip()
        if not t or t[0] not in "{[":
            return []
        try:
            value = json.loads(t)
        except Exception:
            return []
    if isinstance(value, dict):
        keys = list(value.keys())
        if keys and all(str(k).isdigit() for k in keys):           # {"idx": [r, g, b, ...]}
            buf = bytearray(FRAME_BYTES)
            for k, rgb in value.items():
                i = int(k)
                if 0 <= i < 512 and isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
                    buf[i * 3:i * 3 + 3] = bytes(clamp(c) for c in rgb[:3])
            return [buf]
        out = []
        for v in value.values():
            out += _frames_from_value(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            out += _frames_from_value(v, depth + 1)
        return out
    return []


def generic_sqlite_animations(path):
    """Scan any SQLite database (e.g. the iPhone app's Core Data store) for animation frames."""
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    animations, notes = [], []
    try:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for t in tables:
            cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")')]
            low = {c.lower(): c for c in cols}
            name_c = next((low[c] for c in low if "name" in c or "title" in c), None)
            int_c = next((low[c] for c in low if "interval" in c), None)
            fk_c = next((low[c] for c in low if "anim" in c and not c.endswith("data")), None)
            ord_c = next((low[c] for c in low if "order" in c or c in ("zindex", "index", "position")), None)
            groups = {}
            try:
                rows = list(con.execute(f'SELECT * FROM "{t}"'))
            except Exception:
                continue
            for n, row in enumerate(rows):
                frames = []
                for c in cols:
                    if c in (name_c, int_c, fk_c, ord_c):
                        continue
                    frames += _frames_from_value(row[c])
                if not frames:
                    continue
                if len(frames) == 1 and fk_c and row[fk_c] is not None:       # one frame per row
                    key = (t, row[fk_c])
                    groups.setdefault(key, {"frames": [], "name": None, "interval": None})
                    groups[key]["frames"].append(((row[ord_c] if ord_c else n) or 0, frames[0]))
                    continue
                label = (row[name_c] if name_c else None) or f"{t} #{n + 1}"
                itv = row[int_c] if int_c and isinstance(row[int_c], (int, float)) else 100
                animations.append(Animation(str(label), [from_device(f) for f in frames], int(itv) or 100))
            for (tt, fk), g in groups.items():
                ordered = [f for _, f in sorted(g["frames"], key=lambda p: p[0])]
                animations.append(Animation(f"{tt} · animation {fk}", [from_device(f) for f in ordered], 100))
        if not animations:
            notes.append(f"No animation frames found in {os.path.basename(path)} (tables: {', '.join(tables)[:200]})")
        return animations, notes
    finally:
        con.close()


def _cloud_frame(data):
    """One frame from the Tittle cloud API: JSON {"index": [r, g, b, 1]} in the cube's byte order."""
    if isinstance(data, str):
        try:
            data = json.loads(data or "{}")
        except Exception:
            return None
    if not isinstance(data, dict):
        return None
    buf = bytearray(FRAME_BYTES)
    for k, rgb in data.items():
        try:
            i = int(k)
        except (TypeError, ValueError):
            continue
        if 0 <= i < 512 and isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
            buf[i * 3:i * 3 + 3] = bytes(clamp(c) for c in rgb[:3])
    return buf


def cloud_animations_from_json(obj):
    """Presets dumped from app.tittlelight.com, by tittle_cloud_dump.py or the patched Android app:
    - a raw API reply {"animations": [{id, name, version, group_id, time_interval, frames: [{frame_order, data}]}]}
    - a pack {"format": "tittle-animation-pack", "animations": [tittle-animation objects with anim_id etc.]}
    Returns None when obj is neither, so other readers can try."""
    if not isinstance(obj, dict) or not isinstance(obj.get("animations"), list):
        return None
    items = [a for a in obj["animations"] if isinstance(a, dict)]
    if obj.get("format") == "tittle-animation-pack":
        out = []
        for a in items:
            frames = []
            fl = a.get("frames")
            for fr in (fl if isinstance(fl, list) else []):      # on-cube programs say "frames": 1
                try:
                    frames.append(_parse_frame(fr))
                except Exception:
                    pass
            if str(a.get("frame_order", obj.get("frame_order", ""))).lower() == "device":
                frames = [from_device(f) for f in frames]
            blob = None
            if a.get("raw_binary_b64"):
                try:
                    blob = base64.b64decode(a["raw_binary_b64"])
                except Exception:
                    blob = None
            if not frames and blob:
                frames = [from_device(f) for f in (frames_from_blob(blob) or [])]
            if not frames and not blob:
                continue
            out.append(Animation(str(a.get("name") or a.get("anim_id"))[:60], frames,
                                 interval_ms=a.get("interval_ms", 100), intensity=a.get("intensity", 255),
                                 opcode=_parse_opcode(a.get("opcode", OPCODE_MOOD)),
                                 anim_id=a.get("anim_id"), version=a.get("anim_version") or 1,
                                 raw_interval=a.get("raw_interval"), raw_binary=blob))
        return out
    if not items or not any("frames" in a or "time_interval" in a for a in items):
        return None
    out = []
    for a in items:
        if a.get("data_type") == 1 or a.get("binary_data"):
            continue        # runs as a program on the cube: its data is in the preset pack, not in this reply
        fr = sorted((f for f in a.get("frames") or [] if isinstance(f, dict)),
                    key=lambda f: f.get("frame_order") or 0)
        frames = [x for x in (_cloud_frame(f.get("data")) for f in fr) if x]
        if not frames:
            continue
        mood = a.get("group_id") == 1 or a.get("animation_type") == 1
        ti = a.get("time_interval") or 50
        out.append(Animation(f"{'Mood' if mood else 'Emoji'} · {a.get('name') or a.get('id')}"[:60],
                             [from_device(f) for f in frames], interval_ms=ti * 10, intensity=255,
                             opcode=OPCODE_MOOD if mood else 0x20, anim_id=a.get("id"),
                             version=a.get("version") or 1, raw_interval=ti & 0xFF))
    return out


# ---------------- clock faces and music visualisers (cloud group types 4 and 5) ----------------
CM_KINDS = {4: "clock", 5: "music"}
CM_OPCODES = {"clock": 0x34, "music": 0x41}


def clock_music_from_dump(folder):
    """Clock faces and music visualisers from a TittleDump folder (cloud-tools/tittle_cloud_dump.py): the cube asks
    for them ('data not ready') the same way it does for moods, so with their data the app can send them.
    Returns a tittle-animation-pack dict (frames in device order), or None if the folder has none."""
    anims = []
    for gtype, kind in CM_KINDS.items():
        gpath = os.path.join(folder, f"groups_type{gtype}.json")
        if not os.path.exists(gpath):
            continue
        try:
            groups = json.load(open(gpath, encoding="utf-8")).get("groups") or []
        except Exception:
            continue
        for g in groups:
            apath = os.path.join(folder, f"animations_group_{g.get('id')}.json")
            if not os.path.exists(apath):
                continue
            try:
                items = json.load(open(apath, encoding="utf-8")).get("animations") or []
            except Exception:
                continue
            for a in items:
                bpath = os.path.join(folder, "binary", f"{a.get('id')}_v{a.get('version')}.bin.txt")
                blob64 = open(bpath, encoding="ascii").read().strip() if os.path.exists(bpath) else None
                fr = sorted((f for f in a.get("frames") or [] if isinstance(f, dict)),
                            key=lambda f: f.get("frame_order") or 0)
                frames = [x.hex() for x in (_cloud_frame(f.get("data")) for f in fr) if x]
                if not frames and not blob64:
                    continue
                ti = a.get("time_interval") or 50
                anims.append({"format": "tittle-animation", "version": 1, "name": str(a.get("name") or a.get("id")),
                              "kind": kind, "group_name": g.get("name") or kind.title(),
                              "opcode": "0x%02X" % CM_OPCODES[kind], "anim_id": a.get("id"),
                              "anim_version": a.get("version") or 1, "raw_interval": ti & 0xFF, "interval_ms": ti * 10,
                              "intensity": 255, "frame_order": "device", "raw_binary_b64": blob64,
                              "frames": frames or 1})
    if not anims:
        return None
    return {"format": "tittle-animation-pack", "version": 1, "source": "app.tittlelight.com (clock and music)",
            "frame_order": "device", "animations": anims}


def user_clock_music_path(config_file):
    return os.path.join(os.path.dirname(os.path.abspath(config_file)), "tittle_clock_music.json.gz")


def load_clock_music(config_file):
    """{'clock': [Animation], 'music': [Animation]} from the bundled stock/clock_music.json.gz and from any
    TittleDump folder imported in the app (saved next to the config file)."""
    import gzip
    out, seen = {"clock": [], "music": []}, set()
    for path in (data_path("stock", "clock_music.json.gz"), data_path("stock", "native_presets.json.gz"),
                 user_clock_music_path(config_file)):
        if not path or not os.path.exists(path):
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                pack = json.load(fh)
        except Exception:
            continue
        meta = {(a.get("anim_id"), a.get("anim_version") or 1): a for a in pack.get("animations", [])
                if isinstance(a, dict)}
        for an in cloud_animations_from_json(pack) or []:
            m = meta.get((an.anim_id, an.version), {})
            if m.get("group_kind") == "Native" and m.get("kind") not in ("clock", "music"):
                continue                                         # native moods are on the Custom Presets tab
            kind = m.get("kind") or ("music" if an.opcode == 0x41 else "clock")
            if kind not in out or (an.anim_id, an.version) in seen:
                continue
            seen.add((an.anim_id, an.version))
            an.group = m.get("group_name", kind.title())
            an.description = m.get("description", "") or stock_description(an.anim_id, an.name)
            out[kind].append(an)
    return out


def _anims_from_json(obj, label, depth=0):
    """A downloaded animation is probably JSON with a name/ID/version/interval and a list of frames.
    Keep that information when it's there; a list of such objects gives one animation each."""
    if depth > 3:
        return []
    cloud = cloud_animations_from_json(obj)
    if cloud is not None:
        return cloud
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj[:5]):
        out = []
        for x in obj:
            out += _anims_from_json(x, label, depth + 1)
        if out:
            return out
    if isinstance(obj, dict):
        low = {str(k).lower(): k for k in obj}
        fkey = next((low[k] for k in low if "frame" in k), None)
        if fkey is not None:
            fr = _frames_from_value(obj[fkey])
            if fr:
                get = lambda *names: next((obj[low[n]] for n in names if n in low), None)
                name = get("name", "title") or label
                aid = get("id", "animation_id", "anim_id", "animationid")
                ver = get("version")
                itv = get("time_interval", "interval", "timeinterval")
                a = Animation(str(name)[:60], [from_device(x) for x in fr], 100)
                try:
                    a.anim_id = int(aid) if aid is not None else None
                    a.version = int(ver) if ver is not None else 1
                    if itv is not None:
                        a.raw_interval = int(itv)
                except (TypeError, ValueError):
                    pass
                return [a]
        out = []
        for k in obj:
            if isinstance(obj[k], (list, dict)):
                out += _anims_from_json(obj[k], f"{label} · {k}", depth + 1)
        return out
    return []


def _json_anims_in_sqlite(path):
    """Cache databases (e.g. Apple's Cache.db) keep whole downloads in one cell: read them as JSON."""
    out = []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            for row in con.execute(f'SELECT * FROM "{t}" LIMIT 20000'):
                for v in row:
                    if isinstance(v, (bytes, str)) and len(v) > 20:
                        data = v.encode("utf-8") if isinstance(v, str) else v
                        if data[:2] == b"\x1f\x8b":
                            import gzip
                            try:
                                data = gzip.decompress(data)
                            except Exception:
                                continue
                        if data.lstrip()[:1] in (b"{", b"["):
                            try:
                                out += _anims_from_json(json.loads(data.decode("utf-8")), t)
                            except Exception:
                                pass
    finally:
        con.close()
    return out


def animations_from_files(files):
    """Try every file (SQLite, JSON, plist, raw) for animations. files = [(label, path)]."""
    animations, notes = [], []
    # Preset packs (tittle_presets.json from a cloud dump) first: they know mood vs emoji for sure,
    # so they win over the raw API replies dumped next to them when duplicates are removed.
    files = sorted(files, key=lambda lp: 0 if "tittle_presets" in os.path.basename(lp[1]).lower() else 1)
    for label, p in files:
        try:
            with open(p, "rb") as f:
                head = f.read(16)
            if head.startswith(b"SQLite format 3"):
                a, n = load_app_database(p)
                named = _json_anims_in_sqlite(p)
                if named and all(x.anim_id is None for x in a):
                    a = named                      # whole downloads with their names and IDs beat loose frames
            else:
                with open(p, "rb") as f:
                    data = f.read()
                if data[:2] == b"\x1f\x8b":              # gzip (some cached downloads are stored compressed)
                    import gzip
                    data = gzip.decompress(data)
                a = []
                t = data.lstrip()[:1]
                if t in (b"{", b"["):
                    try:
                        a = _anims_from_json(json.loads(data.decode("utf-8")), os.path.basename(label))
                    except Exception:
                        a = []
                if not a:
                    fr = _frames_from_value(data)
                    a = [Animation(os.path.basename(label), [from_device(x) for x in fr], 100)] if fr else []
                n = []
            for anim in a:
                anim.name = f"{anim.name}"[:60]
            animations += a
            notes += n
            if a:
                notes.append(f"{label}: {len(a)} animation(s)")
        except Exception as e:
            notes.append(f"{label}: skipped ({e})")
    return animations, notes


# ==============================================================================
# DESKTOP UI
# ==============================================================================
# ---------------- 3D cube preview (Pillow) ----------------
class CubeRenderer:
    """Draws the 8x8x8 cube: LEDs 1.6 units apart inside a 13.2-unit acrylic box with the 64 vertical wires, on a
    15 x 0.8 x 15 base. Pure Pillow (no OpenGL, no browser), so it packages like the rest of the app.
    r19 look (after the simulator in organisciak/cube-light, MIT): small bright LED points with a soft halo, added
    on top of each other like light (no LED hides another), brighter LEDs a little bigger with a whitish centre,
    unlit LEDs as faint beads on faint wires, on a near-black background.
    Frames are z-up app order (z*64 + y*8 + x); y=0 is the front."""

    SPACING, CORE_R, GLOW_R, BOX = 1.6, 0.17, 0.55, 13.2
    DIST = 36.0

    def __init__(self, width, height):
        from PIL import Image, ImageDraw, ImageFilter, ImageChops
        self.Image, self.ImageDraw, self.ImageFilter, self.ImageChops = Image, ImageDraw, ImageFilter, ImageChops
        self.W, self.H = int(width), int(height)
        self.ss = 2                       # cores are drawn at 2x and scaled down for smooth edges
        self._cam_key = None

    # -- camera --
    def _setup(self, yaw, pitch, zoom):
        key = (round(yaw, 2), round(pitch, 2), round(zoom, 3), self.W, self.H)
        if key == self._cam_key:
            return
        self._cam_key = key
        ca, sa = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
        cb, sb = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
        F = min(self.W, self.H) * 0.5 * self.DIST / 13.2 * zoom
        cx, cy = self.W / 2, self.H / 2 - min(self.W, self.H) * 0.01

        def proj(X, Y, Z):
            xr = X * ca + Z * sa
            zr = -X * sa + Z * ca
            yp = Y * cb + zr * sb
            zp = -Y * sb + zr * cb
            d = self.DIST + zp
            return cx + F * xr / d, cy - F * yp / d, d, F / d
        self.proj = proj
        S = self.SPACING
        pts = []
        for idx in range(512):
            z, y, x = idx // 64, (idx // 8) % 8, idx % 8
            sx, sy, d, k = proj((x - 3.5) * S, (z - 3.5) * S, (y - 3.5) * S)
            pts.append((d, idx, sx, sy, k))
        pts.sort(reverse=True)            # far to near
        self.order = pts
        self._static = self._draw_static()

    def _edges(self):
        h, b0, b1 = self.BOX / 2, -self.BOX / 2 - 0.8, -self.BOX / 2
        c = [(x, y, z) for x in (-h, h) for y in (-h, h) for z in (-h, h)]
        edges = [(a, b) for i, a in enumerate(c) for b in c[i + 1:] if sum(1 for u, v in zip(a, b) if u != v) == 1]
        return edges, b0, b1

    def _draw_static(self):
        """Background, base, back edges of the box and the wires: the same for every frame at one camera angle."""
        W, H, ss = self.W * self.ss, self.H * self.ss, self.ss
        img = self.Image.new("RGB", (W, H), (4, 5, 9))
        d = self.ImageDraw.Draw(img)
        for i in range(0, H, 4 * ss):     # soft vertical gradient
            t = i / H
            d.rectangle((0, i, W, i + 4 * ss), fill=(int(4 + 6 * t), int(5 + 6 * t), int(9 + 9 * t)))
        P = lambda X, Y, Z: (lambda r: (r[0] * ss, r[1] * ss, r[2]))(self.proj(X, Y, Z))
        # base: 15 x 0.8 x 15 under the box; draw faces far to near
        b, y0, y1 = 7.5, -self.BOX / 2 - 0.8, -self.BOX / 2
        faces = [([(-b, y1, -b), (b, y1, -b), (b, y1, b), (-b, y1, b)], (22, 24, 30)),
                 ([(-b, y0, -b), (b, y0, -b), (b, y1, -b), (-b, y1, -b)], (13, 14, 18)),
                 ([(-b, y0, b), (b, y0, b), (b, y1, b), (-b, y1, b)], (13, 14, 18)),
                 ([(-b, y0, -b), (-b, y0, b), (-b, y1, b), (-b, y1, -b)], (11, 12, 16)),
                 ([(b, y0, -b), (b, y0, b), (b, y1, b), (b, y1, -b)], (11, 12, 16))]
        shaded = []
        for pts, col in faces:
            pp = [P(*p) for p in pts]
            area = sum(pp[i][0] * pp[(i + 1) % 4][1] - pp[(i + 1) % 4][0] * pp[i][1] for i in range(4))
            shaded.append((sum(p[2] for p in pp) / 4, pp, col, area))
        for _dz, pp, col, _a in sorted(shaded, key=lambda f: -f[0]):
            d.polygon([(p[0], p[1]) for p in pp], fill=col)
        # acrylic box: faint faces, back edges
        edges, _b0, _b1 = self._edges()
        h = self.BOX / 2
        self._front_edges = []
        cen = self.proj(0, 0, 0)[2]
        for a, bb in edges:
            pa, pb = P(*a), P(*bb)
            if (pa[2] + pb[2]) / 2 > cen:
                d.line((pa[0], pa[1], pb[0], pb[1]), fill=(34, 36, 44), width=max(1, ss))
            else:
                self._front_edges.append((pa[0] / ss, pa[1] / ss, pb[0] / ss, pb[1] / ss))
        # the 64 vertical wires (cathode lines) through each column of LEDs
        S = self.SPACING
        for x in range(8):
            for y in range(8):
                X, Z = (x - 3.5) * S, (y - 3.5) * S
                pa, pb = P(X, -h, Z), P(X, 3.5 * S + 0.3, Z)
                d.line((pa[0], pa[1], pb[0], pb[1]), fill=(26, 27, 33), width=max(1, ss // 2))
        # unlit LEDs: faint beads on the wires
        for _dist, idx, sx, sy, k in self.order:
            rad = self.SPACING * 0.05 * k * ss
            X, Y = sx * ss, sy * ss
            d.ellipse((X - rad, Y - rad, X + rad, Y + rad), fill=(44, 45, 52))
        return img

    def render(self, frame, yaw=-32.0, pitch=20.0, zoom=1.0, only_z=None, gamma=None):
        self._setup(yaw, pitch, zoom)
        ss = self.ss
        img = self._static.copy()
        light = self.Image.new("RGB", (self.W * ss, self.H * ss), (0, 0, 0))
        d = self.ImageDraw.Draw(light)
        gw, gh = self.W // 2, self.H // 2
        glow = self.Image.new("RGB", (gw, gh), (0, 0, 0))
        gd = self.ImageDraw.Draw(glow)
        g = gamma or list(range(256))
        cr, gr = self.CORE_R, self.GLOW_R
        any_lit = False
        for _dist, idx, sx, sy, k in self.order:
            o = idx * 3
            r, gg, b = frame[o], frame[o + 1], frame[o + 2]
            if not (r or gg or b):
                continue
            if only_z is not None and idx // 64 != only_z:
                r, gg, b = r // 6, gg // 6, b // 6
            any_lit = True
            r, gg, b = g[r], g[gg], g[b]
            lum = max(r, gg, b) / 255.0
            size = 0.7 + 0.9 * lum                     # bright LEDs look bigger
            X, Y = sx * ss, sy * ss
            rad = cr * size * k * ss
            d.ellipse((X - rad, Y - rad, X + rad, Y + rad), fill=(r, gg, b))
            hr = rad * 0.5                              # an overdriven centre goes whitish
            w = int(110 * lum * lum)
            d.ellipse((X - hr, Y - hr, X + hr, Y + hr), fill=(min(255, r + w), min(255, gg + w), min(255, b + w)))
            grad = gr * size * k * 0.5
            gx, gy = sx * 0.5, sy * 0.5
            gd.ellipse((gx - grad, gy - grad, gx + grad, gy + grad), fill=(r * 2 // 3, gg * 2 // 3, b * 2 // 3))
        if any_lit:
            img = self.ImageChops.add(img, light)
        img = img.reduce(ss) if hasattr(img, "reduce") else img.resize((self.W, self.H))
        if any_lit:
            k_mid = self.order[256][4]
            glow = glow.filter(self.ImageFilter.GaussianBlur(max(1.0, gr * k_mid * 0.5 * 0.6)))
            img = self.ImageChops.add(img, glow.resize((self.W, self.H), self.Image.BILINEAR))
        d = self.ImageDraw.Draw(img)
        for x0, y0, x1, y1 in self._front_edges:
            d.line((x0, y0, x1, y1), fill=(52, 55, 66), width=1)
        return img


class TittleDesktopApp:
    def __init__(self, root, initial_ip=None):
        self.root = root
        self.root.title(f"Tittle Light Control Center {APP_VERSION}")
        try:
            self.ui_scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)   # 1.0 at 100 %, 1.5 at 150 % ...
        except Exception:
            self.ui_scale = 1.0
        sc = self.ui_scale
        self.root.geometry(f"{int(1060 * sc)}x{int(800 * sc)}")
        self.root.minsize(int(980 * sc), int(720 * sc))
        self.root.configure(bg="#0f172a")

        self.style = ttk.Style()
        self.style.theme_use("clam")
        self.style.configure(".", background="#0f172a", foreground="#e2e8f0", font=("Segoe UI", 9))
        self.style.configure("TNotebook", background="#0f172a", borderwidth=0)
        self.style.configure("TNotebook.Tab", background="#1e293b", foreground="#94a3b8", padding=[7, 6], font=("Segoe UI", 9, "bold"))
        self.style.map("TNotebook.Tab", background=[("selected", "#3b82f6")], foreground=[("selected", "#ffffff")])
        # Drop-down menus: a light outline and a big arrow button, so they read as menus at a glance.
        self.style.configure("Drop.TCombobox", fieldbackground="#334155", background="#2563eb", foreground="#ffffff",
                             arrowcolor="#ffffff", bordercolor="#38bdf8", lightcolor="#38bdf8", darkcolor="#38bdf8",
                             arrowsize=16, padding=[6, 3], font=("Segoe UI", 9, "bold"))
        self.style.map("Drop.TCombobox", fieldbackground=[("readonly", "#334155")],
                       foreground=[("readonly", "#ffffff")], selectbackground=[("readonly", "#334155")],
                       selectforeground=[("readonly", "#ffffff")], background=[("active", "#3b82f6")])
        self.root.option_add("*TCombobox*Listbox.background", "#1e293b")
        self.root.option_add("*TCombobox*Listbox.foreground", "#e2e8f0")
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#2563eb")
        self.root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 10))

        self.cur_r = 255
        self.cur_g = 180
        self.cur_b = 80
        self.cur_intensity = 220
        self.bright_var = tk.IntVar(value=self.cur_intensity)    # shared by the header, Lamp tab and tray

        # Worker threads must not touch Tk widgets, so they post events to this
        # queue and the Tk main loop drains it every 50 ms.
        self.events = queue.Queue()
        self.client = TittleClient(
            log_callback=self.append_log,
            status_callback=self.update_status
        )
        self.initial_ip = initial_ip
        cfg = read_config(self.client.config_file)
        if isinstance(cfg.get("orientation_r7"), dict):     # r6 settings are ignored: r7 changed the default
            ORIENTATION.update({k: v for k, v in cfg["orientation_r7"].items() if k in ORIENTATION})
        if not cfg.get("renamed_r19"):                   # keys of presets renamed in r19
            fix = lambda keys: [RENAMED_R19.get(k, k) for k in keys if isinstance(k, str)]
            g = dict(cfg.get("lamp_gradient", {}))
            if g.get("preset") in RENAMED_GRADIENTS_R19:
                g["preset"] = RENAMED_GRADIENTS_R19[g["preset"]]
            update_config(self.client.config_file, renamed_r19=True, lamp_gradient=g,
                          favourites=fix(cfg.get("favourites", [])), shuffle_exclude=fix(cfg.get("shuffle_exclude", [])))
            cfg = read_config(self.client.config_file)
        self.smooth_var = tk.StringVar(value=cfg.get("smoothness", "smooth"))
        self.speed_var = tk.DoubleVar(value=float(cfg.get("speed", 1.0)))

        self.client.on_user_action = lambda method, args: self.events.put(("call", lambda: self._other_action(method, args)))
        self.client.on_played = self._record_played
        self.current = None          # Animation in the preview, used by Export / Play on cube
        self.preview_frame = 0
        self.preview_playing = True
        self.preview_job = None

        self.previews = PreviewStore()
        self.stock = load_stock_presets()
        self.cm_library = load_clock_music(self.client.config_file)
        self._setup_tray_var()
        self._build_header()
        self._build_tabs()
        self._setup_tray()
        self._build_footer()
        if initial_ip:
            self.ip_entry.delete(0, tk.END)
            self.ip_entry.insert(0, initial_ip)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(50, self._drain_events)
        self._cube_seen = None
        self.root.after(60000, self._watch_cube)
        _n, _itv = motion_plan(All3DGenerators.aurora, self.smooth_var.get(), self.speed_var.get())
        self.set_current(Animation("Aurora", render_frames(All3DGenerators.aurora, _n, _itv), _itv, self.cur_intensity))
        self.client.log(f"Tittle Light Control Center {APP_VERSION} started (upload format: {self.client.upload_format})")
        threading.Thread(target=self._auto_start_sniff, daemon=True).start()

    def _auto_start_sniff(self):
        time.sleep(0.3)
        if self.client.sniff_and_connect(forced_ip=self.initial_ip):
            self.events.put(("ip", self.client.ip))
            time.sleep(0.5)
            info = self.client.peek_mode(timeout=2.5)       # what is the cube showing right now?
            if info:
                self.events.put(("call", lambda: self._cube_report(info, startup=True)))

    # ---- remembering what is playing, across restarts ----
    def _record_played(self, name, anim_id, version, opcode):
        """Called (from any thread) whenever this app starts an animation: remember its ID -> name, so that when
        the cube later reports 'playing ID n' (after a restart, or from a schedule) the app knows what it is."""
        try:
            cfg = read_config(self.client.config_file)
            played = cfg.get("played_ids", {})
            played.pop(str(anim_id), None)
            played[str(anim_id)] = {"name": str(name), "version": int(version or 1), "opcode": int(opcode),
                                    "at": datetime.now().strftime("%Y-%m-%d %H:%M")}
            if len(played) > 300:
                played = dict(list(played.items())[-300:])
            update_config(self.client.config_file, played_ids=played,
                          last_played={"name": str(name), "anim_id": int(anim_id), "version": int(version or 1),
                                       "opcode": int(opcode)})
        except Exception:
            pass

    def _identify(self, anim_id, version=None):
        """(name, Animation or None) for an ID the cube reports: built-in presets first, then saved ones,
        then anything this app has played before."""
        if not anim_id:
            return None, None
        for _g, a in self.stock:
            if a.anim_id == anim_id and (version in (None, 0) or a.version == version):
                return a.name, a
        for _g, a in self.stock:
            if a.anim_id == anim_id:
                return a.name, a
        for p in self._saved_presets():
            if p.get("id") == anim_id:
                return p.get("name"), None
        for kind in ("clock", "music"):
            for e in getattr(self, "cm_library", {}).get(kind, []):
                if e.anim_id == anim_id:
                    return e.name, None
        rec = read_config(self.client.config_file).get("played_ids", {}).get(str(anim_id))
        if rec:
            return rec.get("name"), None
        return None, None

    def _adopt_playing(self, info, name, anim):
        """After a restart: treat what the cube is playing as if this app had just started it, so brightness,
        the tray's On and the preview all carry on with it."""
        cl = self.client
        aid, ver, mode = info["anim_id"], info.get("version") or 1, info["mode"]
        cl.last_anim_id = aid
        if anim is not None:
            act = ("upload_frames", (anim.name, anim.frames, anim.interval_ms, info.get("intensity") or self.cur_intensity,
                                     anim.anim_id, anim.opcode, anim.version, anim.raw_interval, anim.raw_binary), {})
            self.set_current(anim)
        elif mode in (0x30, 0x34):
            act = ("sync_clock", (aid, info.get("intensity") or self.cur_intensity, ver), {})
        elif mode in (0x40, 0x41):
            act = ("set_music_mode", (aid, 50, info.get("intensity") or self.cur_intensity, ver), {})
        else:
            act = ("play_stored", (aid, ver, mode if mode in (0x20, 0x50, 0x90) else OPCODE_MOOD,
                                   info.get("intensity") or self.cur_intensity), {"name": name})
            if name:
                entry = next((e for e in self._custom_entries() if e.kind == "gen"
                              and e.name == re.sub(r"^🆕 ", "", name)), None)
                if entry:
                    self.preview_entry(entry)
        cl.last_action = cl.last_on_action = act
        if info.get("intensity"):
            self.cur_intensity = info["intensity"]
            try:
                self.bright_var.set(info["intensity"])
            except Exception:
                pass

    def _drain_events(self):
        try:
            while True:
                ev = self.events.get_nowait()
                if ev[0] == "log":
                    self._insert_log(ev[1])
                elif ev[0] == "status":
                    self.status_lbl.configure(text=ev[1], fg=ev[2])
                elif ev[0] == "call":
                    ev[1]()
                elif ev[0] == "ip" and ev[1]:
                    self.ip_entry.delete(0, tk.END)
                    self.ip_entry.insert(0, ev[1])
        except queue.Empty:
            pass
        if not getattr(self, "_quitting", False):
            self.root.after(50, self._drain_events)

    def on_close(self):
        """The window's X hides to the system tray when a tray icon is available; Quit exits."""
        if getattr(self, "tray", None) and self.tray_var.get():
            self.root.withdraw()
            if not getattr(self, "_tray_hint_shown", False):
                self._tray_hint_shown = True
                try:
                    self.tray.notify("Still running in the menu bar. Click the cube icon and choose Quit to exit."
                                     if sys.platform == "darwin" else
                                     "Still running in the system tray. Right-click the icon and choose Quit to exit.",
                                     "Tittle Light")
                except Exception:
                    pass
            return
        self.quit_app()

    def quit_app(self):
        self.client.stop_flag.set()
        if getattr(self, "tray", None) and sys.platform != "darwin":
            try:
                self.tray.stop()
            except Exception:
                pass
        # macOS (r18 crash on Quit): the menu bar icon shares Tk's own event loop there, and stopping it from inside a
        # Tk callback made Tk run a timer callback re-entrantly, which aborts Python. So on a Mac the icon is left
        # alone: main() ends the process right after the window closes, which removes the icon.
        self._quitting = True
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except Exception:
            pass

    def _setup_tray_var(self):
        self.tray = None
        self.tray_var = tk.BooleanVar(value=bool(read_config(self.client.config_file).get("close_to_tray", True)))

    def turn_on(self):
        """Tray 'On': bring back whatever was showing before Off, or the lamp colour."""
        last = self.client.last_on_action
        if last:
            method, args, kwargs = last
            self._bg(lambda: getattr(self.client, method)(*args, **kwargs))
        else:
            self._bg(self.client.set_solid_color, self.cur_r, self.cur_g, self.cur_b, self.cur_intensity)

    def set_brightness(self, value):
        """Tray brightness: move the sliders and re-send what's playing."""
        self.apply_brightness(value)
        try:
            self.root.update_idletasks()
        except Exception:
            pass

    def _watch_cube(self):
        """Once a minute: ask the cube what it's showing, so a schedule turning it on/off shows up here."""
        def run():
            if self.client.active_worker and self.client.active_worker.is_alive():
                return
            info = self.client.peek_mode()
            if info is False:
                return
            self.events.put(("call", lambda: self._cube_report(info)))
        if self.client.ip:
            self._bg(run)
        self.root.after(60000, self._watch_cube)

    def _cube_report(self, info, startup=False):
        cl = self.client
        if startup and info and info["mode"] in (0x50, 0x20, 0x90, 0x30, 0x34, 0x40, 0x41) and info["anim_id"]:
            name, anim = self._identify(info["anim_id"], info.get("version"))
            self._adopt_playing(info, name, anim)
            what = f"'{name}'" if name else f"ID {info['anim_id']} (not started by this app)"
            self.update_status(f"Cube is playing {what}", "#10b981")
            cl.log(f"[i] At start-up the cube is in {info['mode_name']} mode playing {what} "
                   f"(ID {info['anim_id']} v{info.get('version')}).")
            self._cube_seen = (info["mode"], info["anim_id"])
            return
        if startup and info and info["mode"] == 0x10:
            self.update_status("Cube is showing a lamp colour", "#10b981")
            self._cube_seen = (info["mode"], info["anim_id"])
            return
        if info is None:
            if self._cube_seen is not False:
                self.update_status("Cube isn't answering (scheduled off, or unplugged?)", "#f59e0b")
            self._cube_seen = False
            return
        key = (info["mode"], info["anim_id"])
        if self._cube_seen is False or (key != self._cube_seen and info["mode"] in (0x50, 0x20, 0x90)
                                         and info["anim_id"] != cl.last_anim_id):
            if info["mode"] in (0x50, 0x20, 0x90) and info["anim_id"] != cl.last_anim_id:
                what = self._identify(info["anim_id"], info.get("version"))[0] or f"ID {info['anim_id']}"
                self.update_status(f"Cube is playing '{what}' (started by the cube, e.g. its schedule)", "#10b981")
            else:
                self.update_status(f"Cube is back: {info['mode_name']} mode", "#10b981")
        self._cube_seen = key

    def _refresh_tray(self):
        if getattr(self, "tray", None):
            try:
                self.tray.update_menu()
            except Exception:
                pass

    def _tray_image(self):
        from PIL import Image, ImageDraw
        img = None
        for base in (getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))):
            p = os.path.join(base, "icon.png")
            if base and os.path.exists(p):
                try:
                    img = Image.open(p)
                    break
                except Exception:
                    pass
        if img is None:
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            ImageDraw.Draw(img).rectangle((8, 8, 56, 56), fill=(56, 189, 248, 255))
        if sys.platform == "darwin":            # the menu bar wants a small icon
            img = img.convert("RGBA").resize((44, 44))
        return img

    def _setup_tray(self):
        """System tray icon (Windows) / menu bar icon (Mac): the same menu on both."""
        if sys.platform not in ("win32", "darwin"):
            return
        try:
            import pystray
        except Exception:
            return
        img = self._tray_image()
        post = lambda fn: (lambda icon=None, item=None: self.events.put(("call", fn)))
        Item, Menu = pystray.MenuItem, pystray.Menu

        def bright_action(v):          # pystray actions take exactly (icon, item)
            def act(icon=None, item=None):
                self.cur_intensity = v       # so the tick moves straight away, before the window catches up
                self.events.put(("call", lambda: self.set_brightness(v)))
            return act

        def group_menu(entries_fn, order):
            def build():
                entries = entries_fn()
                groups = [g for g in order if any(e.group == g for e in entries)]
                for e in entries:
                    if e.group not in groups:
                        groups.append(e.group)
                items = []
                for g in groups:
                    sub = [Item(e.name, post(lambda e=e: self.play_entry(e))) for e in entries if e.group == g]
                    items.append(Item(g, Menu(*sub)))
                return items or [Item("(none)", None, enabled=False)]
            return Menu(build)

        def fav_items():
            items = [Item(e.name, post(lambda e=e: self.play_entry(e))) for e in self._favourite_entries()]
            return items or [Item("(none yet: ☆ Favourite in a preset list)", None, enabled=False)]

        def saved_items():
            items = [Item(p["name"], post(lambda p=p: self.play_saved(p))) for p in self._saved_presets()]
            return items or [Item("(none saved yet)", None, enabled=False)]

        def shuffle_toggle(icon=None, item=None):
            def ui():
                self.shuffle_on.set(not self.shuffle_on.get())
                self._shuffle_changed()
            self.events.put(("call", ui))

        menu = Menu(
            Item("Show Tittle Light", post(self.show_window), default=True),
            Menu.SEPARATOR,
            Item("On", post(self.turn_on)),
            Item("Off", post(self.on_click_off)),
            Item("Brightness", Menu(*[
                Item(f"{pct}%", bright_action(val), radio=True,
                     checked=lambda item, v=val: abs(self.cur_intensity - v) <= 12)
                for pct, val in ((100, 255), (75, 191), (50, 128), (25, 64), (10, 26))])),
            Menu.SEPARATOR,
            Item("⭐ Stock presets", group_menu(self._stock_entries, STOCK_GROUP_ORDER)),
            Item("🎨 Custom presets", group_menu(self._custom_entries, self.CUSTOM_GROUPS)),
            Item("★ Favourites", Menu(fav_items)),
            Item("Saved presets (by ID)", Menu(saved_items)),
            Item("🔀 Shuffle", shuffle_toggle,
                 checked=lambda item: bool(getattr(self, "shuffle_on", None) and self.shuffle_on.get())),
            Item("⏭ Next shuffle preset", post(lambda: self._shuffle_fire(manual=True))),
            Menu.SEPARATOR,
            Item("Quit", post(self.quit_app)))
        try:
            self.tray = pystray.Icon("TittleLight", img, "Tittle Light", menu)
            self.tray.run_detached()
        except Exception as e:                 # noqa: BLE001
            self.tray = None
            self.client.log(f"[i] No {'menu bar' if sys.platform == 'darwin' else 'tray'} icon: {e}")
        if sys.platform == "darwin":
            try:                                  # clicking the Dock icon brings the window back
                self.root.createcommand("tk::mac::ReopenApplication", self.show_window)
                self.root.createcommand("tk::mac::Quit", self.quit_app)        # Cmd+Q and the Dock's Quit
            except Exception:
                pass

    def _motion_controls(self, parent):
        """Smoothness + speed row shared by the preset tabs (saved in the config file)."""
        row = tk.Frame(parent, bg="#0f172a")
        row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row, text="Smoothness:", font=("Segoe UI", 9, "bold"), fg="#e2e8f0", bg="#0f172a").pack(side=tk.LEFT)
        for key, label in (("light", "Light (quick upload)"), ("smooth", "Smooth"), ("ultra", "Ultra")):
            tk.Radiobutton(row, text=label, value=key, variable=self.smooth_var, command=self._save_motion,
                           font=("Segoe UI", 9), fg="#cbd5e1", bg="#0f172a", selectcolor="#1e293b",
                           activebackground="#0f172a").pack(side=tk.LEFT, padx=2)
        tk.Label(row, text="   Speed:", font=("Segoe UI", 9, "bold"), fg="#e2e8f0", bg="#0f172a").pack(side=tk.LEFT)
        tk.Scale(row, from_=0.5, to=2.0, resolution=0.25, orient=tk.HORIZONTAL, variable=self.speed_var,
                 length=120, showvalue=True, command=lambda _v: self._save_motion(), bg="#0f172a", fg="#cbd5e1",
                 highlightthickness=0, troughcolor="#1e293b").pack(side=tk.LEFT)
        tk.Label(row, text="x", font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a").pack(side=tk.LEFT)
        tk.Label(parent, text="Speed works on app-drawn presets, formulas and 🧪 on-cube presets (the next time "
                              "you play one). Stock presets run on the cube at their own built-in speed.",
                 font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a").pack(anchor=tk.W, pady=(0, 4))

    def _save_motion(self):
        try:
            update_config(self.client.config_file, smoothness=self.smooth_var.get(), speed=float(self.speed_var.get()))
        except Exception:
            pass
        if getattr(self, "_motion_job", None):
            self.root.after_cancel(self._motion_job)
        self._motion_job = self.root.after(400, self._motion_changed)

    def _motion_changed(self):
        """Show the new speed straight away in the preview (it applies the next time a preset is played)."""
        self._motion_job = None
        e = getattr(self, "_current_entry", None)
        if e is not None and self.current is not None and self.current.name == e.name and \
                (e.kind in ("gen", "formula") or getattr(e.anim, "native_timer", None)):
            self.preview_entry(e)
        elif getattr(self, "gen_anim", None) is not None and self.current is self.gen_anim:
            self.on_gen_try()

    def _render_generator(self, name, gen_func, interval_ms=None, num_frames=None, opcode=OPCODE_PAINT):
        num_frames, interval_ms = motion_plan(gen_func, self.smooth_var.get(), self.speed_var.get(),
                                              (interval_ms or 80) * (num_frames or 16) / 1000.0)
        return Animation(name, render_frames(gen_func, num_frames, interval_ms), interval_ms,
                         self.cur_intensity, opcode)

    def _click_to_preview(self, card, action):
        """Clicking a preset card (but not its Play button) previews it."""
        def bind(w):
            if not isinstance(w, tk.Button):
                w.bind("<Button-1>", lambda e: action())
                w.configure(cursor="hand2")
            for c in w.winfo_children():
                bind(c)
        bind(card)

    def preview_generator(self, name, gen_func, interval_ms=None, num_frames=None):
        """Show a preset in the preview without sending it."""
        self.set_current(self._render_generator(name, gen_func, interval_ms, num_frames))

    def play_generator(self, name, gen_func, interval_ms=None, num_frames=None, opcode=OPCODE_PAINT):
        """Render a preset at the chosen smoothness/speed, show it in the preview and upload it."""
        anim = self._render_generator(name, gen_func, interval_ms, num_frames, opcode)
        self.set_current(anim)
        self.client.upload_frames(name, anim.frames, anim.interval_ms, anim.intensity, None, opcode)

    def _build_header(self):
        top_bar = tk.Frame(self.root, bg="#1e293b", height=70, padx=15, pady=10)
        top_bar.pack(fill=tk.X)

        title_frame = tk.Frame(top_bar, bg="#1e293b")
        title_frame.pack(side=tk.LEFT)

        tk.Label(title_frame, text="✨ Tittle Light Control Center", font=("Segoe UI", 13, "bold"), fg="#ffffff", bg="#1e293b").pack(anchor=tk.W)
        self.status_lbl = tk.Label(title_frame, text="Checking network...", font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b")
        self.status_lbl.pack(anchor=tk.W)

        conn_frame = tk.Frame(top_bar, bg="#1e293b")
        conn_frame.pack(side=tk.RIGHT)

        tk.Label(conn_frame, text="IP:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT, padx=(0, 4))
        self.ip_entry = tk.Entry(conn_frame, width=15, font=("Consolas", 10), bg="#0f172a", fg="#38bdf8", insertbackground="white", bd=1)
        if self.client.ip:
            self.ip_entry.insert(0, self.client.ip)
        self.ip_entry.pack(side=tk.LEFT, padx=4)

        btn_sniff = tk.Button(conn_frame, text="🔍 Sniff / Connect", bg="#2563eb", fg="white", activebackground="#1d4ed8",
                              font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=4, cursor="hand2", command=self.on_click_sniff)
        btn_sniff.pack(side=tk.LEFT, padx=4)

        tk.Label(conn_frame, text="☀", font=("Segoe UI", 11), fg="#fbbf24", bg="#1e293b").pack(side=tk.LEFT, padx=(10, 0))
        self.bright_scale = tk.Scale(conn_frame, from_=10, to=255, orient=tk.HORIZONTAL, length=int(120 * self.ui_scale),
                                     showvalue=False, bg="#1e293b", highlightthickness=0, troughcolor="#0f172a",
                                     variable=self.bright_var)
        self.bright_scale.bind("<ButtonRelease-1>", lambda e: self.apply_brightness(self.bright_scale.get()))
        self.bright_scale.pack(side=tk.LEFT, padx=(2, 8))

        btn_off = tk.Button(conn_frame, text="⭕ Off", bg="#dc2626", fg="white", activebackground="#b91c1c",
                            font=("Segoe UI", 9, "bold"), bd=0, padx=8, pady=4, cursor="hand2", command=self.on_click_off)
        btn_off.pack(side=tk.LEFT, padx=4)

    def _build_tabs(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # Tab 1: Solid Lamp
        self.tab_lamp = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_lamp, text="💡 Lamp")
        self._init_lamp_tab()

        # The two preset views
        self.tab_stock = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=12)
        self.notebook.add(self.tab_stock, text="⭐ Stock Presets")
        self._init_stock_tab()

        self.tab_custom = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=12)
        self.notebook.add(self.tab_custom, text="🎨 Custom Presets")
        self._init_custom_tab()

        # Tab 4: 3D Clock
        self.tab_clock = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_clock, text="🕒 Clock")
        self._init_clock_tab()

        # Tab 5: Music Visualizer
        self.tab_music = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_music, text="🎵 Music")
        self._init_music_tab()

        # Tab 6: Custom animation files + preview
        self.tab_files = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_files, text="📁 Files")
        self._init_files_tab()

        # Tab 7: Picture -> light mode (Tittle Image Studio built in)
        self.tab_pic = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_pic, text="🧮 Preset Generator")
        self._init_picture_tab()

        # Tab 8: Recover the official animations
        self.tab_orig = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_orig, text="♻ Originals")
        self._init_originals_tab()

        # Tab 8: Hardware on/off schedule
        self.tab_sched = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_sched, text="⏰ Schedule")
        self._init_schedule_tab()

        # Settings
        self.tab_settings = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_settings, text="⚙ Settings")
        self._init_settings_tab()

        # Tab 9: Raw Debug Log
        self.tab_debug = tk.Frame(self.notebook, bg="#0f172a", padx=15, pady=15)
        self.notebook.add(self.tab_debug, text="🔍 Debug")
        self._init_debug_tab()

    def _build_footer(self):
        footer = tk.Frame(self.root, bg="#090d16", height=24, padx=12)
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        tk.Label(footer, text="Tittle Light 8x8x8 Desktop Controller • Zero Cloud • Local Wi-Fi TCP:9999 / UDP:10000",
                 font=("Segoe UI", 8), fg="#64748b", bg="#090d16").pack(side=tk.LEFT)
        if getattr(self, "tray", None):
            tk.Checkbutton(footer, text="Close to menu bar" if sys.platform == "darwin" else "Close to tray", variable=self.tray_var, font=("Segoe UI", 8), fg="#64748b",
                           bg="#090d16", selectcolor="#090d16", activebackground="#090d16",
                           command=lambda: update_config(self.client.config_file, close_to_tray=bool(self.tray_var.get()))
                           ).pack(side=tk.LEFT, padx=12)
            tk.Button(footer, text="Quit", font=("Segoe UI", 8), bg="#334155", fg="white", bd=0, padx=8,
                      command=self.quit_app).pack(side=tk.LEFT)
        credit = tk.Label(footer, text="🍕 made by Claude and Chad", font=("Segoe UI", 8, "italic"),
                          fg="#64748b", bg="#090d16", cursor="hand2")
        credit.pack(side=tk.RIGHT)
        credit.bind("<Enter>", lambda e: credit.configure(fg="#fbbf24"))
        credit.bind("<Leave>", lambda e: credit.configure(fg="#64748b"))
        credit.bind("<Button-1>", lambda e: self.pizza_time())

    # Easter egg: a spinning pepperoni slice for 5 seconds, then back to what was playing.
    PIZZA_SECONDS = 5

    def pizza_time(self):
        if getattr(self, "_pizza_busy", False):
            return
        if not self.client.ip:
            self.client.log("🍕 Pizza time needs a cube! Connect first.")
            return
        self._pizza_busy = True
        pizza_n, pizza_ms = motion_plan(All3DGenerators.pizza, self.smooth_var.get())
        frames = render_frames(All3DGenerators.pizza, pizza_n, pizza_ms)

        def start():
            before = self.client.last_action
            mode = None if before else self.client.query_mode()   # nothing played from the app yet: ask the cube
            self.client.log("🍕 Pizza time!")
            self.client.upload_frames("🍕 Pizza", frames, pizza_ms, self.cur_intensity, remember=False,
                                      on_done=lambda: self.events.put(("call", lambda: self.root.after(
                                          self.PIZZA_SECONDS * 1000, lambda: self._bg(restore, before, mode)))))

        def restore(before, mode):
            try:
                if before:
                    self.client.last_action = before
                    self.client.restore_last()
                elif mode and mode["mode"] in (0x50, 0x20, 0x90) and mode["anim_id"]:
                    self.client.play_stored(mode["anim_id"], mode["raw"][10] or 1,
                                            mode["mode"] if mode["mode"] != 0x90 else 0x20, mode["intensity"])
                else:
                    self.client.turn_off()
                self.client.log("🍕 Back to what was playing before.")
            finally:
                self._pizza_busy = False

        self._bg(start)

    # --------------------------------------------------------------------------
    # TAB 1: SOLID LAMP
    # --------------------------------------------------------------------------
    def _init_lamp_tab(self):
        lbl = tk.Label(self.tab_lamp, text="Select Color and Brightness for the Cube Matrix", font=("Segoe UI", 11, "bold"), fg="#f8fafc", bg="#0f172a")
        lbl.pack(anchor=tk.W, pady=(0, 6))
        self._init_gradient_card(self.tab_lamp)

        content = tk.Frame(self.tab_lamp, bg="#0f172a")
        content.pack(fill=tk.BOTH, expand=True)

        left = tk.Frame(content, bg="#1e293b", padx=15, pady=15, bd=1, relief=tk.FLAT)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

        self.color_box = tk.Label(left, text="", bg=f"#{self.cur_r:02x}{self.cur_g:02x}{self.cur_b:02x}", height=2, relief=tk.GROOVE)
        self.color_box.pack(fill=tk.X, pady=(0, 8))

        btn_pick = tk.Button(left, text="🎨 Open Color Picker", font=("Segoe UI", 10, "bold"), bg="#3b82f6", fg="white",
                             bd=0, pady=6, cursor="hand2", command=self.on_pick_color)
        btn_pick.pack(fill=tk.X, pady=(0, 8))

        tk.Label(left, text="Quick Color Swatches:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").pack(anchor=tk.W, pady=(0, 6))
        palette_frame = tk.Frame(left, bg="#1e293b")
        palette_frame.pack(fill=tk.X, pady=(0, 15))

        swatches = [
            ("Warm White", 255, 190, 120),
            ("Cool White", 220, 240, 255),
            ("Amber Glow", 255, 140, 20),
            ("Fire Orange", 255, 60, 0),
            ("Rose Pink", 255, 80, 180),
            ("Cyber Cyan", 0, 230, 255),
            ("Neon Green", 40, 255, 90),
            ("Deep Violet", 160, 40, 255)
        ]
        for idx, (name, r, g, b) in enumerate(swatches):
            btn = tk.Button(palette_frame, text=name, bg=f"#{r:02x}{g:02x}{b:02x}",
                            fg="#000000" if (r+g+b) > 400 else "#ffffff",
                            font=("Segoe UI", 8, "bold"), bd=0, padx=6, pady=4, cursor="hand2",
                            command=lambda cr=r, cg=g, cb=b: self.set_swatch(cr, cg, cb))
            btn.grid(row=idx // 2, column=idx % 2, sticky="nsew", padx=3, pady=3)
        palette_frame.columnconfigure(0, weight=1)
        palette_frame.columnconfigure(1, weight=1)

        right = tk.Frame(content, bg="#1e293b", padx=15, pady=15)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        tk.Label(right, text="Brightness / Intensity (0 - 255):", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").pack(anchor=tk.W)
        self.slider_intensity = tk.Scale(right, from_=0, to=255, orient=tk.HORIZONTAL, bg="#1e293b", fg="#e2e8f0",
                                         highlightthickness=0, command=self.on_slider_change, variable=self.bright_var)
        self.slider_intensity.pack(fill=tk.X, pady=(0, 15))

        tk.Label(right, text="Red (0 - 255):", font=("Segoe UI", 9, "bold"), fg="#f87171", bg="#1e293b").pack(anchor=tk.W)
        self.slider_r = tk.Scale(right, from_=0, to=255, orient=tk.HORIZONTAL, bg="#1e293b", fg="#f87171", highlightthickness=0, command=self.on_slider_change)
        self.slider_r.set(self.cur_r)
        self.slider_r.pack(fill=tk.X, pady=(0, 10))

        tk.Label(right, text="Green (0 - 255):", font=("Segoe UI", 9, "bold"), fg="#4ade80", bg="#1e293b").pack(anchor=tk.W)
        self.slider_g = tk.Scale(right, from_=0, to=255, orient=tk.HORIZONTAL, bg="#1e293b", fg="#4ade80", highlightthickness=0, command=self.on_slider_change)
        self.slider_g.set(self.cur_g)
        self.slider_g.pack(fill=tk.X, pady=(0, 10))

        tk.Label(right, text="Blue (0 - 255):", font=("Segoe UI", 9, "bold"), fg="#60a5fa", bg="#1e293b").pack(anchor=tk.W)
        self.slider_b = tk.Scale(right, from_=0, to=255, orient=tk.HORIZONTAL, bg="#1e293b", fg="#60a5fa", highlightthickness=0, command=self.on_slider_change)
        self.slider_b.set(self.cur_b)
        self.slider_b.pack(fill=tk.X, pady=(0, 15))

        btn_apply = tk.Button(right, text="⚡ Send Color to Cube", bg="#10b981", fg="white", font=("Segoe UI", 10, "bold"),
                              bd=0, pady=8, cursor="hand2", command=self.send_cur_lamp)
        btn_apply.pack(fill=tk.X)

    # ---- Lamp gradients: colour stops spread through the cube in one direction ----
    GRADIENT_PRESETS = [
        ("Sunset Glow", [(0.0, (255, 70, 0)), (0.5, (255, 20, 90)), (1.0, (60, 0, 160))]),
        ("Ocean Deep", [(0.0, (0, 20, 110)), (0.6, (0, 140, 200)), (1.0, (120, 255, 230))]),
        ("Aurora Sky", [(0.0, (0, 255, 90)), (0.5, (0, 120, 255)), (1.0, (180, 0, 255))]),
        ("Fire", [(0.0, (255, 0, 0)), (0.6, (255, 90, 0)), (1.0, (255, 220, 60))]),
        ("Candy Floss", [(0.0, (255, 60, 160)), (1.0, (60, 200, 255))]),
        ("Forest", [(0.0, (20, 90, 10)), (0.6, (60, 200, 40)), (1.0, (200, 255, 120))]),
        ("Twilight Sky", [(0.0, (255, 140, 60)), (0.4, (180, 40, 140)), (1.0, (20, 20, 120))]),
        ("Ice", [(0.0, (255, 255, 255)), (1.0, (0, 80, 255))]),
        ("Warm Glow", [(0.0, (255, 110, 20)), (1.0, (255, 215, 160))]),
        ("Full Rainbow", [(i / 6, tuple(int(c * 255) for c in colorsys.hsv_to_rgb(i / 7, 1, 1))) for i in range(7)]),
    ]
    GRADIENT_DIRS = [("Bottom → top", "up"), ("Left → right", "across"), ("Front → back", "depth"),
                     ("Centre → outside", "out"), ("Corner to corner", "diagonal"), ("Round the middle", "around")]

    @staticmethod
    def gradient_color(stops, p):
        stops = sorted(stops, key=lambda s: s[0])
        if p <= stops[0][0]:
            return stops[0][1]
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p <= p1:
                k = 0.0 if p1 == p0 else (p - p0) / (p1 - p0)
                return tuple(int(round(a + (b - a) * k)) for a, b in zip(c0, c1))
        return stops[-1][1]

    @classmethod
    def gradient_frame(cls, stops, direction):
        """One frame (app order) with the gradient laid through the cube."""
        frame = bytearray(FRAME_BYTES)
        for x in range(8):
            for y in range(8):
                for z in range(8):
                    if direction == "across":
                        p = x / 7
                    elif direction == "depth":
                        p = y / 7
                    elif direction == "out":
                        p = math.sqrt((x - 3.5) ** 2 + (y - 3.5) ** 2 + (z - 3.5) ** 2) / 6.06
                    elif direction == "diagonal":
                        p = (x + y + z) / 21
                    elif direction == "around":
                        p = (math.atan2(y - 3.5, x - 3.5) / (2 * math.pi)) % 1.0
                    else:
                        p = z / 7
                    i = voxel_index(x, y, z) * 3
                    frame[i:i + 3] = bytes(cls.gradient_color(stops, p))
        return frame

    def _init_gradient_card(self, parent):
        cfg = read_config(self.client.config_file)
        saved = cfg.get("lamp_gradient", {})
        self.grad_stops = [(float(p), tuple(int(v) for v in c)) for p, c in saved.get("stops", [])] \
            or list(self.GRADIENT_PRESETS[0][1])
        card = tk.Frame(parent, bg="#1e293b", padx=15, pady=10)
        card.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
        view = tk.Frame(card, bg="#1e293b")
        view.pack(side=tk.RIGHT, padx=(10, 0))
        self._make_cube_view(view, 210, 190).pack()
        left = tk.Frame(card, bg="#1e293b")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(left, text="🌈 Colour gradient", font=("Segoe UI", 10, "bold"), fg="#38bdf8", bg="#1e293b").pack(anchor=tk.W)
        r = tk.Frame(left, bg="#1e293b"); r.pack(anchor=tk.W, pady=(4, 4))
        tk.Label(r, text="Preset", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT)
        self.grad_preset = tk.StringVar(value=saved.get("preset", self.GRADIENT_PRESETS[0][0]))
        self.grad_preset_dd = self._dropdown(r, self.grad_preset, self._gradient_names(), self._on_grad_preset, width=14)
        self.grad_preset_dd.pack(side=tk.LEFT, padx=4)
        tk.Label(r, text="Direction", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT, padx=(8, 0))
        self.grad_dir = tk.StringVar(value=next((t for t, d in self.GRADIENT_DIRS if d == saved.get("dir")),
                                                self.GRADIENT_DIRS[0][0]))
        self._dropdown(r, self.grad_dir, [t for t, _d in self.GRADIENT_DIRS], lambda _v: self._grad_changed(),
                       width=15).pack(side=tk.LEFT, padx=4)
        r = tk.Frame(left, bg="#1e293b"); r.pack(anchor=tk.W, pady=(0, 4))
        tk.Label(r, text="Animate", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT)
        self.grad_motion = tk.StringVar(value=next((t for t, m in self.GRADIENT_MOTION if m == saved.get("motion")),
                                                   self.GRADIENT_MOTION[0][0]))
        self._dropdown(r, self.grad_motion, [t for t, _m in self.GRADIENT_MOTION], lambda _v: self._grad_changed(),
                       width=26).pack(side=tk.LEFT, padx=4)
        tk.Label(r, text="Loop", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT, padx=(8, 0))
        self.grad_loop = tk.StringVar(value=next((t for t, v in self.GRADIENT_LOOP if v == saved.get("loop")),
                                                 "15 seconds"))
        self._dropdown(r, self.grad_loop, [t for t, _v in self.GRADIENT_LOOP], lambda _v: self._grad_changed(),
                       width=10).pack(side=tk.LEFT, padx=4)
        sc = self.ui_scale
        self.grad_W, self.grad_H = int(440 * sc), int(30 * sc)
        self.grad_canvas = tk.Canvas(left, width=self.grad_W + 16, height=self.grad_H + int(20 * sc), bg="#1e293b",
                                     highlightthickness=0, cursor="hand2")
        self.grad_canvas.pack(anchor=tk.W, pady=(2, 0))
        self.grad_canvas.bind("<ButtonPress-1>", self._grad_press)
        self.grad_canvas.bind("<B1-Motion>", self._grad_drag)
        self.grad_canvas.bind("<ButtonRelease-1>", self._grad_release)
        for b in ("<Button-3>", "<Button-2>"):
            self.grad_canvas.bind(b, self._grad_remove)
        tk.Label(left, text="Click a marker to change its colour, drag it to move it, click the bar to add a colour, "
                            "right-click a marker to remove it.", font=("Segoe UI", 8), fg="#94a3b8",
                 bg="#1e293b").pack(anchor=tk.W)
        r = tk.Frame(left, bg="#1e293b"); r.pack(anchor=tk.W, pady=(6, 0))
        tk.Button(r, text="⚡ Send gradient to cube", bg="#10b981", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, cursor="hand2", command=self.send_gradient).pack(side=tk.LEFT)
        tk.Button(r, text="💾 Save as my gradient…", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, cursor="hand2", command=self._grad_save).pack(side=tk.LEFT, padx=6)
        tk.Button(r, text="🗑", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=8, pady=4,
                  cursor="hand2", command=self._grad_delete).pack(side=tk.LEFT)
        self._grad_draw()

    def _gradient_names(self):
        mine = [g.get("name") for g in read_config(self.client.config_file).get("my_gradients", []) if g.get("name")]
        return [n for n, _s in self.GRADIENT_PRESETS] + [f"★ {n}" for n in mine]

    def _gradient_stops(self, name):
        for n, stops in self.GRADIENT_PRESETS:
            if n == name:
                return list(stops)
        for g in read_config(self.client.config_file).get("my_gradients", []):
            if f"★ {g.get('name')}" == name:
                return [(float(p), tuple(int(v) for v in c)) for p, c in g.get("stops", [])]
        return None

    def _on_grad_preset(self, name):
        stops = self._gradient_stops(name)
        if stops:
            self.grad_stops = stops
            self._grad_changed()

    def _grad_x(self, p):
        return 8 + p * self.grad_W

    def _grad_draw(self):
        c = self.grad_canvas
        c.delete("all")
        steps = 110
        for i in range(steps):
            p0 = i / steps
            col = self.gradient_color(self.grad_stops, p0 + 0.5 / steps)
            c.create_rectangle(self._grad_x(p0), 2, self._grad_x((i + 1) / steps) + 1, 2 + self.grad_H,
                               fill="#%02x%02x%02x" % col, outline="")
        c.create_rectangle(8, 2, 8 + self.grad_W, 2 + self.grad_H, outline="#475569")
        y = 4 + self.grad_H
        for i, (p, col) in enumerate(self.grad_stops):
            x = self._grad_x(p)
            c.create_polygon(x, y, x - 7, y + 13, x + 7, y + 13, fill="#%02x%02x%02x" % col, outline="#f8fafc",
                             tags=(f"stop{i}",))

    def _grad_hit(self, x):
        best = None
        for i, (p, _c) in enumerate(self.grad_stops):
            d = abs(self._grad_x(p) - x)
            if d <= 9 and (best is None or d < best[1]):
                best = (i, d)
        return best[0] if best else None

    def _grad_press(self, e):
        i = self._grad_hit(e.x)
        self._grad_drag_state = {"i": i, "x": e.x, "moved": False}

    def _grad_drag(self, e):
        st = getattr(self, "_grad_drag_state", None)
        if not st or st["i"] is None:
            return
        if abs(e.x - st["x"]) > 3:
            st["moved"] = True
        p = max(0.0, min(1.0, (e.x - 8) / self.grad_W))
        self.grad_stops[st["i"]] = (round(p, 3), self.grad_stops[st["i"]][1])
        self._grad_draw()

    def _grad_release(self, e):
        st = getattr(self, "_grad_drag_state", None)
        self._grad_drag_state = None
        if not st:
            return
        if st["i"] is not None and st["moved"]:
            self._grad_changed(custom=True)
            return
        if st["i"] is None:                     # a click on the bar adds a stop there
            if e.y > 4 + self.grad_H:
                return
            p = round(max(0.0, min(1.0, (e.x - 8) / self.grad_W)), 3)
            self.grad_stops.append((p, self.gradient_color(self.grad_stops, p)))
            i = len(self.grad_stops) - 1
        else:
            i = st["i"]
        col = colorchooser.askcolor(color="#%02x%02x%02x" % self.grad_stops[i][1], title="Gradient colour")
        if col and col[0]:
            self.grad_stops[i] = (self.grad_stops[i][0], tuple(int(v) for v in col[0]))
        self._grad_changed(custom=True)

    def _grad_remove(self, e):
        i = self._grad_hit(e.x)
        if i is not None and len(self.grad_stops) > 2:
            del self.grad_stops[i]
            self._grad_changed(custom=True)

    def _grad_dir_key(self):
        return dict(self.GRADIENT_DIRS).get(self.grad_dir.get(), "up")

    GRADIENT_MOTION = [("Still", "still"), ("Flow: colours travel through", "flow"),
                       ("Fade: whole cube changes", "fade")]
    GRADIENT_LOOP = [("4 seconds", 4), ("8 seconds", 8), ("15 seconds", 15), ("30 seconds", 30), ("1 minute", 60),
                     ("5 minutes", 300)]

    @staticmethod
    def gradient_formula(stops, direction, motion, seconds):
        """r19: an animated gradient as a colour formula, so it runs on the cube itself, smooth and endless.
        The gradient is mirrored (there and back) so the loop has no seam."""
        p = {"across": "x / 7", "depth": "z / 7", "out": "r / 6.06", "diagonal": "(x + y + z) / 21",
             "around": "a"}.get(direction, "y / 7")              # the player's y is up, z is depth
        stops = sorted(stops, key=lambda s: s[0])
        if len(stops) == 1:
            stops = stops + [(1.0, stops[0][1])]
        lines = [f"p = {p}"]
        if motion == "fade":
            lines.append(f"u = fract(p / 8 + t / {seconds})")
        else:
            lines.append(f"u = fract(p / 2 + t / {seconds})")
        lines.append("q = 1 - abs(2 * u - 1)")
        for ch, name in enumerate("rgb"):
            expr = f"{stops[0][1][ch] / 255:.4f}"
            for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
                d = (c1[ch] - c0[ch]) / 255
                if abs(d) < 0.002 or p1 - p0 < 1e-3:
                    continue
                expr += f" + {d:.4f} * sat((q - {p0:.4f}) / {p1 - p0:.4f})"
            lines.append(f"{name} = {expr}")
        return "\n".join(lines)

    def _grad_motion_key(self):
        return dict(self.GRADIENT_MOTION).get(self.grad_motion.get(), "still") if hasattr(self, "grad_motion") else "still"

    def _grad_anim(self):
        motion = self._grad_motion_key()
        if motion != "still":
            secs = dict(self.GRADIENT_LOOP).get(self.grad_loop.get(), 15)
            f = {"name": f"Gradient {self.grad_preset.get()} ({motion})",
                 "text": self.gradient_formula(self.grad_stops, self._grad_dir_key(), motion, secs),
                 "description": f"Animated colour gradient, {self.grad_loop.get()} loop"}
            try:
                a = self._formula_anim(f, speed=1.0)
                self._extend_formula_preview(a, seconds=min(60, secs * 2))
                return a
            except Exception as e:                       # noqa: BLE001
                self.client.log(f"[!] Can't animate this gradient ({e}); sending it still.")
        return Animation(f"Gradient {self.grad_preset.get()}",
                         [self.gradient_frame(self.grad_stops, self._grad_dir_key())], 1000, self.cur_intensity)

    def _grad_changed(self, custom=False):
        self.grad_stops.sort(key=lambda s: s[0])
        self._grad_draw()
        update_config(self.client.config_file, lamp_gradient={
            "preset": self.grad_preset.get(), "dir": self._grad_dir_key(),
            "motion": self._grad_motion_key(), "loop": dict(self.GRADIENT_LOOP).get(self.grad_loop.get(), 15),
            "stops": [[p, list(c)] for p, c in self.grad_stops]})
        self.set_current(self._grad_anim())

    def send_gradient(self):
        a = self._grad_anim()
        if a.raw_binary:                                  # animated: an on-cube program
            self.play_stock(a)
            return
        self.set_current(a)
        self.client.upload_frames(a.name, a.frames, a.interval_ms, self.cur_intensity, None, OPCODE_PAINT)

    def _grad_save(self):
        from tkinter import simpledialog
        name = simpledialog.askstring("Save gradient", "Name for this gradient:", parent=self.root)
        if not name:
            return
        name = name.strip()[:30]
        cfg = read_config(self.client.config_file)
        if name.lower() in {n.lower() for n, _s in self.GRADIENT_PRESETS} or self._name_taken(name):
            name = self._unique_name(name)              # every name unique (r19)
        mine = [g for g in cfg.get("my_gradients", []) if g.get("name") != name]
        mine.append({"name": name, "stops": [[p, list(c)] for p, c in self.grad_stops]})
        update_config(self.client.config_file, my_gradients=mine)
        self.grad_preset_dd.configure(values=self._gradient_names())
        self.grad_preset.set(f"★ {name}")
        self._grad_changed()

    def _grad_delete(self):
        name = self.grad_preset.get()
        if not name.startswith("★ "):
            messagebox.showinfo("Delete gradient", "Only your own (★) gradients can be deleted.")
            return
        cfg = read_config(self.client.config_file)
        update_config(self.client.config_file,
                      my_gradients=[g for g in cfg.get("my_gradients", []) if f"★ {g.get('name')}" != name])
        self.grad_preset_dd.configure(values=self._gradient_names())
        self.grad_preset.set(self.GRADIENT_PRESETS[0][0])
        self._on_grad_preset(self.GRADIENT_PRESETS[0][0])

    def on_pick_color(self):
        color = colorchooser.askcolor(color=f"#{self.cur_r:02x}{self.cur_g:02x}{self.cur_b:02x}", title="Choose Lamp Color")
        if color and color[0]:
            r, g, b = [int(v) for v in color[0]]
            self.set_swatch(r, g, b)

    def set_swatch(self, r, g, b):
        self.cur_r, self.cur_g, self.cur_b = r, g, b
        self.slider_r.set(r)
        self.slider_g.set(g)
        self.slider_b.set(b)
        self.color_box.configure(bg=f"#{r:02x}{g:02x}{b:02x}")
        self.send_cur_lamp()

    def on_slider_change(self, val):
        self.cur_r = self.slider_r.get()
        self.cur_g = self.slider_g.get()
        self.cur_b = self.slider_b.get()
        self.cur_intensity = int(self.bright_var.get())
        self._refresh_tray()
        self.color_box.configure(bg=f"#{self.cur_r:02x}{self.cur_g:02x}{self.cur_b:02x}")

    # Where each remembered action keeps its intensity argument
    INTENSITY_ARG = {"set_solid_color": 3, "upload_frames": 3, "play_stored": 3, "sync_clock": 1, "set_music_mode": 2}

    def apply_brightness(self, value):
        """Brightness works for everything: re-send whatever is showing with the new intensity.
        Animations the cube already has only need their header again, so this is quick. If a schedule
        started what's showing, the cube is asked what it is and that gets re-sent instead."""
        value = int(value)
        self.cur_intensity = value
        if int(self.bright_var.get()) != value:
            self.bright_var.set(value)
        self._refresh_tray()
        self._schedule_morning_follow()
        if self.client.ip:
            self._bg(self._resend_bright, value)

    def _resend_bright(self, value):
        if value != self.cur_intensity:
            return                                   # a newer change is already on its way
        cl = self.client
        info = cl.peek_mode()
        last = cl.last_action
        if info is None:
            cl.log(f"[i] Brightness {value}: the cube isn't answering right now (scheduled off?). "
                   "It will be used for the next thing you play.")
            return
        if info and info["mode"] in (0x50, 0x20, 0x90) and info["anim_id"] and info["anim_id"] != cl.last_anim_id:
            cl.log(f"[*] Brightness {value}: the cube is playing ID {info['anim_id']} v{info['version']}, which this "
                   f"app didn't start (a schedule did?), so re-sending that")
            name, anim = self._identify(info["anim_id"], info.get("version"))
            if anim is not None:
                self.play_stock(anim)
            else:
                cl.play_stored(info["anim_id"], info["version"], info["mode"], value, name=name)
            return
        if info and info["mode"] == 0x10 and (not last or last[0] != "set_solid_color"):
            rgb = next((t.get("rgb") for t in self._timers() if t.get("enabled") and t.get("action") == "lamp"), None)
            if rgb and any(rgb):
                cl.log(f"[*] Brightness {value}: the schedule's lamp colour is showing, re-sending it")
                cl.set_solid_color(*rgb, value)
            return
        if not last:
            return
        method, args, kwargs = last
        pos = self.INTENSITY_ARG.get(method)
        if pos is None or len(args) <= pos:
            return
        if method == "set_solid_color" and not any(args[:3]):
            return                                   # the cube is off; don't switch it on
        args = list(args)
        args[pos] = value
        cl.log(f"[*] Brightness {value}: re-sending {method}")
        getattr(cl, method)(*args, **kwargs)

    def _schedule_morning_follow(self):
        """Lamp and mood timers set to follow the brightness slider are re-saved to match (after a pause)."""
        job = getattr(self, "_morning_job", None)
        if job:
            self.root.after_cancel(job)
        self._morning_job = self.root.after(2500, self._resave_following)

    def _resave_following(self):
        self._morning_job = None
        if not self.client.ip:
            return
        timers = self._timers()
        changed = [t for t in timers if t.get("enabled") and t.get("follow") and t.get("action") in ("lamp", "mood")
                   and t.get("intensity") != self.cur_intensity]
        if not changed:
            return
        for t in changed:
            t["intensity"] = self.cur_intensity
        self._save_timers(timers)
        self.client.send_timers([self._timer_packet(t) for t in changed])

    def send_cur_lamp(self):
        threading.Thread(target=lambda: self.client.set_solid_color(
            self.cur_r, self.cur_g, self.cur_b, self.cur_intensity
        ), daemon=True).start()

    # --------------------------------------------------------------------------
    # TAB 2: OFFICIAL PRESETS (Uploads full 3D multi-frame loops into cube RAM)
    # --------------------------------------------------------------------------
    # --------------------------------------------------------------------------
    # TAB: STOCK PRESETS (all 138 originals, bundled, plus our native programs)
    # --------------------------------------------------------------------------
    # --------------------------------------------------------------------------
    # PRESET VIEWS: ⭐ Stock Presets and 🎨 Custom Presets share one browser (groups, list, description, preview)
    # --------------------------------------------------------------------------
    LOOKALIKES = [
        ("🔥 Fireplace 2.0", "fire", 90, "Flickering flames rising from the base"),
        ("🌊 Wave 2.0", "wave", 110, "A rolling swell moving across the cube"),
        ("🌧️ Rain 2.0", "rain", 85, "Gentle blue raindrops falling and splashing on the floor"),
        ("❄️ Snow 2.0", "snow", 130, "White snowflakes drifting down on a gentle breeze"),
        ("✨ Sparkle", "sparkle", 100, "Random twinkling points all through the cube"),
        ("🌌 Fireworks", "fireworks", 90, "A rocket launches from the floor and bursts into a coloured shell"),
        ("🌀 Vortex", "vortex", 90, "A swirling plasma funnel"),
        ("🌅 Sunset 2.0", "sunset", 90, "A warm sun sinking and rising in an orange sky"),
        ("🌟 Constellation", "constellation", 90, "Twinkling stars joined by glowing lines"),
        ("🔮 Snow Globe", "snow_globe", 90, "Snow swirling round and settling on the floor"),
        ("🎊 Confetti 2.0", "confetti", 90, "Bright confetti in every colour tumbling down"),
    ]
    GENERATED_3D = [
        ("🌀 4D Tesseract", "tesseract", 85, "A 4D hypercube turning inside out", 16),
        ("🧚 Fairies 2.0", "fairies", 80, "Eight glowing dots drifting with short trails", 16),
        ("🪼 Deep Abyss Jellyfish", "jellyfish", 95, "A glowing dome pulsing upward, trailing tentacles", 16),
        ("🧬 DNA Double Helix", "dna", 80, "Spinning magenta and cyan strands with golden base pairs", 16),
        ("🌧️ True 3D Matrix Rain", "matrix_rain", 80, "Green falling code cascading through every layer", 16),
        ("🌊 Acoustic Ripple", "acoustic", 90, "Round sound shockwaves spreading from the centre", 16),
        ("🌌 Northern Lights", "aurora", 90, "Green-to-violet northern-light curtains rippling overhead", 24),
        ("🫧 Lava Lamp 2.0", "lava_lamp", 100, "Warm blobs rising, merging and sinking in purple glass", 32),
        ("🌀 Galaxy Swirl", "galaxy", 90, "A two-armed galaxy turning round a glowing core", 24),
        ("❤️ Beating Heart", "heartbeat", 60, "A 3D heart that beats twice, then rests", 24),
        ("🚀 Warp Speed", "warp_speed", 70, "A starfield streaking towards you", 16),
        ("🎨 Plasma", "plasma", 90, "Soft rainbow plasma flowing through the whole cube", 32),
        ("🏀 Bouncing Balls", "bouncing_balls", 70, "Three balls bouncing off the floor with trails", 32),
        ("🌈 Rainbow Spin", "rainbow_spin", 80, "A rainbow wheel spinning round the cube", 24),
    ]
    CUSTOM_GROUPS = ("🧪 On-cube (Experimental)", "🧮 My formulas", "🖼 My pictures", "✨ 3D animations", "🎨 Look-alikes")

    class PresetEntry:
        """One row in a preset view. kind: stock (an Animation, incl. our on-cube programs), gen (an app-drawn
        animation), formula (a Preset Generator formula, run by the formula player on the cube)."""
        def __init__(self, key, name, group, description, kind, anim=None, gen=None, formula=None):
            self.key, self.name, self.group, self.description = key, name, group, description
            self.kind, self.anim, self.gen, self.formula = kind, anim, gen, formula

    def _stock_entries(self):
        return [self.PresetEntry(f"stock:{a.anim_id}", a.name, g, a.description, "stock", anim=a)
                for g, a in self.stock if g != EXPERIMENTAL_GROUP]

    def _custom_entries(self):
        out = []
        g_exp, g_form, g_pic, g_3d, g_look = self.CUSTOM_GROUPS
        for g, a in self.stock:
            if g == EXPERIMENTAL_GROUP:
                out.append(self.PresetEntry(f"stock:{a.anim_id}", a.name, g_exp, a.description, "stock", anim=a))
        for f in read_config(self.client.config_file).get("formulas", []):
            if isinstance(f, dict) and f.get("text"):
                out.append(self.PresetEntry(f"formula:{f.get('name')}", f.get("name") or "Formula", g_form,
                                            f.get("description", ""), "formula", formula=f))
        for path in self._picture_files():
            name = os.path.splitext(os.path.basename(path))[0]
            try:
                with open(path, encoding="utf-8") as fh:
                    name = json.load(fh).get("name") or name
            except Exception:
                pass
            out.append(self.PresetEntry(f"picture:{name}", name, g_pic, "Made from a picture on the Preset "
                                        "Generator tab, drawn by this app and uploaded", "picture", formula=path))
        for title, fn, itv, desc, nf in self.GENERATED_3D:
            out.append(self.PresetEntry(f"gen:{title}", title, g_3d, desc, "gen",
                                        gen=(getattr(All3DGenerators, fn), itv, nf)))
        for title, fn, itv, desc in self.LOOKALIKES:
            out.append(self.PresetEntry(f"gen:{title}", title, g_look,
                                        desc + ". A look-alike drawn by this app, not the original.", "gen",
                                        gen=(getattr(All3DGenerators, fn), itv, None)))
        return out

    def _all_entries(self):
        return self._stock_entries() + self._custom_entries()

    def _shuffle_excluded(self):
        return set(read_config(self.client.config_file).get("shuffle_exclude", []))

    def _formula_anim(self, f, frames=25, speed=None):
        """A Preset Generator formula as an on-cube program (Animation) with a first bit of preview.
        The speed slider sets how fast t runs (r19); the program is the same, only its time step differs."""
        import tittle_formula as F
        mode, code = F.parse(f["text"])
        player = self._formula_player()
        if speed is None:
            speed = self._speed()
        dt = F.dt_for(code, speed)
        a = Animation(f.get("name") or "Formula", [bytearray(FRAME_BYTES)], 5000, self.cur_intensity, OPCODE_MOOD,
                      anim_id=F.anim_id_for(mode, code, dt), version=1, raw_interval=244,
                      raw_binary=F.pack(player, mode, code, dt))
        a.description = f.get("description", "")
        a.group = "Formula"
        a.preview_ms = max(8, int(round(F.frame_ms(code))))
        r = F.Renderer(mode, code, dt)
        a.preview_frames = [r.next() for _ in range(frames)]
        a._formula = (mode, code)
        a._renderer = r
        return a

    def _speed(self):
        try:
            return max(0.25, min(4.0, float(self.speed_var.get())))
        except Exception:
            return 1.0

    @staticmethod
    def _norm_name(n):
        return re.sub(r"[^a-z0-9]+", " ", re.sub(r"^(mood|emoji) · ", "", str(n).lower())).strip()

    def _name_taken(self, name):
        n = self._norm_name(name)
        names = [e.name for e in self._all_entries()] + [a.name for k in ("clock", "music") for a in self.cm_library.get(k, [])]
        return any(self._norm_name(x) == n for x in names)

    def _unique_name(self, name):
        """name 2.0, name 3.0 ... whichever is free (the way Chad asked for clashing names)."""
        base = re.sub(r"\s+\d+\.0$", "", name.strip())
        k = 2
        while self._name_taken(f"{base} {k}.0"):
            k += 1
        return f"{base} {k}.0"

    def _formula_player(self):
        if getattr(self, "_player_blob", None) is None:
            p = data_path("stock", "formula_player.bin")
            if not p:
                raise RuntimeError("stock/formula_player.bin is missing")
            with open(p, "rb") as fh:
                self._player_blob = fh.read()
        return self._player_blob

    FORMULA_PREVIEW_SECONDS = 60

    def _extend_formula_preview(self, a, seconds=None):
        """Work out a longer preview (a minute) in the background, a little at a time, so it starts straight away and
        grows while it plays. Skipped while the window is hidden (no need to keep the computer busy)."""
        if not self._window_visible():
            return
        seconds = seconds or self.FORMULA_PREVIEW_SECONDS
        r = a._renderer
        want = int(seconds * 1000 / max(8, a.preview_ms))

        def run():
            frames = a.preview_frames
            while len(frames) < want and self.current is a:
                frames.append(r.next())
        threading.Thread(target=run, daemon=True).start()

    def _window_visible(self):
        try:
            return self.root.state() not in ("withdrawn", "iconic")
        except Exception:
            return True

    SPEED_STEPS = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)

    def _native_at_speed(self, a):
        """One of our own on-cube programs at the speed slider's speed (r19): the program's redraw timer is patched
        (its TSPD block) and it gets its own version number (16 and up), so the cube keeps each speed apart.
        A tick takes 10 ms per timer step plus 10 ms to show, so the fastest a timer-1 program can go is its own."""
        t0 = getattr(a, "native_timer", None)
        sp = self._speed()
        if not t0 or not a.raw_binary or abs(sp - 1.0) < 0.01:
            return a
        i = a.raw_binary.find(b"TSPD")
        if i < 0:
            return a
        k = min(range(len(self.SPEED_STEPS)), key=lambda j: abs(self.SPEED_STEPS[j] - sp))
        sp = self.SPEED_STEPS[k]
        t = max(1, min(255, int(round(((10.0 * t0 + 10.0) / sp - 10.0) / 10.0))))
        if t == t0:
            return a
        blob = bytearray(a.raw_binary)
        blob[i + 4] = t
        b = Animation(a.name, a.frames, a.interval_ms, a.intensity, a.opcode, anim_id=a.anim_id,
                      version=((a.version or 1) % 16) + 16 * (k + 1), raw_interval=a.raw_interval, raw_binary=bytes(blob))
        b.description, b.group, b.native_timer = a.description, getattr(a, "group", ""), t0
        attach_preview(a, self.previews)
        if a.preview_frames:                     # same frames, played at the new pace
            b.preview_frames = a.preview_frames
            b.preview_ms = max(8, int(round(a.preview_ms * (10.0 * t + 10.0) / (10.0 * t0 + 10.0))))
        return b

    def _entry_anim(self, e):
        """The Animation to preview / send for an entry."""
        if e.kind == "stock":
            return self._native_at_speed(e.anim)
        if e.kind == "formula":
            a = self._formula_anim(e.formula)
            self._extend_formula_preview(a)
            return a
        if e.kind == "picture":
            a = load_json_animation(e.formula)
            a.name = e.name
            return a
        fn, itv, nf = e.gen
        return self._render_generator(e.name, fn, itv, nf)

    def preview_entry(self, e):
        self._current_entry = e
        try:
            self.set_current(self._entry_anim(e))
        except Exception as ex:                       # noqa: BLE001
            self.client.log(f"[!] Can't preview '{e.name}': {ex}")

    def play_entry(self, e, quiet=False):
        try:
            a = self._entry_anim(e)
        except Exception as ex:                       # noqa: BLE001
            self.client.log(f"[!] Can't play '{e.name}': {ex}")
            return
        if e.kind in ("gen", "picture"):
            self.set_current(a)
            self.client.upload_frames(a.name, a.frames, a.interval_ms, a.intensity, None, a.opcode)
        else:
            self.play_stock(a)

    def _init_preset_view(self, tab, title, subtitle, entries_fn, groups_order, custom=False):
        """A preset view: groups on the left, presets in the middle, the preview on the right; description,
        Play, Save and 'leave out of shuffle' underneath. Both views work the same way."""
        tk.Label(tab, text=title, font=("Segoe UI", 11, "bold"), fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W)
        tk.Label(tab, wraplength=980, justify=tk.LEFT, font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a",
                 text=subtitle).pack(anchor=tk.W, pady=(2, 6))
        if custom:
            self._motion_controls(tab)
        body = tk.Frame(tab, bg="#0f172a")
        body.pack(fill=tk.BOTH, expand=True)
        self._preview_panel(body, "Click a preset to preview it. Double-click or Play sends it to the cube.").pack(
            side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        left = tk.Frame(body, bg="#1e293b", padx=10, pady=10)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lists = tk.Frame(left, bg="#1e293b")
        lists.pack(fill=tk.BOTH, expand=True)
        glist = tk.Listbox(lists, width=24, bg="#020617", fg="#38bdf8", font=("Segoe UI", 10), bd=0,
                           selectbackground="#2563eb", activestyle="none", exportselection=False)
        glist.pack(side=tk.LEFT, fill=tk.Y)
        f = tk.Frame(lists, bg="#020617")
        f.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(8, 0))
        plist = tk.Listbox(f, bg="#020617", fg="#e2e8f0", font=("Segoe UI", 10), bd=0,
                           selectbackground="#2563eb", activestyle="none", exportselection=False)
        sb = tk.Scrollbar(f, orient=tk.VERTICAL, command=plist.yview)
        plist.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        plist.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        info = tk.Label(left, text="", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b", wraplength=540,
                        justify=tk.LEFT, anchor="w", height=3)
        info.pack(fill=tk.X, pady=(8, 0))
        row = tk.Frame(left, bg="#1e293b")
        row.pack(anchor=tk.W, pady=(4, 0))
        view = {"glist": glist, "plist": plist, "info": info, "groups": [], "shown": [], "entries_fn": entries_fn,
                "order": groups_order}

        def selected():
            sel = plist.curselection()
            return view["shown"][sel[0]] if sel and sel[0] < len(view["shown"]) else None

        def on_select(_e=None):
            e = selected()
            if not e:
                return
            self.preview_entry(e)
            self._show_entry_info(view, e)

        def on_play(_e=None):
            e = selected()
            if e:
                self.play_entry(e)

        def on_fav():
            e = selected()
            if not e:
                view["info"].configure(text="Pick a preset in the list first, then press ☆ Favourite.")
                return
            self._toggle_favourite(e)
            self._refresh_preset_views(keep=True)
            self._show_entry_info(view, e)

        def on_exclude():
            e = selected()
            if not e:
                return
            ex = self._shuffle_excluded()
            if e.key in ex:
                ex.discard(e.key)
            else:
                ex.add(e.key)
            update_config(self.client.config_file, shuffle_exclude=sorted(ex))
            self._refresh_preset_views(keep=True)
            self._show_entry_info(view, e)

        def btn(text, cmd, bg):
            b = tk.Button(row, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=4,
                          cursor="hand2", command=cmd)
            b.pack(side=tk.LEFT, padx=(0, 6))
            return b
        btn("▶ Play", on_play, "#10b981")
        view["fav_btn"] = btn("☆ Favourite", on_fav, "#a855f7")
        view["ex_btn"] = btn("🚫 Leave out of shuffle", on_exclude, "#475569")
        if custom:
            def on_delete():
                e = selected()
                if not e or e.kind not in ("formula", "picture"):
                    messagebox.showinfo("Delete", "Only your own formulas and pictures (🧮 My formulas, 🖼 My "
                                                  "pictures) can be deleted.")
                    return
                if not messagebox.askyesno("Delete", f"Delete '{e.name}'?"):
                    return
                if e.kind == "picture":
                    try:
                        os.remove(e.formula)
                    except OSError:
                        pass
                else:
                    cfg = read_config(self.client.config_file)
                    update_config(self.client.config_file,
                                  formulas=[f for f in cfg.get("formulas", []) if f.get("name") != e.name])
                self._refresh_preset_views(keep=True)
            view["del_btn"] = btn("🗑 Delete", on_delete, "#7f1d1d")

        def show_group(_e=None):
            sel = glist.curselection()
            if not view["groups"]:
                return
            g = view["groups"][sel[0] if sel else 0]
            ex = self._shuffle_excluded()
            favs = self._favourites()
            if g == FAV_GROUP:
                by_key = {e.key: e for e in self._all_entries()}
                view["shown"] = [by_key[k] for k in favs if k in by_key]
            else:
                view["shown"] = [e for e in view["all"] if e.group == g]
            plist.delete(0, tk.END)
            for e in view["shown"]:
                plist.insert(tk.END, ("🚫 " if e.key in ex else "") + ("★ " if e.key in favs else "") + e.name)
            if not view["shown"]:
                plist.insert(tk.END, "(none yet: make one on the 🧮 Preset Generator tab)"
                             if g in self.CUSTOM_GROUPS[1:3] else
                             "(none yet: pick any preset and press ☆ Favourite)" if g == FAV_GROUP else "(none)")
        view["show_group"] = show_group
        glist.bind("<<ListboxSelect>>", show_group)
        plist.bind("<<ListboxSelect>>", on_select)
        plist.bind("<Double-Button-1>", on_play)
        plist.bind("<Return>", on_play)
        if not hasattr(self, "preset_views"):
            self.preset_views = []
        self.preset_views.append(view)
        self._fill_preset_view(view)
        glist.selection_set(0 if self._favourite_entries() else 1)   # favourites first, once there are some
        show_group()
        self._shuffle_bar(left)
        return left

    def _show_entry_info(self, view, e):
        ex = e.key in self._shuffle_excluded()
        if e.kind == "stock" and e.anim.raw_binary:
            kind = "runs on the cube"
        elif e.kind == "stock":
            kind = f"{len(e.anim)} frames"
        elif e.kind == "formula":
            kind = "formula, runs on the cube (experimental)"
        elif e.kind == "picture":
            kind = "from a picture, drawn by this app and uploaded"
        else:
            kind = "drawn by this app and uploaded"
        extra = ""
        if e.group.startswith("🧪") or e.kind == "formula":
            extra = " Experimental: if the cube ever freezes, unplug it for a few seconds."
        view["info"].configure(text=f"{e.name}  ·  {kind}{'  ·  left out of shuffle' if ex else ''}\n"
                                    f"{e.description or ''}{extra}")
        view["ex_btn"].configure(text="🔀 Put back in shuffle" if ex else "🚫 Leave out of shuffle")
        fav = e.key in self._favourites()
        view["fav_btn"].configure(text="★ Unfavourite" if fav else "☆ Favourite")
        if e.key in self.NEVER_SHUFFLE:
            view["ex_btn"].configure(text="🚫 Never shuffled")

    def _fill_preset_view(self, view):
        view["all"] = view["entries_fn"]()
        groups = [FAV_GROUP]
        for g in view["order"]:
            if g in groups:
                continue
            if any(e.group == g for e in view["all"]) or g in self.CUSTOM_GROUPS[1:3]:
                groups.append(g)
        for e in view["all"]:
            if e.group not in groups:
                groups.append(e.group)
        view["groups"] = groups
        gl = view["glist"]
        sel = gl.curselection()
        gl.delete(0, tk.END)
        nfav = len([k for k in self._favourites() if k in {e.key for e in self._all_entries()}])
        for g in groups:
            gl.insert(tk.END, f"{g} ({nfav if g == FAV_GROUP else sum(1 for e in view['all'] if e.group == g)})")
        if sel and sel[0] < len(groups):
            gl.selection_set(sel[0])

    def _refresh_preset_views(self, keep=False):
        for view in getattr(self, "preset_views", []):
            psel = view["plist"].curselection()
            top = view["plist"].yview()[0]
            self._fill_preset_view(view)
            view["show_group"]()
            if keep and psel and psel[0] < view["plist"].size():
                view["plist"].selection_set(psel[0])
                view["plist"].yview_moveto(top)
        self._refresh_tray()

    def _init_stock_tab(self):
        left = self._init_preset_view(
            self.tab_stock, "Stock presets: the original Tittle set",
            "All the original presets from the Tittle cloud, built in. Most are small programs that run on the cube "
            "itself, so their preview is a simulation. Clock faces and music visualisers are on their own tabs.",
            self._stock_entries, STOCK_GROUP_ORDER)
        wcard = tk.Frame(left, bg="#0f172a", padx=10, pady=6)
        wcard.pack(fill=tk.X, pady=(8, 0))
        wr = tk.Frame(wcard, bg="#0f172a"); wr.pack(anchor=tk.W)
        tk.Label(wr, text="🌦 Weather mode   Town:", font=("Segoe UI", 9, "bold"), fg="#38bdf8", bg="#0f172a").pack(side=tk.LEFT)
        self.weather_city = tk.StringVar(value=read_config(self.client.config_file).get("weather_city", ""))
        tk.Entry(wr, textvariable=self.weather_city, width=20, bg="#020617", fg="#38bdf8", insertbackground="white",
                 bd=1).pack(side=tk.LEFT, padx=4)
        tk.Button(wr, text="▶ Start", bg="#10b981", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=8, pady=2,
                  cursor="hand2", command=self.on_weather_start).pack(side=tk.LEFT, padx=4)
        tk.Button(wr, text="Stop", bg="#334155", fg="white", font=("Segoe UI", 9), bd=0, padx=8, pady=2,
                  cursor="hand2", command=self.on_weather_stop).pack(side=tk.LEFT)
        self.weather_lbl = tk.Label(wcard, text="Plays the stock weather animation for the weather outside, updated "
                                                "every 30 minutes while this app is open (weather from open-meteo.com).",
                                    font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a", wraplength=540, justify=tk.LEFT)
        self.weather_lbl.pack(anchor=tk.W, pady=(2, 0))

    def _init_custom_tab(self):
        self._init_preset_view(
            self.tab_custom, "Custom presets: made for this app",
            "Not part of the original Tittle set. 🧪 On-cube presets are small programs that run on the cube like the "
            "stock ones; 🧮 My formulas are the ones you make on the Preset Generator tab; ✨ 3D animations and 🎨 "
            "look-alikes are drawn by this app and uploaded (smoothness and speed below apply to those).",
            self._custom_entries, self.CUSTOM_GROUPS, custom=True)

    # ---- shuffle: a random preset every few minutes ----
    # r19: the wait is measured from when the cube has the new preset (an upload can take from a moment to a minute,
    # which made the gaps look random), a one-second ticker drives a progress bar, Blank is never picked, and nothing
    # is drawn or worked out while the window is hidden.
    SHUFFLE_EVERY = [("1 minute", 1), ("5 minutes", 5), ("10 minutes", 10), ("15 minutes", 15), ("30 minutes", 30),
                     ("1 hour", 60), ("2 hours", 120), ("4 hours", 240)]
    SHUFFLE_POOLS = [("Stock and custom", "all"), ("Stock only", "stock"), ("Custom only", "custom"),
                     ("On-cube only (stock + 🧪)", "oncube"), ("★ Favourites only", "favourites")]
    NEVER_SHUFFLE = {"stock:3229"}            # Blank (an empty cube)

    def _shuffle_cfg(self):
        c = read_config(self.client.config_file).get("shuffle", {})
        return {"on": bool(c.get("on", False)), "minutes": int(c.get("minutes", 15)), "pool": c.get("pool", "all")}

    def _shuffle_bar(self, parent):
        if not hasattr(self, "shuffle_on"):
            c = self._shuffle_cfg()
            self.shuffle_on = tk.BooleanVar(value=c["on"])
            self.shuffle_every = tk.StringVar(value=next((t for t, m in self.SHUFFLE_EVERY if m == c["minutes"]),
                                                         "15 minutes"))
            self.shuffle_pool = tk.StringVar(value=next((t for t, p in self.SHUFFLE_POOLS if p == c["pool"]),
                                                        "Stock and custom"))
            self.shuffle_labels, self.shuffle_bars = [], []
            self._shuffle_due = None             # time.time() when the next preset plays
            self._shuffle_period = 60.0
            self._shuffle_waiting = False         # an upload is still going: the countdown starts when it's done
            self._shuffle_busy = False
            self._shuffle_job = None
            self.root.after(1000, self._shuffle_tick)
            if c["on"]:
                self.root.after(8000, lambda: self._shuffle_arm(first=True))
        bar = tk.Frame(parent, bg="#0f172a", padx=10, pady=6)
        bar.pack(fill=tk.X, pady=(8, 0))
        r = tk.Frame(bar, bg="#0f172a"); r.pack(anchor=tk.W)
        tk.Checkbutton(r, text="🔀 Shuffle: a random preset every", variable=self.shuffle_on, command=self._shuffle_changed,
                       font=("Segoe UI", 9, "bold"), fg="#38bdf8", bg="#0f172a", selectcolor="#1e293b",
                       activebackground="#0f172a").pack(side=tk.LEFT)
        self._dropdown(r, self.shuffle_every, [t for t, _m in self.SHUFFLE_EVERY],
                       lambda _v: self._shuffle_changed(), width=10).pack(side=tk.LEFT, padx=4)
        tk.Label(r, text="from", font=("Segoe UI", 9), fg="#cbd5e1", bg="#0f172a").pack(side=tk.LEFT)
        self._dropdown(r, self.shuffle_pool, [t for t, _p in self.SHUFFLE_POOLS],
                       lambda _v: self._shuffle_changed(),
                       width=max(len(t) for t, _p in self.SHUFFLE_POOLS) + 1).pack(side=tk.LEFT, padx=4)
        tk.Button(r, text="⏭ Next", bg="#334155", fg="white", font=("Segoe UI", 9), bd=0, padx=8, pady=2,
                  cursor="hand2", command=lambda: self._shuffle_fire(manual=True)).pack(side=tk.LEFT, padx=4)
        pr = tk.Frame(bar, bg="#0f172a"); pr.pack(fill=tk.X, pady=(4, 0))
        sc = getattr(self, "ui_scale", 1.0)
        cv = tk.Canvas(pr, height=int(8 * sc), bg="#1e293b", highlightthickness=0)
        cv.pack(side=tk.LEFT, fill=tk.X, expand=True)
        cv.create_rectangle(0, 0, 0, int(8 * sc), fill="#38bdf8", width=0, tags="fill")
        left = tk.Label(pr, text="", font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a", width=16, anchor="e")
        left.pack(side=tk.LEFT, padx=(6, 0))
        self.shuffle_bars.append((cv, left))
        lbl = tk.Label(bar, text="", font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a", wraplength=540, justify=tk.LEFT)
        lbl.pack(anchor=tk.W, pady=(2, 0))
        self.shuffle_labels.append(lbl)
        self._shuffle_status()

    def _shuffle_status(self, text=None):
        if text is None:
            n = len(self._shuffle_pool_entries())
            text = (f"Picks from {n} presets. Use 🚫 Leave out of shuffle on any preset you don't want. Off stops it."
                    if not self.shuffle_on.get() else
                    f"Shuffling {n} presets every {self.shuffle_every.get()}. Off (or unticking this) stops it. "
                    "It skips a turn while the cube is switched off by its schedule.")
        for lbl in getattr(self, "shuffle_labels", []):
            lbl.configure(text=text)

    def _shuffle_changed(self):
        minutes = dict(self.SHUFFLE_EVERY).get(self.shuffle_every.get(), 15)
        pool = dict(self.SHUFFLE_POOLS).get(self.shuffle_pool.get(), "all")
        update_config(self.client.config_file, shuffle={"on": bool(self.shuffle_on.get()), "minutes": minutes,
                                                         "pool": pool})
        if self.shuffle_on.get():
            self._shuffle_arm(first=True)
        else:
            self._shuffle_cancel()
        self._shuffle_status()
        self._refresh_tray()

    def _shuffle_cancel(self):
        self._shuffle_due = None
        self._shuffle_waiting = False
        if self._shuffle_job:
            self.root.after_cancel(self._shuffle_job)
            self._shuffle_job = None
        self._shuffle_draw()

    def _shuffle_arm(self, first=False):
        """Start the countdown to the next preset (first: play one now)."""
        self._shuffle_cancel()
        if not self.shuffle_on.get():
            return
        if first:
            self._shuffle_job = self.root.after(500, self._shuffle_fire)
            return
        self._shuffle_period = 60.0 * dict(self.SHUFFLE_EVERY).get(self.shuffle_every.get(), 15)
        self._shuffle_due = time.time() + self._shuffle_period

    def _shuffle_tick(self):
        """Once a second: wait for an upload to finish, then count down and play the next one when it's due."""
        try:
            if self.shuffle_on.get():
                if self._shuffle_waiting:
                    w = self.client.active_worker
                    if not (w and w.is_alive()) or time.time() - self._shuffle_wait_start > 120:
                        self._shuffle_waiting = False
                        self._shuffle_arm()
                elif self._shuffle_due is not None and time.time() >= self._shuffle_due:
                    if time.time() - self._shuffle_due > 600:      # the computer was asleep: start the wait again
                        self._shuffle_arm()
                    else:
                        self._shuffle_due = None
                        self._shuffle_fire()
            self._shuffle_draw()
        finally:
            self.root.after(1000, self._shuffle_tick)

    def _shuffle_draw(self):
        if not self._window_visible():
            return
        if self.shuffle_on.get() and self._shuffle_waiting:
            frac, text = 0.0, "sending…"
        elif self.shuffle_on.get() and self._shuffle_due is not None:
            rem = max(0.0, self._shuffle_due - time.time())
            frac = 1.0 - rem / max(1.0, self._shuffle_period)
            m, sec = divmod(int(rem + 0.5), 60)
            h, m = divmod(m, 60)
            text = (f"next in {h}:{m:02d}:{sec:02d}" if h else f"next in {m}:{sec:02d}")
        else:
            frac, text = 0.0, ""
        for cv, lbl in getattr(self, "shuffle_bars", []):
            try:
                w = max(1, cv.winfo_width())
                cv.coords("fill", 0, 0, int(w * frac), cv.winfo_height())
                lbl.configure(text=text)
            except Exception:
                pass

    def _shuffle_pool_entries(self):
        pool = dict(self.SHUFFLE_POOLS).get(self.shuffle_pool.get(), "all") if hasattr(self, "shuffle_pool") else "all"
        if pool == "stock":
            entries = self._stock_entries()
        elif pool == "custom":
            entries = self._custom_entries()
        elif pool == "favourites":
            entries = self._favourite_entries()
        else:
            entries = self._all_entries()
            if pool == "oncube":
                entries = [e for e in entries if e.kind not in ("gen", "picture")]
        ex = self._shuffle_excluded() | self.NEVER_SHUFFLE
        return [e for e in entries if e.key not in ex]

    def _shuffle_fire(self, manual=False):
        self._shuffle_job = None
        if not manual and not self.shuffle_on.get():
            return
        entries = self._shuffle_pool_entries()
        last = getattr(self, "_shuffle_last", None)
        if len(entries) > 1:
            entries = [e for e in entries if e.key != last]
        if not entries or not self.client.ip:
            self._shuffle_status("Shuffle: nothing to pick from." if not entries else "Shuffle: no cube connected yet.")
            self._shuffle_arm()
            return
        e = random.choice(entries)
        self._shuffle_last = e.key
        self._shuffle_due = None
        self._shuffle_waiting = True              # the bar shows "sending…" until the cube has it
        self._shuffle_wait_start = time.time()

        def go():
            info = self.client.peek_mode()
            if info is None:                 # switched off by its schedule (it doesn't answer then): skip a turn
                self.events.put(("call", lambda: (self._shuffle_status(
                    "Shuffle: the cube is off or not answering, trying again next time."), self._shuffle_arm())))
                return
            self.events.put(("call", lambda: self._shuffle_play(e)))
        self._bg(go)

    def _shuffle_play(self, e):
        self._shuffle_busy = True
        try:
            self.play_entry(e, quiet=not self._window_visible())
        finally:
            self.root.after(2000, lambda: setattr(self, "_shuffle_busy", False))
        self._shuffle_status(f"Shuffle: now playing '{e.name}' ({datetime.now().strftime('%H:%M')}). "
                             f"Next {self.shuffle_every.get()} after it has reached the cube." if self.shuffle_on.get()
                             else f"Playing '{e.name}'.")
        if self.shuffle_on.get():
            self._shuffle_waiting = True
            self._shuffle_wait_start = time.time()
        else:
            self._shuffle_waiting = False

    def stop_shuffle(self, why=""):
        if getattr(self, "shuffle_on", None) is not None and self.shuffle_on.get():
            self.shuffle_on.set(False)
            self._shuffle_changed()
            if why:
                self.client.log(f"[i] Shuffle stopped: {why}")

    def play_stock(self, a):
        self.set_current(a)
        self.client.upload_frames(a.name, a.frames, a.interval_ms, self.cur_intensity, a.anim_id, a.opcode,
                                  a.version, a.raw_interval, a.raw_binary)

    # ---- favourites (r19: replaces "Add to Saved presets", which only added to a list on the Originals tab) ----
    def _favourites(self):
        cfg = read_config(self.client.config_file)
        favs = [k for k in cfg.get("favourites", []) if isinstance(k, str)]
        if not cfg.get("favourites_migrated"):          # the old Saved presets that are built in become favourites
            stock_ids = {a.anim_id for _g, a in self.stock}
            for p in cfg.get("stored_presets", []):
                k = f"stock:{p.get('id')}"
                if p.get("id") in stock_ids and k not in favs:
                    favs.append(k)
            update_config(self.client.config_file, favourites=favs, favourites_migrated=True)
        return favs

    def _toggle_favourite(self, e):
        favs = self._favourites()
        if e.key in favs:
            favs.remove(e.key)
            self.client.log(f"[i] '{e.name}' removed from ★ Favourites.")
        else:
            favs.append(e.key)
            self.client.log(f"[+] '{e.name}' added to ★ Favourites (top of the preset lists, the tray menu and "
                            f"'Favourites only' shuffle).")
        update_config(self.client.config_file, favourites=favs)
        self._refresh_tray()

    def _favourite_entries(self):
        by_key = {e.key: e for e in self._all_entries()}
        return [by_key[k] for k in self._favourites() if k in by_key]

    def _save_stock_preset(self, a):
        presets = self._saved_presets()
        if not any(p["id"] == a.anim_id and p["version"] == a.version for p in presets):
            presets.append({"name": a.name, "id": a.anim_id, "version": a.version, "opcode": a.opcode})
            update_config(self.client.config_file, stored_presets=presets)
            self._refresh_saved()
        self.client.log(f"[+] '{a.name}' added to ⭐ Saved presets (it plays from the cube once it has been sent once).")

    # ---- weather mode (the official app asked Tittle's server; open-meteo.com is free and needs no key) ----
    WMO_TO_STOCK = [((0,), "Sunny"), ((1,), "Few Clouds"), ((2,), "Scattered Clouds"), ((3,), "Broken Clouds"),
                    ((45, 48), "Mist"), (tuple(range(51, 58)) + (80, 81, 82), "Shower Rain"),
                    (tuple(range(61, 68)), "Rain"), (tuple(range(71, 78)) + (85, 86), "Snow"),
                    ((95, 96, 99), "Thunder")]

    def _weather_preset(self, code, is_day):
        name = "Broken Clouds"
        for codes, nm in self.WMO_TO_STOCK:
            if code in codes:
                name = nm
                break
        if name == "Sunny" and not is_day:
            name = "Moon"
        return next((a for g, a in self.stock if g == "Weather" and a.name == name), None), name

    @staticmethod
    def _http_json(url):
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "TittleLight-desktop"})
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8"))

    def on_weather_start(self):
        city = self.weather_city.get().strip()
        if not city:
            messagebox.showinfo("Weather", "Type your town first.")
            return
        update_config(self.client.config_file, weather_city=city)
        self._weather_on = True
        self._weather_anim = None
        self._bg(self._weather_update, city)

    def on_weather_stop(self):
        self._weather_on = False
        job = getattr(self, "_weather_job", None)
        if job:
            self.root.after_cancel(job)
            self._weather_job = None
        self.weather_lbl.configure(text="Weather mode stopped.")

    def _weather_update(self, city):
        from urllib.parse import quote
        try:
            geo = self._http_json(f"https://geocoding-api.open-meteo.com/v1/search?count=1&name={quote(city)}")
            if not geo.get("results"):
                raise ValueError(f"couldn't find a town called '{city}'")
            g = geo["results"][0]
            cur = self._http_json(f"https://api.open-meteo.com/v1/forecast?latitude={g['latitude']}"
                                  f"&longitude={g['longitude']}&current=weather_code,is_day,temperature_2m")["current"]
        except Exception as e:
            msg = f"Weather not available: {e}"
            self.events.put(("call", lambda: self.weather_lbl.configure(text=msg)))
            return
        anim, name = self._weather_preset(int(cur.get("weather_code", 3)), bool(cur.get("is_day", 1)))

        def ui():
            if not getattr(self, "_weather_on", False):
                return
            prev = getattr(self, "_weather_anim", None)
            if prev is not None and self.client.last_anim_id not in (None, prev.anim_id):
                self.on_weather_stop()           # something else was played since: weather mode ends
                return
            self.weather_lbl.configure(text=f"{g.get('name')}: {name}, {cur.get('temperature_2m')}°. "
                                            f"Next update in 30 minutes.")
            if anim is not None and (prev is None or prev.anim_id != anim.anim_id):
                self.play_stock(anim)
            self._weather_anim = anim
            self._weather_job = self.root.after(30 * 60 * 1000, lambda: self._bg(self._weather_update, city))
        self.events.put(("call", ui))

    # --------------------------------------------------------------------------
    # TAB 4: 3D CLOCK
    # --------------------------------------------------------------------------
    def _init_clock_tab(self):
        tk.Label(self.tab_clock, text="Clock", font=("Segoe UI", 11, "bold"), fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W)
        self.clock_time_lbl = tk.Label(self.tab_clock, text=datetime.now().strftime("%H:%M:%S"),
                                       font=("Consolas", 20, "bold"), fg="#38bdf8", bg="#0f172a")
        self.clock_time_lbl.pack(anchor=tk.W, pady=(2, 8))
        cbody = tk.Frame(self.tab_clock, bg="#0f172a")
        cbody.pack(fill=tk.BOTH, expand=True)
        self._preview_panel(cbody, "Click a face to preview it (the simulated clock runs from 10:08).").pack(
            side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        ccol = tk.Frame(cbody, bg="#0f172a")
        ccol.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        def btn(parent, text, cmd, bg="#334155"):
            return tk.Button(parent, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=5,
                             cursor="hand2", command=cmd)

        faces = tk.Frame(ccol, bg="#1e293b", padx=15, pady=12)
        self.clock_b_frame = faces
        faces.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        tk.Label(faces, text="A · The cube's own clock faces", font=("Segoe UI", 10, "bold"),
                 fg="#38bdf8", bg="#1e293b").pack(anchor=tk.W)
        tk.Label(faces, wraplength=560, justify=tk.LEFT, font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b",
                 text="The official clock faces run on the cube and keep time by themselves, even with this computer "
                      "off. Sending one also sets the cube's clock from this computer.").pack(anchor=tk.W, pady=(2, 6))
        self.clock_list, self.clock_info = self._cm_list(faces, "clock", self.on_clock_face)
        r = tk.Frame(faces, bg="#1e293b"); r.pack(anchor=tk.W, pady=(6, 0))
        btn(r, "🕒 Show on cube", self.on_clock_face, "#2563eb").pack(side=tk.LEFT)
        btn(r, "📂 Import TittleDump folder…", self.on_import_cm).pack(side=tk.LEFT, padx=6)
        adv = tk.Frame(faces, bg="#1e293b"); adv.pack(anchor=tk.W, pady=(8, 0))
        tk.Label(adv, text="By ID:", font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT)
        self.clock_face_var = tk.StringVar(value="1")
        self.clock_ver_var = tk.StringVar(value="1")
        for lbl, var in (("face", self.clock_face_var), ("version", self.clock_ver_var)):
            tk.Label(adv, text=lbl, font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT, padx=(6, 0))
            tk.Entry(adv, textvariable=var, width=7, font=("Consolas", 9), bg="#0f172a", fg="#38bdf8",
                     insertbackground="white").pack(side=tk.LEFT, padx=(4, 0))
        btn(adv, "Sync", self.on_sync_clock).pack(side=tk.LEFT, padx=6)
        btn(adv, "🔍 Find faces the cube holds", self.on_find_faces).pack(side=tk.LEFT)

        live = tk.Frame(ccol, bg="#1e293b", padx=15, pady=12)
        live.pack(fill=tk.X)
        tk.Label(live, text="B · App-drawn clock (works on any cube)", font=("Segoe UI", 10, "bold"),
                 fg="#38bdf8", bg="#1e293b").pack(anchor=tk.W)
        tk.Label(live, wraplength=560, justify=tk.LEFT, font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b",
                 text="Shows the hours (orange) and minutes (blue) in turn on the front of the cube. This uses the "
                      "computer's clock: the app redraws it every minute, so keep the app open. Playing anything else "
                      "stops it.").pack(anchor=tk.W, pady=(2, 6))
        r = tk.Frame(live, bg="#1e293b"); r.pack(anchor=tk.W)
        self.live_btn = btn(r, "▶ Start live clock", self.toggle_live_clock, "#10b981")
        self.live_btn.pack(side=tk.LEFT)
        self.clock_12h = tk.BooleanVar(value=bool(read_config(self.client.config_file).get("clock_12h", True)))
        tk.Checkbutton(r, text="12-hour (purple bar on top = PM)", variable=self.clock_12h, command=self._on_clock_fmt,
                       bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b",
                       font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=12)
        self.live_clock_on, self.live_clock_last = False, None
        self._update_clock_preview()

    # ---- clock faces / music visualisers shared helpers ----
    CM_EMPTY = {"clock": "No clock faces in this app yet.", "music": "No music visualizers in this app yet."}

    def _cm_list(self, parent, kind, on_play):
        f = tk.Frame(parent, bg="#020617")
        f.pack(fill=tk.BOTH, expand=True)
        lb = tk.Listbox(f, bg="#020617", fg="#e2e8f0", font=("Segoe UI", 10), bd=0, height=7,
                        selectbackground="#2563eb", activestyle="none", exportselection=False)
        sb = tk.Scrollbar(f, orient=tk.VERTICAL, command=lb.yview)
        lb.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        info = tk.Label(parent, text="", font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b", wraplength=560,
                        justify=tk.LEFT)
        info.pack(anchor=tk.W, pady=(4, 0))
        lb.bind("<Double-Button-1>", lambda e: on_play())
        lb.bind("<Return>", lambda e: on_play())
        lb.bind("<<ListboxSelect>>", lambda e: self._cm_select(kind))
        self.cm_widgets = getattr(self, "cm_widgets", {})
        self.cm_widgets[kind] = (lb, info)
        self._cm_fill(kind)
        return lb, info

    def _cm_fill(self, kind):
        lb, info = self.cm_widgets[kind]
        lb.delete(0, tk.END)
        items = self.cm_library.get(kind, [])
        for a in items:
            lb.insert(tk.END, f"{a.name}   ·   {a.description.replace('Clock: ', '').replace('Music: ', '')}"
                      if a.description else f"{a.name}   ·   ID {a.anim_id} v{a.version}")
        if items:
            info.configure(text=f"{len(items)} available. Click one, then double-click or press the button to send it.")
        else:
            info.configure(text=self.CM_EMPTY[kind] + " They come from the Tittle cloud: run cloud-tools/"
                                "tittle_cloud_dump.py (the r17 version also saves clock and music), then press "
                                "'Import TittleDump folder…' and pick the TittleDump folder it made.", fg="#fbbf24")

    def _cm_selected(self, kind):
        lb, _info = self.cm_widgets[kind]
        sel = lb.curselection()
        items = self.cm_library.get(kind, [])
        return items[sel[0]] if sel and sel[0] < len(items) else None

    def _cm_select(self, kind):
        a = self._cm_selected(kind)
        if a is None:
            return
        attach_preview(a, self.previews)
        if a.preview_frames or (a.frames and any(any(f) for f in a.frames) and not a.raw_binary):
            self.set_current(a)
        _lb, info = self.cm_widgets[kind]
        info.configure(text=f"{a.name}: {re.sub(r'^(Clock|Music): ', '', a.description) or 'no description'}"
                            f"  (ID {a.anim_id} v{a.version})")
        if kind == "clock":
            self.clock_face_var.set(str(a.anim_id)); self.clock_ver_var.set(str(a.version))
        else:
            self.music_style.set(str(a.anim_id)); self.music_ver.set(str(a.version))

    def _cm_by_id(self, kind, anim_id, version):
        return next((a for a in self.cm_library.get(kind, []) if a.anim_id == anim_id and a.version == version), None)

    def on_import_cm(self):
        folder = filedialog.askdirectory(title="Choose the TittleDump folder (made by tittle_cloud_dump.py)")
        if not folder:
            return
        pack = clock_music_from_dump(folder)
        if not pack:
            messagebox.showinfo("No clock or music",
                                "That folder has no clock faces or music visualizers. Only TittleDump folders made "
                                "by the r17 (or newer) tittle_cloud_dump.py include them (files groups_type4.json "
                                "and groups_type5.json).")
            return
        import gzip
        path = user_clock_music_path(self.client.config_file)
        old = []
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                old = json.load(fh).get("animations", [])
        except Exception:
            pass
        keys = {(a.get("anim_id"), a.get("anim_version")) for a in pack["animations"]}
        pack["animations"] += [a for a in old if (a.get("anim_id"), a.get("anim_version")) not in keys]
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(pack, fh, separators=(",", ":"))
        self.cm_library = load_clock_music(self.client.config_file)
        for kind in self.cm_widgets:
            self._cm_fill(kind)
        n = {k: sum(1 for a in pack["animations"] if a.get("kind") == k) for k in ("clock", "music")}
        self.client.log(f"[+] Imported {n['clock']} clock face(s) and {n['music']} music visualizer(s) from {folder}")
        messagebox.showinfo("Imported", f"{n['clock']} clock face(s) and {n['music']} music visualizer(s) imported. "
                                        "They are kept for next time.")

    def on_clock_face(self):
        a = self._cm_selected("clock")
        if a is None:
            return self.on_sync_clock()
        if self.live_clock_on:
            self.toggle_live_clock()
        self.client.sync_clock(a.anim_id, self.cur_intensity, a.version, a.raw_binary,
                               None if a.raw_binary else a.frames, name=a.name)

    def _update_clock_preview(self):
        twelve = getattr(self, "clock_12h", None) is not None and self.clock_12h.get()
        self.clock_time_lbl.configure(text=datetime.now().strftime("%I:%M:%S %p" if twelve else "%H:%M:%S"))
        if getattr(self, "live_clock_on", False):
            now = datetime.now()
            if (now.hour, now.minute) != self.live_clock_last and not getattr(self, "_pizza_busy", False):
                self.live_clock_last = (now.hour, now.minute)
                self.client.upload_frames(f"Clock {now:%H:%M}",
                                          All3DGenerators.time_frames(now.hour, now.minute, self.clock_12h.get()),
                                          1600, self.cur_intensity, opcode=OPCODE_PAINT)
        self.root.after(1000, self._update_clock_preview)

    def _other_action(self, method, args):
        """Anything else shown on the cube (preset, colour, Off, stored mood...) stops the live clock,
        otherwise the clock would take over again at the next minute. A lamp colour, gradient, clock or music
        stops the shuffle (presets played by hand don't: the shuffle just carries on from them)."""
        stops_shuffle = (method in ("set_solid_color", "sync_clock", "set_music_mode")
                         or (method == "upload_frames" and args and str(args[0]).startswith(("Clock ", "Gradient"))))
        if stops_shuffle and not getattr(self, "_shuffle_busy", False):
            self.stop_shuffle("something else (a colour, clock or music) was put on the cube")
        is_clock = method == "upload_frames" and args and str(args[0]).startswith("Clock ")
        if getattr(self, "live_clock_on", False) and not is_clock:
            self.toggle_live_clock()
            self.client.log("[i] Live clock stopped because something else was played.")

    def _on_clock_fmt(self):
        update_config(self.client.config_file, clock_12h=bool(self.clock_12h.get()))
        self.live_clock_last = None          # redraw on the next tick

    def toggle_live_clock(self):
        self.live_clock_on = not self.live_clock_on
        self.live_clock_last = None
        self.live_btn.configure(text="■ Stop live clock" if self.live_clock_on else "▶ Start live clock",
                                bg="#991b1b" if self.live_clock_on else "#10b981")

    def on_find_faces(self):
        """Try clock face IDs 1-100 (versions 1-3). A hit means the cube can run its own clock."""
        if self.live_clock_on:
            self.toggle_live_clock()

        def hit(face, ver):
            self.client.stop_flag.set()          # first face found is enough
            def ui():
                self.clock_face_var.set(str(face)); self.clock_ver_var.set(str(ver))
                if self.live_clock_on:
                    self.toggle_live_clock()
            self.events.put(("call", ui))
        self.client.log("[*] Looking for clock faces stored on the cube. If one is found, the cube shows it and "
                        "keeps time by itself (no app needed).")
        self.client.scan_stored(1, 100, [1, 2, 3], 0x34, self.cur_intensity, on_hit=hit)

    def on_sync_clock(self):
        try:
            face, ver = int(self.clock_face_var.get()), int(self.clock_ver_var.get())
        except ValueError:
            messagebox.showerror("Bad ID", "Face ID and version must be numbers.")
            return
        if self.live_clock_on:
            self.toggle_live_clock()
        a = self._cm_by_id("clock", face, ver)
        if a is not None:
            self.client.sync_clock(face, self.cur_intensity, ver, a.raw_binary, None if a.raw_binary else a.frames,
                                   name=a.name)
        else:
            self.client.sync_clock(face_id=face, intensity=self.cur_intensity, version=ver)

    # --------------------------------------------------------------------------
    # TAB 5: MUSIC MODE
    # --------------------------------------------------------------------------
    def _init_music_tab(self):
        tk.Label(self.tab_music, text="Music visualizer", font=("Segoe UI", 11, "bold"),
                 fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W, pady=(0, 6))
        mbody = tk.Frame(self.tab_music, bg="#0f172a")
        mbody.pack(fill=tk.BOTH, expand=True)
        self._preview_panel(mbody, "Click a visualizer to preview it. The preview plays along to a made-up song, "
                                   "since the cube listens with its own microphone.").pack(side=tk.RIGHT, fill=tk.Y,
                                                                                          padx=(8, 0))
        box = tk.Frame(mbody, bg="#1e293b", padx=15, pady=12)
        box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(box, wraplength=560, justify=tk.LEFT, font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b",
                 text="The cube listens with its own microphone and runs the visualizer itself, so put it near the "
                      "music. Pick a visualizer and press Start.").pack(anchor=tk.W, pady=(0, 6))
        self.music_list, self.music_info = self._cm_list(box, "music", self.on_music)
        r = tk.Frame(box, bg="#1e293b"); r.pack(fill=tk.X, pady=(8, 0))
        tk.Label(r, text="Microphone sensitivity:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1",
                 bg="#1e293b").pack(side=tk.LEFT)
        self.music_sens = tk.Scale(r, from_=0, to=100, orient=tk.HORIZONTAL, bg="#1e293b", fg="#e2e8f0",
                                   highlightthickness=0, length=260)
        self.music_sens.set(int(read_config(self.client.config_file).get("music_sensitivity", 50)))
        self.music_sens.pack(side=tk.LEFT, padx=8)
        r = tk.Frame(box, bg="#1e293b"); r.pack(anchor=tk.W, pady=(6, 0))
        tk.Button(r, text="🎵 Start music mode", bg="#8b5cf6", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=5, cursor="hand2", command=self.on_music).pack(side=tk.LEFT)
        tk.Button(r, text="📂 Import TittleDump folder…", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=5, cursor="hand2", command=self.on_import_cm).pack(side=tk.LEFT, padx=6)
        adv = tk.Frame(box, bg="#1e293b"); adv.pack(anchor=tk.W, pady=(8, 0))
        tk.Label(adv, text="By ID:", font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT)
        self.music_style = tk.StringVar(value="1")
        self.music_ver = tk.StringVar(value="1")
        for lbl, var in (("visualizer", self.music_style), ("version", self.music_ver)):
            tk.Label(adv, text=lbl, font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT, padx=(6, 0))
            tk.Entry(adv, textvariable=var, width=7, font=("Consolas", 9), bg="#0f172a", fg="#38bdf8",
                     insertbackground="white").pack(side=tk.LEFT, padx=(4, 0))

    def on_music(self):
        try:
            sid, ver = int(self.music_style.get()), int(self.music_ver.get())
        except ValueError:
            messagebox.showerror("Bad ID", "ID and version must be numbers.")
            return
        sens = int(self.music_sens.get())
        update_config(self.client.config_file, music_sensitivity=sens)
        if self.live_clock_on:
            self.toggle_live_clock()
        a = self._cm_selected("music") or self._cm_by_id("music", sid, ver)
        if a is not None and (a.anim_id, a.version) == (sid, ver):
            self.client.set_music_mode(sid, sens, self.cur_intensity, ver, a.raw_binary,
                                       None if a.raw_binary else a.frames, name=a.name)
        else:
            self.client.set_music_mode(style_id=sid, sensitivity=sens, intensity=self.cur_intensity, version=ver)

    # --------------------------------------------------------------------------
    # PRESET GENERATOR: colour formulas that run on the cube (the formula player, see tittle_formula.py)
    # --------------------------------------------------------------------------
    def _init_picture_tab(self):
        import tittle_formula as F
        self.gen_anim = None
        tk.Label(self.tab_pic, text="Make a new preset that runs on the cube", font=("Segoe UI", 11, "bold"),
                 fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W)
        tk.Label(self.tab_pic, font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a", wraplength=980, justify=tk.LEFT,
                 text="Two ways to make a preset. 🧮 A formula is a few lines of maths that say what colour each "
                      "light is at each moment: the app packs it into a small player program that runs on the cube, "
                      "like the stock presets, so it's smooth and endless (ask any AI chat to write one). 🖼 A picture "
                      "or animated GIF is drawn into an animation by this app and uploaded. Experimental: if the cube "
                      "ever freezes, unplug it for a few seconds.").pack(anchor=tk.W, pady=(2, 8))
        body = tk.Frame(self.tab_pic, bg="#0f172a")
        body.pack(fill=tk.BOTH, expand=True)
        self._preview_panel(body, "The preview runs the formula exactly as the cube will.").pack(
            side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        outer = tk.Frame(body, bg="#0f172a")
        outer.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        # r19: two ways to make a preset, switched at the top; the picture one has its own amber look
        modes = tk.Frame(outer, bg="#0f172a")
        modes.pack(fill=tk.X, pady=(0, 6))
        left = tk.Frame(outer, bg="#0f172a")
        pic = tk.Frame(outer, bg="#1c1408", highlightthickness=2, highlightbackground="#f59e0b", padx=12, pady=8)
        self.gen_mode_btns = {}

        def show_mode(m):
            (pic if m == "formula" else left).pack_forget()
            (left if m == "formula" else pic).pack(fill=tk.BOTH, expand=True)
            for k, b in self.gen_mode_btns.items():
                on = k == m
                b.configure(bg=("#2563eb" if k == "formula" else "#d97706") if on else "#1e293b",
                            fg="white" if on else "#94a3b8")
        for key, text in (("formula", "🧮 Formula: write it, or ask an AI"), ("picture", "🖼 Picture or animated GIF")):
            b = tk.Button(modes, text=text, font=("Segoe UI", 10, "bold"), bd=0, padx=14, pady=6, cursor="hand2",
                          command=lambda k=key: show_mode(k))
            b.pack(side=tk.LEFT, padx=(0, 6))
            self.gen_mode_btns[key] = b
        self._init_picture_maker(pic)
        show_mode("formula")

        def card(title):
            f = tk.Frame(left, bg="#1e293b", padx=12, pady=8)
            f.pack(fill=tk.X, pady=(0, 8))
            tk.Label(f, text=title, font=("Segoe UI", 10, "bold"), fg="#38bdf8", bg="#1e293b").pack(anchor=tk.W)
            return f

        def btn(parent, text, cmd, bg="#334155"):
            return tk.Button(parent, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10,
                             pady=4, cursor="hand2", command=cmd)
        lab = lambda p, t, **kw: tk.Label(p, text=t, font=kw.pop("font", ("Segoe UI", 9)), fg=kw.pop("fg", "#cbd5e1"),
                                          bg="#1e293b", **kw)

        c1 = card("1 · Ask an AI (ChatGPT, Gemini, Claude…)")
        r = tk.Frame(c1, bg="#1e293b"); r.pack(fill=tk.X, pady=4)
        lab(r, "Describe it:").pack(side=tk.LEFT)
        self.gen_idea = tk.Entry(r, width=40, bg="#0f172a", fg="#38bdf8", insertbackground="white", bd=1)
        self.gen_idea.pack(side=tk.LEFT, padx=6)
        btn(r, "📋 Copy the prompt", self.on_gen_prompt).pack(side=tk.LEFT, padx=4)
        lab(c1, "e.g. \"a slow purple storm\" or \"green fireflies in a dark forest\". Paste the prompt into the AI "
                "chat, then paste its whole answer below.", fg="#94a3b8", wraplength=560, justify=tk.LEFT).pack(anchor=tk.W)

        c2 = card("2 · The formula (paste the AI's answer, or write or edit it yourself)")
        r = tk.Frame(c2, bg="#1e293b"); r.pack(fill=tk.X, pady=(4, 2))
        lab(r, "Name").pack(side=tk.LEFT)
        self.gen_name = tk.Entry(r, width=22, bg="#0f172a", fg="#38bdf8", insertbackground="white", bd=1)
        self.gen_name.pack(side=tk.LEFT, padx=6)
        lab(r, "Start from an example").pack(side=tk.LEFT, padx=(10, 0))
        self.gen_example = tk.StringVar(value="")
        self._dropdown(r, self.gen_example, [n for n, _d, _t in F.EXAMPLES], self.on_gen_example,
                       width=16).pack(side=tk.LEFT, padx=4)
        r = tk.Frame(c2, bg="#1e293b"); r.pack(fill=tk.X, pady=2)
        lab(r, "Description").pack(side=tk.LEFT)
        self.gen_desc = tk.Entry(r, width=60, bg="#0f172a", fg="#cbd5e1", insertbackground="white", bd=1)
        self.gen_desc.pack(side=tk.LEFT, padx=6, fill=tk.X, expand=True)
        self.gen_text = tk.Text(c2, height=9, bg="#020617", fg="#e2e8f0", insertbackground="white", bd=0,
                                font=("Consolas", 10), undo=True)
        self.gen_text.pack(fill=tk.X, pady=4)
        r = tk.Frame(c2, bg="#1e293b"); r.pack(fill=tk.X)
        btn(r, "✨ Try it", self.on_gen_try, "#2563eb").pack(side=tk.LEFT)
        btn(r, "⚡ Play on cube", self.on_gen_play, "#10b981").pack(side=tk.LEFT, padx=6)
        btn(r, "💾 Save to Custom Presets", self.on_gen_save, "#a855f7").pack(side=tk.LEFT)
        lab(r, "   Speed").pack(side=tk.LEFT)
        tk.Scale(r, from_=0.5, to=2.0, resolution=0.25, orient=tk.HORIZONTAL, variable=self.speed_var, length=110,
                 showvalue=True, command=lambda _v: self._save_motion(), bg="#1e293b", fg="#cbd5e1",
                 highlightthickness=0, troughcolor="#0f172a").pack(side=tk.LEFT)
        lab(r, "x").pack(side=tk.LEFT)
        self.gen_status = tk.Label(c2, text="", font=("Segoe UI", 9), fg="#93c5fd", bg="#1e293b", wraplength=560,
                                   justify=tk.LEFT)
        self.gen_status.pack(anchor=tk.W, pady=(4, 0))

        c3 = card("How formulas work")
        lab(c3, "Each line is  name = maths.  Inputs: x, y, z (0-7, y is up), t (seconds), r (distance from the "
                "centre, 0-6), a (angle round the middle, 0-1), pi.  Set h, s, v (hue, saturation, brightness, 0-1) "
                "or r, g, b.  Functions: sin cos abs floor fract sqrt sat hash min max mix clamp step if rand.  "
                "# starts a comment.", fg="#94a3b8", wraplength=560, justify=tk.LEFT, font=("Segoe UI", 8)).pack(anchor=tk.W)
        self.on_gen_example(F.EXAMPLES[0][0])

    # ---- Preset Generator, picture mode: a picture or an animated GIF made into an app-drawn animation ----
    def _pictures_dir(self):
        return os.path.splitext(self.client.config_file)[0] + "_pictures"

    def _init_picture_maker(self, box):
        import tittle_image as TI
        amber, bg = "#fbbf24", "#1c1408"
        lab = lambda p, t, **kw: tk.Label(p, text=t, font=kw.pop("font", ("Segoe UI", 9)), fg=kw.pop("fg", "#fde68a"),
                                          bg=bg, **kw)
        tk.Label(box, text="🖼 Make a preset from a picture or an animated GIF", font=("Segoe UI", 10, "bold"),
                 fg=amber, bg=bg).pack(anchor=tk.W)
        lab(box, "The picture is shrunk to 8x8 lights and moved through the cube with an effect. An animated GIF "
                 "plays its own frames too (up to 24). The app draws the animation and sends it to the cube, like "
                 "the ✨ 3D animations. Pictures with a plain background and a bold subject work best.",
            fg="#d6c7a1", wraplength=560, justify=tk.LEFT).pack(anchor=tk.W, pady=(2, 6))
        r = tk.Frame(box, bg=bg); r.pack(fill=tk.X, pady=2)
        tk.Button(r, text="📂 Open picture or GIF…", bg="#d97706", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, cursor="hand2", command=self.on_pic_open).pack(side=tk.LEFT)
        self.pic_file_lbl = lab(r, "  no picture yet", fg="#d6c7a1")
        self.pic_file_lbl.pack(side=tk.LEFT)
        r = tk.Frame(box, bg=bg); r.pack(fill=tk.X, pady=4)
        lab(r, "Effect").pack(side=tk.LEFT)
        self.pic_effect = tk.StringVar(value="static")
        self._dropdown(r, self.pic_effect, list(TI.EFFECTS), lambda _v: self.on_pic_try(), width=10).pack(side=tk.LEFT, padx=4)
        lab(r, "Background").pack(side=tk.LEFT, padx=(8, 0))
        self.pic_bg = tk.StringVar(value="none")
        self._dropdown(r, self.pic_bg, list(TI.BACKGROUNDS), lambda _v: self.on_pic_try(), width=10).pack(side=tk.LEFT, padx=4)
        self.pic_keep_bg = tk.BooleanVar(value=False)
        tk.Checkbutton(r, text="keep the picture's background", variable=self.pic_keep_bg, command=self.on_pic_try,
                       font=("Segoe UI", 9), fg="#fde68a", bg=bg, selectcolor="#1c1408", activebackground=bg).pack(side=tk.LEFT, padx=8)
        self.pic_effect_lbl = lab(box, "", fg="#d6c7a1", wraplength=560, justify=tk.LEFT, font=("Segoe UI", 8))
        self.pic_effect_lbl.pack(anchor=tk.W)
        r = tk.Frame(box, bg=bg); r.pack(fill=tk.X, pady=(6, 2))
        lab(r, "Name").pack(side=tk.LEFT)
        self.pic_name = tk.Entry(r, width=24, bg="#0f0a03", fg=amber, insertbackground="white", bd=1)
        self.pic_name.pack(side=tk.LEFT, padx=6)
        r = tk.Frame(box, bg=bg); r.pack(fill=tk.X, pady=(6, 0))
        for text, cmd, col in (("✨ Try it", self.on_pic_try, "#b45309"), ("⚡ Play on cube", self.on_pic_play, "#10b981"),
                               ("💾 Save to Custom Presets", self.on_pic_save, "#a855f7")):
            tk.Button(r, text=text, bg=col, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=4,
                      cursor="hand2", command=cmd).pack(side=tk.LEFT, padx=(0, 6))
        self.pic_status = lab(box, "", wraplength=560, justify=tk.LEFT)
        self.pic_status.pack(anchor=tk.W, pady=(6, 0))
        self.pic_sprites = None
        self.pic_anim = None

    def on_pic_open(self):
        import tittle_image as TI
        from PIL import Image
        path = filedialog.askopenfilename(title="Picture or animated GIF", filetypes=[
            ("Pictures", "*.gif *.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        if not path:
            return
        try:
            img = Image.open(path)
            n = getattr(img, "n_frames", 1)
            durs = []
            for i in range(min(n, 24)):
                img.seek(i)
                durs.append(int(img.info.get("duration", 100) or 100))
            img.seek(0)
            self.pic_path, self.pic_img_frames, self.pic_gif_ms = path, n, (sum(durs) / len(durs) if durs else 100)
        except Exception as e:                                # noqa: BLE001
            messagebox.showerror("Picture", f"Can't open {os.path.basename(path)}:\n{e}")
            return
        name = os.path.splitext(os.path.basename(path))[0].replace("_", " ").replace("-", " ").strip().title()[:30]
        self.pic_name.delete(0, tk.END)
        self.pic_name.insert(0, name or "My picture")
        what = f"animated GIF, {n} frames" + (" (the first 24 are used)" if n > 24 else "") if n > 1 else "picture"
        self.pic_file_lbl.configure(text=f"  {os.path.basename(path)} · {what}")
        self.on_pic_try()

    def _pic_render(self):
        import tittle_image as TI
        from PIL import Image
        if not getattr(self, "pic_path", None):
            self.pic_status.configure(text="Open a picture or a GIF first.", fg="#fbbf24")
            return None
        img = Image.open(self.pic_path)
        sprites = TI.image_to_sprites(img, remove_background=not self.pic_keep_bg.get())
        eff, bgd = self.pic_effect.get(), self.pic_bg.get()
        self.pic_effect_lbl.configure(text=f"{eff}: {TI.EFFECTS.get(eff, '')}" + (f"  ·  background: {TI.BACKGROUNDS.get(bgd, '')}" if bgd != "none" else ""))
        itv = 80
        if len(sprites) > 1:                    # a GIF: keep its own pace (each pose held for its frame time)
            hold = max(1, int(round(self.pic_gif_ms / itv)))
            loops = max(1, min(4, 120 // (hold * len(sprites))))
            n = max(16, min(200, hold * len(sprites) * loops))
        else:
            hold, n = None, 48
        frames = TI.render(sprites, effect=eff, background=bgd, num_frames=n, hold=hold)
        name = self.pic_name.get().strip() or "My picture"
        a = Animation(name, [bytearray(f) for f in frames], itv, self.cur_intensity, OPCODE_PAINT)
        a.description = f"From {os.path.basename(self.pic_path)}, effect {eff}"
        return a

    def on_pic_try(self):
        try:
            a = self._pic_render()
        except Exception as e:                                # noqa: BLE001
            self.pic_status.configure(text=f"⚠ {e}", fg="#f87171")
            return
        if a is None:
            return
        self.pic_anim = a
        self.set_current(a)
        self.pic_status.configure(text=f"'{a.name}': {len(a)} frames. ⚡ Play on cube sends it, 💾 keeps it in "
                                       f"🎨 Custom Presets → 🖼 My pictures.", fg="#fde68a")

    def on_pic_play(self):
        self.on_pic_try()
        a = self.pic_anim
        if a is not None:
            self.client.upload_frames(a.name, a.frames, a.interval_ms, self.cur_intensity, None, OPCODE_PAINT)

    def on_pic_save(self):
        self.on_pic_try()
        a = self.pic_anim
        if a is None:
            return
        name = a.name
        if self._name_taken(name):
            existing = os.path.join(self._pictures_dir(), self._safe_file(name) + ".json")
            if not (os.path.exists(existing) and messagebox.askyesno(
                    "Save picture", f"'{name}' already exists. Replace it?\n\nNo saves it under a new name.")):
                name = self._unique_name(name)
        a.name = name
        os.makedirs(self._pictures_dir(), exist_ok=True)
        save_json_animation(a, os.path.join(self._pictures_dir(), self._safe_file(name) + ".json"))
        self.pic_name.delete(0, tk.END)
        self.pic_name.insert(0, name)
        self._refresh_preset_views()
        self.pic_status.configure(text=f"Saved '{name}' to 🎨 Custom Presets → 🖼 My pictures.", fg="#fde68a")

    @staticmethod
    def _safe_file(name):
        return re.sub(r"[^A-Za-z0-9 _.-]+", "_", name).strip() or "picture"

    def _picture_files(self):
        d = self._pictures_dir()
        if not os.path.isdir(d):
            return []
        return sorted(os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(".json"))

    def on_gen_example(self, name):
        import tittle_formula as F
        for n, d, t in F.EXAMPLES:
            if n == name:
                self.gen_name.delete(0, tk.END); self.gen_name.insert(0, n)
                self.gen_desc.delete(0, tk.END); self.gen_desc.insert(0, d)
                self.gen_text.delete("1.0", tk.END); self.gen_text.insert("1.0", t)
                self.on_gen_try()
                return

    def on_gen_prompt(self):
        import tittle_formula as F
        self.root.clipboard_clear()
        self.root.clipboard_append(F.build_prompt(self.gen_idea.get()))
        self.gen_status.configure(text="Prompt copied. Paste it into any AI chat and send it, then paste the whole "
                                       "answer into the box above and press ✨ Try it.", fg="#93c5fd")

    def _gen_formula(self):
        """Read the box (an AI answer or a bare formula) -> formula dict, or None after showing the problem."""
        import tittle_formula as F
        raw = self.gen_text.get("1.0", tk.END)
        name, desc, text = F.parse_reply(raw)
        if name or desc:                        # it was a whole AI answer: tidy the box to just the formula
            if name:
                self.gen_name.delete(0, tk.END); self.gen_name.insert(0, name[:40])
            if desc:
                self.gen_desc.delete(0, tk.END); self.gen_desc.insert(0, desc[:200])
            self.gen_text.delete("1.0", tk.END); self.gen_text.insert("1.0", text)
        else:
            text = raw.strip()
        f = {"name": self.gen_name.get().strip() or "My formula", "description": self.gen_desc.get().strip(),
             "text": text}
        try:
            F.parse(text)
        except F.FormulaError as e:
            self.gen_status.configure(text=f"⚠ {e}", fg="#f87171")
            return None
        return f

    def on_gen_try(self):
        f = self._gen_formula()
        if not f:
            return
        try:
            a = self._formula_anim(f)
        except Exception as e:                   # noqa: BLE001
            self.gen_status.configure(text=f"⚠ {e}", fg="#f87171")
            return
        self._extend_formula_preview(a)
        self.gen_anim = a
        self.set_current(a)
        last = a.preview_frames[-1]
        lit = sum(1 for i in range(512) if max(last[i * 3:i * 3 + 3]) > 12)
        hint = ("  Everything is dark: try raising v (or r, g, b)." if lit == 0 else
                "  Almost every light is bright: dimmer, sparser shapes usually look better on the cube." if lit > 480 else "")
        self.gen_status.configure(text=f"'{f['name']}' works ({lit} of 512 lights on in this frame).{hint}",
                                  fg="#93c5fd" if not hint else "#fbbf24")

    def on_gen_play(self):
        f = self._gen_formula()
        if not f:
            return
        a = self._formula_anim(f)
        self._extend_formula_preview(a)
        self.gen_anim = a
        self.play_stock(a)
        self.gen_status.configure(text=f"Sending '{f['name']}' to the cube (ID {a.anim_id}).", fg="#93c5fd")

    def on_gen_save(self):
        f = self._gen_formula()
        if not f:
            return
        cfg = read_config(self.client.config_file)
        same = next((x for x in cfg.get("formulas", []) if isinstance(x, dict) and x.get("name") == f["name"]), None)
        if same is not None and same.get("text", "").strip() != f["text"].strip():
            if not messagebox.askyesno("Save formula", f"You already have a formula called '{f['name']}'.\n\n"
                                       "Yes replaces it. No keeps both and saves this one under a new name."):
                f["name"] = self._unique_name(f["name"])
                same = None
        elif same is None and self._name_taken(f["name"]):
            f["name"] = self._unique_name(f["name"])         # every preset name stays unique (r19)
        formulas = [x for x in cfg.get("formulas", []) if isinstance(x, dict) and x.get("name") != f["name"]]
        formulas.append(f)
        self.gen_name.delete(0, tk.END)
        self.gen_name.insert(0, f["name"])
        update_config(self.client.config_file, formulas=formulas)
        self._refresh_preset_views()
        self.gen_status.configure(text=f"Saved '{f['name']}' to 🎨 Custom Presets → 🧮 My formulas.", fg="#93c5fd")

    # --------------------------------------------------------------------------
    # TAB 8: RECOVER THE OFFICIAL ANIMATIONS
    # --------------------------------------------------------------------------
    def _init_originals_tab(self):
        hdr = lambda t: tk.Label(self.tab_orig, text=t, font=("Segoe UI", 11, "bold"), fg="#f8fafc", bg="#0f172a")
        hdr("Recovery tools").pack(anchor=tk.W)
        tk.Label(self.tab_orig, wraplength=980, justify=tk.LEFT, font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a",
                 text="All 138 original presets are now built in: see the ⭐ Stock Presets tab. These tools are still "
                      "here for anything else: animations the cube itself holds (by ID), and the old app's data from a "
                      "phone or Mac.").pack(anchor=tk.W, pady=(2, 10))

        def card(parent, title):
            f = tk.Frame(parent, bg="#1e293b", padx=12, pady=10)
            tk.Label(f, text=title, font=("Segoe UI", 10, "bold"), fg="#38bdf8", bg="#1e293b").pack(anchor=tk.W, pady=(0, 6))
            return f

        def btn(parent, text, cmd, bg="#334155"):
            return tk.Button(parent, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=4,
                             cursor="hand2", command=cmd)

        def entry(parent, var, w=7):
            return tk.Entry(parent, textvariable=var, width=w, font=("Consolas", 10), bg="#0f172a", fg="#38bdf8",
                            insertbackground="white", bd=1)

        lab = lambda parent, t: tk.Label(parent, text=t, font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b")

        cols = tk.Frame(self.tab_orig, bg="#0f172a")
        cols.pack(fill=tk.BOTH, expand=True)
        left = tk.Frame(cols, bg="#0f172a")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = tk.Frame(cols, bg="#0f172a")
        right.grid(row=0, column=1, sticky="nsew")
        cols.columnconfigure(0, weight=1, uniform="orig")
        cols.columnconfigure(1, weight=1, uniform="orig")
        cols.rowconfigure(0, weight=1)

        def listbox(parent, height, fg):
            f = tk.Frame(parent, bg="#020617")
            lb = tk.Listbox(f, height=height, bg="#020617", fg=fg, font=("Consolas", 9), bd=0,
                            selectbackground="#2563eb", activestyle="none", exportselection=False)
            sb = tk.Scrollbar(f, orient=tk.VERTICAL, command=lb.yview)
            lb.configure(yscrollcommand=sb.set)
            sb.pack(side=tk.RIGHT, fill=tk.Y)
            lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            return f, lb

        note = lambda parent, t: tk.Label(parent, wraplength=440, justify=tk.LEFT, font=("Segoe UI", 8), fg="#94a3b8",
                                          bg="#1e293b", text=t)

        # (1) on the cube: three separate tools
        c_now = card(left, "1 · What is the cube playing now?")
        c_now.pack(fill=tk.X)
        r = tk.Frame(c_now, bg="#1e293b"); r.pack(fill=tk.X)
        btn(r, "🔎 Ask the cube", self.on_query_mode, "#2563eb").pack(side=tk.LEFT)
        self.mode_lbl = lab(r, "  (power the cube on with its last mood first)")
        self.mode_lbl.pack(side=tk.LEFT)
        note(c_now, "Fills in the ID and version below, and narrows the scan to the IDs around it.").pack(anchor=tk.W, pady=(4, 0))

        c_play = card(left, "2 · Play a stored ID")
        c_play.pack(fill=tk.X, pady=(8, 0))
        r = tk.Frame(c_play, bg="#1e293b"); r.pack(fill=tk.X)
        self.st_id, self.st_ver, self.st_type = tk.StringVar(value="1"), tk.StringVar(value="1"), tk.IntVar(value=OPCODE_MOOD)
        lab(r, "ID").pack(side=tk.LEFT); entry(r, self.st_id).pack(side=tk.LEFT, padx=4)
        lab(r, "Version").pack(side=tk.LEFT); entry(r, self.st_ver, 4).pack(side=tk.LEFT, padx=4)
        for val, txt in ((OPCODE_MOOD, "Mood"), (0x20, "Emoji")):
            tk.Radiobutton(r, text=txt, variable=self.st_type, value=val, bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a",
                           activebackground="#1e293b", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        btn(r, "▶ Play stored", self.on_play_stored, "#10b981").pack(side=tk.LEFT, padx=6)
        btn(r, "⭐ Save", self.on_save_stored, "#a855f7").pack(side=tk.LEFT)

        c_scan = card(left, "3 · Scan for stored animations")
        c_scan.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        r = tk.Frame(c_scan, bg="#1e293b"); r.pack(fill=tk.X)
        self.sc_from, self.sc_to, self.sc_vers = tk.StringVar(value="1"), tk.StringVar(value="6000"), tk.StringVar(value="1-6")
        lab(r, "IDs").pack(side=tk.LEFT); entry(r, self.sc_from, 5).pack(side=tk.LEFT, padx=2)
        lab(r, "to").pack(side=tk.LEFT); entry(r, self.sc_to, 5).pack(side=tk.LEFT, padx=2)
        lab(r, "versions").pack(side=tk.LEFT); entry(r, self.sc_vers, 5).pack(side=tk.LEFT, padx=2)
        btn(r, "Scan", self.on_scan, "#2563eb").pack(side=tk.LEFT, padx=4)
        btn(r, "Stop", lambda: self.client.stop_flag.set(), "#991b1b").pack(side=tk.LEFT)
        note(c_scan, "Every hit starts playing and is added to ⭐ Saved presets. The full default range takes a while; "
                     "the status bar shows the time left.").pack(anchor=tk.W, pady=(4, 4))
        lab(c_scan, "Found on the cube (double-click or Enter to play):").pack(anchor=tk.W, pady=(0, 2))
        f, self.hits_list = listbox(c_scan, 6, "#4ade80")
        f.pack(fill=tk.BOTH, expand=True)
        self.hits_list.bind("<Double-Button-1>", lambda e: self.on_play_hit())
        self.hits_list.bind("<Return>", lambda e: self.on_play_hit())

        # saved cube presets
        c3 = card(right, "⭐ Saved presets (stored on the cube)")
        c3.pack(fill=tk.BOTH, expand=True)
        note(c3, "One click plays an animation the cube still holds. The animation itself stays inside the cube, "
                 "so a factory reset would erase it; only an old phone's app data holds a full copy.").pack(anchor=tk.W)
        r = tk.Frame(c3, bg="#1e293b"); r.pack(fill=tk.X, pady=4)
        btn(r, "▶ Play", self.on_play_saved, "#10b981").pack(side=tk.LEFT)
        btn(r, "✏️ Rename", self.on_rename_saved).pack(side=tk.LEFT, padx=4)
        btn(r, "🗑 Delete", self.on_delete_saved, "#991b1b").pack(side=tk.LEFT)
        lab(c3, "Double-click or Enter to play:").pack(anchor=tk.W, pady=(2, 2))
        f, self.saved_list = listbox(c3, 8, "#fde68a")
        f.pack(fill=tk.BOTH, expand=True)
        self.saved_list.bind("<Double-Button-1>", lambda e: self.on_play_saved())
        self.saved_list.bind("<Return>", lambda e: self.on_play_saved())
        self._refresh_saved()

        # (2) old phone database
        c2 = card(right, "From the old Tittle app (Mac, iPhone or Android)")
        c2.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        note(c2, "Pick a folder you copied out of the old app yourself (MAC_GUIDE.md / IPHONE_GUIDE.md say where to "
                 "look), or a single tittle.db / .sqlite file. Files are only read on this computer.").pack(anchor=tk.W)
        r = tk.Frame(c2, bg="#1e293b"); r.pack(fill=tk.X, pady=6)
        btn(r, "📂 Open copied folder…", self.on_open_folder, "#2563eb").pack(side=tk.LEFT)
        btn(r, "📂 One database…", self.on_open_db).pack(side=tk.LEFT, padx=(4, 0))
        btn(r, "⚡ Play", self.on_play_db, "#10b981").pack(side=tk.LEFT, padx=4)
        btn(r, "💾 Save all…", self.on_export_db).pack(side=tk.LEFT)
        f, self.db_list = listbox(c2, 5, "#e2e8f0")
        f.pack(fill=tk.BOTH, expand=True)
        self.db_list.bind("<<ListboxSelect>>", lambda e: self.on_select_db())
        self.db_list.bind("<Double-Button-1>", lambda e: self.on_play_db())
        self.db_list.bind("<Return>", lambda e: self.on_play_db())
        self.db_anims = []

    def on_query_mode(self):
        def run():
            info = self.client.query_mode()
            if info:
                self.events.put(("call", lambda: (
                    self.mode_lbl.configure(text=f"  {info['mode_name']} · ID {info['anim_id']} · byte10={info['raw'][10]}"),
                    self.st_id.set(str(info["anim_id"])),
                    self.st_ver.set(str(info["raw"][10] or 1)),
                    self.sc_from.set(str(max(1, info["anim_id"] - 500))),
                    self.sc_to.set(str(info["anim_id"] + 500)),
                    self.sc_vers.set(f"1-{max(6, (info['raw'][10] or 1) + 2)}"),
                    self._fill_mode_ids(info),
                    self.st_type.set(OPCODE_MOOD if info["mode"] == 0x50 else 0x20))))
            else:
                self.events.put(("call", lambda: self.mode_lbl.configure(text="  no mode reply (see the Debug tab)")))
        self._bg(run)

    def _fill_mode_ids(self, info):
        ver = str(info["raw"][10] or 1)
        if info["mode"] == 0x30:
            self.clock_face_var.set(str(info["anim_id"])); self.clock_ver_var.set(ver)
            self.client.log(f"[+] Clock face ID {info['anim_id']} (version {ver}) copied to the 🕒 Clock tab.")
        elif info["mode"] == 0x40:
            self.music_style.set(str(info["anim_id"])); self.music_ver.set(ver)
            self.client.log(f"[+] Visualizer ID {info['anim_id']} (version {ver}) copied to the 🎵 Music tab.")

    def _parse_versions(self, text):
        out = set()
        for part in text.replace(" ", "").split(","):
            if "-" in part:
                a, b = part.split("-", 1)
                out.update(range(int(a), int(b) + 1))
            elif part:
                out.add(int(part))
        return sorted(v for v in out if 0 <= v <= 255) or [1]

    # ---- saved cube presets (kept in the config file) ----
    def _saved_presets(self):
        return list(read_config(self.client.config_file).get("stored_presets", []))

    def _refresh_saved(self):
        self.saved_list.delete(0, tk.END)
        for p in self._saved_presets():
            kind = "Mood" if p.get("opcode") == OPCODE_MOOD else "Emoji"
            self.saved_list.insert(tk.END, f"{p['name'][:28]:<29} {kind} · ID {p['id']} v{p['version']}")

    def on_save_stored(self):
        try:
            aid, ver = int(self.st_id.get()), int(self.st_ver.get())
        except ValueError:
            messagebox.showerror("Bad ID", "ID and version must be numbers.")
            return
        from tkinter import simpledialog
        name = simpledialog.askstring("Save preset", f"Name for stored animation ID {aid} (version {ver}):",
                                      initialvalue=f"Original {aid}", parent=self.root)
        if not name:
            return
        presets = [p for p in self._saved_presets() if not (p["id"] == aid and p["version"] == ver)]
        presets.append({"name": name.strip(), "id": aid, "version": ver, "opcode": int(self.st_type.get())})
        update_config(self.client.config_file, stored_presets=presets)
        self._refresh_saved()
        self.client.log(f"[+] Saved preset '{name}' (ID {aid}, version {ver}).")

    def _selected_saved(self):
        sel = self.saved_list.curselection()
        presets = self._saved_presets()
        return (sel[0], presets) if sel and sel[0] < len(presets) else (None, presets)

    def on_play_saved(self):
        i, presets = self._selected_saved()
        if i is not None:
            self.play_saved(presets[i])

    def _stock_by_id(self, anim_id, version):
        for _g, a in self.stock:
            if a.anim_id == anim_id and a.version == version:
                return a
        return None

    def play_saved(self, p):
        """A saved preset that is also built in is sent in full if the cube has lost it; others play by ID."""
        a = self._stock_by_id(p["id"], p["version"])
        if a is not None:
            self.play_stock(a)
        else:
            self.client.play_stored(p["id"], p["version"], p.get("opcode", OPCODE_MOOD), self.cur_intensity,
                                    name=p["name"])

    def on_rename_saved(self):
        i, presets = self._selected_saved()
        if i is None:
            return
        from tkinter import simpledialog
        name = simpledialog.askstring("Rename preset", "New name:", initialvalue=presets[i]["name"], parent=self.root)
        if name:
            presets[i]["name"] = name.strip()
            update_config(self.client.config_file, stored_presets=presets)
            self._refresh_saved()

    def on_delete_saved(self):
        i, presets = self._selected_saved()
        if i is not None and messagebox.askyesno("Delete preset", f"Forget '{presets[i]['name']}'? "
                                                 "(This only removes the shortcut, not the animation on the cube.)"):
            del presets[i]
            update_config(self.client.config_file, stored_presets=presets)
            self._refresh_saved()

    def on_play_stored(self):
        try:
            self.client.play_stored(int(self.st_id.get()), int(self.st_ver.get()), self.st_type.get(), self.cur_intensity)
        except ValueError:
            messagebox.showerror("Bad ID", "ID and version must be numbers.")

    def on_scan(self):
        try:
            first, last = int(self.sc_from.get()), int(self.sc_to.get())
            versions = self._parse_versions(self.sc_vers.get())
        except ValueError:
            messagebox.showerror("Bad range", "Use numbers, e.g. 1 to 200 and versions 1-3.")
            return
        self.hits_list.delete(0, tk.END)
        opcode = self.st_type.get()
        def hit(i, v):
            def ui():
                self.hits_list.insert(tk.END, f"ID {i:<6} version {v:<3} {'Mood' if opcode == OPCODE_MOOD else 'Emoji'}")
                presets = self._saved_presets()
                if not any(p["id"] == i and p["version"] == v for p in presets):
                    presets.append({"name": f"Found ID {i} v{v}", "id": i, "version": v, "opcode": opcode})
                    update_config(self.client.config_file, stored_presets=presets)
                    self._refresh_saved()
            self.events.put(("call", ui))
        self.client.scan_stored(first, last, versions, opcode, self.cur_intensity, on_hit=hit)

    def on_play_hit(self):
        sel = self.hits_list.curselection()
        if sel:
            parts = self.hits_list.get(sel[0]).split()
            self.st_id.set(parts[1]); self.st_ver.set(parts[3])
            self.on_play_stored()

    def on_open_db(self):
        path = filedialog.askopenfilename(title="Open the Tittle app database or a cloud dump",
                                          filetypes=[("Tittle app database or cloud dump",
                                                      "*.db *.sqlite *.sqlite3 *.store *.json"),
                                                     ("All files", "*.*")])
        if not path:
            return
        try:
            if path.lower().endswith(".json"):
                anims, notes = animations_from_files([(os.path.basename(path), path)])
            else:
                anims, notes = load_app_database(path)
        except Exception as e:
            messagebox.showerror("Could not read database", str(e))
            return
        self._show_db_anims(anims, os.path.basename(path))
        for n in notes:
            self.client.log(f"    {n}")

    def on_open_folder(self):
        """Read every file in a folder the user copied out (e.g. the old Mac/iPhone app's data folder)."""
        folder = filedialog.askdirectory(title="Choose the folder you copied out of the old Tittle app")
        if not folder:
            return
        self.update_status("Reading the copied folder…", "#3b82f6")

        def run():
            files, skipped = [], 0
            for dirpath, _dirs, names in os.walk(folder):
                for nm in names:
                    p = os.path.join(dirpath, nm)
                    try:
                        size = os.path.getsize(p)
                    except OSError:
                        continue
                    if nm.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.heic', '.mp4', '.mov', '.m4a', '.mp3', '.wav', '.car', '.nib', '.storyboardc', '.ttf', '.otf', '.dylib', '.strings', '-shm', '-wal')) or size < 64 or size > 64 * 1024 * 1024:
                        skipped += 1
                        continue
                    files.append((os.path.relpath(p, folder), p))
                    if len(files) >= 20000:
                        break
            anims, notes = animations_from_files(files)
            seen, unique = set(), []
            for a in anims:                     # the same animation is often cached more than once
                key = (a.anim_id, a.version, zlib.crc32(b"".join(bytes(f) for f in a.frames)))
                if key not in seen:
                    seen.add(key)
                    unique.append(a)

            def ui():
                self._show_db_anims(unique, os.path.basename(folder) + " (folder)")
                self.client.log(f"    read {len(files)} file(s), skipped {skipped} (pictures, sounds, tiny or huge files)")
                for n in notes:
                    if not n.endswith("skipped (file is not a database)"):
                        self.client.log(f"    {n}")
                self.update_status(f"{len(unique)} animation(s) found in the copied folder",
                                   "#10b981" if unique else "#f59e0b")
            self.events.put(("call", ui))
        self._bg(run)

    def _show_db_anims(self, anims, source):
        self.db_anims = anims
        self.db_list.delete(0, tk.END)
        for a in anims:
            size = "on-cube program" if a.raw_binary else f"{len(a)}f"
            self.db_list.insert(tk.END, f"{a.name[:34]:<35} ID {a.anim_id} v{a.version} · {size}")
        self.client.log(f"[+] {len(anims)} animation(s) recovered from {source}")
        if any(a.raw_binary for a in anims):
            self.client.log("    'on-cube program' presets run as a small program on the cube; the preview simulates "
                            "the ones that are built in. Press Play to send them.")

    def _selected_db(self):
        sel = self.db_list.curselection()
        return self.db_anims[sel[0]] if sel else None

    def on_select_db(self):
        a = self._selected_db()
        if a:
            self.set_current(a)

    def on_play_db(self):
        a = self._selected_db()
        if a:
            self.set_current(a)
            self.client.upload_frames(a.name, a.frames, a.interval_ms, self.cur_intensity, a.anim_id, a.opcode,
                                      a.version, a.raw_interval, a.raw_binary)

    def on_export_db(self):
        if not self.db_anims:
            return
        folder = filedialog.askdirectory(title="Folder for the recovered animations")
        if not folder:
            return
        for a in self.db_anims:
            safe = re.sub(r"[^\w\- ]", "", a.name).strip().replace(" ", "_") or f"anim_{a.anim_id}"
            save_json_animation(a, os.path.join(folder, f"{safe}_{a.anim_id}.json"))
        self.client.log(f"[+] Exported {len(self.db_anims)} recovered animations to {folder}")

    # --------------------------------------------------------------------------
    # TAB 8: SCHEDULE - timers stored and run by the cube (OpCode 0x80), like the official app's timer list
    # --------------------------------------------------------------------------
    DAY_NAMES = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")     # bit 0 = Sunday, as in the app
    TIMER_ACTIONS = {"off": "Turn off", "lamp": "Lamp colour", "mood": "Play a preset", "clock": "Show the clock"}

    def _timers(self):
        cfg = read_config(self.client.config_file)
        timers = cfg.get("timers")
        if timers is None:                          # r15 and older: one night-off and one morning-on timer
            timers, sc = [], cfg.get("schedule", {})
            if sc.get("off"):
                timers.append({"id": 1001, "enabled": bool(sc.get("night_enabled", True)), "action": "off",
                               "start": list(sc["off"]), "end": list(sc["off"]), "days": EVERY_DAY})
            if sc.get("morning_enabled"):
                t = {"id": 1002, "enabled": True, "action": "lamp", "start": list(sc.get("on", (7, 0))),
                     "end": list(sc.get("off", (23, 0))), "days": EVERY_DAY, "rgb": sc.get("rgb") or [255, 160, 60],
                     "intensity": sc.get("intensity", 128), "follow": True}
                stock = self._stock_by_id(sc.get("anim_id"), 1) if sc.get("kind") == "anim" else None
                if stock is None and sc.get("kind") == "anim":
                    stock = next((a for _g, a in self.stock if a.anim_id == sc.get("anim_id")), None)
                if stock is not None:
                    t.update(action="mood", preset={"anim_id": stock.anim_id, "version": stock.version,
                                                    "name": stock.name})
                timers.append(t)
        return [dict(t) for t in timers if isinstance(t, dict)]

    def _save_timers(self, timers):
        update_config(self.client.config_file, timers=timers)
        if hasattr(self, "timer_list"):
            self._refresh_timer_list()

    def _days_text(self, days):
        days = days or EVERY_DAY
        if days & 0x7F == 0x7F:
            return "Every day"
        if days & 0x7F == 0b0111110:
            return "Mon-Fri"
        if days & 0x7F == 0b1000001:
            return "Weekends"
        return " ".join(n for i, n in enumerate(self.DAY_NAMES) if days & (1 << i))

    def _use_12h(self):
        v = getattr(self, "sched_12h", None)
        return bool(v.get()) if v is not None else bool(read_config(self.client.config_file).get("schedule_12h", True))

    def _fmt_hm(self, h, m):
        """A time as the Schedule tab shows it: 11:00 PM, or 23:00 in 24-hour mode."""
        if self._use_12h():
            return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
        return f"{h:02d}:{m:02d}"

    def _timer_text(self, t):
        hm = lambda v: self._fmt_hm(int(v[0]), int(v[1]))
        act = t.get("action")
        if act == "off":
            what = f"off at {hm(t['start'])}"
        else:
            span = f"{hm(t['start'])}-{hm(t['end'])}"
            if act == "lamp":
                what = f"{span} lamp #{''.join(f'{c:02x}' for c in t.get('rgb', [255, 255, 255]))}"
            elif act == "mood":
                what = f"{span} '{t.get('preset', {}).get('name', '?')}'"
            else:
                c = t.get("clock", {})
                face = self._cm_by_id("clock", int(c.get("id", 1)), int(c.get("version", 1)))
                what = f"{span} clock '{face.name}'" if face else f"{span} clock face {c.get('id', 1)}"
            what += f" at {round(t.get('intensity', 128) / 2.55)}%" + (" (follows ☀)" if t.get("follow") else "")
        return f"{'✅' if t.get('enabled') else '⏸'}  {self._days_text(t.get('days')):<14} {what}"

    def _on_sched_fmt(self):
        update_config(self.client.config_file, schedule_12h=bool(self.sched_12h.get()))
        self.quick_night_btn.configure(text=f"🌙 Quick: off every night at {self._fmt_hm(23, 0)}")
        self._refresh_timer_list()

    def _timer_packet(self, t, enabled=None):
        """(packet, label, frames, raw_binary) for one timer, like the official app builds them."""
        en = t.get("enabled", True) if enabled is None else enabled
        days = t.get("days") or EVERY_DAY
        start, end = tuple(t.get("start", (7, 0))), tuple(t.get("end", (23, 0)))
        label = self._timer_text(dict(t, enabled=en))[3:].strip()
        tid, act = int(t["id"]), t.get("action")
        if act == "off":
            return TittleClient.build_switch_off_timer(tid, start[0], start[1], days, en), label, None, None
        inten = clamp(t.get("intensity", 128))
        if act == "lamp":
            return (TittleClient.build_lamp_timer(tid, start, end, tuple(t.get("rgb", (255, 255, 255))), inten, days, en),
                    label, None, None)
        if act == "clock":
            c = t.get("clock", {})
            pkt = TittleClient.build_animation_timer(tid, start, end, 1, 0, int(c.get("id", 1)), int(c.get("version", 1)),
                                                     inten, days, en, action=4)
            face = self._cm_by_id("clock", int(c.get("id", 1)), int(c.get("version", 1)))
            if face is not None and en:
                return pkt, label, (None if face.raw_binary else face.frames), face.raw_binary
            return pkt, label, None, None
        p = t.get("preset", {})
        a = self._stock_by_id(p.get("anim_id"), p.get("version", 1))
        if a is not None:
            interval = a.raw_interval if a.raw_interval is not None else TittleClient.interval_byte(a.opcode, a.interval_ms)
            pkt = TittleClient.build_animation_timer(tid, start, end, len(a), interval, a.anim_id, a.version,
                                                     inten, days, en, action=2)
            return pkt, label, (a.frames if en and not a.raw_binary else None), (a.raw_binary if en else None)
        # a saved ID the cube holds (found by a scan): nothing to send but the timer itself
        pkt = TittleClient.build_animation_timer(tid, start, end, 1, 0xF4, int(p.get("anim_id", 1)),
                                                 int(p.get("version", 1)), inten, days, en, action=2)
        return pkt, label, None, None

    def _init_schedule_tab(self):
        tk.Label(self.tab_sched, text="Schedule (timers stored and run by the cube)", font=("Segoe UI", 11, "bold"),
                 fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W)
        tk.Label(self.tab_sched, wraplength=980, justify=tk.LEFT, font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a",
                 text="Like the official app: each timer is saved inside the cube and runs on the cube's own clock, "
                      "even with this computer off. Every save also sets the cube's clock from this computer. "
                      "The cube can't report its timers, so this list shows what the app last saved.").pack(
            anchor=tk.W, pady=(2, 10))
        box = tk.Frame(self.tab_sched, bg="#1e293b", padx=12, pady=10)
        box.pack(fill=tk.BOTH, expand=True)
        f = tk.Frame(box, bg="#020617")
        f.pack(fill=tk.BOTH, expand=True)
        self.timer_list = tk.Listbox(f, bg="#020617", fg="#e2e8f0", font=("Consolas", 10), bd=0, height=10,
                                     selectbackground="#2563eb", activestyle="none", exportselection=False)
        sb = tk.Scrollbar(f, orient=tk.VERTICAL, command=self.timer_list.yview)
        self.timer_list.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.timer_list.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.timer_list.bind("<Double-Button-1>", lambda e: self.on_edit_timer())

        def btn(parent, text, cmd, bg="#334155"):
            return tk.Button(parent, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=4,
                             cursor="hand2", command=cmd)
        row = tk.Frame(box, bg="#1e293b")
        row.pack(fill=tk.X, pady=(8, 0))
        btn(row, "➕ Add timer…", self.on_add_timer, "#2563eb").pack(side=tk.LEFT)
        btn(row, "✏️ Edit…", self.on_edit_timer).pack(side=tk.LEFT, padx=4)
        btn(row, "⏯ On / off", self.on_toggle_timer).pack(side=tk.LEFT)
        btn(row, "🗑 Delete", self.on_delete_timer, "#991b1b").pack(side=tk.LEFT, padx=4)
        self.sched_12h = tk.BooleanVar(value=bool(read_config(self.client.config_file).get("schedule_12h", True)))
        self.quick_night_btn = btn(row, f"🌙 Quick: off every night at {self._fmt_hm(23, 0)}", self.on_quick_night)
        self.quick_night_btn.pack(side=tk.LEFT, padx=(16, 0))
        btn(row, "⏫ Send all to the cube", self.on_send_all_timers, "#10b981").pack(side=tk.RIGHT)
        bottom = tk.Frame(box, bg="#1e293b")
        bottom.pack(fill=tk.X, pady=(6, 0))
        tk.Label(bottom, text="Each change is sent straight away. 'Send all' re-sends every timer (for a reset or new cube).",
                 font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT)
        tk.Checkbutton(bottom, text="12-hour times (AM/PM)", variable=self.sched_12h, command=self._on_sched_fmt,
                       bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b",
                       font=("Segoe UI", 9)).pack(side=tk.RIGHT)
        self._refresh_timer_list()

    def _refresh_timer_list(self):
        self.timer_list.delete(0, tk.END)
        for t in self._timers():
            self.timer_list.insert(tk.END, self._timer_text(t))

    def _selected_timer(self):
        sel = self.timer_list.curselection()
        timers = self._timers()
        return (sel[0], timers) if sel and sel[0] < len(timers) else (None, timers)

    def on_add_timer(self):
        self._timer_dialog(None)

    def on_edit_timer(self):
        i, timers = self._selected_timer()
        if i is not None:
            self._timer_dialog(timers[i])

    def on_toggle_timer(self):
        i, timers = self._selected_timer()
        if i is None:
            return
        timers[i]["enabled"] = not timers[i].get("enabled", True)
        self._save_timers(timers)
        self.client.send_timers([self._timer_packet(timers[i])])

    def on_delete_timer(self):
        i, timers = self._selected_timer()
        if i is None:
            return
        t = timers.pop(i)
        self._save_timers(timers)
        self.client.send_timers([self._timer_packet(t, enabled=False)])     # the cube forgets it when it is disabled

    def on_quick_night(self):
        timers = self._timers()
        t = next((x for x in timers if x.get("action") == "off"), None)
        if t is None:
            t = {"id": self._new_timer_id(timers), "action": "off"}
            timers.append(t)
        t.update(enabled=True, start=[23, 0], end=[23, 0], days=EVERY_DAY)
        self._save_timers(timers)
        self.client.send_timers([self._timer_packet(t)])

    def on_send_all_timers(self):
        timers = self._timers()
        if timers:
            self.client.send_timers([self._timer_packet(t) for t in timers])

    @staticmethod
    def _new_timer_id(timers):
        return max([1000] + [int(t.get("id", 0)) for t in timers]) + 1

    def _timer_dialog(self, timer):
        """Add or edit one timer: what it does, when, and on which days."""
        new = timer is None
        t = dict(timer or {"action": "mood", "enabled": True, "start": [18, 0], "end": [23, 0], "days": EVERY_DAY,
                           "rgb": [self.cur_r or 255, self.cur_g or 160, self.cur_b or 60],
                           "intensity": self.cur_intensity, "follow": True})
        win = tk.Toplevel(self.root)
        win.title("Add timer" if new else "Edit timer")
        win.configure(bg="#1e293b", padx=16, pady=14)
        win.transient(self.root)
        win.geometry(f"+{self.root.winfo_rootx() + 120}+{self.root.winfo_rooty() + 140}")
        win.after(50, lambda: win.winfo_exists() and win.grab_set())
        lab = lambda p, txt: tk.Label(p, text=txt, font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b")

        r = tk.Frame(win, bg="#1e293b"); r.pack(anchor=tk.W)
        lab(r, "What:").pack(side=tk.LEFT)
        act = tk.StringVar(value=t.get("action", "mood"))
        for k, txt in self.TIMER_ACTIONS.items():
            tk.Radiobutton(r, text=txt, variable=act, value=k, bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a",
                           activebackground="#1e293b", font=("Segoe UI", 9),
                           command=lambda: show_parts()).pack(side=tk.LEFT)

        twelve = self._use_12h()

        def time_row(parent, text, hm):
            """Hour + minute spinners, plus an AM/PM menu in 12-hour mode. Returns (row, get) where get() -> (h, m) 0-23."""
            row = tk.Frame(parent, bg="#1e293b")
            lab(row, text).pack(side=tk.LEFT)
            h24 = int(hm[0]) % 24
            hv = tk.StringVar(value=f"{(h24 % 12) or 12}" if twelve else f"{h24:02d}")
            mv = tk.StringVar(value=f"{int(hm[1]):02d}")
            spin = dict(width=3, wrap=True, font=("Consolas", 11), bg="#0f172a", fg="#38bdf8", buttonbackground="#334155")
            if twelve:
                tk.Spinbox(row, from_=1, to=12, textvariable=hv, **spin).pack(side=tk.LEFT)
            else:
                tk.Spinbox(row, from_=0, to=23, textvariable=hv, format="%02.0f", **spin).pack(side=tk.LEFT)
            lab(row, ":").pack(side=tk.LEFT)
            tk.Spinbox(row, from_=0, to=59, textvariable=mv, format="%02.0f", **spin).pack(side=tk.LEFT)
            ap = tk.StringVar(value="AM" if h24 < 12 else "PM")
            if twelve:
                self._dropdown(row, ap, ["AM", "PM"], width=4).pack(side=tk.LEFT, padx=(6, 0))

            def get():
                h, m = int(hv.get()), max(0, min(59, int(mv.get())))
                if twelve:
                    h = max(1, min(12, h)) % 12 + (12 if ap.get() == "PM" else 0)
                return [max(0, min(23, h)), m]
            return row, get
        start_row, get_start = time_row(win, "Start at ", t.get("start", [18, 0]))
        start_row.pack(anchor=tk.W, pady=(8, 0))
        end_row, get_end = time_row(win, "Until      ", t.get("end", [23, 0]))
        end_row.pack(anchor=tk.W, pady=(4, 0))

        days_row = tk.Frame(win, bg="#1e293b"); days_row.pack(anchor=tk.W, pady=(8, 0))
        lab(days_row, "Days:").pack(side=tk.LEFT)
        day_vars = []
        d0 = t.get("days") or EVERY_DAY
        for i, n in enumerate(self.DAY_NAMES):
            v = tk.BooleanVar(value=bool(d0 & (1 << i)))
            day_vars.append(v)
            tk.Checkbutton(days_row, text=n, variable=v, bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a",
                           activebackground="#1e293b", font=("Segoe UI", 9)).pack(side=tk.LEFT)

        # lamp colour
        lamp_row = tk.Frame(win, bg="#1e293b")
        rgb = list(t.get("rgb", [255, 160, 60]))
        sw = tk.Label(lamp_row, text="      ", bg="#%02x%02x%02x" % tuple(rgb))

        def pick():
            c = colorchooser.askcolor(color="#%02x%02x%02x" % tuple(rgb), parent=win)
            if c and c[0]:
                rgb[:] = [int(v) for v in c[0]]
                sw.configure(bg="#%02x%02x%02x" % tuple(rgb))
        lab(lamp_row, "Colour:").pack(side=tk.LEFT)
        sw.pack(side=tk.LEFT, padx=6)
        tk.Button(lamp_row, text="Pick…", command=pick, bg="#334155", fg="white", bd=0, padx=8).pack(side=tk.LEFT)

        # preset
        mood_row = tk.Frame(win, bg="#1e293b")
        choices = [(f"{g} · {a.name}", {"anim_id": a.anim_id, "version": a.version, "name": a.name})
                   for g, a in self.stock if a.raw_binary or len(a) <= 200]
        for p in self._saved_presets():
            if self._stock_by_id(p["id"], p["version"]) is None:
                choices.append((f"Saved · {p['name']}", {"anim_id": p["id"], "version": p["version"], "name": p["name"]}))
        names = [c[0] for c in choices]
        cur = t.get("preset", {})
        cur_name = next((n for n, c in choices if c["anim_id"] == cur.get("anim_id")
                         and c["version"] == cur.get("version")), names[0] if names else "")
        pv = tk.StringVar(value=cur_name)
        lab(mood_row, "Preset:").pack(side=tk.LEFT)
        cb = ttk.Combobox(mood_row, textvariable=pv, values=names, width=40, state="readonly", style="Drop.TCombobox")
        cb.pack(side=tk.LEFT, padx=6)

        # clock face
        clock_row = tk.Frame(win, bg="#1e293b")
        cf = t.get("clock", {})
        cid = tk.StringVar(value=str(cf.get("id", getattr(self, "clock_face_var", tk.StringVar(value="1")).get())))
        cver = tk.StringVar(value=str(cf.get("version", 1)))
        lab(clock_row, "Clock face ID").pack(side=tk.LEFT)
        tk.Entry(clock_row, textvariable=cid, width=7).pack(side=tk.LEFT, padx=4)
        lab(clock_row, "version").pack(side=tk.LEFT)
        tk.Entry(clock_row, textvariable=cver, width=4).pack(side=tk.LEFT, padx=4)
        faces = {f"{a.name} (ID {a.anim_id} v{a.version})": a for a in self.cm_library.get("clock", [])}
        if faces:
            fv = tk.StringVar(value=next((n for n, a in faces.items() if str(a.anim_id) == cid.get()
                                          and str(a.version) == cver.get()), "Choose a face…"))

            def pick_face(name):
                a = faces.get(name)
                if a:
                    cid.set(str(a.anim_id)); cver.set(str(a.version))
            self._dropdown(clock_row, fv, list(faces), pick_face, width=30).pack(side=tk.LEFT, padx=6)
        else:
            lab(clock_row, "(a face the cube already holds)").pack(side=tk.LEFT)

        bright_row = tk.Frame(win, bg="#1e293b")
        lab(bright_row, "Brightness").pack(side=tk.LEFT)
        bv = tk.IntVar(value=t.get("intensity", self.cur_intensity))
        tk.Scale(bright_row, from_=10, to=255, orient=tk.HORIZONTAL, variable=bv, length=200, showvalue=False,
                 bg="#1e293b", highlightthickness=0, troughcolor="#0f172a").pack(side=tk.LEFT, padx=6)
        follow = tk.BooleanVar(value=bool(t.get("follow", True)))
        tk.Checkbutton(bright_row, text="follow the ☀ slider", variable=follow, bg="#1e293b", fg="#e2e8f0",
                       selectcolor="#0f172a", activebackground="#1e293b", font=("Segoe UI", 9)).pack(side=tk.LEFT)

        parts = {"lamp": [lamp_row], "mood": [mood_row], "clock": [clock_row]}

        def show_parts():
            for w in (lamp_row, mood_row, clock_row, bright_row, end_row):
                w.pack_forget()
            a = act.get()
            start_row.children[list(start_row.children)[0]].configure(text="At       " if a == "off" else "Start at ")
            if a != "off":
                end_row.pack(anchor=tk.W, pady=(4, 0), after=start_row)
                for w in parts.get(a, []):
                    w.pack(anchor=tk.W, pady=(8, 0), before=buttons)
                bright_row.pack(anchor=tk.W, pady=(8, 0), before=buttons)

        def save():
            try:
                st, en = get_start(), get_end()
            except ValueError:
                messagebox.showerror("Time", "Please enter the times as numbers.", parent=win)
                return
            days = sum(1 << i for i, v in enumerate(day_vars) if v.get())
            if not days:
                messagebox.showerror("Days", "Tick at least one day.", parent=win)
                return
            t.update(action=act.get(), start=st, end=en if act.get() != "off" else st, days=days, rgb=rgb,
                     intensity=int(bv.get()), follow=bool(follow.get()), enabled=True)
            if act.get() == "mood":
                c = dict(choices).get(pv.get())
                if not c:
                    messagebox.showerror("Preset", "Choose a preset.", parent=win)
                    return
                t["preset"] = c
            if act.get() == "clock":
                try:
                    t["clock"] = {"id": int(cid.get()), "version": int(cver.get())}
                except ValueError:
                    messagebox.showerror("Clock", "The clock face ID and version are numbers.", parent=win)
                    return
            timers = self._timers()
            if new:
                t["id"] = self._new_timer_id(timers)
                timers.append(t)
            else:
                timers = [t if x.get("id") == t.get("id") else x for x in timers]
            self._save_timers(timers)
            self.client.send_timers([self._timer_packet(t)])
            win.destroy()

        buttons = tk.Frame(win, bg="#1e293b")
        buttons.pack(anchor=tk.E, pady=(14, 0))
        tk.Button(buttons, text="Save to the cube", command=save, bg="#10b981", fg="white", bd=0, padx=12, pady=4,
                  font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        tk.Button(buttons, text="Cancel", command=win.destroy, bg="#334155", fg="white", bd=0, padx=12, pady=4,
                  font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=6)
        show_parts()

    # --------------------------------------------------------------------------
    # TAB 9: RAW PACKET DEBUG LOG
    # --------------------------------------------------------------------------
    def _init_debug_tab(self):
        top = tk.Frame(self.tab_debug, bg="#0f172a")
        top.pack(fill=tk.X, pady=(0, 6))

        tk.Label(top, text="Real-Time TCP / UDP Socket Packet Inspector", font=("Segoe UI", 10, "bold"), fg="#f8fafc", bg="#0f172a").pack(side=tk.LEFT)
        btn_clear = tk.Button(top, text="Clear Log", bg="#334155", fg="white", font=("Segoe UI", 8), bd=0, padx=8, pady=2,
                              command=lambda: self.log_text.delete("1.0", tk.END))
        btn_clear.pack(side=tk.RIGHT)
        for label, cmd in (("💾 Save log…", self.save_log), ("📋 Copy log", self.copy_log),
                           ("🧪 Wake test", lambda: self._bg(self.client.wake_cube, True))):
            tk.Button(top, text=label, bg="#2563eb", fg="white", font=("Segoe UI", 8, "bold"), bd=0, padx=8, pady=2,
                      command=cmd).pack(side=tk.RIGHT, padx=(0, 6))

        fmt_row = tk.Frame(self.tab_debug, bg="#0f172a")
        fmt_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(fmt_row, text="Upload format:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#0f172a").pack(side=tk.LEFT)
        self.fmt_var = tk.StringVar(value=self.client.upload_format)
        for val, txt in (("chunks", "Raw chunks 0x21-0x23 (default, works on the real cube)"),
                         ("compressed", "Compressed 0x25 (official app, fw 2.5+)"), ("auto", "Auto (ask firmware)")):
            tk.Radiobutton(fmt_row, text=txt, variable=self.fmt_var, value=val, bg="#0f172a", fg="#e2e8f0",
                           selectcolor="#0f172a", activebackground="#0f172a", font=("Segoe UI", 9),
                           command=self._set_format).pack(side=tk.LEFT, padx=4)

        tk.Label(self.tab_debug, text="Cube orientation (test pattern, flips and turns) is in the ⚙️ Settings tab.",
                 font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a").pack(anchor=tk.W, pady=(0, 6))

        for label, fn in (("Mode?", self.client.query_mode), ("Status", self.client.query_status)):
            tk.Button(top, text=label, bg="#334155", fg="white", font=("Segoe UI", 8), bd=0, padx=8, pady=2,
                      command=lambda fn=fn: self._bg(fn)).pack(side=tk.RIGHT, padx=(0, 6))

        # Raw packet sender
        raw = tk.Frame(self.tab_debug, bg="#0f172a")
        raw.pack(fill=tk.X, side=tk.BOTTOM, pady=(6, 0))
        tk.Label(raw, text="Send raw hex:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#0f172a").pack(side=tk.LEFT)
        self.raw_entry = tk.Entry(raw, font=("Consolas", 10), bg="#020617", fg="#38bdf8", insertbackground="white", bd=1)
        self.raw_entry.insert(0, "60 01 00")
        self.raw_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        self.raw_entry.bind("<Return>", lambda e: self.on_send_raw())
        self.raw_crlf = tk.BooleanVar(value=True)
        tk.Checkbutton(raw, text="Append 0D 0A", variable=self.raw_crlf, bg="#0f172a", fg="#e2e8f0",
                       selectcolor="#0f172a", activebackground="#0f172a", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Button(raw, text="Send", bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=2,
                  command=self.on_send_raw).pack(side=tk.LEFT, padx=(6, 0))

        self.log_text = tk.Text(self.tab_debug, bg="#020617", fg="#38bdf8", insertbackground="white", font=("Consolas", 9),
                                wrap=tk.NONE, bd=1, relief=tk.SOLID)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        for tag, color in (("rx", "#4ade80"), ("err", "#f87171"), ("ok", "#a3e635")):
            self.log_text.tag_configure(tag, foreground=color)

    def on_rename_cube(self):
        name = self.cube_name.get().strip()
        raw = name.encode("utf-8")
        if not name or len(raw) > 30:
            messagebox.showinfo("Rename", "Type a name of 1 to 30 letters.")
            return
        update_config(self.client.config_file, cube_name=name)
        self._bg(lambda: self.client.send_packet(bytes([0x70, 0x02]) + raw + b"\x00\r\n"))
        self.client.log(f"[*] Renaming the cube to '{name}'")

    def _init_settings_tab(self):
        nm = tk.Frame(self.tab_settings, bg="#0f172a")
        nm.pack(side=tk.BOTTOM, fill=tk.X, pady=(10, 0))
        tk.Label(nm, text="Cube name:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#0f172a").pack(side=tk.LEFT)
        self.cube_name = tk.StringVar(value=read_config(self.client.config_file).get("cube_name", ""))
        tk.Entry(nm, textvariable=self.cube_name, width=20, bg="#020617", fg="#38bdf8", insertbackground="white",
                 bd=1).pack(side=tk.LEFT, padx=6)
        tk.Button(nm, text="Rename the cube", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10,
                  pady=3, cursor="hand2", command=self.on_rename_cube).pack(side=tk.LEFT)
        tk.Label(nm, text="  The name other apps see when they find the cube (official app: 70 02).",
                 font=("Segoe UI", 8), fg="#94a3b8", bg="#0f172a").pack(side=tk.LEFT)
        tk.Label(self.tab_settings, text="Cube orientation", font=("Segoe UI", 11, "bold"), fg="#f8fafc",
                 bg="#0f172a").pack(anchor=tk.W)
        tk.Label(self.tab_settings, wraplength=950, justify=tk.LEFT, font=("Segoe UI", 9), fg="#cbd5e1", bg="#0f172a",
                 text="If animations look tipped over, upside down, turned or mirrored on your cube, fix it here once. "
                      "Every change shows the test pattern on the cube right away, and the choice is remembered. "
                      "Correct result: a blue floor, a green wall facing you, a red edge on the left, and a white dot "
                      "in the top-right corner of the green wall.").pack(anchor=tk.W, pady=(4, 10))
        card = tk.Frame(self.tab_settings, bg="#1e293b", padx=15, pady=12)
        card.pack(fill=tk.X)
        opts = dict(bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b", font=("Segoe UI", 9))
        self.tilt_var = tk.IntVar(value=int(ORIENTATION.get("tilt", 0)))
        self.turn_var = tk.IntVar(value=int(ORIENTATION.get("turn", 0)))
        self.flip_var = tk.BooleanVar(value=ORIENTATION["flip_v"])
        self.mirror_var = tk.BooleanVar(value=ORIENTATION["mirror_x"])
        self.legacy_var = tk.BooleanVar(value=ORIENTATION["layout"] == "legacy")
        for label, var, hint in (("Tilt forward", self.tilt_var, "use this if the floor shows up on the front or back"),
                                 ("Turn", self.turn_var, "use this if the green wall is on the left, right or back")):
            r = tk.Frame(card, bg="#1e293b"); r.pack(anchor=tk.W, pady=2)
            tk.Label(r, text=f"{label}:", width=12, anchor="w", font=("Segoe UI", 9, "bold"), fg="#cbd5e1",
                     bg="#1e293b").pack(side=tk.LEFT)
            for deg in (0, 90, 180, 270):
                tk.Radiobutton(r, text=f"{deg}°", value=deg, variable=var, command=self._set_orientation,
                               **opts).pack(side=tk.LEFT, padx=4)
            tk.Label(r, text=f"  ({hint})", font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(side=tk.LEFT)
        r = tk.Frame(card, bg="#1e293b"); r.pack(anchor=tk.W, pady=(6, 2))
        for text, var in (("Upside down", self.flip_var), ("Mirror left/right", self.mirror_var),
                          ("Old layout (versions r5 and earlier)", self.legacy_var)):
            tk.Checkbutton(r, text=text, variable=var, command=self._set_orientation, **opts).pack(side=tk.LEFT, padx=(0, 12))
        r = tk.Frame(card, bg="#1e293b"); r.pack(anchor=tk.W, pady=(10, 0))
        tk.Button(r, text="🧭 Show test pattern", bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, command=self.on_orientation_test).pack(side=tk.LEFT)
        tk.Button(r, text="↺ Reset to default", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, command=self._reset_orientation).pack(side=tk.LEFT, padx=8)
        self.orient_lbl = tk.Label(r, text="", font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b")
        self.orient_lbl.pack(side=tk.LEFT, padx=8)
        self._describe_orientation()
        self._init_startup_card(self.tab_settings)
        self._init_wifi_setup(self.tab_settings)

    def _init_startup_card(self, parent):
        where = {"win32": "system tray", "darwin": "menu bar"}.get(sys.platform, "tray")
        card = tk.Frame(parent, bg="#1e293b", padx=15, pady=8)
        card.pack(fill=tk.X, pady=(10, 0))
        opts = dict(bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b", font=("Segoe UI", 9))
        cfg = read_config(self.client.config_file)
        self.startup_var = tk.BooleanVar(value=startup_enabled())
        self.startup_hidden = tk.BooleanVar(value=bool(cfg.get("startup_hidden", True)))
        r = tk.Frame(card, bg="#1e293b"); r.pack(anchor=tk.W)
        tk.Checkbutton(r, text="🚀 Run at startup (start Tittle Light when I log in)", variable=self.startup_var,
                       command=self._on_startup, **opts).pack(side=tk.LEFT)
        tk.Checkbutton(r, text=f"start hidden in the {where}", variable=self.startup_hidden,
                       command=self._on_startup, **opts).pack(side=tk.LEFT, padx=12)
        self.startup_lbl = tk.Label(card, text="Handy with 🔀 Shuffle or the schedule: the app is there without you "
                                               "opening it.", font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b")
        self.startup_lbl.pack(anchor=tk.W)

    def _on_startup(self):
        update_config(self.client.config_file, startup_hidden=bool(self.startup_hidden.get()))
        err = set_startup(bool(self.startup_var.get()), hidden=bool(self.startup_hidden.get()))
        if err:
            self.startup_var.set(startup_enabled())
            self.startup_lbl.configure(text=f"Couldn't change it: {err}", fg="#f87171")
        else:
            self.startup_lbl.configure(text="Starts when you log in." if self.startup_var.get()
                                       else "Won't start by itself.", fg="#94a3b8")

    def _init_wifi_setup(self, parent):
        tk.Label(parent, text="Connect a reset cube to Wi-Fi", font=("Segoe UI", 11, "bold"), fg="#f8fafc",
                 bg="#0f172a").pack(anchor=tk.W, pady=(18, 0))
        tk.Label(parent, wraplength=950, justify=tk.LEFT, font=("Segoe UI", 9), fg="#cbd5e1", bg="#0f172a",
                 text="Only needed for a new or reset cube that isn't on your Wi-Fi yet (the same steps as the official "
                      "app's standard setup). 1) Power the cube on: while it has no Wi-Fi it makes its own open network "
                      "called 'Tittle-AP'. 2) Connect this computer to 'Tittle-AP'. 3) Type your home Wi-Fi below and "
                      "press Send. The cube only supports 2.4 GHz Wi-Fi. 4) Reconnect this computer to your home Wi-Fi "
                      "and press 🔍 Sniff / Connect.").pack(anchor=tk.W, pady=(4, 8))
        card = tk.Frame(parent, bg="#1e293b", padx=15, pady=12)
        card.pack(fill=tk.X)
        cfg = read_config(self.client.config_file)
        self.wifi_ssid = tk.StringVar(value=cfg.get("wifi_ssid", ""))
        self.wifi_pass = tk.StringVar()
        ent = dict(font=("Consolas", 10), bg="#0f172a", fg="#38bdf8", insertbackground="white", bd=1)
        r = tk.Frame(card, bg="#1e293b"); r.pack(anchor=tk.W)
        tk.Label(r, text="Wi-Fi name", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT)
        tk.Entry(r, textvariable=self.wifi_ssid, width=24, **ent).pack(side=tk.LEFT, padx=(6, 14))
        tk.Label(r, text="Password", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT)
        pw = tk.Entry(r, textvariable=self.wifi_pass, width=22, show="•", **ent)
        pw.pack(side=tk.LEFT, padx=6)
        show = tk.BooleanVar(value=False)
        tk.Checkbutton(r, text="show", variable=show, command=lambda: pw.configure(show="" if show.get() else "•"),
                       bg="#1e293b", fg="#e2e8f0", selectcolor="#0f172a", activebackground="#1e293b",
                       font=("Segoe UI", 8)).pack(side=tk.LEFT)
        tk.Button(r, text="📶 Send to cube", bg="#2563eb", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                  padx=10, pady=4, command=self.on_wifi_setup).pack(side=tk.LEFT, padx=10)
        self.wifi_lbl = tk.Label(card, text="The password is sent only to the cube and is not saved.",
                                 font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b")
        self.wifi_lbl.pack(anchor=tk.W, pady=(8, 0))

    def on_wifi_setup(self):
        ssid, pw = self.wifi_ssid.get().strip(), self.wifi_pass.get()
        if not ssid:
            messagebox.showerror("Wi-Fi name missing", "Type the name of your home Wi-Fi.")
            return
        update_config(self.client.config_file, wifi_ssid=ssid)
        self.wifi_lbl.configure(text="Sending… (this can take up to a minute)", fg="#38bdf8")

        def run():
            ok, msg = self.client.wifi_setup(ssid, pw)
            if ok:
                msg += " Now reconnect this computer to your home Wi-Fi and press 🔍 Sniff / Connect."
            self.events.put(("call", lambda: self.wifi_lbl.configure(text=msg, fg="#10b981" if ok else "#f59e0b")))
        self._bg(run)

    def _describe_orientation(self):
        o = ORIENTATION
        parts = [f"tilt {o.get('tilt', 0)}°", f"turn {o.get('turn', 0)}°"]
        parts += [p for p, on in (("upside down", o["flip_v"]), ("mirrored", o["mirror_x"]),
                                  ("old layout", o["layout"] == "legacy")) if on]
        self.orient_lbl.configure(text="Current: " + ", ".join(parts) +
                                  ("  (default)" if parts == ["tilt 0°", "turn 0°"] else ""))

    def _reset_orientation(self):
        self.tilt_var.set(0); self.turn_var.set(0)
        self.flip_var.set(False); self.mirror_var.set(False); self.legacy_var.set(False)
        self._set_orientation()

    def _set_orientation(self):
        ORIENTATION.update(layout="legacy" if self.legacy_var.get() else "upright",
                           flip_v=bool(self.flip_var.get()), mirror_x=bool(self.mirror_var.get()),
                           tilt=int(self.tilt_var.get()), turn=int(self.turn_var.get()))
        update_config(self.client.config_file, orientation_r7=dict(ORIENTATION))
        self._describe_orientation()
        self.client.log(f"Orientation set to {ORIENTATION}.")
        if self.client.ip:
            self.on_orientation_test()

    def on_orientation_test(self):
        buf = bytearray(FRAME_BYTES)
        for a in range(8):
            for b in range(8):
                All3DGenerators._put(buf, a, b, 0, (0, 60, 255))          # floor: blue
                All3DGenerators._put(buf, a, 0, b, (0, 200, 60))          # front wall: green
            All3DGenerators._put(buf, 0, 0, a, (255, 0, 0))               # left front edge: red
            All3DGenerators._put(buf, 0, a, 0, (255, 0, 0))               # left floor edge: red
        All3DGenerators._put(buf, 7, 0, 7, (255, 255, 255))               # top right front corner: white
        anim = Animation("Orientation test", [buf], 1000, self.cur_intensity)
        self.set_current(anim)
        self.client.upload_frames(anim.name, anim.frames, 1000, self.cur_intensity)

    def _set_format(self):
        self.client.upload_format = self.fmt_var.get()
        update_config(self.client.config_file, upload_format=self.fmt_var.get())
        self.client.log(f"Upload format set to {self.fmt_var.get()}")

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self._log_header() + self.log_text.get("1.0", tk.END))
        self.client.log("[+] Log copied. Paste it into a message to Chad.")

    def save_log(self):
        p = filedialog.asksaveasfilename(title="Save Debug log", defaultextension=".txt",
                                         initialfile=f"tittle-log-{datetime.now():%Y%m%d-%H%M}.txt",
                                         filetypes=[("Text", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self._log_header() + self.log_text.get("1.0", tk.END))
            self.client.log(f"[+] Log saved to {p}")

    def _log_header(self):
        fw = f"{self.client.fw_version[0]}.{self.client.fw_version[1]}" if self.client.fw_version else "unknown"
        return (f"Tittle Light Control Center {APP_VERSION} | Python {sys.version.split()[0]} | {sys.platform} | "
                f"cube {self.client.ip} | firmware {fw} | upload format {self.client.upload_format}\n\n")

    def on_send_raw(self):
        try:
            data = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", self.raw_entry.get()))
        except ValueError:
            messagebox.showerror("Bad hex", "Enter bytes as hex, for example: 60 01 00")
            return
        if not data:
            return
        if self.raw_crlf.get() and not data.endswith(b"\r\n"):
            data += b"\r\n"
        self._bg(self.client.send_packet, data)

    def _bg(self, fn, *args):
        threading.Thread(target=fn, args=args, daemon=True).start()

    # Called from worker threads: only enqueue, never touch widgets here.
    def append_log(self, text):
        self.events.put(("log", text))

    def update_status(self, text, color):
        self.events.put(("status", text, color))

    def _insert_log(self, text):
        tag = None
        if "RX ◀──" in text:
            tag = "rx"
        elif "[ERROR]" in text or "[-]" in text:
            tag = "err"
        elif "[+]" in text:
            tag = "ok"
        self.log_text.insert(tk.END, text + "\n", tag)
        lines = int(self.log_text.index("end-1c").split(".")[0])
        if lines > 5000:
            self.log_text.delete("1.0", f"{lines - 5000}.0")
        self.log_text.see(tk.END)

    # --------------------------------------------------------------------------
    # TAB 6: CUSTOM ANIMATION FILES (JSON / MagicaVoxel .vox) + LOCAL PREVIEW
    # --------------------------------------------------------------------------
    def _init_files_tab(self):
        tk.Label(self.tab_files, text="Custom Voxel Animations (Import / Export)", font=("Segoe UI", 11, "bold"),
                 fg="#f8fafc", bg="#0f172a").pack(anchor=tk.W, pady=(0, 4))
        tk.Label(self.tab_files, text="Import JSON (also the web editor's .tittle.json and .bin), or MagicaVoxel .vox (each model = one frame), preview it, then play it "
                                      "on the cube. Export saves whatever is in the preview, including presets.",
                 font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a", wraplength=820, justify=tk.LEFT).pack(anchor=tk.W, pady=(0, 10))

        body = tk.Frame(self.tab_files, bg="#0f172a")
        body.pack(fill=tk.BOTH, expand=True)
        left = tk.Frame(body, bg="#1e293b", padx=15, pady=15)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        right = tk.Frame(body, bg="#1e293b", padx=10, pady=10)
        right.pack(side=tk.RIGHT, fill=tk.Y)

        def btn(parent, text, cmd, bg="#334155"):
            return tk.Button(parent, text=text, bg=bg, fg="white", font=("Segoe UI", 9, "bold"), bd=0, padx=10, pady=5,
                             cursor="hand2", command=cmd)

        row = tk.Frame(left, bg="#1e293b")
        row.pack(fill=tk.X)
        btn(row, "📂 Import JSON / BIN…", self.on_import_json).pack(side=tk.LEFT)
        btn(row, "🧊 Import VOX…", self.on_import_vox).pack(side=tk.LEFT, padx=6)
        btn(row, "💾 Export JSON…", self.on_export_json).pack(side=tk.LEFT)

        self.file_info = tk.Label(left, text="Nothing imported yet. The preview shows the last preset you played.",
                                  font=("Segoe UI", 9), fg="#e2e8f0", bg="#1e293b", wraplength=420, justify=tk.LEFT)
        self.file_info.pack(anchor=tk.W, pady=12)

        form = tk.Frame(left, bg="#1e293b")
        form.pack(anchor=tk.W, pady=(0, 10))
        self.anim_interval = tk.IntVar(value=100)
        self.anim_opcode = tk.IntVar(value=OPCODE_PAINT)
        tk.Label(form, text="Frame interval (ms):", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").grid(row=0, column=0, sticky="w")
        tk.Spinbox(form, from_=8, to=2000, increment=10, textvariable=self.anim_interval, width=6,
                   bg="#0f172a", fg="#38bdf8", buttonbackground="#334155",
                   command=self._restart_preview).grid(row=0, column=1, sticky="w", padx=6)
        tk.Label(form, text="Header opcode:", font=("Segoe UI", 9, "bold"), fg="#cbd5e1", bg="#1e293b").grid(row=1, column=0, sticky="w", pady=(8, 0))
        for i, (val, txt) in enumerate(((OPCODE_PAINT, "0x90 Paint"), (OPCODE_MOOD, "0x50 Mood"))):
            tk.Radiobutton(form, text=txt, variable=self.anim_opcode, value=val, bg="#1e293b", fg="#e2e8f0",
                           selectcolor="#0f172a", activebackground="#1e293b", font=("Segoe UI", 9)).grid(
                row=1, column=1 + i, sticky="w", pady=(8, 0))
        tk.Label(left, text="Brightness comes from the Lamp tab's brightness slider.",
                 font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b").pack(anchor=tk.W)
        btn(left, "⚡ Play on Cube", self.on_play_current, bg="#10b981").pack(anchor=tk.W, pady=(14, 0))

        # Preview (oblique projection: x right, z up, depth y recedes up-right)
        self.preview_title = tk.Label(right, text="", font=("Segoe UI", 9, "bold"), fg="#38bdf8", bg="#1e293b")
        self.preview_title.pack(anchor=tk.W)
        self._make_cube_view(right).pack(pady=6)
        ctl = tk.Frame(right, bg="#1e293b")
        ctl.pack(fill=tk.X)
        self.play_btn = btn(ctl, "Pause", self.toggle_preview)
        self.play_btn.pack(side=tk.LEFT)
        btn(ctl, "◀", lambda: self.step_preview(-1)).pack(side=tk.LEFT, padx=2)
        btn(ctl, "▶", lambda: self.step_preview(1)).pack(side=tk.LEFT)
        self.frame_lbl = tk.Label(ctl, text="", font=("Segoe UI", 9), fg="#e2e8f0", bg="#1e293b")
        self.frame_lbl.pack(side=tk.LEFT, padx=8)
        lay = tk.Frame(right, bg="#1e293b")
        lay.pack(fill=tk.X, pady=(6, 0))
        tk.Label(lay, text="Show Z layer:", font=("Segoe UI", 9), fg="#cbd5e1", bg="#1e293b").pack(side=tk.LEFT)
        self.layer_var = tk.StringVar(value="All")
        self._dropdown(lay, self.layer_var, ["All"] + [str(z) for z in range(8)],
                       lambda _v: self._force_render(), width=5).pack(side=tk.LEFT, padx=6)

    def _dropdown(self, parent, var, values, command=None, width=12):
        """A read-only drop-down menu that looks like one (outlined box with an arrow button)."""
        cb = ttk.Combobox(parent, textvariable=var, values=list(values), state="readonly", width=width,
                          style="Drop.TCombobox", cursor="hand2")
        if command:
            cb.bind("<<ComboboxSelected>>", lambda e: command(var.get()))
        cb.bind("<<ComboboxSelected>>", lambda e: cb.selection_clear(), add="+")
        return cb

    def _int(self, var, default, lo, hi):
        try:
            return max(lo, min(hi, int(var.get())))
        except (tk.TclError, ValueError):
            return default

    def on_import_json(self):
        path = filedialog.askopenfilename(title="Import animation (JSON or .bin wire dump)",
                                          filetypes=[("Tittle animation", "*.json *.bin"), ("All files", "*.*")])
        if path:
            try:
                loader = load_bin_animation if path.lower().endswith(".bin") else load_json_animation
                self._loaded(loader(path), path, [])
            except Exception as e:
                messagebox.showerror("Import failed", f"{os.path.basename(path)}:\n{e}")

    def on_import_vox(self):
        path = filedialog.askopenfilename(title="Import MagicaVoxel file",
                                          filetypes=[("MagicaVoxel", "*.vox"), ("All files", "*.*")])
        if path:
            try:
                anim, warnings = load_vox_animation(path, self._int(self.anim_interval, 150, 8, 2000))
                self._loaded(anim, path, warnings)
            except Exception as e:
                messagebox.showerror("Import failed", f"{os.path.basename(path)}:\n{e}")

    def _loaded(self, anim, path, warnings):
        self.set_current(anim)
        lit = sum(1 for f in anim.frames for i in range(512) if any(f[i * 3:i * 3 + 3]))
        info = (f"Loaded '{anim.name}' from {os.path.basename(path)}: {len(anim)} frame(s), "
                f"{anim.interval_ms} ms per frame, {lit} lit voxels in total.")
        if warnings:
            info += "\nNote: " + "; ".join(warnings)
        self.file_info.configure(text=info)
        self.client.log(f"[+] {info}")

    def _sync_current_settings(self):
        a = self.current
        a.interval_ms = self._int(self.anim_interval, a.interval_ms, 8, 2000)
        a.opcode = self.anim_opcode.get()
        a.intensity = clamp(self.cur_intensity)
        return a

    def on_export_json(self):
        if not self.current:
            return
        a = self._sync_current_settings()
        safe = re.sub(r"[^\w\- ]", "", a.name).strip().replace(" ", "_") or "animation"
        path = filedialog.asksaveasfilename(title="Export animation JSON", defaultextension=".json",
                                            initialfile=f"{safe}.json", filetypes=[("JSON animation", "*.json")])
        if not path:
            return
        try:
            save_json_animation(a, path)
        except Exception as e:
            messagebox.showerror("Export failed", str(e))
            return
        self.client.log(f"[+] Exported '{a.name}' ({len(a)} frames) to {path}")
        self.file_info.configure(text=f"Exported '{a.name}' to {os.path.basename(path)}")

    def on_play_current(self):
        if self.current:
            a = self._sync_current_settings()
            self.client.upload_frames(a.name, a.frames, a.interval_ms, a.intensity, a.anim_id, a.opcode,
                                      a.version, a.raw_interval if a.anim_id else None, a.raw_binary)

    # ---------- preview ----------
    def set_current(self, anim):
        attach_preview(anim, self.previews)
        self.current = anim
        self.preview_frame = 0
        self.anim_interval.set(anim.interval_ms)
        self.anim_opcode.set(anim.opcode)
        if anim.raw_binary:
            what = ("on-cube program, emulated preview (speed approximate)" if anim.preview_frames
                    else "on-cube program, no preview available")
        else:
            what = f"{len(anim)} frame(s)"
        self.preview_title.configure(text=f"Preview: {anim.name} · {what}")
        for lbl in getattr(self, "preview_captions", []):
            lbl.configure(text=f"{anim.name} · {what}")
        self._restart_preview()

    def _preview_ms(self):
        if self.current is not None and self.current.preview_frames:
            return self.current.preview_ms
        return self._int(self.anim_interval, 100, 8, 2000)

    # The preview runs on one timer: the frame advances by the wall clock (so it plays at the real speed even if
    # drawing is slow), and only the cube view on the visible tab is drawn.
    PREVIEW_FPS_MS = 16

    def _restart_preview(self):
        self._pv_clock = time.time()
        self._force_render()
        if self.preview_job is None:
            self.preview_job = self.root.after(self.PREVIEW_FPS_MS, self._tick)

    def _tick(self):
        self.preview_job = None
        if not self._window_visible():          # hidden in the tray: draw nothing, so the computer can idle (and sleep)
            self.preview_job = self.root.after(500, self._tick)
            return
        now = time.time()
        changed = False
        if self.current and self.preview_playing:
            ms = max(8, self._preview_ms())
            last = getattr(self, "_pv_clock", now)
            steps = int((now - last) * 1000 // ms)
            if steps > 0:
                n = len(self.current.shown_frames)
                self.preview_frame = (self.preview_frame + steps) % n
                self._pv_clock = last + steps * ms / 1000.0
                if now - self._pv_clock > 1.0:          # fell far behind (window was hidden): don't race to catch up
                    self._pv_clock = now
                changed = n > 1
        cam = self.cam
        if cam["spin"] and not cam.get("drag"):
            cam["yaw"] = (cam["yaw"] + 10.0 * (now - cam.get("t", now))) % 360
            changed = True
        cam["t"] = now
        if changed:
            self.render_preview()
        self.preview_job = self.root.after(self.PREVIEW_FPS_MS, self._tick)

    def toggle_preview(self):
        self.preview_playing = not self.preview_playing
        self.play_btn.configure(text="Pause" if self.preview_playing else "Play")
        self._restart_preview()

    def step_preview(self, d):
        if self.current:
            if self.preview_playing:
                self.toggle_preview()
            self.preview_frame = (self.preview_frame + d) % len(self.current.shown_frames)
            self._force_render()

    def _make_cube_view(self, parent, W=320, H=330):
        """A 3D view of the cube; every view shows the current preview frame. Drag to turn, scroll to zoom,
        double-click to start or stop the slow spin."""
        sc = getattr(self, "ui_scale", 1.0)
        W, H = int(W * sc), int(H * sc)
        canvas = tk.Canvas(parent, width=W, height=H, bg="#020617", highlightthickness=0, cursor="fleur")
        if not hasattr(self, "cube_views"):
            self.cube_views = []
        if not hasattr(self, "cam"):
            cfg = read_config(self.client.config_file).get("preview_camera", {})
            self.cam = {"yaw": float(cfg.get("yaw", -32.0)), "pitch": float(cfg.get("pitch", 20.0)),
                        "zoom": float(cfg.get("zoom", 1.0)), "spin": bool(cfg.get("spin", False))}
        view = {"canvas": canvas, "W": W, "H": H, "renderer": None, "photo": None, "items": None}
        try:
            from PIL import ImageTk
            view["renderer"] = CubeRenderer(W, H)
            view["ImageTk"] = ImageTk
            view["img_item"] = canvas.create_image(0, 0, anchor="nw")
        except Exception:                      # no Pillow: the flat dot view of older versions
            view["renderer"] = None
            items = [None] * 512
            ox, oy, step, kx, ky = 28 * sc, H - 40 * sc, 27 * sc, 13 * sc, 11 * sc
            for x, y, z in sorted(((x, y, z) for x in range(8) for y in range(8) for z in range(8)),
                                  key=lambda p: (-p[1], p[2], p[0])):
                sx, sy, r = ox + x * step + y * kx, oy - z * step - y * ky, (6.0 - y * 0.4) * sc
                items[voxel_index(x, y, z)] = canvas.create_oval(sx - r, sy - r, sx + r, sy + r, fill="#1e293b",
                                                                 outline="")
            view["items"], view["last"] = items, [None] * 512
        hint = ("drag to turn · scroll to zoom · double-click to spin" if view["renderer"]
                else "front face nearest · x → right · y ↗ back · z ↑")
        view["hint"] = canvas.create_text(8 * sc, H - 10 * sc, anchor="w", fill="#64748b", font=("Segoe UI", 7),
                                          text=hint)
        if view["renderer"]:
            canvas.bind("<ButtonPress-1>", lambda e: self._cam_press(e))
            canvas.bind("<B1-Motion>", lambda e: self._cam_drag(e))
            canvas.bind("<ButtonRelease-1>", lambda e: self._cam_release())
            canvas.bind("<Double-Button-1>", lambda e: self._cam_toggle_spin())
            canvas.bind("<MouseWheel>", lambda e: self._cam_zoom(1 if e.delta > 0 else -1))
            canvas.bind("<Button-4>", lambda e: self._cam_zoom(1))
            canvas.bind("<Button-5>", lambda e: self._cam_zoom(-1))
            canvas.bind("<Map>", lambda e: self._force_render())
        self.cube_views.append(view)
        return canvas

    def _cam_press(self, e):
        self.cam["drag"] = (e.x, e.y, self.cam["yaw"], self.cam["pitch"])

    def _cam_drag(self, e):
        d = self.cam.get("drag")
        if d:
            self.cam["yaw"] = (d[2] + (e.x - d[0]) * 0.5) % 360
            self.cam["pitch"] = max(-10.0, min(70.0, d[3] + (e.y - d[1]) * 0.4))
            self.render_preview()

    def _cam_release(self):
        self.cam["drag"] = None
        self._save_camera()

    def _cam_zoom(self, step):
        self.cam["zoom"] = max(0.6, min(1.8, self.cam["zoom"] * (1.08 if step > 0 else 1 / 1.08)))
        self.render_preview()
        self._save_camera()

    def _cam_toggle_spin(self):
        self.cam["spin"] = not self.cam["spin"]
        if not self.cam["spin"]:
            self._save_camera()

    def _save_camera(self):
        c = self.cam
        try:
            update_config(self.client.config_file, preview_camera={"yaw": round(c["yaw"], 1), "pitch": round(c["pitch"], 1),
                                                                   "zoom": round(c["zoom"], 3), "spin": c["spin"]})
        except Exception:
            pass

    def _preview_panel(self, parent, hint="Click a preset to preview it here. Play sends it to the cube."):
        """A cube preview beside a preset list: shows whatever is in the preview (same as the Files tab)."""
        box = tk.Frame(parent, bg="#1e293b", padx=8, pady=8)
        cap = tk.Label(box, text="", font=("Segoe UI", 9, "bold"), fg="#38bdf8", bg="#1e293b", wraplength=300,
                       justify=tk.LEFT)
        cap.pack(anchor=tk.W)
        if not hasattr(self, "preview_captions"):
            self.preview_captions = []
        self.preview_captions.append(cap)
        self._make_cube_view(box, 300, 300).pack(pady=4)
        tk.Label(box, text=hint, font=("Segoe UI", 8), fg="#94a3b8", bg="#1e293b", wraplength=300,
                 justify=tk.LEFT).pack(anchor=tk.W)
        play = tk.Button(box, text="⚡ Play on Cube", bg="#10b981", fg="white", font=("Segoe UI", 9, "bold"), bd=0,
                         padx=10, pady=4, cursor="hand2", command=self.on_play_current)
        play.pack(anchor=tk.W, pady=(6, 0))
        return box

    def _force_render(self):
        for v in getattr(self, "cube_views", []):
            v["key"] = None
            if v.get("last"):
                v["last"] = [None] * 512
        self.render_preview()

    def render_preview(self):
        if not self.current or not getattr(self, "cube_views", None):
            return
        frames = self.current.shown_frames
        fi = self.preview_frame % len(frames)
        frame = frames[fi]
        layer = self.layer_var.get() if hasattr(self, "layer_var") else "All"
        only_z = None if layer == "All" else int(layer)
        cam = self.cam
        key = (id(self.current), fi, only_z, round(cam["yaw"], 2), round(cam["pitch"], 2), cam["zoom"])
        for v in self.cube_views:
            c = v["canvas"]
            try:
                if not c.winfo_viewable():
                    continue
            except tk.TclError:
                continue
            if v.get("key") == key:
                continue
            v["key"] = key
            if v["renderer"]:
                img = v["renderer"].render(frame, cam["yaw"], cam["pitch"], cam["zoom"], only_z, LED_GAMMA)
                if v["photo"] is None:
                    v["photo"] = v["ImageTk"].PhotoImage(img)
                    c.itemconfig(v["img_item"], image=v["photo"])
                    c.tag_raise(v["hint"])
                else:
                    v["photo"].paste(img)
            else:
                self._render_dots(v, frame, only_z)
        if hasattr(self, "frame_lbl"):
            self.frame_lbl.configure(text=f"frame {fi + 1}/{len(frames)}")

    def _render_dots(self, v, frame, only_z):
        """Fallback without Pillow: recolour the flat dots that changed."""
        g, last, c = LED_GAMMA, v["last"], v["canvas"]
        for idx in range(512):
            r, gr, b = frame[idx * 3], frame[idx * 3 + 1], frame[idx * 3 + 2]
            if only_z is not None and idx // 64 != only_z:
                fill = "#0b1220"
            elif r or gr or b:
                fill = "#%02x%02x%02x" % (g[r], g[gr], g[b])
            else:
                fill = "#1e293b" if (idx // 8) % 8 < 4 else "#162033"
            if fill != last[idx]:
                last[idx] = fill
                c.itemconfig(v["items"][idx], fill=fill)

    def on_click_sniff(self):
        ip = self.ip_entry.get().strip()
        threading.Thread(target=lambda: self.client.sniff_and_connect(forced_ip=ip), daemon=True).start()

    def on_click_off(self):
        self.stop_shuffle("the cube was switched off")
        threading.Thread(target=self.client.turn_off, daemon=True).start()


# ---------------- start with the computer (Windows: Run key, Mac: LaunchAgent, Linux: autostart) ----------------
STARTUP_NAME = "TittleLight"
MAC_AGENT = os.path.expanduser("~/Library/LaunchAgents/com.claudeandchad.tittlelight.plist")
LINUX_AUTOSTART = os.path.expanduser("~/.config/autostart/tittlelight.desktop")


def startup_command(hidden=True):
    """How to start this app: the frozen app itself, or Python with this file."""
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        py = sys.executable
        if sys.platform == "win32":
            w = os.path.join(os.path.dirname(py), "pythonw.exe")
            py = w if os.path.exists(w) else py
        cmd = [py, os.path.abspath(__file__)]
    return cmd + (["--hidden"] if hidden else [])


def startup_enabled():
    try:
        if sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, STARTUP_NAME)
            return True
        if sys.platform == "darwin":
            return os.path.exists(MAC_AGENT)
        return os.path.exists(LINUX_AUTOSTART)
    except Exception:
        return False


def set_startup(enabled, hidden=True):
    """Turn 'start when I log in' on or off. Returns None, or an error message."""
    try:
        cmd = startup_command(hidden)
        if sys.platform == "win32":
            import subprocess, winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                                winreg.KEY_SET_VALUE) as k:
                if enabled:
                    winreg.SetValueEx(k, STARTUP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(cmd))
                else:
                    try:
                        winreg.DeleteValue(k, STARTUP_NAME)
                    except FileNotFoundError:
                        pass
        elif sys.platform == "darwin":
            import plistlib
            if enabled:
                os.makedirs(os.path.dirname(MAC_AGENT), exist_ok=True)
                with open(MAC_AGENT, "wb") as fh:
                    plistlib.dump({"Label": "com.claudeandchad.tittlelight", "ProgramArguments": cmd,
                                   "RunAtLoad": True, "ProcessType": "Interactive"}, fh)
            elif os.path.exists(MAC_AGENT):
                os.remove(MAC_AGENT)
        else:
            import shlex
            if enabled:
                os.makedirs(os.path.dirname(LINUX_AUTOSTART), exist_ok=True)
                with open(LINUX_AUTOSTART, "w") as fh:
                    fh.write("[Desktop Entry]\nType=Application\nName=Tittle Light\n"
                             f"Exec={' '.join(shlex.quote(c) for c in cmd)}\nX-GNOME-Autostart-enabled=true\n")
            elif os.path.exists(LINUX_AUTOSTART):
                os.remove(LINUX_AUTOSTART)
        return None
    except Exception as e:                                     # noqa: BLE001
        return str(e)


# ==============================================================================
# MAIN ENTRY POINT
# ==============================================================================
def show_loading_window(root):
    """A small 'Loading…' window while the main window is being built (it takes a few seconds)."""
    try:
        w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.configure(bg="#0f172a", highlightthickness=1, highlightbackground="#38bdf8")
        tk.Label(w, text="✨ Tittle Light", font=("Segoe UI", 16, "bold"), fg="#f8fafc", bg="#0f172a").pack(padx=40, pady=(24, 4))
        tk.Label(w, text="Loading…", font=("Segoe UI", 10), fg="#38bdf8", bg="#0f172a").pack(pady=(0, 24))
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        w.geometry(f"+{(sw - w.winfo_reqwidth()) // 2}+{(sh - w.winfo_reqheight()) // 2}")
        w.update()
        return w
    except Exception:
        return None


def allow_sleep():
    """Windows: make sure this app never holds the computer awake (clears any 'keep awake' request)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)      # ES_CONTINUOUS only
    except Exception:
        pass


def enable_dpi_awareness():
    """Sharp text on high-DPI Windows screens (otherwise Windows stretches a blurry 96-DPI window)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)      # system DPI aware (Windows 8.1+)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()           # Vista / 7 fallback
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tittle Light 8x8x8 cube desktop control center")
    ap.add_argument("--ip", help="cube IP address to try first")
    ap.add_argument("--hidden", action="store_true", help="start in the tray / menu bar without opening the window")
    args = ap.parse_args(argv)
    if tk is None:
        print("tkinter is not available. On Linux install it with: sudo apt install python3-tk")
        return 1
    enable_dpi_awareness()
    allow_sleep()
    root = tk.Tk()
    root.withdraw()
    splash = None if args.hidden else show_loading_window(root)
    try:
        import pyi_splash                    # the Windows app's own splash (shown before Python starts)
        pyi_splash.close()
    except Exception:
        pass
    app = TittleDesktopApp(root, initial_ip=args.ip)
    if splash:
        splash.destroy()
    if not (args.hidden and getattr(app, "tray", None)):
        root.deiconify()
    root.mainloop()
    if sys.platform == "darwin":
        # End here, without Python's shutdown running alongside AppKit's menu bar icon (the r18 crash on Quit).
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
