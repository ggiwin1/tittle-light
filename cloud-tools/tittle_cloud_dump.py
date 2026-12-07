#!/usr/bin/env python3
"""Tittle cloud preset dump: log in to app.tittlelight.com the way the official Android app
(2.2.25) does, and save every stock mood and emoji it still serves.

Run it on a PC with Python 3 (no extra packages):

    python tittle_cloud_dump.py

It asks for your Tittle account e-mail and password (sign up at https://app.tittlelight.com
first if you don't have one). The password is only sent to app.tittlelight.com and never saved.

Everything lands in a folder next to this script, TittleDump-<date>/:
    report.txt                      what answered and what didn't
    signin.json                     login reply, with the token blanked out
    groups_type<N>.json             group lists: 0 emoji, 1 mood, 4 clock, 5 music, 6 preview
    animations_group_<id>.json      the raw animation list of each group (frames included)
    binary/<id>_v<version>.bin.txt  linked binary data (base64), when an animation has one
    tittle_presets.json             every animation in the desktop app's own format

Import into the desktop app (r15 or newer): Originals tab -> "Open copied folder..." and
pick the TittleDump folder.

Only read-only GET calls are made after the login. Nothing on the server is changed.
"""
import base64
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = os.environ.get("TITTLE_HOST", "https://app.tittlelight.com")
API = HOST + "/api/v1/"
UA = "okhttp/3.8.0"          # what the Android app sent
GROUP_EMOJI, GROUP_MOOD, GROUP_CLOCK, GROUP_MUSIC, GROUP_PREVIEW = 0, 1, 4, 5, 6
FRAME_BYTES = 1536


def log(out, msg):
    print(msg)
    out.append(msg)


def request(url, token=None, data=None, timeout=40):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Token token=" + token
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:                     # DNS, TLS, timeout...
        return None, str(e).encode()


def parse(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def frame_from_data(data):
    """API frame data is JSON {"index": [r, g, b, 1]} in the cube's own byte order."""
    buf = bytearray(FRAME_BYTES)
    try:
        obj = json.loads(data) if isinstance(data, str) else (data or {})
        for k, rgb in obj.items():
            i = int(k)
            if 0 <= i < 512:
                buf[i * 3:i * 3 + 3] = bytes(max(0, min(255, int(c))) for c in rgb[:3])
    except Exception:
        return None
    return buf


def main():
    stamp = time.strftime("%Y%m%d-%H%M%S")
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"TittleDump-{stamp}")
    os.makedirs(os.path.join(outdir, "binary"), exist_ok=True)
    rep = []

    def save(name, raw):
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(raw if isinstance(raw, bytes) else json.dumps(raw, indent=1).encode())

    log(rep, f"Tittle cloud dump, {time.strftime('%Y-%m-%d %H:%M')}")
    st, raw = request(HOST + "/")
    log(rep, f"Web site {HOST}/: HTTP {st}")
    st, raw = request(API + "groups?type=1")
    log(rep, f"Mood groups without logging in: HTTP {st} {raw[:120]!r}")

    email = (sys.argv[1] if len(sys.argv) > 1 else input("Tittle account e-mail: ")).strip()
    password = getpass.getpass("Password (not shown, not saved): ")
    st, raw = request(API + "auth/signin", data={"email": email, "password": password})
    reply = parse(raw) or {}
    user = reply.get("user") or {}
    token = user.get("tokens")
    shown = json.loads(json.dumps(reply))
    if isinstance(shown.get("user"), dict) and shown["user"].get("tokens"):
        shown["user"]["tokens"] = "(hidden)"
    save("signin.json", shown)
    if not token:
        log(rep, f"Login FAILED: HTTP {st} {reply.get('error') or reply.get('msg') or raw[:200]!r}")
        log(rep, "If the account is new, sign up at https://app.tittlelight.com/users/sign_up and try again.")
        save("report.txt", "\n".join(rep).encode())
        return 1
    log(rep, f"Login OK: HTTP {st}, user id {user.get('id')}")


    presets, total = [], 0
    # Moods and emojis go into the preset pack. Clock faces, music visualisers and previews use other
    # commands, so they are only saved raw (with their binary data) for later.
    for gtype, label in ((GROUP_MOOD, "mood"), (GROUP_EMOJI, "emoji"), (GROUP_CLOCK, "clock"),
                         (GROUP_MUSIC, "music"), (GROUP_PREVIEW, "preview")):
        st, raw = request(API + f"groups?type={gtype}", token)
        save(f"groups_type{gtype}.json", raw)
        groups = (parse(raw) or {}).get("groups") or []
        log(rep, f"{label} groups: HTTP {st}, {len(groups)} group(s): "
                 + ", ".join(f"{g.get('id')}={g.get('name')}" for g in groups))
        for g in groups:
            gid = g.get("id")
            st, raw = request(API + f"animations?group_id={gid}", token)
            save(f"animations_group_{gid}.json", raw)
            anims = (parse(raw) or {}).get("animations") or []
            log(rep, f"  group {gid} '{g.get('name')}': HTTP {st}, {len(anims)} animation(s)")
            for a in anims:
                total += 1
                frames = sorted(a.get("frames") or [], key=lambda f: f.get("frame_order", 0))
                hexframes = [fr.hex() for fr in (frame_from_data(f.get("data")) for f in frames) if fr]
                link = a.get("binary_data")
                bin64 = None
                if link and isinstance(link, str) and link.startswith("http"):
                    bst, blob = request(link)
                    if bst == 200 and blob:
                        bin64 = base64.b64encode(blob).decode()
                        save(f"binary/{a.get('id')}_v{a.get('version')}.bin.txt", bin64.encode())
                    log(rep, f"    {a.get('id')} '{a.get('name')}' v{a.get('version')}: binary data HTTP {bst}")
                if gtype not in (GROUP_MOOD, GROUP_EMOJI):
                    continue
                ti = a.get("time_interval") or 50
                group_id = a.get("group_id", gid)
                presets.append({
                    "format": "tittle-animation", "version": 1,
                    "name": f"{'Mood' if gtype == GROUP_MOOD else 'Emoji'} · {a.get('name') or a.get('id')}",
                    "interval_ms": ti * 10, "intensity": 255,
                    "opcode": "0x50" if gtype == GROUP_MOOD else "0x20",
                    "anim_id": a.get("id"), "anim_version": a.get("version"), "group_id": group_id,
                    "raw_interval": ti & 0xFF, "frame_order": "device",
                    "raw_binary_b64": bin64,
                    "frames": hexframes,
                })
            time.sleep(0.3)

    save("tittle_presets.json", {"format": "tittle-animation-pack", "version": 1,
                                 "source": "app.tittlelight.com", "frame_order": "device",
                                 "animations": presets})
    log(rep, f"Done: {total} animation(s) from the cloud. Saved in {outdir}")
    if total == 0:
        log(rep, "The server answered but returned no animations. Please send report.txt to Chad/Claude.")
    save("report.txt", "\n".join(rep).encode())
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        code = 1
    if os.name == "nt":
        input("Press Enter to close...")
    sys.exit(code)
