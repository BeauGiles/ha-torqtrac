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
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPower,
    UnitOfSpeed,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .advice import ERROR_ADVICE
from .const import STATUSES
from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracEntity, TorqtracReadingEntity
from .outing import Outing, OutingLog
from .protocol import TorqtracData

# The motor pushes its data and the switches have their own lock
PARALLEL_UPDATES = 0

# Data arrives many times a minute. Recording each time would fill the database.
LAST_DATA_STEP = timedelta(seconds=60)


@dataclass(frozen=True, kw_only=True)
class TorqtracSensorDescription(SensorEntityDescription):
    value_fn: Callable[[TorqtracData], Any]
    attributes_fn: Callable[[TorqtracData], dict[str, Any]] | None = None
    kept: bool = False  # stays on show while the motor is away
    forget_unknown: bool = False  # an unknown value replaces the kept one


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
        kept=True,
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.battery_percent,
    ),
    # voltage/current scaling is INFERRED (0.01 V / 0.1 A) - verify on real hardware
    TorqtracSensorDescription(
        key="voltage",
        kept=True,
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
        kept=True,
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.NAUTICAL_MILES,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: d.range_nm,
    ),
    TorqtracSensorDescription(
        key="range_time",
        kept=True,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.range_minutes,
    ),
    TorqtracSensorDescription(
        key="error_code",
        forget_unknown=True,
        kept=True,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.error_code,
    ),
    TorqtracSensorDescription(
        key="error",
        kept=True,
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
            *(TorqtracLogSensor(device, d) for d in LOG_SENSORS),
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


class TorqtracSensor(TorqtracReadingEntity, SensorEntity):
    entity_description: TorqtracSensorDescription

    def __init__(self, device: TorqtracDevice, description: TorqtracSensorDescription) -> None:
        super().__init__(device, description.key, description.kept)
        self.entity_description = description
        self._attr_translation_key = description.key
        self._forget_unknown = description.forget_unknown

    def _read(self) -> Any:
        data = self._device.data
        return None if data is None else self.entity_description.value_fn(data)

    def _read_attributes(self) -> dict[str, Any]:
        data = self._device.data
        if data is None or self.entity_description.attributes_fn is None:
            return {}
        return self.entity_description.attributes_fn(data)

    @property
    def native_value(self):
        return self._value


@dataclass(frozen=True, kw_only=True)
class TorqtracLogDescription(SensorEntityDescription):
    value_fn: Callable[[OutingLog], Any]
    attributes_fn: Callable[[OutingLog], dict[str, Any] | None] | None = None


def _last(value_fn: Callable[[Outing], Any]) -> Callable[[OutingLog], Any]:
    return lambda log: None if log.last is None else value_fn(log.last)


LOG_SENSORS: tuple[TorqtracLogDescription, ...] = (
    TorqtracLogDescription(
        key="last_outing_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last(lambda o: dt_util.parse_datetime(o.start)),
    ),
    TorqtracLogDescription(
        key="last_outing_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_last(lambda o: dt_util.parse_datetime(o.end)),
    ),
    TorqtracLogDescription(
        key="last_outing_battery_used",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_last(lambda o: o.battery_used),
    ),
    TorqtracLogDescription(
        key="last_outing_top_speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KNOTS,
        suggested_display_precision=1,
        value_fn=_last(lambda o: o.top_speed),
    ),
    TorqtracLogDescription(
        key="last_outing_peak_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=_last(lambda o: o.peak_power),
    ),
    TorqtracLogDescription(
        key="last_outing_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_display_precision=0,
        value_fn=_last(lambda o: o.energy),
    ),
    TorqtracLogDescription(
        key="last_outing_distance",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.NAUTICAL_MILES,
        suggested_display_precision=2,
        value_fn=_last(lambda o: o.distance),
    ),
    TorqtracLogDescription(
        key="last_outing_running_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=_last(lambda o: o.running / 60),
    ),
    TorqtracLogDescription(
        key="last_outing_average_speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KNOTS,
        suggested_display_precision=1,
        value_fn=_last(lambda o: o.average_speed),
    ),
    TorqtracLogDescription(
        key="last_outing_average_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value_fn=_last(lambda o: o.average_power),
    ),
    TorqtracLogDescription(
        key="last_outing_energy_per_distance",
        native_unit_of_measurement="Wh/nmi",
        suggested_display_precision=0,
        value_fn=_last(lambda o: o.energy_per_distance),
    ),
    TorqtracLogDescription(
        key="estimated_range",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.NAUTICAL_MILES,
        suggested_display_precision=1,
        value_fn=lambda log: log.estimated_range,
        attributes_fn=lambda log: {"outings_used": len(log.learned)},
    ),
    TorqtracLogDescription(
        key="battery_change",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda log: log.battery_change,
        attributes_fn=lambda log: (
            None
            if log.battery_change is None
            else {"since": log.last.end, "reading_at": log.heard}
        ),
    ),
    TorqtracLogDescription(
        key="usable_battery_energy",
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_display_precision=0,
        value_fn=lambda log: None if log.usable_energy is None else round(log.usable_energy),
        attributes_fn=lambda log: {"outings_used": len(log.capacities)},
    ),
    TorqtracLogDescription(
        key="total_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda log: round(log.energy, 1),
    ),
    TorqtracLogDescription(
        key="total_distance",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.NAUTICAL_MILES,
        suggested_display_precision=1,
        value_fn=lambda log: round(log.distance, 3),
    ),
    TorqtracLogDescription(
        key="total_running_time",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        value_fn=lambda log: round(log.running / 3600, 3),
    ),
)


class TorqtracLogSensor(TorqtracEntity, SensorEntity):
    """The last outing or a running total. Stays available while the motor is away."""

    entity_description: TorqtracLogDescription

    def __init__(self, device: TorqtracDevice, description: TorqtracLogDescription) -> None:
        super().__init__(device, description.key)
        self.entity_description = description
        self._attr_translation_key = description.key

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self):
        return self.entity_description.value_fn(self._device.outings)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attributes_fn:
            return self.entity_description.attributes_fn(self._device.outings)
        last = self._device.outings.last
        if last is None or not self.entity_description.key.startswith("last_outing"):
            return None
        return {
            "incomplete": last.incomplete,
            "battery_start": last.battery_start,
            "battery_end": last.battery_end,
        }
