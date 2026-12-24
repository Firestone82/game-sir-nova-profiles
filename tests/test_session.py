import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from nova_profiles import core
from nova_profiles.fakepad import FakePad
from nova_profiles.server import Server
from nova_profiles.session import FACTORY, Session
from nova_profiles.windows import parse_shortcut

ARENA, ROCKET = r"C:\Games\Arena.exe", r"C:\Games\Rocket.exe"


class FakeSystem:
    def __init__(self):
        self.taken, self.shortcuts, self.sounds = set(), {}, []

    def programs(self):
        return set()

    def sound(self, good):
        self.sounds.append(good)

    def title_bar(self, dark):
        pass

    def set_shortcuts(self, shortcuts):
        self.shortcuts = {n: s for n, s in shortcuts.items() if s not in self.taken}
        return [n for n, s in shortcuts.items() if s in self.taken]


class Device:
    def __init__(self, pad):
        self.pad, self.present = pad, True

    def find(self):
        if not self.present:
            raise core.NovaError("not found")

    def open(self):
        self.find()
        return core.Controller(self.pad)


class SessionTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(setattr, core, "DATA", core.DATA)
        core.DATA = Path(folder.name)
        self.pad, self.system = FakePad(), FakeSystem()
        self.device = Device(self.pad)
        self.session = Session(self.device, self.system)
        self.session.tick(set())
        for name, value in (("Shooter", "raw"), ("Racing", None)):
            self.session.create({"name": name, "source": FACTORY})
            edits = {"left_stick.trajectory": value} if value else {"button.R4": "A"}
            self.update(name, edits=edits)

    def update(self, name, **changes):
        profile = self.session.profile({"name": name})
        return self.session.update({"name": name, "new_name": name, "edits": {},
                                    "shortcut": profile["shortcut"], "games": profile["games"],
                                    **changes})

    def trajectory(self):
        return core.decode(self.pad.blocks)["left_stick.trajectory"]

    def test_switch_and_undo(self):
        self.assertEqual(self.session.status()["active"], FACTORY)
        self.assertEqual(self.session.switch({"name": "Shooter"})["active"], "Shooter")
        self.assertEqual((self.trajectory(), self.pad.sets), ("raw", ["stick_curve/00/00"]))
        self.assertEqual(self.session.undo()["active"], FACTORY)
        self.assertEqual(self.pad.blocks, core.factory())

    def test_switching_drops_settings_of_the_previous_profile(self):
        self.session.switch({"name": "Shooter"})
        self.session.switch({"name": "Racing"})
        self.assertEqual(self.trajectory(), "circle")

    def test_editing_writes_only_the_active_profile(self):
        self.update("Racing", edits={"button.X": "Y"})
        self.assertEqual(self.pad.sets, [])
        self.session.switch({"name": "Racing"})
        self.assertEqual(self.update("Racing", edits={"button.L4": "A"})["active"], "Racing")
        self.assertEqual(core.decode(self.pad.blocks)["button.L4"], "A")

    def test_unsaved_controller_settings(self):
        self.pad.blocks = core.with_setting(self.pad.blocks, "left_stick.curvature", 5)
        self.assertIsNone(self.session.refresh()["active"])
        self.assertEqual(self.session.create({"name": "Mine", "source": None})["active"], "Mine")

    def test_rename_keeps_links(self):
        self.update("Shooter", shortcut="Ctrl+Alt+1", games=[ARENA])
        self.update("Shooter", new_name="FPS")
        names = [p["name"] for p in self.session.status()["profiles"]]
        self.assertEqual(names, ["FPS", "Racing", FACTORY])
        self.assertEqual(self.system.shortcuts, {"FPS": "Ctrl+Alt+1"})
        again = Session(self.device, self.system)
        self.assertEqual(again.profile({"name": "FPS"})["shortcut"], "Ctrl+Alt+1")
        with self.assertRaises(core.NovaError):
            self.update("FPS", new_name="racing")

    def test_conflicting_links_are_refused(self):
        self.update("Shooter", shortcut="Ctrl+Alt+1", games=[ARENA])
        self.system.taken.add("Ctrl+Alt+2")
        for change in ({"shortcut": "Ctrl+Alt+1"}, {"shortcut": "Ctrl+Alt+2"},
                       {"shortcut": "Shift+A"}, {"games": [ARENA.upper()]}):
            with self.subTest(change), self.assertRaises(core.NovaError):
                self.update("Racing", **change)
        self.assertEqual(self.system.shortcuts, {"Shooter": "Ctrl+Alt+1"})

    def test_vibration_and_lights_are_never_written(self):
        path = core.profile_path("Racing")
        data = core.load_json(path, core.PROFILE_FORMAT)
        data["settings"].update({"vibration.left": 10, "light.mode": "off",   # from version 1.0
                                 "raw:light_color/00": "00" * 13})
        core.write_json(path, data)
        lights = {k: v for k, v in self.pad.blocks.items() if k.startswith(("light", "vibrate"))}
        self.assertEqual(self.session.switch({"name": "Racing"})["active"], "Racing")
        self.assertEqual({k: self.pad.blocks[k] for k in lights}, lights)
        with self.assertRaises(core.NovaError):
            self.update("Racing", edits={"light.brightness": 1})

    def test_theme_is_remembered(self):
        self.assertIsNone(self.session.saved_theme())
        self.session.theme({"dark": True})
        self.assertIsNone(self.session.saved_theme())
        self.session.theme({"dark": True, "save": True})
        self.assertEqual(self.session.saved_theme(), "dark")

    def test_icon_survives_and_is_validated(self):
        self.update("Racing", icon="car", color="amber")
        self.update("Racing", new_name="Cars")
        profile = self.session.profile({"name": "Cars"})
        self.assertEqual((profile["icon"], profile["color"]), ("car", "amber"))
        with self.assertRaises(core.NovaError):
            self.update("Cars", icon="<svg>")

    def test_shortcut_reports_with_sound_and_notice(self):
        self.session.shortcut_pressed("Shooter")
        self.assertEqual(self.session.status()["active"], "Shooter")
        self.device.present = False
        self.session.shortcut_pressed("Racing")
        self.assertEqual(self.system.sounds, [True, False])
        self.assertTrue(self.session.status()["notice"]["bad"])

    def test_game_switches_and_returns(self):
        self.update("Shooter", games=[ARENA])
        self.update("Racing", games=[ROCKET])
        self.pad.blocks = mine = core.with_setting(self.pad.blocks, "left_stick.curvature", 5)
        self.session.refresh()
        steps = (({ARENA}, "Shooter"), ({ARENA, ROCKET}, "Racing"), ({ARENA}, "Shooter"), (set(), None))
        for programs, active in steps:
            self.session.tick({p.lower() for p in programs})
            self.assertEqual(self.session.status()["active"], active)
        self.assertEqual(self.pad.blocks, mine)

    def test_manual_choice_survives_the_game(self):
        self.update("Shooter", games=[ARENA])
        self.session.tick({ARENA.lower()})
        self.session.switch({"name": "Racing"})
        self.session.tick(set())
        self.assertEqual(self.session.status()["active"], "Racing")

    def test_controller_connected_after_the_game_started(self):
        self.update("Shooter", games=[ARENA])
        self.device.present = False
        self.session.tick({ARENA.lower()})
        self.assertFalse(self.session.status()["connected"])
        with self.assertRaises(core.NovaError):
            self.session.switch({"name": "Racing"})
        self.device.present = True
        self.session.tick({ARENA.lower()})
        self.assertEqual(self.session.status()["active"], "Shooter")

    def test_gamesir_connect_blocks_access(self):
        self.session.tick({r"c:\x\gamesir connect.exe"})
        self.assertIn("Close GameSir Connect", self.session.status()["message"])

    def test_every_setting_round_trips(self):
        for key, field in core.FIELDS.items():
            if field["readonly"]:
                continue
            now = self.session.profile({"name": "Racing"})["values"][key]
            value = {"number": lambda: now + 1 if now < field["max"] else now - 1,
                     "choice": lambda: next(o for o in field["options"] if o != now),
                     "curve": lambda: [[21, 17], [54, 40], [80, 90]],
                     "turbo": lambda: 14,
                     "button": lambda: "kbd:Ctrl+Q"}[field["type"]]()
            with self.subTest(key):
                self.update("Racing", edits={key: value})
                self.assertEqual(self.session.profile({"name": "Racing"})["values"][key], value)
        self.assertEqual(self.session.switch({"name": "Racing"})["active"], "Racing")

    def test_broken_files_do_not_stop_the_app(self):
        (core.DATA / "profiles" / "Broken.json").write_text("{")
        (core.DATA / "links.json").write_text("[]")
        with self.assertLogs(level="ERROR"):
            view = Session(self.device, self.system).status()
        self.assertEqual([p["name"] for p in view["profiles"]], ["Racing", "Shooter", FACTORY])

    def test_shortcut_format(self):
        self.assertEqual(parse_shortcut("Ctrl+Alt+1"), (3, 0x31))
        for bad in ("", "A", "Ctrl", "Shift+A", "Ctrl+Ctrl+A", "Ctrl+Alt+Esc"):
            self.assertIsNone(parse_shortcut(bad), bad)

    def test_server_rejects_other_origins(self):
        server = Server(self.session)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def post(token, **headers):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
            connection.request("POST", "/api/status", "{}", {"X-Token": token, **headers})
            response = connection.getresponse()
            json.loads(response.read())
            connection.close()
            return response.status
        self.assertEqual(post("wrong"), 403)
        self.assertEqual(post(server.token, Host="evil.example"), 403)
        self.assertEqual(post(server.token), 200)


if __name__ == "__main__":
    unittest.main()
