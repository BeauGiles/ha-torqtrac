"""Optional recording of raw notifications, in the format tools/probe.py writes."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime
import gzip
import json
import logging
from pathlib import Path
import time
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import DOMAIN, RECORDING_FLUSH, RECORDING_MAX_BYTES

_LOGGER = logging.getLogger(__name__)


def recording_paths(hass: HomeAssistant, address: str) -> tuple[Path, Path]:
    """Return the older and the current file. Together they hold the recording."""
    name = address.replace(":", "").lower()
    folder = Path(hass.config.path(DOMAIN))
    return folder / f"{name}.old.jsonl", folder / f"{name}.jsonl"


def delete_recording(paths: tuple[Path, Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


class Recorder:
    """Buffers rows in memory and appends them to disk now and then."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self.hass = hass
        self.paths = recording_paths(hass, address)
        self.active = False
        self._rows: list[str] = []
        self._lock = asyncio.Lock()
        self._unsubs: list[CALLBACK_TYPE] = []

    @callback
    def async_start(self) -> None:
        if self.active:
            return
        self.active = True
        self._unsubs = [
            async_track_time_interval(self.hass, self._async_flush, RECORDING_FLUSH),
            self.hass.bus.async_listen(
                EVENT_HOMEASSISTANT_FINAL_WRITE, self._async_flush
            ),
        ]
        self.add("event", event="recording started")

    async def async_stop(self) -> None:
        if not self.active:
            return
        self.add("event", event="recording stopped")
        self.active = False
        for unsub in self._unsubs:
            unsub()
        self._unsubs = []
        await self._async_flush()

    @callback
    def add(self, kind: str, **fields: Any) -> None:
        if self.active:
            row = {"t": time.time(), "kind": kind, **fields}
            self._rows.append(json.dumps(row, separators=(",", ":")) + "\n")

    async def _async_flush(self, _now: datetime | Event | None = None) -> None:
        async with self._lock:
            if not self._rows:
                return
            text = "".join(self._rows)
            self._rows = []
            try:
                await self.hass.async_add_executor_job(self._write, text)
            except OSError as err:
                _LOGGER.warning("Could not save the TorqTrac recording: %s", err)

    def _write(self, text: str) -> None:
        old, current = self.paths
        current.parent.mkdir(exist_ok=True)
        if current.exists() and current.stat().st_size + len(text) > RECORDING_MAX_BYTES:
            current.replace(old)
        with current.open("a", encoding="utf-8") as file:
            file.write(text)

    async def async_export(self) -> dict[str, Any] | None:
        """Return the whole recording, compressed so that it fits in a download."""
        await self._async_flush()
        async with self._lock:
            return await self.hass.async_add_executor_job(self._export)

    def _export(self) -> dict[str, Any] | None:
        data = b"".join(path.read_bytes() for path in self.paths if path.exists())
        if not data:
            return None
        return {
            "rows": data.count(b"\n"),
            "jsonl_gzip_base64": base64.b64encode(gzip.compress(data)).decode(),
        }
