"""Config flow."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_ADDRESS, CONF_NAME
from homeassistant.core import callback

from .const import (
    CONF_KEEP_LAST,
    CONF_OUTING_END,
    CONF_QUIET_DAYS,
    CONF_STORAGE_HIGH,
    CONF_STORAGE_LOW,
    CONF_STORAGE_WEEKS,
    DEFAULT_KEEP_LAST,
    DEFAULT_OUTING_END,
    DEFAULT_QUIET_DAYS,
    DEFAULT_STORAGE_HIGH,
    DEFAULT_STORAGE_LOW,
    DEFAULT_STORAGE_WEEKS,
    DOMAIN,
)
from .protocol import SERVICE_UUID


def _is_torqtrac(info: BluetoothServiceInfoBleak) -> bool:
    return SERVICE_UUID in (u.lower() for u in info.service_uuids) or (
        info.name or ""
    ).startswith("Torq")


def _number(low: int, high: int) -> vol.All:
    return vol.All(vol.Coerce(int), vol.Range(min=low, max=high))


class TorqtracConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None
        self._found: dict[str, BluetoothServiceInfoBleak] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TorqtracOptionsFlow:
        return TorqtracOptionsFlow(config_entry)

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_bluetooth_confirm()

    async def async_step_bluetooth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._discovery
        if user_input is not None:
            return self.async_create_entry(
                title=self._discovery.name,
                data={CONF_ADDRESS: self._discovery.address, CONF_NAME: self._discovery.name},
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": self._discovery.name},
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            address = user_input[CONF_ADDRESS]
            await self.async_set_unique_id(address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            info = self._found[address]
            return self.async_create_entry(
                title=info.name, data={CONF_ADDRESS: address, CONF_NAME: info.name}
            )

        configured = self._async_current_ids()
        self._found = {
            i.address: i
            for i in async_discovered_service_info(self.hass, connectable=True)
            if i.address not in configured and _is_torqtrac(i)
        }
        if not self._found:
            listen_only = any(
                i.address not in configured and _is_torqtrac(i)
                for i in async_discovered_service_info(self.hass, connectable=False)
            )
            return self.async_abort(
                reason="listen_only" if listen_only else "no_devices_found"
            )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_ADDRESS): vol.In(
                        {a: f"{i.name} ({a})" for a, i in self._found.items()}
                    )
                }
            ),
        )


class TorqtracOptionsFlow(OptionsFlow):
    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry  # self.config_entry is not there on older releases

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        options = self._entry.options
        if user_input is not None:
            # Keep the choices the switches saved
            return self.async_create_entry(data={**options, **user_input})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(key, default=options.get(key, default)): check
                    for key, default, check in (
                        (CONF_KEEP_LAST, DEFAULT_KEEP_LAST, bool),
                        (CONF_OUTING_END, DEFAULT_OUTING_END, _number(1, 480)),
                        (CONF_QUIET_DAYS, DEFAULT_QUIET_DAYS, _number(0, 365)),
                        (CONF_STORAGE_LOW, DEFAULT_STORAGE_LOW, _number(0, 100)),
                        (CONF_STORAGE_HIGH, DEFAULT_STORAGE_HIGH, _number(0, 100)),
                        (CONF_STORAGE_WEEKS, DEFAULT_STORAGE_WEEKS, _number(1, 52)),
                    )
                }
            ),
        )
