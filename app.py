from flask import Flask, jsonify, render_template_string
from config import RelayConfig
from relay_service import RelayService
from rf_transmitter import RadioTransmitter

PAGE_TEMPLATE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Teensy 3.2 Relay Controller</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --card-border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --on-bg: rgba(34, 197, 94, 0.16);
      --on-fg: #4ade80;
      --on-border: rgba(34, 197, 94, 0.4);
      --off-bg: rgba(148, 163, 184, 0.14);
      --off-fg: #cbd5e1;
      --off-border: rgba(148, 163, 184, 0.28);
      --accent: #38bdf8;
      --danger: #f87171;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      padding: 1.5rem 1rem 3rem;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
    }

    .container {
      max-width: 640px;
      margin: 0 auto;
    }

    header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 1rem;
      margin-bottom: 1.25rem;
    }

    h1 {
      margin: 0;
      font-size: 1.4rem;
      font-weight: 700;
      letter-spacing: -0.01em;
    }

    .subtitle {
      margin: 0.25rem 0 0;
      font-size: 0.875rem;
      color: var(--muted);
    }

    .status-banner {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.75rem;
      padding: 0.75rem 1rem;
      border-radius: 10px;
      background: var(--card);
      border: 1px solid var(--card-border);
      font-size: 0.875rem;
      margin-bottom: 1rem;
    }

    .status-banner.error {
      border-color: rgba(248, 113, 113, 0.55);
      color: var(--danger);
    }

    .status-banner.ok {
      border-color: var(--on-border);
      color: var(--on-fg);
    }

    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 0.6rem;
      margin-bottom: 1.25rem;
    }

    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 0.9rem;
    }

    .relay-card {
      background: var(--card);
      border: 1px solid var(--card-border);
      border-radius: 12px;
      padding: 1rem;
      display: flex;
      flex-direction: column;
      gap: 0.9rem;
      transition: border-color 0.15s ease, transform 0.15s ease;
    }

    .relay-card.is-on {
      border-color: var(--on-border);
    }

    .card-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
    }

    .relay-title {
      font-size: 1.05rem;
      font-weight: 600;
    }

    .badge {
      padding: 0.22rem 0.6rem;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      border: 1px solid transparent;
    }

    .badge.on {
      background: var(--on-bg);
      color: var(--on-fg);
      border-color: var(--on-border);
    }

    .badge.off {
      background: var(--off-bg);
      color: var(--off-fg);
      border-color: var(--off-border);
    }

    .btn-group {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 0.5rem;
    }

    button {
      appearance: none;
      border: 1px solid var(--card-border);
      background: #0f172a;
      color: var(--text);
      padding: 0.6rem 0.85rem;
      border-radius: 8px;
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
    }

    button:hover:not(:disabled) {
      border-color: var(--accent);
      background: #172554;
    }

    button:disabled {
      opacity: 0.5;
      cursor: not-allowed;
    }

    button.btn-on.active {
      background: var(--on-bg);
      border-color: var(--on-border);
      color: var(--on-fg);
    }

    button.btn-off.active {
      background: var(--off-bg);
      border-color: var(--off-border);
      color: var(--off-fg);
    }

    button.btn-ghost {
      background: transparent;
      color: var(--muted);
      font-size: 0.85rem;
      padding: 0.5rem 0.75rem;
    }

    button.btn-ghost:hover:not(:disabled) {
      color: var(--text);
      background: var(--card);
    }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Teensy 3.2 Relay Control</h1>
        <p class="subtitle">Raspberry Pi 3 &rarr; nRF24L01 (Ch 76) &rarr; 4-Channel Relay</p>
      </div>
      <button class="btn-ghost" id="refresh-btn" onclick="syncStates()">Sync State</button>
    </header>

    <div id="status-banner" class="status-banner" role="status" aria-live="polite">
      <span id="status-text">Ready — waiting for command</span>
      <span id="status-time" style="color: var(--muted); font-size: 0.8rem;"></span>
    </div>

    <div class="toolbar">
      <button id="all-on-btn" onclick="setAll(1)">All ON</button>
      <button id="all-off-btn" onclick="setAll(0)">All OFF</button>
    </div>

    <div class="grid">
      {% for ch in [1, 2, 3, 4] %}
      {% set is_on = states[ch] == 1 %}
      <section class="relay-card {{ 'is-on' if is_on else '' }}" id="card-{{ ch }}">
        <div class="card-top">
          <span class="relay-title">Relay {{ ch }}</span>
          <span class="badge {{ 'on' if is_on else 'off' }}" id="badge-{{ ch }}">
            {{ "ON" if is_on else "OFF" }}
          </span>
        </div>
        <div class="btn-group">
          <button
            class="btn-on {{ 'active' if is_on else '' }}"
            id="btn-on-{{ ch }}"
            onclick="setChannel({{ ch }}, 1)">
            Turn ON
          </button>
          <button
            class="btn-off {{ 'active' if not is_on else '' }}"
            id="btn-off-{{ ch }}"
            onclick="setChannel({{ ch }}, 0)">
            Turn OFF
          </button>
        </div>
      </section>
      {% endfor %}
    </div>
  </div>

  <script>
    let busy = false;

    function formatNow() {
      return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }

    function setBanner(message, kind = "") {
      const banner = document.getElementById("status-banner");
      const text = document.getElementById("status-text");
      const timeEl = document.getElementById("status-time");
      banner.className = "status-banner" + (kind ? ` ${kind}` : "");
      text.textContent = message;
      timeEl.textContent = formatNow();
    }

    function setBusy(isBusy) {
      busy = isBusy;
      document.querySelectorAll("button").forEach((btn) => {
        btn.disabled = isBusy;
      });
    }

    function renderChannel(ch, state) {
      const on = Number(state) === 1;
      const card = document.getElementById(`card-${ch}`);
      const badge = document.getElementById(`badge-${ch}`);
      const btnOn = document.getElementById(`btn-on-${ch}`);
      const btnOff = document.getElementById(`btn-off-${ch}`);

      card.classList.toggle("is-on", on);
      badge.className = `badge ${on ? "on" : "off"}`;
      badge.textContent = on ? "ON" : "OFF";
      btnOn.classList.toggle("active", on);
      btnOff.classList.toggle("active", !on);
    }

    async function setChannel(ch, state) {
      if (busy) return;
      setBusy(true);
      setBanner(`Sending R${ch}:${state} via nRF24L01...`);
      try {
        const res = await fetch(`/api/relays/${ch}/${state}`, { method: "POST" });
        const data = await res.json();
        if (res.ok && data.ok) {
          renderChannel(ch, state);
          setBanner(`Relay ${ch} switched ${state ? "ON" : "OFF"}`, "ok");
        } else {
          setBanner(data.error || `Failed to set Relay ${ch}`, "error");
        }
      } catch (err) {
        setBanner("Network error reaching Raspberry Pi server", "error");
      } finally {
        setBusy(false);
      }
    }

    async function setAll(state) {
      if (busy) return;
      setBusy(true);
      setBanner(`Sending ALL:${state} via nRF24L01...`);
      try {
        const res = await fetch(`/api/relays/all/${state}`, { method: "POST" });
        const data = await res.json();
        if (res.ok && data.ok) {
          for (let ch = 1; ch <= 4; ch++) {
            renderChannel(ch, data.relays ? data.relays[ch] : state);
          }
          setBanner(`All relays switched ${state ? "ON" : "OFF"}`, "ok");
        } else {
          setBanner(data.error || "Bulk command failed", "error");
        }
      } catch (err) {
        setBanner("Network error reaching Raspberry Pi server", "error");
      } finally {
        setBusy(false);
      }
    }

    async function syncStates() {
      if (busy) return;
      setBusy(true);
      try {
        const res = await fetch("/api/relays");
        const data = await res.json();
        if (res.ok && data.ok && data.relays) {
          Object.entries(data.relays).forEach(([ch, st]) => renderChannel(ch, st));
          setBanner("Relay states synced from server", "ok");
        } else {
          setBanner("Could not sync relay states", "error");
        }
      } catch (err) {
        setBanner("Network error syncing state", "error");
      } finally {
        setBusy(false);
      }
    }
  </script>
</body>
</html>
"""


def create_app(
    config: RelayConfig | None = None,
    relay_service: RelayService | None = None,
) -> Flask:
    cfg = config or RelayConfig()
    if relay_service is None:
        transmitter = RadioTransmitter(
            ce_pin=cfg.ce_pin,
            csn_pin=cfg.csn_pin,
            channel=cfg.channel,
            pipe_address=cfg.pipe_address,
            max_retries=cfg.max_retries,
            retry_delay_s=cfg.retry_delay_s,
        )
        service = RelayService(transmitter=transmitter, relay_count=cfg.relay_count)
    else:
        service = relay_service

    app = Flask(__name__)

    @app.get("/")
    def index():
        return render_template_string(PAGE_TEMPLATE, states=service.get_states())

    @app.get("/api/relays")
    def get_relays():
        return jsonify({"ok": True, "relays": service.get_states()})

    @app.post("/api/relays/<int:channel>/<int:state>")
    def control_channel(channel: int, state: int):
        ok, message = service.set_channel(channel, state)
        if not ok:
            status = 400 if "must be" in message else 502
            return jsonify({"ok": False, "error": message}), status
        return jsonify({"ok": True, "channel": channel, "state": state})

    @app.post("/api/relays/all/<int:state>")
    def control_all(state: int):
        ok, message = service.set_all(state)
        if not ok:
            status = 400 if "must be" in message else 502
            return jsonify({"ok": False, "error": message}), status
        return jsonify({"ok": True, "state": state, "relays": service.get_states()})

    return app


if __name__ == "__main__":
    cfg = RelayConfig()
    flask_app = create_app(config=cfg)
    flask_app.run(host=cfg.host, port=cfg.port, threaded=True)
