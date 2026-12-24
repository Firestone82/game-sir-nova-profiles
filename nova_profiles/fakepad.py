"""Simulated Super Nova for tests and the demo mode."""
from . import core


class FakePad:
    """Simulated controller speaking the wire protocol."""

    def __init__(self, blocks=None, device_type=3):
        self.blocks, self.type = dict(blocks or core.factory()), device_type
        self.queue, self.sets, self.saves = [], [], 0
        self.fail_set = None      # reject the nth set
        self.corrupt_set = None   # accept but garble the nth set

    def close(self):
        pass

    def read(self, size, timeout):
        return list(self.queue.pop(0)) if self.queue else []

    def write(self, report):
        assert len(report) == 32 and report[0] == 7
        command, payload = tuple(report[2:4]), bytes(report[4:1 + report[1]])
        self.queue.append(bytes((6, 4, 0x0A, 0x0D, 1)))  # unsolicited noise
        if command == core.SAVE:
            self.saves += 1
            body = b"\0"
        elif command == core.GET["device_info"]:
            body = bytes((self.type, 1, 6, 0, 0, 0, 0, 0, 0, 76, 0))
        elif command in core.GET.values():
            kind = next(k for k, v in core.GET.items() if v == command)
            body = bytes.fromhex(self.blocks["/".join([kind, *(f"{b:02x}" for b in payload)])])
        else:
            kind = next(k for k, v in core.SET.items() if v == command)
            args = {"key_mapping": payload[:1] + payload[6:7], "stick_curve": payload[:2],
                    "vibrate_param": b"", "light_param": b""}.get(kind, payload[:1])
            key = "/".join([kind, *(f"{b:02x}" for b in args)])
            assert key in self.blocks
            self.sets.append(key)
            if len(self.sets) == self.fail_set:
                body = b"\1"
            else:
                if len(self.sets) == self.corrupt_set:
                    payload = payload[:-1] + bytes((payload[-1] ^ 1,))
                self.blocks[key] = payload.hex()
                body = b"\0"
        self.queue.append((bytes((6, len(body) + 3, *command)) + body).ljust(64, b"\0"))
        return 32
