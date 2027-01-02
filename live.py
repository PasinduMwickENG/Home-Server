"""WebSocket push channel (HTTP port + 1), same messages as the ESP32 hub."""

import json
import queue
import threading

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve


class LiveHub:
    def __init__(self) -> None:
        self._clients = set()
        self._lock = threading.Lock()
        self._outbox = queue.Queue()

    def publish(self, kind: str, data) -> None:
        key = "relays" if kind == "relays" else "d"
        self._outbox.put(json.dumps({"t": kind, key: data}))

    def _broadcast(self) -> None:
        while True:
            message = self._outbox.get()
            with self._lock:
                clients = list(self._clients)
            for ws in clients:
                try:
                    ws.send(message)
                except (ConnectionClosed, OSError):
                    with self._lock:
                        self._clients.discard(ws)

    def start(self, host: str, port: int, service) -> None:
        def handler(ws):
            with self._lock:
                self._clients.add(ws)
            try:
                ws.send(json.dumps({"t": "relays", "relays": service.get_states()}))
                ws.send(json.dumps({"t": "sensor", "d": service.sensor_snapshot()}))
                ws.send(json.dumps({"t": "sched", "d": service.schedule_snapshot()}))
                for _ in ws:  # clients never send anything; wait for disconnect
                    pass
            except ConnectionClosed:
                pass
            finally:
                with self._lock:
                    self._clients.discard(ws)

        server = serve(handler, host, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=self._broadcast, daemon=True).start()
