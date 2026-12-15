"""Build the desktop app's built-in stock presets and their previews.

    python make_stock_bundle.py TittleDump-YYYYMMDD-HHMMSS [native_build_dir]
    python make_stock_bundle.py --patch ID [ID...]     (re-make some previews only)
    python make_stock_bundle.py --rebuild [native_build_dir]   (re-make every preview from the bundled programs)

Writes desktop-app/stock/stock_presets.json.gz (the 138 presets, programs included),
desktop-app/stock/clock_music.json.gz (clock faces and music visualisers, when the dump has them: r17 dump script)
and desktop-app/stock/previews.bin (emulated preview frames for every on-cube program).
Needs: pip install unicorn  (and ziglang for the native presets: native/build.py)
"""
import base64, glob, gzip, json, os, struct, sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tittle_emu

OUT = os.path.join(HERE, "..", "desktop-app", "stock")
GROUP_TYPES = {0: "Emoji", 1: "Mood"}


def _preview(job):
    key, blob, kind = job
    try:
        frames, ms = tittle_emu.preview(blob, kind=kind)
    except Exception as e:                                     # noqa: BLE001
        return key, None, 0, str(e)
    if not any(any(f) for f in frames):
        return key, None, 0, "draws nothing without input"
    if kind is None and len(frames) >= 400 and _slow_fade(frames):
        # a slow colour change (Radiant, Sunrise...) takes minutes on the cube: preview 10 minutes at 4 frames a second
        try:
            frames, ms = tittle_emu.preview(blob, seconds=600.0, fps=4, time_budget=900.0)
        except Exception:                                      # noqa: BLE001
            pass
    return key, frames, ms, ""


def _slow_fade(frames):
    """True when the frames change only a little from one to the next (a slow fade that needs a longer preview)."""
    diffs = [sum(abs(a - b) for a, b in zip(f, g)) / 1536.0 for f, g in zip(frames[20::4], frames[21::4])]
    drift = sum(abs(a - b) for a, b in zip(frames[20], frames[-1])) / 1536.0      # it does change over time
    return sum(diffs) / max(1, len(diffs)) < 0.25 and drift > 1.0


def write_previews(items, path):
    """items: [(anim_id, version, frame_ms, frames)] -> TPV2 file (each program's frames zlib-compressed on its
    own, so the app only unpacks the one being previewed)."""
    import zlib
    out = bytearray(b"TPV2" + struct.pack("<H", len(items)))
    for aid, ver, ms, frames in items:
        z = zlib.compress(b"".join(frames), 9)
        out += struct.pack("<IHHHI", aid, ver, ms, len(frames), len(z)) + z
    with open(path, "wb") as fh:
        fh.write(bytes(out))


def read_previews_v1(path):
    with gzip.open(path, "rb") as fh:
        b = fh.read()
    assert b[:4] == b"TPV1"
    n, = struct.unpack_from("<H", b, 4)
    pos, items = 6, []
    for _ in range(n):
        aid, ver, ms, nf = struct.unpack_from("<IHHH", b, pos)
        pos += 10
        items.append((aid, ver, ms, [b[pos + i * 1536:pos + (i + 1) * 1536] for i in range(nf)]))
        pos += nf * 1536
    return items


def clock_music_pack(dump):
    """Clock faces (group type 4) and music visualisers (type 5) -> pack (same as the desktop app's importer)."""
    anims = []
    for gtype, kind, opcode in ((4, "clock", "0x34"), (5, "music", "0x41")):
        gpath = os.path.join(dump, f"groups_type{gtype}.json")
        if not os.path.exists(gpath):
            continue
        for g in json.load(open(gpath)).get("groups") or []:
            apath = os.path.join(dump, f"animations_group_{g['id']}.json")
            if not os.path.exists(apath):
                continue
            for a in json.load(open(apath)).get("animations") or []:
                bpath = os.path.join(dump, "binary", f"{a.get('id')}_v{a.get('version')}.bin.txt")
                blob64 = open(bpath).read().strip() if os.path.exists(bpath) else None
                frames = []
                for f in sorted(a.get("frames") or [], key=lambda f: f.get("frame_order") or 0):
                    data = f.get("data")
                    data = json.loads(data) if isinstance(data, str) else (data or {})
                    buf = bytearray(1536)
                    for k, rgb in data.items():
                        i = int(k)
                        if 0 <= i < 512:
                            buf[i * 3:i * 3 + 3] = bytes(max(0, min(255, int(c))) for c in rgb[:3])
                    frames.append(buf.hex())
                if not frames and not blob64:
                    continue
                ti = a.get("time_interval") or 50
                anims.append({"format": "tittle-animation", "version": 1, "name": str(a.get("name") or a.get("id")),
                              "kind": kind, "group_name": g.get("name") or kind.title(), "opcode": opcode,
                              "anim_id": a.get("id"), "anim_version": a.get("version") or 1,
                              "raw_interval": ti & 0xFF, "interval_ms": ti * 10, "intensity": 255,
                              "frame_order": "device", "raw_binary_b64": blob64, "frames": frames or 1})
    return {"format": "tittle-animation-pack", "version": 1, "source": "app.tittlelight.com (clock and music, bundled)",
            "frame_order": "device", "animations": anims} if anims else None


def patch_previews(ids):
    """Re-make the previews of some programs only (by anim ID) in the existing previews.bin."""
    import zlib
    path = os.path.join(OUT, "previews.bin")
    blob = open(path, "rb").read()
    n, = struct.unpack_from("<H", blob, 4)
    pos, items = 6, {}
    for _ in range(n):
        aid, ver, ms, nf, size = struct.unpack_from("<IHHHI", blob, pos)
        raw = zlib.decompress(blob[pos + 14:pos + 14 + size])
        items[(aid, ver)] = (ms, [raw[i * 1536:(i + 1) * 1536] for i in range(nf)])
        pos += 14 + size
    progs = {}
    for f in ("stock_presets.json.gz", "native_presets.json.gz"):
        with gzip.open(os.path.join(OUT, f), "rt", encoding="utf-8") as fh:
            for a in json.load(fh)["animations"]:
                if a.get("raw_binary_b64"):
                    progs[a["anim_id"]] = ((a["anim_id"], a.get("anim_version") or 1), base64.b64decode(a["raw_binary_b64"]))
    jobs = [(progs[i][0], progs[i][1], None) for i in ids if i in progs]
    with Pool(os.cpu_count()) as pool:
        for key, frames, ms, err in pool.imap_unordered(_preview, jobs):
            print(key, f"{len(frames)} frames at {ms} ms" if frames else f"no preview ({err})", flush=True)
            if frames:
                items[key] = (ms, frames)
    write_previews([(k[0], k[1], v[0], v[1]) for k, v in sorted(items.items())], path)


def rebuild_previews(native_dir=None):
    """Re-make every preview from the bundled programs (no TittleDump needed), after a change to the emulator's
    timing model. With native_dir (native/build.py output) the native presets are re-bundled first."""
    if native_dir:
        meta = json.load(open(os.path.join(native_dir, "native_presets.json")))
        with gzip.open(os.path.join(OUT, "native_presets.json.gz"), "wt", encoding="utf-8") as fh:
            json.dump(meta, fh, separators=(",", ":"))
    jobs = []
    for f in ("stock_presets.json.gz", "clock_music.json.gz", "native_presets.json.gz"):
        with gzip.open(os.path.join(OUT, f), "rt", encoding="utf-8") as fh:
            for a in json.load(fh)["animations"]:
                if a.get("raw_binary_b64"):
                    jobs.append(((a["anim_id"], a.get("anim_version") or 1), base64.b64decode(a["raw_binary_b64"]),
                                 a.get("kind") if a.get("kind") in ("clock", "music") else None))
    jobs.sort(key=lambda j: -len(j[1]))
    items = []
    with Pool(os.cpu_count()) as pool:
        for key, frames, ms, err in pool.imap_unordered(_preview, jobs):
            print(key, f"{len(frames)} frames" if frames else f"no preview ({err})", flush=True)
            if frames:
                items.append((key[0], key[1], ms, frames))
    items.sort()
    write_previews(items, os.path.join(OUT, "previews.bin"))
    print(f"{len(items)} previews written")


def main():
    if sys.argv[1] == "--patch":
        return patch_previews([int(a) for a in sys.argv[2:]])
    if sys.argv[1] == "--rebuild":
        return rebuild_previews(sys.argv[2] if len(sys.argv) > 2 else None)
    dump = sys.argv[1]
    native_dir = sys.argv[2] if len(sys.argv) > 2 else None
    os.makedirs(OUT, exist_ok=True)
    pack = json.load(open(os.path.join(dump, "tittle_presets.json")))
    groups = {}
    for gfile in glob.glob(os.path.join(dump, "groups_type*.json")):
        gtype = int(gfile.rsplit("type", 1)[1].split(".")[0])
        for g in json.load(open(gfile)).get("groups", []):
            groups[g["id"]] = (g["name"], GROUP_TYPES.get(gtype, "Other"))
    for a in pack["animations"]:
        g = groups.get(a.get("group_id"))
        if g:
            a["group_name"], a["group_kind"] = g
    pack["source"] = "app.tittlelight.com (stock presets, bundled)"
    with gzip.open(os.path.join(OUT, "stock_presets.json.gz"), "wt", encoding="utf-8") as fh:
        json.dump(pack, fh, separators=(",", ":"))

    jobs = [((a["anim_id"], a.get("anim_version") or 1), base64.b64decode(a["raw_binary_b64"]), None)
            for a in pack["animations"] if a.get("raw_binary_b64")]
    cm = clock_music_pack(dump)
    if cm:
        with gzip.open(os.path.join(OUT, "clock_music.json.gz"), "wt", encoding="utf-8") as fh:
            json.dump(cm, fh, separators=(",", ":"))
        print(f"{len(cm['animations'])} clock faces / music visualisers bundled")
        jobs += [((a["anim_id"], a["anim_version"]), base64.b64decode(a["raw_binary_b64"]), a["kind"])
                 for a in cm["animations"] if a.get("raw_binary_b64")]
    natives = []
    if native_dir:
        meta = json.load(open(os.path.join(native_dir, "native_presets.json")))
        for n in meta["animations"]:
            jobs.append(((n["anim_id"], n["anim_version"]), base64.b64decode(n["raw_binary_b64"]), None))
            natives.append(n)
        with gzip.open(os.path.join(OUT, "native_presets.json.gz"), "wt", encoding="utf-8") as fh:
            json.dump(meta, fh, separators=(",", ":"))
    items = []
    jobs.sort(key=lambda j: -len(j[1]))       # big programs first, they take longest
    with Pool(os.cpu_count()) as pool:
        for key, frames, ms, err in pool.imap_unordered(_preview, jobs):
            print(key, "ok" if frames else f"no preview ({err})", flush=True)
            if frames:
                items.append((key[0], key[1], ms, frames))
    items.sort()
    write_previews(items, os.path.join(OUT, "previews.bin"))
    print(f"{len(items)} previews written")


if __name__ == "__main__":
    main()
