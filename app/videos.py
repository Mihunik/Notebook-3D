"""Раздел «Видео» на странице проекта: прилепленные видео с компа. И кадры-обложки для видео во всей программе.

Файл не копируется: в project.json лежит только путь к оригиналу. Поэтому «убрать» никогда не удаляет само видео,
а кнопка «Папка» открывает Проводник там, где оригинал лежит на самом деле.
"""
from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
import uuid
import weakref
from pathlib import Path

import shiboken6
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QMenu, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from . import theme as T
from .storage import VIDEO_EXT, norm_path, now_iso
from .widgets import (C, RemovableCover, btn, clear_layout, fmt_size, lbl, open_path, reveal_file,
                      section_title, styled)

PIN_EXT = VIDEO_EXT | {".m4v", ".wmv", ".mpg", ".mpeg"}
THUMB = 480
TRIES = 3      # столько раз просим кадр, если Windows не дала его сразу (файл ещё пишется)
PAUSE = 3      # и не чаще, чем раз в столько секунд: иначе битый файл задерживает остальные
KEEP = 150     # столько кадров держим в памяти


def is_video(path) -> bool:
    return os.path.splitext(str(path))[1].lower() in PIN_EXT


def video_files(mime) -> list[str]:
    """Видео с компа из перетаскивания или буфера обмена."""
    if mime is None:
        return []
    files = [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]
    return [os.path.normpath(f) for f in files if is_video(f) and os.path.isfile(f)]


# ------------------------------------------------------------ данные проекта

def pinned(project) -> list[dict]:
    got = project.data.get("videos")
    return [v for v in got if isinstance(v, dict) and v.get("path")] if isinstance(got, list) else []


def pin(project, paths) -> int:
    """Прилепить видео. Те, что уже есть, второй раз не добавляются. Вернёт, сколько добавилось."""
    items = pinned(project)
    have = {norm_path(v["path"]) for v in items}
    new = []
    for p in paths:
        if norm_path(str(p)) not in have:
            have.add(norm_path(str(p)))
            new.append({"path": str(p), "added": now_iso()})
    if new:
        project.data["videos"] = new + items  # свежие слева
    return len(new)


def unpin(project, path: str) -> None:
    project.data["videos"] = [v for v in pinned(project) if norm_path(v["path"]) != norm_path(path)]


def relink(project, old: str, new: str) -> None:
    """Файл переехал или переименован: та же плитка, новый путь."""
    out, seen = [], set()
    for v in pinned(project):
        if norm_path(v["path"]) == norm_path(old):
            v = {**v, "path": str(new)}
        if norm_path(v["path"]) not in seen:
            seen.add(norm_path(v["path"]))
            out.append(v)
    project.data["videos"] = out


# ------------------------------------------------------------ превью

class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


def shell_thumb(path: str, side: int = THUMB) -> QImage | None:
    """Кадр из видео, который показывает и сам Проводник. Вызывать в потоке с включённым COM."""
    if sys.platform != "win32":
        return None
    iid = (ctypes.c_ubyte * 16)(*uuid.UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b").bytes_le)  # IShellItemImageFactory
    factory, bitmap = ctypes.c_void_p(), ctypes.c_void_p()
    make = ctypes.windll.shell32.SHCreateItemFromParsingName
    make.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    make.restype = ctypes.c_long
    if make(path, None, iid, ctypes.byref(factory)) != 0 or not factory:
        return None
    table = ctypes.cast(factory, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    get = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, _SIZE, ctypes.c_int,
                             ctypes.POINTER(ctypes.c_void_p))(table[3])
    try:
        if get(factory, _SIZE(side, side), 0x8, ctypes.byref(bitmap)) != 0 or not bitmap:  # только кадр, не значок
            return None
        try:
            img = QImage.fromHBITMAP(bitmap.value)
            return None if img.isNull() else img.copy()
        finally:
            gone = ctypes.windll.gdi32.DeleteObject
            gone.argtypes = [ctypes.c_void_p]
            gone(bitmap)
    finally:
        release(factory)


class _Looker(QObject):
    """Проверяет файлы и достаёт кадры в отдельном потоке: диск может спать или быть отключён."""
    ready = Signal(str, object)   # путь, {"size", "mtime", "image"} или None, если файла нет

    def __init__(self):
        super().__init__()
        self.q: queue.Queue = queue.Queue()
        self.busy: set[str] = set()
        self.known: dict[str, dict | None] = {}
        self.covers: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # плитка → какое видео на ней
        self.thread = None
        self.ready.connect(self._deliver)

    def show_on(self, cover, path: str):
        self.covers[cover] = path
        info = self.known.get(path)
        if info and info["image"] is not None:
            cover.set_pixmap(QPixmap.fromImage(info["image"]))
        self.ask(path)

    def _deliver(self, path, info):
        mine = [c for c, p in list(self.covers.items()) if p == path and shiboken6.isValid(c)]
        if not mine or not info:
            return
        if info["image"] is not None:
            pm = QPixmap.fromImage(info["image"])
            for c in mine:
                c.set_pixmap(pm)
        elif info["tries"] < TRIES:
            QTimer.singleShot(PAUSE * 1000 + 200, lambda: self.ask(path))

    def ask(self, path: str):
        if path in self.busy:
            return
        self.busy.add(path)
        self.q.put(path)
        if self.thread is None:
            self.thread = threading.Thread(target=self._work, daemon=True)
            self.thread.start()

    def _work(self):
        if sys.platform == "win32":
            ctypes.windll.ole32.CoInitializeEx(None, 0x2)
        while True:
            path = self.q.get()
            old, info = self.known.get(path), None
            try:
                st = os.stat(path)
                same = old and (old["size"], old["mtime"]) == (st.st_size, st.st_mtime)
                if same and (old["image"] is not None or old["tries"] >= TRIES or time.monotonic() < old["again"]):
                    info = old
                else:
                    info = {"size": st.st_size, "mtime": st.st_mtime, "image": None,
                            "tries": old["tries"] + 1 if same else 1}
                    try:
                        info["image"] = shell_thumb(path)
                    except Exception:  # превью не получилось: покажем плитку без кадра
                        pass
                    info["again"] = time.monotonic() + PAUSE
            except OSError:
                pass
            changed = path not in self.known or info is not old
            self.known[path] = info
            if len(self.known) > KEEP:
                self.known.pop(next(iter(self.known)), None)
            self.busy.discard(path)
            if changed:
                try:
                    self.ready.emit(path, info)
                except RuntimeError:  # программа закрывается
                    return


_looker: _Looker | None = None


def looker() -> _Looker:
    global _looker
    if _looker is None:
        _looker = _Looker()
    return _looker


def show_frame(cover, path, play=True):
    """Показать на плитке кадр из видео. Кадр приходит из фона, до этого виден обычный значок."""
    cover.play = play
    looker().show_on(cover, str(path))


# ------------------------------------------------------------ плитка

class VideoCover(RemovableCover):
    """Кадр из видео с кнопкой «плей» посередине."""
    W, H = 224, 126

    def __init__(self):
        super().__init__(self.W, self.H, 8, "video", always=True)
        self.play = True
        self.del_btn.setIcon(T.icon("close", 13, "#ffd6d6"))  # не корзина: сам файл не удаляется
        self.del_btn.setToolTip("Убрать из проекта (само видео останется на месте)")


class VideoTile(QFrame):
    remove = Signal(str)
    find = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self.missing = False
        styled(self, "vtile", f"background: {C['card']}; border: 1px solid {C['border']}; border-radius: 10px;")
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        self.cover = VideoCover()
        self.cover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cover.clicked.connect(self.play)
        self.cover.remove_requested.connect(lambda: self.remove.emit(self.path))
        self.cover.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.cover.customContextMenuRequested.connect(lambda _pos: self.menu())
        v.addWidget(self.cover)
        row = QHBoxLayout()
        row.setSpacing(6)
        text = QVBoxLayout()
        text.setSpacing(0)
        name = lbl("", C["text"], 12)
        name.setText(name.fontMetrics().elidedText(os.path.basename(path), Qt.TextElideMode.ElideMiddle, 112))
        name.setToolTip(path)
        self.info = lbl("", C["dim"], 11)
        text.addWidget(name)
        text.addWidget(self.info)
        row.addLayout(text, 1)
        self.folder_btn = btn("Папка", "folder_open", icon_px=13)
        self.folder_btn.clicked.connect(self.go)
        row.addWidget(self.folder_btn)
        v.addLayout(row)
        self.setFixedWidth(VideoCover.W + 14)
        looker().covers[self.cover] = path
        self.show_info(looker().known.get(path, {}))

    def show_info(self, info: dict | None):
        """{} — ещё проверяется, None — файла нет."""
        self.missing = info is None
        image = (info or {}).get("image")
        self.cover.glyph = "warning" if self.missing else "video"
        self.cover.set_pixmap(QPixmap.fromImage(image) if image is not None else None)
        self.info.setText("файл не найден" if self.missing else fmt_size(info["size"]) if info else "")
        self.info.setStyleSheet(f"color: {C['danger'] if self.missing else C['dim']}; font-size: 11px;")
        self.folder_btn.setText("Найти" if self.missing else "Папка")
        self.folder_btn.setToolTip("Видео переехало или переименовано. Покажи, где оно теперь" if self.missing
                                   else f"Открыть папку, где лежит оригинал:\n{os.path.dirname(self.path)}")
        self.cover.setToolTip(self.path + ("" if self.missing else "\nклик: смотреть · крестик: убрать из проекта"))

    def _check(self) -> bool:
        if os.path.isfile(self.path):
            return True
        looker().known[self.path] = None
        self.show_info(None)
        return False

    def play(self):
        if self._check():
            open_path(self.path)
        else:
            self.find.emit(self.path)

    def go(self):
        if self._check():
            reveal_file(self.path)
        else:
            self.find.emit(self.path)

    def menu(self):
        m = QMenu(self)
        if self.missing:
            m.addAction("Найти видео", lambda: self.find.emit(self.path))
        else:
            m.addAction("Смотреть", self.play)
            m.addAction(T.icon("folder_open", 14), "Открыть папку с оригиналом", self.go)
        m.addSeparator()
        m.addAction("Убрать из проекта", lambda: self.remove.emit(self.path))
        m.exec(self.cover.mapToGlobal(self.cover.rect().center()))


# ------------------------------------------------------------ раздел

class VideoStrip(QWidget):
    changed = Signal(str)   # текст для «Активности» ("" — не записывать)

    def __init__(self):
        super().__init__()
        self.project = None
        self.tiles: list[VideoTile] = []
        self._shown = None
        self.setAcceptDrops(True)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(section_title("Видео", "film"), 1)
        self.count = lbl("", C["muted"], 12)
        head.addWidget(self.count)
        add = btn("Прилепить видео", "add", flat=True, icon_px=12,
                  tip="Выбрать видео на компе. Файл не копируется, место не занимает")
        add.clicked.connect(self.pick)
        head.addWidget(add)
        v.addLayout(head)
        self.box = QFrame()
        self._style(False)
        bl = QVBoxLayout(self.box)
        bl.setContentsMargins(8, 8, 8, 8)
        inner = QWidget()
        self.row = QHBoxLayout(inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidget(inner)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        bl.addWidget(self.scroll)
        v.addWidget(self.box)
        looker().ready.connect(self._ready)

    def _style(self, active):
        border = f"2px dashed {C['accent']}" if active else "2px solid transparent"
        styled(self.box, "vbox", f"background: {C['accent_soft'] if active else '#08100b'}; border: {border};"
                                 " border-radius: 10px;")

    def set_project(self, project):
        self.project = project
        paths = [v["path"] for v in pinned(project)]
        if (project.folder, paths) != self._shown:
            self._shown = (project.folder, paths)
            self._fill(paths)
        self.tick()

    def tick(self):
        """Раз в пару секунд: не пропал ли файл и не появился ли снова."""
        if self.isVisible():
            for t in self.tiles:
                looker().ask(t.path)

    def _ready(self, path, info):
        for t in self.tiles:
            if t.path == path:
                t.show_info(info)

    def _fill(self, paths):
        clear_layout(self.row)
        self.tiles = []
        n = len(paths)
        self.count.setText(str(n) if n else "")
        for p in paths:
            t = VideoTile(p)
            t.remove.connect(self._remove)
            t.find.connect(self._find)
            self.tiles.append(t)
            self.row.addWidget(t)
        add = QPushButton("" if n else "  Перетащи сюда видео или нажми, чтобы выбрать")
        add.setIcon(T.icon("add", 20, C["accent_light"]))
        add.setToolTip("Прилепить видео")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        height = self.tiles[0].sizeHint().height() if n else 76
        add.setFixedSize(76 if n else 340, height)
        add.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px dashed #3a6b4f; border-radius: 8px;"
                          f" color: {C['dim']}; font-size: 12px; }}"
                          f"QPushButton:hover {{ background: {C['accent_soft']}; }}")
        add.clicked.connect(self.pick)
        self.row.addWidget(add)
        self.row.addStretch(1)
        self.scroll.setFixedHeight(height + 12)

    def showEvent(self, e):
        super().showEvent(e)
        self.tick()

    # ---- действия
    def add(self, paths) -> int:
        n = pin(self.project, paths) if self.project else 0
        if n:
            self.changed.emit(f"Прилеплено видео: {n}")
        return n

    def pick(self):
        if not self.project:
            return
        start = next((d for d in (os.path.dirname(t.path) for t in self.tiles if not t.missing)), "")
        files, _ = QFileDialog.getOpenFileNames(self, "Прилепить видео", start, self._filter())
        self.add([os.path.normpath(f) for f in files])

    @staticmethod
    def _filter():
        return "Видео" + f" ({' '.join('*' + e for e in sorted(PIN_EXT))})"

    def _remove(self, path):
        unpin(self.project, path)
        self.changed.emit(f"Видео убрано из проекта: {Path(path).name}")

    def _find(self, path):
        folder = os.path.dirname(path)
        got, _ = QFileDialog.getOpenFileName(self, f"Где теперь это видео: {Path(path).name}",
                                             folder if os.path.isdir(folder) else "", self._filter())
        if got:
            relink(self.project, path, os.path.normpath(got))
            self.changed.emit("")

    def dragEnterEvent(self, e):
        if self.project and video_files(e.mimeData()):
            self._style(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._style(False)

    def dropEvent(self, e):
        self._style(False)
        files = video_files(e.mimeData())
        e.acceptProposedAction()
        self.add(files)
