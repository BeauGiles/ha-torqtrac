# Torqeedo TorqTrac error codes

The error codes that a Torqeedo motor sends over TorqTrac Bluetooth, what they mean and what
to do about them. You do not need Home Assistant to use this list.

The meanings come from the official TorqTrac app and the advice is a shortened version of
the app's. It is unofficial. **Follow your motor's or battery's manual if it says something
different**, and contact Torqeedo Service if you are unsure. No motor error has been seen in
a real capture yet.

## Contents

- [Codes](#codes)
- [How the motor sends a code](#how-the-motor-sends-a-code)
- [Messages the phone app makes itself](#messages-the-phone-app-makes-itself)
- [In Home Assistant](#in-home-assistant)

## Codes

The groups are ours, to make the list easier to scan. The app does not group them.

### Motor

| Code | Byte | Meaning | What to do |
|---:|---|---|---|
| 02 | `0x02` | Motor overheated | Let the motor cool for about 10 minutes. Contact Torqeedo Service after the trip. |
| 03 | `0x03` | Motor tipped during operation | Lower the motor, then press the on/off button to reset it. |
| 04 | `0x04` | Motor tipped during operation | Lower the motor, then press the on/off button to reset it. |
| 05 | `0x05` | Motor or propeller blocked | Disconnect the motor from its battery or turn off the main switch first. Clear the blockage, turn the propeller one full turn by hand, then reconnect. |
| 06 | `0x06` | Low voltage | The battery is low. After a stop, the motor may still run very slowly. |
| 07 | `0x07` | Motor overcurrent | Continue slowly. Contact Torqeedo Service after the trip. |
| 08 | `0x08` | Circuitry overheated | Let the electronics cool for about 10 minutes. Contact Torqeedo Service after the trip. |

### Throttle

| Code | Byte | Meaning | What to do |
|---:|---|---|---|
| 21 | `0x21` | Incorrect tiller or remote throttle calibration | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |
| 22 | `0x22` | Magnetic sensor error | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |
| 23 | `0x23` | Throttle out of alignment | Recalibrate the tiller or remote throttle: hold its cal (or unit) button for 10 seconds, follow the display, then turn the system off and on. If it keeps happening, contact Torqeedo Service. |

### Communication

| Code | Byte | Meaning | What to do |
|---:|---|---|---|
| 30 | `0x30` | Motor communication error | Check the cables and connectors for dirt, damage or corrosion, then turn the motor off and on. If it keeps happening, contact Torqeedo Service. |
| 32 | `0x32` | Tiller or remote throttle communication error | Check the cables and connectors for dirt, damage or corrosion, then turn the motor off and on. If it keeps happening, contact Torqeedo Service. |
| 33 | `0x33` | General communication error | No advice in the app. |

### Battery and charging

| Code | Byte | Meaning | What to do |
|---:|---|---|---|
| 41 | `0x41` | Incorrect charging voltage | Use only the Torqeedo charger for this motor. If you already are, leave the battery for a few hours. If it keeps happening, contact Torqeedo Service. |
| 42 | `0x42` | Incorrect charging voltage | Use only the Torqeedo charger for this motor. If you already are, leave the battery for a few hours. If it keeps happening, contact Torqeedo Service. |
| 43 | `0x43` | Battery empty | Charge the battery as soon as possible. After a stop, the motor may still run very slowly. |
| 45 | `0x45` | Battery overcurrent | Turn the system off and on, then continue slowly. Battery level and range may not work until the next charge. If it keeps happening, contact Torqeedo Service. |
| 46 | `0x46` | Temperature error | The battery or electronics are too hot or too cold. Wait for the temperature to settle. |
| 48 | `0x48` | Charging temperature error | Let the battery cool. Charging resumes between 0 and 45 °C. |

### Battery pack

| Code | Byte | Meaning | What to do |
|---:|---|---|---|
| 70 | `0x70` | Battery charging error | The battery is outside its charging range of 0 to 55 °C. Disconnect the charger to help it cool, then switch the battery off and on. |
| 71 | `0x71` | Battery temperature error | The battery is outside its operating range of 0 to 55 °C. Stop using it until the temperature settles, then switch it off and on. |
| 72 | `0x72` | Battery circuitry overheated | Let the battery cool, then switch it off and on. |
| 73 | `0x73` | Battery overcurrent | More than 180 A is being drawn. Find and remove the cause, then switch the battery off and on. |
| 74 | `0x74` | Charging error | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 75 | `0x75` | Pyro-fuse blown | Contact Torqeedo Service. |
| 76 | `0x76` | Low voltage | Charge the battery, using only a Torqeedo charger. |
| 77 | `0x77` | Voltage too high during charging | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 78 | `0x78` | Battery over-charged | Disconnect the charger, then switch the battery off and on. Use only a Torqeedo charger. |
| 79 | `0x79` | Electronic battery malfunction | Contact Torqeedo Service. |
| 80 | `0x80` | Deep discharge | Contact Torqeedo Service. |
| 81 | `0x81` | Water sensor deployed | The battery senses water. Make sure the top of it is dry, including the water sensor, then switch it off and on. |
| 82 | `0x82` | Battery charge imbalance | Charge each battery to 100% on its own before the next trip. |
| 83 | `0x83` | Software version error | The batteries have different software versions. You can continue, but contact Torqeedo Service for an update. |
| 84 | `0x84` | Battery enumeration error | The motor still works, but only the voltage is shown. Check the batteries and data cables, then repeat battery enumeration as described in the battery manual. |
| 85 | `0x85` | Battery cell imbalance | Leave the charger connected for at least 24 hours after the battery is full. |

Some meanings appear twice. 06 and 76 are both low voltage, and 45 and 73 are both battery
overcurrent, but the app gives each its own advice.

## How the motor sends a code

The code is byte 6 of each message (see [protocol.md](protocol.md)). `0x00` means no error.
Read the two hex digits as if they were decimal:

| Byte | Code | |
|---|---:|---|
| `0x00` | none | No error |
| `0x02` | 02 | Motor overheated |
| `0x21` | 21 | Incorrect tiller or remote throttle calibration. It is not 33, which is what `0x21` equals in decimal. |
| `0x2B` | none | Not a decimal number, so not a code on this list |

The iOS app reads only the digits before the first letter, so it would treat `0x2B` as code
02. It is safer to show such a value as unknown. None has been seen from a real motor.

## Messages the phone app makes itself

The app also has four messages with five-digit numbers. The app makes these itself. The
motor never sends them, and they are not motor faults.

| App number | Meaning | What to do |
|---:|---|---|
| 10996 | Range cannot be shown because no battery was entered during the motor's setup | Enter the battery details in the motor's setup, as described in its manual. |
| 10997 | The connection to the motor was lost | Check that you are in range, the motor is on, and its plugs are clean and fully connected. |
| 10998 | Location is turned off on the phone | Turn on location in the phone's settings. |
| 10999 | Bluetooth is turned off on the phone | Turn on Bluetooth in the phone's settings. |

The iOS app shows 10996 when the motor says its battery level is not valid (byte 4, bit 1).

## In Home Assistant

This integration shows the code in several ways:

- **Fault** turns on for any error, including ones not on this list.
- **Error** shows the meaning. Its `what_to_do` attribute has the advice and `raw_value` has
  the byte the motor sent. Anything not on this list shows as "Unlisted error".
- **Error code** shows the number, or unknown if the byte is not a decimal number.
- **Battery details missing** is the equivalent of 10996, and **Connection status** covers
  10997.

Found a code that is not here, or advice that is wrong? Please
[open an issue](https://github.com/BeauGiles/ha-torqtrac/issues) with the code and your motor
and battery models.
