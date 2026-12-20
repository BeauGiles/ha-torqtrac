import importlib.util
import json
import pathlib
import re
import runpy
import unittest

_path = (
    pathlib.Path(__file__).parent.parent
    / "custom_components"
    / "torqeedo_torqtrac"
    / "protocol.py"
)
_docs = pathlib.Path(__file__).parent.parent / "docs"
_spec = importlib.util.spec_from_file_location("protocol", _path)
protocol = importlib.util.module_from_spec(_spec)
import sys

sys.modules["protocol"] = protocol  # dataclasses needs the module registered
_spec.loader.exec_module(protocol)


def build_frame(**kw) -> bytes:
    f = bytearray(32)
    f[3] = kw.get("b3", 0)
    f[4] = kw.get("b4", 0)
    f[6] = kw.get("err", 0)
    f[11:13] = kw.get("rpm", 0).to_bytes(2, "big")
    f[17] = kw.get("pct", 0)
    f[18:20] = kw.get("v", 0).to_bytes(2, "big")
    f[20:22] = (kw.get("a", 0) & 0xFFFF).to_bytes(2, "big")
    f[22:24] = kw.get("spd", 0).to_bytes(2, "big")
    f[24:26] = kw.get("rng", 0).to_bytes(2, "big")
    f[26:28] = kw.get("mins", 0).to_bytes(2, "big")
    f[30] = protocol.crc8_maxim(bytes(f[1:30]))
    return bytes(f)


class ProtocolTests(unittest.TestCase):
    def test_crc_known_vector(self):
        # Dallas/Maxim CRC-8 check value for "123456789" is 0xA1
        self.assertEqual(protocol.crc8_maxim(b"123456789"), 0xA1)

    def test_parse_all_valid(self):
        # bits in byte 4: 1 battery, 5 speed, 6 range nm, 7 range min
        f = build_frame(
            b4=(1 << 1) | (1 << 5) | (1 << 6) | (1 << 7),
            pct=87, v=2590, a=100, spd=512, rng=123, mins=95, err=0x21,
        )
        d = protocol.parse_frame(f)
        self.assertIsNotNone(d)
        self.assertEqual(d.battery_percent, 87)
        self.assertAlmostEqual(d.voltage, 25.9)
        self.assertAlmostEqual(d.current, 10.0)
        self.assertEqual(d.power_w, 259)
        self.assertAlmostEqual(d.speed_knots, 5.12)
        self.assertAlmostEqual(d.range_nm, 12.3)
        self.assertEqual(d.range_minutes, 95)
        self.assertEqual(d.error_code, 21)
        self.assertFalse(d.charging)

    def test_invalid_flags_give_none(self):
        d = protocol.parse_frame(build_frame(pct=50, spd=100, rng=5, mins=5))
        self.assertIsNone(d.battery_percent)
        self.assertIsNone(d.speed_knots)
        self.assertIsNone(d.range_nm)
        self.assertIsNone(d.range_minutes)

    def test_range_needs_valid_battery(self):
        d = protocol.parse_frame(build_frame(b4=(1 << 6) | (1 << 7), rng=5, mins=5))
        self.assertIsNone(d.range_nm)
        self.assertIsNone(d.range_minutes)

    def test_zero_range_is_unknown_until_battery_is_empty(self):
        flags = (1 << 1) | (1 << 6) | (1 << 7)
        d = protocol.parse_frame(build_frame(b4=flags, pct=58))
        self.assertIsNone(d.range_nm)
        self.assertIsNone(d.range_minutes)
        d = protocol.parse_frame(build_frame(b4=flags, pct=0))
        self.assertEqual(d.range_nm, 0)
        self.assertEqual(d.range_minutes, 0)

    def test_motor_rpm_and_running(self):
        d = protocol.parse_frame(build_frame(rpm=1837))
        self.assertEqual(d.motor_rpm, 1837)
        self.assertTrue(d.motor_running)
        self.assertTrue(protocol.parse_frame(build_frame(v=4800, a=15)).motor_running)
        self.assertFalse(protocol.parse_frame(build_frame(v=4800, a=1)).motor_running)
        self.assertFalse(protocol.parse_frame(build_frame()).motor_running)
        self.assertFalse(protocol.parse_frame(build_frame(v=4800, a=-15)).motor_running)

    def test_average(self):
        flags = (1 << 1) | (1 << 6)
        frames = [
            protocol.parse_frame(build_frame(b4=flags, pct=58, v=4800, **kw))
            for kw in ({"a": 10, "rpm": 1000, "rng": 300}, {"a": 20, "rpm": 1200}, {"a": 33})
        ]
        d = protocol.average(frames)
        self.assertEqual(d.current_raw, 21)
        self.assertEqual(d.motor_rpm, 733)
        self.assertEqual(d.range_nm, 30)
        self.assertIsNone(d.range_minutes)
        self.assertEqual(d.raw, frames[-1].raw)

    def test_flags(self):
        d = protocol.parse_frame(build_frame(b3=(1 << 2) | (1 << 3), b4=1 << 4))
        self.assertTrue(d.charging)
        self.assertTrue(d.setup_mode)
        self.assertTrue(d.gps_searching)

    def test_negative_current(self):
        d = protocol.parse_frame(build_frame(v=2600, a=-50))
        self.assertAlmostEqual(d.current, -5.0)

    def test_bad_crc_and_short(self):
        f = bytearray(build_frame())
        f[10] ^= 0xFF
        self.assertIsNone(protocol.parse_frame(bytes(f)))
        self.assertIsNone(protocol.parse_frame(b"\x00" * 10))

    def test_assembler(self):
        f = build_frame(pct=10)
        a = protocol.FrameAssembler()
        self.assertIsNone(a.feed(protocol.CHAR_DISPLAY_1, f[:16]))
        self.assertEqual(a.feed(protocol.CHAR_DISPLAY_2, f[16:]), f)
        self.assertIsNone(a.feed(protocol.CHAR_DISPLAY_2, f[16:]))  # half 1 was used

    def test_assembler_recovers_from_lost_half(self):
        one, two = protocol.CHAR_DISPLAY_1, protocol.CHAR_DISPLAY_2
        for lost in (one, two):
            a = protocol.FrameAssembler()
            got = []
            for n in range(4):
                f = build_frame(pct=n)
                for uuid, half in ((one, f[:16]), (two, f[16:])):
                    if not (n == 1 and uuid == lost):
                        got.append(a.feed(uuid, half))
            self.assertEqual(
                [g for g in got if g], [build_frame(pct=n) for n in (0, 2, 3)]
            )

    def test_real_frames(self):
        # Captured from a motor: idle (CRC 0xAC, sent escaped as AE 2C) and under load
        idle = bytes.fromhex("ac00000082000000000000000000000000" "3a12c000000000000000000000ae2c")
        d = protocol.parse_frame(idle)
        self.assertEqual((d.battery_percent, d.voltage, d.current), (58, 48.0, 0.0))
        self.assertEqual(d.raw, idle)
        load = bytes.fromhex("ac0000008200000000000003400000000" "03a12c0001f0000000000000000afad")
        self.assertAlmostEqual(protocol.parse_frame(load).current, 3.1)

    def test_escaped_data_byte(self):
        f = build_frame(a=0xAD)
        self.assertEqual(f.count(0xAD), 1)
        i = f.index(0xAD)
        d = protocol.parse_frame(f[:i] + bytes([0xAE, 0x2D]) + f[i + 1 :])
        self.assertAlmostEqual(d.current, 17.3)


    def test_error_codes(self):
        for byte, code in ((0x00, 0), (0x02, 2), (0x85, 85), (0x2B, None), (0xA0, None)):
            d = protocol.parse_frame(build_frame(err=byte))
            self.assertEqual((d.error_raw, d.error_code), (byte, code))


class DocumentTests(unittest.TestCase):
    """The reference documents must say the same as the code."""

    def test_error_code_list(self):
        states = json.loads((_path.parent / "strings.json").read_text())
        states = states["entity"]["sensor"]["error"]["state"]
        advice = runpy.run_path(str(_path.parent / "advice.py"))["ERROR_ADVICE"]
        expected = {}
        for key, name in states.items():
            if key.startswith("code_"):
                code = int(key[5:])
                expected[code] = (name, advice.get(code, "No advice in the app."))
        text = (_docs / "error-codes.md").read_text()
        rows = re.findall(r"^\| (\d\d) \| `0x(\d\d)` \| (.+?) \| (.+?) \|$", text, re.M)
        self.assertEqual({int(c): (name, todo) for c, _, name, todo in rows}, expected)
        self.assertTrue(all(code == byte for code, byte, _, _ in rows))

    def test_protocol_examples(self):
        text = (_docs / "protocol.md").read_text()
        frames = re.findall(r"```text\n([0-9a-f]+)\n```", text)
        running, ranged, escaped, charging = (
            protocol.parse_frame(bytes.fromhex(f)) for f in frames
        )
        self.assertEqual((running.motor_rpm, running.battery_percent), (832, 58))
        self.assertEqual((running.voltage, running.current, running.power_w), (48.0, 3.1, 149))
        self.assertIsNone(running.range_minutes)
        self.assertEqual((ranged.range_nm, ranged.range_minutes), (30.0, 1389))
        self.assertEqual(ranged.speed_knots, 0)
        self.assertEqual(escaped.battery_percent, 58)
        # Captured while the motor's display showed 390 W of charging
        self.assertFalse(charging.charging)
        self.assertEqual(charging.battery_percent, 64)
        self.assertEqual((charging.voltage, charging.power_w), (48.0, 0))
        self.assertIsNone(charging.range_minutes)

    def test_protocol_crc_sample(self):
        code = re.search(r"```python\n(.+?)```", (_docs / "protocol.md").read_text(), re.S)[1]
        scope = {}
        exec(code, scope)
        self.assertEqual(scope["crc8"](b"123456789"), 0xA1)

    def test_links(self):
        for path in (_docs.parent / "README.md", *_docs.glob("*.md")):
            for target, anchor in re.findall(
                r"\]\((?!https?:)([^)#]*)#?([^)]*)\)", path.read_text()
            ):
                linked = (path.parent / target) if target else path
                self.assertTrue(linked.exists(), f"{path.name}: {target}")
                if anchor:
                    headings = re.findall(r"^#+ (.+)$", linked.read_text(), re.M)
                    slugs = {re.sub(r"[^\w\- ]", "", h).lower().replace(" ", "-") for h in headings}
                    self.assertIn(anchor, slugs, f"{path.name}: {target}#{anchor}")


if __name__ == "__main__":
    unittest.main()
