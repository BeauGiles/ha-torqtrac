# TorqTrac Bluetooth protocol

How a Torqeedo motor sends its data over TorqTrac Bluetooth LE. This is unofficial and is
written for anyone who wants to read the data, with or without Home Assistant.

## Contents

- [Where this comes from](#where-this-comes-from)
- [Connecting](#connecting)
- [Putting a message together](#putting-a-message-together)
- [Message layout](#message-layout)
- [Worked examples](#worked-examples)
- [Working with the values](#working-with-the-values)
- [Charging](#charging)
- [How the phone apps differ](#how-the-phone-apps-differ)
- [What is not known](#what-is-not-known)
- [Helping](#helping)

## Where this comes from

Two sources: the official Android and iOS (1.6.5) TorqTrac apps, and two captures from the
same real motor. The main one has 273 complete messages, and the motor was not underway. The
second has 156, taken while [charging](#charging). "The capture" below means the main one.
Each part is marked with how sure we are:

| Mark | Meaning |
|---|---|
| **Captured** | Seen in the real capture, and it fits what the apps do |
| **App** | Read from the apps, but never seen in use in the capture |
| **Inferred** | Our own conclusion, not confirmed against the motor's display |

## Connecting

1. Scan for the service UUID below. The motor's name starts with `Torq`.
2. Connect. No pairing or PIN is needed.
3. Subscribe to both notify characteristics. Data starts straight away.

| UUID | Use |
|---|---|
| `746f7271-7472-6163-5f64-6973706c6179` | Service. The bytes spell `torqtrac_display` in ASCII. |
| `746f7271-7472-6163-5f64-6973706c5f31` | Display 1, first half of each message (read, notify) |
| `746f7271-7472-6163-5f64-6973706c5f32` | Display 2, second half of each message (read, notify) |
| `00002a24-0000-1000-8000-00805f9b34fb` | Model number, `Torq Trac` (read) |
| `00002a29-0000-1000-8000-00805f9b34fb` | Manufacturer, `Torqeedo GmbH` (read) |

- **One connection at a time.** While something is connected, nothing else can connect,
  including the phone app. This was confirmed on a real motor.
- **A listen-only receiver is not enough.** The data is sent only over a connection, not in
  the motor's broadcasts.
- **You have to subscribe.** Both characteristics can be read, but on a real motor every plain
  read returned zeros, both before subscribing and after unsubscribing. Valid messages arrived
  while subscribed. A Bluetooth client that can only read and write will not get any data.
- **It is one way.** The apps subscribe and listen. They never send the motor commands, and
  neither characteristic can be written to.

## Putting a message together

The motor sends a message about every 0.4 seconds.

1. **Join the halves.** Display 1 arrives first with 16 bytes, then display 2 with 16 more.
   If a half is missing, drop the other one. Pairing it with the next message would put every
   later message out of step.
2. **Undo the escaping.** A message starts with `AC` and ends with `AD`. If a byte in between
   is `AC`, `AD` or `AE`, the motor sends `AE` and then the byte XOR `0x80`. So `AE 2C` means
   `AC`, `AE 2D` means `AD` and `AE 2E` means `AE`. Do this before using any offset below.
3. **Check the CRC.** The CRC-8 of bytes 1 to 29 must equal byte 30.

Each escape makes the message one byte longer, but the two halves only hold 32 bytes. With
one escape, the closing `AD` is cut off and the message is still complete. With two or more,
the CRC is lost too and the message has to be dropped. In the capture, 21 of the 273 messages
had an escaped byte.

The CRC is the Dallas/Maxim one: polynomial `0x31`, reflected (`0x8C`), starting at 0. The
CRC of the ASCII text `123456789` is `0xA1`.

```python
def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc
```

## Message layout

Offsets count from 0, after undoing the escaping. Two-byte values are big-endian.

| Bytes | Meaning | Unit | How sure |
|---:|---|---|---|
| 0 | Start, always `AC` | | **Captured** |
| 1-2 | Not known, always 0 | | |
| 3 | Flags, see below | | **App** |
| 4 | Flags, see below | | **Captured** |
| 5 | Not known, always 0 | | |
| 6 | [Error code](error-codes.md), 0 for none | hex digits read as decimal | **App** |
| 7-10 | Not known, always 0 | | |
| 11-12 | Motor speed | rpm | **Inferred** |
| 13-16 | Not known, always 0 | | |
| 17 | Battery level | % | **Captured** |
| 18-19 | Battery voltage | 0.01 V | **Inferred** |
| 20-21 | Battery current, signed | 0.1 A | **Inferred** |
| 22-23 | GPS speed | 0.01 knots | **App** |
| 24-25 | Range | 0.1 nautical miles | **Captured** |
| 26-27 | Remaining runtime | minutes | **Captured** |
| 28-29 | Not known, always 0 | | |
| 30 | CRC-8 | | **Captured** |
| 31 | End, `AD` | | **Captured** |

"Always 0" means in both captures.

### Flags

| Byte | Bit | Meaning when set | How sure |
|---:|---:|---|---|
| 3 | 2 | Charging, but not set in our [charging capture](#charging) | **App** |
| 3 | 3 | Setup mode | **App** |
| 4 | 1 | Battery level is valid | **Captured** |
| 4 | 4 | Searching for GPS | **App** |
| 4 | 5 | GPS speed is valid | **Captured** |
| 4 | 6 | Range is valid | **Captured** |
| 4 | 7 | Remaining runtime is valid | **Captured** |

Bit 0 is the lowest bit.

## Worked examples

These are real messages from the capture.

### Motor running

```text
ac000000820000000000000340000000003a12c0001f0000000000000000afad
```

| Bytes | Value | Meaning |
|---:|---|---|
| 4 | `82` | Bits 1 and 7: battery level and runtime are valid |
| 6 | `00` | No error |
| 11-12 | `0340` | 832 rpm |
| 17 | `3a` | 58% |
| 18-19 | `12c0` | 4800, so 48.00 V |
| 20-21 | `001f` | 31, so 3.1 A |
| 26-27 | `0000` | Runtime is 0 although it is flagged valid, so there is no estimate |
| 30 | `af` | CRC |

Power is (4800 x 31 + 500) / 1000, rounded down: 149 W.

### With a range estimate

```text
ac000000e20000000000000000000000003a12c000000000012c056d0000a2ad
```

Byte 4 is `e2`, so battery level, GPS speed, range and runtime are all valid. Range is `012c`
(300, so 30.0 nautical miles), runtime is `056d` (1389 minutes) and speed is 0.

### With an escaped byte

```text
ac000000820000000000000000000000003a12c000000000000000000000ae2c
```

The last two bytes, `ae 2c`, are one escaped byte: `2c` XOR `80` is `ac`, which is the CRC. The
closing `ad` was cut off because the escape used up its place.

## Working with the values

- **Power.** The apps calculate it as `(voltage * current + 500) / 1000` from the raw numbers.
  That gives watts only if voltage is in 0.01 V and current in 0.1 A, which is where those
  units come from.
- **Voltage** stayed at exactly 48.00 V under load in the capture. It may be a nominal value,
  which would make power an estimate.
- **Motor running.** Both apps count the motor as running at 10 W or more when they record a
  trip. Motor speed above 0 is another sign, but either value can drop to 0 for a single
  message while the motor turns.
- **Range and runtime of 0.** The motor often flags these as valid while sending 0. Treat that
  as no estimate unless the battery is at 0%.
- **When range appears.** The app describes it as a live GPS-based estimate, so it probably
  needs the boat to be moving. It appeared only now and then in the capture.
- **Readings jump about.** Averaging power and motor speed over about 4 seconds gives steadier
  numbers. Do not average the error code or battery level.

## Charging

**The motor we tested does not send its charging power.** Its own display showed 390 W, 49
hours remaining and 64% while charging with the motor stopped. All 156 messages, over about
63 seconds, were identical:

```text
ac000000220000000000000000000000004012c00000000000000000000046ad
```

| Bytes | Value | Meaning |
|---:|---|---|
| 3 | `00` | The charging flag is **not** set |
| 4 | `22` | Battery level and GPS speed are valid, range and runtime are not |
| 17 | `40` | 64%, the same as the display |
| 18-19 | `12c0` | 48.00 V, the same as when not charging |
| 20-21 | `0000` | 0 A, where 390 W at 48 V would be about 8 A |
| 26-27 | `0000` | No runtime, although the display showed one |

The bytes not known were all 0 too, so the charging power is not hidden in one of them. The
display gets the figure some other way.

This is one motor at one point in its charge. Other models or firmware may differ, and
unplugging the charger during a capture has not been tried.

## How the phone apps differ

| | Phone apps | This integration |
|---|---|---|
| Escaped messages | iOS does not undo the escaping and drops them | Decoded |
| Motor speed | Not read by either app | Shown, as **Inferred** |
| Current | Android reads it as unsigned | Signed, so it can be negative |
| Range without a valid battery level | Not shown by iOS | Unknown |
| Averaging | iOS averages power, range and runtime over up to 10 messages, about 4 seconds | Averages current, power and motor speed over 4 seconds |
| An error byte such as `0x2B` | iOS would show code 02 | Shown as unlisted |

## What is not known

- Whether motor speed, voltage, current and power match the motor's own display while the motor
  runs. While charging, current and power do not.
- What bytes 1-2, 5, 7-10, 13-16 and 28-29 are for, and the unused bits in bytes 3 and 4.
- What exactly makes the motor send a range estimate.
- What makes the motor set the charging flag, if anything does.
- What changes in reverse, underway or with an error.
- Where GPS speed comes from. It was flagged valid with no phone connected, so it seems to
  come from the motor.
- Whether other motors or module versions use the same layout.

## Helping

The most useful test is three or four steady throttle settings, held for about 15 seconds
each, with the watts and rpm that the motor's own display shows at each. The
[README](../README.md#help-confirm-it) explains how to record the data and send it.

Not affiliated with or endorsed by Torqeedo GmbH. Do not rely on this for navigation or
safety.
