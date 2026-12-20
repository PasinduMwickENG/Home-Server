import os
from dataclasses import dataclass


@dataclass(frozen=True)
class RelayConfig:
    host: str = os.getenv("RELAY_HOST", "0.0.0.0")
    port: int = int(os.getenv("RELAY_PORT", "5000"))

    # C.H.I.P. v1.0 nRF24L01+ wiring:
    # CSN=CSIPCK, SCK=CSICK, MOSI=CSIHSYNC, MISO=CSIVSYNC (via SPI overlay)
    # CE=XIO-P0 (PCF8574A I2C expander), IRQ=NC
    spi_bus: int = int(os.getenv("RF_SPI_BUS", "0"))
    spi_device: int = int(os.getenv("RF_SPI_DEVICE", "0"))
    spi_max_speed_hz: int = int(os.getenv("RF_SPI_SPEED_HZ", "500000"))
    ce_pin: str = os.getenv("RF_CE_PIN", "XIO-P0")

    channel: int = int(os.getenv("RF_CHANNEL", "76"))
    pipe_address: bytes = os.getenv("RF_PIPE_ADDRESS", "1Node").encode("utf-8")
    max_retries: int = int(os.getenv("RF_MAX_RETRIES", "3"))
    retry_delay_s: float = float(os.getenv("RF_RETRY_DELAY_S", "0.02"))
    relay_count: int = 4
