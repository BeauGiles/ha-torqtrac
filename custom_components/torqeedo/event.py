"""An event when an outing is over, with its summary."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .device import TorqtracConfigEntry, TorqtracDevice
from .entity import TorqtracEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: TorqtracConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([TorqtracOutingEvent(entry.runtime_data)])


class TorqtracOutingEvent(TorqtracEntity, EventEntity):
    _attr_translation_key = "outing"
    _attr_event_types = ["finished"]

    def __init__(self, device: TorqtracDevice) -> None:
        super().__init__(device, "outing")

    @property
    def available(self) -> bool:
        return True

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._device.outing_signal, self._finished
            )
        )

    @callback
    def _finished(self, summary: dict[str, Any]) -> None:
        self._trigger_event("finished", summary)
        self.async_write_ha_state()
