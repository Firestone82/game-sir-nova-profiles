"""What the app does: keep profiles, switch between them, follow games."""
import json
import logging
import threading
import time
from pathlib import Path

from . import core
from .windows import parse_shortcut

FACTORY = ""          # the built-in profile's name in requests
KEEP_BACKUPS = 50
CONNECT_EXE = "\\gamesir connect.exe"
LOOK = ("left_stick.trajectory", "right_stick.trajectory", "left_stick.deadzone",
        "right_stick.deadzone", "light.panel", "light.mode")


class Session:
    """`device` has find() and open(); `system` is windows.System or a stand-in."""

    def __init__(self, device, system):
        self.device, self.system = device, system
        self.lock = threading.RLock()
        self.blocks = self.battery = self.undo_file = None
        self.message, self.retry_at = "Looking for the controller…", 0
        self.last = None                     # last profile switched to
        self.running, self.game = [], None   # linked profiles whose game runs; the applied one
        self.before = None                   # controller state before the first game started
        self.notice = {"id": 0, "text": "", "bad": False}
        self.links = self._load_links()
        self.view = {}
        self._publish()

    # --- files ---------------------------------------------------------------

    @staticmethod
    def _load_links():
        try:
            data = json.loads((core.DATA / "links.json").read_text(encoding="utf-8"))
            return {n: {"shortcut": str(v.get("shortcut", "")), "games": list(v.get("games", []))}
                    for n, v in data.items()}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, AttributeError, TypeError):
            logging.exception("links.json is unreadable")
            return {}

    def _save_links(self):
        self.links = {n: v for n, v in self.links.items() if v["shortcut"] or v["games"]}
        core.write_json(core.DATA / "links.json", self.links)

    @staticmethod
    def _names():
        return sorted((p.stem for p in (core.DATA / "profiles").glob("*.json")), key=str.casefold)

    @staticmethod
    def _settings(name):
        if name == FACTORY:
            return {}
        return core.load_json(core.profile_path(name), core.PROFILE_FORMAT)["settings"]

    def _target(self, name):
        return core.apply_settings(core.factory(), self._settings(name))

    def _new_path(self, name, replacing=None):
        path = core.profile_path(name)
        taken = {n.casefold() for n in self._names() if n != replacing}
        if name.casefold() in taken:
            raise core.NovaError(f"There is already a profile called {name}.")
        return path

    @staticmethod
    def _write_profile(path, blocks):
        core.write_json(path, {"format": core.PROFILE_FORMAT,
                               "settings": core.settings_diff(core.factory(), blocks)})

    # --- controller ----------------------------------------------------------

    def _with_controller(self, action):
        try:
            controller = self.device.open()
        except core.NovaError:
            raise
        except Exception as error:   # hidapi raises OSError and plain exceptions
            raise core.NovaError("Couldn't open the dongle. Unplug it and plug it in again.") from error
        try:
            return action(controller)
        except core.NovaError:
            raise
        except Exception as error:
            raise core.NovaError("Lost contact with the controller.") from error
        finally:
            controller.close()

    def _read(self):
        def action(controller):
            info = controller.check_model()
            return (info[9] if len(info) > 9 else None), controller.snapshot()
        self.battery, self.blocks = self._with_controller(action)
        self.message = ""

    def _write(self, make_target):
        """Write make_target(live blocks). Backs up first, skips differences without effect."""
        if self.blocks is None:
            raise core.NovaError(self.message or "The controller isn't connected.")

        def action(controller):
            live = controller.snapshot()
            self.blocks = live
            edits = core.settings_diff(live, make_target(live))
            target = core.apply_settings(live, edits)
            core.check_ranges(target)
            if edits:
                now = time.time()
                stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
                backup = core.DATA / "backups" / f"{stamp}-{int(now * 1000) % 1000:03}.json"
                core.save_snapshot(backup, live)
                controller.write(live, target)
                self.undo_file, self.blocks = backup, target
        try:
            self._with_controller(action)
        except core.NovaError:
            self.blocks, self.retry_at = None, 0   # state unknown: read again
            raise
        old = sorted((core.DATA / "backups").glob("*.json"))[:-KEEP_BACKUPS]
        for path in old:
            path.unlink(missing_ok=True)

    # --- what the window shows -----------------------------------------------

    def _publish(self):
        profiles, matches, factory = [], [], core.factory()
        for name in [*self._names(), FACTORY]:
            try:
                settings = self._settings(name)
                target = core.apply_settings(factory, settings)
            except core.NovaError:
                logging.exception("profile %s is unreadable", name)
                continue
            if self.blocks and not core.settings_diff(self.blocks, target):
                matches.append(name)
            values = core.decode(target)
            profiles.append({"name": name, "settings": settings,
                             "look": {k: values[k] for k in LOOK},
                             **self.links.get(name, {"shortcut": "", "games": []})})
        # Identical profiles: the one switched to, else factory, so that editing a fresh copy
        # never touches the controller.
        candidates = [n for n in (self.last, FACTORY, *matches) if n in matches]
        active = candidates[0] if candidates else None
        self.view = {"connected": self.blocks is not None, "message": self.message,
                     "battery": self.battery, "active": active, "profiles": profiles,
                     "undo": self.undo_file is not None, "game": self.game,
                     "notice": self.notice}

    def _say(self, text, bad=False):
        if text != self.notice["text"] or not bad:
            self.notice = {"id": self.notice["id"] + 1, "text": text, "bad": bad}

    def status(self, _=None):
        return self.view

    def fields(self, _=None):
        return {"fields": {k: {n: v for n, v in f.items() if n not in ("block", "at", "own")}
                           for k, f in core.FIELDS.items()},
                "factory": core.decode(core.factory()),
                "buttons": list(core.BUTTONS), "keys": list(core.KEYBOARD)}

    # --- requests ------------------------------------------------------------

    def refresh(self, _=None):
        with self.lock:
            try:
                self._read()
            finally:
                self._publish()
            return self.view

    def switch(self, body):
        with self.lock:
            name = body["name"]
            target = self._target(name)
            try:
                self._write(lambda live: target)
                self.last = name
            finally:
                self._publish()
            return self.view

    def undo(self, _=None):
        with self.lock:
            if not self.undo_file:
                raise core.NovaError("There is nothing to undo.")
            before = core.load_blocks(self.undo_file)
            try:
                self._write(lambda live: before)
            finally:
                self._publish()
            return self.view

    def profile(self, body):
        with self.lock:
            name, factory = body["name"], core.factory()
            target = self._target(name)
            values = core.decode(target)
            if self.blocks:   # these aren't part of a profile
                live = core.decode(self.blocks)
                values.update({k: live[k] for k, f in core.FIELDS.items() if f["readonly"]})
            raw = {k: {"value": v, "factory": factory[k[4:]]}
                   for k, v in self._settings(name).items() if k.startswith("raw:")}
            return {"name": name, "values": values, "raw": raw,
                    **self.links.get(name, {"shortcut": "", "games": []})}

    def create(self, body):
        with self.lock:
            name, source = body["name"].strip(), body["source"]
            path = self._new_path(name)
            if source is None:
                if self.blocks is None:
                    raise core.NovaError("Connect the controller to save its settings.")
                self._write_profile(path, self.blocks)
                self.last = name
            else:
                self._write_profile(path, self._target(source))
            self._publish()
            return self.view

    def update(self, body):
        with self.lock:
            old, name = body["name"], body["new_name"].strip()
            path = self._new_path(name, replacing=old)
            target = core.apply_settings(self._target(old), body["edits"])
            core.check_ranges(target)
            shortcut, games = body["shortcut"], [str(Path(g)) for g in body["games"]]
            if shortcut and not parse_shortcut(shortcut):
                raise core.NovaError("Shortcuts need Ctrl or Alt plus a letter, number or F-key.")
            for other, link in self.links.items():
                if other == old:
                    continue
                if shortcut and link["shortcut"] == shortcut:
                    raise core.NovaError(f"{shortcut} already switches to {other}.")
                shared = {g.casefold() for g in link["games"]} & {g.casefold() for g in games}
                if shared:
                    raise core.NovaError(f"{Path(shared.pop()).name} already switches to {other}.")
            links = {n: v for n, v in self.links.items() if n != old}
            links[name] = {"shortcut": shortcut, "games": games}
            if name in self.system.set_shortcuts(self._shortcuts(links)):
                self.system.set_shortcuts(self._shortcuts(self.links))
                raise core.NovaError(f"Another program already uses {shortcut}. Pick a different one.")
            was_active = self.view["active"] == old and self.blocks is not None
            self._write_profile(path, target)
            if name != old and core.profile_path(old) != path:
                if name.casefold() == old.casefold():   # same file on Windows
                    core.profile_path(old).rename(path)
                else:
                    core.profile_path(old).unlink()
            self.links = links
            self._save_links()
            self.last = name if self.last == old else self.last
            self.game = name if self.game == old else self.game
            self.running = [name if n == old else n for n in self.running]
            try:
                if was_active and body["edits"]:
                    self._write(lambda live: target)
                    self.last = name
            except core.NovaError as error:
                raise core.NovaError(f"The profile is saved, but not on the controller. {error}") from error
            finally:
                self._publish()
            return self.view

    def delete(self, body):
        with self.lock:
            name = body["name"]
            core.profile_path(name).unlink(missing_ok=True)
            self.links.pop(name, None)
            self._save_links()
            self.system.set_shortcuts(self._shortcuts(self.links))
            self._publish()
            return self.view

    def windows(self, _=None):
        return self.system.open_windows()

    # --- background ----------------------------------------------------------

    @staticmethod
    def _shortcuts(links):
        return {n: v["shortcut"] for n, v in links.items()
                if v["shortcut"] and parse_shortcut(v["shortcut"])}

    def start(self):
        self.system.start_shortcuts(self.shortcut_pressed)
        for name in self.system.set_shortcuts(self._shortcuts(self.links)):
            self._say(f"Another program uses {self.links[name]['shortcut']}, so it won't switch "
                      f"to {name}.", True)
        threading.Thread(target=self._watch, daemon=True).start()

    def shortcut_pressed(self, name):
        try:
            self.switch({"name": name})
            self._say(f"Switched to {name}.")
        except core.NovaError as error:
            self._say(str(error), True)
        self.view = {**self.view, "notice": self.notice}

    def _watch(self):
        while True:
            try:
                self.tick(self.system.programs())
            except Exception:
                logging.exception("background check failed")
            time.sleep(2)

    def tick(self, programs):
        with self.lock:
            before = (self.blocks, self.message, self.game, self.notice)
            self._check_connection(programs)
            self._follow_games(programs)
            if before != (self.blocks, self.message, self.game, self.notice):
                self._publish()

    def _check_connection(self, programs):
        try:
            if any(p.endswith(CONNECT_EXE) for p in programs):
                raise core.NovaError("Close GameSir Connect. Only one app can use the controller "
                                     "at a time.")
            self.device.find()
        except core.NovaError as error:
            self.blocks, self.message, self.retry_at = None, str(error), 0
            return
        if self.blocks is None and time.monotonic() >= self.retry_at:
            try:
                self._read()
            except core.NovaError as error:
                text = str(error)
                self.message, self.retry_at = text[:1].upper() + text[1:], time.monotonic() + 8

    def _follow_games(self, programs):
        playing = [n for n, link in self.links.items()
                   if any(g.lower() in programs for g in link["games"])]
        self.running = ([n for n in self.running if n in playing]
                        + [n for n in playing if n not in self.running])
        wanted = self.running[-1] if self.running else None
        if wanted == self.game or self.blocks is None:
            return
        try:
            if wanted:
                target, start = self._target(wanted), self.before or (self.blocks, self.view["active"])
                self._write(lambda live: target)
                self.before, self.last = start, wanted
                self._say(f"Switched to {wanted} for your game.")
            elif self.before:
                blocks, name = self.before
                # Leave the controller alone if another profile was picked while playing.
                if not core.settings_diff(self.blocks, self._target(self.game)):
                    self._write(lambda live: blocks)
                    self.last = name
                    label = {FACTORY: "factory settings", None: "your previous settings"}.get(name, name)
                    self._say(f"Game closed. Back to {label}.")
                self.before = None
            self.game = wanted
        except core.NovaError as error:
            self.retry_at = time.monotonic() + 8
            self._say(str(error), True)
