from flask import Flask, jsonify, render_template
from config import RelayConfig
from relay_service import RelayService
from rf_transmitter import RadioTransmitter


def create_app(
    config: RelayConfig | None = None,
    relay_service: RelayService | None = None,
) -> Flask:
    cfg = config or RelayConfig()
    if relay_service is None:
        transmitter = RadioTransmitter(
            ce_pin=cfg.ce_pin,
            csn_pin=cfg.csn_pin,
            channel=cfg.channel,
            pipe_address=cfg.pipe_address,
            max_retries=cfg.max_retries,
            retry_delay_s=cfg.retry_delay_s,
        )
        service = RelayService(transmitter=transmitter, relay_count=cfg.relay_count)
    else:
        service = relay_service

    app = Flask(__name__)  # serves ./templates/index.html

    @app.get("/")
    def index():
        return render_template("index.html", states=service.get_states())

    @app.get("/api/relays")
    def get_relays():
        return jsonify({"ok": True, "relays": service.get_states()})

    @app.post("/api/relays/<int:channel>/<int:state>")
    def control_channel(channel: int, state: int):
        ok, message = service.set_channel(channel, state)
        if not ok:
            status = 400 if "must be" in message else 502
            return jsonify({"ok": False, "error": message}), status
        return jsonify({"ok": True, "channel": channel, "state": state})

    @app.post("/api/relays/all/<int:state>")
    def control_all(state: int):
        ok, message = service.set_all(state)
        if not ok:
            status = 400 if "must be" in message else 502
            return jsonify({"ok": False, "error": message}), status
        return jsonify({"ok": True, "state": state, "relays": service.get_states()})

    return app


if __name__ == "__main__":
    cfg = RelayConfig()
    flask_app = create_app(config=cfg)
    flask_app.run(host=cfg.host, port=cfg.port, threaded=True)
