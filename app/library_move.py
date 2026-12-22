"""Перенос всей библиотеки (проекты, хранилище, корзина) в другую папку.

Что делаем:
1. Переносим каждую папку верхнего уровня. На том же диске это мгновенное переименование;
   если не вышло (другой диск, файлы OneDrive только в облаке), копируем файл за файлом,
   сверяем количество и размер и только потом удаляем старое.
2. Переписываем пути внутри project.json, live.json, _info.json и storage.json:
   обложки из хранилища, .blend внутри папки проекта и т. п.
3. Перенаправляем ссылки «Готовые рендеры» / «Временные кадры» в папках проектов на рабочем столе.
4. Старую пустую папку библиотеки удаляем.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .storage import STORAGE_DIR


def _n(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def is_onedrive(path) -> bool:
    s = _n(path)
    for var in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        root = os.environ.get(var)
        if root and (s == _n(root) or s.startswith(_n(root) + os.sep)):
            return True
    return f"{os.sep}onedrive" in s.lower()


def blender_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq blender.exe", "/NH"], capture_output=True, text=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "blender.exe" in out.lower()


def scan(root: Path) -> tuple[int, int]:
    """(файлов, байт) в библиотеке. Ссылки не обходим."""
    files = size = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))
                       and not os.path.isjunction(os.path.join(dirpath, d))]
        for f in filenames:
            files += 1
            try:
                size += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return files, size


def check_target(old: Path, new: Path) -> str | None:
    """Текст ошибки или None, если переносить можно."""
    o, n = _n(old), _n(new)
    if o == n:
        return "Это та же самая папка."
    if n.startswith(o + os.sep):
        return "Новая папка не может лежать внутри старой библиотеки."
    if o.startswith(n + os.sep):
        return "Выбери отдельную папку, а не ту, в которой лежит библиотека."
    if new.exists():
        if not new.is_dir():
            return "Там уже есть файл с таким именем."
        if any(c.name.lower() != "desktop.ini" for c in new.iterdir()):
            return "Папка не пустая. Выбери пустую или новую папку."
    return None


def suggest_target(chosen: Path, old: Path) -> Path:
    """Выбрали папку: если она пустая — переносим прямо в неё, иначе создаём внутри «<имя библиотеки>»."""
    if chosen.is_dir() and any(c.name.lower() != "desktop.ini" for c in chosen.iterdir()):
        return chosen / (old.name or "Блокнот 3D")  # keep
    return chosen


class Mover:
    """Перенос с прогрессом: done/total в байтах, current — имя файла. Запускать в потоке."""

    def __init__(self, old: Path, new: Path):
        self.old, self.new = Path(old), Path(new)
        self.total_files, self.total = scan(self.old)
        self.done = 0
        self.current = ""
        self.errors: list[str] = []
        self.finished = False
        self.ok = False
        self.copied = False  # копировали (а не переименовывали): старое ушло в Корзину

    # ---------- перенос файлов
    def run(self):
        try:
            self._run()
            self.ok = not self.errors
        except Exception as e:  # noqa: BLE001 — показываем пользователю
            self.errors.append(str(e))
        finally:
            self.finished = True

    def _run(self):
        self.new.mkdir(parents=True, exist_ok=True)
        # Из OneDrive только копируем: у файлов «только в облаке» простое переименование
        # может оставить пустые заглушки, а чтение при копировании их скачивает.
        may_rename = not is_onedrive(self.old)
        for entry in sorted(self.old.iterdir()):
            if entry.name.lower() == "desktop.ini":
                continue
            dst = self.new / entry.name
            self.current = entry.name
            if may_rename:
                try:
                    os.rename(entry, dst)  # тот же диск: мгновенно
                    self.done += (scan(dst)[1] if dst.is_dir() else dst.stat().st_size)
                    continue
                except OSError:
                    pass
            self._copy_then_delete(entry, dst)
        rewrite_paths(self.new, self.old, self.new)
        try:  # старая папка теперь пустая (кроме desktop.ini от OneDrive)
            ini = self.old / "desktop.ini"
            if ini.exists() and len(list(self.old.iterdir())) == 1:
                ini.unlink()
            self.old.rmdir()
        except OSError:
            pass

    def _copy_then_delete(self, src: Path, dst: Path):
        self.copied = True
        if src.is_file():
            self._copy_file(src, dst)
            if dst.is_file() and dst.stat().st_size == src.stat().st_size:
                _remove_source(src)
            else:
                self.errors.append(f"{src.name}: размер не совпал, оставил на старом месте")
            return
        before = scan(src)
        for dirpath, dirnames, filenames in os.walk(src):
            rel = Path(dirpath).relative_to(src)
            (dst / rel).mkdir(parents=True, exist_ok=True)
            for f in filenames:
                self._copy_file(Path(dirpath) / f, dst / rel / f)
        after = scan(dst)
        if after == before:
            _remove_source(src)
        else:
            self.errors.append(f"«{src.name}»: скопировалось не всё ({after[0]} из {before[0]} файлов), "
                               "старая папка оставлена как есть")

    def _copy_file(self, src: Path, dst: Path):
        self.current = src.name
        try:
            shutil.copy2(src, dst)
            self.done += dst.stat().st_size
        except OSError as e:
            self.errors.append(f"{src.name}: {e}")


def _remove_source(src: Path):
    """Старую копию — в Корзину Windows (на всякий случай), если не вышло — удалить."""
    try:
        from PySide6.QtCore import QFile
        ok = QFile.moveToTrash(str(src))
        if (ok[0] if isinstance(ok, tuple) else ok):
            return
    except Exception:  # noqa: BLE001
        pass
    if src.is_dir():
        shutil.rmtree(src, ignore_errors=True)
    else:
        src.unlink(missing_ok=True)


# ---------- пути внутри файлов

def _rebase_value(v, old: str, new: str):
    if isinstance(v, str):
        if not v:
            return v
        s = v.replace("/", os.sep)
        if os.path.normcase(s) == os.path.normcase(old) or os.path.normcase(s).startswith(os.path.normcase(old) + os.sep):
            return new + s[len(old):]
        return v
    if isinstance(v, list):
        return [_rebase_value(x, old, new) for x in v]
    if isinstance(v, dict):
        return {k: _rebase_value(x, old, new) for k, x in v.items()}
    return v


def rewrite_paths(root: Path, old: Path, new: Path) -> int:
    """Во всех json библиотеки заменить «старая папка\\…» на «новая папка\\…». Возвращает число изменённых файлов."""
    old_s, new_s = str(Path(old)), str(Path(new))
    files = list((root / "projects").glob("*/project.json")) + list((root / "projects").glob("*/live.json"))
    files += list((root / STORAGE_DIR).rglob("_info.json")) if (root / STORAGE_DIR).is_dir() else []
    files += [root / "storage.json"]
    changed = 0
    for f in files:
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        new_data = _rebase_value(data, old_s, new_s)
        if new_data != data:
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(new_data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, f)
            changed += 1
    return changed


def relink_desktop(projects) -> int:
    """Папки проектов на рабочем столе: перенаправить ссылки на новое хранилище."""
    from . import desktop_link
    fixed = 0
    for p in projects:
        raw = p.data.get(desktop_link.KEY)
        if not raw or not Path(raw).is_dir():
            continue
        folder = Path(raw)
        for title, target in desktop_link._targets(p):
            link = folder / title
            if desktop_link._is_link(link):
                if desktop_link._link_target(link) == desktop_link._norm(target):
                    continue
                os.rmdir(link)  # только ссылка, файлы не трогаем
                desktop_link._make_link(link, target)
                fixed += 1
    return fixed
