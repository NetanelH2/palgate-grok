"""Link this server to your PalGate account as a Linked Device, pick a gate,
and write everything to .env.local (mode 600). Secrets are never printed.

Run it yourself, in a terminal:   python scripts/link_device.py
Needs: pip install qrcode

Based on examples/generate_linked_device_session_token.py from
https://github.com/DonutByte/pylgate (GPLv3). Changed in December 2026: standard library
HTTP, gate choice, and output to .env.local instead of the screen.
"""

import json
import os
import secrets
import sys
import time
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api", "_palgate"))

import qrcode  # noqa: E402
from pylgate import generate_token  # noqa: E402
from pylgate.types import TokenType  # noqa: E402

BASE = "https://api1.pal-es.com/v1/bt/"
UA = "okhttp/4.9.3"
ENV_FILE = os.path.join(ROOT, ".env.local")


def get(path, token=None, timeout=10):
    headers = {"User-Agent": UA, **({"X-Bt-Token": token} if token else {})}
    with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=headers), timeout=timeout) as r:
        data = json.loads(r.read().decode())
    if data.get("err") or data.get("status") != "ok":
        raise SystemExit(f"PalGate refused step '{path.split('/')[0]}': {data.get('msg')}")
    return data


def choose(devices):
    """Returns the chosen gate. Asks again until the number is on the list."""
    if len(devices) == 1:
        return devices[0]
    while True:
        answer = input("Which gate number? ").strip()
        if answer.isdecimal() and 1 <= int(answer) <= len(devices):
            return devices[int(answer) - 1]
        print(f"Type a number from 1 to {len(devices)}.")


def main():
    if os.path.exists(ENV_FILE):
        raise SystemExit(f"{ENV_FILE} already exists. Delete it first if you want to link again.")

    link_id = uuid.uuid4()
    qr = qrcode.QRCode(border=2)
    qr.add_data(json.dumps({"id": str(link_id)}))
    qr.print_ascii(invert=True)
    print("\nIn the PalGate app: menu (⋮) > Linked Devices > Link a Device, then scan this code.")
    print("Waiting up to a few minutes...")

    data = get(f"un/secondary/init/{link_id}", timeout=300)
    phone = int(data["user"]["id"])
    session = bytes.fromhex(data["user"]["token"])
    ttype = TokenType(int(data["secondary"]))

    def tok():
        return generate_token(session, phone, ttype)

    get("secondary/status", tok())
    get(f"user/check-token?ts={int(time.time())}&ts_diff=0", tok())
    print(f"\nLinked. Token type: {ttype.name}")

    devices = [d for d in get("devices", tok())["devices"] if not d.get("localOnly")]
    if not devices:
        raise SystemExit("No gates that can be opened over the internet were found on this account.")
    for i, d in enumerate(devices, 1):
        print(f"  {i}. {d.get('name1') or d.get('name') or 'gate'}  (id {d['id']})")
    device_id = choose(devices)["id"]

    lines = {
        "MCP_SECRET": secrets.token_urlsafe(32),
        "PALGATE_PHONE": str(phone),
        "PALGATE_SESSION_TOKEN": session.hex(),
        "PALGATE_TOKEN_TYPE": str(int(ttype)),
        "PALGATE_DEVICE_ID": device_id,
        "DRY_RUN": "1",
    }
    fd = os.open(ENV_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.writelines(f"{k}={v}\n" for k, v in lines.items())
    print(f"\nSaved to {ENV_FILE} (only you can read it). DRY_RUN=1 for now: the gate will not open yet.")
    print("Next: step 2 in README.md.")


if __name__ == "__main__":
    main()
