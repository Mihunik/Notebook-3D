"""Поиск и запуск Блендера, чтение превью из .blend-файла."""
from __future__ import annotations

import gzip
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from . import resources

ADDON_FILE = resources.ADDON
ADDON_MODULE = "blender_notebook"


def _steam_roots() -> list[Path]:
    roots = []
    for base in (Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")):
        if not base.is_dir():
            continue
        roots.append(base)
        vdf = base / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            roots.append(Path(m.group(1).replace("\\\\", "\\")))
    return roots


def _version_key(path: Path):
    return [int(x) for x in re.findall(r"\d+", path.parent.name)] or [0]


def find_blender() -> str:
    """Ищем blender.exe: Steam, Program Files, PATH."""
    found: list[Path] = []
    for root in _steam_roots():
        exe = root / "steamapps" / "common" / "Blender" / "blender.exe"
        if exe.is_file():
            found.append(exe)
    for pf in {os.environ.get("ProgramFiles", r"C:\Program Files"), r"C:\Program Files"}:
        base = Path(pf) / "Blender Foundation"
        if base.is_dir():
            found.extend(sorted(base.glob("*/blender.exe"), key=_version_key, reverse=True))
    which = shutil.which("blender")
    if which:
        found.append(Path(which))
    return str(found[0]) if found else ""


def launch(exe: str, blend: str | None = None) -> None:
    args = [exe] + ([blend] if blend else [])
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        if resources.FROZEN:  # чтобы Блендер не искал свои библиотеки в нашей папке распаковки
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen(args, cwd=os.path.dirname(blend) if blend else None, creationflags=flags, close_fds=True)


def create_blend_args(exe: str, target: Path) -> list[str]:
    """Блендер в фоне берёт твой стартовый файл и сохраняет его как новый проект."""
    expr = f"import bpy; bpy.ops.wm.save_as_mainfile(filepath={str(target)!r})"
    return [exe, "-b", "--python-expr", expr]


BUILD_VIDEO_SCRIPT = resources.BUILD_VIDEO


def build_video_args(exe: str, frames_dir: Path, out: Path, fps: int, quality="high") -> list[str]:
    """Собрать mp4 из кадров. --factory-startup: без пользовательских аддонов и настроек."""
    return [exe, "-b", "--factory-startup", "--python", str(BUILD_VIDEO_SCRIPT), "--",
            str(frames_dir), str(out), str(int(fps)), quality]


def install_addon_args(exe: str) -> list[str]:
    expr = (
        "import bpy, addon_utils\n"
        f"bpy.ops.preferences.addon_install(filepath={str(ADDON_FILE)!r}, overwrite=True)\n"
        f"addon_utils.enable({ADDON_MODULE!r}, default_set=True, persistent=True)\n"
        "bpy.ops.wm.save_userpref()\n"
        "print('BN_ADDON_OK')\n"
    )
    return [exe, "-b", "--python-expr", expr]


# ------------------------------------------------------------ превью .blend

def read_blend_thumbnail(path: str):
    """Возвращает (ширина, высота, RGBA-байты снизу вверх) или None.

    Блендер хранит превью в блоке TEST в самом начале файла."""
    try:
        with open(path, "rb") as f:
            magic = f.read(4)
        if magic[:2] == b"\x1f\x8b":
            opener = gzip.open
        elif magic == b"\x28\xb5\x2f\xfd":
            try:
                from compression import zstd  # Python 3.14+
            except ImportError:
                return None
            opener = zstd.open
        else:
            opener = open
        with opener(path, "rb") as f:
            data = f.read(6 * 1024 * 1024)
        return _parse_thumbnail(data)
    except Exception:
        return None


def _parse_thumbnail(data: bytes):
    if not data.startswith(b"BLENDER"):
        return None
    if data[7:9].isdigit():  # формат Блендера 5.0+: BLENDER17-01v0500
        header = int(data[7:9])
        endian = data[12:13]
        large, ptr = True, 8
        pos = header
    else:  # старый формат: BLENDER-v405
        ptr = 8 if data[7:8] == b"-" else 4
        endian = data[8:9]
        large = False
        pos = 12
    e = "<" if endian == b"v" else ">"
    for _ in range(200):
        if pos + 16 > len(data):
            return None
        code = data[pos:pos + 4]
        if large:
            _sdna, _old, length, _nr = struct.unpack_from(e + "iQqq", data, pos + 4)
            body = pos + 32
        else:
            length = struct.unpack_from(e + "i", data, pos + 4)[0]
            body = pos + 8 + ptr + 8
        if code == b"TEST":
            w, h = struct.unpack_from(e + "ii", data, body)
            size = w * h * 4
            if 0 < w <= 2048 and 0 < h <= 2048 and length >= 8 + size and body + 8 + size <= len(data):
                return w, h, data[body + 8: body + 8 + size]
            return None
        if code in (b"ENDB", b"DNA1", b"GLOB") or length < 0:
            return None
        pos = body + length
    return None
