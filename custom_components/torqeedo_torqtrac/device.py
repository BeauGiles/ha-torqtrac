"""BLE connection manager for a TorqTrac motor module."""

from __future__ import annotations

import asyncio
from collections import deque
import logging
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    RECONNECT_MAX,
    RECONNECT_MIN,
    SIGNAL_UPDATE,
    STALE_AFTER,
    STATUS_CONNECTED,
    STATUS_CONNECTING,
    STATUS_FAILED,
    STATUS_LISTEN_ONLY,
    STATUS_NOT_FOUND,
    STATUS_OFF,
)
from .protocol import (
    CHAR_DISPLAY_1,
    CHAR_DISPLAY_2,
    CHAR_MANUFACTURER,
    CHAR_MODEL,
    FrameAssembler,
    TorqtracData,
    parse_frame,
)
from .recorder import Recorder

_LOGGER = logging.getLogger(__name__)


class TorqtracDevice:
    """Holds a persistent notify subscription and the latest decoded frame."""

    def __init__(self, hass: HomeAssistant, address: str, name: str) -> None:
        self.hass = hass
        self.address = address
        self.name = name
        self.data: TorqtracData | None = None
        self.last_update: float = 0.0
        self.connected = False
        self.enabled = True
        self.status = STATUS_CONNECTING
        self.last_error: str | None = None
        self.recorder = Recorder(hass, address)
        self.recent: deque[dict[str, str]] = deque(maxlen=50)
        self.manufacturer: str | None = None
        self.model: str | None = None
        self._assembler = FrameAssembler()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._enable_lock = asyncio.Lock()
        self._signal = SIGNAL_UPDATE.format(address=address)

    @property
    def signal(self) -> str:
        return self._signal

    @property
    def available(self) -> bool:
        return (
            self.connected
            and self.data is not None
            and time.monotonic() - self.last_update < STALE_AFTER
        )

    async def async_set_enabled(self, enabled: bool) -> None:
        """Start connecting, or drop the link and leave the motor free."""
        async with self._enable_lock:
            self.enabled = enabled
            if enabled:
                self.status = STATUS_CONNECTING
                await self.async_start()
            else:
                await self.async_stop()
                self.status = STATUS_OFF
            self._notify()

    async def async_start(self) -> None:
        if self._task:
            return
        self._stop.clear()
        self._task = self.hass.async_create_background_task(
            self._run(), f"torqtrac {self.address}"
        )

    async def async_stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    # -- internals -----------------------------------------------------------

    def _notify(self) -> None:
        async_dispatcher_send(self.hass, self._signal)

    def _set_status(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self._notify()

    @callback
    def _on_notification(self, char, payload: bytearray) -> None:
        row = {"char": str(char.uuid), "hex": bytes(payload).hex()}
        self.recent.append(row)
        self.recorder.add("notify", **row)
        frame = self._assembler.feed(char.uuid, bytes(payload))
        if frame is None:
            return
        parsed = parse_frame(frame)
        if parsed is None:
            _LOGGER.debug("Dropped frame (short or bad CRC): %s", frame.hex())
            return
        self.data = parsed
        self.last_update = time.monotonic()
        self._notify()

    async def _run(self) -> None:
        delay = RECONNECT_MIN
        while not self._stop.is_set():
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                heard = bluetooth.async_address_present(
                    self.hass, self.address, connectable=False
                )
                self._set_status(STATUS_LISTEN_ONLY if heard else STATUS_NOT_FOUND)
                await self._sleep(delay)
                delay = min(delay * 2, RECONNECT_MAX)
                continue
            self._set_status(STATUS_CONNECTING)
            try:
                await self._session(ble_device)
                self.status = STATUS_CONNECTING
                delay = RECONNECT_MIN
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("TorqTrac %s connection error: %s", self.address, err)
                self.status = STATUS_FAILED
                self.last_error = f"{type(err).__name__}: {err}".replace(
                    self.address, "**REDACTED**"
                )
                delay = min(delay * 2, RECONNECT_MAX)
            finally:
                self.connected = False
                self._assembler = FrameAssembler()
                self._notify()
            await self._sleep(delay)

    async def _sleep(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def _session(self, ble_device: BLEDevice) -> None:
        disconnected = asyncio.Event()
        client = await establish_connection(
            BleakClientWithServiceCache,
            ble_device,
            self.name,
            disconnected_callback=lambda _c: disconnected.set(),
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            or ble_device,
        )
        try:
            await self._read_info(client)
            await client.start_notify(CHAR_DISPLAY_1, self._on_notification)
            await client.start_notify(CHAR_DISPLAY_2, self._on_notification)
            self.connected = True
            self.status = STATUS_CONNECTED
            self.recorder.add("event", event="connected")
            _LOGGER.debug("TorqTrac %s connected", self.address)
            self._notify()
            stop_wait = asyncio.create_task(self._stop.wait())
            dc_wait = asyncio.create_task(disconnected.wait())
            await asyncio.wait({stop_wait, dc_wait}, return_when=asyncio.FIRST_COMPLETED)
            stop_wait.cancel()
            dc_wait.cancel()
        finally:
            self.recorder.add("event", event="disconnected")
            await client.disconnect()

    async def _read_info(self, client: BleakClient) -> None:
        for attr, uuid in (("manufacturer", CHAR_MANUFACTURER), ("model", CHAR_MODEL)):
            try:
                value = await client.read_gatt_char(uuid)
                setattr(self, attr, bytes(value).decode(errors="replace").strip("\x00 "))
            except Exception:  # noqa: BLE001 - optional
                pass
