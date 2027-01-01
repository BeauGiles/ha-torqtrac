"""Binary sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracReadingEntity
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
    async_add_entities(TorqtracBinary(device, desc) for desc in BINARY_SENSORS)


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
