"""Sums up each outing from the messages the motor sends, and remembers what they show.

An outing starts when the motor first runs and ends when it has not run for a set time.
Only what was received is counted.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    HEALTH_MIN_USED,
    HEALTH_OUTINGS,
    LOW_VOLTS,
    OUTING_MAX_GAP,
    OUTING_MIN_KNOTS,
    OUTING_MIN_RUNNING,
    OUTING_STORAGE_VERSION,
    RANGE_MIN_DISTANCE,
    RANGE_MIN_USED,
    RANGE_OUTINGS,
    SAVE_HEARD_EVERY,
)
from .protocol import TorqtracData


@dataclass
class Outing:
    start: str
    end: str  # the last time the motor was running
    battery_start: int | None = None
    battery_end: int | None = None
    top_speed: float | None = None  # knots
    peak_power: int = 0  # W
    energy: float = 0.0  # Wh
    distance: float = 0.0  # nautical miles
    motor_distance: float = 0.0  # the part covered with the motor running
    running: float = 0.0  # seconds
    incomplete: bool = False  # messages were missed while the motor was running

    @property
    def battery_used(self) -> int | None:
        if self.battery_start is None or self.battery_end is None:
            return None
        return self.battery_start - self.battery_end

    @property
    def average_speed(self) -> float | None:
        """Knots under motor. Stops and sailing do not count."""
        if not self.running or not self.motor_distance:
            return None
        return self.motor_distance / (self.running / 3600)

    @property
    def average_power(self) -> float | None:
        return self.energy / (self.running / 3600) if self.running else None

    @property
    def energy_per_distance(self) -> float | None:
        """Wh per nautical mile under motor."""
        if self.motor_distance < RANGE_MIN_DISTANCE:
            return None
        return self.energy / self.motor_distance

    def summary(self) -> dict[str, Any]:
        """For the event, so that an automation has everything in one place."""

        def short(value: float | None, places: int = 1) -> float | None:
            return None if value is None else round(value, places)

        return {
            "start": self.start,
            "end": self.end,
            "battery_start": self.battery_start,
            "battery_end": self.battery_end,
            "battery_used": self.battery_used,
            "top_speed_knots": short(self.top_speed),
            "average_speed_knots": short(self.average_speed),
            "peak_power_w": self.peak_power,
            "average_power_w": short(self.average_power, 0),
            "energy_wh": short(self.energy, 0),
            "distance_nm": short(self.distance, 2),
            "energy_wh_per_nm": short(self.energy_per_distance, 0),
            "running_minutes": short(self.running / 60, 0),
            "incomplete": self.incomplete,
        }


class OutingLog:
    """The outing under way, the finished ones, lifetime totals and the last reading."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, OUTING_STORAGE_VERSION, storage_key(address)
        )
        self._reset()

    def _reset(self) -> None:
        self.current: Outing | None = None
        self.last: Outing | None = None
        self.energy = 0.0  # Wh
        self.distance = 0.0  # nautical miles
        self.running = 0.0  # seconds
        self.learned: list[list[float]] = []  # [distance, battery %] of recent outings
        self.capacities: list[float] = []  # usable Wh worked out from recent outings
        self.since: str | None = None  # when the log began
        self.heard: str | None = None  # the last message
        self.ran: str | None = None  # the last message with the motor running
        self.battery: int | None = None
        self.volts: float | None = None
        self._was_running = False
        self._previous: datetime | None = None
        self._saved_heard: datetime | None = None
        self._dirty = False

    async def async_load(self) -> None:
        saved = await self._store.async_load() or {}
        for name in ("energy", "distance", "running", "learned", "capacities",
                     "since", "heard", "ran", "battery", "volts"):
            if name in saved:
                setattr(self, name, saved[name])
        self.current = Outing(**saved["current"]) if saved.get("current") else None
        self.last = Outing(**saved["last"]) if saved.get("last") else None
        self._was_running = saved.get("was_running", False)
        if self.since is None:
            self.since = dt_util.utcnow().isoformat()
            self._dirty = True

    async def async_save(self, everything: bool = False) -> None:
        """Save if something changed. With "everything", the time last heard too."""
        if not (self._dirty or everything):
            return
        self._dirty = False
        await self._store.async_save(
            {
                "current": asdict(self.current) if self.current else None,
                "last": asdict(self.last) if self.last else None,
                "energy": self.energy,
                "distance": self.distance,
                "running": self.running,
                "learned": self.learned,
                "capacities": self.capacities,
                "since": self.since,
                "heard": self.heard,
                "ran": self.ran,
                "battery": self.battery,
                "volts": self.volts,
                "was_running": self._was_running,
            }
        )

    def _note_reading(self, data: TorqtracData, now: datetime) -> None:
        self.heard = now.isoformat()
        if self._saved_heard is None or now - self._saved_heard >= SAVE_HEARD_EVERY:
            self._saved_heard = now
            self._dirty = True
        if data.battery_percent is not None:
            if data.battery_percent != self.battery:
                self._dirty = True
            self.battery = data.battery_percent
        self.volts = data.voltage

    def add(self, data: TorqtracData, now: datetime) -> None:
        """Count one message."""
        self._note_reading(data, now)
        previous, self._previous = self._previous, now
        outing = self.current
        if outing is None:
            if not data.motor_running:
                self._was_running = False
                return
            outing = self.current = Outing(start=now.isoformat(), end=now.isoformat())
            previous = None  # the time before the motor started is not part of it
            self._was_running = False
        seconds = (now - previous).total_seconds() if previous else 0.0
        # Losing touch while stopped, such as switching off for lunch, loses nothing
        if self._was_running and (previous is None or seconds > OUTING_MAX_GAP):
            outing.incomplete = True
        if seconds > OUTING_MAX_GAP:
            seconds = 0.0
        self._was_running = data.motor_running
        self._dirty = True

        if data.battery_percent is not None:
            if outing.battery_start is None:
                outing.battery_start = data.battery_percent
            outing.battery_end = data.battery_percent
        if data.speed_knots is not None:
            outing.top_speed = max(outing.top_speed or 0.0, data.speed_knots)
            if data.speed_knots >= OUTING_MIN_KNOTS:
                miles = data.speed_knots * seconds / 3600
                outing.distance += miles
                self.distance += miles
                if data.motor_running:
                    outing.motor_distance += miles
        energy = max(data.power_w, 0) * seconds / 3600
        outing.energy += energy
        self.energy += energy
        if data.motor_running:
            outing.end = self.ran = now.isoformat()
            outing.running += seconds
            self.running += seconds

    def add_peak(self, power: int) -> None:
        """Take the peak from averaged readings, as single messages jump about."""
        if self.current:
            self.current.peak_power = max(self.current.peak_power, power)

    def check(self, now: datetime, minutes: int) -> Outing | None:
        """Finish the outing if the motor has not run for long enough.

        Returns it if it ran long enough to count.
        """
        if self.current is None:
            return None
        if now - dt_util.parse_datetime(self.current.end) < timedelta(minutes=minutes):
            return None
        outing, self.current = self.current, None
        self._dirty = True
        if outing.running < OUTING_MIN_RUNNING:
            return None
        self.last = outing
        self._learn(outing)
        return outing

    def _learn(self, outing: Outing) -> None:
        used = outing.battery_used
        if outing.incomplete or used is None:
            return
        if used >= RANGE_MIN_USED and outing.motor_distance >= RANGE_MIN_DISTANCE:
            self.learned = [*self.learned, [outing.motor_distance, used]][-RANGE_OUTINGS:]
        if used >= HEALTH_MIN_USED and outing.energy > 0:
            capacity = outing.energy * 100 / used
            self.capacities = [*self.capacities, capacity][-HEALTH_OUTINGS:]

    @property
    def estimated_range(self) -> float | None:
        """Nautical miles to an empty battery, going by past outings."""
        if self.battery is None or not self.learned:
            return None
        miles = sum(m for m, _ in self.learned)
        used = sum(u for _, u in self.learned)
        return self.battery * miles / used

    @property
    def usable_energy(self) -> float | None:
        return median(self.capacities) if self.capacities else None

    @property
    def battery_change(self) -> int | None:
        """Charge gained, or lost, since the last outing ended."""
        if self.current or not self.last:
            return None
        if self.battery is None or self.last.battery_end is None:
            return None
        return self.battery - self.last.battery_end

    def not_heard(self, now: datetime, days: int) -> bool:
        """True if nothing has arrived for this many days. 0 turns it off."""
        latest = self.heard or self.since
        if not days or latest is None:
            return False
        return now - dt_util.parse_datetime(latest) >= timedelta(days=days)

    def storage_problem(self, now: datetime, low: int, high: int, weeks: int) -> str | None:
        """"low" or "high" if the battery is at a level it should not be left at."""
        if self.current or self.battery is None:
            return None
        if self.battery < low or (self.volts is not None and self.volts < LOW_VOLTS):
            return "low"
        idle_from = self.ran or self.since
        if self.battery > high and idle_from:
            if now - dt_util.parse_datetime(idle_from) >= timedelta(weeks=weeks):
                return "high"
        return None


def storage_key(address: str) -> str:
    return f"{DOMAIN}.{address.replace(':', '').lower()}"
