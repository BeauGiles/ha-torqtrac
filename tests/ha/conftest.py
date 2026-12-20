"""A simulated motor and Bluetooth stack for testing in Home Assistant."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import custom_components
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

ROOT = Path(__file__).parents[2]
# The test package brings its own custom_components, so add this repository's
custom_components.__path__.append(str(ROOT / "custom_components"))

DOMAIN = "torqeedo_torqtrac"
PACKAGE = f"custom_components.{DOMAIN}"
ADDRESS = "AA:BB:CC:DD:EE:FF"
CHAR = "746f7271-7472-6163-5f64-6973706c5f3"


async def settle() -> None:
    for _ in range(30):
        await asyncio.sleep(0)


class FakeMotor:
    """What the integration sees of the motor and of Home Assistant's Bluetooth."""

    def __init__(self, hass, look, present, rediscover) -> None:
        self.hass = hass
        self.look = look  # async_ble_device_from_address
        self.present = present  # async_address_present
        self.rediscover = rediscover
        self.clients = []
        self.callbacks = []
        self.error: Exception | None = None
        self.entry = MockConfigEntry(
            domain=DOMAIN, data={"address": ADDRESS, "name": "Torq1"}, unique_id=ADDRESS
        )

    async def connect(self, *_args, **kwargs):
        if self.error:
            raise self.error
        client = MagicMock()
        client.read_gatt_char = AsyncMock(return_value=b"Torq Trac\x00\x00")
        client.start_notify = AsyncMock()

        async def disconnect():
            kwargs["disconnected_callback"](client)

        client.disconnect = AsyncMock(side_effect=disconnect)
        self.clients.append(client)
        return client

    def register(self, _hass, callback, matcher, _mode):
        item = (callback, matcher)
        self.callbacks.append(item)
        return lambda: self.callbacks.remove(item)

    @property
    def device(self):
        return self.entry.runtime_data

    async def setup(self) -> None:
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        await settle()

    def notify(self, half: int, payload: bytes) -> None:
        char = SimpleNamespace(uuid=f"{CHAR}{half}")
        self.device._on_notification(char, bytearray(payload))

    async def send(self, frame: bytes | str) -> None:
        frame = bytes.fromhex(frame) if isinstance(frame, str) else frame
        self.notify(1, frame[:16])
        self.notify(2, frame[16:])
        await settle()

    def state(self, entity_id: str) -> str:
        return self.hass.states.get(entity_id).state

    async def switch(self, name: str, service: str) -> None:
        await self.hass.services.async_call(
            "switch", service, {"entity_id": f"switch.torq1_{name}"}, blocking=True
        )
        await settle()


@pytest.fixture
async def motor(hass, enable_custom_integrations, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.config.components.update({"bluetooth", "bluetooth_adapters"})
    api = f"{PACKAGE}.device.bluetooth"
    with (
        patch("homeassistant.setup.async_process_deps_reqs", AsyncMock()),
        patch("homeassistant.config_entries.async_process_deps_reqs", AsyncMock()),
        patch("homeassistant.setup._async_process_dependencies", AsyncMock(return_value=[])),
        patch(f"{api}.async_ble_device_from_address", return_value=MagicMock()) as look,
        patch(f"{api}.async_address_present", return_value=False) as present,
        patch(f"{api}.async_rediscover_address") as rediscover,
        patch(f"{api}.async_address_reachability_diagnostics", return_value="why", create=True),
        patch(f"{api}.BluetoothReachabilityIntent", MagicMock(), create=True),
    ):
        fake = FakeMotor(hass, look, present, rediscover)
        with (
            patch(f"{PACKAGE}.device.establish_connection", fake.connect),
            patch(f"{api}.async_register_callback", fake.register),
        ):
            yield fake
            if fake.entry.state.recoverable and fake.entry.state.name == "LOADED":
                assert await hass.config_entries.async_unload(fake.entry.entry_id)
            assert not fake.callbacks
