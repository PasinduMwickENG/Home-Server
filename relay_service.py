"""Relay states, auto-off timers, schedules and sensor readings (saved to disk)."""

import json
import os
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

MAX_RULES = 16
MIN_VALID_EPOCH = 1_700_000_000


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _parse_hm(text: str) -> int:
    """'' -> -1 (no event), 'HH:MM' -> minutes after midnight."""
    if not text:
        return -1
    if len(text) == 5 and text[2] == ":" and (text[:2] + text[3:]).isdecimal():
        h, m = int(text[:2]), int(text[3:])
        if h <= 23 and m <= 59:
            return h * 60 + m
    raise ApiError(400, "Time must be HH:MM")


def _parse_ints(text: str) -> set[int]:
    return {int(p) for p in text.split(",") if p.strip().isdecimal()}


class RelayService:
    def __init__(
        self,
        transmitter,
        state_file: str,
        relay_count: int = 4,
        timezone: str = "Asia/Colombo",
        sensor_stale_s: int = 195,
        publish=lambda kind, data: None,
    ) -> None:
        self._tx = transmitter
        self._file = state_file
        self._count = relay_count
        self._tz = ZoneInfo(timezone)
        self._stale_s = sensor_stale_s
        self._publish = publish
        self._lock = threading.RLock()
        self._states = {ch: 0 for ch in range(1, relay_count + 1)}
        self._timers: dict[int, dict] = {}  # ch -> {"end", "total"}
        self._rules: list[dict] = []
        self._next_id = 1
        self._ntp = True
        self._offset = 0.0  # set by "set clock from this device"
        self._queue: dict[int, dict] = {}  # scheduled commands, retried
        self._sensor = None  # (temp, hum, monotonic time)
        self._last_minute = None
        self._load()

    # ---------- persistence ----------
    def _load(self) -> None:
        try:
            with open(self._file, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            print(f"Could not read {self._file}: {exc}")
            os.replace(self._file, self._file + ".bad")
            return
        self._states.update({int(k): v for k, v in d.get("states", {}).items()})
        self._timers = {int(k): v for k, v in d.get("timers", {}).items()}
        self._rules = d.get("rules", [])
        self._next_id = d.get("next_id", 1)
        self._ntp = d.get("ntp", True)
        self._offset = d.get("offset", 0.0)

    def _save(self) -> None:
        data = {
            "states": self._states,
            "timers": self._timers,
            "rules": self._rules,
            "next_id": self._next_id,
            "ntp": self._ntp,
            "offset": self._offset,
        }
        tmp = self._file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._file)

    def _changed(self, relays: bool = False, sched: bool = False) -> None:
        self._save()
        if relays:
            self._publish("relays", self.get_states())
        if sched:
            self._publish("sched", self.schedule_snapshot())

    # ---------- clock ----------
    def now(self) -> float:
        return time.time() + self._offset

    def _clock_source(self, valid: bool) -> int:
        if not valid:
            return 0
        if not self._ntp or self._offset:
            return 2
        synced = os.path.exists("/run/systemd/timesync/synchronized")
        return 1 if synced else 3

    def set_time(self, form) -> None:
        if "ntp" not in form and "epoch" not in form:
            raise ApiError(400, "Nothing to change")
        with self._lock:
            if "epoch" in form:
                text = form["epoch"]
                epoch = int(text) if text.isdecimal() else 0
                if not MIN_VALID_EPOCH <= epoch <= 4_102_444_800:
                    raise ApiError(400, "Invalid time")
                self._offset = epoch - time.time()
            if "ntp" in form:
                on = form["ntp"] == "1"
                if on and not self._ntp:
                    self._offset = 0.0  # back to the Pi's own clock
                self._ntp = on
            self._changed(sched=True)

    # ---------- relays ----------
    def get_states(self) -> dict[int, int]:
        with self._lock:
            return dict(self._states)

    def _send(self, command: str) -> None:
        if not self._tx.send(command):
            raise ApiError(502, f"No ACK from Teensy for {command}")

    def set_channel(self, channel: int, state: int) -> None:
        if channel not in self._states or state not in (0, 1):
            raise ApiError(400, "Channel must be 1..4 and state must be 0 or 1")
        with self._lock:
            self._send(f"R{channel}:{state}")
            self._states[channel] = state
            cancelled = state == 0 and self._timers.pop(channel, None) is not None
            self._changed(relays=True, sched=cancelled)

    def set_all(self, state: int) -> None:
        if state not in (0, 1):
            raise ApiError(400, "State must be 0 or 1")
        with self._lock:
            self._send(f"ALL:{state}")
            self._states = dict.fromkeys(self._states, state)
            cancelled = state == 0 and bool(self._timers)
            if state == 0:
                self._timers.clear()
            self._changed(relays=True, sched=cancelled)

    # ---------- timers ----------
    def set_timer(self, channel: int, seconds: int) -> None:
        if channel not in self._states or seconds > 86400:
            raise ApiError(400, "Channel 1..4, up to 24 h")
        with self._lock:
            if seconds == 0:
                self._timers.pop(channel, None)
            else:
                if not self._states[channel]:  # a timer means "on for X"
                    self.set_channel(channel, 1)
                self._timers[channel] = {"end": self.now() + seconds, "total": seconds}
            self._changed(sched=True)

    # ---------- schedules ----------
    def _find(self, rule_id: int):
        return next((r for r in self._rules if r["id"] == rule_id), None)

    def save_rule(self, form) -> int:
        def number(key):
            text = form.get(key, "")
            return int(text) if text.isdecimal() else 0

        on, off = _parse_hm(form.get("on", "")), _parse_hm(form.get("off", ""))
        channels = sorted(_parse_ints(form.get("ch", "")) & set(self._states))
        days = number("days") & 0x7F
        if not channels:
            raise ApiError(400, "Pick at least one light")
        if on < 0 and off < 0:
            raise ApiError(400, "Set an on time, an off time or both")
        if on == off:
            raise ApiError(400, "On and off times must differ")
        if not days:
            raise ApiError(400, "Pick at least one day")
        name = "".join(
            c for c in form.get("name", "") if " " <= c <= "~" and c not in '"\\<>&'
        )[:15] or "Schedule"

        with self._lock:
            rule_id = number("id")
            if rule_id:
                rule = self._find(rule_id)
                if rule is None:
                    raise ApiError(404, "Schedule not found")
            else:
                if len(self._rules) >= MAX_RULES:
                    raise ApiError(409, "Schedule limit reached")
                rule_id, self._next_id = self._next_id, self._next_id + 1
                rule = {"id": rule_id}
                self._rules.append(rule)
            rule.update(
                name=name, ch=channels, on=on, off=off, days=days,
                once=int(form.get("once") == "1"), en=int(form.get("en") != "0"),
            )
            self._changed(sched=True)
        return rule_id

    def delete_rule(self, rule_id: int) -> None:
        with self._lock:
            rule = self._find(rule_id)
            if rule is None:
                raise ApiError(404, "Schedule not found")
            self._rules.remove(rule)
            self._changed(sched=True)

    def set_active(self, ids_text: str) -> None:
        wanted = _parse_ints(ids_text)
        with self._lock:
            for rule in self._rules:
                rule["en"] = int(rule["id"] in wanted)
            self._changed(sched=True)

    def schedule_snapshot(self) -> dict:
        with self._lock:
            now = self.now()
            local = datetime.fromtimestamp(now, self._tz)
            valid = now > MIN_VALID_EPOCH
            return {
                "ok": True,
                "valid": valid,
                "dow": local.weekday(),
                "lsec": local.hour * 3600 + local.minute * 60 + local.second,
                "src": self._clock_source(valid),
                "ntp": self._ntp,
                "epoch": int(now) if valid else 0,
                "max": MAX_RULES,
                "rules": [dict(r) for r in self._rules],
                "timers": [
                    {"ch": ch, "rem": max(0, int(t["end"] - now)), "total": t["total"]}
                    for ch, t in sorted(self._timers.items())
                ],
            }

    # ---------- background work ----------
    def _queue_command(self, channel: int, state: int) -> None:
        self._queue[channel] = {"state": state, "tries": 0, "next": 0.0}

    def tick(self) -> None:
        """Fire due timers and schedules, then send at most one queued command."""
        with self._lock:
            now = self.now()
            for ch, timer in self._timers.items():
                if now >= timer["end"] and ch not in self._queue:
                    self._queue_command(ch, 0)
            if now > MIN_VALID_EPOCH and int(now // 60) != self._last_minute:
                self._last_minute = int(now // 60)
                self._run_rules(datetime.fromtimestamp(now, self._tz))
            self._run_queue()

    def _run_rules(self, local: datetime) -> None:
        minute = local.hour * 60 + local.minute
        today = local.weekday()  # Monday = 0
        changed = False
        for r in self._rules:
            if not r["en"]:
                continue
            overnight = 0 <= r["off"] < r["on"]
            if r["on"] == minute and r["days"] >> today & 1:
                for ch in r["ch"]:
                    self._queue_command(ch, 1)
                if r["off"] < 0 and r["once"]:
                    r["en"], changed = 0, True
            off_day = (today - 1) % 7 if overnight else today
            if r["off"] == minute and r["days"] >> off_day & 1:
                for ch in r["ch"]:
                    self._queue_command(ch, 0)
                if r["once"]:
                    r["en"], changed = 0, True
        if changed:
            self._changed(sched=True)

    def _run_queue(self) -> None:
        for ch, item in list(self._queue.items()):
            if time.monotonic() < item["next"]:
                continue
            try:
                self.set_channel(ch, item["state"])
                del self._queue[ch]
            except ApiError as exc:
                item["tries"] += 1
                item["next"] = time.monotonic() + 5
                if item["tries"] >= 6:
                    print(f"Giving up after 6 tries: {exc.message}")
                    del self._queue[ch]
                    if item["state"] == 0 and self._timers.pop(ch, None):
                        self._changed(sched=True)
            return

    # ---------- sensor ----------
    def poll_sensor(self) -> None:
        for temp, hum in self._tx.poll_sensor():
            self._sensor = (temp, hum, time.monotonic())
            self._publish("sensor", self.sensor_snapshot())

    def sensor_snapshot(self) -> dict:
        if self._sensor is None:
            return {"ok": True, "valid": False}
        temp, hum, at = self._sensor
        return {
            "ok": True, "valid": True,
            "temp": round(temp, 1), "hum": round(hum, 1),
            "age_s": int(time.monotonic() - at), "stale_after_s": self._stale_s,
        }

    def run_forever(self) -> None:
        next_tick = 0.0
        while True:
            try:
                self.poll_sensor()
                if time.monotonic() >= next_tick:
                    next_tick = time.monotonic() + 1
                    self.tick()
            except Exception as exc:  # keep schedules alive whatever happens
                print(f"Background error: {exc!r}")
            time.sleep(0.02)
