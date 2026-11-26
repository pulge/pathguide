#!/usr/bin/env python3
"""
Fake wearer phone for the band relay: sends the same "noise" event the listening app will send.

    python alerts/fake_phone.py crowd
    python alerts/fake_phone.py spike --url http://192.168.43.10:8790

It prints what the relay answered: whether the alert went to the band, and how many milliseconds the
vibration and the voice took. Python standard library only.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request


def send(kind, url):
    req = urllib.request.Request(url.rstrip("/") + "/noise", data=json.dumps({"kind": kind}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", choices=["crowd", "spike"])
    p.add_argument("--url", default="http://127.0.0.1:8790", help="the relay's address (default http://127.0.0.1:8790)")
    args = p.parse_args(argv)
    try:
        status, body = send(args.kind, args.url)
    except OSError as e:
        print(f"cannot reach the relay at {args.url}: {e}. Is it running? python tools/pathguide.py relay")
        return 1
    print(status, json.dumps(body))
    return 0 if status == 200 and body.get("sent") else 1


if __name__ == "__main__":
    sys.exit(main())
