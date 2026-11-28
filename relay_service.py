import threading
from rf_transmitter import RadioTransmitter


class RelayService:
    """Manages 4-channel relay commands and tracked states."""

    def __init__(self, transmitter: RadioTransmitter, relay_count: int = 4) -> None:
        self._tx = transmitter
        self._relay_count = relay_count
        self._state_lock = threading.Lock()
        self._states: dict[int, int] = {ch: 0 for ch in range(1, relay_count + 1)}

    def get_states(self) -> dict[int, int]:
        with self._state_lock:
            return dict(self._states)

    def set_channel(self, channel: int, state: int) -> tuple[bool, str]:
        if channel not in range(1, self._relay_count + 1) or state not in (0, 1):
            return False, "Channel must be 1..4 and state must be 0 or 1"

        command = f"R{channel}:{state}"
        if not self._tx.send(command):
            return False, f"No ACK from Teensy for {command}"

        with self._state_lock:
            self._states[channel] = state
        return True, "OK"

    def set_all(self, state: int) -> tuple[bool, str]:
        if state not in (0, 1):
            return False, "State must be 0 or 1"

        command = f"ALL:{state}"
        if not self._tx.send(command):
            return False, f"No ACK from Teensy for {command}"

        with self._state_lock:
            for ch in self._states:
                self._states[ch] = state
        return True, "OK"
