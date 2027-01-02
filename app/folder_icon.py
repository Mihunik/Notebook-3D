"""Своя иконка у папки каждого проекта: папка, на которой картинка обложки.

Иконка рисуется из обложки (если обложки нет — из превью .blend) и ставится на:
- папку проекта в библиотеке (projects/<проект>);
- папку проекта на рабочем столе, если она есть.
Меняешь обложку — иконка меняется сама. Файл иконки лежит в папке проекта, скрытый.
В project.json поле "folder_icon" запоминает, из чего иконка нарисована, чтобы не перерисовывать зря.
Если иконку с папки стёрла другая программа, она возвращается сама. Картинку, которую человек поставил папке
сам (Свойства → Настройка → Сменить значок), не трогаем, пока не поменяется обложка.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import struct
import sys
import time
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

KEY = "folder_icon"
PREFIX = ".icon-"
SIZES = (256, 64, 48, 32, 16)
from . import resources

APP_ICO = resources.ICO


def supported() -> bool:
    return sys.platform == "win32"


# ---------------------------------------------------------------- рисование

def _source(project):
    """(путь к картинке, ключ) или (None, None)."""
    path = project.cover_path()
    if path is None and project.blend_exists():
        path = Path(project.blend_path)
    if path is None:
        return None, None
    try:
        st = os.stat(path)
    except OSError:
        return None, None
    return path, f"{path}|{st.st_mtime_ns}|{st.st_size}"


def render(pm, size: int) -> QImage:
    """Папка с картинкой на передней стенке."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    s = float(size)
    pad = s * 0.04
    r = s * 0.07
    # задняя стенка с ушком
    back = QPainterPath()
    back.moveTo(pad + r, s * 0.14)
    back.lineTo(s * 0.40 - r, s * 0.14)
    back.quadTo(s * 0.40, s * 0.14, s * 0.44, s * 0.20)
    back.lineTo(s - pad - r, s * 0.20)
    back.quadTo(s - pad, s * 0.20, s - pad, s * 0.20 + r)
    back.lineTo(s - pad, s * 0.80)
    back.lineTo(pad, s * 0.80)
    back.lineTo(pad, s * 0.14 + r)
    back.quadTo(pad, s * 0.14, pad + r, s * 0.14)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1d6b45"))
    p.drawPath(back)
    # передняя стенка: картинка
    front = QRectF(pad, s * 0.27, s - 2 * pad, s * 0.69)
    clip = QPainterPath()
    clip.addRoundedRect(front, r, r)
    p.save()
    p.setClipPath(clip)
    if pm is not None and not pm.isNull():
        sc = pm.scaled(int(front.width()), int(front.height()), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                       Qt.TransformationMode.SmoothTransformation)
        x = front.x() + (front.width() - sc.width()) / 2
        y = front.y() + (front.height() - sc.height()) / 2
        p.drawPixmap(int(x), int(y), sc)
    else:
        p.fillRect(front, QColor("#2a8f5c"))
    g = QLinearGradient(0, front.top(), 0, front.top() + front.height() * 0.35)  # блик сверху
    g.setColorAt(0, QColor(255, 255, 255, 60))
    g.setColorAt(1, QColor(255, 255, 255, 0))
    p.fillRect(front, g)
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#7fe0a8"), max(1.0, s / 64)))
    p.drawRoundedRect(front.adjusted(0.5, 0.5, -0.5, -0.5), r, r)
    p.end()
    return img


def write_ico(path: Path, images: list[QImage]):
    """ICO с PNG внутри (так понимает любая Windows начиная с Vista)."""
    blobs = []
    for im in images:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        im.save(buf, "PNG")
        buf.close()
        blobs.append((im.width(), bytes(ba.data())))
    out = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    for w, data in blobs:
        d = 0 if w >= 256 else w
        out += struct.pack("<BBBBHHII", d, d, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out += b"".join(d for _w, d in blobs)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(out)
    os.replace(tmp, path)


# ---------------------------------------------------------------- Windows

def _attrs(path, value):
    try:
        ctypes.windll.kernel32.SetFileAttributesW(str(path), value)
    except (AttributeError, OSError):
        pass


def apply(folder: Path, ico: Path, tip: str = ""):
    """Поставить иконку на папку: desktop.ini + атрибут «только чтение» у папки."""
    if not ico.is_file() or not folder.is_dir():
        return
    ini = folder / "desktop.ini"
    text = f"[.ShellClassInfo]\r\nIconResource={ico},0\r\n" + (f"InfoTip={tip}\r\n" if tip else "")
    a = ctypes.windll.kernel32.GetFileAttributesW(str(folder))
    try:
        same = ini.exists() and _read_ini(ini) == text
        if same and a & 0x1:
            return
        if not same:
            if ini.exists():
                _attrs(ini, 0x80)
            ini.write_text(text, encoding="utf-16", newline="")
            _attrs(ini, 0x2 | 0x4)  # скрытый + системный
        if a != -1:
            _attrs(folder, a | 0x1)
    except OSError:
        return
    refresh(folder)


def _read_ini(ini: Path) -> str:
    raw = ini.read_bytes()
    return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "mbcs", "ignore")


_checked: dict[str, tuple] = {}   # папка → (отпечаток desktop.ini, цела ли иконка)
_repaired: dict[str, float] = {}
REPAIR_SECONDS = 60  # если что-то упорно стирает иконку, не спорим с ним каждые пару секунд


def intact(folder: Path) -> bool:
    """На папке всё ещё есть иконка: наша или та, что человек выбрал сам."""
    try:
        ini = folder / "desktop.ini"
        st = os.stat(ini)
        mark = (st.st_mtime_ns, st.st_size, ctypes.windll.kernel32.GetFileAttributesW(str(folder)) & 0x5)
    except OSError:
        return False
    hit = _checked.get(str(folder))
    if hit is None or hit[0] != mark:
        try:
            lines = [x.strip().partition("=") for x in _read_ini(ini).splitlines()]
        except OSError:
            return True  # файл занят: посмотрим в следующий раз
        icons = [v.strip().rpartition(",")[0] or v.strip() for k, _eq, v in lines
                 if k.strip().lower() in ("iconresource", "iconfile") and v.strip()]
        named = bool(icons) and not (PREFIX in icons[0] and not os.path.exists(icons[0]))  # наш файл мог пропасть
        hit = _checked[str(folder)] = (mark, named and mark[2] != 0)
    return hit[1]


def refresh(folder: Path):
    """Сказать Проводнику, что у папки новая иконка."""
    try:
        shell = ctypes.windll.shell32
        shell.SHChangeNotify(0x00002000, 0x0005, ctypes.c_wchar_p(str(folder)), None)          # UPDATEITEM
        shell.SHChangeNotify(0x00001000, 0x0005, ctypes.c_wchar_p(str(folder.parent)), None)   # UPDATEDIR
    except (AttributeError, OSError):
        pass


# ---------------------------------------------------------------- проект

def _folders(project) -> list[Path]:
    from . import desktop_link
    out = [project.folder]
    desk = desktop_link.current(project)
    if desk is not None:
        out.append(desk)
    return out


def icon_file(project) -> Path | None:
    files = sorted(project.folder.glob(PREFIX + "*.ico"))
    return files[-1] if files else None


def sync(project, force=False) -> bool:
    """Нарисовать/обновить иконку, если обложка поменялась. True, если project.data поменялся."""
    if not supported():
        return False
    src, src_key = _source(project)
    folders = _folders(project)
    key = f"{src_key}|{'|'.join(str(f) for f in folders)}" if src_key else f"app|{'|'.join(str(f) for f in folders)}"
    ico = icon_file(project)
    if not force and project.data.get(KEY) == key and (src_key is None or ico is not None):
        lost = [f for f in folders if not intact(f) and time.monotonic() - _repaired.get(str(f), -1e9) > REPAIR_SECONDS]
        for f in lost:  # иконку стёрли: возвращаем ту же
            _repaired[str(f)] = time.monotonic()
            apply(f, ico or APP_ICO, f"Блокнот 3D · {project.name}")
        return False
    tip = f"Блокнот 3D · {project.name}"
    if src_key is None:  # картинки нет: иконка программы
        for old in project.folder.glob(PREFIX + "*.ico"):
            _remove(old)
        for f in folders:
            apply(f, APP_ICO, tip)
    else:
        from .widgets import load_pixmap
        pm = load_pixmap(src, 512)
        if pm is None:
            return False
        name = PREFIX + hashlib.md5(src_key.encode()).hexdigest()[:10] + ".ico"
        new = project.folder / name
        if not new.is_file():
            write_ico(new, [render(pm, s) for s in SIZES])
            _attrs(new, 0x2)  # скрытый
        for old in project.folder.glob(PREFIX + "*.ico"):
            if old.name != name:
                _remove(old)
        for f in folders:
            apply(f, new, tip)
    project.data[KEY] = key
    return True


def _remove(path: Path):
    _attrs(path, 0x80)
    try:
        path.unlink()
    except OSError:
        pass
