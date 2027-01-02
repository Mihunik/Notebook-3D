"""Страница проекта: обложка, идея, этапы, статистика, стикеры, задачи, активность, фото, рендеры."""
from __future__ import annotations

import shutil
import time
import uuid
from datetime import date

from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QToolTip, QVBoxLayout, QWidget)

from . import desktop_link, links
from . import theme as T
from .big_projects import LinksCard
from .dialogs import DeadlineDialog, IdeaDialog, ListDialog
from .link_preview import LinkTextEdit, YouTubeCard, youtube_links
from .imports import (apply_cover, copy_mime as _copy_mime, cover_from_clipboard, cover_from_mime, has_images,
                      import_mime, paste_into)
from .storage import QT_IMAGE_EXT, STATUS_TITLES, VIDEO_EXT, unique_path
from .videos import VideoStrip, show_frame, video_files
from .widgets import (C, Bar, ClickFrame, Cover, FlowLayout, ProgressRing, RemovableCover, StartButton, btn, move_to_recycle_bin, chip, clear_layout, draw_cover,
                      fmt_duration, fmt_size, fmt_ts, ico, lbl, load_pixmap, open_path, plural, reveal_file,
                      project_cover, section_title, styled)


class Banner(QWidget):
    """Обложка проекта. Картинку можно кинуть прямо на неё; при наведении появляется кнопка «Обложка»."""
    dropped = Signal(object)   # QMimeData
    hovered = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(190)
        self.setAcceptDrops(True)
        self.pm = None
        self._drag = False
        self.cover_btn = QPushButton(" Обложка", self)
        self.cover_btn.setIcon(T.icon("photo", 14, "#e6f5ec"))
        self.cover_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cover_btn.setToolTip("Сменить обложку: файл, Ctrl+V, из рефов или рендеров.\n"
                                  "Ещё можно просто перетащить картинку на обложку.")
        self.cover_btn.setStyleSheet(
            "QPushButton { background: rgba(8,16,11,175); color: #e6f5ec; border: 1px solid rgba(127,224,168,70);"
            " border-radius: 8px; padding: 5px 11px; font-size: 12px; }"
            f" QPushButton:hover {{ background: {C['accent_dark']}; border-color: {C['accent']}; }}")
        self.cover_btn.adjustSize()
        self.cover_btn.hide()

    def set_pixmap(self, pm):
        self.pm = pm
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.cover_btn.move(self.width() - self.cover_btn.width() - 14, 14)

    def enterEvent(self, e):
        self.cover_btn.show()
        self.hovered.emit(True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self.cover_btn.isDown():
            self.cover_btn.hide()
        self.hovered.emit(False)
        super().leaveEvent(e)

    def dragEnterEvent(self, e):
        if has_images(e.mimeData()):
            e.acceptProposedAction()
            self._drag = True
            self.update()

    def dragLeaveEvent(self, e):
        self._drag = False
        self.update()

    def dropEvent(self, e):
        self._drag = False
        self.update()
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda md=_copy_mime(e.mimeData()): self.dropped.emit(md))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        draw_cover(p, r, self.pm, 12, "box")
        g = QLinearGradient(0, r.height() * 0.35, 0, r.height())
        g.setColorAt(0, QColor(8, 16, 11, 0))
        g.setColorAt(1, QColor(8, 16, 11, 215))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, 12, 12)
        if self._drag:  # подсказка, куда кидаем
            p.setBrush(QColor(10, 40, 24, 200))
            p.setPen(QPen(QColor(C["accent"]), 2, Qt.PenStyle.DashLine))
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), 11, 11)
            p.setPen(QColor(C["bright"]))
            f = QFont(self.font())
            f.setPixelSize(18)
            p.setFont(f)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "Отпусти — это будет обложка")
        p.end()


class StageTile(ClickFrame):
    def __init__(self, index, name, state):
        super().__init__()
        self.index = index
        bg, fg = {"done": (C["accent_soft"], C["accent_light"]),
                  "cur": (C["accent"], C["on_accent"]),
                  "todo": (C["pending"], C["dim"])}[state]
        styled(self, "tile", f"background: {bg}; border-radius: 7px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 8, 4, 7)
        lay.setSpacing(3)
        i = ico(T.stage_icon_name(name), 17, fg)
        lay.addWidget(i, 0, Qt.AlignmentFlag.AlignHCenter)
        t = lbl(name, fg, 11)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        self.setMinimumWidth(60)
        self.setToolTip(f"Этап {index + 1}: {name}")


class StatTile(QFrame):
    def __init__(self, icon_name, title):
        super().__init__()
        self.icon_name, self.title = icon_name, title
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(5)
        self.i = ico(icon_name, 13, C["muted"])
        self.t = lbl(title, C["muted"], 12)
        head.addWidget(self.i)
        head.addWidget(self.t)
        head.addStretch(1)
        lay.addLayout(head)
        self.v = lbl("—", C["bright"], 17)
        lay.addWidget(self.v)
        self.set_warn(False)

    def set(self, value, warn=False, tip=""):
        self.v.setText(value)
        self.set_warn(warn)
        self.setToolTip(tip)

    def set_warn(self, warn):
        bg = C["warn_bg"] if warn else C["card"]
        styled(self, "stat", f"background: {bg}; border-radius: 8px;")
        self.i.setPixmap(T.icon_pixmap(self.icon_name, 13, C["warn_icon"] if warn else C["muted"]))
        self.t.setStyleSheet(f"color: {C['warn_icon'] if warn else C['muted']}; font-size: 12px;")
        self.v.setStyleSheet(f"color: {C['warn_fg'] if warn else C['bright']}; font-size: 17px;")


class Sticky(QFrame):
    changed = Signal()
    remove = Signal(object)

    BASE_HEIGHT = 160
    MAX_PREVIEWS = 3

    def __init__(self, note: dict):
        super().__init__()
        self.note = note
        self._yt_key = None
        self.setFixedHeight(self.BASE_HEIGHT)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 8, 8)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(2)
        self.pin = ico("pin", 13)
        head.addWidget(self.pin)
        self.title = QLineEdit(note.get("title", ""))
        self.title.setPlaceholderText("Заголовок")
        head.addWidget(self.title, 1)
        self.color_btn = QPushButton()
        self.color_btn.setToolTip("Сменить цвет")
        self.del_btn = QPushButton()
        self.del_btn.setToolTip("Удалить стикер")
        for b in (self.color_btn, self.del_btn):
            b.setFixedSize(22, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            head.addWidget(b)
        lay.addLayout(head)
        self.text = LinkTextEdit(note.get("text", ""))
        self.text.setPlaceholderText("Пиши что угодно… Ссылки (например, на Ютуб) станут кликабельными")
        lay.addWidget(self.text, 1)
        self.previews = QVBoxLayout()
        self.previews.setSpacing(5)
        lay.addLayout(self.previews)
        self.link_timer = QTimer(self)
        self.link_timer.setSingleShot(True)
        self.link_timer.setInterval(700)
        self.link_timer.timeout.connect(self._update_previews)
        self.apply_color()
        self.title.textChanged.connect(self._edited)
        self.text.textChanged.connect(self._edited)
        self.text.textChanged.connect(self.link_timer.start)
        self.color_btn.clicked.connect(self._cycle)
        self.del_btn.clicked.connect(lambda: self.remove.emit(self))

    def apply_color(self):
        key, bg, fg, head = T.sticky_color(self.note.get("color", "olive"))
        styled(self, "sticky", f"background: {bg}; border-radius: 4px 4px 14px 4px;")
        self.pin.setPixmap(T.icon_pixmap("pin", 13, head))
        edit_css = (f"background: transparent; border: none; padding: 0; color: {fg};"
                    f" selection-background-color: {head}; selection-color: {bg};")
        self.title.setStyleSheet(f"QLineEdit {{ {edit_css} color: {head}; font-size: 12px; }}")
        self.text.setStyleSheet(f"QPlainTextEdit {{ {edit_css} font-size: 13px; }}")
        btn_css = "QPushButton { background: transparent; border: none; padding: 0; border-radius: 4px; }" \
                  "QPushButton:hover { background: rgba(0,0,0,60); }"
        self.color_btn.setStyleSheet(btn_css)
        self.del_btn.setStyleSheet(btn_css)
        self.color_btn.setIcon(T.icon("color", 13, head))
        self.del_btn.setIcon(T.icon("close", 11, head))
        self.text.hl.set_color(head)
        self._yt_key = None  # перерисовать превью в новых цветах
        self._update_previews()

    def _update_previews(self):
        links = youtube_links(self.text.toPlainText())[:self.MAX_PREVIEWS]
        key = (tuple(v for _u, v in links), self.note.get("color"))
        if key == self._yt_key:
            return
        self._yt_key = key
        clear_layout(self.previews)
        _k, _bg, fg, head = T.sticky_color(self.note.get("color", "olive"))
        for url, vid in links:
            self.previews.addWidget(YouTubeCard(url, vid, fg, head))
        extra = len(links) * (YouTubeCard.HEIGHT + 5)
        self.setFixedHeight(self.BASE_HEIGHT + extra)

    def _cycle(self):
        keys = [s[0] for s in T.STICKY]
        cur = self.note.get("color", keys[0])
        self.note["color"] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        self.apply_color()
        self.changed.emit()

    def _edited(self):
        self.note["title"] = self.title.text()
        self.note["text"] = self.text.toPlainText()
        self.changed.emit()


class TaskList(QFrame):
    changed = Signal()

    def __init__(self, tasks: list):
        super().__init__()
        self.tasks = tasks
        styled(self, "tasks", "background: #1b3a28; border-radius: 4px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.addWidget(ico("list", 13, C["accent_light"]))
        head.addWidget(lbl("Задачи", C["accent_light"], 12))
        self.count = lbl("", "#6f9a80", 11)
        head.addStretch(1)
        head.addWidget(self.count)
        lay.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        lay.addLayout(self.rows)
        add = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Новая задача и Enter")
        self.input.setStyleSheet(f"QLineEdit {{ background: #142e20; border: 1px solid #24503a; color: #cdeedb; padding: 4px 8px; }}"
                                 f"QLineEdit:focus {{ border-color: {C['accent']}; }}")
        self.input.returnPressed.connect(self._add)
        add.addWidget(self.input)
        lay.addLayout(add)
        self.render_rows()

    def render_rows(self):
        clear_layout(self.rows)
        for t in self.tasks:
            row = QHBoxLayout()
            cb = QCheckBox(t.get("text", ""))
            cb.setChecked(bool(t.get("done")))
            self._style(cb)
            cb.toggled.connect(lambda v, task=t, box=cb: self._toggle(task, box, v))
            row.addWidget(cb, 1)
            rm = QPushButton()
            rm.setIcon(T.icon("close", 10, "#6f9a80"))
            rm.setFixedSize(18, 18)
            rm.setToolTip("Удалить задачу")
            rm.setStyleSheet("QPushButton { background: transparent; border: none; } QPushButton:hover { background: rgba(0,0,0,60); border-radius: 4px; }")
            rm.clicked.connect(lambda _=False, task=t: self._remove(task))
            row.addWidget(rm)
            self.rows.addLayout(row)
        done = sum(1 for t in self.tasks if t.get("done"))
        self.count.setText(f"{done} из {len(self.tasks)}" if self.tasks else "")

    @staticmethod
    def _style(cb: QCheckBox):
        f = cb.font()
        f.setStrikeOut(cb.isChecked())
        cb.setFont(f)
        cb.setStyleSheet(f"QCheckBox {{ color: {'#6f9a80' if cb.isChecked() else '#cdeedb'}; font-size: 13px; }}")

    def _toggle(self, task, box, v):
        task["done"] = v
        self._style(box)
        done = sum(1 for t in self.tasks if t.get("done"))
        self.count.setText(f"{done} из {len(self.tasks)}")
        self.changed.emit()

    def _add(self):
        text = self.input.text().strip()
        if not text:
            return
        self.tasks.append({"id": uuid.uuid4().hex[:8], "text": text, "done": False})
        self.input.clear()
        self.render_rows()
        self.changed.emit()

    def _remove(self, task):
        self.tasks.remove(task)
        self.render_rows()
        self.changed.emit()


class ImageStrip(QFrame):
    """Лента картинок, в которую можно кидать файлы и вставлять Ctrl+V."""
    imported = Signal(object, list)   # (лента, новые файлы)
    hovered = Signal(object)

    H = 112

    def __init__(self, kind: str, title: str, icon_name: str, empty_hint: str):
        super().__init__()
        self.kind = kind
        self.target: Path | None = None
        self.empty_hint = empty_hint
        self.setAcceptDrops(True)
        self._style(False)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(ico(icon_name, 13, C["muted"]))
        head.addWidget(lbl(title, C["muted"], 12))
        self.count = lbl("", C["dim"], 11)
        head.addWidget(self.count)
        head.addStretch(1)
        head.addWidget(lbl("перетащи сюда или Ctrl+V", C["dim"], 11))
        self.paste_btn = btn("Вставить", "paste", flat=True, icon_px=12, tip="Вставить картинку из буфера обмена (Ctrl+V)")
        self.paste_btn.clicked.connect(self.paste)
        self.add_btn = btn("Файлы", "add", flat=True, icon_px=12, tip="Выбрать картинки на компе")
        self.add_btn.clicked.connect(self.pick)
        self.folder_btn = btn("", "folder_open", flat=True, icon_px=12, tip="Открыть папку")
        self.folder_btn.clicked.connect(lambda: self.target and open_path(self.target))
        for b in (self.paste_btn, self.add_btn, self.folder_btn):
            head.addWidget(b)
        v.addLayout(head)
        w = QWidget()
        self.row = QHBoxLayout(w)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(6)
        s = QScrollArea()
        s.setWidget(w)
        s.setWidgetResizable(True)
        s.setFixedHeight(self.H + 6)
        s.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(s)

    def _style(self, active):
        border = f"2px dashed {C['accent']}" if active else f"1px solid {C['border']}"
        styled(self, "strip", f"background: {C['accent_soft'] if active else C['card']}; border: {border}; border-radius: 10px;")

    def set_files(self, target: Path, files: list[Path], on_menu, on_remove, on_send=None):
        self.target = target
        clear_layout(self.row)
        self.count.setText(str(len(files)) if files else "")
        for path in reversed(files):  # свежие слева
            c = RemovableCover(self.H, self.H, 8, send=on_send is not None)
            c.set_pixmap(load_pixmap(path, 300))
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.setToolTip(f"{path.name}\nклик: открыть · крестик: удалить · правый клик: меню"
                         + (" · «В Блендер»: закинуть в сцену" if on_send else ""))
            c.clicked.connect(lambda p=path: open_path(p))
            c.remove_requested.connect(lambda p=path: on_remove(p))
            if on_send is not None:
                c.send_requested.connect(lambda p=path: on_send(p))
            c.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            c.customContextMenuRequested.connect(lambda _pos, p=path, w=c: on_menu(p, w))
            self.row.addWidget(c)
        add = QPushButton()
        add.setIcon(T.icon("add", 20, C["accent_light"]))
        add.setFixedSize(self.H if files else 230, self.H)
        if not files:
            add.setText("  " + self.empty_hint)
        add.setToolTip("Добавить картинки")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px dashed #3a6b4f; border-radius: 8px; color: {C['dim']}; font-size: 12px; }}"
                          f"QPushButton:hover {{ background: {C['accent_soft']}; }}")
        add.clicked.connect(self.pick)
        self.row.addWidget(add)
        self.row.addStretch(1)

    def pick(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Картинки", "", "Картинки (*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff)")
        if files and self.target:
            added = []
            for f in files:
                dst = unique_path(self.target, Path(f).name)
                shutil.copy2(f, dst)
                added.append(dst)
            self.imported.emit(self, added)

    def paste(self):
        if not self.target:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            added, errors = paste_into(self.target, "реф" if self.kind == "refs" else "скрин")
        finally:
            QApplication.restoreOverrideCursor()
        if added:
            self.imported.emit(self, added)
        else:
            QMessageBox.information(self, "Вставить", (errors or ["нечего вставлять"])[0].capitalize() +
                                    ".\n\nСкопируй картинку (в браузере: правый клик → Копировать картинку) "
                                    "или сделай скриншот Win+Shift+S.")

    def drop_mime(self, md):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            added, errors = import_mime(md, self.target, "реф" if self.kind == "refs" else "картинка")
        finally:
            QApplication.restoreOverrideCursor()
        if added:
            self.imported.emit(self, added)
        elif errors:
            QMessageBox.warning(self, "Не добавилось", "\n".join(errors[:5]))

    def enterEvent(self, e):
        self.hovered.emit(self)
        super().enterEvent(e)

    def dragEnterEvent(self, e):
        if self.target and has_images(e.mimeData()):
            self._style(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._style(False)

    def dropEvent(self, e):
        self._style(False)
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda md=_copy_mime(e.mimeData()): self.drop_mime(md))


def project_hints(p) -> tuple[list[dict], int]:
    """Что в проекте осталось пустым. Возвращает (подсказки, сколько всего пунктов проверяли).
    Подсказка: key, icon, text, sub, button, important."""
    idea = p.data.get("idea") or {}
    status = p.status
    checks = []  # (пусто?, подсказка)

    def add(empty, key, icon, text, sub, button, important=False):
        checks.append((empty, dict(key=key, icon=icon, text=text, sub=sub, button=button, important=important)))

    add(not (idea.get("logline") or "").strip() and not (idea.get("description") or "").strip(),
        "desc", "edit", "Рекомендуется добавить описание",
        "О чём проект и какое настроение: так мысль не потеряется", "Описать", True)
    if status != "done":
        add(not p.refs(), "refs", "image", "Рекомендуется добавить референсы",
            "Перетащи картинки в ленту или нажми Ctrl+V", "Добавить", True)
    if status == "active":
        add(not p.blend_exists(), "blend", "link", "Рекомендуется привязать файл Блендера",
            "Тогда заработают учёт времени, статистика и рендеры", "Привязать", True)
        add(not (p.data.get("tasks") or []), "tasks", "list", "Рекомендуется записать задачи",
            "Пара пунктов на текущий этап, чтобы видеть, что дальше", "Записать")
        add(not p.photos(), "photos", "photo", "Рекомендуется добавить скриншоты процесса",
            "Win+Shift+S, потом Ctrl+V над лентой «Фото»", "Добавить")
    if status == "done":
        add(not p.render_files(), "renders", "video", "Рекомендуется добавить готовые рендеры",
            "Финальные картинки или видео проекта", "Добавить", True)
    add(p.cover_path() is None, "cover", "photo", "Рекомендуется поставить обложку",
        "Чтобы проект узнавался на «Главной» и в папках", "Обложка")
    add(not (p.data.get("tags") or []), "tags", "tag", "Рекомендуется добавить теги",
        "По ним удобно искать и фильтровать", "Теги")
    if status == "active":
        add(not p.data.get("deadline"), "deadline", "calendar", "Можно поставить дедлайн",
            "Необязательно, но так видно, сколько осталось", "Дедлайн")

    off = set(p.data.get("hints_off") or [])
    checks = [(e, h) for e, h in checks if h["key"] not in off]
    hints = [h for e, h in checks if e]
    hints.sort(key=lambda h: not h["important"])
    return hints, len(checks)


class HintsCard(QFrame):
    """«Что стоит добавить»: подсветка пустых разделов проекта."""
    action = Signal(str)    # ключ подсказки
    dismiss = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("hints")
        self.setStyleSheet("QFrame#hints { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #2a2a12, stop:0.35 #1b2616,"
                           " stop:1 #15231b); border: 1px solid #4a4a1c; border-radius: 12px; }")
        self._keys = None
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(ico("bulb", 15, "#f0d264"))
        head.addWidget(lbl("Что стоит добавить", "#f0d264", 14))
        head.addStretch(1)
        self.counter = lbl("", "#b9b98a", 12)
        head.addWidget(self.counter)
        self.bar = Bar("#f0d264", 5)
        self.bar.setFixedWidth(110)
        head.addWidget(self.bar, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addLayout(head)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(6)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        v.addLayout(self.grid)

    def set_hints(self, hints: list[dict], total: int):
        keys = tuple(h["key"] for h in hints) + (total,)
        if keys == self._keys:
            return
        self._keys = keys
        clear_layout(self.grid)
        done = total - len(hints)
        self.counter.setText(f"заполнено {done} из {total}")
        self.bar.set_value(done / total if total else 1)
        for i, h in enumerate(hints):
            self.grid.addWidget(self._row(h), i // 2, i % 2)
        self.setVisible(bool(hints))

    def _row(self, h):
        imp = h["important"]
        row = ClickFrame()
        row.setObjectName("hint")
        row.setAttribute(Qt.WidgetAttribute.WA_Hover)
        accent = "#f0d264" if imp else "#8fc4a4"
        row.setStyleSheet(f"QFrame#hint {{ background: rgba(8,16,11,120); border: 1px solid {'#5a5320' if imp else '#24402f'};"
                          f" border-left: 3px solid {accent}; border-radius: 8px; }}"
                          f"QFrame#hint:hover {{ background: rgba(20,40,28,200); }}")
        row.setToolTip("Нажми, чтобы перейти к этому разделу")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(10, 7, 6, 7)
        lay.setSpacing(10)
        lay.addWidget(ico(h["icon"], 16, accent), 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(lbl(h["text"], C["bright"] if imp else C["text"], 13))
        sub = lbl(h["sub"], C["muted"], 11, wrap=True)
        col.addWidget(sub)
        lay.addLayout(col, 1)
        b = QPushButton(h["button"])
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(f"QPushButton {{ background: {'#4a4416' if imp else '#1d3a2a'}; color: {accent}; border: none;"
                        f" border-radius: 7px; padding: 4px 12px; font-size: 12px; }}"
                        f"QPushButton:hover {{ background: {'#5e5719' if imp else '#285039'}; }}")
        b.clicked.connect(lambda _=False, k=h["key"]: self.action.emit(k))
        lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        x = QPushButton()
        x.setIcon(T.icon("close", 10, C["dim"]))
        x.setFixedSize(22, 22)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setToolTip("Не напоминать про это в этом проекте")
        x.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 11px; }"
                        "QPushButton:hover { background: rgba(255,255,255,20); }")
        x.clicked.connect(lambda _=False, k=h["key"]: self.dismiss.emit(k))
        lay.addWidget(x, 0, Qt.AlignmentFlag.AlignTop)
        row.clicked.connect(lambda k=h["key"]: self.action.emit("go:" + k))
        return row


def flash_widget(w: QWidget, color=None):
    """Подсветить раздел рамкой на пару секунд."""
    o = QFrame(w)
    o.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    o.setStyleSheet(f"background: rgba(240,210,100,28); border: 2px solid {color or '#f0d264'}; border-radius: 10px;")
    o.setGeometry(w.rect())
    o.show()
    o.raise_()
    QTimer.singleShot(1800, o.deleteLater)


class CoverPicker(QDialog):
    """Выбрать обложку из того, что уже есть в проекте: рендеры, фото, референсы."""

    def __init__(self, parent, project):
        super().__init__(parent)
        self.setWindowTitle("Обложка из проекта")
        self.resize(760, 520)
        self.chosen = None
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        v.addWidget(lbl("Нажми на картинку, чтобы сделать её обложкой", C["muted"], 13))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        scroll.setWidget(body)
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(8)
        renders = [f for f in project.render_files() if f.suffix.lower() in QT_IMAGE_EXT]
        groups = (("Готовые рендеры", renders), ("Фото и скриншоты", project.photos()), ("Референсы", project.refs()))
        empty = True
        for title, files in groups:
            if not files:
                continue
            empty = False
            bv.addWidget(lbl(f"{title} · {len(files)}", C["accent_light"], 13))
            holder = QWidget()
            flow = FlowLayout(holder, spacing=8)
            for path in reversed(files[-60:]):
                c = Cover(160, 100, 7)
                c.set_pixmap(load_pixmap(path, 320))
                c.setCursor(Qt.CursorShape.PointingHandCursor)
                c.setToolTip(path.name)
                c.clicked.connect(lambda p=path: self._pick(p))
                flow.addWidget(c)
            bv.addWidget(holder)
        if empty:
            bv.addWidget(lbl("В проекте пока нет картинок. Перетащи картинку прямо на обложку или нажми Ctrl+V.",
                             C["dim"], 13, wrap=True))
        bv.addStretch(1)
        v.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = btn("Отмена")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        v.addLayout(row)

    def _pick(self, path):
        self.chosen = path
        self.accept()


class ProjectPage(QWidget):
    back_requested = Signal()
    launch_requested = Signal(object)
    trash_requested = Signal(object)
    storage_requested = Signal(object)  # путь, который открыть в хранилище
    start_requested = Signal(object)    # идею — в работу
    link_requested = Signal(object)     # связать этот проект с другими
    linked_opened = Signal(object)      # перейти в связанный проект
    unlink_requested = Signal(object, object)
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = None
        self._data_ref = None
        self._sig = None
        self.all_projects = list  # главное окно подставит свой список проектов
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(600)
        self.save_timer.timeout.connect(self._save_now)
        self.setAcceptDrops(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        self.scroll = scroll
        content = QWidget()
        scroll.setWidget(content)
        v = QVBoxLayout(content)
        v.setContentsMargins(22, 14, 22, 22)
        v.setSpacing(14)

        # назад
        top = QHBoxLayout()
        self.back_btn = btn("В работе", "back", flat=True)
        self.back_btn.clicked.connect(self.back_requested)
        top.addWidget(self.back_btn)
        top.addStretch(1)
        v.addLayout(top)

        # обложка
        self.banner = Banner()
        self.banner.dropped.connect(self._cover_from_mime)
        self.banner.cover_btn.clicked.connect(self._cover_menu)
        self.banner.hovered.connect(self._banner_hover)
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(16, 16, 14, 14)
        bl.setSpacing(14)
        left = QHBoxLayout()
        left.setSpacing(14)
        self.ring = ProgressRing(66)
        left.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignBottom)
        namebox = QVBoxLayout()
        namebox.setSpacing(4)
        namebox.addStretch(1)
        self.name_edit = QLineEdit()
        self.name_edit.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: 1px solid transparent; color: {C['bright']};"
            f" font-size: 24px; padding: 0 4px; }} QLineEdit:hover {{ border-color: rgba(127,224,168,60); }}"
            f" QLineEdit:focus {{ border-color: {C['accent']}; background: rgba(8,16,11,150); }}")
        self.name_edit.setToolTip("Нажми, чтобы переименовать")
        self.name_edit.editingFinished.connect(self._rename)
        namebox.addWidget(self.name_edit)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(5)
        self.chips.setContentsMargins(4, 0, 0, 0)
        namebox.addLayout(self.chips)
        left.addLayout(namebox, 1)
        bl.addLayout(left, 1)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.open_btn = btn("Открыть в Блендере", "play", accent=True)
        self.open_btn.clicked.connect(lambda: self.launch_requested.emit(self.project))
        idea_btn = btn("Идея", "bulb")
        idea_btn.clicked.connect(self.edit_idea)
        self.more_btn = btn("", "more", tip="Ещё")
        self.more_btn.clicked.connect(self._more_menu)
        for b in (self.open_btn, idea_btn, self.more_btn):
            actions.addWidget(b, 0, Qt.AlignmentFlag.AlignBottom)
        bl.addLayout(actions)
        v.addWidget(self.banner)

        # это пока идея: большая кнопка «Начать работу»
        self.start_box = QFrame()
        self.start_box.setObjectName("startbox")
        self.start_box.setStyleSheet(
            "QFrame#startbox { border: 1px solid #3d5a1c; border-radius: 14px;"
            " background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #24331a, stop:0.6 #18291e, stop:1 #12241c); }")
        sb = QHBoxLayout(self.start_box)
        sb.setContentsMargins(20, 16, 20, 16)
        sb.setSpacing(16)
        bulb_big = styled(QFrame(), "bulbbig", "background: #34461c; border-radius: 22px;")
        bulb_big.setFixedSize(44, 44)
        bbl = QVBoxLayout(bulb_big)
        bbl.setContentsMargins(0, 0, 0, 0)
        bbl.addWidget(ico("bulb", 22, "#e3f07a"), 0, Qt.AlignmentFlag.AlignCenter)
        sb.addWidget(bulb_big)
        stext = QVBoxLayout()
        stext.setSpacing(3)
        stext.addWidget(lbl("Это пока идея", "#e3f07a", 16))
        stext.addWidget(lbl("Готов взяться? Проект переедет в «В работе»: появятся этапы, учёт времени "
                            "и папка с рендерами на рабочем столе.", C["muted"], 13, wrap=True))
        sb.addLayout(stext, 1)
        self.start_btn = StartButton("Начать работу", "big")
        self.start_btn.clicked.connect(lambda: self.project and self.start_requested.emit(self.project))
        sb.addWidget(self.start_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addWidget(self.start_box)

        # карточка идеи
        self.idea_card = ClickFrame()
        styled(self.idea_card, "idea", f"background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 10px;")
        il = QHBoxLayout(self.idea_card)
        il.setContentsMargins(12, 10, 12, 10)
        il.setSpacing(12)
        bulb = styled(QFrame(), "bulb", f"background: {C['accent_dark']}; border-radius: 8px;")
        bulb.setFixedSize(34, 34)
        bll = QVBoxLayout(bulb)
        bll.setContentsMargins(0, 0, 0, 0)
        bll.addWidget(ico("bulb", 17, "#b8f5d0"), 0, Qt.AlignmentFlag.AlignCenter)
        il.addWidget(bulb, 0, Qt.AlignmentFlag.AlignTop)
        itext = QVBoxLayout()
        itext.setSpacing(2)
        itext.addWidget(lbl("Идея проекта", C["accent_light"], 12))
        self.idea_line = lbl("", C["text"], 14, wrap=True)
        itext.addWidget(self.idea_line)
        self.idea_desc = lbl("", C["soft"], 13, wrap=True)
        self.idea_desc.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        itext.addWidget(self.idea_desc)
        self.idea_meta = lbl("", C["muted"], 12, wrap=True)
        itext.addWidget(self.idea_meta)
        il.addLayout(itext, 1)
        il.addWidget(ico("edit", 15, C["dim"]), 0, Qt.AlignmentFlag.AlignTop)
        self.idea_card.clicked.connect(self.edit_idea)
        v.addWidget(self.idea_card)

        # что осталось пустым
        self.hints = HintsCard()
        self.hints.action.connect(self._hint_action)
        self.hints.dismiss.connect(self._hint_dismiss)
        v.addWidget(self.hints)

        # связанные проекты
        self.links_card = LinksCard()
        self.links_card.link_clicked.connect(lambda: self.link_requested.emit(self.project))
        self.links_card.open_clicked.connect(self.linked_opened)
        self.links_card.launch_clicked.connect(self.launch_requested)
        self.links_card.unlink_clicked.connect(lambda q: self.unlink_requested.emit(self.project, q))
        v.addWidget(self.links_card)

        # рендер сейчас
        self.render_box = styled(QFrame(), "render", f"background: #1e2a12; border: 1px solid #3a4a1a; border-radius: 10px;")
        rl = QVBoxLayout(self.render_box)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(6)
        rh = QHBoxLayout()
        rh.addWidget(ico("camera", 15, C["render"]))
        self.render_title = lbl("Рендер", C["render"], 13)
        rh.addWidget(self.render_title)
        rh.addStretch(1)
        self.render_info = lbl("", "#dfe9b0", 12)
        rh.addWidget(self.render_info)
        rl.addLayout(rh)
        self.render_bar = Bar(C["render"], 7)
        rl.addWidget(self.render_bar)
        v.addWidget(self.render_box)

        # этапы
        sh = QHBoxLayout()
        self.stage_label = lbl("", C["muted"], 12)
        sh.addWidget(self.stage_label)
        sh.addStretch(1)
        edit_st = btn("Изменить этапы", "edit", flat=True, icon_px=12)
        edit_st.clicked.connect(self._edit_stages)
        sh.addWidget(edit_st)
        self.done_btn = btn("Завершить проект", "trophy", icon_px=13, tip="Проект закончен: перенести в «Завершённые»")
        self.done_btn.clicked.connect(self._finish)
        sh.addWidget(self.done_btn)
        v.addLayout(sh)
        self.stages_row = QHBoxLayout()
        self.stages_row.setSpacing(5)
        v.addLayout(self.stages_row)

        # статистика
        stats = QHBoxLayout()
        stats.setSpacing(8)
        self.st_time = StatTile("clock", "Время")
        self.st_polys = StatTile("shapes", "Полигоны")
        self.st_versions = StatTile("versions", "Версии")
        self.st_missing = StatTile("warning", "Текстуры")
        for s in (self.st_time, self.st_polys, self.st_versions, self.st_missing):
            stats.addWidget(s, 1)
        v.addLayout(stats)

        # стикеры + задачи | активность
        mid = QHBoxLayout()
        mid.setSpacing(12)
        notes_col = QVBoxLayout()
        notes_col.setSpacing(8)
        nh = QHBoxLayout()
        nh.addWidget(section_title("Заметки", "note"), 1)
        add_note = btn("Стикер", "add", flat=True, icon_px=12)
        add_note.clicked.connect(self._add_note)
        nh.addWidget(add_note)
        notes_col.addLayout(nh)
        self.notes_grid = QGridLayout()
        self.notes_grid.setSpacing(8)
        notes_col.addLayout(self.notes_grid)
        self.tasks_holder = QVBoxLayout()
        notes_col.addLayout(self.tasks_holder)
        notes_col.addStretch(1)
        mid.addLayout(notes_col, 3)

        self.activity = styled(QFrame(), "act", f"background: {C['card']}; border-radius: 10px;")
        al = QVBoxLayout(self.activity)
        al.setContentsMargins(12, 10, 12, 12)
        al.setSpacing(8)
        al.addWidget(section_title("Активность", "history"))
        self.activity_rows = QVBoxLayout()
        self.activity_rows.setSpacing(8)
        al.addLayout(self.activity_rows)
        al.addStretch(1)
        self.activity.setMinimumWidth(230)
        mid.addWidget(self.activity, 2)
        v.addLayout(mid)

        # референсы и фото: кидай файлы, картинки из браузера, Ctrl+V
        self.refs_strip = ImageStrip("refs", "Референсы", "image", "Перетащи референсы сюда")
        self.photos_strip = ImageStrip("photos", "Фото и скриншоты", "photo", "Скриншоты процесса сюда")
        self.paste_target = self.refs_strip
        for s in (self.refs_strip, self.photos_strip):
            s.imported.connect(self._imported)
            s.hovered.connect(lambda s: setattr(self, "paste_target", s))
            v.addWidget(s)
        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        paste.activated.connect(self._paste)

        # пробные рендеры («просто глянуть» на ранних этапах)
        thh = QHBoxLayout()
        thh.addWidget(section_title("Пробные рендеры", "photo"), 1)
        self.test_info = lbl("", C["muted"], 12)
        thh.addWidget(self.test_info)
        open_t = btn("В хранилище", "storage", flat=True, icon_px=12)
        open_t.clicked.connect(lambda: self.storage_requested.emit(self.project.test_dir))
        thh.addWidget(open_t)
        self.test_head = QWidget()
        self.test_head.setLayout(thh)
        thh.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.test_head)
        self.test_film = styled(QFrame(), "tfilm", "background: #0a1220; border-radius: 8px;")
        tfl = QVBoxLayout(self.test_film)
        tfl.setContentsMargins(6, 6, 6, 6)
        self.test_row, test_scroll = self._strip(96)
        tfl.addWidget(test_scroll)
        v.addWidget(self.test_film)

        # рендеры
        rhh = QHBoxLayout()
        rhh.addWidget(section_title("Готовые рендеры", "video"), 1)
        self.renders_info = lbl("", C["muted"], 12)
        rhh.addWidget(self.renders_info)
        add_r = btn("Добавить", "add", flat=True, icon_px=12)
        add_r.clicked.connect(self._add_renders)
        open_r = btn("В хранилище", "storage", flat=True, icon_px=12)
        open_r.clicked.connect(lambda: self.storage_requested.emit(self.project.renders_dir))
        rhh.addWidget(add_r)
        rhh.addWidget(open_r)
        v.addLayout(rhh)
        self.frames_box = styled(ClickFrame(), "frames", f"background: #1e2a12; border: 1px solid #3a4a1a; border-radius: 9px;")
        fbl = QHBoxLayout(self.frames_box)
        fbl.setContentsMargins(12, 8, 10, 8)
        fbl.addWidget(ico("clock", 15, C["render"]))
        self.frames_text = lbl("", "#dfe9b0", 12)
        fbl.addWidget(self.frames_text, 1)
        fb = btn("Собрать видео / удалить", "build", flat=True, icon_px=12)
        fb.clicked.connect(lambda: self.storage_requested.emit(self.project.frames_dir))
        fbl.addWidget(fb)
        self.frames_box.clicked.connect(lambda: self.storage_requested.emit(self.project.frames_dir))
        self.frames_box.setToolTip("Временные кадры анимации лежат в Хранилище → Временные кадры")
        v.addWidget(self.frames_box)
        film = styled(QFrame(), "film", "background: #08100b; border-radius: 8px;")
        self.film = film
        fl = QVBoxLayout(film)
        fl.setContentsMargins(6, 6, 6, 6)
        self.renders_row, renders_scroll = self._strip(108)
        fl.addWidget(renders_scroll)
        v.addWidget(film)

        # видео с компа: лежат где лежали, в проекте только ссылка
        self.videos = VideoStrip()
        self.videos.changed.connect(self._videos_changed)
        v.addWidget(self.videos)
        v.addStretch(1)

    @staticmethod
    def _strip(height):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        s = QScrollArea()
        s.setWidget(w)
        s.setWidgetResizable(True)
        s.setFixedHeight(height)
        s.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return row, s

    # ------------------------------------------------------------ загрузка

    def load(self, project):
        self._flush()
        if project is not self.project:
            self.scroll.verticalScrollBar().setValue(0)  # другой проект — с начала страницы
        self.project = project
        self.back_btn.setText(STATUS_TITLES.get(project.status, "Назад"))
        self.name_edit.setText(project.name)
        self.render_all()

    def render_all(self):
        p = self.project
        self.banner.set_pixmap(project_cover(p, 1200))
        self.start_box.setVisible(p.status == "idea")
        self._fill_chips()
        self._fill_idea()
        self._fill_stages()
        self._fill_notes()
        self._fill_activity()
        self._fill_photos()
        self.videos.set_project(p)
        self.refresh_live(force=True)

    def refresh_live(self, force=False):
        """Вызывается каждые пару секунд: данные от аддона и файлы рендера."""
        p = self.project
        if p is None:
            return
        if not force and not self.save_timer.isActive() and (p.changed_on_disk() or p.data is not self._data_ref):
            if p.changed_on_disk():
                p.reload()
            self.name_edit.setText(p.name)
            self.render_all()
            return
        self._data_ref = p.data
        self.videos.tick()
        self.links_card.set_items(links.linked(p, self.all_projects()))
        self.ring.set_value(p.progress())
        has_blend = p.blend_exists()
        self.open_btn.setText("Открыть в Блендере" if has_blend else "Привязать .blend")

        r = p.render_state()
        if r.get("active"):
            self.render_box.show()
            total = max(1, int(r.get("frame_end", 1)) - int(r.get("frame_start", 1)) + 1)
            done = int(r.get("frames_done", 0))
            elapsed = time.time() - float(r.get("started", time.time()))
            if done and total > 1:
                eta = elapsed / done * (total - done)
                self.render_title.setText(f"Рендер идёт · кадр {done} из {total}")
                self.render_info.setText(f"осталось ~{fmt_duration(eta)}" if eta >= 60 else "почти готово")
                self.render_bar.set_value(done / total)
            else:
                self.render_title.setText("Рендер идёт…")
                self.render_info.setText(fmt_duration(elapsed))
                self.render_bar.set_value(0, busy=True)
        elif r.get("finished") and time.time() - float(r["finished"]) < 3600 * 3 and not r.get("cancelled"):
            self.render_box.show()
            dur = float(r["finished"]) - float(r.get("started", r["finished"]))
            frames = int(r.get("frames_done", 0))
            self.render_title.setText("Рендер завершён")
            self.render_info.setText(f"{frames} {plural(frames, 'кадр', 'кадра', 'кадров')} за {fmt_duration(dur)} · {fmt_ts_epoch(r['finished'])}")
            self.render_bar.set_value(1)
        else:
            self.render_box.hide()

        st = p.stats()
        today = p.time_on(date.today())
        self.st_time.set(fmt_duration(p.time_total()), tip=f"Сегодня: {fmt_duration(today)}")
        polys = st.get("polygons")
        self.st_polys.set(_short_num(polys) if polys is not None else "—",
                          tip=f"Объектов: {st.get('objects', '—')}" if st else "Появится после сохранения файла в Блендере с аддоном")
        self.st_versions.set(str(st.get("versions", "—")) if st else "—",
                             tip=f"Размер файла: {fmt_size(st['file_size'])}" if st.get("file_size") else "")
        missing = st.get("missing_images") or []
        if st:
            self.st_missing.set(f"{len(missing)} нет" if missing else "все на месте", warn=bool(missing),
                                tip="\n".join(missing[:20]))
        else:
            self.st_missing.set("—")

        sig = self._renders_signature()
        if force or sig != self._sig:
            self._sig = sig
            self._fill_renders()
            self._fill_hints()  # появились рендеры или обложка

    def _renders_signature(self):
        try:
            files = self.project.render_files()
            frames = self.project.frame_files()
            tests = self.project.test_files()
            return (len(files), files.newest, files.size, len(frames), frames.newest,
                    len(tests), tests[0].stat().st_mtime if tests else 0, self.project.renders_are_test())
        except OSError:
            return None

    # ------------------------------------------------------------ части

    def _fill_chips(self):
        clear_layout(self.chips)
        p = self.project
        for t in p.data.get("tags") or []:
            bg, fg = T.tag_color(t)
            self.chips.addWidget(chip(t, bg, fg))
        if p.data.get("deadline"):
            try:
                d = date.fromisoformat(p.data["deadline"])
                left = (d - date.today()).days
                text = f"до {d:%d.%m}" + (f" · {left} дн." if left >= 0 else " · просрочен")
                self.chips.addWidget(chip(text, "#3a3a14", "#e3e07a", "calendar"))
            except ValueError:
                pass
        if p.blend_path:
            name = p.blend_path.replace("\\", "/").split("/")[-1]
            c = QPushButton(f" {name}  ▾")
            c.setIcon(T.icon("link", 11, C["muted"] if p.blend_exists() else C["danger"]))
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.setToolTip(p.blend_path + ("" if p.blend_exists() else "\nФайл не найден") +
                         "\n\nКлик: открыть, показать в папке, привязать другой или отвязать")
            c.setStyleSheet(f"QPushButton {{ background: #132a1e; color: {C['muted']}; border: none; border-radius: 9px;"
                            " padding: 1px 9px; font-size: 11px; } QPushButton:hover { background: #1c3d2b; color: #cdeedb; }")
            c.clicked.connect(lambda _=False, b=c: self._blend_menu(b))
            self.chips.addWidget(c)
        desk = desktop_link.current(p)
        if desk is not None:
            d = QPushButton(" Рабочий стол")
            d.setIcon(T.icon("folder_open", 11, "#b8f5d0"))
            d.setCursor(Qt.CursorShape.PointingHandCursor)
            d.setToolTip(f"Папка проекта на рабочем столе:\n{desk}\nТам те же «Готовые рендеры» и «Временные кадры», что в Хранилище.")
            d.setStyleSheet("QPushButton { background: #17402a; color: #b8f5d0; border: none; border-radius: 9px;"
                            " padding: 1px 9px; font-size: 11px; } QPushButton:hover { background: #1f5a3a; }")
            d.clicked.connect(lambda: open_path(desk))
            self.chips.addWidget(d)
        self.chips.addStretch(1)

    def _fill_idea(self):
        idea = self.project.data["idea"]
        line = idea.get("logline") or ""
        desc = (idea.get("description") or "").strip()
        self.idea_line.setText(line or ("" if desc else "Опиши идею проекта: о чём он, какое настроение, что хочешь прокачать"))
        self.idea_line.setVisible(bool(line) or not desc)
        self.idea_line.setStyleSheet(f"color: {C['bright'] if line else C['dim']}; font-size: 15px;")
        if len(desc) > 700:
            desc = desc[:700].rsplit(" ", 1)[0] + "… (полностью: клик)"
        self.idea_desc.setText(desc)
        self.idea_desc.setVisible(bool(desc))
        meta = []
        if idea.get("moods"):
            meta.append(" · ".join(idea["moods"]))
        if idea.get("goal"):
            meta.append(f"прокачать: {idea['goal']}")
        self.idea_meta.setText("   |   ".join(meta))
        self.idea_meta.setVisible(bool(meta))

    def _fill_stages(self):
        clear_layout(self.stages_row)
        p = self.project
        done_all = p.status == "done"
        for i, name in enumerate(p.stages):
            state = "done" if done_all or i < p.stage else "cur" if i == p.stage else "todo"
            tile = StageTile(i, name, state)
            tile.clicked.connect(lambda i=i: self._set_stage(i))
            self.stages_row.addWidget(tile, 1)
        self.stage_label.setText("Готово, все этапы пройдены" if done_all
                                 else f"Этап {p.stage + 1} из {len(p.stages)} · {p.stage_name}")
        self.done_btn.setVisible(p.status == "active")
        last = p.stage >= len(p.stages) - 1  # на последнем этапе кнопка яркая
        if self.done_btn.property("accent") != ("true" if last else None):
            self.done_btn.setProperty("accent", "true" if last else None)
            self.done_btn.setIcon(T.icon("trophy", 13, C["on_accent"] if last else C["soft"]))
            self.done_btn.style().unpolish(self.done_btn)
            self.done_btn.style().polish(self.done_btn)

    def _finish(self):
        p = self.project
        if QMessageBox.question(self, "Завершить проект", f"Проект «{p.name}» закончен?\n\n"
                                "Он переедет в «Завершённые». Вернуть в работу можно через меню ⋯.") \
                == QMessageBox.StandardButton.Yes:
            self._move("done")

    def _fill_notes(self):
        clear_layout(self.notes_grid)
        notes = self.project.data.setdefault("notes", [])
        for i, note in enumerate(notes):
            s = Sticky(note)
            s.changed.connect(self.schedule_save)
            s.remove.connect(self._remove_note)
            self.notes_grid.addWidget(s, i // 2, i % 2, Qt.AlignmentFlag.AlignTop)
        if not notes:
            hint = lbl("Добавь стикер: идеи по ходу, цвета, что не забыть", C["dim"], 12)
            self.notes_grid.addWidget(hint, 0, 0, 1, 2)
        self.notes_grid.setColumnStretch(0, 1)
        self.notes_grid.setColumnStretch(1, 1)
        clear_layout(self.tasks_holder)
        tl = TaskList(self.project.data.setdefault("tasks", []))
        tl.changed.connect(self._tasks_changed)
        self.tasks_holder.addWidget(tl)
        self.task_list = tl

    def _fill_activity(self):
        clear_layout(self.activity_rows)
        items = (self.project.data.get("activity") or [])[:10]
        if not items:
            self.activity_rows.addWidget(lbl("Пока пусто", C["dim"], 12))
        for a in items:
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QFrame()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {T.ACTIVITY_COLORS.get(a.get('kind'), C['muted'])}; border-radius: 4px;")
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(lbl(a.get("text", ""), C["text"], 12, wrap=True))
            col.addWidget(lbl(fmt_ts(a.get("ts", "")), C["dim"], 11))
            row.addLayout(col, 1)
            self.activity_rows.addLayout(row)

    def _fill_photos(self):
        p = self.project
        self.refs_strip.set_files(p.refs_dir, p.refs(), self._photo_menu, self._discard, self._send_to_blender)
        self.photos_strip.set_files(p.photos_dir, p.photos(), self._photo_menu, self._discard)
        self._fill_hints()

    def _imported(self, strip, added):
        what = "референсов" if strip.kind == "refs" else "фото"
        self.project.log(f"Добавлено {what}: {len(added)}", "photo")
        self._commit(refresh_all=False)
        self._fill_photos()
        if not self.project.data.get("cover") and strip.kind == "photos":
            self.banner.set_pixmap(project_cover(self.project, 1200))

    def _videos_changed(self, text):
        if text:
            self.project.log(text, "render")
        self._commit(refresh_all=False)
        self.videos.set_project(self.project)
        self._fill_activity()

    # перетащили мимо лент: картинки кладём в референсы, видео прилепляем
    def dragEnterEvent(self, e):
        if self.project and (has_images(e.mimeData()) or video_files(e.mimeData())):
            e.acceptProposedAction()

    def dropEvent(self, e):
        e.acceptProposedAction()
        films = video_files(e.mimeData())
        if films:
            self.videos.add(films)
        if not has_images(e.mimeData()):
            return
        QTimer.singleShot(0, lambda md=_copy_mime(e.mimeData()): self.refs_strip.drop_mime(md))

    def _fill_frames(self):
        frames = self.project.frame_files()
        if not frames:
            self.frames_box.hide()
            return
        runs = frames.folders
        self.frames_text.setText(f"Временные кадры: {len(frames)} {plural(len(frames), 'кадр', 'кадра', 'кадров')}"
                                 f" · {fmt_size(frames.size)}" + (f" · {runs} {plural(runs, 'рендер', 'рендера', 'рендеров')}" if runs > 1 else "")
                                 + "  —  собери в видео и удали, чтобы не занимали место")
        self.frames_box.show()

    def _fill_tests(self):
        clear_layout(self.test_row)
        p = self.project
        files = p.test_files()
        early = p.renders_are_test()
        # раздел виден, пока проект на ранних этапах или там что-то лежит
        show_section = bool(files) or (early and p.status == "active")
        self.test_head.setVisible(show_section)
        self.test_film.setVisible(show_section)
        if not show_section:
            return
        if early:
            self.test_info.setText(f"сейчас этап «{p.stage_name}»: рендеры падают сюда")
        else:
            self.test_info.setText("с этапа рендера всё идёт в готовые")
        if not files:
            self.test_row.addWidget(lbl("Тут будут рендеры «просто глянуть»: пока делаешь текстуры, свет и т.п.,\n"
                                        "всё, что рендеришь в Блендере, попадает сюда по папкам этапов, а не в готовые.",
                                        C["dim"], 12))
            self.test_row.addStretch(1)
            return
        roots = p.places("test")
        items, runs_seen = [], set()
        for f in files:  # свежие первыми; кадры пробной анимации — одной плиткой на прогон
            depth = len(f.relative_to(next(r for r in roots if r in f.parents)).parts)
            if depth <= 2:
                items.append(("file", f))
            elif f.parent not in runs_seen:
                runs_seen.add(f.parent)
                items.append(("run", f.parent))
            if len(items) >= 16:
                break
        shown = 0
        for kind, f in items:
            if kind == "file":
                stage = f.parent.name.replace("_", " ") if f.parent not in roots else ""
                film = f.suffix.lower() in VIDEO_EXT
                c = self._video_cover(136, 84, f) if film else Cover(136, 84, 4, "image")
                if f.suffix.lower() in QT_IMAGE_EXT:
                    c.set_pixmap(load_pixmap(f, 300))
                c.caption = stage[:16]
                c.setToolTip(f"{stage} · {f.name}\nКлик: открыть · правый клик: в готовые, обложка, удалить")
                c.clicked.connect(lambda p=f: open_path(p))
                c.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                c.customContextMenuRequested.connect(lambda _pos, p=f, w=c: self._test_menu(p, w))
                shown += 1
            else:  # папка пробной анимации
                frames = sorted(x for x in f.iterdir() if x.suffix.lower() in QT_IMAGE_EXT)
                c = Cover(136, 84, 4, "video")
                if frames:
                    c.set_pixmap(load_pixmap(frames[0], 300))
                c.caption = f"▶ {len(frames)} кадр."
                c.setToolTip(f"Пробная анимация · {f.parent.name.replace('_', ' ')}\n"
                             "Клик: открыть в Хранилище (там можно собрать видео)")
                c.clicked.connect(lambda d=f: self.storage_requested.emit(d))
                shown += len(frames)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            self.test_row.addWidget(c)
        if len(files) > shown:
            more = QPushButton(f"все {len(files)}")
            more.setIcon(T.icon("folder_open", 16, C["soft"]))
            more.setFixedSize(84, 84)
            more.clicked.connect(lambda: self.storage_requested.emit(p.test_dir))
            self.test_row.addWidget(more)
        self.test_row.addStretch(1)
        size = 0
        for f in files:
            try:
                size += f.stat().st_size
            except OSError:
                pass
        self.test_info.setText(self.test_info.text() + f"  ·  {len(files)} {plural(len(files), 'файл', 'файла', 'файлов')}"
                               f" · {fmt_size(size)}")

    def _test_menu(self, path, w):
        m = QMenu(self)
        m.addAction(T.icon("play", 14), "Открыть", lambda: open_path(path))
        m.addAction(T.icon("movie", 14), "Перенести в «Готовые рендеры»", lambda: self._promote(path))
        if path.suffix.lower() in QT_IMAGE_EXT:
            m.addAction(T.icon("photo", 14), "Сделать обложкой", lambda: self._set_cover(path))
        m.addAction(T.icon("folder_open", 14), "Показать в папке", lambda: reveal_file(path))
        m.addSeparator()
        m.addAction(T.icon("delete", 14, C["danger"]), "Удалить (в Корзину)", lambda: self._delete_test(path))
        m.exec(w.mapToGlobal(w.rect().center()))

    def _promote(self, path):
        try:
            dst = self.project.promote_render(path)
        except OSError as e:
            QMessageBox.warning(self, "Перенести", f"Не получилось перенести:\n{e}")
            return
        self.project.log(f"Пробный рендер → готовые: {dst.name}", "photo")
        self._commit(refresh_all=False)
        self._sig = None
        self.refresh_live(force=True)
        self._fill_activity()

    def _delete_test(self, path):
        if not move_to_recycle_bin(path):
            QMessageBox.warning(self, "Удалить", "Не получилось убрать файл в Корзину.")
            return
        self._sig = None
        self.refresh_live(force=True)

    def _video_cover(self, w, h, path):
        """Плитка ролика: кадр из видео и кнопка, которая одним кликом убирает файл в Корзину Windows."""
        c = RemovableCover(w, h, 4, "video", always=True)
        c.del_btn.setToolTip("Удалить видео (уйдёт в Корзину Windows)")
        c.remove_requested.connect(lambda: self._delete_video(path))
        show_frame(c, path)
        return c

    def _delete_video(self, path):
        if path.exists() and not move_to_recycle_bin(path):
            QMessageBox.warning(self, "Удалить", "Не получилось убрать видео в Корзину. Может, оно сейчас открыто в плеере.")
            return
        self.project.log(f"Видео удалено в Корзину: {path.name}", "render")
        self._commit(refresh_all=False)
        self._sig = None
        self.refresh_live(force=True)
        self._fill_activity()

    def _fill_renders(self):
        self._fill_tests()
        clear_layout(self.renders_row)
        self._fill_frames()
        files = self.project.render_files()
        self.renders_info.setText(f"{len(files)} {plural(len(files), 'файл', 'файла', 'файлов')} · {fmt_size(files.size)}" if files else "")
        if not files:
            self.renders_row.addWidget(lbl("Здесь появятся готовые рендеры и видео. С аддоном Блендер сохраняет кадры F12 сюда сам,\n"
                                           "а кадры анимации копятся во «Временных кадрах», пока не соберёшь их в видео.", C["dim"], 12))
            self.renders_row.addStretch(1)
            return
        show = files if len(files) <= 14 else files[:: max(1, len(files) // 12)][:12] + [files[-1]]
        for f in show:
            film = f.suffix.lower() in VIDEO_EXT
            c = self._video_cover(152, 94, f) if film else Cover(152, 94, 4, "video")
            if f.suffix.lower() in QT_IMAGE_EXT:
                c.set_pixmap(load_pixmap(f, 320))
            c.caption = _frame_caption(f)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.setToolTip(f.name)
            c.clicked.connect(lambda p=f: open_path(p))
            c.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            c.customContextMenuRequested.connect(lambda _pos, p=f, w=c: self._render_menu(p, w))
            self.renders_row.addWidget(c)
        if len(files) > len(show):
            more = QPushButton(f"все {len(files)}")
            more.setIcon(T.icon("folder_open", 16, C["soft"]))
            more.setFixedSize(94, 94)
            more.clicked.connect(lambda: open_path(self.project.renders_dir))
            self.renders_row.addWidget(more)
        self.renders_row.addStretch(1)

    # ------------------------------------------------------------ действия

    def schedule_save(self):
        self.save_timer.start()

    def _save_now(self):
        if self.project:
            self.project.save()
            self.changed.emit()

    def _flush(self):
        if self.save_timer.isActive():
            self.save_timer.stop()
            self._save_now()

    def _commit(self, refresh_all=True):
        self._flush()
        self.project.save()
        self.changed.emit()
        if refresh_all:
            self.render_all()

    def _rename(self):
        new = self.name_edit.text().strip()
        if not new or new == self.project.name:
            self.name_edit.setText(self.project.name)
            return
        self.project.data["name"] = new
        self.project.log(f"Переименован в «{new}»")
        self._commit()

    def _set_stage(self, i):
        p = self.project
        if p.status == "done":
            p.data["status"] = "active"
        if i == p.stage and p.status != "done":
            return
        p.data["stage"] = i
        p.log(f"Этап → {p.stages[i]}", "stage")
        self._commit()

    def _edit_stages(self):
        d = ListDialog(self, "Этапы проекта", "edit", self.project.stages, "Каждый этап с новой строки")
        if d.exec():
            vals = d.values()
            if vals:
                self.project.data["stages"] = vals
                self.project.data["stage"] = min(self.project.stage, len(vals) - 1)
                self._commit()

    def edit_idea(self):
        if not self.project:
            return
        self._flush()
        if IdeaDialog(self, self.project).exec():
            self.changed.emit()
            self.render_all()

    def _add_note(self):
        keys = [s[0] for s in T.STICKY]
        notes = self.project.data.setdefault("notes", [])
        notes.append({"id": uuid.uuid4().hex[:8], "title": "", "text": "", "color": keys[len(notes) % len(keys)]})
        self._commit(refresh_all=False)
        self._fill_notes()
        last = self.notes_grid.itemAtPosition((len(notes) - 1) // 2, (len(notes) - 1) % 2)
        if last and isinstance(last.widget(), Sticky):
            last.widget().text.setFocus()

    def _remove_note(self, sticky):
        note = sticky.note
        if (note.get("text") or note.get("title")) and QMessageBox.question(
                self, "Удалить стикер", "Удалить этот стикер?") != QMessageBox.StandardButton.Yes:
            return
        self.project.data["notes"].remove(note)
        self._commit(refresh_all=False)
        self._fill_notes()

    def _tasks_changed(self):
        self.ring.set_value(self.project.progress())
        self.schedule_save()
        self._fill_hints()

    # ---- подсказки «Что стоит добавить» ----
    def _fill_hints(self):
        if self.project is None:
            return
        hints, total = project_hints(self.project)
        self.hints.set_hints(hints, total)

    def _hint_dismiss(self, key):
        off = self.project.data.setdefault("hints_off", [])
        if key not in off:
            off.append(key)
        self.schedule_save()
        self._fill_hints()

    def _hint_action(self, key):
        """Кнопка подсказки — сразу действие; клик по строке — показать раздел."""
        go = key.startswith("go:")
        key = key.removeprefix("go:")
        target = {"desc": self.idea_card, "refs": self.refs_strip, "photos": self.photos_strip,
                  "tasks": getattr(self, "task_list", None), "renders": self.film, "blend": self.banner,
                  "cover": self.banner, "tags": self.banner, "deadline": self.banner}.get(key)
        if target is not None:
            self.scroll.ensureWidgetVisible(target, 0, 60)
            flash_widget(target)
        if go:
            if key == "tasks" and target is not None:
                target.input.setFocus()
            return
        actions = {
            "desc": self.edit_idea,
            "refs": self.refs_strip.pick,
            "photos": self.photos_strip.pick,
            "tasks": lambda: target and target.input.setFocus(),
            "renders": self._add_renders,
            "blend": lambda: self.launch_requested.emit(self.project),
            "cover": self._cover_menu_here,
            "tags": self._edit_tags,
            "deadline": self._edit_deadline,
        }
        fn = actions.get(key)
        if fn:
            QTimer.singleShot(0, fn)

    def _cover_menu_here(self):
        self.banner.cover_btn.show()
        self._cover_menu()

    def _add_photos(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Фото и скриншоты", "", "Картинки (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if files:
            new = self.project.import_files(files, self.project.photos_dir)
            self.project.log(f"Добавлено фото: {len(new)}", "photo")
            self._commit()

    def _add_renders(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Кадры рендера", "", "Картинки и видео (*.png *.jpg *.jpeg *.exr *.tif *.tiff *.webp *.mp4 *.mov *.mkv);;Все файлы (*)")
        if files:
            new = self.project.import_files(files, self.project.renders_dir)
            self.project.log(f"Добавлены кадры рендера: {len(new)}", "render")
            self._commit()

    def _send_to_blender(self, path):
        """Реф → в открытый Блендер (аддон поставит картинку в сцену)."""
        p = self.project
        if not p.blend_path:
            QMessageBox.information(self, "В Блендер", "К проекту ещё не привязан файл .blend.\n"
                                    "Привяжи или создай его (кнопка в шапке проекта), тогда рефы можно будет закидывать в сцену.")
            return
        was_open = p.blender_open()
        if not was_open:
            r = QMessageBox.question(self, "В Блендер",
                                     f"Блендер с «{p.name}» сейчас не открыт.\n\nОткрыть? Реф сам появится в сцене, "
                                     "как только файл загрузится.")
            if r != QMessageBox.StandardButton.Yes:
                return
        try:
            cmd = p.send_to_blender(path)
        except OSError as e:
            QMessageBox.warning(self, "В Блендер", f"Не получилось:\n{e}")
            return
        if not was_open:
            self.launch_requested.emit(p)
            QToolTip.showText(QCursor.pos(), "Открываю Блендер: реф появится в сцене, когда файл загрузится")
            return
        QToolTip.showText(QCursor.pos(), "Отправил в Блендер…")

        def check():
            if not cmd.exists():
                QToolTip.showText(QCursor.pos(), f"✓ «{path.stem}» в сцене, коллекция «Референсы»")
            else:
                QToolTip.showText(QCursor.pos(), "Блендер пока не забрал реф. Если он завис или аддон старый, "
                                                 "перезапусти Блендер: реф добавится сам.")
        QTimer.singleShot(2500, check)

    def _photo_menu(self, path, w):
        m = QMenu(self)
        m.addAction("Открыть", lambda: open_path(path))
        m.addAction(T.icon("upload", 14), "Закинуть в Блендер", lambda: self._send_to_blender(path))
        m.addAction("Сделать обложкой", lambda: self._set_cover(path))
        m.addAction("Показать в папке", lambda: open_path(path.parent))
        m.addSeparator()
        m.addAction(T.icon("delete", 14, C["danger"]), "Удалить", lambda: self._discard(path))
        m.exec(w.mapToGlobal(w.rect().center()))

    def _render_menu(self, path, w):
        m = QMenu(self)
        m.addAction("Открыть", lambda: open_path(path))
        if path.suffix.lower() in QT_IMAGE_EXT:
            m.addAction("Сделать обложкой", lambda: self._set_cover(path))
        m.addAction("Показать в папке", lambda: open_path(path.parent))
        if path.suffix.lower() in VIDEO_EXT:
            m.addSeparator()
            m.addAction(T.icon("delete", 14, C["danger"]), "Удалить (в Корзину)", lambda: self._delete_video(path))
        m.exec(w.mapToGlobal(w.rect().center()))

    def _set_cover(self, path):
        self._flush()
        apply_cover(self.project, path)
        self._after_cover()

    def _after_cover(self):
        self.banner.set_pixmap(project_cover(self.project, 1200))
        self._fill_hints()
        self._sig = None
        self._fill_activity()
        self.changed.emit()

    # ---- обложка: перетащить, Ctrl+V, меню ----
    def _banner_hover(self, inside):
        if inside:
            self.paste_target = "cover"
        elif self.paste_target == "cover":
            self.paste_target = self.refs_strip

    def _paste(self):
        if not self.project:
            return
        films = video_files(QApplication.clipboard().mimeData())
        if films:  # скопировали видео в Проводнике
            self.videos.add(films)
        elif self.paste_target == "cover":
            self._cover_paste()
        else:
            self.paste_target.paste()

    def _cover_from_mime(self, mime):
        if not self.project:
            return
        self._flush()
        path, errors = cover_from_mime(self.project, mime)
        if path is None:
            QMessageBox.information(self, "Обложка", "Не получилось взять картинку:\n" + "\n".join(errors[:5]))
            return
        self._after_cover()

    def _cover_paste(self):
        self._flush()
        path, errors = cover_from_clipboard(self.project)
        if path is None:
            QMessageBox.information(self, "Обложка", "В буфере обмена нет картинки.\n"
                                    "Скопируй картинку (в браузере: правый клик → «Копировать картинку») или сделай скрин Win+Shift+S.")
            return
        self._after_cover()

    def _cover_menu(self):
        m = QMenu(self)
        m.addAction(T.icon("file", 14), "Выбрать файл…", self._choose_cover)
        paste = m.addAction(T.icon("paste", 14), "Вставить из буфера\tCtrl+V", self._cover_paste)
        mime = QApplication.clipboard().mimeData()
        paste.setEnabled(bool(mime and has_images(mime)))
        m.addAction(T.icon("image", 14), "Из рендеров, фото и рефов…", self._pick_cover)
        if self.project.data.get("cover"):
            m.addSeparator()
            m.addAction(T.icon("refresh", 14), "Автоматически (свежий рендер)", lambda: self._set_cover(None))
        m.addSeparator()
        hint = m.addAction("Или просто перетащи картинку на обложку")
        hint.setEnabled(False)
        b = self.banner.cover_btn
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))
        if not self.banner.underMouse():
            b.hide()

    def _pick_cover(self):
        d = CoverPicker(self, self.project)
        if d.exec() and d.chosen:
            self._set_cover(d.chosen)

    def _discard(self, path):
        """Удалить картинку: в Корзину Windows (если что, можно вернуть), запасной вариант — _корзина проекта."""
        p = self.project
        if p.data.get("cover") and (p.folder / p.data["cover"]) == path:
            p.data["cover"] = ""
        if not move_to_recycle_bin(path):
            try:
                p.discard_file(path)
            except OSError as e:
                QMessageBox.warning(self, "Удалить", f"Не получилось удалить {path.name}:\n{e}")
                return
        p.log(f"Удалено: {path.name}", "photo")
        self._commit(refresh_all=False)
        self._fill_photos()
        self.banner.set_pixmap(project_cover(p, 1200))

    def _choose_cover(self):
        f, _ = QFileDialog.getOpenFileName(self, "Обложка проекта", "", "Картинки (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if f:
            new = self.project.import_files([f], self.project.cover_dir)
            if new:
                self._set_cover(new[0])

    def _more_menu(self):
        p = self.project
        m = QMenu(self)
        m.addAction(T.icon("photo", 14), "Обложка…", self._cover_menu)
        m.addAction(T.icon("tag", 14), "Теги…", self._edit_tags)
        m.addAction(T.icon("calendar", 14), "Дедлайн…", self._edit_deadline)
        m.addAction(T.icon("link", 14), "Привязать другой .blend…" if p.blend_path else "Привязать .blend…",
                    self._pick_blend)
        if p.blend_path:
            m.addAction(T.icon("close", 14), "Отвязать .blend", self._unlink_blend)
        m.addAction(T.icon("shapes", 14), "Связать с другим проектом…", lambda: self.link_requested.emit(p))
        m.addSeparator()
        for key, title in STATUS_TITLES.items():
            if key != p.status:
                m.addAction(T.icon("folder", 14), f"Перенести в «{title}»", lambda k=key: self._move(k))
        m.addSeparator()
        if desktop_link.supported():
            if desktop_link.current(p) is not None:
                m.addAction(T.icon("folder_open", 14), "Папка на рабочем столе", lambda: open_path(desktop_link.current(p)))
                m.addAction(T.icon("close", 14), "Убрать папку с рабочего стола", self._remove_desktop)
            else:
                m.addAction(T.icon("folder_add", 14), "Создать папку на рабочем столе", self._make_desktop)
        m.addAction(T.icon("folder_open", 14), "Открыть папку проекта", lambda: open_path(p.folder))
        for mode, title in (("storage", "Вернуть рендеры в общее хранилище…"),
                            ("project", "Хранить рендеры внутри папки проекта…"),
                            ("blend", "Хранить рендеры рядом с .blend…")):
            if mode != p.layout:
                m.addAction(T.icon("folder", 14), title, lambda k=mode: self._change_layout(k))
        m.addAction(T.icon("delete", 14, C["danger"]), "Удалить проект…", lambda: self.trash_requested.emit(p))
        m.exec(self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft()))

    def _change_layout(self, mode):
        p = self.project
        text = {"project": "Рендеры и рефы переедут в папку проекта: Ref, Texture, Prerenders, Renders.",
                "storage": "Рендеры и кадры переедут обратно в общее Хранилище.",
                "blend": "Рендеры и рефы переедут в папку, где лежит твой .blend: Ref, Texture, Prerenders, Renders."}[mode]
        if mode == "blend" and not p.blend_exists():
            text += "\n\nФайл .blend пока не привязан, поэтому сначала они будут в папке проекта, а потом переедут к нему сами."
        if p.files_base != p.folder:
            text += f"\n\nПереедет всё, что сейчас лежит в папках Ref, Prerenders, Renders и Frames здесь:\n{p.files_base}"
        if QMessageBox.question(self, "Где хранить файлы", text + "\n\nФайл .blend останется там, где лежит. Если картинки "
                                "из рефов уже стоят в сцене, Блендер может попросить указать их заново.\n\nПеренести?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.window().apply_layout([p], mode)
        self._commit()
        self.set_project(p) if hasattr(self, "set_project") else self.refresh_live(force=True)

    def _make_desktop(self):
        try:
            folder = desktop_link.ensure(self.project)
        except OSError as e:
            QMessageBox.warning(self, "Рабочий стол", f"Не получилось создать папку:\n{e}")
            return
        self.project.log("Папка на рабочем столе", "info")
        self._commit(refresh_all=False)
        self._fill_chips()
        self._fill_activity()
        open_path(folder)

    def _remove_desktop(self):
        if QMessageBox.question(self, "Убрать папку", "Убрать папку проекта с рабочего стола?\n\n"
                                "Рендеры и кадры останутся в Хранилище. Сама программа эту папку больше не создаст, "
                                "вернуть можно здесь же, в меню ⋯.") != QMessageBox.StandardButton.Yes:
            return
        desktop_link.remove(self.project)
        self._commit(refresh_all=False)
        self._fill_chips()

    def _edit_tags(self):
        d = ListDialog(self, "Теги", "tag", self.project.data.get("tags") or [], "Теги через запятую", multiline=False)
        if d.exec():
            self.project.data["tags"] = d.values()
            self._commit()

    def _edit_deadline(self):
        d = DeadlineDialog(self, self.project.data.get("deadline", ""))
        if d.exec():
            self.project.data["deadline"] = d.value()
            self._commit()

    def _pick_blend(self):
        f, _ = QFileDialog.getOpenFileName(self, "Файл проекта", str(self.project.folder), "Blender (*.blend)")
        if f:
            self.project.data["blend_path"] = f
            self.project.log("Привязан файл .blend")
            self._commit()

    def _blend_menu(self, anchor):
        p = self.project
        m = QMenu(self)
        if p.blend_exists():
            m.addAction(T.icon("play", 14), "Открыть в Блендере", lambda: self.launch_requested.emit(p))
            m.addAction(T.icon("folder_open", 14), "Показать файл в папке", lambda: reveal_file(p.blend_path))
        m.addAction(T.icon("link", 14), "Привязать другой .blend…", self._pick_blend)
        m.addSeparator()
        m.addAction(T.icon("close", 14, C["danger"]), "Отвязать от проекта", self._unlink_blend)
        m.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def _unlink_blend(self):
        p = self.project
        name = p.blend_path.replace("\\", "/").split("/")[-1]
        desk = desktop_link.current(p)
        if QMessageBox.question(self, "Отвязать .blend",
                                f"Отвязать «{name}» от проекта «{p.name}»?\n\n"
                                "Сам файл никуда не денется, он останется на своём месте. Просто Блокнот перестанет "
                                "считать по нему время и собирать рендеры."
                                + ("\n\nПапка проекта с рабочего стола тоже уберётся. Рендеры и кадры останутся "
                                   "на своём месте." if desk is not None else "")
                                + "\n\nПривязать обратно можно в любой момент.") \
                != QMessageBox.StandardButton.Yes:
            return
        p.data["blend_path"] = ""
        p.log(f"Отвязан файл {name}", "info")
        if desk is not None:
            kept = not desktop_link.remove(p) and desk.exists()
            p.data.pop(desktop_link.KEY, None)  # привяжешь .blend снова — папка появится опять
            if kept:
                QMessageBox.information(self, "Рабочий стол",
                                        f"В папке на рабочем столе лежат твои файлы, поэтому саму папку я оставил:\n{desk}")
        self._commit()
        self._fill_chips()

    def _move(self, status):
        self.project.data["status"] = status
        self.project.log(f"Перенесён в «{STATUS_TITLES[status]}»", "stage" if status == "done" else "info")
        self.back_btn.setText(STATUS_TITLES[status])
        self._commit()


def _short_num(n) -> str:
    n = int(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} млн".replace(".0 ", " ")
    if n >= 10_000:
        return f"{n / 1000:.0f} тыс"
    return f"{n:,}".replace(",", " ")


def _frame_caption(path) -> str:
    import re
    m = re.findall(r"(\d+)", path.stem)
    return m[-1].lstrip("0") or "0" if m else path.stem[:14]


def fmt_ts_epoch(ts) -> str:
    from .widgets import fmt_ago
    return fmt_ago(float(ts))
