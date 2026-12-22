"""Хранилище Блокнота 3D.

Библиотека = папка на диске:
    <библиотека>/projects/<проект>/project.json   — то, что пишешь ты (приложение)
    <библиотека>/projects/<проект>/live.json      — то, что пишет аддон Блендера
    <библиотека>/projects/<проект>/photos|refs/
    <библиотека>/storage/Готовые рендеры/<проект>/   — картинки и видео, которые уже готовы
    <библиотека>/storage/Временные кадры/<проект>/<прогон>/ — кадры анимации до сборки в видео
    <библиотека>/storage/<твоя папка>/                — свои папки в хранилище
    <библиотека>/storage.json                         — привязанные папки с компа
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

DEFAULT_STAGES = ["Идея", "Моделинг", "Текстуры", "Свет", "Анимация", "Рендер", "Композ"]
STATUSES = ["active", "done", "idea"]
STATUS_TITLES = {"active": "В работе", "done": "Завершённые", "idea": "Идеи"}
QT_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff"}
RENDER_EXT = QT_IMAGE_EXT | {".exr", ".hdr", ".tga", ".dpx", ".jp2", ".cin", ".mp4", ".mkv", ".mov", ".avi"}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm"}
RENDER_STALE_SECONDS = 6 * 3600  # рендер без обновлений дольше этого считаем прерванным
TRASH_NAME = "_корзина"  # keep
STORAGE_DIR = "storage"
FINAL_DIR = "Готовые рендеры"    # готовые картинки и видео  # keep
FRAMES_DIR = "Временные кадры"   # кадры анимации до сборки в видео  # keep
TEST_DIR = "Пробные рендеры"     # рендеры «просто глянуть» на ранних этапах (текстуры, свет…), по папкам этапов  # keep


# Второй вариант раскладки: всё внутри папки проекта (layout = "project")
IN_PROJECT = {"final": "Renders", "test": "Prerenders", "frames": "Frames", "refs": "Ref", "texture": "Texture"}


def final_stage_from(stages) -> int:
    """С какого этапа рендеры считаются финальными (так же считает аддон): этап со словом «рендер», иначе предпоследний."""
    for i, s in enumerate(stages):
        if "рендер" in s.lower() or "render" in s.lower():  # keep
            return i
    return max(0, len(stages) - 2)


def config_dir() -> Path:
    env = os.environ.get("BN_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".blender_notebook"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def read_json(path, default=None):
    for _ in range(4):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except (json.JSONDecodeError, OSError):
            time.sleep(0.05)  # файл могут как раз перезаписывать
    return default


HIDE_SERVICE = False  # из настроек: прятать служебные файлы проектов в проводнике
SERVICE_FILES = ("project.json", "live.json")


def is_hidden(path) -> bool:
    if os.name != "nt":
        return False
    import ctypes
    a = ctypes.windll.kernel32.GetFileAttributesW(str(path))
    return a not in (-1, 0xFFFFFFFF) and bool(a & 2)


def set_hidden(path, on: bool) -> None:
    if os.name != "nt":
        return
    import ctypes
    k = ctypes.windll.kernel32
    a = k.GetFileAttributesW(str(path))
    if a in (-1, 0xFFFFFFFF):
        return
    new = (a | 2) if on else (a & ~2)
    if new != a:
        k.SetFileAttributesW(str(path), new)


def write_json(path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    hide = path.name in SERVICE_FILES and (HIDE_SERVICE or is_hidden(path))  # замена файла снимает «скрытый»
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for _ in range(10):
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            time.sleep(0.05)
    else:
        os.replace(tmp, path)
    if hide:
        set_hidden(path, True)


def safe_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".")
    return name[:60] or "Проект"


def unique_path(folder: Path, name: str) -> Path:
    target = folder / name
    if not target.exists():
        return target
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 2
    while (folder / f"{stem} ({i}){suffix}").exists():
        i += 1
    return folder / f"{stem} ({i}){suffix}"


def norm_path(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)) if p else ""


# ----------------------------------------------------------------- конфиг

class Config:
    def __init__(self, default_library: Path):
        self.path = config_dir() / "config.json"
        self.data = read_json(self.path, {}) or {}
        self.data.setdefault("library", str(default_library))
        self.data.setdefault("blender_exe", "")

    @property
    def library(self) -> Path:
        return Path(self.data["library"])

    @library.setter
    def library(self, value):
        self.data["library"] = str(value)

    @property
    def blender_exe(self) -> str:
        return self.data.get("blender_exe", "")

    @blender_exe.setter
    def blender_exe(self, value):
        self.data["blender_exe"] = str(value or "")

    def save(self):
        write_json(self.path, self.data)


# ----------------------------------------------------------------- проект

def new_project_data(name: str, status: str = "active") -> dict:
    return {
        "format": 1,
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "status": status,
        "stage": 0,
        "stages": list(DEFAULT_STAGES),
        "tags": [],
        "deadline": "",
        "blend_path": "",
        "cover": "",
        "idea": {"logline": "", "description": "", "moods": [], "goal": "", "refs": []},
        "notes": [],
        "tasks": [],
        "activity": [],
        "created": now_iso(),
        "updated": now_iso(),
    }


class Project:
    FILE = "project.json"
    LIVE = "live.json"

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.data: dict = {}
        self._mtime = 0.0
        self._live: dict = {}
        self._live_mtime = -1.0
        self.reload()

    # --- чтение / запись
    def reload(self):
        raw = read_json(self.folder / self.FILE)
        if not isinstance(raw, dict):
            raise ValueError(f"нет project.json в {self.folder}")
        data = new_project_data(raw.get("name") or self.folder.name, raw.get("status", "active"))
        idea = {**data["idea"], **(raw.get("idea") or {})}
        data.update(raw)
        data["idea"] = idea
        if not data.get("stages"):
            data["stages"] = list(DEFAULT_STAGES)
        if data.get("status") not in STATUSES:
            data["status"] = "active"
        self.data = data
        self._mtime = self._file_mtime()

    def _file_mtime(self) -> float:
        try:
            return (self.folder / self.FILE).stat().st_mtime
        except OSError:
            return 0.0

    def changed_on_disk(self) -> bool:
        return self._file_mtime() != self._mtime

    def save(self):
        self.data["updated"] = now_iso()
        write_json(self.folder / self.FILE, self.data)
        self._mtime = self._file_mtime()

    # --- поля
    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def name(self) -> str:
        return self.data.get("name") or self.folder.name

    @property
    def status(self) -> str:
        return self.data.get("status", "active")

    @property
    def stages(self) -> list[str]:
        return self.data["stages"]

    @property
    def stage(self) -> int:
        return max(0, min(int(self.data.get("stage", 0)), len(self.stages) - 1))

    @property
    def stage_name(self) -> str:
        return self.stages[self.stage]

    @property
    def blend_path(self) -> str:
        return self.data.get("blend_path", "")

    def blend_exists(self) -> bool:
        return bool(self.blend_path) and os.path.isfile(self.blend_path)

    def log(self, text: str, kind: str = "info"):
        self.data.setdefault("activity", []).insert(0, {"ts": now_iso(), "text": text, "kind": kind})
        del self.data["activity"][60:]

    def progress(self) -> float:
        if self.status == "done":
            return 1.0
        n = len(self.stages)
        tasks = self.data.get("tasks") or []
        part = (sum(1 for t in tasks if t.get("done")) / len(tasks)) if tasks else 0.0
        return min(1.0, (self.stage + part) / n)

    # --- папки
    def sub(self, name: str) -> Path:
        d = self.folder / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def library_root(self) -> Path:
        return self.folder.parent.parent

    @property
    def layout(self) -> str:
        """"storage" — рендеры в общем хранилище, "project" — внутри папки проекта (Ref, Texture, Prerenders, Renders)."""
        return "project" if self.data.get("layout") == "project" else "storage"

    @property
    def in_project(self) -> bool:
        return self.layout == "project"

    def make_layout_dirs(self):
        if self.in_project:
            for key in ("refs", "texture", "test", "final"):
                self.sub(IN_PROJECT[key])

    def set_layout(self, mode: str):
        """Сменить раскладку и перенести файлы. При ошибке всё возвращается на место, OSError летит наверх."""
        if mode == self.layout:
            return
        if self.render_state().get("active"):
            raise OSError("Сейчас идёт рендер. Дождись конца и попробуй ещё раз.")
        names = ("final_path", "test_path", "frames_path", "refs_path")
        cover = self.data.get("cover")
        cover = self.folder / cover if cover else None
        was, old = self.layout, [getattr(self, n) for n in names]
        self.data["layout"] = mode
        pairs = list(zip(old, [getattr(self, n) for n in names]))
        moved = []
        try:
            for a, b in pairs:
                if not a.is_dir():
                    continue
                b.mkdir(parents=True, exist_ok=True)
                for child in list(a.iterdir()):
                    dst = unique_path(b, child.name)
                    shutil.move(str(child), str(dst))
                    moved.append((child, dst))
        except OSError:
            for src, dst in reversed(moved):
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
            self.data["layout"] = was
            raise
        for a, b in pairs:
            try:
                a.rmdir()  # только пустую
            except OSError:
                pass
            if cover is not None and a in cover.parents:
                new = b / cover.relative_to(a)
                self.data["cover"] = str(new.relative_to(self.folder) if self.folder in new.parents else new)
        self.make_layout_dirs()

    @property
    def refs_path(self) -> Path:
        return self.folder / (IN_PROJECT["refs"] if self.in_project else "refs")

    @property
    def final_path(self) -> Path:
        """Готовые рендеры проекта: <библиотека>/storage/Готовые рендеры/<проект>."""
        if self.in_project:
            return self.folder / IN_PROJECT["final"]
        return self.library_root / STORAGE_DIR / FINAL_DIR / self.folder.name

    @property
    def frames_path(self) -> Path:
        """Временные кадры анимации: <библиотека>/storage/Временные кадры/<проект>."""
        if self.in_project:
            return self.folder / IN_PROJECT["frames"]
        return self.library_root / STORAGE_DIR / FRAMES_DIR / self.folder.name

    @property
    def test_path(self) -> Path:
        """Пробные рендеры: <библиотека>/storage/Пробные рендеры/<проект>/<этап>/."""
        if self.in_project:
            return self.folder / IN_PROJECT["test"]
        return self.library_root / STORAGE_DIR / TEST_DIR / self.folder.name

    @property
    def test_dir(self) -> Path:
        self.test_path.mkdir(parents=True, exist_ok=True)
        return self.test_path

    def test_files(self) -> list[Path]:
        """Пробные рендеры, свежие первыми."""
        files = self._files(self.test_path, RENDER_EXT, recursive=True)
        return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)

    def renders_are_test(self) -> bool:
        """Сейчас рендеры пойдут в пробные (ранний этап)."""
        return self.status != "done" and self.stage < final_stage_from(self.stages)

    def promote_render(self, path: Path) -> Path:
        """Пробный рендер → в «Готовые рендеры»."""
        dst = unique_path(self.renders_dir, Path(path).name)
        shutil.move(str(path), str(dst))
        return dst

    @property
    def renders_dir(self) -> Path:
        self.final_path.mkdir(parents=True, exist_ok=True)
        return self.final_path

    @property
    def frames_dir(self) -> Path:
        self.frames_path.mkdir(parents=True, exist_ok=True)
        return self.frames_path

    @property
    def photos_dir(self) -> Path:
        return self.sub("photos")

    @property
    def cover_dir(self) -> Path:
        return self.sub("cover")

    def set_cover(self, path: Path | None):
        """Поставить обложку (None — снова автоматически: свежий рендер или фото).
        Вернёт прошлый файл обложки, если он лежал в папке cover и больше не нужен."""
        old = None
        cur = self.data.get("cover")
        if cur and (self.folder / cur).is_file():
            old = self.folder / cur
        if path is None:
            self.data["cover"] = ""
        else:
            try:
                self.data["cover"] = str(Path(path).relative_to(self.folder))
            except ValueError:  # рендер из хранилища: храним полный путь
                self.data["cover"] = str(path)
        if old is not None and old.parent == self.folder / "cover" and (path is None or Path(path) != old):
            return old
        return None

    @property
    def refs_dir(self) -> Path:
        return self.sub(self.refs_path.name)

    @staticmethod
    def _files(folder: Path, exts, recursive=False) -> list[Path]:
        if not folder.is_dir():
            return []
        it = folder.rglob("*") if recursive else folder.iterdir()
        return [p for p in it if p.is_file() and p.suffix.lower() in exts and TRASH_NAME not in p.parts]

    def render_files(self) -> list[Path]:
        """Готовые рендеры (плюс старая папка renders внутри проекта, если там что-то лежит)."""
        files = self._files(self.final_path, RENDER_EXT, recursive=True)
        if not self.in_project:
            files += self._files(self.folder / "renders", RENDER_EXT, recursive=True)
        return sorted(files, key=lambda p: str(p).lower())

    def frame_files(self) -> list[Path]:
        return sorted(self._files(self.frames_path, RENDER_EXT - VIDEO_EXT, recursive=True), key=lambda p: str(p).lower())

    def photos(self) -> list[Path]:
        return sorted(self._files(self.folder / "photos", QT_IMAGE_EXT), key=lambda p: p.stat().st_mtime)

    def refs(self) -> list[Path]:
        return sorted(self._files(self.refs_path, QT_IMAGE_EXT), key=lambda p: p.stat().st_mtime)

    def cover_path(self) -> Path | None:
        cover = self.data.get("cover")
        if cover and (self.folder / cover).is_file():  # относительный путь склеится, абсолютный останется как есть
            return self.folder / cover
        for folder in (self.final_path, self.folder / "renders", self.frames_path, self.test_path):
            renders = self._files(folder, QT_IMAGE_EXT, recursive=True)
            if renders:
                return max(renders, key=lambda p: p.stat().st_mtime)
        photos = self.photos()
        return photos[-1] if photos else None

    def import_files(self, paths, target: Path) -> list[Path]:
        out = []
        for src in paths:
            src = Path(src)
            if not src.is_file():
                continue
            dst = unique_path(target, src.name)
            shutil.copy2(src, dst)
            out.append(dst)
        return out

    def discard_file(self, path: Path):
        """Не удаляем навсегда: убираем в <проект>/_корзина."""
        trash = self.sub(TRASH_NAME)
        shutil.move(str(path), str(unique_path(trash, Path(path).name)))

    # --- живые данные от аддона
    def live(self) -> dict:
        path = self.folder / self.LIVE
        try:
            m = path.stat().st_mtime
        except OSError:
            self._live, self._live_mtime = {}, -1.0
            return self._live
        if m != self._live_mtime:
            data = read_json(path, {})
            if isinstance(data, dict):
                self._live, self._live_mtime = data, m
        return self._live

    def time_total(self) -> int:
        return int((self.live().get("time") or {}).get("total", 0))

    def time_on(self, day: date) -> int:
        return int(((self.live().get("time") or {}).get("days") or {}).get(day.isoformat(), 0))

    def stats(self) -> dict:
        return self.live().get("stats") or {}

    # --- «реф в Блендер»: команды для аддона
    INBOX = "_в_блендер"  # keep

    def blender_open(self) -> bool:
        """Блендер с файлом этого проекта сейчас открыт (аддон отмечается каждые ~10 секунд)."""
        live = self.live()
        alive = float(live.get("alive", 0) or 0)
        return time.time() - alive < 30 and norm_path(live.get("blend_path", "")) == norm_path(self.blend_path)

    def send_to_blender(self, image: Path) -> Path:
        """Попросить аддон добавить картинку в сцену как референс. Вернёт файл команды."""
        inbox = self.folder / self.INBOX
        inbox.mkdir(exist_ok=True)
        f = inbox / f"{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}.json"
        write_json(f, {"cmd": "add_ref", "path": str(Path(image).resolve()), "ts": time.time()})
        return f

    def render_state(self) -> dict:
        r = dict(self.live().get("render") or {})
        if r.get("active") and time.time() - float(r.get("updated", 0)) > RENDER_STALE_SECONDS:
            r["active"] = False
            r["stale"] = True
        return r

    def last_touched(self) -> float:
        times = [self._mtime, float(self.live().get("updated", 0) or 0)]
        if self.blend_exists():
            times.append(os.path.getmtime(self.blend_path))
        return max(times)


# ----------------------------------------------------------------- библиотека

class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.projects_dir = self.root / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, Project] = {}
        self.new_layout = "storage"  # раскладка для новых проектов (из настроек)

    def inside(self, kind: str) -> list[tuple[Project, Path]]:
        """Папки рендеров, которые лежат внутри проектов: [(проект, папка)]."""
        attr = {"final": "final_path", "test": "test_path", "frames": "frames_path"}.get(kind)
        out = []
        for p in self._cache.values() if attr else ():
            d = getattr(p, attr)
            if p.in_project and d.is_dir() and any(d.iterdir()):
                out.append((p, d))
        return sorted(out, key=lambda x: x[0].name.lower())

    def scan(self) -> list[Project]:
        found = {}
        for folder in sorted(self.projects_dir.iterdir()) if self.projects_dir.is_dir() else []:
            if not (folder / Project.FILE).is_file():
                continue
            key = str(folder)
            p = self._cache.get(key)
            try:
                if p is None:
                    p = Project(folder)
                elif p.changed_on_disk():
                    p.reload()
            except (ValueError, OSError):
                continue
            found[key] = p
        self._cache = found
        return sorted(found.values(), key=lambda p: p.last_touched(), reverse=True)

    def create(self, name: str, status: str = "active", tags=None) -> Project:
        folder = unique_path(self.projects_dir, safe_name(name))
        folder.mkdir(parents=True)
        data = new_project_data(name, status)
        data["tags"] = list(tags or [])
        data["layout"] = self.new_layout
        data["activity"] = [{"ts": now_iso(), "text": "Проект создан", "kind": "info"}]
        write_json(folder / Project.FILE, data)
        p = Project(folder)
        p.photos_dir, p.refs_dir  # создать папки
        p.make_layout_dirs()
        self._cache[str(folder)] = p
        return p

    def trash(self, project: Project):
        trash = self.root / TRASH_NAME
        trash.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M")
        dest = unique_path(trash, f"{project.folder.name} {stamp}")
        final, frames, test = project.final_path, project.frames_path, project.test_path
        shutil.move(str(project.folder), str(dest))
        # рендеры проекта из хранилища едут вместе с ним, чтобы не висели без хозяина
        for src, name in ((final, FINAL_DIR), (frames, FRAMES_DIR), (test, TEST_DIR)):
            if src.is_dir():
                try:
                    if any(src.iterdir()):
                        shutil.move(str(src), str(dest / name))
                    else:
                        src.rmdir()
                except OSError:
                    pass
        self._cache.pop(str(project.folder), None)

    def project_by_folder_name(self, name: str) -> Project | None:
        for p in self._cache.values():
            if p.folder.name == name:
                return p
        return None

    # --- хранилище
    @property
    def storage_root(self) -> Path:
        d = self.root / STORAGE_DIR
        for sub in (TEST_DIR, FINAL_DIR, FRAMES_DIR):
            (d / sub).mkdir(parents=True, exist_ok=True)
        return d

    def _links_file(self) -> Path:
        return self.root / "storage.json"

    def links(self) -> list[dict]:
        data = read_json(self._links_file(), {}) or {}
        return [l for l in data.get("links", []) if isinstance(l, dict) and l.get("path")]

    def add_link(self, path: str, name: str = ""):
        links = self.links()
        if any(norm_path(l["path"]) == norm_path(path) for l in links):
            return
        links.append({"name": name or Path(path).name or path, "path": str(path)})
        write_json(self._links_file(), {"links": links})

    def remove_link(self, path: str):
        links = [l for l in self.links() if norm_path(l["path"]) != norm_path(path)]
        write_json(self._links_file(), {"links": links})

    def storage_roots(self) -> list[dict]:
        """Разделы хранилища: два встроенных, твои папки, привязанные папки с компа."""
        root = self.storage_root
        roots = [
            {"key": "test", "title": "Пробные рендеры", "path": root / TEST_DIR, "kind": "test", "icon": "photo"},
            {"key": "final", "title": "Готовые рендеры", "path": root / FINAL_DIR, "kind": "final", "icon": "movie"},
            {"key": "frames", "title": "Временные кадры", "path": root / FRAMES_DIR, "kind": "frames", "icon": "clock"},
        ]
        for d in sorted(root.iterdir(), key=lambda p: p.name.lower()):
            if d.is_dir() and d.name not in (TEST_DIR, FINAL_DIR, FRAMES_DIR) and not d.name.startswith("_"):
                roots.append({"key": f"dir:{d.name}", "title": d.name, "path": d, "kind": "dir", "icon": "folder"})
        for l in self.links():
            roots.append({"key": f"link:{norm_path(l['path'])}", "title": l["name"], "path": Path(l["path"]),
                          "kind": "link", "icon": "link"})
        return roots

    def create_storage_folder(self, name: str) -> Path:
        path = unique_path(self.storage_root, safe_name(name))
        path.mkdir(parents=True)
        return path

    def all_tags(self, projects) -> list[str]:
        tags = []
        for p in projects:
            for t in p.data.get("tags") or []:
                if t not in tags:
                    tags.append(t)
        return tags

    @staticmethod
    def week(projects) -> list[tuple[date, int]]:
        today = date.today()
        days = [today - timedelta(days=i) for i in range(6, -1, -1)]
        return [(d, sum(p.time_on(d) for p in projects)) for d in days]
