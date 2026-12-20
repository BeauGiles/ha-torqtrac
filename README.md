# Torqeedo TorqTrac for Home Assistant

[![Tests](https://github.com/BeauGiles/ha-torqtrac/actions/workflows/tests.yml/badge.svg)](https://github.com/BeauGiles/ha-torqtrac/actions/workflows/tests.yml)
[![hacs](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://hacs.xyz)

Unofficial Home Assistant integration that reads a Torqeedo electric outboard's
**TorqTrac** Bluetooth LE telemetry locally - no cloud, no account.

> **Status: experimental.** The protocol was worked out from the official Android and iOS
> apps, and the decoder reads every complete message in a capture from a real motor. The
> integration itself has only run in Home Assistant with a simulated motor so far, and some
> units are not confirmed. See [Unverified](#unverified) and please report what you see.

## Entities

| Entity | Type | Notes |
|---|---|---|
| Battery | sensor | %, only when the motor flags it valid |
| Battery voltage | sensor | V (scaling inferred) |
| Battery current | sensor | A (scaling inferred) |
| Power | sensor | W, same formula as the app |
| Motor speed | sensor | rpm (inferred, see [Unverified](#unverified)) |
| GPS speed | sensor | knots, only when flagged valid |
| Range | sensor | nautical miles, often unknown, see [Range and runtime](#range-and-runtime) |
| Remaining runtime | sensor | minutes, often unknown, see [Range and runtime](#range-and-runtime) |
| Charging | binary sensor | |
| Motor running | binary sensor | on while there is motor speed or at least 10 W |
| Fault | binary sensor | on when the error code is non-zero |
| Error | diagnostic sensor | the error as text, with advice in the `what_to_do` attribute |
| Error code | diagnostic sensor | the number, see [Error codes](#error-codes) |
| Battery details missing | diagnostic binary sensor | on when the motor has no valid battery level, see [Range and runtime](#range-and-runtime) |
| Setup mode, GPS searching | diagnostic binary sensors | |
| Raw frame | diagnostic sensor | hex of the last frame; disabled by default |
| Connection status | diagnostic sensor | why there is no data, see [Connection status](#connection-status) |
| Bluetooth connection | switch | turn off to free the motor for the phone app |
| Record Bluetooth data | switch | see [Recording raw data](#recording-raw-data) |

Entities update every 4 seconds while connected, with current, power and motor speed averaged
over that time. Battery level, errors, charging and the motor starting or stopping show at once.

No position has been found in the motor's messages, so there is no location or device tracker.

### Range and runtime

- **Expect them to be unknown at the dock.** The official app describes range as a live
  GPS-based estimate, so it probably needs the boat to be moving. In a capture from a
  stationary motor, estimates appeared only now and then.
- **If Battery details missing is on,** the battery may not have been entered during the
  motor's setup. The official app says range cannot be shown until it has been. See the
  motor's manual.

## Requirements

- Home Assistant 2024.6 or newer with the Bluetooth integration working.
- A Bluetooth adapter on the HA host **or** an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) with active
  connections, within range of the motor's TorqTrac module. This is local BLE, so the boat
  has to be near it, such as at the dock. While connected, the motor uses one of the proxy's
  connection slots.
- **A Shelly is not enough.** Its Bluetooth relay only passes on broadcasts, and TorqTrac
  sends its data over a connection.
- The module accepts **one Bluetooth connection at a time**. To use the
  TorqTrac phone app, turn off the **Bluetooth connection** switch. Home Assistant
  disconnects and stays off, even after a restart, until you turn it back on. Close the
  phone app first when you do.
- No pairing or PIN is needed (the official app never pairs).

## Installation

### Marketplace or HACS (custom repository)
HACS became the Marketplace in Home Assistant 2026.11. Adding a custom repository there needs
a connected GitHub account.

1. Open **Settings > Marketplace**, or **HACS** on older versions.
2. Add `https://github.com/BeauGiles/ha-torqtrac` as a custom repository, category
   **Integration**.
3. Install **Torqeedo TorqTrac**, then restart Home Assistant.

### Manual
Copy `custom_components/torqeedo_torqtrac` into your `config/custom_components/`
directory and restart Home Assistant.

## Setup

Close the phone app. With the motor powered on and in range, it should appear under
**Settings > Devices & services** as a discovered device. Otherwise use
**Add Integration > Torqeedo TorqTrac** and pick it from the list. If only a listen-only
device such as a Shelly can hear the motor, setup says so.

Home Assistant then connects by itself and stays connected while the motor is in range.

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

These come from the official apps or from one short capture, and have not been compared with
a motor's own display:

- **Voltage = raw / 100 V, current = raw / 10 A.** The app computes watts as
  `(raw_v * raw_a + 500) / 1000`, which only gives watts with these scalings.
  Current is parsed as signed (the app treats it as unsigned).
- **Motor speed = bytes 11-12 in rpm.** They are 0 at idle and reached 1,837 under
  throttle in a real capture. The official apps never read them.
- **Voltage** stayed at exactly 48.00 V under load in that capture, so it may be a nominal
  value. Power would then be an estimate.
- **GPS speed** was flagged valid with no phone connected, so it appears to come from the
  motor. It has not been checked underway.
- **Range and runtime** underway, and what makes the motor send them.
- The meaning of bytes 1-2, 5, 7-10, 13-16 and 28-29. They were always 0 in that capture.
- Behaviour on motors / module firmware other than the one the app targets.

## Help confirm it - capture data

The most useful test is three or four steady throttle settings, held for about 15 seconds
each, with the watts and rpm the motor's own display shows at each. The phone app cannot be
used at the same time, because the motor accepts one connection. Captures while charging, in
reverse, underway or with an error showing help with the unknown bytes.

Home Assistant can make the capture itself, see [Recording raw data](#recording-raw-data). To
capture without it, turn off the **Bluetooth connection** switch first.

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
`capture.jsonl`. Then open an issue with the capture, your notes, and your motor and module
model. If the integration will not connect, the diagnostics download and debug logging
(`logger: logs: custom_components.torqeedo_torqtrac: debug`) help too.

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
- Byte 4: bit 1 battery valid (the apps ask for battery setup when it is not), bit 4 GPS searching, bit 5 speed valid,
  bit 6 range (nm) valid, bit 7 range (min) valid.
- Byte 6: error code (its hex digits are read as decimal, so `0x21` means code 21).
- The iOS app ignores both range values unless the battery is valid. It shows power and
  range averaged over the last 10 messages (about 4 s), as
  this integration does for power, current and motor speed.
- Bytes 11-12 are probably motor rpm (not read by either app).
- The motor often sends range and runtime as 0 but flagged valid. The integration treats
  that as no estimate unless the battery is at 0%.
- Byte 17 battery %; 18-19 voltage; 20-21 current; 22-23 speed (/100 knots);
  24-25 range (/10 nm); 26-27 range (minutes). 16-bit values are big-endian.
- The apps only listen; they never send the motor commands. This integration is read-only too.

### Error codes

From the official app, with its advice shortened. **Fault** turns on for any non-zero code,
**Error code** shows the number, and **Error** shows the meaning with the advice in its
`what_to_do` attribute. Follow the motor's manual if it says something different.

| Code | Meaning | What to do |
|---:|---|---|
| 02 | Motor overheated | Let the motor cool for about 10 minutes. Contact Torqeedo Service after the trip. |
| 03 / 04 | Motor tipped during operation | Lower the motor, then press the on/off button to reset it. |
| 05 | Motor or propeller blocked | Disconnect the motor from its battery or turn off the main switch first. Clear the blockage, turn the propeller one full turn by hand, then reconnect. |
| 06 | Low voltage | The battery is low. After a stop, the motor may still run very slowly. |
| 07 | Motor overcurrent | Continue slowly. Contact Torqeedo Service after the trip. |
| 08 | Circuitry overheated | Let the electronics cool for about 10 minutes. Contact Torqeedo Service after the trip. |
| 21 | Incorrect tiller or remote throttle calibration | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |
| 22 | Magnetic sensor error | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |
| 23 | Throttle out of alignment | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |
| 30 | Motor communication error | Check the cables and connectors for dirt, damage or corrosion, then turn the motor off and on. If it keeps happening, contact Torqeedo Service. |
| 32 | Tiller or remote throttle communication error | Check the cables and connectors for dirt, damage or corrosion, then turn the motor off and on. If it keeps happening, contact Torqeedo Service. |
| 33 | General communication error | No advice in the app. |
| 41 / 42 | Incorrect charging voltage | Use only the Torqeedo charger for this motor. If you already are, leave the battery for a few hours. If it keeps happening, contact Torqeedo Service. |
| 43 | Battery empty | Charge the battery as soon as possible. After a stop, the motor may still run very slowly. |
| 45 | Battery overcurrent | Turn the system off and on, then continue slowly. Battery level and range may not work until the next charge. If it keeps happening, contact Torqeedo Service. |
| 46 | Temperature error | The battery or electronics are too hot or too cold. Wait for the temperature to settle. |
| 48 | Charging temperature error | Let the battery cool. Charging resumes between 0 and 45 °C. |
| 70 | Battery charging error | The battery is outside its charging range of 0 to 55 °C. Disconnect the charger to help it cool, then switch the battery off and on. |
| 71 | Battery temperature error | The battery is outside its operating range of 0 to 55 °C. Stop using it until the temperature settles, then switch it off and on. |
| 72 | Battery circuitry overheated | Let the battery cool, then switch it off and on. |
| 73 | Battery overcurrent | More than 180 A is being drawn. Find and remove the cause, then switch the battery off and on. |
| 74 | Charging error | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 75 | Pyro-fuse blown | Contact Torqeedo Service. |
| 76 | Low voltage | Charge the battery, using only a Torqeedo charger. |
| 77 | Voltage too high during charging | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 78 | Battery over-charged | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 79 | Electronic battery malfunction | Contact Torqeedo Service. |
| 80 | Deep discharge | Contact Torqeedo Service. |
| 81 | Water sensor deployed | The battery senses water. Make sure the top of it is dry, including the water sensor, then switch it off and on. |
| 82 | Battery charge imbalance | Charge each battery to 100% on its own before the next trip. |
| 83 | Software version error | The batteries have different software versions. You can continue, but contact Torqeedo Service for an update. |
| 84 | Battery enumeration error | The motor still works, but only the voltage is shown. Check the batteries and data cables, then repeat battery enumeration as described in the battery manual. |
| 85 | Battery cell imbalance | Leave the charger connected for at least 24 hours after the battery is full. |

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
