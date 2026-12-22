"""Иконка .ico и ярлык на рабочем столе."""
from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice

from . import resources
from .theme import ICON_SIZES, draw_logo

APP_DIR = Path(__file__).resolve().parent.parent
ICO_PATH = resources.ICO


def write_ico(path: Path = ICO_PATH) -> Path:
    """ICO с PNG внутри: все размеры от 16 до 256."""
    images = []
    for size in ICON_SIZES:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        draw_logo(size).save(buf, "PNG")
        images.append((size, bytes(buf.data())))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
        blobs += data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entries + blobs)
    return path


def pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.is_file() else exe)


def create_desktop_shortcut() -> str:
    """Создаёт «Блокнот 3D.lnk» на рабочем столе. Возвращает путь к ярлыку."""
    ico = write_ico()
    if resources.FROZEN:  # собранный .exe: ярлык прямо на него
        target, arguments, workdir = sys.executable, "", str(Path(sys.executable).parent)
    else:
        target, arguments, workdir = pythonw(), f'"{APP_DIR / "main.py"}"', str(APP_DIR)
    ps = (
        "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
        "$d = [Environment]::GetFolderPath('Desktop');"
        "$lnk = Join-Path $d 'Блокнот 3D.lnk';"
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk);"
        f"$s.TargetPath = '{_q(target)}';"
        f"$s.Arguments = '{_q(arguments)}';"
        f"$s.WorkingDirectory = '{_q(workdir)}';"
        f"$s.IconLocation = '{_q(str(ico))},0';"
        "$s.Description = 'Блокнот 3D: заметки и прогресс проектов Блендера';"
        "$s.Save();"
        "Write-Output $lnk"
    )
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "не получилось создать ярлык")
    return out.stdout.strip().splitlines()[-1]


def _q(s: str) -> str:
    return s.replace("'", "''")
