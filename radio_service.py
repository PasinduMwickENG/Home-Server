"""Owns the nRF24L01. Nothing else touches the hardware."""
import collections
import threading
import time

from flask import Flask, jsonify, request

from common import RADIO_PORT
from config import RelayConfig
from rf_transmitter import RadioTransmitter

cfg = RelayConfig()
radio = RadioTransmitter(
    cfg.ce_pin, cfg.csn_pin, cfg.channel, cfg.pipe_address, cfg.sensor_address,
    cfg.sensor_node_id, cfg.max_retries, cfg.retry_delay_s,
)
readings = collections.deque(maxlen=10)
app = Flask(__name__)


@app.post("/send")
def send():
    return jsonify(ok=radio.send(request.get_data(as_text=True)))


@app.post("/sensor/drain")
def drain():
    return jsonify([readings.popleft() for _ in range(len(readings))])


def listen():
    while True:
        try:
            readings.extend(radio.poll_sensor())
        except Exception as exc:
            print(f"Radio error: {exc!r}")
        time.sleep(0.02)


if __name__ == "__main__":
    threading.Thread(target=listen, daemon=True).start()
    app.run("127.0.0.1", RADIO_PORT, threaded=True)
