"""Sums up each outing from the messages the motor sends, and keeps running totals.

An outing starts when the motor first runs and ends when it has not run for a set time.
Only what was received is counted.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    OUTING_MAX_GAP,
    OUTING_MIN_KNOTS,
    OUTING_MIN_RUNNING,
    OUTING_STORAGE_VERSION,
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
    running: float = 0.0  # seconds
    incomplete: bool = False  # messages were missed part way through

    @property
    def battery_used(self) -> int | None:
        if self.battery_start is None or self.battery_end is None:
            return None
        return self.battery_start - self.battery_end


class OutingLog:
    """The outing under way, the last finished one and the lifetime totals."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, OUTING_STORAGE_VERSION, storage_key(address)
        )
        self.current: Outing | None = None
        self.last: Outing | None = None
        self.energy = 0.0  # Wh
        self.distance = 0.0  # nautical miles
        self.running = 0.0  # seconds
        self._previous: datetime | None = None
        self._dirty = False

    async def async_load(self) -> None:
        saved = await self._store.async_load()
        if not saved:
            return
        self.current = Outing(**saved["current"]) if saved["current"] else None
        self.last = Outing(**saved["last"]) if saved["last"] else None
        self.energy = saved["energy"]
        self.distance = saved["distance"]
        self.running = saved["running"]
        if self.current:
            self.current.incomplete = True  # messages were missed while not loaded

    async def async_save(self) -> None:
        if not self._dirty:
            return
        self._dirty = False
        await self._store.async_save(
            {
                "current": asdict(self.current) if self.current else None,
                "last": asdict(self.last) if self.last else None,
                "energy": self.energy,
                "distance": self.distance,
                "running": self.running,
            }
        )

    def add(self, data: TorqtracData, now: datetime) -> None:
        """Count one message."""
        previous, self._previous = self._previous, now
        outing = self.current
        if outing is None:
            if not data.motor_running:
                return
            outing = self.current = Outing(start=now.isoformat(), end=now.isoformat())
            previous = None  # the time before the motor started is not part of it
        seconds = (now - previous).total_seconds() if previous else 0.0
        if seconds > OUTING_MAX_GAP:
            outing.incomplete = True
            seconds = 0.0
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
        energy = max(data.power_w, 0) * seconds / 3600
        outing.energy += energy
        self.energy += energy
        if data.motor_running:
            outing.end = now.isoformat()
            outing.running += seconds
            self.running += seconds

    def add_peak(self, power: int) -> None:
        """Take the peak from averaged readings, as single messages jump about."""
        if self.current:
            self.current.peak_power = max(self.current.peak_power, power)

    def check(self, now: datetime, minutes: int) -> bool:
        """Finish the outing if the motor has not run for long enough."""
        if self.current is None:
            return False
        end = dt_util.parse_datetime(self.current.end)
        if now - end < timedelta(minutes=minutes):
            return False
        if self.current.running >= OUTING_MIN_RUNNING:
            self.last = self.current
        self.current = None
        self._dirty = True
        return True


def storage_key(address: str) -> str:
    return f"{DOMAIN}.{address.replace(':', '').lower()}"
