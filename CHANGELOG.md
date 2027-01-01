# Changelog

## 0.2.0

- An outing now ends after 90 minutes without the motor running, up from 15, so a stop for lunch stays in the same outing. Switching the motor off during a stop no longer marks the outing as incomplete.
- Add an **Outing** event, fired when an outing ends, with its summary.
- Add an estimated range worked out from your own past outings, and the battery charge gained or lost since the last outing.
- Add average speed, average power and energy per nautical mile for the last outing, and an estimate of the battery's usable energy.
- Add warnings for a battery left at an unsuitable level and for a motor not heard for a while, with options for both. The storage levels follow the Power 48-5000 manual.

## 0.1.0

- Keep the last reading while the motor is away. Battery, voltage, range, remaining runtime, error, error code, fault and battery details missing now stay on show, survive a restart, and have `live` and `last_reading_at` attributes. Power, current, GPS speed, motor speed, motor running, charging, setup mode and GPS searching still become unavailable.
- **Check your automations and cards:** anything that treated an unavailable battery level as "the motor is away" should use the `live` attribute or the connection status instead. Turn off **Keep last reading** in the motor's options for the old behaviour.
- Add sensors for the last outing: start, end, battery used, top speed, peak power, energy, distance and running time.
- Add lifetime totals for energy, distance and running time.
- Add options for keeping the last reading and for how long the motor must be idle before an outing ends.

## 0.0.3

- Rename the integration from Torqeedo TorqTrac to Torqeedo.
- Add a Last data received sensor, which shows when the motor last sent a reading. It stays readable while the motor is away, survives a restart and moves at most once a minute.

## 0.0.2

- **Breaking:** the integration's domain is now `torqeedo` instead of `torqeedo_torqtrac`. Delete the motor's entry before updating, which also deletes its recordings, then update, restart and add the motor again. Any `custom_components.torqeedo_torqtrac` log setting needs the new name.
- Document that charging power is not in the motor's Bluetooth data and that the Charging sensor may stay off, and stop the 80% example automation relying on it.
- Add short advice for each error, in the error sensor's `what_to_do` attribute.
- Add two reference documents: the [error codes](docs/error-codes.md) and the [Bluetooth protocol](docs/protocol.md).
- Fix some unlisted error values showing the name of a different error. They now show as an unlisted error, with the raw value in an attribute.
- Fix the connection status getting stuck on Connecting when the Bluetooth connection switch is turned on twice.
- Stop using a Home Assistant feature that will be removed in 2027.8.
- Let a motor that was added by hand be discovered again after it is removed.
- Log once when the motor is lost, with the reason, and once when it returns.
- Add free connection slots to the diagnostics download.
- Add icons, and link the device to its Bluetooth address.
- Add example automations and removal steps to the README, and run Home Assistant tests on every change.
- Add a Battery details missing sensor for when the motor has no valid battery level.
- Bring the README up to date, including why range is often unknown and why a Shelly is not enough.
- Fix readings staying at their last values when the motor goes quiet without disconnecting. Entities become unavailable after 30 seconds and the connection is reopened.
- Fix the manufacturer and model not being shown for the device.
- Update entities every 4 seconds, with current, power and motor speed averaged, instead of on every message. Important changes still show at once.
- Connect as soon as the motor is heard instead of waiting up to 2 minutes.
- Add a Record Bluetooth data switch that saves everything the motor sends, up to a size limit.
- Add a diagnostics download with connection details and the recording, and `tools/extract.py` to unpack it.
- Add motor speed (rpm) and motor running. The rpm reading is inferred from a real capture and not yet confirmed.
- Add an error sensor that shows the error as text.
- Range and remaining runtime are unknown instead of 0 when the motor has no estimate.
- Add a Bluetooth connection switch that disconnects from the motor so the phone app can use it. The setting is kept across restarts.
- Add a connection status sensor that says why there is no data, including when only a listen-only device such as a Shelly can hear the motor.
- Say so in manual setup when a motor can be heard but not connected to.
- Only list motors in manual setup that Home Assistant can connect to, not ones heard only by a listen-only scanner.
- Fix readings stalling after a lost or stray notification put the two message halves out of step.
- Fix valid frames being rejected when they contain escaped bytes.
- Range and remaining runtime are unknown while the battery level is not valid, as in the official app.
- Add error codes 83 to 85.
- Add `tools/probe.py`, a pass/fail check that runs on a Mac.

## 0.0.1

First experimental release. Not yet tested on real hardware.

- Automatic discovery of Torqeedo TorqTrac motors over Bluetooth LE (local push, no cloud).
- Sensors: battery %, voltage, current, power, GPS speed, range (nautical miles and minutes), error code, raw frame (disabled by default).
- Binary sensors: charging, fault, setup mode, GPS searching.
- Entities go unavailable when the link drops or no valid data arrives for 30 seconds.
- `tools/capture.py` for capturing raw frames from a real motor.
- Brand icons and logos.
- Voltage and current scaling is inferred from the official app and still unverified.
