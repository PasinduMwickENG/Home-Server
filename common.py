"""Addresses and a tiny HTTP client shared by the services."""
import json
import urllib.error
import urllib.request

RADIO_PORT, CORE_PORT = 5101, 5102  # internal only (127.0.0.1)
RADIO = f"http://127.0.0.1:{RADIO_PORT}"
CORE = f"http://127.0.0.1:{CORE_PORT}"


def call(url, method="GET", body=None, content_type="application/x-www-form-urlencoded"):
    """Return (status, bytes). Raises OSError if the service is down."""
    req = urllib.request.Request(url, data=body, method=method)
    if body:
        req.add_header("Content-Type", content_type)
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


def get_json(url):
    return json.loads(call(url)[1])
