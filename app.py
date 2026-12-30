import threading

from flask import Flask, jsonify, render_template, request

from config import RelayConfig
from live import LiveHub
from relay_service import ApiError, RelayService
from rf_transmitter import RadioTransmitter


def create_app(service: RelayService) -> Flask:
    app = Flask(__name__)  # ./templates/index.html and ./static/house.jpg

    @app.errorhandler(ApiError)
    def api_error(error: ApiError):
        return jsonify({"ok": False, "error": error.message}), error.status

    @app.errorhandler(404)
    def not_found(_):
        return jsonify({"ok": False, "error": "Not found"}), 404

    @app.after_request
    def no_cache(response):
        if request.path != "/house.jpg":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return render_template("index.html", states=service.get_states())

    @app.get("/house.jpg")
    def house():
        return app.send_static_file("house.jpg")

    @app.get("/api/relays")
    def get_relays():
        return jsonify({"ok": True, "relays": service.get_states()})

    @app.post("/api/relays/<int:channel>/<int:state>")
    def control_channel(channel: int, state: int):
        service.set_channel(channel, state)
        return jsonify({"ok": True, "channel": channel, "state": state})

    @app.post("/api/relays/all/<int:state>")
    def control_all(state: int):
        service.set_all(state)
        return jsonify({"ok": True, "state": state, "relays": service.get_states()})

    @app.get("/api/sensor")
    def sensor():
        return jsonify(service.sensor_snapshot())

    @app.get("/api/schedules")
    def get_schedules():
        return jsonify(service.schedule_snapshot())

    @app.post("/api/schedules")
    def save_schedule():
        return jsonify({"ok": True, "id": service.save_rule(request.form)})

    @app.post("/api/schedules/active")
    def active_schedules():
        service.set_active(request.form.get("ids", ""))
        return jsonify({"ok": True})

    @app.delete("/api/schedules/<int:rule_id>")
    def delete_schedule(rule_id: int):
        service.delete_rule(rule_id)
        return jsonify({"ok": True})

    @app.post("/api/timers/<int:channel>/<int:seconds>")
    def timer(channel: int, seconds: int):
        service.set_timer(channel, seconds)
        return jsonify({"ok": True})

    @app.post("/api/time")
    def set_time():
        service.set_time(request.form)
        return jsonify({"ok": True})

    return app


def main() -> None:
    cfg = RelayConfig()
    radio = RadioTransmitter(
        ce_pin=cfg.ce_pin,
        csn_pin=cfg.csn_pin,
        channel=cfg.channel,
        pipe_address=cfg.pipe_address,
        sensor_address=cfg.sensor_address,
        sensor_node_id=cfg.sensor_node_id,
        max_retries=cfg.max_retries,
        retry_delay_s=cfg.retry_delay_s,
    )
    hub = LiveHub()
    service = RelayService(
        radio,
        state_file=cfg.state_file,
        relay_count=cfg.relay_count,
        timezone=cfg.timezone,
        sensor_stale_s=cfg.sensor_stale_s,
        publish=hub.publish,
    )
    hub.start(cfg.host, cfg.port + 1, service)
    threading.Thread(target=service.run_forever, daemon=True).start()
    create_app(service).run(host=cfg.host, port=cfg.port, threaded=True)


if __name__ == "__main__":
    main()
