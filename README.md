# Home Server

A lightweight Python home automation hub running on a Raspberry Pi. It controls a 4-channel Teensy relay board and reads temperature/humidity data from an ESP32-C3 + DHT22 sensor node over nRF24L01 (2.4 GHz radio), paired with a real-time, touch-first web UI.

> Migrated from an earlier ESP32-S3 hub; the HTTP API and WebSocket message format remain compatible.

## Features

- **Relay control:** Toggle individual channels (`1–4`) or all lights at once via nRF24L01 with ACK verification and retries.
- **Interactive web UI:** Dark, mobile- and wall-tablet-friendly interface featuring clickable house hotspots, zoomed light previews, quick scenes (**Evening**, **Security**, **All on**, **All off**), and live radio/sensor indicators.
- **Live updates:** State changes, schedules, timers, and sensor readings are pushed instantly over WebSocket (`port + 1`).
- **Auto-off timers:** Per-channel countdown timers up to 24 hours (automatically turns the light on when started, and cancels if turned off manually).
- **Schedules:** Up to 16 weekly or one-shot rules with multi-channel support, overnight spans, a timeline view, a 4-step wizard with a two-ring time dial, and a bulk active-schedule selector.
- **Environmental monitoring:** Displays temperature and humidity gauges from a remote ESP32-C3 + DHT22 node, marking readings stale after 3 min 15 s (`195 s`).
- **Offline-friendly clock:** Works with systemd NTP sync or a manual clock offset set from any connected device.
- **Persistent state:** Relay states, timers, schedules, and clock settings are saved atomically to `state.json`.
- **Resilient radio & background loop:** Starts gracefully even if the nRF24L01 is unavailable, checks chip connectivity every 10 s to re-initialize if needed, and retries failed scheduled/timer commands up to 6 times (every 5 s).

## Architecture

```
Browser (HTML/JS UI)
  ├── HTTP  (:5000) ──► Flask (app.py)
  └── WS    (:5001) ◄── LiveHub (live.py)
                              │
                        RelayService (relay_service.py) ──► state.json
                              │
                      RadioTransmitter (rf_transmitter.py / pyrf24)
                        ├── TX pipe "1Node"  ──► Teensy 4-ch relay board
                        └── RX pipe "SNSR1" ◄── ESP32-C3 + DHT22 sensor node
```

The default UI maps channels `2`, `3`, and `4` to **Porch light**, **Lounge light**, and **Flood light** (channel `1` is displayed as unconnected in `templates/index.html`, though the backend supports all 4 channels).

## Project Structure

| File | Description |
| --- | --- |
| `app.py` | Entry point, Flask app factory, and REST API routes |
| `config.py` | Environment-backed `RelayConfig` dataclass |
| `relay_service.py` | Relay state, timers, schedules, clock handling, retry queue, and JSON persistence |
| `rf_transmitter.py` | Thread-safe `pyrf24` wrapper for sending relay commands and polling sensor packets |
| `live.py` | WebSocket broadcast server running on `RELAY_PORT + 1` |
| `templates/index.html` | Single-page web UI (lights, scenes, timers, schedules, settings) |
| `static/house.jpg` | House photo used in the UI (served at `/house.jpg`) |
| `home-server.service` | Example `systemd` unit file for running the server on boot |
| `requirements.txt` | Python dependencies (`flask`, `pyrf24`, `websockets>=13`) |

## Hardware & Radio Protocol

### Raspberry Pi nRF24L01 Defaults

| Setting | Default | Environment Variable |
| --- | --- | --- |
| CE pin (BCM) | `25` | `RF_CE_PIN` |
| CSN pin (SPI0) | `0` (CE0) | `RF_CSN_PIN` |
| RF channel | `76` | `RF_CHANNEL` |
| Data rate / PA | `1 Mbps` / `PA_HIGH` | — |
| Relay TX address | `1Node` | `RF_PIPE_ADDRESS` |
| Sensor RX address (pipe 1) | `SNSR1` | `RF_SENSOR_ADDRESS` |

### Message Formats

- **Relay commands** (Pi → Teensy, UTF-8, max 32 bytes):
  - `R<channel>:<0|1>` — e.g., `R2:1` turns channel 2 on.
  - `ALL:<0|1>` — turns all channels off or on.
- **Sensor packets** (ESP32-C3 → Pi, little-endian struct `<BBHhH`, 8 bytes):
  - `magic` (`uint8`): must be `0xA5`
  - `node_id` (`uint8`): must match `1` (`sensor_node_id`)
  - `seq` (`uint16`): packet sequence number
  - `temp` (`int16`): temperature in `°C × 100` (accepted range `-40.00 °C` to `85.00 °C`)
  - `hum` (`uint16`): relative humidity in `% × 100` (accepted range `0%` to `100%`)

## Configuration

All runtime settings are configured via environment variables in [config.py](config.py):

| Variable | Default | Description |
| --- | --- | --- |
| `RELAY_HOST` | `0.0.0.0` | Bind address for HTTP and WebSocket servers |
| `RELAY_PORT` | `5000` | HTTP port (WebSocket server uses `RELAY_PORT + 1`, default `5001`) |
| `RF_CE_PIN` | `25` | GPIO pin connected to nRF24L01 CE |
| `RF_CSN_PIN` | `0` | SPI chip-select index connected to nRF24L01 CSN |
| `RF_CHANNEL` | `76` | nRF24L01 radio channel |
| `RF_PIPE_ADDRESS` | `1Node` | 5-byte writing pipe address for the Teensy relay board |
| `RF_MAX_RETRIES` | `3` | Transmit retry attempts per command |
| `RF_RETRY_DELAY_S` | `0.02` | Delay between transmit retries (seconds) |
| `RF_SENSOR_ADDRESS` | `SNSR1` | 5-byte reading pipe 1 address for the sensor node |
| `RELAY_TZ` | `Asia/Colombo` | IANA timezone used to evaluate schedules |
| `RELAY_STATE_FILE` | `<repo>/state.json` | Path to the persistent state file |

## Setup & Running

### Prerequisites

- Raspberry Pi (or Linux host) with Python 3.9+ (`zoneinfo` support)
- SPI enabled (`sudo raspi-config` → Interface Options → SPI)
- nRF24L01 module wired to SPI0 and GPIO 25

### Manual Run

```bash
git clone <repo-url>
cd Home-Server
python3 -m venv env
source env/bin/activate
pip install -r requirements.txt
python3 app.py
```

Open `http://<pi-ip>:5000` in a browser. Make sure both the HTTP port (`5000`) and WebSocket port (`5001`) are accessible on your local network.

> **Note:** The web client connects to `ws://<hostname>:<port + 1>/`. If the radio module is not connected at startup, the web server still runs and logs `nRF24L01 not available`, returning HTTP `502` on relay commands until the hardware is detected.

### Running as a `systemd` Service

[home-server.service](home-server.service) is configured for user `pi3` and path `/home/pi3/Home-Server`. Update `User`, `WorkingDirectory`, and `ExecStart` (and add any `Environment=` overrides) to match your setup, then install and start it:

```bash
sudo cp home-server.service /etc/systemd/system/home-server.service
sudo systemctl daemon-reload
sudo systemctl enable --now home-server
```

Check status and logs:

```bash
sudo systemctl status home-server
journalctl -u home-server -f
```

## API Reference

All responses except `GET /house.jpg` include `Cache-Control: no-store`. Errors return `{"ok": false, "error": "..."}` with an appropriate HTTP status code.

| Method & Path | Parameters | Description |
| --- | --- | --- |
| `GET /` | — | Serves the web UI with initial relay states embedded |
| `GET /house.jpg` | — | Serves `static/house.jpg` |
| `GET /api/relays` | — | Returns current states: `{"ok": true, "relays": {"1": 0, ...}}` |
| `POST /api/relays/<channel>/<state>` | `channel`: `1–4`, `state`: `0\|1` | Sets a single relay channel; turning off cancels its timer (`502` if no ACK) |
| `POST /api/relays/all/<state>` | `state`: `0\|1` | Sets all relay channels; turning off cancels all timers (`502` if no ACK) |
| `GET /api/sensor` | — | Returns latest sensor reading (`valid`, `temp`, `hum`, `age_s`, `stale_after_s`) |
| `GET /api/schedules` | — | Returns clock status, `rules`, `max` (`16`), and active `timers` |
| `POST /api/schedules` | Form: `id`, `name`, `ch`, `on`, `off`, `days`, `once`, `en` | Creates or updates a schedule rule |
| `POST /api/schedules/active` | Form: `ids` (comma-separated) | Enables only the specified schedule IDs and pauses the rest |
| `DELETE /api/schedules/<rule_id>` | `rule_id`: int | Deletes a schedule rule |
| `POST /api/timers/<channel>/<seconds>` | `channel`: `1–4`, `seconds`: `0–86400` | Starts an auto-off timer (turns channel on if off), or cancels with `0` |
| `POST /api/time` | Form: `ntp` (`0\|1`), `epoch` (Unix seconds) | Toggles internet time sync detection and/or sets a manual clock offset |

### Schedule Form Fields (`POST /api/schedules`)

- `id`: Existing rule ID to edit, or omit / `0` to create a new rule.
- `name`: Printable ASCII label (max 15 chars, defaults to `"Schedule"`).
- `ch`: Comma-separated channel numbers (e.g., `2,3`).
- `on` / `off`: `HH:MM` (24-hour) or empty string; at least one is required and they must differ. If `off < on`, the schedule spans overnight.
- `days`: 7-bit bitmask with Monday = bit `0` (`1`) through Sunday = bit `6` (`64`), e.g., `127` = every day, `31` = weekdays, `96` = weekends.
- `once`: `1` to disable the rule automatically after running, `0` to repeat.
- `en`: `0` to save paused, otherwise enabled.

## WebSocket Events

Connect to `ws://<host>:<RELAY_PORT + 1>/`. Clients do not send messages; the server sends the three snapshots immediately on connect and pushes updates whenever state changes:

```json
{"t": "relays", "relays": {"1": 0, "2": 1, "3": 0, "4": 0}}
{"t": "sensor", "d": {"ok": true, "valid": true, "temp": 26.4, "hum": 68.2, "age_s": 4, "stale_after_s": 195}}
{"t": "sched",  "d": {"ok": true, "valid": true, "dow": 3, "lsec": 2300, "src": 1, "ntp": true, "epoch": 1798657106, "max": 16, "rules": [], "timers": []}}
```

Clock `src` values: `0` not set, `1` NTP synced (`/run/systemd/timesync/synchronized`), `2` manual offset / internet sync disabled, `3` restored clock without confirmed NTP sync.

## Persistence & Customization

- **State file:** `state.json` is written atomically (`state.json.tmp` → `fsync` → `os.replace`) and ignored by Git. If a file cannot be parsed on startup, it is moved aside to `state.json.bad`.
- **House photo & hotspots:** Replace `static/house.jpg` and adjust the `LIGHTS` array (`ch`, `name`, `where`, `spots`, `focus`, `lc`) near the start of the `<script>` block in [templates/index.html](templates/index.html) to match your layout and channel wiring.
