import os
import threading
import time
import spidev

try:
    import gpiod
    from gpiod.line import Direction, Value
except ImportError:
    gpiod = None
    Direction = None
    Value = None

try:
    import CHIP_IO.GPIO as CHIP_GPIO  # type: ignore
except ImportError:
    CHIP_GPIO = None


# nRF24L01+ commands & registers
CMD_R_REGISTER = 0x00
CMD_W_REGISTER = 0x20
CMD_R_RX_PAYLOAD = 0x61
CMD_W_TX_PAYLOAD = 0xA0
CMD_FLUSH_TX = 0xE1
CMD_FLUSH_RX = 0xE2
CMD_NOP = 0xFF

REG_CONFIG = 0x00
REG_EN_AA = 0x01
REG_EN_RXADDR = 0x02
REG_SETUP_AW = 0x03
REG_SETUP_RETR = 0x04
REG_RF_CH = 0x05
REG_RF_SETUP = 0x06
REG_STATUS = 0x07
REG_RX_ADDR_P0 = 0x0A
REG_TX_ADDR = 0x10
REG_RX_PW_P0 = 0x11
REG_FIFO_STATUS = 0x17

STATUS_TX_DS = 1 << 5
STATUS_MAX_RT = 1 << 4


class _CePin:
    """Controls CE on C.H.I.P. using the PCF8574A GPIO expander."""

    def __init__(self, pin: str | int) -> None:
        self._pin = str(pin)
        self._request = None
        self._use_chip_io = False
        self._sysfs_val_path = None

        if self._pin.upper() == "XIO-P0":
            if gpiod is None:
                raise RuntimeError("Python gpiod library is required")

            settings = gpiod.LineSettings(
                direction=Direction.OUTPUT,
                output_value=Value.INACTIVE,
            )

            self._request = gpiod.request_lines(
                "/dev/gpiochip1",
                consumer="Home-Server-nRF24-CE",
                config={0: settings},
            )

        elif CHIP_GPIO is not None and self._pin.startswith("XIO-"):
            self._use_chip_io = True
            CHIP_GPIO.setup(self._pin, CHIP_GPIO.OUT)
            CHIP_GPIO.output(self._pin, CHIP_GPIO.LOW)

        else:
            gpio_num = int(self._pin)
            base = f"/sys/class/gpio/gpio{gpio_num}"

            if not os.path.exists(base):
                with open("/sys/class/gpio/export", "w", encoding="utf-8") as f:
                    f.write(str(gpio_num))
                time.sleep(0.05)

            with open(f"{base}/direction", "w", encoding="utf-8") as f:
                f.write("out")

            self._sysfs_val_path = f"{base}/value"
            self.write(False)

    def write(self, high: bool) -> None:
        if self._request is not None:
            self._request.set_value(
                0, Value.ACTIVE if high else Value.INACTIVE
            )
        elif self._use_chip_io:
            CHIP_GPIO.output(
                self._pin,
                CHIP_GPIO.HIGH if high else CHIP_GPIO.LOW,
            )
        elif self._sysfs_val_path:
            with open(self._sysfs_val_path, "w", encoding="utf-8") as f:
                f.write("1" if high else "0")

    def close(self) -> None:
        self.write(False)

        if self._request is not None:
            self._request.release()
            self._request = None

        if self._use_chip_io and CHIP_GPIO is not None:
            try:
                CHIP_GPIO.cleanup(self._pin)
            except Exception:
                pass


class RadioTransmitter:
    """Thread-safe nRF24L01+ transmitter for C.H.I.P. v1.0 using spidev."""

    def __init__(
        self,
        ce_pin: str | int,
        csn_pin: int = 0,
        channel: int = 76,
        pipe_address: bytes = b"1Node",
        max_retries: int = 3,
        retry_delay_s: float = 0.02,
        spi_bus: int = 32766,
        spi_device: int = 0,
        spi_max_speed_hz: int = 2_000_000,
    ) -> None:
        self._lock = threading.Lock()
        self._max_retries = max_retries
        self._retry_delay_s = retry_delay_s
        self._payload_width = 32

        addr = (pipe_address[:5]).ljust(5, b"\x00")
        dev = spi_device if spi_device else csn_pin

        self._ce = _CePin(ce_pin)
        self._spi = spidev.SpiDev()
        try:
            self._spi.open(spi_bus, dev)
            self._spi.max_speed_hz = spi_max_speed_hz
            self._spi.mode = 0b00
        except Exception as exc:
            self._ce.close()
            raise RuntimeError(
                f"ERROR: Failed to open /dev/spidev{spi_bus}.{dev}: {exc}"
            ) from exc

        self._init_radio(channel=channel, pipe_address=addr)

    def _reg_read(self, reg: int, length: int = 1) -> list[int]:
        resp = self._spi.xfer2([CMD_R_REGISTER | (reg & 0x1F)] + [CMD_NOP] * length)
        return resp[1:]

    def _reg_write(self, reg: int, data: list[int] | bytes) -> None:
        self._spi.xfer2([CMD_W_REGISTER | (reg & 0x1F)] + list(data))

    def _init_radio(self, channel: int, pipe_address: bytes) -> None:
        self._ce.write(False)
        time.sleep(0.01)

        # Verify SPI link against a non-default register write/readback
        self._reg_write(REG_RF_CH, [channel & 0x7F])
        if self._reg_read(REG_RF_CH, 1)[0] != (channel & 0x7F):
            self.close()
            raise RuntimeError("ERROR: nRF24L01+ not detected on C.H.I.P. SPI bus!")

        self._reg_write(REG_EN_AA, [0x01])          # Auto-ACK on pipe 0
        self._reg_write(REG_EN_RXADDR, [0x01])      # Enable pipe 0
        self._reg_write(REG_SETUP_AW, [0x03])       # 5-byte address width
        self._reg_write(REG_SETUP_RETR, [0x5F])     # 1500us delay, 15 retries
        self._reg_write(REG_RF_SETUP, [0x06])       # 1Mbps, 0dBm (PA_HIGH equivalent)
        self._reg_write(REG_RX_PW_P0, [self._payload_width])
        self._reg_write(REG_RX_ADDR_P0, pipe_address)
        self._reg_write(REG_TX_ADDR, pipe_address)

        self._spi.xfer2([CMD_FLUSH_TX])
        self._spi.xfer2([CMD_FLUSH_RX])
        self._reg_write(REG_STATUS, [STATUS_TX_DS | STATUS_MAX_RT | (1 << 6)])

        # Power up in TX standby mode (PWR_UP=1, EN_CRC=1, CRCO=1, PRIM_RX=0)
        self._reg_write(REG_CONFIG, [0x0E])
        time.sleep(0.005)

    def send(self, command: str) -> bool:
        raw = command.strip().encode("utf-8")[: self._payload_width]
        if not raw:
            return False
        payload = raw.ljust(self._payload_width, b"\x00")

        with self._lock:
            for attempt in range(self._max_retries):
                self._ce.write(False)
                self._spi.xfer2([CMD_FLUSH_TX])
                self._reg_write(REG_STATUS, [STATUS_TX_DS | STATUS_MAX_RT])
                self._spi.xfer2([CMD_W_TX_PAYLOAD] + list(payload))

                # Pulse CE high to transmit (XIO-P0 is I2C-backed so keep pulse brief)
                self._ce.write(True)
                time.sleep(0.002)
                self._ce.write(False)

                deadline = time.monotonic() + 0.15
                while time.monotonic() < deadline:
                    status = self._reg_read(REG_STATUS, 1)[0]
                    if status & STATUS_TX_DS:
                        self._reg_write(REG_STATUS, [STATUS_TX_DS])
                        return True
                    if status & STATUS_MAX_RT:
                        self._reg_write(REG_STATUS, [STATUS_MAX_RT])
                        self._spi.xfer2([CMD_FLUSH_TX])
                        break
                    time.sleep(0.002)

                if attempt < self._max_retries - 1:
                    time.sleep(self._retry_delay_s)
        return False

    def close(self) -> None:
        try:
            self._ce.write(False)
        except Exception:
            pass
        try:
            self._spi.close()
        except Exception:
            pass
        self._ce.close()
