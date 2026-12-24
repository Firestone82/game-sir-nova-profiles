"""Windows features: running programs, their icons and global keyboard shortcuts."""
import base64
import ctypes
import functools
import logging
import os
import queue
import re
import threading
from ctypes import wintypes
from pathlib import Path

MODIFIERS = {"Ctrl": 0x2, "Alt": 0x1, "Shift": 0x4, "Win": 0x8}
KEYS = {**{chr(c): c for c in (*range(0x30, 0x3A), *range(0x41, 0x5B))},
        **{f"F{i}": 0x6F + i for i in range(1, 25)},
        **{f"Num{i}": 0x60 + i for i in range(10)}}
NO_REPEAT, WM_HOTKEY, WM_WAKE, WM_QUIT = 0x4000, 0x0312, 0x8000, 0x0012


def parse_shortcut(text):
    """'Ctrl+Alt+1' -> (modifier bits, virtual key). None when it isn't usable."""
    *modifiers, key = re.split(r"\+", text)
    if key not in KEYS or len(set(modifiers)) != len(modifiers) \
            or any(m not in MODIFIERS for m in modifiers) or not {"Ctrl", "Alt"} & set(modifiers):
        return None
    return sum(MODIFIERS[m] for m in modifiers), KEYS[key]


class System:
    def __init__(self, title=""):
        self.title = title   # of the app's own window
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.K32EnumProcesses.argtypes = [
            ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.RegisterHotKey.argtypes = [
            wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.PostThreadMessageW.argtypes = [
            wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self._requests, self._thread_id = queue.Queue(), None
        self._names, self._callback = {}, None

    def _path(self, pid):
        handle = self.kernel.OpenProcess(0x1000, False, pid)   # limited query only
        if not handle:
            return None
        try:
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            ok = self.kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
            return buffer.value if ok else None
        finally:
            self.kernel.CloseHandle(handle)

    def programs(self):
        """Lower-case paths of every running program that can be queried."""
        pids, used = (wintypes.DWORD * 8192)(), wintypes.DWORD()
        if not self.kernel.K32EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(used)):
            raise ctypes.WinError(ctypes.get_last_error())
        paths = (self._path(pid) for pid in pids[:used.value // 4] if pid)
        return {p.lower() for p in paths if p}

    def open_windows(self):
        """Programs with a visible window: [{'title', 'path'}]."""
        found, windows_dir = {}, os.environ.get("SystemRoot", r"C:\Windows").lower() + "\\"

        def visit(window, _):
            title = ctypes.create_unicode_buffer(256)
            if self.user.IsWindowVisible(window) and self.user.GetWindowTextW(window, title, 256):
                pid = wintypes.DWORD()
                self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
                path = self._path(pid.value) if pid.value != os.getpid() else None
                if path and not path.lower().startswith(windows_dir):
                    found.setdefault(path.lower(), {"title": title.value, "path": path})
            return True
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit)
        self.user.EnumWindows(callback, 0)
        return sorted(found.values(), key=lambda w: Path(w["path"]).stem.lower())

    @staticmethod
    @functools.lru_cache(256)
    def icon(path):
        """A program's icon as a base64 PNG, or None."""
        if not path.lower().endswith(".exe") or not Path(path).is_file():
            return None
        try:
            import clr
            clr.AddReference("System.Drawing")
            from System.Drawing import Icon
            from System.Drawing.Imaging import ImageFormat
            from System.IO import MemoryStream
            stream = MemoryStream()
            Icon.ExtractAssociatedIcon(path).ToBitmap().Save(stream, ImageFormat.Png)
            return base64.b64encode(bytes(stream.ToArray())).decode()
        except Exception:
            logging.exception("no icon for a game")
            return None

    def title_bar(self, dark):
        self.user.FindWindowW.restype = wintypes.HWND
        window, value = self.user.FindWindowW(None, self.title), ctypes.c_int(bool(dark))
        if window:
            ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(
                wintypes.HWND(window), 20, ctypes.byref(value), ctypes.sizeof(value))

    def sound(self, good):
        self.user.MessageBeep(0x40 if good else 0x10)

    # Shortcuts belong to the thread that registers them, so one thread does it all.
    def start_shortcuts(self, callback):
        self._callback, ready = callback, threading.Event()
        threading.Thread(target=self._shortcut_loop, args=(ready,), daemon=True).start()
        ready.wait(5)

    def set_shortcuts(self, shortcuts):
        """Register {profile: 'Ctrl+Alt+1'}; returns the profiles whose shortcut is taken."""
        done = queue.Queue()
        self._requests.put((dict(shortcuts), done))
        self.user.PostThreadMessageW(self._thread_id, WM_WAKE, 0, 0)
        return done.get(timeout=5)

    def _shortcut_loop(self, ready):
        message = wintypes.MSG()
        self.user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)   # creates the queue
        self._thread_id = self.kernel.GetCurrentThreadId()
        ready.set()
        while self.user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and message.wParam in self._names:
                threading.Thread(target=self._callback, args=(self._names[message.wParam],),
                                 daemon=True).start()
            while not self._requests.empty():
                shortcuts, done = self._requests.get()
                for number in self._names:
                    self.user.UnregisterHotKey(None, number)
                self._names, taken = {}, []
                for number, (name, text) in enumerate(shortcuts.items(), 1):
                    modifiers, key = parse_shortcut(text)
                    if self.user.RegisterHotKey(None, number, modifiers | NO_REPEAT, key):
                        self._names[number] = name
                    else:
                        taken.append(name)
                done.put(taken)


def already_running(title):
    """True when another copy is open; brings its window to the front."""
    kernel, user = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32")
    kernel.CreateMutexW.restype = wintypes.HANDLE
    already_running.mutex = kernel.CreateMutexW(None, False, "game-sir-nova-profiles")
    if ctypes.get_last_error() != 183:
        return False
    user.FindWindowW.restype = wintypes.HWND
    window = user.FindWindowW(None, title)
    if window:
        user.ShowWindow(wintypes.HWND(window), 9)
        user.SetForegroundWindow(wintypes.HWND(window))
    return True
