"""Super Nova protocol, settings and files.

Protocol knowledge: broroeror/deadband (MIT) and VitorManuel01/NovaProfiles (MIT).
"""
import json
import os
import re
import time
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent
DATA = Path(os.environ.get("APPDATA") or Path.home() / ".config") / "game-sir-nova-profiles"
VID, PID, USAGE_PAGE, DEVICE_TYPE = 0x3537, 0x103E, 0xFFA0, 3
CYCLONE_PIDS = (0x100B, 0x102A, 0x101D, 0x1053)
SNAPSHOT_FORMAT, PROFILE_FORMAT = "nova-snapshot/1", "nova-profile/1"

# The only commands that can ever be sent: (group, op).
GET = {"key_mapping": (5, 2), "stick_mapping": (2, 4), "stick_curve": (2, 2),
       "trigger_param": (3, 2), "vibrate_param": (6, 2), "light_param": (7, 2),
       "light_color": (7, 4), "dpad_param": (9, 2), "motion_curve": (4, 2),
       "motion_mapping": (4, 4), "device_info": (0x0A, 1)}
# Vibration, lights, D-pad and motion are missing on purpose: the app only shows them.
SET = {"key_mapping": (5, 1), "stick_mapping": (2, 3), "stick_curve": (2, 1),
       "trigger_param": (3, 1)}
SAVE = (8, 3)

BLOCKS = ([f"key_mapping/00/{k:02x}" for k in range(0x2E)]
          + ["stick_mapping/00", "stick_mapping/01", "stick_curve/00/00", "stick_curve/01/00",
             "trigger_param/00", "trigger_param/01", "vibrate_param", "light_param",
             "light_color/00", "light_color/04", "light_color/05", "light_color/06",
             "dpad_param", "motion_curve/00", "motion_mapping"])

BUTTONS = {"A": 1, "B": 0, "X": 3, "Y": 2, "LB": 4, "LT": 5, "LS": 6, "RB": 7, "RT": 8,
           "RS": 9, "View": 0x0A, "Menu": 0x0B, "Left": 0x0C, "Right": 0x0D, "Up": 0x0E,
           "Down": 0x0F, "L4": 0x24, "R4": 0x25, "Capture": 0x2D}
BUTTON_NAMES = {v: k for k, v in BUTTONS.items()}
MODIFIERS = ("Ctrl", "Shift", "Alt", "Win", "RightCtrl", "RightShift", "RightAlt")   # bit order
KEYBOARD = {**{chr(65 + i): 4 + i for i in range(26)},
            **{c: 0x1E + i for i, c in enumerate("1234567890")},
            **{name: 0x28 + i for i, name in enumerate((
                "Enter", "Escape", "Backspace", "Tab", "Space", "Minus", "Equal", "LeftBracket",
                "RightBracket", "Backslash"))},
            **{name: 0x33 + i for i, name in enumerate((
                "Semicolon", "Quote", "Backquote", "Comma", "Period", "Slash", "CapsLock"))},
            **{f"F{i + 1}": 0x3A + i for i in range(12)},
            **{name: 0x49 + i for i, name in enumerate((
                "Insert", "Home", "PageUp", "Delete", "End", "PageDown", "ArrowRight", "ArrowLeft",
                "ArrowDown", "ArrowUp", "NumLock", "NumDivide", "NumMultiply", "NumSubtract",
                "NumAdd", "NumEnter"))},
            **{f"Num{(i + 1) % 10}": 0x59 + i for i in range(10)}, "NumDecimal": 0x63}
# The four code bytes of each mouse action: two unused, wheel, buttons.
MOUSE = {"left": (0, 0, 0, 1), "right": (0, 0, 0, 2), "middle": (0, 0, 0, 4),
         "forward": (0, 0, 0, 8), "back": (0, 0, 0, 16),
         "wheel_up": (0, 0, 1, 0), "wheel_down": (0, 0, 255, 0)}
TURBO_MAX = 30
KEYBOARD_NAMES = {v: k for k, v in KEYBOARD.items()}

# Byte layout and option names as used by GameSir Connect 1.7.4.
CURVE_TYPES = {"linear": 0, "concave": 1, "s_curve": 2, "custom": 3}
ON_OFF = {"off": 0, "on": 1}


def _number(label, block, at, high=100, low=0, unit="%", readonly=False):
    return {"label": label, "block": block, "at": at if isinstance(at, list) else [at],
            "type": "number", "min": low, "max": high, "unit": unit, "readonly": readonly}


def _choice(label, block, at, options, readonly=False):
    return {"label": label, "block": block, "at": at if isinstance(at, list) else [at],
            "type": "choice", "options": options, "readonly": readonly}


def _curve(block, at, readonly=False):
    return {"label": "Response curve", "block": block, "at": [at], "type": "curve",
            "readonly": readonly}


def _color(label, block, at):
    return {"label": label, "block": block, "at": [at], "type": "color", "readonly": True}


def _build_fields():
    fields = {}
    for index, side in enumerate(("left", "right")):
        curve, mapping = f"stick_curve/{index:02x}/00", f"stick_mapping/{index:02x}"
        other = "right_stick" if side == "left" else "left_stick"
        for name, field in {
            "trajectory": _choice("Trajectory", curve, 7, {"raw": 0, "circle": 1}),
            "deadzone": _number("Deadzone start", curve, 9),
            "deadzone_end": _number("Deadzone end", curve, 17),
            "anti_deadzone": _number("Anti-deadzone start", curve, 10),
            "anti_deadzone_end": _number("Anti-deadzone end", curve, 18),
            "curve": _curve(curve, 11),
            "curve_type": _choice("Curve type", curve, 19, CURVE_TYPES),
            "curvature": _number("Curvature", curve, 20, unit=""),
            "axis_ratio": _number("Axis ratio", curve, 8, unit=""),
            "output": _choice("Acts as", mapping, 6,
                              {f"{side}_stick": 0, "mouse": 1, "keys": 2, other: 3}),
            "invert_x": _choice("Invert horizontal", mapping, [4, 10], ON_OFF),
            "invert_y": _choice("Invert vertical", mapping, [5, 11], ON_OFF),
            "cross": _number("Key-mode diagonal range", mapping, 1, unit=""),
            "mouse_speed": _number("Mouse speed", mapping, [8, 9], unit=""),
        }.items():
            fields[f"{side}_stick.{name}"] = field
    for index, side in enumerate(("left", "right")):
        block = f"trigger_param/{index:02x}"
        for name, field in {
            "deadzone": _number("Deadzone start", block, 4),
            "deadzone_end": _number("Deadzone end", block, 12),
            "anti_deadzone": _number("Anti-deadzone start", block, 5),
            "anti_deadzone_end": _number("Anti-deadzone end", block, 13),
            "curve": _curve(block, 6),
            "curve_type": _choice("Curve type", block, 14, CURVE_TYPES),
            "curvature": _number("Curvature", block, 15, unit=""),
            "hair_mode": _choice("Hair trigger", block, 1, {"off": 0, "adaptive": 1, "fixed": 2}),
            "hair_begin": _number("Hair trigger press", block, 2),
            "hair_end": _number("Hair trigger release", block, 3),
        }.items():
            fields[f"{side}_trigger.{name}"] = field
    for name, code in BUTTONS.items():
        block = f"key_mapping/00/{code:02x}"
        fields[f"button.{name}"] = {"label": name, "block": block, "at": [10], "type": "button",
                                    "own": code, "readonly": False}
        fields[f"toggle.{name}"] = _choice(f"{name} stays pressed", block, 7, ON_OFF)
        fields[f"turbo.{name}"] = {"label": f"{name} turbo", "block": block, "at": [8],
                                   "type": "turbo", "min": 2, "max": TURBO_MAX, "readonly": False}
    fields["vibration.left"] = _number("Left motor", "vibrate_param", 0, readonly=True)
    fields["vibration.right"] = _number("Right motor", "vibrate_param", 1, readonly=True)
    fields["light.mode"] = _choice("Effect", "light_param", 2, {
        "off": 0, "always_on": 1, "breathing": 2, "phantom_color": 3, "streamer": 4, "radar": 5}, True)
    fields["light.brightness"] = _number("Brightness", "light_param", 0, readonly=True)
    fields["light.speed"] = _number("Speed", "light_param", 1, readonly=True)
    fields["light.panel"] = _color("Panel", "light_color/04", 1)
    fields["light.home"] = _color("Home button", "light_color/00", 1)
    for layout, block in (("abxy", "light_color/05"), ("bayx", "light_color/06")):
        for index, letter in enumerate(layout):
            fields[f"light.{layout}_{letter}"] = _color(
                f"{letter.upper()} ({layout.upper()} layout)", block, 1 + 3 * index)
    fields["dpad.type"] = _choice("D-pad directions", "dpad_param", 0,
                                  {"eight_way": 0, "four_way": 1}, True)
    fields["dpad.swap"] = _choice("D-pad and stick swap", "dpad_param", 1, {
        "off": 0, "dpad_and_left_stick": 1, "dpad_and_right_stick": 2, "both_sticks": 3}, True)
    fields["dpad.layout"] = _choice("Face button layout", "dpad_param", 2,
                                    {"abxy": 1, "bayx": 2}, True)
    curve, mapping = "motion_curve/00", "motion_mapping"
    for name, field in {
        "output": _choice("Motion acts as", mapping, 2, {
            "off": 0, "left_stick": 1, "right_stick": 2, "keys": 3, "mouse": 4}, True),
        "type": _choice("Motion type", mapping, 3, {"shooting": 0, "racing": 1}, True),
        "axes": _choice("Axes", mapping, 4, {"yz": 0, "xy": 1, "xyz": 2}, True),
        "activation": _choice("Activation", mapping, 6,
                              {"off": 0, "one_shot": 1, "hold": 2, "always_on": 3}, True),
        "sensitivity_x": _number("Sensitivity X", mapping, 7, unit="", readonly=True),
        "sensitivity_y": _number("Sensitivity Y", mapping, 8, unit="", readonly=True),
        "invert_x": _choice("Invert horizontal", mapping, 9, ON_OFF, True),
        "invert_y": _choice("Invert vertical", mapping, 10, ON_OFF, True),
        "deadzone": _number("Deadzone start", curve, 7, readonly=True),
        "deadzone_end": _number("Deadzone end", curve, 15, readonly=True),
        "curve": _curve(curve, 9, True),
    }.items():
        fields[f"motion.{name}"] = field
    return fields


FIELDS = _build_fields()


class NovaError(Exception):
    pass


# --- settings <-> bytes ------------------------------------------------------

def decode(blocks):
    """Readable value of every known setting."""
    out = {}
    for setting, field in FIELDS.items():
        data, at = bytes.fromhex(blocks[field["block"]]), field["at"][0]
        if field["type"] == "button":
            out[setting] = decode_target(data)
        elif field["type"] == "turbo":
            out[setting] = data[at + 1] if data[at] else 0
        elif field["type"] == "curve":
            out[setting] = [list(data[at + i:at + i + 2]) for i in (0, 2, 4)]
        elif field["type"] == "color":
            out[setting] = list(data[at:at + 3])
        elif field["type"] == "choice":
            names = {v: k for k, v in field["options"].items()}
            out[setting] = names.get(data[at], data[at])
        else:
            out[setting] = data[at]
    return out


def decode_target(data):
    kind, count, codes = data[10], data[11], data[12:16]
    if kind == 0 and count == 0:
        return "none"
    if kind == 1 and count == 1 and codes[0] in BUTTON_NAMES:
        return BUTTON_NAMES[codes[0]]
    if kind == 2 and count in (1, 2) and codes[0] < 0x80 and (codes[1] in KEYBOARD_NAMES or count == 1):
        keys = [m for bit, m in enumerate(MODIFIERS) if codes[0] >> bit & 1]
        if count == 2:
            keys.append(KEYBOARD_NAMES[codes[1]])
        if keys:
            return "kbd:" + "+".join(keys)
    if kind == 3 and count == 4:
        for name, wanted in MOUSE.items():
            if tuple(codes) == wanted:
                return "mouse:" + name
    return "custom"


def writable(setting):
    if setting.startswith("raw:"):
        return setting[4:].split("/")[0] in SET
    return not FIELDS.get(setting, {}).get("readonly")


def with_setting(blocks, setting, value):
    """Copy of blocks with one setting changed."""
    blocks = dict(blocks)
    if setting.startswith("raw:"):
        key = setting[4:]
        if key not in blocks or key.split("/")[0] not in SET:
            raise NovaError(f"unknown or read-only block: {key}")
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]+", value) \
                or len(value) != len(blocks[key]):
            raise NovaError(f"{setting}: wrong length or not hex")
        blocks[key] = value
        return blocks
    field = FIELDS.get(setting)
    if field is None:
        raise NovaError(f"unknown setting: {setting}")
    if field["readonly"]:
        raise NovaError(f"{setting} is read-only")
    data, at, kind = bytearray.fromhex(blocks[field["block"]]), field["at"][0], field["type"]
    if kind == "button":
        data = encode_target(data, field["own"], value)
    elif kind == "turbo":
        if type(value) is not int or not (value == 0 or 2 <= value <= TURBO_MAX):
            raise NovaError(f"{setting}: use 0 for off, or 2 to {TURBO_MAX}")
        # Mode by speed and a count of 1 when off, as GameSir Connect writes them.
        mode = 0 if not value else 3 if value >= 20 else 2 if value >= 12 else 1
        data[at:at + 2] = bytes((mode, value or 1))
    elif kind == "curve":
        if not (isinstance(value, list) and len(value) == 3
                and all(isinstance(p, list) and len(p) == 2 for p in value)
                and all(type(n) is int and 0 <= n <= 100 for p in value for n in p)):
            raise NovaError(f"{setting}: expected three [x, y] points, each 0-100")
        data[at:at + 6] = bytes(n for p in value for n in p)
    else:
        if kind == "choice":
            if not isinstance(value, str) or value not in field["options"]:
                raise NovaError(f"{setting}: use one of {', '.join(field['options'])}")
            value = field["options"][value]
        elif type(value) is not int or not field["min"] <= value <= field["max"]:
            raise NovaError(f"{setting}: expected a number from {field['min']} to {field['max']}")
        for offset in field["at"]:
            data[offset] = value
    blocks[field["block"]] = bytes(data).hex()
    return blocks


def encode_target(data, own, value):
    out = bytearray(data)
    if value == "none":
        out[10:16] = bytes(6)
    elif isinstance(value, str) and value in BUTTONS:
        out[10:16] = bytes((1, 1, BUTTONS[value], 0, 0, 0))
    elif isinstance(value, str) and value.startswith("kbd:"):
        *modifiers, key = value[4:].split("+")
        if key in MODIFIERS:
            modifiers, key = [*modifiers, key], None
        if len(set(modifiers)) != len(modifiers) or any(m not in MODIFIERS for m in modifiers) \
                or (key is not None and key not in KEYBOARD):
            raise NovaError(f"unknown keyboard key: {value[4:]}")
        mask = sum(1 << MODIFIERS.index(m) for m in modifiers)
        out[10:16] = bytes((2, 1, mask, 0, 0, 0) if key is None else (2, 2, mask, KEYBOARD[key], 0, 0))
    elif isinstance(value, str) and value.startswith("mouse:") and value[6:] in MOUSE:
        out[10:16] = bytes((3, 4, *MOUSE[value[6:]]))
    else:
        raise NovaError(f"unknown button target: {value}")
    # Same turbo-count byte GameSir Connect writes; 0 on an untouched button.
    out[9] = 0 if BUTTONS.get(value) == own and out[8] == 0 else max(out[9], 1)
    return bytes(out)


def apply_settings(blocks, settings):
    for setting, value in settings.items():
        blocks = with_setting(blocks, setting, value)
    return blocks


def _expressible(setting, value):
    kind = FIELDS[setting]["type"]
    if kind == "button":
        return value != "custom"
    if kind == "turbo":
        return value == 0 or 2 <= value <= TURBO_MAX
    return isinstance(value, str) if kind == "choice" else (
        value <= FIELDS[setting]["max"] if kind == "number" else
        all(n <= 100 for p in value for n in p))


def _equivalent(key, a, b):
    """Equal, ignoring bytes GameSir Connect changes without any effect."""
    return _normal(key, a) == _normal(key, b)


def _normal(key, value):
    data = bytearray.fromhex(value)
    if key.startswith("key_mapping"):
        if data[8] == 0:         # turbo count while turbo is off
            data[9] = 0
        code = data[6]           # stick directions: "nothing" and "itself" are the same
        if code not in BUTTON_NAMES and bytes(data[10:16]) == bytes((1, 1, code, 0, 0, 0)):
            data[10:16] = bytes(6)
    return bytes(data)


def check_ranges(blocks):
    values = decode(blocks)
    for group in ("left_stick", "right_stick", "left_trigger", "right_trigger"):
        if values[f"{group}.deadzone"] >= values[f"{group}.deadzone_end"]:
            raise NovaError(f"{group}: the deadzone must start before it ends")


def settings_diff(base, target):
    """Smallest readable overlay that turns base into target, byte for byte."""
    before, after = decode(base), decode(target)
    overlay = {k: v for k, v in after.items()
               if v != before[k] and not FIELDS[k]["readonly"] and _expressible(k, v)}
    built = apply_settings(base, overlay)
    for key in BLOCKS:   # whatever the readable settings cannot express
        if key.split("/")[0] in SET and not _equivalent(key, built[key], target[key]):
            overlay["raw:" + key] = target[key]
    return overlay


# --- controller --------------------------------------------------------------

class Controller:
    def __init__(self, device):
        self.device = device

    def close(self):
        self.device.close()

    def request(self, command, payload=b"", retries=0):
        frame = bytes((7, len(payload) + 3, *command)) + payload
        if len(frame) > 32:
            raise NovaError("request too long")
        for attempt in range(retries + 1):
            for _ in range(100):   # drop stale reports; bounded, as live state may stream
                if not self.device.read(64, 1):
                    break
            if self.device.write(frame.ljust(32, b"\0")) < 0:
                raise NovaError("could not write to the dongle")
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                reply = bytes(self.device.read(64, 100))
                if len(reply) >= 4 and reply[0] == 6 and tuple(reply[2:4]) == command:
                    return reply[4:1 + reply[1]]
        raise NovaError("no reply; is the controller switched on?")

    def check_model(self):
        info = self.request(GET["device_info"], retries=2)
        if not info or info[0] != DEVICE_TYPE:
            raise NovaError("this dongle is not paired to a Super Nova; nothing was written")
        return info

    def read(self, key):
        kind, *args = key.split("/")
        args = bytes(int(a, 16) for a in args)
        data = self.request(GET[kind], args, retries=2)
        id_at, expected = {"key_mapping": (6, args[-1:]), "stick_curve": (0, args[:1]),
                           "stick_mapping": (0, args[:1]), "trigger_param": (0, args[:1]),
                           "light_color": (0, args[:1])}.get(kind, (0, b""))
        if not data or data[id_at:id_at + len(expected)] != expected:
            raise NovaError(f"unexpected reply for {key}")
        return data.hex()

    def snapshot(self):
        self.check_model()
        return {key: self.read(key) for key in BLOCKS}

    def _set(self, key, value):
        if self.request(SET[key.split("/")[0]], bytes.fromhex(value)) != b"\0":
            raise NovaError(f"the controller rejected {key}")

    def write(self, current, target):
        """Write differing blocks, verify each, then save. Any failure undoes them all."""
        changed = [k for k in BLOCKS if current[k] != target[k] and k.split("/")[0] in SET]
        for key in changed:
            if len(current[key]) != len(target[key]):
                raise NovaError(f"{key}: block sizes differ; nothing was written")
        attempted = []
        try:
            for key in changed:
                attempted.append(key)
                self._set(key, target[key])
                if self.read(key) != target[key]:
                    raise NovaError(f"{key} did not read back correctly")
            if changed and self.request(SAVE) != b"\0":
                raise NovaError("the controller refused to save")
        except Exception as error:
            failed = []
            for key in reversed(attempted):
                try:
                    self._set(key, current[key])
                    if self.read(key) != current[key]:
                        failed.append(key)
                except Exception:
                    failed.append(key)
            state = ("could NOT undo: " + ", ".join(failed)) if failed else "all changes undone"
            raise NovaError(f"{error}; {state}") from error
        return changed


def find_dongle():
    """HID path of the one Super Nova dongle; raises with a readable reason otherwise."""
    import hid
    devices = hid.enumerate(VID)
    found = [d for d in devices if d["product_id"] == PID and d["usage_page"] == USAGE_PAGE]
    if len(found) == 1:
        return found[0]["path"]
    if found:
        raise NovaError("Several dongles are plugged in. Leave only one.")
    if any(d["product_id"] in CYCLONE_PIDS for d in devices):
        raise NovaError("A Cyclone 2 is connected. This app only works with the Super Nova.")
    raise NovaError("Plug in the Super Nova dongle and turn the controller on in 2.4G mode.")


def open_controller():
    path = find_dongle()
    import hid
    device = hid.device()
    device.open_path(path)
    return Controller(device)


# --- files -------------------------------------------------------------------

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_json(path, expected):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise NovaError(f"cannot read {path}: {error}") from None
    if data.get("format") != expected:
        raise NovaError(f"{path} is not a {expected} file")
    return data


def load_blocks(path):
    blocks = load_json(path, SNAPSHOT_FORMAT)["blocks"]
    if set(blocks) != set(BLOCKS):
        raise NovaError(f"{path} is incomplete")
    return blocks


def factory():
    own = DATA / "factory-own.json"
    return load_blocks(own if own.exists() else RESOURCES / "factory-reference.json")


def profile_path(name):
    if not re.fullmatch(r"\w[\w .()+&'-]{0,59}", name) or name[-1] in " ." \
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        raise NovaError("That name can't be used. Use letters, numbers and spaces.")
    return DATA / "profiles" / f"{name}.json"


def save_snapshot(path, blocks):
    write_json(path, {"format": SNAPSHOT_FORMAT, "device_type": DEVICE_TYPE,
                      "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "blocks": blocks})
