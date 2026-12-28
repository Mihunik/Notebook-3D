"""Блокнот 3D — аддон для Блендера.

Что делает:
  * считает время работы над файлом (минуты, когда ты что-то делаешь в сцене);
  * следит за рендером: идёт ли, какой кадр, когда закончился;
  * собирает статистику сцены при сохранении (полигоны, объекты, потерянные текстуры, версии);
  * складывает рендеры в Хранилище Блокнота, а не куда попало:
      пока этап проекта раньше «Рендера» (моделинг, текстуры, свет…) — это пробные рендеры, «глянуть»:
        всё → storage/Пробные рендеры/<проект>/<этап>/
      с этапа «Рендер» (или галочка «Финальный рендер» в панели):
        кадр F12 и видео → storage/Готовые рендеры/<проект>/
        кадры анимации   → storage/Временные кадры/<проект>/<сцена_дата>/ (потом собираешь видео и удаляешь);
    (если в программе включена своя папка для рендеров, всё идёт в <папка>/<проект>/Renders|Prerenders|Frames);
  * панель «Блокнот» в 3D-виде (клавиша N): привязать файл к проекту или создать новый проект.

Данные пишутся в <библиотека>/projects/<проект>/live.json, приложение их читает.
"""

bl_info = {
    "name": "Блокнот 3D",
    "author": "Блокнот 3D",
    "version": (1, 8, 0),
    "blender": (4, 2, 0),
    "location": "3D-вид → N-панель → Блокнот",
    "description": "Связь с приложением Блокнот 3D: время работы, рендер, статистика, кадры",
    "category": "System",
}

import json
import os
import re
import time
import uuid
from datetime import date, datetime
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty

CONFIG_FILE = Path(os.environ.get("BN_CONFIG_DIR") or Path.home() / ".blender_notebook") / "config.json"
TICK = 60            # раз в минуту засчитываем время
IDLE_LIMIT = 300     # если 5 минут ничего не происходит, время не идёт
DEFAULT_STAGES = ["Идея", "Моделинг", "Текстуры", "Свет", "Анимация", "Рендер", "Композ"]

_state = {
    "project": None,         # Path папки проекта
    "last_activity": time.time(),
    "rendering": False,
    "orig_filepath": None,
    "render_started": 0.0,
}


# ------------------------------------------------------------------ файлы

def _read_json(path, default=None):
    for _ in range(3):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except (json.JSONDecodeError, OSError):
            time.sleep(0.03)
    return default


def _write_json(path, data):
    path = Path(path)
    hidden = False
    if os.name == "nt":  # если программа спрятала файл, после замены прячем обратно
        import ctypes
        a = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        hidden = a not in (-1, 0xFFFFFFFF) and bool(a & 2) or (
            path.name in ("project.json", "live.json") and bool((_read_json(CONFIG_FILE, {}) or {}).get("hide_service")))
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for _ in range(10):
        try:
            os.replace(tmp, path)
            break
        except PermissionError:
            time.sleep(0.03)
    else:
        os.replace(tmp, path)
    if hidden:
        k = ctypes.windll.kernel32
        k.SetFileAttributesW(str(path), k.GetFileAttributesW(str(path)) | 2)


def _norm(p):
    return os.path.normcase(os.path.abspath(p)) if p else ""


# Программа «Блокнот 3D» сама кладёт этот файл в автозагрузку Блендера (scripts/startup) под именем
# bloknot3d_autostart.py: так он работает во всех проектах и всех версиях без установки в Preferences.
# Если же его поставили вручную как обычный аддон (имя модуля blender_notebook), работает он.
IS_ADDON = __name__ == "blender_notebook"
_registered = False


class _Settings:
    """Настройки, когда файл работает из автозагрузки: берутся из config.json программы."""

    def __init__(self):
        cfg = (_read_json(CONFIG_FILE, {}) or {}).get("addon") or {}
        self.library_override = ""
        self.redirect_renders = bool(cfg.get("redirect_renders", True))
        self.save_stills = bool(cfg.get("save_stills", True))


def _prefs():
    if IS_ADDON:
        addon = bpy.context.preferences.addons.get(__name__)
        return addon.preferences if addon else None
    return _Settings()


def _legacy_addon_active():
    """Старый вручную установленный аддон включён? Тогда копия из автозагрузки молчит, чтобы не было двух."""
    if IS_ADDON or "blender_notebook" not in bpy.context.preferences.addons:
        return False
    for base in bpy.utils.script_paths(subdir="addons"):
        if os.path.isfile(os.path.join(base, "blender_notebook.py")):
            return True
    return False


def library_root() -> Path:
    pr = _prefs()
    if pr and pr.library_override.strip():
        return Path(bpy.path.abspath(pr.library_override.strip()))
    cfg = _read_json(CONFIG_FILE, {}) or {}
    if cfg.get("library"):
        return Path(cfg["library"])
    return Path.home() / "Documents" / "Блокнот 3D"  # keep


def iter_projects():
    root = library_root() / "projects"
    if not root.is_dir():
        return
    for folder in sorted(root.iterdir()):
        data = _read_json(folder / "project.json")
        if isinstance(data, dict):
            yield folder, data


def find_project(blend: str):
    if not blend:
        return None
    target = _norm(blend)
    for folder, data in iter_projects():
        if _norm(data.get("blend_path", "")) == target:
            return folder
    return None


def project_data():
    p = _state["project"]
    return _read_json(p / "project.json", {}) if p else {}


def live_path():
    return _state["project"] / "live.json" if _state["project"] else None


def update_live(fn):
    """Прочитать live.json, изменить функцией fn, записать обратно."""
    path = live_path()
    if not path:
        return
    data = _read_json(path, {}) or {}
    fn(data)
    data["blend_path"] = bpy.data.filepath
    data["updated"] = time.time()
    try:
        _write_json(path, data)
    except OSError as e:
        print("[Блокнот 3D] не смог записать live.json:", e)


def relink():
    _state["project"] = find_project(bpy.data.filepath)


# ------------------------------------------------------------------ статистика

def collect_stats():
    polys = 0
    for ob in bpy.data.objects:
        if ob.type == "MESH" and ob.data is not None:
            polys += len(ob.data.polygons)
    missing = []
    for img in bpy.data.images:
        if img.source not in {"FILE", "SEQUENCE", "TILED"} or img.packed_file or not img.filepath:
            continue
        path = bpy.path.abspath(img.filepath, library=img.library)
        if "<UDIM>" in path or "#" in path:
            continue
        if not os.path.exists(path):
            missing.append(img.name)
    missing_libs = [lib.name for lib in bpy.data.libraries
                    if not os.path.exists(bpy.path.abspath(lib.filepath))]
    blend = bpy.data.filepath
    versions = 1
    size = 0
    if blend and os.path.exists(blend):
        size = os.path.getsize(blend)
        versions += sum(1 for i in range(1, 33) if os.path.exists(f"{blend}{i}"))
    return {
        "polygons": polys,
        "objects": len(bpy.data.objects),
        "materials": len(bpy.data.materials),
        "missing_images": missing,
        "missing_libs": missing_libs,
        "file_size": size,
        "versions": versions,
        "blender_version": bpy.app.version_string,
        "saved": time.time(),
    }


def write_stats():
    stats = collect_stats()
    update_live(lambda d: d.__setitem__("stats", stats))


# ------------------------------------------------------------------ время

def _add_time(secs):
    def fn(d):
        t = d.setdefault("time", {"total": 0, "days": {}})
        t["total"] = int(t.get("total", 0)) + secs
        days = t.setdefault("days", {})
        key = date.today().isoformat()
        days[key] = int(days.get(key, 0)) + secs
    update_live(fn)


# ------------------------------------------------------------------ команды из Блокнота («реф в Блендер»)

INBOX = "_в_блендер"          # <проект>/_в_блендер/*.json — Блокнот кладёт, аддон выполняет и удаляет  # keep
INBOX_TTL = 15 * 60           # старые команды (Блендер был закрыт долго) не выполняем
ALIVE_EVERY = 10              # как часто отмечаться в live.json, что Блендер с этим проектом открыт
REF_COLLECTION = "Референсы"


def _view_rotation():
    """Поворот текущего 3D-вида, чтобы картинка встала лицом к тебе."""
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    return area.spaces.active.region_3d.view_rotation.to_euler()
    except Exception:
        pass
    from math import radians
    from mathutils import Euler
    return Euler((radians(90), 0, 0))  # вид спереди


def add_reference(path: str):
    """Картинка-референс в сцене: пустышка-изображение у 3D-курсора, лицом к виду, в коллекции «Референсы»."""
    scene = bpy.context.scene
    img = bpy.data.images.load(path, check_existing=True)
    ob = bpy.data.objects.new(Path(path).stem[:60] or "Реф", None)
    ob.empty_display_type = "IMAGE"
    ob.data = img
    ob.empty_display_size = 2.0  # по длинной стороне, пропорции картинки сохраняются
    ob.empty_image_offset = (-0.5, -0.5)
    ob.location = scene.cursor.location.copy()
    ob.rotation_euler = _view_rotation()
    ob.use_empty_image_alpha = False
    coll = bpy.data.collections.get(REF_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(REF_COLLECTION)
    if coll not in scene.collection.children_recursive:
        scene.collection.children.link(coll)
    coll.objects.link(ob)
    try:
        for o in bpy.context.view_layer.objects.selected:
            o.select_set(False)
        bpy.context.view_layer.objects.active = ob
        ob.select_set(True)
    except Exception:
        pass
    try:
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                area.tag_redraw()
    except Exception:
        pass
    return ob


def process_inbox():
    """Выполнить команды из Блокнота. Возвращает, сколько сделали."""
    if _state["project"] is None:
        return 0
    inbox = _state["project"] / INBOX
    if not inbox.is_dir():
        return 0
    done = 0
    for f in sorted(inbox.glob("*.json")):
        cmd = _read_json(f, {}) or {}
        try:
            f.unlink()
        except OSError:
            continue
        if time.time() - float(cmd.get("ts", 0) or 0) > INBOX_TTL:
            continue
        try:
            if cmd.get("cmd") == "add_ref" and os.path.isfile(cmd.get("path", "")):
                ob = add_reference(cmd["path"])
                done += 1
                print("[Блокнот 3D] реф добавлен:", ob.name)
        except Exception as e:
            print("[Блокнот 3D] не смог добавить реф:", e)
    return done


def inbox_tick():
    try:
        if _state["project"] is None and bpy.data.filepath:
            relink()
        if _state["project"] is not None:
            process_inbox()
            if time.time() - _state.get("alive_at", 0) > ALIVE_EVERY:
                _state["alive_at"] = time.time()
                update_live(lambda d: d.__setitem__("alive", time.time()))
    except Exception as e:  # таймер не должен падать
        print("[Блокнот 3D] inbox:", e)
    return 1.0


def tick():
    try:
        if _state["project"] is None and bpy.data.filepath:
            relink()
        if _state["project"] is not None:
            busy = _state["rendering"] or time.time() - _state["last_activity"] < IDLE_LIMIT
            if busy:
                _add_time(TICK)
            if _state["rendering"]:
                update_live(lambda d: d.setdefault("render", {}).__setitem__("updated", time.time()))
    except Exception as e:  # таймер не должен падать
        print("[Блокнот 3D] tick:", e)
    return TICK


# ------------------------------------------------------------------ обработчики

@persistent
def on_load(_a=None, _b=None):
    relink()
    _state["last_activity"] = time.time()
    if _state["project"]:
        write_stats()


@persistent
def on_save(_a=None, _b=None):
    relink()
    _state["last_activity"] = time.time()
    if _state["project"]:
        write_stats()


@persistent
def on_depsgraph(_scene=None, _dg=None):
    _state["last_activity"] = time.time()


FINAL_DIR = "Готовые рендеры"  # keep
FRAMES_DIR = "Временные кадры"  # keep
TEST_DIR = "Пробные рендеры"  # keep
IN_PROJECT = {FINAL_DIR: "Renders", TEST_DIR: "Prerenders", FRAMES_DIR: "Frames"}


def outside_dir():
    """Папка из настройки «Сохранять рендеры в своей папке, а не в программе». Пусто, если выключено или папки нет."""
    cfg = _read_json(CONFIG_FILE, {}) or {}
    out = cfg.get("renders_folder") if cfg.get("renders_outside") else ""
    return out if out and os.path.isdir(out) else ""


def _storage(kind):
    """<библиотека>/storage/<Готовые рендеры|Временные кадры|Пробные рендеры>/<папка проекта>"""
    out = outside_dir()
    if out:
        d = Path(out) / _state["project"].name / IN_PROJECT[kind]
        try:
            d.mkdir(parents=True, exist_ok=True)
            return d
        except OSError as e:
            print("[Блокнот 3D] своя папка для рендеров недоступна, сохраняю в программу:", e)
    data = project_data()
    if data.get("layout") in ("project", "blend"):  # всё внутри папки проекта или рядом с .blend (папку выбирает программа)
        base = data.get("files_dir") if data["layout"] == "blend" else ""
        d = (Path(base) if base and os.path.isdir(base) else _state["project"]) / IN_PROJECT[kind]
    else:
        d = library_root() / "storage" / kind / _state["project"].name
    d.mkdir(parents=True, exist_ok=True)
    return d


def final_from(stages) -> int:
    """С какого этапа рендеры считаются финальными: этап со словом «рендер», иначе предпоследний."""
    for i, s in enumerate(stages):
        if "рендер" in s.lower() or "render" in s.lower():  # keep
            return i
    return max(0, len(stages) - 2)


def render_target(scene=None):
    """("test", этап) — пробный рендер, ("final", "") — финальный."""
    data = project_data()
    scene = scene or bpy.context.scene
    if scene is not None and getattr(scene, "bn_final_render", False):
        return "final", ""
    if data.get("status") == "done":
        return "final", ""
    stages = data.get("stages") or DEFAULT_STAGES
    stage = max(0, min(int(data.get("stage", 0) or 0), len(stages) - 1))
    if stage >= final_from(stages):
        return "final", ""
    return "test", stages[stage]


def _render_dir():
    """Куда сохранять кадр F12 и видео в этом рендере."""
    return _state.get("still_dir") or _storage(FINAL_DIR)


def _safe(s):
    return re.sub(r'[<>:"/\\|?*\s]+', "_", s).strip("_") or "render"


def _run_files():
    run = _state.get("run_dir")
    if not run or not run.is_dir():
        return []
    return [p for p in run.iterdir() if p.is_file() and not p.name.startswith("_")]


def _write_info(**extra):
    run = _state.get("run_dir")
    if not run or not run.is_dir():
        return
    path = run / "_info.json"
    info = _read_json(path, {}) or {}
    info.update(extra)
    try:
        _write_json(path, info)
    except OSError:
        pass


@persistent
def on_render_init(scene, _b=None):
    _state["rendering"] = True
    _state["render_started"] = time.time()
    _state["frames_done"] = 0
    _state["run_dir"] = None
    _state["still_dir"] = None
    if _state["project"] is None:
        return
    kind, stage_name = render_target(scene)
    if kind == "test":  # пробный: всё в «Пробные рендеры/<этап>»
        _state["still_dir"] = _storage(TEST_DIR) / _safe(stage_name)
        _state["still_dir"].mkdir(parents=True, exist_ok=True)
    pr = _prefs()
    if pr is None or pr.redirect_renders:
        _state["orig_filepath"] = scene.render.filepath
        if scene.render.is_movie_format:
            # сразу видео: это уже готовый результат
            scene.render.filepath = str(_render_dir() / f"{_safe(scene.name)}_")
        else:
            # кадры анимации: каждый рендер в свою папку, потом собираются в видео и удаляются
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            base = _state["still_dir"] if kind == "test" else _storage(FRAMES_DIR)
            run = base / f"{_safe(scene.name)}_{stamp}"
            run.mkdir(parents=True, exist_ok=True)
            _state["run_dir"] = run
            scene.render.filepath = str(run / f"{_safe(scene.name)}_")
            fps = scene.render.fps / (scene.render.fps_base or 1)
            _write_info(scene=scene.name, blend=bpy.data.filepath, fps=round(fps, 3), kind=kind, stage=stage_name,
                        frame_start=scene.frame_start, frame_end=scene.frame_end, started=time.time(),
                        resolution=[scene.render.resolution_x * scene.render.resolution_percentage // 100,
                                    scene.render.resolution_y * scene.render.resolution_percentage // 100])
    start, end = scene.frame_start, scene.frame_end
    update_live(lambda d: d.__setitem__("render", {
        "active": True, "frame": scene.frame_current, "frame_start": start, "frame_end": end,
        "frames_done": 0, "started": time.time(), "updated": time.time(), "cancelled": False,
    }))


@persistent
def on_render_post(scene, _b=None):
    _state["frames_done"] = _state.get("frames_done", 0) + 1
    if _state["project"] is None:
        return

    def fn(d):
        r = d.setdefault("render", {})
        r["frames_done"] = int(r.get("frames_done", 0)) + 1
        r["frame"] = scene.frame_current
        r["updated"] = time.time()
    update_live(fn)


def _restore_path(scene):
    if _state["orig_filepath"] is not None:
        try:
            scene.render.filepath = _state["orig_filepath"]
        except Exception:
            pass
        _state["orig_filepath"] = None


def _finish(scene, cancelled):
    _state["rendering"] = False
    _restore_path(scene)
    if _state["project"] is None:
        return
    files = _run_files()
    if _state.get("run_dir") is not None:
        if files:
            _write_info(finished=time.time(), frames=len(files), cancelled=cancelled)
        else:  # одиночный кадр (F12) ничего не пишет: пустую папку убираем
            for p in list(_state["run_dir"].iterdir()):
                try:
                    p.unlink()
                except OSError:
                    pass
            try:
                _state["run_dir"].rmdir()
            except OSError:
                pass
    _state["animation"] = bool(files) or _state.get("frames_done", 0) > 1

    def fn(d):
        r = d.setdefault("render", {})
        r.update({"active": False, "finished": time.time(), "updated": time.time(), "cancelled": cancelled})
    update_live(fn)


@persistent
def on_render_complete(scene, _b=None):
    _finish(scene, False)
    pr = _prefs()
    if _state["project"] is not None and (pr is None or pr.save_stills):
        started = _state["render_started"]
        scene_name = scene.name
        # Одиночный кадр (F12) Блендер сам не сохраняет: сохраним после рендера, в главном потоке
        bpy.app.timers.register(lambda: _save_still(scene_name, started), first_interval=0.5)


@persistent
def on_render_cancel(scene, _b=None):
    _finish(scene, True)


def _save_still(scene_name, started):
    try:
        if _state["project"] is None:
            return None
        if _state.get("animation"):
            return None  # анимация уже записала кадры во «Временные кадры»
        rdir = _render_dir()
        new = [p for p in rdir.iterdir() if p.is_file() and p.stat().st_mtime >= started - 1]
        if new:
            return None  # видео уже записалось в «Готовые рендеры»
        img = bpy.data.images.get("Render Result")
        scene = bpy.data.scenes.get(scene_name)
        if img is None or scene is None:
            return None
        ext = scene.render.file_extension or ".png"
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = rdir / f"{_safe(scene_name)}_кадр{scene.frame_current:04d}_{stamp}{ext}"
        img.save_render(filepath=str(path), scene=scene)
    except Exception as e:
        print("[Блокнот 3D] не смог сохранить кадр:", e)
    return None


# ------------------------------------------------------------------ операторы

_enum_cache = []  # Блендер требует, чтобы строки списка жили в Python


def _project_items(_self, _context):
    items = [(str(f), d.get("name", f.name), d.get("blend_path", "") or "без файла")
             for f, d in iter_projects()]
    _enum_cache[:] = items or [("", "Проектов нет", "")]
    return _enum_cache


class BN_OT_link(bpy.types.Operator):
    bl_idname = "blender_notebook.link"
    bl_label = "Привязать к проекту"
    bl_description = "Связать этот .blend с проектом из Блокнота"
    bl_property = "project"

    project: EnumProperty(name="Проект", items=_project_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not bpy.data.filepath:
            self.report({"WARNING"}, "Сначала сохрани файл")
            return {"CANCELLED"}
        folder = Path(self.project)
        data = _read_json(folder / "project.json")
        if not isinstance(data, dict):
            return {"CANCELLED"}
        data["blend_path"] = bpy.data.filepath
        data.setdefault("activity", []).insert(0, {"ts": datetime.now().isoformat(timespec="seconds"),
                                                   "text": "Привязан файл .blend из Блендера", "kind": "save"})
        data["updated"] = datetime.now().isoformat(timespec="seconds")
        _write_json(folder / "project.json", data)
        relink()
        write_stats()
        self.report({"INFO"}, f"Привязано к «{data.get('name')}»")
        return {"FINISHED"}


class BN_OT_create(bpy.types.Operator):
    bl_idname = "blender_notebook.create"
    bl_label = "Создать проект"
    bl_description = "Создать в Блокноте новый проект для этого файла"

    name: StringProperty(name="Название")

    def invoke(self, context, event):
        self.name = Path(bpy.data.filepath).stem if bpy.data.filepath else ""
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        if not bpy.data.filepath:
            self.report({"WARNING"}, "Сначала сохрани файл")
            return {"CANCELLED"}
        name = self.name.strip() or Path(bpy.data.filepath).stem
        root = library_root() / "projects"
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".")[:60] or "Проект"
        folder = root / safe
        n = 2
        while folder.exists():
            folder = root / f"{safe} ({n})"
            n += 1
        layout = (_read_json(CONFIG_FILE, {}) or {}).get("layout", "storage")
        subs = {"project": ("photos", "Ref", "Texture", "Prerenders", "Renders"), "blend": ("photos",)}
        for sub in subs.get(layout, ("photos", "refs")):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        now = datetime.now().isoformat(timespec="seconds")
        _write_json(folder / "project.json", {
            "format": 1, "id": uuid.uuid4().hex[:12], "name": name, "status": "active", "stage": 0,
            "stages": list(DEFAULT_STAGES), "tags": [], "deadline": "", "blend_path": bpy.data.filepath,
            "cover": "", "idea": {"logline": "", "description": "", "moods": [], "goal": "", "refs": []},
            "notes": [], "tasks": [], "layout": layout,
            "activity": [{"ts": now, "text": "Проект создан из Блендера", "kind": "info"}],
            "created": now, "updated": now,
        })
        relink()
        write_stats()
        self.report({"INFO"}, f"Проект «{name}» создан")
        return {"FINISHED"}


class BN_OT_refresh(bpy.types.Operator):
    bl_idname = "blender_notebook.refresh"
    bl_label = "Обновить статистику"

    def execute(self, context):
        relink()
        if _state["project"]:
            write_stats()
        return {"FINISHED"}


class BN_OT_open_folder(bpy.types.Operator):
    bl_idname = "blender_notebook.open_folder"
    bl_label = "Папка проекта"

    def execute(self, context):
        if _state["project"]:
            bpy.ops.wm.path_open(filepath=str(_state["project"]))
        return {"FINISHED"}


# ------------------------------------------------------------------ панель

def _fmt(secs):
    secs = int(secs)
    h, m = secs // 3600, (secs % 3600) // 60
    return f"{h} ч {m:02d} м" if h else f"{m} м"


class BN_PT_panel(bpy.types.Panel):
    bl_label = "Блокнот 3D"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Блокнот"

    def draw(self, context):
        lay = self.layout
        if not bpy.data.filepath:
            lay.label(text="Сохрани файл, чтобы", icon="INFO")
            lay.label(text="связать его с проектом")
            return
        if _state["project"] is None:
            lay.label(text="Файл не привязан к проекту", icon="UNLINKED")
            lay.operator("blender_notebook.link", icon="LINKED")
            lay.operator("blender_notebook.create", icon="ADD")
            return
        data = project_data()
        live = _read_json(_state["project"] / "live.json", {}) or {}
        box = lay.box()
        box.label(text=data.get("name", "Проект"), icon="BOOKMARKS")
        stages = data.get("stages") or DEFAULT_STAGES
        stage = max(0, min(int(data.get("stage", 0)), len(stages) - 1))
        box.label(text=f"Этап {stage + 1} из {len(stages)}: {stages[stage]}")
        t = live.get("time") or {}
        today = (t.get("days") or {}).get(date.today().isoformat(), 0)
        col = box.column(align=True)
        col.label(text=f"Всего: {_fmt(t.get('total', 0))}", icon="TIME")
        col.label(text=f"Сегодня: {_fmt(today)}")
        st = live.get("stats") or {}
        if st.get("missing_images"):
            box.label(text=f"Нет текстур: {len(st['missing_images'])}", icon="ERROR")
        idea = (data.get("idea") or {}).get("logline")
        if idea:
            box.label(text=idea[:60], icon="LIGHT")
        # куда пойдёт рендер
        rbox = lay.box()
        kind, stage_name = render_target(context.scene)
        if kind == "test":
            rbox.label(text="Рендер пойдёт в «Пробные»", icon="IMAGE_DATA")
            rbox.label(text=f"   папка «{stage_name}», просто глянуть")
        else:
            rbox.label(text="Рендер пойдёт в финальные", icon="RENDER_RESULT")
            rbox.label(text="   кадр и видео → «Готовые рендеры»")
            rbox.label(text="   анимация → «Временные кадры»")
        out = outside_dir()
        if out:
            rbox.label(text=f"   в твою папку: {out}")
        rbox.prop(context.scene, "bn_final_render")
        row = lay.row(align=True)
        row.operator("blender_notebook.refresh", icon="FILE_REFRESH")
        row.operator("blender_notebook.open_folder", icon="FILE_FOLDER", text="")
        pr = _prefs()
        if IS_ADDON and pr:
            lay.prop(pr, "redirect_renders")


class BN_Prefs(bpy.types.AddonPreferences):
    bl_idname = __name__

    library_override: StringProperty(
        name="Папка библиотеки", subtype="DIR_PATH",
        description="Оставь пустым: путь возьмётся из приложения Блокнот 3D")
    redirect_renders: BoolProperty(
        name="Рендер в Хранилище Блокнота", default=True,
        description="Кадры анимации пишутся во «Временные кадры» проекта, видео — в «Готовые рендеры»")
    save_stills: BoolProperty(
        name="Сохранять одиночные кадры (F12)", default=True,
        description="После рендера одного кадра сохранять его в «Готовые рендеры» проекта")

    def draw(self, context):
        lay = self.layout
        lay.prop(self, "library_override")
        lay.label(text=f"Сейчас: {library_root()}")
        lay.prop(self, "redirect_renders")
        lay.prop(self, "save_stills")


# ------------------------------------------------------------------ регистрация

CLASSES = (BN_Prefs, BN_OT_link, BN_OT_create, BN_OT_refresh, BN_OT_open_folder, BN_PT_panel)
HANDLERS = (
    (bpy.app.handlers.load_post, on_load),
    (bpy.app.handlers.save_post, on_save),
    (bpy.app.handlers.depsgraph_update_post, on_depsgraph),
    (bpy.app.handlers.render_init, on_render_init),
    (bpy.app.handlers.render_post, on_render_post),
    (bpy.app.handlers.render_complete, on_render_complete),
    (bpy.app.handlers.render_cancel, on_render_cancel),
)


def _classes():
    return CLASSES if IS_ADDON else tuple(c for c in CLASSES if c is not BN_Prefs)


def register():
    global _registered
    if _legacy_addon_active():
        print("[Блокнот 3D] работает вручную установленный аддон, автозагрузка пропущена")
        return
    _registered = True
    for c in _classes():
        bpy.utils.register_class(c)
    bpy.types.Scene.bn_final_render = BoolProperty(
        name="Финальный рендер", default=False,
        description="Сохранять в финальные рендеры, даже если этап проекта ещё ранний "
                    "(без галочки до этапа «Рендер» всё идёт в «Пробные рендеры»)")
    for lst, fn in HANDLERS:
        if fn not in lst:
            lst.append(fn)
    if not bpy.app.timers.is_registered(tick):
        bpy.app.timers.register(tick, first_interval=TICK, persistent=True)
    if not bpy.app.timers.is_registered(inbox_tick):
        bpy.app.timers.register(inbox_tick, first_interval=2.0, persistent=True)
    bpy.app.timers.register(lambda: (relink(), None)[1], first_interval=1.0)


def unregister():
    global _registered
    if not _registered:
        return
    _registered = False
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    if bpy.app.timers.is_registered(inbox_tick):
        bpy.app.timers.unregister(inbox_tick)
    for lst, fn in HANDLERS:
        if fn in lst:
            lst.remove(fn)
    for c in reversed(_classes()):
        bpy.utils.unregister_class(c)
    if hasattr(bpy.types.Scene, "bn_final_render"):
        del bpy.types.Scene.bn_final_render
