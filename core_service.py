"""States, timers, schedules and live updates."""
import json
import threading
import time

from api import create_app
from common import CORE_PORT, RADIO, call
from config import RelayConfig
from live import LiveHub
from relay_service import RelayService


class RadioClient:
    """Looks like RadioTransmitter, but asks the radio service."""

    _next_poll = 0.0

    def send(self, command):
        try:
            return json.loads(call(f"{RADIO}/send", "POST", command.encode())[1])["ok"]
        except (OSError, ValueError):
            return False

    def poll_sensor(self):
        if time.monotonic() < self._next_poll:
            return []
        self._next_poll = time.monotonic() + 1
        try:
            return json.loads(call(f"{RADIO}/sensor/drain", "POST")[1])
        except (OSError, ValueError):
            return []


if __name__ == "__main__":
    cfg = RelayConfig()
    hub = LiveHub()
    service = RelayService(
        RadioClient(), cfg.state_file, cfg.relay_count, cfg.timezone,
        cfg.sensor_stale_s, hub.publish,
    )
    hub.start(cfg.host, cfg.port + 1, service)
    threading.Thread(target=service.run_forever, daemon=True).start()
    create_app(service).run("127.0.0.1", CORE_PORT, threaded=True)
