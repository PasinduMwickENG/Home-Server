import struct
import threading
import time

from pyrf24 import RF24, RF24_1MBPS, RF24_PA_HIGH

SENSOR_PACKET = struct.Struct("<BBHhH")  # magic, node id, seq, temp x100, humidity x100
SENSOR_MAGIC = 0xA5


class RadioTransmitter:
    """Thread-safe nRF24L01: sends Teensy commands, listens for the sensor node."""

    def __init__(
        self,
        ce_pin: int,
        csn_pin: int,
        channel: int,
        pipe_address: bytes,
        sensor_address: bytes,
        sensor_node_id: int = 1,
        max_retries: int = 3,
        retry_delay_s: float = 0.02,
    ) -> None:
        self._lock = threading.Lock()
        self._args = (ce_pin, csn_pin)
        self._channel = channel
        self._pipe_address = pipe_address
        self._sensor_address = sensor_address
        self._node_id = sensor_node_id
        self._max_retries = max_retries
        self._retry_delay_s = retry_delay_s
        self._radio = None
        self._last_check = 0.0
        with self._lock:
            self._ensure()

    def _ensure(self) -> bool:
        """(Re)initialise the module if needed. Call with the lock held."""
        if self._radio is not None:
            return True
        try:
            radio = RF24(*self._args)
            if not radio.begin():
                raise RuntimeError("not detected")
            radio.setChannel(self._channel)
            radio.setDataRate(RF24_1MBPS)
            radio.setPALevel(RF24_PA_HIGH)
            radio.openWritingPipe(self._pipe_address)
            radio.openReadingPipe(1, self._sensor_address)
            radio.startListening()
        except Exception as exc:
            print(f"nRF24L01 not available: {exc}")
            return False
        self._radio = radio
        print("nRF24L01 ready")
        return True

    def send(self, command: str) -> bool:
        payload = command.strip().encode("utf-8")[:32]
        if not payload:
            return False

        with self._lock:
            if not self._ensure():
                return False
            self._radio.stopListening()
            try:
                for attempt in range(self._max_retries):
                    if self._radio.write(payload):
                        return True
                    if attempt < self._max_retries - 1:
                        time.sleep(self._retry_delay_s)
                return False
            finally:
                self._radio.startListening()

    def poll_sensor(self) -> list[tuple[float, float]]:
        """Return any waiting (temperature, humidity) readings."""
        readings = []
        with self._lock:
            if time.monotonic() - self._last_check > 10:
                self._last_check = time.monotonic()
                if self._radio is not None and not self._radio.isChipConnected():
                    print("nRF24L01 lost, re-initialising")
                    self._radio = None
                self._ensure()
            if self._radio is None:
                return readings
            for _ in range(3):
                available, pipe = self._radio.available_pipe()
                if not available:
                    break
                data = bytes(self._radio.read(32))
                if pipe != 1 or len(data) < SENSOR_PACKET.size:
                    continue
                magic, node, _seq, temp, hum = SENSOR_PACKET.unpack_from(data)
                if magic != SENSOR_MAGIC or node != self._node_id:
                    continue
                if -4000 <= temp <= 8500 and hum <= 10000:
                    readings.append((temp / 100, hum / 100))
        return readings
