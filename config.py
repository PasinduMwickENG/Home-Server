import os
from dataclasses import dataclass


@dataclass(frozen=True)
class RelayConfig:
    host: str = os.getenv("RELAY_HOST", "0.0.0.0")
    port: int = int(os.getenv("RELAY_PORT", "5000"))

    # Raspberry Pi nRF24L01 wiring (CE = GPIO 25, CSN = CE0 / SPI0 bus 0)
    ce_pin: int = int(os.getenv("RF_CE_PIN", "25"))
    csn_pin: int = int(os.getenv("RF_CSN_PIN", "0"))
    channel: int = int(os.getenv("RF_CHANNEL", "76"))
    pipe_address: bytes = os.getenv("RF_PIPE_ADDRESS", "1Node").encode("utf-8")
    max_retries: int = int(os.getenv("RF_MAX_RETRIES", "3"))
    retry_delay_s: float = float(os.getenv("RF_RETRY_DELAY_S", "0.02"))
    relay_count: int = 4
