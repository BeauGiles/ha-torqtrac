"""BLE connection manager for a TorqTrac motor module."""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
import logging
import time

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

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
    OUTING_CHECK,
    RECONNECT_MAX,
    RECONNECT_MIN,
    SIGNAL_OUTING,
    SIGNAL_UPDATE,
    STALE_AFTER,
    STATUS_CONNECTED,
    STATUS_CONNECTING,
    STATUS_FAILED,
    STATUS_LISTEN_ONLY,
    STATUS_NO_DATA,
    STATUS_NOT_FOUND,
    STATUS_OFF,
    UPDATE_INTERVAL,
)
from .outing import OutingLog
from .protocol import (
    CHAR_DISPLAY_1,
    CHAR_DISPLAY_2,
    CHAR_MANUFACTURER,
    CHAR_MODEL,
    FrameAssembler,
    TorqtracData,
    average,
    parse_frame,
)
from .recorder import Recorder

_LOGGER = logging.getLogger(__name__)


class NoDataError(Exception):
    """The link is up but the motor has gone quiet."""


def _state_key(data: TorqtracData) -> tuple:
    """Values that are shown at once when they change, not at the next update."""
    return (
        data.battery_percent,
        data.error_raw,
        data.charging,
        data.setup_mode,
        data.gps_searching,
        data.motor_running,
    )


class TorqtracDevice:
    """Holds a persistent notify subscription and the latest decoded frame."""

    def __init__(
        self, hass: HomeAssistant, entry_id: str, address: str, name: str
    ) -> None:
        self.hass = hass
        self._entry_id = entry_id
        self.address = address
        self.name = name
        self.data: TorqtracData | None = None
        self.last_update: float = 0.0
        self.last_data: datetime | None = None  # last_update as a date, for showing
        self.connected = False
        self.enabled = True
        self.status = STATUS_CONNECTING
        self.last_error: str | None = None
        self.recorder = Recorder(hass, address)
        self.outings = OutingLog(hass, address)
        self._outing_unsubs: list[CALLBACK_TYPE] = []
        self._warnings: tuple | None = None
        self.outing_signal = SIGNAL_OUTING.format(address=address)
        self.recent: deque[dict[str, str]] = deque(maxlen=50)
        self.manufacturer: str | None = None
        self.model: str | None = None
        self._assembler = FrameAssembler()
        self._window: list[TorqtracData] = []
        self._last_key: tuple | None = None  # None publishes the next frame at once
        self._last_publish = 0.0
        self._logged_lost = False
        self._wake = asyncio.Event()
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

    def _option(self, key: str, default):
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        return entry.options.get(key, default) if entry else default

    @property
    def keep_last(self) -> bool:
        return self._option(CONF_KEEP_LAST, DEFAULT_KEEP_LAST)

    @property
    def not_heard(self) -> bool:
        days = self._option(CONF_QUIET_DAYS, DEFAULT_QUIET_DAYS)
        return self.outings.not_heard(dt_util.utcnow(), days)

    @property
    def storage_problem(self) -> str | None:
        return self.outings.storage_problem(
            dt_util.utcnow(),
            self._option(CONF_STORAGE_LOW, DEFAULT_STORAGE_LOW),
            self._option(CONF_STORAGE_HIGH, DEFAULT_STORAGE_HIGH),
            self._option(CONF_STORAGE_WEEKS, DEFAULT_STORAGE_WEEKS),
        )

    async def async_start_outings(self) -> None:
        """Check every so often for a finished outing and for warnings."""
        self._outing_unsubs = [
            async_track_time_interval(self.hass, self._async_check_outing, OUTING_CHECK),
            self.hass.bus.async_listen(
                EVENT_HOMEASSISTANT_FINAL_WRITE, self._async_final_save
            ),
        ]
        await self._async_check_outing()

    async def async_stop_outings(self) -> None:
        for unsub in self._outing_unsubs:
            unsub()
        self._outing_unsubs = []
        await self.outings.async_save(everything=True)

    async def _async_final_save(self, _event: Event) -> None:
        await self.outings.async_save(everything=True)

    def _finish_outing(self, now: datetime) -> bool:
        minutes = self._option(CONF_OUTING_END, DEFAULT_OUTING_END)
        outing = self.outings.check(now, minutes)
        if outing:
            async_dispatcher_send(self.hass, self.outing_signal, outing.summary())
        return outing is not None

    async def _async_check_outing(self, _now: datetime | None = None) -> None:
        finished = self._finish_outing(dt_util.utcnow())
        warnings = (self.not_heard, self.storage_problem)
        if finished or warnings != self._warnings:
            self._warnings = warnings
            self.notify()
        await self.outings.async_save()

    async def async_set_enabled(self, enabled: bool) -> None:
        """Start connecting, or drop the link and leave the motor free."""
        async with self._enable_lock:
            self.enabled = enabled
            if enabled:
                if not self._task:  # already running if it was on before
                    self.status = STATUS_CONNECTING
                await self.async_start()
            else:
                await self.async_stop()
                self.status = STATUS_OFF
            self.notify()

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
        self._logged_lost = False

    # -- internals -----------------------------------------------------------

    def notify(self) -> None:
        async_dispatcher_send(self.hass, self._signal)

    def _set_status(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self.notify()

    def _log_lost(self, reason: str) -> None:
        """Log once when the motor is lost. _on_notification logs its return."""
        if self._logged_lost:
            return
        self._logged_lost = True
        # Added in Home Assistant 2026.6. It names the adapters and says how many slots they have free.
        if explain := getattr(bluetooth, "async_address_reachability_diagnostics", None):
            intent = bluetooth.BluetoothReachabilityIntent.CONNECTION
            reason = f"{reason} ({explain(self.hass, self.address, intent)})"
        _LOGGER.info("%s is unavailable: %s", self.name, reason)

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
        if self._logged_lost:
            self._logged_lost = False
            _LOGGER.info("%s is available again", self.name)
        now = self.last_update = time.monotonic()
        self.last_data = dt_util.utcnow()
        # An old outing is finished first, so that this message cannot extend it
        self._finish_outing(self.last_data)
        self.outings.add(parsed, self.last_data)
        key = _state_key(parsed)
        changed = key != self._last_key
        if changed:
            # Do not average across a change such as the motor starting.
            self._last_key = key
            self._window = []
        self._window.append(parsed)
        if changed or now - self._last_publish >= UPDATE_INTERVAL:
            self.data = average(self._window)
            self.outings.add_peak(self.data.power_w)
            self._window = []
            self._last_publish = now
            self.notify()

    async def _run(self) -> None:
        # Wakes the wait below as soon as something that can connect hears the motor
        unsub = bluetooth.async_register_callback(
            self.hass,
            lambda _info, _change: self._wake.set(),
            bluetooth.BluetoothCallbackMatcher(address=self.address, connectable=True),
            bluetooth.BluetoothScanningMode.ACTIVE,
        )
        try:
            await self._connect_loop()
        finally:
            unsub()

    async def _connect_loop(self) -> None:
        delay = RECONNECT_MIN
        while not self._stop.is_set():
            self._wake.clear()
            ble_device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                heard = bluetooth.async_address_present(
                    self.hass, self.address, connectable=False
                )
                self._set_status(STATUS_LISTEN_ONLY if heard else STATUS_NOT_FOUND)
                self._log_lost(
                    "only listen-only devices can hear it" if heard else "nothing can hear it"
                )
                woken = await self._wait(self._wake, delay)
                delay = RECONNECT_MIN if woken else min(delay * 2, RECONNECT_MAX)
                continue
            started = time.monotonic()
            self._set_status(STATUS_CONNECTING)
            try:
                await self._session(ble_device)
                self.status = STATUS_CONNECTING
                delay = RECONNECT_MIN
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("TorqTrac %s connection error: %s", self.address, err)
                quiet = isinstance(err, NoDataError)
                self.status = STATUS_NO_DATA if quiet else STATUS_FAILED
                self.last_error = f"{type(err).__name__}: {err}".replace(
                    self.address, "**REDACTED**"
                )
                self._log_lost(self.last_error)
                # Start again from a short wait if this connection did deliver data.
                worked = self.last_update > started
                delay = RECONNECT_MIN if worked else min(delay * 2, RECONNECT_MAX)
            finally:
                self.connected = False
                self._assembler = FrameAssembler()
                self._window = []
                self._last_key = None
                self.notify()
            await self._wait(self._stop, delay)

    @staticmethod
    async def _wait(event: asyncio.Event, seconds: float) -> bool:
        """Wait for the event. False if the time ran out first."""
        try:
            await asyncio.wait_for(event.wait(), seconds)
        except TimeoutError:
            return False
        return True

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
            self.notify()
            connected_at = time.monotonic()
            while True:
                quiet_since = max(self.last_update, connected_at)
                remaining = quiet_since + STALE_AFTER - time.monotonic()
                if remaining <= 0:
                    raise NoDataError(f"no valid data for {STALE_AFTER} seconds")
                if await self._wait(disconnected, remaining):
                    break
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
        # The entities registered the device before this was known.
        if self.manufacturer or self.model:
            dr.async_get(self.hass).async_get_or_create(
                config_entry_id=self._entry_id,
                identifiers={(DOMAIN, self.address)},
                manufacturer=self.manufacturer or "Torqeedo",
                model=self.model,
                name=self.name,
            )


type TorqtracConfigEntry = ConfigEntry[TorqtracDevice]
