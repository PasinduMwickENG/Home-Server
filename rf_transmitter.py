import threading
import time
from pyrf24 import RF24, RF24_1MBPS, RF24_PA_LOW, RF24_PA_HIGH


class RadioTransmitter:
    """Thread-safe nRF24L01 transmitter for Teensy relay commands."""

    def __init__(
        self,
        ce_pin: int,
        csn_pin: int,
        channel: int,
        pipe_address: bytes,
        max_retries: int = 3,
        retry_delay_s: float = 0.02,
    ) -> None:
        self._lock = threading.Lock()
        self._max_retries = max_retries
        self._retry_delay_s = retry_delay_s
        self._radio = RF24(ce_pin, csn_pin)

        if not self._radio.begin():
            raise RuntimeError("ERROR: nRF24L01 radio not detected on Raspberry Pi!")

        self._radio.setChannel(channel)
        self._radio.setDataRate(RF24_1MBPS)
        self._radio.setPALevel(RF24_PA_HIGH)
        self._radio.openWritingPipe(pipe_address)
        self._radio.stopListening()

    def send(self, command: str) -> bool:
        payload = command.strip().encode("utf-8")[:32]
        if not payload:
            return False

        with self._lock:
            self._radio.stopListening()
            for attempt in range(self._max_retries):
                if self._radio.write(payload):
                    return True
                if attempt < self._max_retries - 1:
                    time.sleep(self._retry_delay_s)
        return False
