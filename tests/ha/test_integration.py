"""The integration in Home Assistant, with a simulated motor."""

import asyncio
import json
import logging
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.icon import async_get_icons
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .conftest import ADDRESS, CHAR, DOMAIN, PACKAGE, ROOT, settle

# Real messages from a motor
IDLE = "ac000000a20000000000000000000000003a12c000000000000000000000e0ad"
RUNNING = "ac000000820000000000000340000000003a12c0001f0000000000000000afad"
RANGE = "ac000000e20000000000000000000000003a12c000000000012c056d0000a2ad"
ESCAPED = "ac000000820000000000000000000000003a12c000000000000000000000ae2c"

STATUS = "sensor.torq1_connection_status"
LAST_DATA = "sensor.torq1_last_data_received"
BATTERY = "sensor.torq1_battery"


def frame(error: int = 0, flags: int = 0x82) -> bytes:
    from custom_components.torqeedo.protocol import crc8_maxim

    data = bytearray.fromhex(IDLE)
    data[4], data[6] = flags, error
    data[30] = crc8_maxim(bytes(data[1:30]))
    sent = bytearray(data[:1])
    for byte in data[1:31]:
        sent += bytes([0xAE, byte ^ 0x80]) if byte in (0xAC, 0xAD, 0xAE) else bytes([byte])
    return bytes(sent + data[31:])[:32]


async def test_readings(hass, motor):
    await motor.setup()
    await motor.send(RUNNING)
    expected = {
        BATTERY: "58",
        "sensor.torq1_battery_voltage": "48.0",
        "sensor.torq1_battery_current": "3.1",
        "sensor.torq1_power": "149",
        "sensor.torq1_motor_speed": "832",
        "sensor.torq1_remaining_runtime": "unknown",
        "sensor.torq1_error": "none",
        "binary_sensor.torq1_motor_running": "on",
        "binary_sensor.torq1_fault": "off",
        "binary_sensor.torq1_battery_details_missing": "off",
        STATUS: "connected",
    }
    assert {name: motor.state(name) for name in expected} == expected
    # The motor stopping shows at once, and an escaped message is decoded
    await motor.send(ESCAPED)
    assert motor.state("binary_sensor.torq1_motor_running") == "off"


async def test_range(hass, motor):
    await motor.setup()
    await motor.send(RANGE)
    shown = hass.states.get("sensor.torq1_range")
    assert shown.attributes["unit_of_measurement"] == "km"  # converted from 30 nautical miles
    assert float(shown.state) == pytest.approx(55.56)
    assert motor.state("sensor.torq1_remaining_runtime") == "1389"


async def test_updates_are_averaged(hass, motor):
    await motor.setup()
    now = [100.0]
    clock = SimpleNamespace(monotonic=lambda: now[0])
    with patch(f"{PACKAGE}.device.time", clock):
        await motor.send(RUNNING)  # 3.1 A, shown at once
        now[0] += 1
        faster = "ac00000082000000000000062e000000003a12c0001b0000000000000000d8ad"  # 2.7 A
        await motor.send(faster)
        assert motor.state("sensor.torq1_battery_current") == "3.1"
        now[0] += 4
        await motor.send(faster)
        assert motor.state("sensor.torq1_battery_current") == "2.7"


@pytest.mark.parametrize(
    ("raw", "state", "code"),
    [
        (0x00, "none", "0"),
        (0x02, "code_2", "2"),
        (0x33, "code_33", "33"),
        (0x99, "other", "99"),
        (0x2B, "other", "unknown"),  # not code 43, which is what 0x2B is in decimal
    ],
)
async def test_errors(hass, motor, raw, state, code):
    from custom_components.torqeedo.advice import ERROR_ADVICE

    await motor.setup()
    await motor.send(frame(error=raw))
    error = hass.states.get("sensor.torq1_error")
    assert error.state == state
    assert error.attributes["raw_value"] == f"0x{raw:02X}"
    assert error.attributes["what_to_do"] == (
        ERROR_ADVICE.get(int(code)) if code.isdigit() else None
    )
    assert motor.state("sensor.torq1_error_code") == code
    assert motor.state("binary_sensor.torq1_fault") == ("on" if raw else "off")


async def test_battery_details_missing(hass, motor):
    await motor.setup()
    await motor.send(frame(flags=0x80))
    assert motor.state("binary_sensor.torq1_battery_details_missing") == "on"
    assert motor.state(BATTERY) == "unknown"


async def test_registry(hass, motor):
    await motor.setup()
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), motor.entry.entry_id)
    assert len(devices) == 1
    assert devices[0].model == devices[0].manufacturer == "Torq Trac"
    # Registry formatting of the address has changed between releases
    assert {(t, a.upper()) for t, a in devices[0].connections} == {("bluetooth", ADDRESS)}

    entities = er.async_entries_for_config_entry(er.async_get(hass), motor.entry.entry_id)
    names = await async_get_translations(hass, "en", "entity", [DOMAIN])
    icons = (await async_get_icons(hass, "entity", [DOMAIN]))[DOMAIN]
    for entity in entities:
        key = entity.translation_key
        assert names[f"component.{DOMAIN}.entity.{entity.domain}.{key}.name"]
        assert entity.original_device_class or key in icons[entity.domain], key
        for option in (entity.capabilities or {}).get("options", []):
            assert names[f"component.{DOMAIN}.entity.sensor.{key}.state.{option}"]


async def test_connection_switch(hass, motor):
    await motor.setup()
    name = "bluetooth_connection"
    entity = f"switch.torq1_{name}"
    assert motor.state(entity) == "on" and len(motor.clients) == 1

    await motor.switch(name, "turn_off")
    motor.clients[0].disconnect.assert_awaited()
    assert motor.state(entity) == motor.state(STATUS) == "off"
    assert not motor.callbacks

    # The choice survives a restart, without connecting
    assert await hass.config_entries.async_reload(motor.entry.entry_id)
    await settle()
    assert motor.state(entity) == "off" and len(motor.clients) == 1

    await motor.switch(name, "turn_on")
    await motor.switch(name, "turn_on")
    assert motor.state(STATUS) == "connected" and len(motor.clients) == 2

    await asyncio.gather(*(motor.switch(name, s) for s in ("turn_off", "turn_on", "turn_off")))
    assert motor.state(entity) == "off" and motor.device._task is None


async def test_connection_status(hass, motor):
    with patch(f"{PACKAGE}.device.RECONNECT_MIN", 0.01):
        motor.look.return_value = None
        motor.present.return_value = True
        await motor.setup()
        assert motor.state(STATUS) == "listen_only"
        assert motor.state(BATTERY) == "unavailable"
        motor.present.return_value = False
        await asyncio.sleep(0.1)
        assert motor.state(STATUS) == "not_found"
        motor.error = RuntimeError(f"{ADDRESS} has no slots")
        motor.look.return_value = MagicMock()
        await asyncio.sleep(0.5)
        assert motor.state(STATUS) == "failed"
        assert ADDRESS not in motor.device.last_error
        motor.error = None
        await asyncio.sleep(1)
        assert motor.state(STATUS) == "connected"


async def test_last_data(hass, motor, freezer):
    await motor.setup()
    assert motor.state(LAST_DATA) == "unknown"

    await motor.send(frame())
    first = motor.state(LAST_DATA)
    assert first == dt_util.utcnow().replace(microsecond=0).isoformat()

    # Within a minute the shown time does not move
    freezer.tick(20)
    await motor.send(frame())
    assert motor.state(LAST_DATA) == first

    # Losing the link shows the exact time of the last reading, and keeps it
    latest = dt_util.utcnow().replace(microsecond=0).isoformat()
    freezer.tick(5)
    await motor.switch("bluetooth_connection", "turn_off")
    assert motor.state(BATTERY) == "unavailable"
    assert motor.state(LAST_DATA) == latest


async def test_quiet_motor(hass, motor):
    """Values must not stay on show when the motor stops sending but stays connected."""
    with (
        patch(f"{PACKAGE}.device.STALE_AFTER", 0.4),
        patch(f"{PACKAGE}.device.RECONNECT_MIN", 0.2),
    ):
        await motor.setup()
        for _ in range(4):
            await motor.send(IDLE)
            await asyncio.sleep(0.15)
        assert motor.state(BATTERY) == "58" and len(motor.clients) == 1
        await asyncio.sleep(0.35)
        assert motor.state(BATTERY) == "unavailable"
        assert motor.state(STATUS) == "no_data"
        motor.clients[0].disconnect.assert_awaited()
        await asyncio.sleep(0.25)
        assert len(motor.clients) == 2
        await motor.send(IDLE)
        assert motor.state(BATTERY) == "58"


async def test_connects_when_heard(hass, motor):
    motor.look.return_value = None
    await motor.setup()
    callback, matcher = motor.callbacks[0]
    assert matcher["address"] == ADDRESS and matcher["connectable"]
    motor.look.return_value = MagicMock()
    callback(None, None)
    await settle()
    assert motor.state(STATUS) == "connected"


async def test_logs_lost_and_found_once(hass, motor, caplog):
    caplog.set_level(logging.INFO, logger=PACKAGE)

    def lines():
        return [r.getMessage() for r in caplog.records if r.name == f"{PACKAGE}.device"]

    with patch(f"{PACKAGE}.device.RECONNECT_MIN", 0.01):
        motor.look.return_value = None
        await motor.setup()
        await asyncio.sleep(0.1)  # several attempts
        assert lines() == ["Torq1 is unavailable: nothing can hear it (why)"]
        motor.look.return_value = MagicMock()
        await asyncio.sleep(0.4)
        await motor.send(IDLE)
        await motor.send(IDLE)
        assert lines()[1:] == ["Torq1 is available again"]


async def test_logs_without_reachability_helper(hass, motor, caplog):
    """Home Assistant before 2026.6 cannot explain why."""
    caplog.set_level(logging.INFO, logger=PACKAGE)
    with patch(f"{PACKAGE}.device.bluetooth.async_address_reachability_diagnostics", None):
        motor.look.return_value = None
        await motor.setup()
    assert "Torq1 is unavailable: nothing can hear it" in caplog.messages


async def test_removal(hass, motor):
    await motor.setup()
    assert await hass.config_entries.async_remove(motor.entry.entry_id)
    motor.rediscover.assert_called_once_with(hass, ADDRESS)


async def test_recording_and_diagnostics(hass, motor, tmp_path):
    from custom_components.torqeedo.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    sent = []

    async def play(*frames):
        for item in frames:
            sent.extend((f"{CHAR}{n + 1}", item[n * 32 : n * 32 + 32]) for n in (0, 1))
            await motor.send(item)

    await motor.setup()
    await motor.send(IDLE)
    assert not (tmp_path / DOMAIN).exists()  # off by default
    await motor.switch("record_bluetooth_data", "turn_on")
    await play(IDLE, RUNNING)
    assert await hass.config_entries.async_reload(motor.entry.entry_id)
    await settle()
    assert motor.state("switch.torq1_record_bluetooth_data") == "on"
    await play(RANGE, ESCAPED)

    proxy = SimpleNamespace(connectable=True, get_allocations=lambda: SimpleNamespace(free=2))
    shelly = SimpleNamespace(connectable=False)  # also stands in for older releases
    heard = SimpleNamespace(rssi=-70)
    with patch(
        f"{PACKAGE}.diagnostics.bluetooth.async_scanner_devices_by_address",
        return_value=[SimpleNamespace(scanner=s, advertisement=heard) for s in (proxy, shelly)],
    ):
        result = await async_get_config_entry_diagnostics(hass, motor.entry)
    assert [h["free_slots"] for h in result["heard_by"]] == [2, None]
    text = json.dumps({"data": result})
    for secret in (ADDRESS, ADDRESS.replace(":", ""), ADDRESS.replace(":", "_")):
        assert secret.lower() not in text.lower()

    download = tmp_path / "download.json"
    download.write_text(text)
    extract = [sys.executable, "-I", str(ROOT / "tools" / "extract.py"), str(download)]
    await hass.async_add_executor_job(lambda: subprocess.run(extract, check=True))
    rows = [json.loads(line) for line in Path(tmp_path / "download.jsonl").open()]
    assert [(r["char"], r["hex"]) for r in rows if r["kind"] == "notify"] == sent

    # Saved at shutdown, kept under the limit, and not broken by a full disk
    recorder = motor.device.recorder
    await play(IDLE)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done(wait_background_tasks=False)
    assert not recorder._rows
    with patch(f"{PACKAGE}.recorder.RECORDING_MAX_BYTES", 2000):
        for _ in range(10):
            await play(IDLE, IDLE)
            await recorder._async_flush()
    assert all(path.stat().st_size <= 2000 for path in recorder.paths)
    await play(IDLE)
    with patch.object(recorder, "_write", side_effect=OSError("full")):
        await recorder._async_flush()

    await motor.switch("record_bluetooth_data", "turn_off")
    assert not motor.entry.options["recording"]
    assert await hass.config_entries.async_remove(motor.entry.entry_id)
    assert not list((tmp_path / DOMAIN).iterdir())


@pytest.mark.parametrize("heard", [False, True])
async def test_manual_setup_without_a_connectable_motor(hass, motor, heard):
    info = SimpleNamespace(address=ADDRESS, name="Torq1", service_uuids=[])
    with patch(
        f"{PACKAGE}.config_flow.async_discovered_service_info",
        lambda _hass, connectable=True: [info] if heard and not connectable else [],
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["reason"] == ("listen_only" if heard else "no_devices_found")


async def test_setup_flows(hass, motor):
    info = SimpleNamespace(address=ADDRESS, name="Torq1", service_uuids=[])
    flow = hass.config_entries.flow
    with patch(
        f"{PACKAGE}.config_flow.async_discovered_service_info",
        lambda _hass, connectable=True: [info],
    ):
        form = await flow.async_init(DOMAIN, context={"source": "user"})
        result = await flow.async_configure(form["flow_id"], {"address": ADDRESS})
    assert result["data"] == {"address": ADDRESS, "name": "Torq1"}
    await settle()
    again = await flow.async_init(DOMAIN, context={"source": "bluetooth"}, data=info)
    assert again["reason"] == "already_configured"
    assert await hass.config_entries.async_remove(result["result"].entry_id)
    form = await flow.async_init(DOMAIN, context={"source": "bluetooth"}, data=info)
    result = await flow.async_configure(form["flow_id"], {})
    assert result["title"] == "Torq1"
    await settle()
    assert await hass.config_entries.async_unload(result["result"].entry_id)
