"""Remote control via Firebase. Its own service; local control never depends on it."""

import json
import os
import time
from urllib.parse import urlencode

from common import CORE, call, get_json

COMMAND_TTL_S = 30    # older commands are dropped, never replayed
HEARTBEAT_S = 10
VOLATILE = {"lsec", "epoch", "rem", "age_s"}  # change every second


def _stable(value):
    if isinstance(value, dict):
        return {k: _stable(v) for k, v in value.items() if k not in VOLATILE}
    if isinstance(value, list):
        return [_stable(v) for v in value]
    return value


def _run(db) -> None:
    home = db.reference("home")
    last, sent_at = None, 0.0
    while True:
        try:
            for key, cmd in (home.child("commands").get() or {}).items():
                home.child("commands").child(key).delete()  # delete first: run once
                if abs(time.time() * 1000 - cmd.get("at", 0)) > COMMAND_TTL_S * 1000:
                    continue
                path, method = str(cmd.get("path", "")), cmd.get("method")
                if not path.startswith("/api/") or method not in ("POST", "DELETE"):
                    continue
                form = urlencode(json.loads(cmd.get("form", "{}"))).encode()
                status, body = call(CORE + path, method, form)
                home.child("results").child(key).set(
                    {"status": status, "body": body.decode()}
                )
            snapshot = {
                "relays": get_json(CORE + "/api/relays")["relays"],
                "sensor": get_json(CORE + "/api/sensor"),
                "sched": get_json(CORE + "/api/schedules"),
            }
            stable = json.dumps(_stable(snapshot), sort_keys=True)
            if stable != last or time.monotonic() - sent_at >= HEARTBEAT_S:
                home.child("state").set(
                    {"data": json.dumps(snapshot), "at": {".sv": "timestamp"}}
                )
                last, sent_at = stable, time.monotonic()
        except Exception as exc:  # usually no internet; local control is unaffected
            print(f"Firebase: {exc!r}")
            time.sleep(5)
        time.sleep(1)


def main() -> None:
    url = os.getenv("FIREBASE_DB_URL")
    if not url:
        raise SystemExit("FIREBASE_DB_URL not set")
    import firebase_admin
    from firebase_admin import credentials, db

    here = os.path.dirname(os.path.abspath(__file__))
    key = credentials.Certificate(os.path.join(here, "firebase-key.json"))
    firebase_admin.initialize_app(key, {"databaseURL": url, "httpTimeout": 10})
    _run(db)


if __name__ == "__main__":
    main()
