"""Serves the dashboard and forwards /api to the core."""
from flask import Flask, Response, jsonify, render_template, request

from common import CORE, call, get_json
from config import RelayConfig

app = Flask(__name__)


@app.get("/")
def index():
    try:
        states = get_json(f"{CORE}/api/relays")["relays"]
    except OSError:
        states = {}
    return render_template("index.html", states=states)


@app.get("/house.jpg")
def house():
    return app.send_static_file("house.jpg")


@app.route("/api/<path:path>", methods=["GET", "POST", "DELETE"])
def proxy(path):
    try:
        status, body = call(
            f"{CORE}/api/{path}", request.method, request.get_data() or None,
            request.content_type or "application/x-www-form-urlencoded",
        )
    except OSError:
        return jsonify(ok=False, error="Core service is down"), 502
    return Response(body, status, mimetype="application/json", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    cfg = RelayConfig()
    app.run(cfg.host, cfg.port, threaded=True)
