"""Base entity."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.restore_state import RestoredExtraData, RestoreEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .device import TorqtracDevice


class TorqtracEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, device: TorqtracDevice, key: str) -> None:
        self._device = device
        self._attr_unique_id = f"{device.address}_{key}"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._device.address)},
            connections={(CONNECTION_BLUETOOTH, self._device.address)},
            name=self._device.name,
            manufacturer=self._device.manufacturer or "Torqeedo",
            model=self._device.model,
        )

    @property
    def available(self) -> bool:
        return self._device.available

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._device.signal, self._handle_update
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class TorqtracReadingEntity(TorqtracEntity, RestoreEntity):
    """A value read from the motor.

    With "kept" set, and the option on, the last value stays on show while the motor is
    away and survives a restart. Otherwise it is unavailable, as an old value would mislead.
    """

    _forget_unknown = False

    def __init__(self, device: TorqtracDevice, key: str, kept: bool) -> None:
        super().__init__(device, key)
        self._kept = kept
        self._last: Any = None
        self._last_attributes: dict[str, Any] = {}
        self._last_at: str | None = None

    def _read(self) -> Any:
        """The value in the latest message."""
        raise NotImplementedError

    def _read_attributes(self) -> dict[str, Any]:
        return {}

    @property
    def _live(self) -> bool:
        return self._device.available

    def _remember(self) -> None:
        if not (self._kept and self._live):
            return
        value = self._read()
        if value is not None or self._forget_unknown:
            self._last = value
            self._last_attributes = self._read_attributes()
            self._last_at = dt_util.utcnow().isoformat()

    async def async_added_to_hass(self) -> None:
        if self._kept and (saved := await self.async_get_last_extra_data()):
            stored = saved.as_dict()
            self._last = stored.get("value")
            self._last_attributes = stored.get("attributes") or {}
            self._last_at = stored.get("at")
        self._remember()
        await super().async_added_to_hass()

    @property
    def extra_restore_state_data(self) -> RestoredExtraData | None:
        if not self._kept:
            return None
        return RestoredExtraData(
            {"value": self._last, "attributes": self._last_attributes, "at": self._last_at}
        )

    @callback
    def _handle_update(self) -> None:
        self._remember()
        super()._handle_update()

    @property
    def available(self) -> bool:
        return self._live or (
            self._kept and self._device.keep_last and self._last is not None
        )

    @property
    def _value(self) -> Any:
        return self._read() if self._live else self._last

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._live:
            attributes = self._read_attributes()
            return {**attributes, "live": True} if self._kept else attributes or None
        if not self._kept:
            return None
        return {**self._last_attributes, "live": False, "last_reading_at": self._last_at}
