"""Switch that releases the Bluetooth link so the phone app can use it."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_CONNECTION_ENABLED, DOMAIN
from .device import TorqtracDevice
from .entity import TorqtracEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    device: TorqtracDevice = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([TorqtracConnectionSwitch(device, entry)])


class TorqtracConnectionSwitch(TorqtracEntity, SwitchEntity):
    """On when Home Assistant may connect, whether or not the motor is in range."""

    _attr_translation_key = "bluetooth_connection"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, device: TorqtracDevice, entry: ConfigEntry) -> None:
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
