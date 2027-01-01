"""Torqeedo TorqTrac integration."""

from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import CONF_CONNECTION_ENABLED, CONF_RECORDING, OUTING_STORAGE_VERSION
from .device import TorqtracConfigEntry, TorqtracDevice
from .outing import storage_key
from .recorder import delete_recording, recording_paths

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.EVENT]


async def async_setup_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> bool:
    device = TorqtracDevice(
        hass,
        entry.entry_id,
        entry.data[CONF_ADDRESS],
        entry.data.get(CONF_NAME) or "Torqeedo",
    )
    entry.runtime_data = device
    await device.outings.async_load()
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # After the platforms, so that an outing that is already over reaches the event
    await device.async_start_outings()
    if entry.options.get(CONF_RECORDING, False):
        device.recorder.async_start()
    await device.async_set_enabled(entry.options.get(CONF_CONNECTION_ENABLED, True))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: TorqtracConfigEntry) -> None:
    """Show a changed option at once. The switches save options too, so do not reload."""
    entry.runtime_data.notify()


async def async_unload_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> bool:
    device = entry.runtime_data
    await device.async_stop()
    await device.recorder.async_stop()
    await device.async_stop_outings()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: TorqtracConfigEntry) -> None:
    await hass.async_add_executor_job(
        delete_recording, recording_paths(hass, entry.data[CONF_ADDRESS])
    )
    await Store(
        hass, OUTING_STORAGE_VERSION, storage_key(entry.data[CONF_ADDRESS])
    ).async_remove()
    # Home Assistant only does this itself for motors that it discovered
    bluetooth.async_rediscover_address(hass, entry.data[CONF_ADDRESS])
