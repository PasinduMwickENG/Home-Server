"""HTTP API of the core service."""
from flask import Flask, jsonify, render_template, request

from relay_service import ApiError, RelayService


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
