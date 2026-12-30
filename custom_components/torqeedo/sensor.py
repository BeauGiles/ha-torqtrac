"""Sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfLength,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .advice import ERROR_ADVICE
from .const import STATUSES
from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracEntity
from .protocol import TorqtracData

# The motor pushes its data and the switches have their own lock
PARALLEL_UPDATES = 0

# Data arrives many times a minute. Recording each time would fill the database.
LAST_DATA_STEP = timedelta(seconds=60)


@dataclass(frozen=True, kw_only=True)
class TorqtracSensorDescription(SensorEntityDescription):
    value_fn: Callable[[TorqtracData], Any]
    attributes_fn: Callable[[TorqtracData], dict[str, Any]] | None = None


# Codes the official app has a message for. The texts are in strings.json.
ERROR_CODES = (
    2, 3, 4, 5, 6, 7, 8, 21, 22, 23, 30, 32,
    33, 41, 42, 43, 45, 46, 48, 70, 71, 72, 73, 74,
    75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85,
)


def _error_key(code: int) -> str:
    if code == 0:
        return "none"
    return f"code_{code}" if code in ERROR_CODES else "other"


SENSORS: tuple[TorqtracSensorDescription, ...] = (
    TorqtracSensorDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.battery_percent,
    ),
    # voltage/current scaling is INFERRED (0.01 V / 0.1 A) - verify on real hardware
    TorqtracSensorDescription(
        key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d.voltage,
    ),
    TorqtracSensorDescription(
        key="current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.current,
    ),
    TorqtracSensorDescription(
        key="power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.power_w,
    ),
    # INFERRED from a capture - compare with the motor's display
    TorqtracSensorDescription(
        key="motor_rpm",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.motor_rpm,
    ),
    TorqtracSensorDescription(
        key="speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KNOTS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.speed_knots,
    ),
    TorqtracSensorDescription(
        key="range",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.NAUTICAL_MILES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.range_nm,
    ),
    TorqtracSensorDescription(
        key="range_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.range_minutes,
    ),
    TorqtracSensorDescription(
        key="error_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.error_code,
    ),
    TorqtracSensorDescription(
        key="error",
        device_class=SensorDeviceClass.ENUM,
        options=["none", *(f"code_{c}" for c in ERROR_CODES), "other"],
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _error_key(d.error_code),
        attributes_fn=lambda d: {
            "what_to_do": ERROR_ADVICE.get(d.error_code),
            "raw_value": f"0x{d.error_raw:02X}",
        },
    ),
    TorqtracSensorDescription(
        key="raw_frame",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.raw.hex(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: TorqtracConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device = entry.runtime_data
    async_add_entities(
        [
            TorqtracStatusSensor(device),
            TorqtracLastDataSensor(device),
            *(TorqtracSensor(device, d) for d in SENSORS),
        ]
    )


class TorqtracStatusSensor(TorqtracEntity, SensorEntity):
    """Says why there is no data, so it stays available without a connection."""

    _attr_translation_key = "connection_status"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_options = STATUSES

    def __init__(self, device: TorqtracDevice) -> None:
        super().__init__(device, "connection_status")

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> str:
        return self._device.status


class TorqtracLastDataSensor(TorqtracEntity, RestoreSensor):
    """When the motor last sent a reading. Stays available, and survives a restart."""

    _attr_translation_key = "last_data"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, device: TorqtracDevice) -> None:
        super().__init__(device, "last_data")
        self._shown: datetime | None = None

    async def async_added_to_hass(self) -> None:
        last = await self.async_get_last_sensor_data()
        if last and isinstance(last.native_value, datetime):
            self._shown = last.native_value
        await super().async_added_to_hass()

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> datetime | None:
        latest = self._device.last_data
        # Once the link is gone, show exactly when the last reading came.
        if latest and (
            self._shown is None
            or not self._device.connected
            or latest - self._shown >= LAST_DATA_STEP
        ):
            self._shown = latest
        return self._shown


class TorqtracSensor(TorqtracEntity, SensorEntity):
    entity_description: TorqtracSensorDescription

    def __init__(self, device: TorqtracDevice, description: TorqtracSensorDescription) -> None:
        super().__init__(device, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def native_value(self):
        data = self._device.data
        return None if data is None else self.entity_description.value_fn(data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        data = self._device.data
        if data is None or self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(data)
