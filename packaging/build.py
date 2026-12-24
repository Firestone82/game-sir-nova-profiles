"""Builds dist/NovaProfiles.exe: a single file that needs no Python."""
import sys
import tempfile
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from nova_profiles import __version__  # noqa: E402

number = tuple(map(int, __version__.split("."))) + (0,)
strings = {"FileDescription": "Nova Profiles", "ProductName": "Nova Profiles",
           "FileVersion": __version__, "ProductVersion": __version__,
           "OriginalFilename": "NovaProfiles.exe"}
version = f"""VSVersionInfo(ffi=FixedFileInfo(filevers={number}, prodvers={number}), kids=[
StringFileInfo([StringTable('040904B0', [{', '.join(f'StringStruct({k!r}, {v!r})' for k, v in strings.items())}])]),
VarFileInfo([VarStruct('Translation', [1033, 1200])])])"""  # noqa: E501

with tempfile.TemporaryDirectory() as work:
    version_file = Path(work) / "version.txt"
    version_file.write_text(version, encoding="utf-8")
    data = ROOT / "nova_profiles"
    PyInstaller.__main__.run([
        str(ROOT / "packaging" / "run.py"), "--onefile", "--windowed", "--noconfirm", "--clean",
        "--name", "NovaProfiles", "--icon", str(ROOT / "packaging" / "icon.ico"),
        "--version-file", str(version_file), "--paths", str(ROOT),
        "--add-data", f"{data / 'ui.html'}:nova_profiles",
        "--add-data", f"{data / 'factory-reference.json'}:nova_profiles",
        "--hidden-import", "nova_profiles.fakepad",
        "--distpath", str(ROOT / "dist"), "--workpath", work, "--specpath", work])
