"""Папка проекта на рабочем столе.

Внутри: «Файлы проекта» (.blend, рефы, фото), «Пробные рендеры», «Готовые рендеры» и «Временные кадры».
Это не копии, а ссылки Windows (junction) на те же папки в библиотеке и Хранилище:
файл, положенный в одном месте, сразу виден в другом, даже когда
программа закрыта, и место на диске не тратится дважды. Если удалить папку со стола, файлы
в Хранилище останутся.

В project.json поле "desktop_folder": нет поля — папку ещё не создавали; путь — папка есть;
пустая строка — папку убрали, сами больше не создаём (можно вернуть из меню проекта).
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

from .storage import safe_name, unique_path

KEY = "desktop_folder"
from . import resources

ICO = resources.ICO


def supported() -> bool:
    return sys.platform == "win32"


def desktop_dir() -> Path:
    env = os.environ.get("BN_DESKTOP_DIR")  # для тестов
    if env:
        return Path(env)
    from PySide6.QtCore import QStandardPaths
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation))


PROJECT_LINK = "Файлы проекта"   # .blend, рефы, фото — сама папка проекта из библиотеки


def _targets(project) -> list[tuple[str, Path]]:
    return [(PROJECT_LINK, project.folder), ("Пробные рендеры", project.test_path),
            ("Готовые рендеры", project.final_path), ("Временные кадры", project.frames_path)]


def _our_links(folder: Path, project) -> list[Path]:
    """Ссылки в папке на столе, которые ведут в нашу библиотеку (в том числе с названиями на другом языке)."""
    root = _norm(project.library_root)
    want = {_norm(t) for _n, t in _targets(project)}  # рендеры могут лежать и рядом с .blend, вне библиотеки
    try:
        return [c for c in folder.iterdir() if _is_link(c)
                and (_link_target(c).startswith(str(root)) or _link_target(c) in want)]
    except OSError:
        return []


def _needs_repair(folder: Path, project) -> bool:
    if folder.name != safe_name(project.name):
        return True
    for title, target in _targets(project):
        link = folder / title
        if _is_link(link):
            if _link_target(link) != _norm(target):
                return True
        elif not link.exists():
            return True
    return False


def _is_link(p: Path) -> bool:
    try:
        return os.path.isjunction(p) or p.is_symlink()
    except OSError:
        return False


def _norm(p) -> str:
    s = str(p)
    if s.startswith("\\\\?\\"):
        s = s[4:]
    return os.path.normcase(os.path.abspath(s))


def _link_target(p: Path) -> str:
    try:
        return _norm(os.readlink(p))
    except OSError:
        return ""


def _make_link(link: Path, target: Path):
    target.mkdir(parents=True, exist_ok=True)
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    except (ImportError, AttributeError, OSError):
        pass
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def is_ours(folder: Path, project) -> bool:
    """Папка на столе наша, если внутри ссылка на хранилище этого проекта."""
    if not folder.is_dir():
        return False
    want = {_norm(t) for _n, t in _targets(project)}
    try:
        return any(_is_link(c) and _link_target(c) in want for c in folder.iterdir())
    except OSError:
        return False


def current(project) -> Path | None:
    """Папка проекта на столе, если она есть."""
    raw = project.data.get(KEY)
    if not raw:
        return None
    folder = Path(raw)
    return folder if is_ours(folder, project) else None


def wanted(project) -> bool:
    """Папка должна быть на столе: проект в работе, привязан к .blend и её не убирали через меню.
    Если папка пропала сама (удалили в Проводнике, убрал OneDrive) — создаём заново."""
    return (ENABLED and supported() and project.data.get(KEY, None) != "" and project.status == "active"
            and bool(project.blend_path))


ENABLED = True  # настройка «Создавать папки проектов на рабочем столе»
_last_try: dict[str, float] = {}
RETRY_SECONDS = 30  # если что-то упорно удаляет папку, не пересоздаём её каждые пару секунд


def _set_icon(folder: Path):
    """Иконка программы на папке: desktop.ini + атрибут «только чтение» у папки."""
    if not ICO.is_file():
        return
    ini = folder / "desktop.ini"
    try:
        if ini.exists():
            ctypes.windll.kernel32.SetFileAttributesW(str(ini), 0x80)
        ini.write_text(f"[.ShellClassInfo]\r\nIconResource={ICO},0\r\nInfoTip=Папка проекта «Блокнот 3D»: "
                       f"те же файлы, что в Хранилище\r\n", encoding="utf-16", newline="")
        ctypes.windll.kernel32.SetFileAttributesW(str(ini), 0x2 | 0x4)  # скрытый + системный
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(folder))
        if attrs != -1:
            ctypes.windll.kernel32.SetFileAttributesW(str(folder), attrs | 0x1)
    except OSError:
        pass


def ensure(project) -> Path:
    """Создать или починить папку на столе. Сохраняет путь в project.data (не в файл)."""
    folder = current(project)
    name = safe_name(project.name)
    if folder is not None:
        if folder.name != name and not (folder.parent / name).exists():  # проект переименовали
            try:
                folder = folder.rename(folder.parent / name)
            except OSError:
                pass
    else:
        base = desktop_dir()
        folder = base / name
        if folder.exists() and not is_ours(folder, project):
            folder = unique_path(base, f"{name} (Блокнот 3D)")
        folder.mkdir(parents=True, exist_ok=True)
    titles = [name_ for name_, _ in _targets(project)]
    for link in _our_links(folder, project):
        if link.name not in titles:  # ссылка со старым названием (сменили язык)
            os.rmdir(link)
    for title, target in _targets(project):
        link = folder / title
        if _is_link(link):
            if _link_target(link) == _norm(target) and target.is_dir():
                continue
            os.rmdir(link)  # убирает только ссылку, файлы не трогает
        elif link.exists():
            continue  # там своя обычная папка: не трогаем
        _make_link(link, target)
    from . import folder_icon
    own = folder_icon.icon_file(project)
    if own is not None:  # своя иконка из обложки
        folder_icon.apply(folder, own, f"Блокнот 3D · {project.name}")
    else:
        _set_icon(folder)
    project.data[KEY] = str(folder)
    return folder


def remove(project) -> bool:
    """Убрать папку со стола: только ссылки и desktop.ini. Файлы в Хранилище остаются.
    Если в папку на столе положили что-то своё, папку оставляем."""
    raw = project.data.get(KEY)
    project.data[KEY] = ""
    if not raw:
        return False
    folder = Path(raw)
    if not is_ours(folder, project):
        return False
    for link in _our_links(folder, project):
        try:
            os.rmdir(link)
        except OSError:
            pass
    ini = folder / "desktop.ini"
    try:
        if ini.exists():
            ctypes.windll.kernel32.SetFileAttributesW(str(ini), 0x80)
            ini.unlink()
        ctypes.windll.kernel32.SetFileAttributesW(str(folder), 0x10)
        folder.rmdir()
    except OSError:
        return False
    return True


def sync(project) -> bool:
    """Вызывается при каждом обновлении списка. True, если project.data поменялся и надо сохранить."""
    if not supported():
        return False
    before = project.data.get(KEY, None)
    folder = current(project)
    if folder is None and not wanted(project):
        return False
    if folder is not None and not _needs_repair(folder, project):
        return False
    import time
    key = str(project.folder)
    if time.monotonic() - _last_try.get(key, -1e9) < RETRY_SECONDS:
        return False
    _last_try[key] = time.monotonic()
    try:
        ensure(project)
    except OSError as e:
        print("[Блокнот 3D] папка на рабочем столе:", e)
        return False
    return project.data.get(KEY, None) != before
