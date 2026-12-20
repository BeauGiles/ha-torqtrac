#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["bleak>=1.0"]
# ///
"""Check a TorqTrac motor from a Mac, stage by stage, with a pass/fail report.

    uv run tools/probe.py                     # scan, connect, listen for 2 minutes
    uv run tools/probe.py --seconds 600       # listen for longer
    uv run tools/probe.py --scan-only         # just list nearby BLE devices
    uv run tools/probe.py --address <UUID>    # pick a device from that list
    uv run tools/probe.py --replay FILE       # redo the report from a saved log

Run it from Terminal.app and allow Bluetooth when asked. macOS kills it ("abort",
exit 134) if it is started from an app that has no Bluetooth permission text, such
as the Claude app.

Close the TorqTrac phone app first: the module accepts one connection.

While it listens, type what the motor's display shows and press Enter, for example
"87% 250W 1200rpm". Notes are saved beside the frame they were typed against,
which is how the inferred voltage and current scaling gets confirmed.

Nothing is written to the motor beyond subscribing to its notifications.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import pathlib
import signal
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "torqtrac_protocol", ROOT / "custom_components/torqeedo_torqtrac/protocol.py"
)
proto = importlib.util.module_from_spec(_spec)
sys.modules["torqtrac_protocol"] = proto
_spec.loader.exec_module(proto)

# Frame bytes whose meaning is not known yet (see docs/protocol.md)
UNKNOWN_BYTES = [0, 1, 2, 5, *range(7, 17), 28, 29]


def describe(d) -> str:
    def show(value, unit):
        return "--" if value is None else f"{value}{unit}"

    flags = [n for n in ("charging", "setup_mode", "gps_searching") if getattr(d, n)]
    return (
        f"{show(d.battery_percent, '%')}  {d.voltage:.2f}V  {d.current:.1f}A  "
        f"{d.power_w}W  {d.motor_rpm}rpm?  {show(d.speed_knots, 'kn')}  {show(d.range_nm, 'nm')}  "
        f"{show(d.range_minutes, 'min')}  err=0x{d.error_raw:02x}"
        + (f"  [{', '.join(flags)}]" if flags else "")
    )


class Recorder:
    """Decodes notifications the way the integration does and keeps statistics."""

    def __init__(self, log=None) -> None:
        self.log = log
        self.assembler = proto.FrameAssembler()
        self.parts: dict[str, bytes] = {}
        self.counts = {proto.CHAR_DISPLAY_1: 0, proto.CHAR_DISPLAY_2: 0}
        self.lengths: dict[str, set[int]] = {u: set() for u in self.counts}
        self.frames: list = []
        self.bad: list[bytes] = []
        self.valid_any_order: set[bytes] = set()
        self.notes: list[tuple[str, object]] = []
        self.last_printed = (None, 0.0)

    def write(self, kind: str, t: float, **data) -> None:
        if self.log:
            self.log.write(json.dumps({"t": t, "kind": kind, **data}) + "\n")
            self.log.flush()

    def notification(self, uuid: str, payload: bytes, t: float) -> None:
        uuid = uuid.lower()
        self.write("notify", t, char=uuid, hex=payload.hex())
        if uuid not in self.counts:
            return
        self.counts[uuid] += 1
        self.lengths[uuid].add(len(payload))

        # Independent of the assembler: do the latest two halves make a valid frame?
        # If so but the assembler disagrees, the halves are being paired wrongly.
        self.parts[uuid] = payload
        if len(self.parts) == 2:
            joined = self.parts[proto.CHAR_DISPLAY_1] + self.parts[proto.CHAR_DISPLAY_2]
            if proto.parse_frame(joined):
                self.valid_any_order.add(joined)

        frame = self.assembler.feed(uuid, payload)
        if frame is None:
            return
        stamp = time.strftime("%H:%M:%S", time.localtime(t))
        parsed = proto.parse_frame(frame)
        if parsed is None:
            self.bad.append(frame)
            if len(self.bad) <= 5:
                print(f"{stamp}  BAD FRAME ({len(frame)} bytes)  {frame.hex()}")
            return
        self.frames.append(parsed)
        text = describe(parsed)
        # Print changes, at most once a second; everything still goes in the log.
        if text != self.last_printed[0] and t - self.last_printed[1] >= 1:
            print(f"{stamp}  {text}")
            self.last_printed = (text, t)

    def note(self, text: str, t: float) -> None:
        self.write("note", t, text=text)
        self.notes.append((text, self.frames[-1] if self.frames else None))


def report(rec: Recorder) -> bool:
    """Print the summary. True when the integration should be able to read this motor."""
    results: list[bool] = []

    def check(ok: bool, text: str, hint: str = "") -> None:
        results.append(ok)
        print(f"  [{'PASS' if ok else 'FAIL'}] {text}")
        if hint and not ok:
            print(f"         {hint}")

    print("\n== Report ==")
    one, two = rec.counts[proto.CHAR_DISPLAY_1], rec.counts[proto.CHAR_DISPLAY_2]
    check(
        one > 0 and two > 0,
        f"Both halves arriving (display-1: {one}, display-2: {two})",
        "Is the motor switched on? Standby may send nothing.",
    )
    for uuid, name in ((proto.CHAR_DISPLAY_1, "display-1"), (proto.CHAR_DISPLAY_2, "display-2")):
        if rec.lengths[uuid]:
            print(f"         {name} payload sizes: {sorted(rec.lengths[uuid])} bytes")

    total = len(rec.frames) + len(rec.bad)
    if total:
        check(
            len(rec.frames) >= 0.9 * total,
            f"Checksums valid ({len(rec.frames)} of {total} frames)",
            "Frame layout or CRC differs from the app's; keep the log.",
        )
        decoded = {f.raw for f in rec.frames}
        missed = rec.valid_any_order - decoded
        if missed and rec.bad:
            print(
                f"  [WARN] {len(missed)} distinct valid frames were lost to wrong pairing of\n"
                "         halves. FrameAssembler got out of step; the data itself is fine."
            )

    if rec.frames:
        def spread(values):
            values = [v for v in values if v is not None]
            return f"{min(values)} to {max(values)}" if values else "never flagged valid"

        fs = rec.frames
        socs = [f.battery_percent for f in fs if f.battery_percent is not None]
        check(all(0 <= s <= 100 for s in socs), f"Battery %: {spread(socs)}")
        volts = [f.voltage for f in fs]
        check(
            all(10 <= v <= 60 for v in volts),
            f"Voltage plausible: {spread(volts)} V",
            "Raw / 100 is an inferred scaling and may be wrong.",
        )
        print(f"         Current: {spread([f.current for f in fs])} A (scaling inferred)")
        print(f"         Power:   {spread([f.power_w for f in fs])} W")
        print(f"         RPM?:    {spread([f.motor_rpm for f in fs])}")
        print(f"         Speed:   {spread([f.speed_knots for f in fs])} kn")
        print(f"         Range:   {spread([f.range_nm for f in fs])} nm, "
              f"{spread([f.range_minutes for f in fs])} min")
        print(f"         Error bytes seen: {sorted({hex(f.error_raw) for f in fs})}")

        print("\n  Unknown bytes (index: values seen)")
        for i in UNKNOWN_BYTES:
            values = sorted({proto.unescape(f.raw)[i] for f in fs})
            shown = " ".join(f"{v:02x}" for v in values[:12])
            more = f" ... {len(values)} values" if len(values) > 12 else ""
            print(f"    {i:>2}: {shown}{more}")

    if rec.notes:
        print("\n  Your notes against the decoded frame")
        for text, frame in rec.notes:
            print(f"    {text!r}\n      -> {describe(frame) if frame else 'no frame yet'}")

    ok = all(results) and bool(rec.frames)
    print("\n" + ("PASS: the integration's parser can read this motor." if ok
                  else "FAIL: see above. The saved log is what is needed to fix it."))
    if ok:
        print("Scaling is only confirmed if the values match the motor's own display.")
    return ok


def replay(path: pathlib.Path) -> bool:
    rec = Recorder()
    for line in path.read_text().splitlines():
        row = json.loads(line)
        # tools/capture.py logs have no "kind"; they are all notifications.
        if row.get("kind", "notify") == "notify":
            rec.notification(row["char"], bytes.fromhex(row["hex"]), row["t"])
        elif row["kind"] == "note":
            rec.note(row["text"], row["t"])
    return report(rec)


def is_torqtrac(device, adv) -> bool:
    name = adv.local_name or device.name or ""
    return name.startswith("Torq") or proto.SERVICE_UUID in (
        u.lower() for u in adv.service_uuids
    )


async def scan(args):
    """Return the chosen device, or None after listing what was nearby."""
    from bleak import BleakScanner

    print(f"== Scanning (up to {args.scan_seconds}s) ==")
    seen: dict = {}
    matched = asyncio.Event()

    def wanted(device, adv) -> bool:
        if args.address:
            return device.address.lower() == args.address.lower()
        return is_torqtrac(device, adv)

    def on_advert(device, adv) -> None:
        seen[device.address] = (device, adv)
        if wanted(device, adv):
            matched.set()

    async with BleakScanner(on_advert):
        try:
            if args.scan_only:
                await asyncio.sleep(args.scan_seconds)
            else:
                await asyncio.wait_for(matched.wait(), args.scan_seconds)
                await asyncio.sleep(2)  # let a nearer second motor show up
        except asyncio.TimeoutError:
            pass

    ranked = sorted(seen.values(), key=lambda x: x[1].rssi, reverse=True)
    matches = [x for x in ranked if wanted(*x)]
    if args.scan_only or not matches:
        print(f"{len(ranked)} BLE devices nearby, strongest first:")
        for device, adv in ranked:
            mark = "  <-- TorqTrac" if is_torqtrac(device, adv) else ""
            print(f"  {adv.rssi:>4} dBm  {device.address}  "
                  f"{adv.local_name or device.name or '(no name)'}{mark}")
        return None
    for device, adv in matches:
        print(f"  Found {adv.local_name or device.name} {device.address} at {adv.rssi} dBm")
        print(f"    services={adv.service_uuids} "
              f"manufacturer={ {k: v.hex() for k, v in adv.manufacturer_data.items()} }")
    if len(matches) > 1:
        print("  Using the strongest; pass --address to choose another.")
    return matches[0][0]


async def show_gatt(client, rec: Recorder) -> bool:
    print("\n== GATT table ==")
    notify = set()
    for service in client.services:
        print(f"  {service.uuid}  {service.description}")
        for char in service.characteristics:
            line = f"    {char.uuid}  {','.join(char.properties)}"
            value = None
            if "notify" in char.properties or "indicate" in char.properties:
                notify.add(char.uuid.lower())
            if "read" in char.properties:
                try:
                    value = bytes(await asyncio.wait_for(client.read_gatt_char(char), 10))
                    line += f"  = {value!r}"
                except Exception as err:  # noqa: BLE001 - optional information
                    line += f"  (read failed: {err!r})"
            print(line)
            rec.write("gatt", time.time(), service=service.uuid, char=char.uuid,
                      properties=list(char.properties), value=value.hex() if value else None)
    missing = [u for u in (proto.CHAR_DISPLAY_1, proto.CHAR_DISPLAY_2) if u not in notify]
    for uuid in missing:
        print(f"  [FAIL] No notify characteristic {uuid}")
    return not missing


async def live(args) -> bool:
    from bleak import BleakClient

    device = await scan(args)
    if device is None:
        if args.scan_only:
            return True
        print("\nFAIL: no TorqTrac found. Check that the motor is on, the phone app is\n"
              "closed (a connected module may stop advertising), and the Mac is close by.")
        return False

    out = pathlib.Path(args.out or time.strftime("probe-%Y%m%d-%H%M%S.jsonl"))
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    dropped = False

    def on_disconnect(_client) -> None:
        nonlocal dropped
        dropped = dropped or not stop.is_set()
        stop.set()

    with out.open("a") as log:
        rec = Recorder(log)

        def on_notify(char, payload) -> None:
            rec.notification(str(char.uuid), bytes(payload), time.time())

        def on_stdin() -> None:
            line = sys.stdin.readline()
            if not line:
                loop.remove_reader(sys.stdin)
            elif line.strip():
                rec.note(line.strip(), time.time())
                print("  (note saved)")

        print("\n== Connecting ==")
        async with BleakClient(device, disconnected_callback=on_disconnect, timeout=30) as client:
            print("  [PASS] Connected")
            if not await show_gatt(client, rec):
                stop.set()
                print(f"\nFAIL: unexpected GATT layout. Log: {out.resolve()}")
                return False
            await client.start_notify(proto.CHAR_DISPLAY_1, on_notify)
            await client.start_notify(proto.CHAR_DISPLAY_2, on_notify)
            print(f"\n== Listening for {args.seconds}s ==")
            print("Type the display's readings and press Enter to save a note. Ctrl-C stops early.")
            loop.add_signal_handler(signal.SIGINT, stop.set)
            interactive = sys.stdin.isatty()
            if interactive:
                loop.add_reader(sys.stdin, on_stdin)
            try:
                await asyncio.wait_for(stop.wait(), args.seconds)
            except asyncio.TimeoutError:
                pass
            finally:
                stop.set()
                loop.remove_signal_handler(signal.SIGINT)
                if interactive:
                    loop.remove_reader(sys.stdin)
        if dropped:
            print("  [WARN] The motor dropped the connection early.")
        ok = report(rec)
    print(f"Log: {out.resolve()}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--address", help="device UUID from --scan-only")
    ap.add_argument("--seconds", type=float, default=120, help="listening time (default 120)")
    ap.add_argument("--scan-seconds", type=float, default=20, help="scan time (default 20)")
    ap.add_argument("--scan-only", action="store_true")
    ap.add_argument("--out", help="log file (default probe-<time>.jsonl)")
    ap.add_argument("--replay", type=pathlib.Path, metavar="FILE")
    args = ap.parse_args()

    if args.replay:
        return 0 if replay(args.replay) else 1
    try:
        from bleak.exc import BleakError
    except ImportError:
        sys.exit("bleak is missing. Run this with: uv run tools/probe.py")
    try:
        return 0 if asyncio.run(live(args)) else 1
    except KeyboardInterrupt:
        return 130
    except (BleakError, asyncio.TimeoutError) as err:
        print(f"\nFAIL: Bluetooth error: {err!r}")
        print("Check Bluetooth is on, and that your terminal app is allowed under\n"
              "System Settings > Privacy & Security > Bluetooth (then restart it).")
        return 1


if __name__ == "__main__":
    sys.exit(main())
