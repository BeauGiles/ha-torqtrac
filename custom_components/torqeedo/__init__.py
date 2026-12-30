"""Torqeedo TorqTrac integration."""

from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS, CONF_NAME, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_CONNECTION_ENABLED, CONF_RECORDING
from .device import TorqtracConfigEntry, TorqtracDevice
from .recorder import delete_recording, recording_paths

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> bool:
    device = TorqtracDevice(
        hass,
        entry.entry_id,
        entry.data[CONF_ADDRESS],
        entry.data.get(CONF_NAME) or "Torqeedo",
    )
    entry.runtime_data = device
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entry.options.get(CONF_RECORDING, False):
        device.recorder.async_start()
    await device.async_set_enabled(entry.options.get(CONF_CONNECTION_ENABLED, True))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> bool:
    device = entry.runtime_data
    await device.async_stop()
    await device.recorder.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> None:
    await hass.async_add_executor_job(
        delete_recording, recording_paths(hass, entry.data[CONF_ADDRESS])
    )
    # Home Assistant only does this itself for motors that it discovered
    bluetooth.async_rediscover_address(hass, entry.data[CONF_ADDRESS])
