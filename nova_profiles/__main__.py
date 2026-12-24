"""Starts the app window."""
import argparse
import logging
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from nova_profiles import __version__, core
from nova_profiles.server import Server
from nova_profiles.session import Session

TITLE = "Nova Profiles"


class Dongle:
    find = staticmethod(core.find_dongle)
    open = staticmethod(core.open_controller)


class NoSystem:
    """Stand-in for the build's check and for other systems than Windows."""
    def programs(self):
        return set()

    def open_windows(self):
        return [{"title": "Rocket Game", "path": r"C:\Games\Rocket\rocket.exe"}]

    def start_shortcuts(self, callback):
        pass

    def set_shortcuts(self, shortcuts):
        return []

    def icon(self, path):
        return None

    def sound(self, good):
        pass

    def title_bar(self, dark):
        pass


def demo_session(folder, system):
    from nova_profiles.fakepad import FakePad
    core.DATA = Path(folder)
    shooter = {"left_stick.trajectory": "raw", "right_stick.deadzone": 8, "button.L4": "LS",
               "button.R4": "B", "left_trigger.hair_mode": "fixed", "right_trigger.hair_mode": "fixed"}
    racing = {"left_stick.deadzone": 12, "button.R4": "A", "turbo.X": 15}
    desktop = {"right_stick.output": "mouse", "button.A": "kbd:Enter", "button.B": "kbd:Escape",
               "button.RB": "kbd:Alt+Tab", "button.LB": "mouse:left"}
    for name, settings, icon, color in (
            ("Shooter", shooter, "crosshair", "red"), ("Racing", racing, "car", "amber"),
            ("Desktop", desktop, "monitor", "teal")):
        core.write_json(core.profile_path(name), {
            "format": core.PROFILE_FORMAT, "settings": settings, "icon": icon, "color": color})
    core.write_json(core.DATA / "links.json", {
        "Shooter": {"shortcut": "Ctrl+Shift+F1", "games": [r"C:\Games\Arena\arena.exe"]},
        "Racing": {"shortcut": "Ctrl+Shift+F2", "games": []}})
    pad = FakePad(core.apply_settings(core.factory(), shooter))

    class Device:
        find = staticmethod(lambda: "demo")
        open = staticmethod(lambda: core.Controller(pad))
    return Session(Device, system)


def smoke_test(window):
    """Used by the build: does the packaged app really start and draw its page?"""
    import hid
    hid.enumerate()
    for _ in range(60):
        time.sleep(0.5)
        if window.evaluate_js("document.querySelectorAll('.tile[data-name]').length") == 4:
            return True
    return False


def main():
    parser = argparse.ArgumentParser(prog="NovaProfiles", description=TITLE)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--demo", action="store_true", help="use a simulated controller")
    parser.add_argument("--serve", action="store_true", help="print the address, open no window")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    from nova_profiles import windows
    if args.demo or args.smoke_test:
        real = sys.platform == "win32" and not args.smoke_test
        session = demo_session(tempfile.mkdtemp(prefix="nova-demo-"),
                               windows.System(TITLE) if real else NoSystem())
    else:
        if windows.already_running(TITLE):
            return 0
        core.DATA.mkdir(parents=True, exist_ok=True)
        session = Session(Dongle, windows.System(TITLE))
    logging.basicConfig(filename=core.DATA / "nova.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    server = Server(session)
    session.start()
    if args.serve:
        print(server.url, flush=True)
        server.serve_forever()
        return 0
    threading.Thread(target=server.serve_forever, daemon=True).start()

    import webview
    window = webview.create_window(TITLE, server.url, width=1080, height=780, min_size=(560, 480))

    def browse():
        picked = window.create_file_dialog(webview.FileDialog.OPEN,
                                           file_types=("Programs (*.exe)",))
        return picked[0] if picked else None
    server.browse = browse
    if not args.smoke_test:
        webview.start()
        return 0
    result = []
    threading.Timer(90, lambda: os._exit(2)).start()

    def check():
        try:
            result.append(smoke_test(window))
        finally:
            window.destroy()
    webview.start(check)
    os._exit(0 if result == [True] else 1)


if __name__ == "__main__":
    sys.exit(main())
