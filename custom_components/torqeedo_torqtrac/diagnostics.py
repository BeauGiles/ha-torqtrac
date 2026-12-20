"""Diagnostics download."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from .device import TorqtracConfigEntry


def _free_slots(scanner: Any) -> int | None:
    """Connections an adapter or proxy has left. None if it does not say."""
    get_allocations = getattr(scanner, "get_allocations", None)
    allocations = get_allocations() if get_allocations else None
    return allocations.free if allocations else None


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TorqtracConfigEntry
) -> dict[str, Any]:
    """The Bluetooth address and adapter names are left out on purpose."""
    device = entry.runtime_data
    seen_by = bluetooth.async_scanner_devices_by_address(
        hass, device.address, connectable=False
    )
    return {
        "options": dict(entry.options),
        "connection": {
            "status": device.status,
            "last_error": device.last_error,
            "seconds_since_last_message": (
                round(time.monotonic() - device.last_update, 1) if device.data else None
            ),
            "manufacturer": device.manufacturer,
            "model": device.model,
        },
        "heard_by": [
            {
                "can_connect": s.scanner.connectable,
                "rssi": s.advertisement.rssi,
                "free_slots": _free_slots(s.scanner),
            }
            for s in seen_by
        ],
        "last_frame": device.data.raw.hex() if device.data else None,
        "recent_notifications": list(device.recent),
        "recording": await device.recorder.async_export(),
    }
