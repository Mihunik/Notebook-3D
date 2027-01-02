"""Хранилище: готовые рендеры, временные кадры, свои папки и привязанные папки с компа."""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                               QLineEdit, QMenu, QMessageBox, QProgressDialog, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)
from PySide6.QtCore import QFile

from . import blender
from . import theme as T
from .dialogs import BaseDialog, field
from .imports import has_images, import_mime
from .storage import (FINAL_DIR, FRAMES_DIR, TEST_DIR, QT_IMAGE_EXT, RENDER_EXT, VIDEO_EXT, outside_dir, read_json,
                      safe_name, unique_path)
from .videos import show_frame
from .widgets import (C, ClickFrame, Cover, FlowLayout, btn, clear_layout, fmt_ago, fmt_size, ico, lbl,
                      load_pixmap, open_path, plural, styled)

SEQ_EXT = RENDER_EXT - VIDEO_EXT  # из чего можно собрать видео
HIDDEN = {"_info.json", "desktop.ini", "thumbs.db"}

# ------------------------------------------------------------------ файловые помощники

_stats_cache: dict[str, tuple[float, tuple[int, int, int]]] = {}


def dir_stats(path: Path) -> tuple[int, int, int]:
    """(файлов, байт, кадров) по папке со всеми подпапками. Кэш на пару секунд."""
    key = str(path)
    hit = _stats_cache.get(key)
    if hit and time.time() - hit[0] < 3:
        return hit[1]
    files = size = frames = 0
    stack = [key]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file():
                            files += 1
                            size += e.stat().st_size
                            if os.path.splitext(e.name)[1].lower() in SEQ_EXT:
                                frames += 1
                    except OSError:
                        pass
        except OSError:
            pass
    res = (files, size, frames)
    _stats_cache[key] = (time.time(), res)
    return res


def sequence_files(folder: Path) -> list[Path]:
    try:
        return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SEQ_EXT),
                      key=lambda p: p.name.lower())
    except OSError:
        return []


def first_image(folder: Path, depth=2, ext=QT_IMAGE_EXT) -> Path | None:
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return None
    for p in entries:
        if p.is_file() and p.suffix.lower() in ext:
            return p
    if depth > 0:
        for p in entries:
            if p.is_dir():
                img = first_image(p, depth - 1, ext)
                if img:
                    return img
    return None


def frame_range(files: list[Path]) -> str:
    nums = []
    for f in files:
        m = re.findall(r"\d+", f.stem)
        if m:
            nums.append(int(m[-1]))
    if len(nums) >= 2:
        return f"кадры {min(nums)}–{max(nums)}"
    return ""


def move_to_trash(path: Path) -> bool:
    """В Корзину Windows: если передумал, файлы можно вернуть."""
    ok = QFile.moveToTrash(str(path))
    if isinstance(ok, tuple):
        ok = ok[0]
    _stats_cache.clear()
    return bool(ok)


def copy_into(paths: list[Path], target: Path) -> list[Path]:
    out = []
    for src in paths:
        dst = unique_path(target, src.name)
        if src.is_dir():
            shutil.copytree(src, dst)
        elif src.is_file():
            shutil.copy2(src, dst)
        else:
            continue
        out.append(dst)
    _stats_cache.clear()
    return out


# ------------------------------------------------------------------ плитки

class RootTab(ClickFrame):
    menu_requested = Signal(object)

    def __init__(self, root: dict):
        super().__init__()
        self.root = root
        self.setFixedHeight(52)
        self.setMinimumWidth(170)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 12, 6)
        lay.setSpacing(9)
        self.box = styled(QFrame(), "rb", "")
        self.box.setFixedSize(32, 32)
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.i = ico(root["icon"], 16)
        bl.addWidget(self.i, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.box)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.t = lbl(root["title"], C["bright"], 13)
        self.s = lbl("", C["dim"], 11)
        col.addWidget(self.t)
        col.addWidget(self.s)
        lay.addLayout(col, 1)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _p: self.menu_requested.emit(self))
        self.set_active(False)

    def set_sub(self, text):
        self.s.setText(text)

    def set_active(self, on):
        kind = self.root["kind"]
        accent = {"final": C["accent"], "frames": C["render"], "test": "#8fb8ff", "dir": C["accent_light"],
                  "link": "#5fd6c8"}[kind]
        styled(self, "rt", f"background: {C['accent_soft'] if on else C['card']};"
                           f" border: 1px solid {accent if on else C['border']}; border-radius: 10px;")
        styled(self.box, "rb", f"background: {'#0c1a12' if on else C['raised']}; border-radius: 8px;")
        self.i.setPixmap(T.icon_pixmap(self.root["icon"], 16, accent))
        if not self.root["path"].is_dir():
            self.s.setText("папка не найдена")
            self.s.setStyleSheet(f"color: {C['warn_icon']}; font-size: 11px;")


class Tile(QFrame):
    """Плитка папки или файла."""
    W, H = 188, 178
    open_requested = Signal(object)
    menu_requested = Signal(object)

    def __init__(self, path: Path, is_dir: bool, title: str = "", sub: str = "", thumb: Path | None = None,
                 glyph="folder", badge: str = ""):
        super().__init__()
        self.path, self.is_dir = path, is_dir
        self.setFixedSize(self.W, self.H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("tile")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setStyleSheet(f"QFrame#tile {{ background: {C['card']}; border: 1px solid {C['border']}; border-radius: 10px; }}"
                           f"QFrame#tile:hover {{ border-color: {C['border2']}; background: {C['raised']}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(7, 7, 7, 8)
        v.setSpacing(5)
        self.cover = Cover(self.W - 16, 100, 7, glyph)
        self.cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        if thumb is not None and thumb.suffix.lower() in VIDEO_EXT:
            show_frame(self.cover, thumb, play=not is_dir)
        elif thumb is not None:
            self.cover.set_pixmap(load_pixmap(thumb, 360))
        if badge:
            self.cover.caption = badge
        v.addWidget(self.cover)
        head = QHBoxLayout()
        head.setSpacing(5)
        if is_dir:
            head.addWidget(ico("folder", 13, C["accent_light"]))
        name = title or path.name
        t = lbl("", C["bright"], 13)
        t.setText(t.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, self.W - (40 if is_dir else 20)))
        t.setToolTip(name)
        head.addWidget(t, 1)
        v.addLayout(head)
        self.sub = lbl(sub, C["dim"], 11)
        v.addWidget(self.sub)
        v.addStretch(1)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _p: self.menu_requested.emit(self))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.is_dir and self.rect().contains(e.position().toPoint()):
            self.open_requested.emit(self)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if not self.is_dir:
            self.open_requested.emit(self)


class SequenceTile(Tile):
    """Папка с кадрами: сразу кнопки «Собрать видео» и «Удалить»."""
    W, H = 188, 214
    build_requested = Signal(object)
    delete_requested = Signal(object)

    def __init__(self, path, title, sub, thumb, badge):
        super().__init__(path, True, title, sub, thumb, "film", badge)
        row = QHBoxLayout()
        row.setSpacing(5)
        b1 = QPushButton(" Видео")
        b1.setIcon(T.icon("build", 13, C["on_accent"]))
        b1.setToolTip("Собрать из кадров видео .mp4")
        b1.setProperty("accent", "true")
        b2 = QPushButton()
        b2.setIcon(T.icon("delete", 13, C["danger"]))
        b2.setToolTip("Удалить кадры (в Корзину Windows)")
        b2.setFixedWidth(36)
        for b in (b1, b2):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(b.styleSheet() + "padding: 4px 8px;")
        b1.clicked.connect(lambda: self.build_requested.emit(self))
        b2.clicked.connect(lambda: self.delete_requested.emit(self))
        row.addWidget(b1, 1)
        row.addWidget(b2)
        self.layout().addLayout(row)


# ------------------------------------------------------------------ сборка видео

class BuildVideoDialog(BaseDialog):
    def __init__(self, parent, name: str, frames: int, fps: int, target_dir: Path, temp: bool):
        super().__init__(parent, "Собрать видео", "build", 470)
        self.name = QLineEdit(name)
        self.body.addWidget(field("Название видео", self.name))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.fps = QSpinBox()
        self.fps.setRange(1, 240)
        self.fps.setValue(fps)
        self.fps.setSuffix(" кадр/с")
        self.quality = QComboBox()
        self.quality.addItem("Хорошее", "high")
        self.quality.addItem("Среднее (файл меньше)", "medium")
        self.quality.addItem("Почти без потерь (файл большой)", "best")
        row.addWidget(field("Частота", self.fps), 1)
        row.addWidget(field("Качество", self.quality), 2)
        w = QWidget()
        w.setLayout(row)
        self.body.addWidget(w)
        secs = frames / max(1, fps)
        self.info = lbl("", C["muted"], 12, wrap=True)
        self.body.addWidget(self.info)
        self.fps.valueChanged.connect(lambda v: self._info(frames, v, target_dir))
        self._info(frames, fps, target_dir)
        self.delete_after = QCheckBox("После сборки убрать кадры в Корзину")
        self.delete_after.setChecked(temp)
        self.body.addWidget(self.delete_after)
        self.add_ok_cancel("Собрать")

    def _info(self, frames, fps, target_dir):
        secs = frames / max(1, fps)
        self.info.setText(f"{frames} {plural(frames, 'кадр', 'кадра', 'кадров')} → {secs:.1f} с видео (mp4, H.264).\n"
                          f"Сохраню в «{target_dir.name}».")

    def _try_accept(self):
        if not safe_name(self.name.text().strip()):
            return
        self.accept()


# ------------------------------------------------------------------ страница

class StoragePage(QWidget):
    changed = Signal()
    open_project = Signal(object)

    def __init__(self, library, get_blender, parent=None):
        super().__init__(parent)
        self.library = library
        self.get_blender = get_blender  # функция: путь к blender.exe (может спросить)
        self.root: dict | None = None
        self.cwd: Path | None = None
        self._sig = None
        self.proc: QProcess | None = None
        self.setAcceptDrops(True)

        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 10)
        v.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(ico("storage", 20, C["accent"]))
        head.addWidget(lbl("Хранилище", C["bright"], 20))
        self.total = lbl("", C["dim"], 13)
        head.addWidget(self.total)
        head.addStretch(1)
        new_root = btn("Новая папка", "folder_add")
        new_root.setToolTip("Создать свою папку в хранилище")
        new_root.clicked.connect(self._new_root)
        link = btn("Привязать папку с компа", "link")
        link.setToolTip("Показывать здесь папку, которая уже лежит на компе (файлы останутся на месте)")
        link.clicked.connect(self._link_folder)
        head.addWidget(new_root)
        head.addWidget(link)
        wipe = btn("Удалить все кадры", "delete")
        wipe.setToolTip("Удалить из программы кадры анимаций всех проектов. Сначала покажу список.\n"
                        "Видео, .blend и одиночные картинки останутся.")
        wipe.clicked.connect(self.wipe_frames)
        head.addWidget(wipe)
        v.addLayout(head)

        self.roots_box = QWidget()
        self.roots_flow = FlowLayout(self.roots_box, 8)
        v.addWidget(self.roots_box)

        self.hint = styled(QFrame(), "hint", f"background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 9px;")
        hl = QHBoxLayout(self.hint)
        hl.setContentsMargins(12, 8, 12, 8)
        self.hint_icon = ico("bulb", 15, C["render"])
        hl.addWidget(self.hint_icon, 0, Qt.AlignmentFlag.AlignTop)
        self.hint_text = lbl("", C["soft"], 12, wrap=True)
        hl.addWidget(self.hint_text, 1)
        v.addWidget(self.hint)

        path_row = QHBoxLayout()
        path_row.setSpacing(6)
        self.up_btn = btn("", "up", tip="На уровень вверх")
        self.up_btn.clicked.connect(self._up)
        path_row.addWidget(self.up_btn)
        self.crumbs = QHBoxLayout()
        self.crumbs.setSpacing(2)
        path_row.addLayout(self.crumbs)
        path_row.addStretch(1)
        self.build_btn = btn("Собрать видео", "build", accent=True)
        self.build_btn.clicked.connect(lambda: self.build_video(self.cwd))
        self.clean_btn = btn("Удалить кадры", "delete")
        self.clean_btn.clicked.connect(lambda: self.delete_path(self.cwd, frames=True))
        self.add_btn = btn("Добавить файлы", "add", flat=True)
        self.add_btn.clicked.connect(self._add_files)
        self.mkdir_btn = btn("Папка", "folder_add", flat=True, tip="Новая папка здесь")
        self.mkdir_btn.clicked.connect(self._mkdir)
        self.explorer_btn = btn("", "external", flat=True, tip="Открыть в Проводнике")
        self.explorer_btn.clicked.connect(lambda: open_path(self.cwd))
        for b in (self.build_btn, self.clean_btn, self.add_btn, self.mkdir_btn, self.explorer_btn):
            path_row.addWidget(b)
        v.addLayout(path_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.holder = QWidget()
        self.flow = FlowLayout(self.holder, 10)
        self.scroll.setWidget(self.holder)
        v.addWidget(self.scroll, 1)
        self.empty = lbl("", C["dim"], 13, wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty)

        self.drop_overlay = styled(QFrame(self), "drop", f"background: rgba(22,50,34,215); border: 2px dashed {C['accent']}; border-radius: 14px;")
        ol = QVBoxLayout(self.drop_overlay)
        ol.addStretch(1)
        ol.addWidget(ico("upload", 34, C["accent"]), 0, Qt.AlignmentFlag.AlignCenter)
        self.drop_text = lbl("Отпусти, чтобы скопировать сюда", C["bright"], 16)
        self.drop_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ol.addWidget(self.drop_text)
        ol.addStretch(1)
        self.drop_overlay.hide()

    # ------------------------------------------------------------ навигация

    def set_library(self, library):
        self.library = library
        self.root, self.cwd = None, None

    def show_path(self, path: Path):
        """Открыть конкретную папку (например, кадры проекта)."""
        path.mkdir(parents=True, exist_ok=True)
        for r in self.library.storage_roots():
            if path != r["path"] and r["path"] not in path.parents and self._inside(r["kind"], path) is None:
                continue
            self.root, self.cwd = r, path
            break
        self.reload()

    def _inside(self, kind, path):
        """(проект, папка), если path лежит в рендерах проекта, но не в общем хранилище, иначе None."""
        for p in self.library._cache.values() if kind in ("final", "test", "frames") else ():
            for base in p.own_places(kind):
                if path == base or base in path.parents:
                    return p, base
        return None

    def open_root(self, root: dict):
        self.root, self.cwd = root, root["path"]
        self.reload()

    def _up(self):
        if self.cwd and self.root and self.cwd != self.root["path"]:
            own = self._inside(self.root["kind"], self.cwd)
            self.cwd = self.root["path"] if own and own[1] == self.cwd else self.cwd.parent
            self.reload()

    def _goto(self, path: Path):
        self.cwd = path
        self.reload()

    # ------------------------------------------------------------ отрисовка

    def _signature(self):
        try:
            entries = [(e.name, e.stat().st_mtime) for e in os.scandir(self.cwd)] if self.cwd else []
        except OSError:
            entries = None
        roots = [(r["key"], r["title"]) for r in self.library.storage_roots()]
        if self.root and self.cwd == self.root["path"]:
            roots += [(str(d), d.stat().st_mtime) for _p, d in self.library.inside(self.root["kind"])]
        return (str(self.cwd), tuple(sorted(entries)) if entries is not None else None, tuple(roots))

    def poll(self):
        if self.isVisible() and (self.proc is None or self.proc.state() == QProcess.ProcessState.NotRunning):
            if self._signature() != self._sig:
                self.reload()

    def reload(self):
        _stats_cache.clear()
        roots = self.library.storage_roots()
        if self.root is None or not any(r["key"] == self.root["key"] for r in roots):
            self.root = next((r for r in roots if r["key"] == "final"), roots[0])
            self.cwd = self.root["path"]
        else:
            self.root = next(r for r in roots if r["key"] == self.root["key"])
        if self.cwd is None:
            self.cwd = self.root["path"]
        self._sig = self._signature()

        # разделы
        while self.roots_flow.count():
            self.roots_flow.takeAt(0).widget().deleteLater()
        total = 0
        for r in roots:
            tab = RootTab(r)
            files, size, frames = dir_stats(r["path"]) if r["path"].is_dir() else (0, 0, 0)
            for _p, d in self.library.inside(r["kind"]):
                f2, s2, n2 = dir_stats(d)
                files, size, frames = files + f2, size + s2, frames + n2
            if r["kind"] != "link":
                total += size
            if r["path"].is_dir():
                tab.set_sub(f"{files} {plural(files, 'файл', 'файла', 'файлов')} · {fmt_size(size)}" if files else "пусто")
            tab.set_active(r["key"] == self.root["key"])
            tab.clicked.connect(lambda r=r: self.open_root(r))
            tab.menu_requested.connect(self._root_menu)
            self.roots_flow.addWidget(tab)
        self.roots_box.updateGeometry()
        self.total.setText(fmt_size(total) if total else "")

        # подсказка
        kind = self.root["kind"]
        hints = {
            "final": ("camera", "Готовые картинки и видео. Аддон кладёт сюда кадры с F12, а собранные видео "
                                "появляются здесь сами. Можно перетащить файлы прямо в окно."),
            "frames": ("clock", "Кадры анимации до сборки. Каждый рендер анимации — отдельная папка. "
                                "Нажми «Видео», чтобы собрать mp4 (он появится в «Готовых рендерах»), "
                                "а кадры потом одной кнопкой уйдут в Корзину."),
            "link": ("link", f"Привязанная папка: {self.root['path']}. Файлы лежат там же, где и лежали."),
            "test": ("photo", "Рендеры «просто глянуть». Пока проект на ранних этапах (моделинг, текстуры, свет…), "
                              "аддон кладёт сюда всё, что рендеришь, по папкам этапов. Удачный рендер можно перенести "
                              "в «Готовые рендеры» (правый клик)."),
        }
        if kind in hints:
            icon, text = hints[kind]
            self.hint_icon.setPixmap(T.icon_pixmap(icon, 15, C["render"]))
            self.hint_text.setText(text)
            self.hint.show()
        else:
            self.hint.hide()

        # путь
        clear_layout(self.crumbs)
        rel = []
        parts = [(self.root["title"], self.root["path"])]
        p = self.root["path"]
        own = self._inside(kind, self.cwd)
        if own:  # рендеры внутри папки проекта
            p = own[1]
            parts.append((own[0].name, p))
            rel = [own[0].folder.name, *self.cwd.relative_to(p).parts]
        else:
            try:
                rel = list(self.cwd.relative_to(p).parts)
            except ValueError:
                self.cwd = p
        for part in rel[1:] if own else rel:
            p = p / part
            parts.append((self._title_for(p, part), p))
        for i, (title, path) in enumerate(parts):
            if i:
                self.crumbs.addWidget(lbl("›", C["dim"], 14))
            b = QPushButton(title)
            b.setProperty("flat", "true")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if i == len(parts) - 1:
                b.setStyleSheet(f"color: {C['bright']};")
            b.clicked.connect(lambda _=False, path=path: self._goto(path))
            self.crumbs.addWidget(b)
        self.up_btn.setEnabled(bool(rel))

        exists = self.cwd.is_dir()
        seq = sequence_files(self.cwd) if exists else []
        self.build_btn.setVisible(len(seq) >= 2)
        self.clean_btn.setVisible(len(seq) >= 1 and kind == "frames" and bool(rel))
        for b in (self.add_btn, self.mkdir_btn, self.explorer_btn):
            b.setEnabled(exists)

        # содержимое
        while self.flow.count():
            self.flow.takeAt(0).widget().deleteLater()
        if not exists:
            self.empty.setText("Папка не найдена. Может, диск отключён или её переместили.")
            self.empty.show()
            return
        try:
            entries = sorted(self.cwd.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError as e:
            self.empty.setText(f"Не открыть папку: {e}")
            self.empty.show()
            return
        entries = [e for e in entries if e.name.lower() not in HIDDEN and not e.name.startswith("_сборка")]  # keep
        dirs = [e for e in entries if e.is_dir()]
        if self.cwd == self.root["path"]:
            own_dirs = [d for _p, d in self.library.inside(kind)]
            dirs += own_dirs
            entries += own_dirs
        files = [e for e in entries if e.is_file()]

        for d in dirs:
            self._add_dir_tile(d, kind, rel)
        if len(seq) > 60:
            # целая папка кадров: не рисуем тысячу плиток, показываем первые и последние
            show = seq[:24] + seq[-6:]
            others = [f for f in files if f not in seq]
            for f in others + show:
                self._add_file_tile(f)
            more = lbl(f"…и ещё {len(seq) - len(show)} кадров. Все: кнопка «Открыть в Проводнике».", C["dim"], 12)
            more.setFixedHeight(30)
            self.flow.addWidget(more)
        else:
            for f in files:
                self._add_file_tile(f)
        self.holder.updateGeometry()

        if not entries:
            self.empty.setText({
                "final": "Пока пусто. Отрендерь кадр в Блендере с аддоном или перетащи сюда файлы.",
                "frames": "Временных кадров нет. Когда рендеришь анимацию с аддоном, кадры попадают сюда.",
                "test": "Пробных рендеров нет. Отрендерь что-нибудь, пока проект на этапе моделинга, текстур или света.",
            }.get(kind, "Пустая папка. Перетащи сюда файлы или нажми «Добавить файлы»."))
            self.empty.show()
        else:
            self.empty.hide()

    def _title_for(self, path: Path, name: str) -> str:
        """Папки проектов в «Готовых рендерах» и «Временных кадрах» подписываем именем проекта,
        а папки прогонов рендера («Scene_2026-12-15_19-31-06») — по-человечески: «Scene · 15.12 19:31»."""
        if self.root["kind"] in ("final", "frames", "test") and path.parent == self.root["path"]:
            p = self.library.project_by_folder_name(name)
            if p:
                return p.name
        own = self._inside(self.root["kind"], path)
        if own and own[1] == path:
            return own[0].name
        m = re.fullmatch(r"(.+)_(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)", name)
        if m:
            return f"{m.group(1)} · {m.group(4)}.{m.group(3)} {m.group(5)}:{m.group(6)}"
        return name

    def _add_dir_tile(self, d: Path, kind: str, rel: list):
        files, size, frames = dir_stats(d)
        title = self._title_for(d, d.name)
        seq = sequence_files(d)
        if len(seq) >= 2:
            info = read_json(d / "_info.json", {}) or {}
            sub = f"{len(seq)} {plural(len(seq), 'кадр', 'кадра', 'кадров')} · {fmt_size(size)}"
            badge = frame_range(seq)
            if info.get("finished"):
                badge = (badge + " · " if badge else "") + fmt_ago(float(info["finished"]))
            tile = SequenceTile(d, title, sub, first_image(d, 0), badge)
            tile.build_requested.connect(lambda t: self.build_video(t.path))
            tile.delete_requested.connect(lambda t: self.delete_path(t.path, frames=True))
        else:
            sub = f"{files} {plural(files, 'файл', 'файла', 'файлов')} · {fmt_size(size)}" if files else "пусто"
            tile = Tile(d, True, title, sub, first_image(d) or first_image(d, ext=VIDEO_EXT), "folder")
        tile.open_requested.connect(lambda t: self._goto(t.path))
        tile.menu_requested.connect(self._tile_menu)
        self.flow.addWidget(tile)

    def _add_file_tile(self, f: Path):
        ext = f.suffix.lower()
        try:
            st = f.stat()
            sub = f"{fmt_size(st.st_size)} · {fmt_ago(st.st_mtime)}"
        except OSError:
            sub = ""
        thumb = f if ext in QT_IMAGE_EXT or ext in VIDEO_EXT else None
        glyph = "film" if ext in VIDEO_EXT else "image" if ext in RENDER_EXT else "file"
        badge = "видео" if ext in VIDEO_EXT else ext.lstrip(".").upper() if ext in (".exr", ".hdr") else ""
        tile = Tile(f, False, f.name, sub, thumb, glyph, badge)
        tile.setToolTip("Двойной клик: открыть")
        tile.open_requested.connect(lambda t: open_path(t.path))
        tile.menu_requested.connect(self._tile_menu)
        self.flow.addWidget(tile)

    # ------------------------------------------------------------ меню

    def _root_menu(self, tab: RootTab):
        r = tab.root
        m = QMenu(self)
        m.addAction(T.icon("external", 14), "Открыть в Проводнике", lambda: open_path(r["path"]))
        if r["kind"] == "dir":
            m.addAction(T.icon("rename", 14), "Переименовать…", lambda: self.rename_path(r["path"]))
            m.addSeparator()
            m.addAction(T.icon("delete", 14, C["danger"]), "Удалить папку…", lambda: self.delete_path(r["path"]))
        elif r["kind"] == "link":
            m.addAction(T.icon("rename", 14), "Переименовать ярлык…", lambda: self._rename_link(r))
            m.addSeparator()
            m.addAction(T.icon("close", 14, C["danger"]), "Отвязать (файлы останутся на компе)",
                        lambda: self._unlink(r))
        if r["kind"] == "frames":
            m.addSeparator()
            m.addAction(T.icon("clean", 14, C["danger"]), "Удалить все временные кадры…",
                        lambda: self.delete_contents(r["path"]))
        m.exec(tab.mapToGlobal(tab.rect().bottomLeft()))

    def _tile_menu(self, tile: Tile):
        path = tile.path
        m = QMenu(self)
        if tile.is_dir:
            m.addAction(T.icon("folder_open", 14), "Открыть", lambda: self._goto(path))
            if len(sequence_files(path)) >= 2:
                m.addAction(T.icon("build", 14), "Собрать видео…", lambda: self.build_video(path))
        else:
            m.addAction(T.icon("play", 14), "Открыть", lambda: open_path(path))
            proj = self._project_of(path)
            if proj and path.suffix.lower() in QT_IMAGE_EXT:
                m.addAction(T.icon("photo", 14), f"Сделать обложкой «{proj.name}»", lambda: self._set_cover(proj, path))
            if proj and self.root["kind"] == "test" and path.suffix.lower() in RENDER_EXT:
                m.addAction(T.icon("movie", 14), "Перенести в «Готовые рендеры»", lambda: self._promote(proj, path))
        m.addAction(T.icon("external", 14), "Показать в Проводнике", lambda: open_path(path if tile.is_dir else path.parent))
        m.addAction(T.icon("copy", 14), "Скопировать путь", lambda: _copy_text(str(path)))
        m.addAction(T.icon("rename", 14), "Переименовать…", lambda: self.rename_path(path))
        m.addSeparator()
        frames = tile.is_dir and self.root["kind"] == "frames"
        m.addAction(T.icon("delete", 14, C["danger"]), "Удалить кадры…" if frames else "Удалить…",
                    lambda: self.delete_path(path, frames=frames))
        m.exec(tile.mapToGlobal(tile.rect().center()))

    # ------------------------------------------------------------ действия

    def _project_of(self, path: Path):
        for kind in ("final", "test", "frames"):
            own = self._inside(kind, path)
            if own:
                return own[0]
        for base in (self.library.storage_root / FINAL_DIR, self.library.storage_root / FRAMES_DIR,
                     self.library.storage_root / TEST_DIR):
            try:
                rel = path.relative_to(base)
            except ValueError:
                continue
            if rel.parts:
                return self.library.project_by_folder_name(rel.parts[0])
        return None

    def _promote(self, project, path):
        try:
            dst = project.promote_render(path)
        except OSError as e:
            QMessageBox.warning(self, "Перенести", f"Не получилось перенести:\n{e}")
            return
        project.log(f"Пробный рендер → готовые: {dst.name}", "photo")
        project.save()
        self.reload()
        self.changed.emit()

    def _set_cover(self, project, path):
        project.data["cover"] = str(path)
        project.save()
        self.changed.emit()

    def _new_root(self):
        name, ok = QInputDialog.getText(self, "Новая папка в хранилище", "Название:", text="Референсы")
        if ok and name.strip():
            path = self.library.create_storage_folder(name.strip())
            self.open_root(next(r for r in self.library.storage_roots() if r["path"] == path))

    def _link_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Какую папку показывать в хранилище")
        if d:
            self.library.add_link(d)
            key = next(r["key"] for r in self.library.storage_roots() if r["kind"] == "link"
                       and os.path.normcase(str(r["path"])) == os.path.normcase(str(Path(d))))
            self.root = {"key": key}
            self.cwd = None
            self.reload()

    def _unlink(self, r):
        self.library.remove_link(str(r["path"]))
        if self.root and self.root["key"] == r["key"]:
            self.root, self.cwd = None, None
        self.reload()

    def _rename_link(self, r):
        name, ok = QInputDialog.getText(self, "Название", "Как подписать папку:", text=r["title"])
        if ok and name.strip():
            self.library.remove_link(str(r["path"]))
            self.library.add_link(str(r["path"]), name.strip())
            self.reload()

    def _mkdir(self):
        name, ok = QInputDialog.getText(self, "Новая папка", "Название:")
        if ok and name.strip():
            unique_path(self.cwd, safe_name(name.strip())).mkdir(parents=True)
            self.reload()

    def _add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Добавить в хранилище")
        if files:
            copy_into([Path(f) for f in files], self.cwd)
            self.reload()
            self.changed.emit()

    def rename_path(self, path: Path):
        name, ok = QInputDialog.getText(self, "Переименовать", "Новое имя:", text=path.name)
        if not ok or not name.strip() or name.strip() == path.name:
            return
        new = path.with_name(safe_name(name.strip()) if path.is_dir() else
                             re.sub(r'[<>:"/\\|?*]', "", name.strip()))
        if new.exists():
            QMessageBox.warning(self, "Переименовать", "Такое имя уже есть.")
            return
        try:
            path.rename(new)
        except OSError as e:
            QMessageBox.warning(self, "Переименовать", f"Не получилось:\n{e}")
            return
        if self.root and self.root["path"] == path:
            self.root = None
        if self.cwd == path:
            self.cwd = new
        self.reload()

    def delete_path(self, path: Path, frames=False):
        if path is None:
            return
        files, size, nframes = dir_stats(path) if path.is_dir() else (1, path.stat().st_size, 0)
        what = (f"{nframes} {plural(nframes, 'кадр', 'кадра', 'кадров')}" if frames and nframes
                else f"«{path.name}»")
        q = QMessageBox(self)
        q.setWindowTitle("Удалить")
        q.setText(f"Убрать {what} ({fmt_size(size)}) в Корзину Windows?")
        q.setInformativeText("Если передумаешь, их можно вернуть из Корзины.")
        yes = q.addButton("В Корзину", QMessageBox.ButtonRole.AcceptRole)
        q.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
        q.exec()
        if q.clickedButton() is not yes:
            return
        was_cwd = self.cwd is not None and (self.cwd == path or path in self.cwd.parents)
        if not move_to_trash(path):
            QMessageBox.warning(self, "Удалить", "Не получилось убрать в Корзину. Может, файл открыт в другой программе.")
            return
        if self.root and self.root["path"] == path:
            self.root, self.cwd = None, None
        elif was_cwd:
            self.cwd = path.parent
        self.reload()
        self.changed.emit()

    def wipe_frames(self):
        """Кнопка «Удалить все кадры»: список с галочками, потом удаление."""
        from . import frames_clean
        if frames_clean.run(self, self.library):
            _stats_cache.clear()
            if self.cwd is not None and not self.cwd.is_dir():
                self.cwd = self.root["path"] if self.root else None
            self.reload()
            self.changed.emit()

    def delete_contents(self, folder: Path):
        files, size, frames = dir_stats(folder)
        if not files:
            QMessageBox.information(self, "Временные кадры", "Тут уже пусто.")
            return
        if QMessageBox.question(self, "Удалить все временные кадры",
                                f"Убрать все временные кадры ({files} {plural(files, 'файл', 'файла', 'файлов')}, "
                                f"{fmt_size(size)}) в Корзину Windows?") != QMessageBox.StandardButton.Yes:
            return
        failed = [p.name for p in folder.iterdir() if not move_to_trash(p)]
        if failed:
            QMessageBox.warning(self, "Удалить", "Не всё удалилось:\n" + "\n".join(failed[:10]))
        self.cwd = self.root["path"] if self.root else None
        self.reload()
        self.changed.emit()

    # ------------------------------------------------------------ видео

    def build_video(self, folder: Path | None):
        if folder is None:
            return
        frames = sequence_files(folder)
        if len(frames) < 2:
            QMessageBox.information(self, "Собрать видео", "В папке нет кадров (нужно хотя бы два).")
            return
        info = read_json(folder / "_info.json", {}) or {}
        frames_root = self.library.storage_root / FRAMES_DIR
        try:
            rel = folder.relative_to(frames_root)
            temp = True
            target_dir = self.library.storage_root / FINAL_DIR / rel.parts[0] if rel.parts else folder.parent
        except ValueError:
            temp, target_dir = False, folder.parent
        if folder == frames_root:
            target_dir = self.library.storage_root / FINAL_DIR
        name = info.get("scene") or folder.name
        proj = self._project_of(folder)
        if proj and (proj.in_project or outside_dir()):
            temp = temp or self._inside("frames", folder) is not None
            target_dir = proj.renders_dir if temp else folder.parent
        if proj and name in ("Scene", folder.name):
            name = f"{proj.name} {time.strftime('%d.%m %H-%M')}" if name == "Scene" else name
        d = BuildVideoDialog(self, name, len(frames), int(info.get("fps") or 24), target_dir, temp)
        if not d.exec():
            return
        exe = self.get_blender()
        if not exe:
            return
        target_dir.mkdir(parents=True, exist_ok=True)
        out = unique_path(target_dir, f"{safe_name(d.name.text().strip())}.mp4")
        args = blender.build_video_args(exe, folder, out, d.fps.value(), d.quality.currentData())
        delete_after = d.delete_after.isChecked()

        dlg = QProgressDialog("Собираю видео в Блендере…", "Отмена", 0, len(frames), self)
        dlg.setWindowTitle("Собрать видео")
        dlg.setMinimumDuration(0)
        dlg.setValue(0)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        log: list[str] = []

        def read():
            for line in bytes(self.proc.readAll()).decode("utf-8", "ignore").splitlines():
                log.append(line)
                if line.startswith("BN_PROGRESS"):
                    try:
                        dlg.setValue(min(int(line.split()[1]), len(frames)))
                    except (IndexError, ValueError):
                        pass

        cancelled = []

        def cancel():
            if self.proc is not None and self.proc.state() != QProcess.ProcessState.NotRunning:
                cancelled.append(True)
                self.proc.kill()

        def done(*_):
            if self.proc is None:
                return
            read()
            dlg.canceled.disconnect(cancel)  # иначе закрытие окна прогресса считается отменой
            dlg.close()
            self.proc = None
            if cancelled:
                shutil.rmtree(out.parent / "_сборка_видео", ignore_errors=True)  # keep
                self.reload()
                return
            if not out.is_file():
                err = [l for l in log if "BN_VIDEO_ERR" in l or "Error" in l][-3:] or log[-4:]
                QMessageBox.warning(self, "Не собралось", "Блендер не сделал видео.\n\n" + "\n".join(err))
                self.reload()
                return
            if proj:
                proj.log(f"Собрано видео «{out.name}» из {len(frames)} кадров", "render")
                proj.save()
            removed = False
            if delete_after:
                removed = move_to_trash(folder)
            self.cwd = out.parent
            for r in self.library.storage_roots():
                try:
                    out.relative_to(r["path"])
                    self.root = r
                    break
                except ValueError:
                    pass
            self.reload()
            self.changed.emit()
            box = QMessageBox(self)
            box.setWindowTitle("Видео готово")
            box.setText(f"Готово: {out.name} ({fmt_size(out.stat().st_size)})")
            if delete_after:
                box.setInformativeText("Кадры убраны в Корзину." if removed else "Кадры убрать не получилось, удали их вручную.")
            play = box.addButton("Открыть видео", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Ок", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is play:
                open_path(out)

        dlg.canceled.connect(cancel)
        self.proc.readyRead.connect(read)
        self.proc.finished.connect(done)
        self.proc.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and done())
        self.proc.start(args[0], args[1:])

    # ------------------------------------------------------------ перетаскивание

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.drop_overlay.setGeometry(self.rect().adjusted(14, 14, -14, -14))

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if self.cwd and self.cwd.is_dir() and (md.hasUrls() or md.hasImage()):
            self.drop_text.setText(f"Отпусти, чтобы скопировать в «{self.cwd.name}»")
            self.drop_overlay.setGeometry(self.rect().adjusted(14, 14, -14, -14))
            self.drop_overlay.raise_()
            self.drop_overlay.show()
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.drop_overlay.hide()

    def dropEvent(self, e):
        self.drop_overlay.hide()
        md = e.mimeData()
        local = [Path(u.toLocalFile()) for u in md.urls() if u.isLocalFile()]
        try:
            if local:
                # нельзя копировать папку саму в себя
                local = [p for p in local if not (p.is_dir() and (self.cwd == p or p in self.cwd.parents))]
                copy_into(local, self.cwd)
            elif has_images(md):
                _added, errors = import_mime(md, self.cwd, "картинка")
                if errors and not _added:
                    QMessageBox.warning(self, "Не добавилось", "\n".join(errors[:5]))
        except OSError as err:
            QMessageBox.warning(self, "Не скопировалось", str(err))
        e.acceptProposedAction()
        self.reload()
        self.changed.emit()


def _copy_text(text: str):
    from PySide6.QtWidgets import QApplication
    QApplication.clipboard().setText(text)
