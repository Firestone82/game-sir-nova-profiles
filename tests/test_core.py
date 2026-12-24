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
                    write(pad, {"left_stick.trajectory": "raw", "vibration.left": 50})
                self.assertEqual((pad.blocks, pad.saves), (self.factory, 0))

    def test_wrong_model_is_refused(self):
        with self.assertRaises(core.NovaError):
            core.Controller(FakePad(device_type=1)).snapshot()

    def test_bad_values_are_refused(self):
        for key, value in (("vibration.left", 101), ("left_stick.trajectory", "row"),
                           ("button.A", "Q"), ("button.A", ["A"]), ("left_stick.curve", [1, 2]),
                           ("raw:dpad_param", "00000100"), ("dpad.type", "four_way"), ("no.x", 1)):
            with self.subTest(key), self.assertRaises(core.NovaError):
                core.with_setting(self.factory, key, value)

    def test_real_controller_has_no_unnamed_differences(self):
        diff = core.settings_diff(self.factory, REAL)
        self.assertEqual([k for k in diff if k.startswith("raw:")], [])
        self.assertEqual((diff["left_stick.trajectory"], diff["light.mode"]), ("raw", "streamer"))

    def test_reserved_names(self):
        for name in ("", "../x", "CON", "nul.txt", "a.", "a/b", "x" * 61):
            with self.subTest(name), self.assertRaises(core.NovaError):
                core.profile_path(name)
        core.profile_path("Střílečka (co-op) 2")


if __name__ == "__main__":
    unittest.main()
