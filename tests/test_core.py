import json
import unittest
from pathlib import Path

from nova_profiles import core
from nova_profiles.fakepad import FakePad

REAL = json.loads(Path(__file__).with_name("real_controller.json").read_text())["blocks"]


def write(pad, settings):
    controller = core.Controller(pad)
    live = controller.snapshot()
    controller.write(live, core.apply_settings(live, settings))


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.factory, self.pad = core.factory(), FakePad()

    def test_trajectory_changes_exactly_one_byte(self):
        write(self.pad, {"left_stick.trajectory": "raw"})
        self.assertEqual((self.pad.sets, self.pad.saves), (["stick_curve/00/00"], 1))
        old, new = (bytes.fromhex(b["stick_curve/00/00"]) for b in (self.factory, self.pad.blocks))
        self.assertEqual([i for i in range(21) if old[i] != new[i]], [7])

    def test_failures_undo_everything_and_do_not_save(self):
        for fault in ("fail_set", "corrupt_set"):
            with self.subTest(fault):
                pad = FakePad()
                setattr(pad, fault, 2)
                with self.assertRaisesRegex(core.NovaError, "all changes undone"):
                    write(pad, {"left_stick.trajectory": "raw", "left_trigger.deadzone": 9})
                self.assertEqual((pad.blocks, pad.saves), (self.factory, 0))

    def test_wrong_model_is_refused(self):
        with self.assertRaises(core.NovaError):
            core.Controller(FakePad(device_type=1)).snapshot()

    def test_bad_values_are_refused(self):
        for key, value in (("vibration.left", 50), ("left_stick.deadzone", 101),
                           ("left_stick.trajectory", "row"),
                           ("button.A", "Q"), ("button.A", ["A"]), ("button.A", "kbd:Ctrl+Ctrl+A"),
                           ("button.A", "mouse:x"), ("turbo.A", 1), ("left_stick.curve", [1, 2]),
                           ("raw:dpad_param", "00000100"), ("dpad.type", "four_way"), ("no.x", 1)):
            with self.subTest(key), self.assertRaises(core.NovaError):
                core.with_setting(self.factory, key, value)

    def test_real_controller_has_no_unnamed_differences(self):
        diff = core.settings_diff(self.factory, REAL)
        self.assertEqual([k for k in diff if k.startswith("raw:")], [])
        self.assertEqual(diff["left_stick.trajectory"], "raw")

    def test_button_targets_match_gamesir_connect(self):
        for value, tail in (("kbd:F5", "02020 03e0000"), ("kbd:Ctrl+Shift+S", "0202 03160000"),
                            ("kbd:Alt", "0201 04000000"), ("mouse:right", "0304 00000002"),
                            ("mouse:wheel_down", "0304 0000ff00"), ("none", "0000 00000000")):
            with self.subTest(value):
                blocks = core.with_setting(self.factory, "button.L4", value)
                self.assertEqual(blocks["key_mapping/00/24"][20:], tail.replace(" ", ""))
                self.assertEqual(core.decode(blocks)["button.L4"], value)
        for speed, start in ((5, "0105"), (12, "020c"), (30, "031e"), (0, "0001")):
            blocks = core.with_setting(self.factory, "turbo.A", speed)
            self.assertEqual(blocks["key_mapping/00/01"][16:20], start)
            self.assertEqual(core.decode(blocks)["turbo.A"], speed)

    def test_reserved_names(self):
        for name in ("", "../x", "CON", "nul.txt", "a.", "a/b", "x" * 61):
            with self.subTest(name), self.assertRaises(core.NovaError):
                core.profile_path(name)
        core.profile_path("Střílečka (co-op) 2")


if __name__ == "__main__":
    unittest.main()
