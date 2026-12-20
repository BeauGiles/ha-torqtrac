# Torqeedo TorqTrac for Home Assistant

[![Tests](https://github.com/BeauGiles/ha-torqtrac/actions/workflows/tests.yml/badge.svg)](https://github.com/BeauGiles/ha-torqtrac/actions/workflows/tests.yml)
[![hacs](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)

Unofficial Home Assistant integration that reads a Torqeedo electric outboard's
**TorqTrac** Bluetooth LE telemetry locally - no cloud, no account.

> **Status: experimental / untested on hardware.** The protocol was reverse-engineered
> from the official Android app, and the author's motor had not arrived when this was
> written. Expect to confirm a few unit scalings. See [Unverified](#unverified) and
> please report what you see.

## Entities

| Entity | Type | Notes |
|---|---|---|
| Battery | sensor | %, only when the motor flags it valid |
| Battery voltage | sensor | V (scaling inferred) |
| Battery current | sensor | A (scaling inferred) |
| Power | sensor | W, same formula as the app |
| Motor speed | sensor | rpm (inferred, see [Unverified](#unverified)) |
| GPS speed | sensor | knots, only when flagged valid |
| Range | sensor | nautical miles, unknown when the motor has no estimate |
| Remaining runtime | sensor | minutes, unknown when the motor has no estimate |
| Charging | binary sensor | |
| Motor running | binary sensor | on while there is motor speed or at least 10 W |
| Fault | binary sensor | on when the error code is non-zero |
| Error | diagnostic sensor | the error as text, such as "Motor overheated" |
| Error code | diagnostic sensor | the number, see the list below |
| Setup mode, GPS searching | diagnostic binary sensors | |
| Raw frame | diagnostic sensor | hex of the last frame; disabled by default |
| Connection status | diagnostic sensor | why there is no data, see [Connection status](#connection-status) |
| Bluetooth connection | switch | turn off to free the motor for the phone app |
| Record Bluetooth data | switch | see [Recording raw data](#recording-raw-data) |

Entities update every 4 seconds while connected, with current, power and motor speed averaged
over that time. Battery level, errors, charging and the motor starting or stopping show at once.

## Requirements

- Home Assistant 2024.6 or newer with the Bluetooth integration working.
- A Bluetooth adapter on the HA host **or** an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html)
  within range of the motor's TorqTrac module. This is local BLE, so the boat has to be
  near your proxy, such as at the dock.
- The module accepts **one Bluetooth connection at a time**. To use the
  TorqTrac phone app, turn off the **Bluetooth connection** switch. Home Assistant
  disconnects and stays off, even after a restart, until you turn it back on. Close the
  phone app first when you do.
- No pairing or PIN is needed (the official app never pairs).

## Installation

### HACS (custom repository)
1. HACS > Integrations > menu > **Custom repositories**.
2. Add `https://github.com/BeauGiles/ha-torqtrac`, category **Integration**.
3. Install **Torqeedo TorqTrac**, then restart Home Assistant.

### Manual
Copy `custom_components/torqeedo_torqtrac` into your `config/custom_components/`
directory and restart Home Assistant.

## Setup

With the motor powered on and in range, it should appear under
**Settings > Devices & services** as a discovered device. Otherwise use
**Add Integration > Torqeedo TorqTrac** and pick it from the list.

## Recording raw data

Turn on **Record Bluetooth data** to save everything the motor sends, including messages the
integration rejects. It is off by default and stays on across restarts until you turn it off.

- Recordings are kept in `config/torqeedo_torqtrac`, outside Home Assistant's history. They
  are limited to 40 MB, which always keeps at least the latest 8 hours of connected time and
  up to about 17. The oldest data goes first.
- To get one, open the integration's page, then the menu beside the motor's entry, and choose
  **Download diagnostics**. The file leaves out the motor's Bluetooth address.
- Unpack it with `python3 tools/extract.py <download>.json`. The result has the same format
  as `tools/probe.py`.
- Note the time and what the motor's display shows while recording. Those notes are what
  make the numbers useful.
- Removing the integration deletes its recordings.

## Connection status

| Status | Meaning |
|---|---|
| Connected | Receiving from the motor. |
| Connecting | Opening a connection. |
| Connection failed, retrying | An adapter or proxy can hear the motor but could not connect. The signal may be weak, or the proxy may have no free connection slots. |
| No data from the motor, retrying | It connected, but nothing valid arrived for 30 seconds. The motor may be in standby. |
| Heard, but no adapter in range can connect | Only a listen-only device, such as a Shelly, can hear the motor. Put an ESPHome Bluetooth proxy near it. |
| Not found | Nothing can hear the motor. It may be off, out of range, or connected to the phone app. |
| Turned off | The **Bluetooth connection** switch is off. |

Home Assistant connects as soon as an adapter or proxy hears the motor. Otherwise it rechecks
at least every 2 minutes, so the status can lag by about that long.

## Unverified

These come from reading decompiled code rather than from a live motor:

- **Voltage = raw / 100 V, current = raw / 10 A.** The app computes watts as
  `(raw_v * raw_a + 500) / 1000`, which only gives watts with these scalings.
  Current is parsed as signed (the app treats it as unsigned).
- **Motor speed = bytes 11-12 in rpm.** They are 0 at idle and reached 1,837 under
  throttle in a real capture. The official apps never read them.
- **Voltage** stayed at exactly 48.00 V under load in that capture, so it may be a nominal
  value. Power would then be an estimate.
- **GPS speed** was flagged valid with no phone connected, so it appears to come from the
  motor. It has not been checked underway.
- The meaning of bytes 1-2, 5, 7-10, 13-16 and 28-29. They were always 0 in that capture.
- Behaviour on motors / module firmware other than the one the app targets.

## Help confirm it - capture data

On a Mac with [uv](https://docs.astral.sh/uv/), the probe checks scan, connection, GATT
layout and frame decoding, then prints a pass/fail report and saves a log:

```bash
uv run tools/probe.py
```

Run it from Terminal.app and allow Bluetooth when macOS asks. Apps without Bluetooth
permission text cannot run it; macOS aborts the script immediately.

Type what the motor's display shows while it runs to save it beside the decoded frame.
For a plain recording instead:

```bash
pip install bleak
python3 tools/capture.py --seconds 300
```

It prints the GATT table, decoded frames, and appends raw notifications to
`capture.jsonl`. While it runs, write down what the phone app shows (battery %, watts,
speed, range) at idle and under throttle. Then open an issue with the capture,
your notes, and your motor/module model. Enabling the **Raw frame** sensor and
debug logging (`logger: logs: custom_components.torqeedo_torqtrac: debug`) also helps.

## Protocol notes

Derived from the Android app's `BluetoothLeService`, `TorqeedoBusMessage` and `CRC8`.
The iOS app (1.6.5) reads the same fields at the same offsets. The `AE` escaping comes
from a real capture; the iOS app does not undo it and drops those frames.

- Service `746f7271-7472-6163-5f64-6973706c6179` (ASCII `torqtrac_displ`+`ay`).
  Notify characteristics `746f7271-7472-6163-5f64-6973706c5f31` and `...5f32`.
- Each message arrives as two notifications, display-1 and then display-2, about every
  0.4 s. Concatenate them.
- Frames start with `AC` and end with `AD`. A byte equal to `AC`, `AD` or `AE` in between
  is sent as `AE` followed by the byte XOR `0x80`. Undo this first; offsets below are for
  the unescaped frame of at least 31 bytes.
- CRC-8 (Dallas/Maxim, poly 0x31 reflected) over bytes 1-29 must equal byte 30.
- Byte 3: bit 2 charging, bit 3 setup mode.
- Byte 4: bit 1 battery valid, bit 4 GPS searching, bit 5 speed valid,
  bit 6 range (nm) valid, bit 7 range (min) valid.
- Byte 6: error code (its hex digits are read as decimal, so `0x21` means code 21).
- The iOS app ignores both range values unless the battery is valid. It shows power and
  range averaged over the last 10 messages (about 4 s), so hold the throttle steady when
  comparing readings.
- Bytes 11-12 are probably motor rpm (not read by the apps).
- The motor often sends range and runtime as 0 but flagged valid. The integration treats
  that as no estimate unless the battery is at 0%.
- Byte 17 battery %; 18-19 voltage; 20-21 current; 22-23 speed (/100 knots);
  24-25 range (/10 nm); 26-27 range (minutes). 16-bit values are big-endian.
- The app only listens; it never writes to the motor. This integration is read-only too.

### Error codes

From the official app's error messages. The **Error code** sensor shows the number; **Fault** turns on for any non-zero code.

| Code | Meaning |
|---:|---|
| 02 | Motor overheated |
| 03 / 04 | Motor tipped during operation |
| 05 | Motor or propeller blocked |
| 06 | Low voltage |
| 07 | Motor overcurrent |
| 08 | Circuitry overheated |
| 21 | Incorrect tiller or remote throttle calibration |
| 22 | Magnetic sensor error |
| 23 | Throttle out of alignment |
| 30 | Motor communication error |
| 32 | Tiller or remote throttle communication error |
| 33 | General communication error |
| 41 / 42 | Incorrect charging voltage |
| 43 | Battery empty |
| 45 | Battery overcurrent |
| 46 | Temperature error |
| 48 | Charging temperature error |
| 70 | Battery charging error |
| 71 | Battery temperature error |
| 72 | Battery circuitry overheated |
| 73 | Battery overcurrent |
| 74 | Charging error |
| 75 | Pyro-fuse blown |
| 76 | Low voltage |
| 77 | Voltage too high during charging |
| 78 | Battery over-charged |
| 79 | Electronic battery malfunction |
| 80 | Deep discharge |
| 81 | Water sensor deployed |
| 82 | Battery charge imbalance |
| 83 | Software version error |
| 84 | Battery enumeration error |
| 85 | Battery cell imbalance |

## Development

```bash
python3 tests/test_protocol.py
```

The frame parser (`protocol.py`) has no Home Assistant dependency and is unit tested.
The HA glue (`device.py`, platforms, config flow) has been run in Home Assistant with a
simulated motor, but not yet with a real one.

## Disclaimer

Not affiliated with or endorsed by Torqeedo GmbH. "Torqeedo" and "TorqTrac" are
trademarks of their owner. Provided as-is under the MIT license; do not rely on it for
navigation or safety decisions.
