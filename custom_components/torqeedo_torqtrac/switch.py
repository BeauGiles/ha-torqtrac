"""Switches for the Bluetooth link and for recording its raw data."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_CONNECTION_ENABLED, CONF_RECORDING
from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracEntity

# The motor pushes its data and the switches have their own lock
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TorqtracConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device = entry.runtime_data
    async_add_entities(
        [TorqtracConnectionSwitch(device, entry), TorqtracRecordingSwitch(device, entry)]
    )


class TorqtracConnectionSwitch(TorqtracEntity, SwitchEntity):
    """On when Home Assistant may connect, whether or not the motor is in range."""

    _attr_translation_key = "bluetooth_connection"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, device: TorqtracDevice, entry: TorqtracConfigEntry) -> None:
        super().__init__(device, "bluetooth_connection")
        self._entry = entry

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self._device.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_enabled(False)

    async def _async_set_enabled(self, enabled: bool) -> None:
        # Saved in the entry so the choice survives a restart.
        self.hass.config_entries.async_update_entry(
            self._entry,
            options={**self._entry.options, CONF_CONNECTION_ENABLED: enabled},
        )
        await self._device.async_set_enabled(enabled)


class TorqtracRecordingSwitch(TorqtracEntity, SwitchEntity):
    """Saves every raw notification to a file for later analysis."""

    _attr_translation_key = "recording"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, device: TorqtracDevice, entry: TorqtracConfigEntry) -> None:
        super().__init__(device, "recording")
        self._entry = entry

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        return self._device.recorder.active

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._save(True)
        self._device.recorder.async_start()
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._save(False)
        await self._device.recorder.async_stop()
        self.async_write_ha_state()

    def _save(self, recording: bool) -> None:
        self.hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_RECORDING: recording}
        )
