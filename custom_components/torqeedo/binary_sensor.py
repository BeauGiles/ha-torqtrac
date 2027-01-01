"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracEntity, TorqtracReadingEntity
from .protocol import TorqtracData

# The motor pushes its data and the switches have their own lock
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class TorqtracBinaryDescription(BinarySensorEntityDescription):
    value_fn: Callable[[TorqtracData], bool]
    kept: bool = False  # stays on show while the motor is away


BINARY_SENSORS: tuple[TorqtracBinaryDescription, ...] = (
    TorqtracBinaryDescription(
        key="charging",
        device_class=BinarySensorDeviceClass.BATTERY_CHARGING,
        value_fn=lambda d: d.charging,
    ),
    TorqtracBinaryDescription(
        key="motor_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        value_fn=lambda d: d.motor_running,
    ),
    TorqtracBinaryDescription(
        key="problem",
        kept=True,
        device_class=BinarySensorDeviceClass.PROBLEM,
        value_fn=lambda d: d.error_raw != 0,
    ),
    TorqtracBinaryDescription(
        key="battery_info_missing",
        kept=True,
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.battery_info_missing,
    ),
    TorqtracBinaryDescription(
        key="setup_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.setup_mode,
    ),
    TorqtracBinaryDescription(
        key="gps_searching",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.gps_searching,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: TorqtracConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device = entry.runtime_data
    async_add_entities(
        [
            *(TorqtracBinary(device, desc) for desc in BINARY_SENSORS),
            TorqtracNotHeardSensor(device),
            TorqtracStorageSensor(device),
        ]
    )


class TorqtracBinary(TorqtracReadingEntity, BinarySensorEntity):
    entity_description: TorqtracBinaryDescription

    def __init__(self, device: TorqtracDevice, description: TorqtracBinaryDescription) -> None:
        super().__init__(device, description.key, description.kept)
        self.entity_description = description
        self._attr_translation_key = description.key

    def _read(self) -> bool | None:
        data = self._device.data
        return None if data is None else self.entity_description.value_fn(data)

    @property
    def is_on(self) -> bool | None:
        return self._value


class TorqtracWarningSensor(TorqtracEntity, BinarySensorEntity):
    """Worked out from what has been received, so there even while the motor is away."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, device: TorqtracDevice, key: str) -> None:
        super().__init__(device, key)
        self._attr_translation_key = key

    @property
    def available(self) -> bool:
        return True


class TorqtracNotHeardSensor(TorqtracWarningSensor):
    def __init__(self, device: TorqtracDevice) -> None:
        super().__init__(device, "not_heard")

    @property
    def is_on(self) -> bool:
        return self._device.not_heard

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"last_heard": self._device.outings.heard}


class TorqtracStorageSensor(TorqtracWarningSensor):
    def __init__(self, device: TorqtracDevice) -> None:
        super().__init__(device, "storage_warning")

    @property
    def is_on(self) -> bool | None:
        if self._device.outings.battery is None:
            return None
        return self._device.storage_problem is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        log = self._device.outings
        return {
            "reason": self._device.storage_problem,
            "battery": log.battery,
            "voltage": log.volts,
            "reading_at": log.heard,
        }
