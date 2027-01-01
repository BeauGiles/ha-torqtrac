# Torqeedo for Home Assistant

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
| Charging | binary sensor | may stay off while charging, see [Charging](#charging) |
| Motor running | binary sensor | on while there is motor speed or at least 10 W |
| Fault | binary sensor | on when the error code is non-zero |
| Error | diagnostic sensor | the error as text, with advice in the `what_to_do` attribute |
| Error code | diagnostic sensor | the number, or unknown if the motor sends something that is not a code, see [Error codes](docs/error-codes.md) |
| Battery details missing | diagnostic binary sensor | on when the motor has no valid battery level, see [Range and runtime](#range-and-runtime) |
| Setup mode, GPS searching | diagnostic binary sensors | |
| Last outing start, end, battery used, top speed, peak power, energy, distance, running time | sensors | see [Outings](#outings) |
| Last outing average speed, average power, energy per nautical mile | sensors | see [Outings](#outings) |
| Outing | event | fired when an outing ends |
| Estimated range, battery change since last outing, usable battery energy | sensors | see [What is worked out for you](#what-is-worked-out-for-you) |
| Not heard lately, battery storage warning | binary sensors | see [Warnings](#warnings) |
| Total energy, distance and running time | sensors | counted during outings |
| Last data received | diagnostic sensor | when the motor last sent a reading, kept while it is away; moves at most once a minute |
| Raw frame | diagnostic sensor | hex of the last frame; disabled by default |
| Connection status | diagnostic sensor | why there is no data, see [Connection status](#connection-status) |
| Bluetooth connection | switch | turn off to free the motor for the phone app |
| Record Bluetooth data | switch | see [Recording raw data](#recording-raw-data) |

Entities update every 4 seconds while connected, with current, power and motor speed averaged
over that time. Battery level, errors, charging and the motor starting or stopping show at once.

No position has been found in the motor's messages, so there is no location or device tracker.

### While the motor is away

A motor is often only switched on now and then. Battery, voltage, range, remaining runtime,
error, error code, fault and battery details missing keep their last value, also after a
restart. Their `live` attribute is `false` then, and `last_reading_at` says when it was read.
Range and remaining runtime keep the last estimate there was.

The other readings become unavailable, because an old value would mislead. To have everything
become unavailable, turn off **Keep last reading** in the motor's options.

### Outings

An outing starts when the motor runs and ends once it has not run for 90 minutes, which you
can change in the motor's options. The **Last outing** sensors are filled in when it ends.

- Energy and distance are worked out from the messages that arrived. If the motor was running
  when a gap of more than 10 seconds began, the `incomplete` attribute is on and they will read
  low. Switching off while stopped does not count.
- Average speed, average power and energy per nautical mile only count time and distance with
  the motor running.
- Distance comes from GPS speed, ignoring anything under 0.5 knots. It is only counted during
  an outing, so it includes drifting or sailing between runs but not before the first one.
- An outing with less than 30 seconds of running does not replace the last one. It still
  counts towards the totals.
- Energy comes from voltage and current, whose units are [not confirmed](#unverified).

The **Outing** event carries the whole summary, for a trip log or a notification:

```yaml
automation:
  - alias: Outing summary
    triggers:
      - trigger: state
        entity_id: event.torqeedo_outing
        not_from: unavailable
    actions:
      - action: notify.notify
        data:
          message: >-
            {{ trigger.to_state.attributes.distance_nm }} nm,
            {{ trigger.to_state.attributes.battery_used }}% used
```

### What is worked out for you

These are estimates from your own outings, and are unknown until there is enough to go on.

- **Estimated range** is the current battery level times the distance under motor per percent,
  over the last 20 outings that used at least 5%. It runs to an empty battery, so keep a
  reserve. Wind, tide and load change it.
- **Battery change since last outing** is positive after charging and negative after a drain.
- **Usable battery energy** is the energy counted per percent used, as a full battery, taken
  from the last 5 outings that used at least 10%. Watch it over seasons rather than trusting
  one figure. It relies on the voltage and current units being right.

Incomplete outings are left out of range and usable energy.

### Warnings

- **Battery storage warning** is on below 20% or 43 V, and above 40% once the motor has not run
  for 4 weeks. These levels are from the manual for Torqeedo's Power 48-5000 battery. Other
  batteries differ, so check yours and change them in the motor's options. It works from the
  last reading, which may be old.
- **Not heard lately** is on when nothing has arrived for 14 days. The motor may just have been
  off, or the adapter or proxy near it may have stopped.

### Charging

- **Charging power is not available.** In a capture from a charging motor, its display showed
  390 W but the Bluetooth data had 0 A, so **Power** would show 0 W.
- **The Charging sensor may stay off.** The official app reads a charging flag, but this motor
  did not set it while charging.
- **To measure charging,** use a power-monitoring smart plug rated for the charger. It reads
  the power at the wall, which includes the charger's losses.

This was one motor. The [protocol document](docs/protocol.md#charging) has the details.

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
3. Install **Torqeedo**, then restart Home Assistant.

### Manual
Copy `custom_components/torqeedo` into your `config/custom_components/`
directory and restart Home Assistant.

## Setup

Close the phone app. With the motor powered on and in range, it should appear under
**Settings > Devices & services** as a discovered device. Otherwise use
**Add Integration > Torqeedo** and pick it from the list. If only a listen-only
device such as a Shelly can hear the motor, setup says so.

Home Assistant then connects by itself and stays connected while the motor is in range.

## Example automations

Replace `torq1` with your motor's name as it appears in the entity IDs.

Send the error and the advice to your phone when a fault appears:

```yaml
alias: Motor fault
triggers:
  - trigger: state
    entity_id: binary_sensor.torq1_fault
    from: "off"
    to: "on"
actions:
  - action: notify.notify
    data:
      title: "Motor fault: {{ state_translated('sensor.torq1_error') }}"
      message: >-
        {{ state_attr('sensor.torq1_error', 'what_to_do')
           or 'See the error code list.' }}
```

Say when the motor has charged to 80%. This does not use the Charging sensor, because it
[may stay off](#charging):

```yaml
alias: Motor charged to 80%
triggers:
  - trigger: numeric_state
    entity_id: sensor.torq1_battery
    above: 79
actions:
  - action: notify.notify
    data:
      message: The motor battery has reached 80%.
```

## Recording raw data

Turn on **Record Bluetooth data** to save everything the motor sends, including messages the
integration rejects. It is off by default and stays on across restarts until you turn it off.

- Recordings are kept in `config/torqeedo`, outside Home Assistant's history. They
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

The log has one line when the motor is lost and one when it returns. On Home Assistant 2026.6
or newer the first also names your adapters and proxies, with the connection slots each has
free. To see these lines, set the `custom_components.torqeedo` log level to `info`.

## Removing the integration

1. Open **Settings > Devices & services > Torqeedo**.
2. Open the menu beside the motor's entry and choose **Delete**. This also deletes its
   recordings. The motor may then show up again as discovered, which you can ignore.
3. Remove **Torqeedo** in the Marketplace or HACS, or delete
   `config/custom_components/torqeedo` if you installed it manually.
4. Restart Home Assistant.

## Tested motors

| Motor | Result |
|---|---|
| One TorqTrac module reporting 48 V | All complete messages in two captures decoded: 273 with the motor stopped and running, and 156 while charging. Not yet run live in Home Assistant. |

If yours works, or does not, please open an issue with the motor and module model.

## Unverified

Only the battery level has been compared with a motor's own display, at one reading while
charging, and it matched. Still to confirm:

- **Motor speed** is inferred. The official apps never read it.
- **Voltage and current** units are inferred from how the apps calculate power.
- **Voltage** stayed at exactly 48.00 V under load in the capture, so it may be a nominal
  value. Power would then be an estimate.
- **GPS speed, range and runtime** have not been checked underway.

The [protocol document](docs/protocol.md#what-is-not-known) has the full list.

## Help confirm it

The most useful test is three or four steady throttle settings, held for about 15 seconds
each, with the watts and rpm the motor's own display shows at each. The phone app cannot be
used at the same time, because the motor accepts one connection. Captures in reverse,
underway, with an error showing, or while the charger is plugged in and unplugged help with
the unknown bytes.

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
(`logger: logs: custom_components.torqeedo: debug`) help too.

## Reference documents

These are useful without Home Assistant too:

- **[Error codes](docs/error-codes.md):** every code, what it means and what to do.
- **[Bluetooth protocol](docs/protocol.md):** how to connect, the message layout and real
  examples worked through.

## Development

The message parser (`protocol.py`) does not need Home Assistant. Its tests, and the checks
that keep the documents in step with the code, run with plain Python:

```bash
python3 tests/test_protocol.py
```

The rest is tested in Home Assistant with a simulated motor. With
[uv](https://docs.astral.sh/uv/):

```bash
uv run --no-project --python 3.14 --with-requirements tests/ha/requirements.txt pytest tests/ha
```

## Disclaimer

Not affiliated with or endorsed by Torqeedo GmbH. "Torqeedo" and "TorqTrac" are
trademarks of their owner. Provided as-is under the MIT license; do not rely on it for
navigation or safety decisions.
