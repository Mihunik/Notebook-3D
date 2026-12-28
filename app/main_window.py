"""Главное окно: боковая панель, сетка проектов, трей, запуск Блендера."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit,
                               QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton,
                               QScrollArea, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from . import blender
from . import theme as T
from .dialogs import NewProjectDialog, SettingsDialog
from .project_page import ProjectPage
from .lang import LANG
from .storage import FRAMES_DIR, STATUS_TITLES, Library, safe_name
from .storage_page import StoragePage
from .dashboard import Dashboard
from .imports import cover_from_mime
from . import desktop_link, folder_icon, links
from .big_projects import BigDialog, BigPage, LinkDialog
from .widgets import (C, Bar, ClickFrame, Cover, FlowLayout, Segments, StartButton, WeekChart, btn, chip, cover_hub,
                      fmt_ago,
                      fmt_duration, fmt_size, ico, lbl, plural, project_cover, styled)

FOLDER_ICONS = {"active": "work", "done": "done", "idea": "bulb", "storage": "storage", "home": "home",
                "big": "shapes"}


# ------------------------------------------------------------------ боковая панель

class FolderButton(ClickFrame):
    def __init__(self, key, title):
        super().__init__()
        self.key = key
        lay = QHBoxLayout(self)
        lay.setContentsMargins(9, 7, 9, 7)
        lay.setSpacing(8)
        self.i = ico(FOLDER_ICONS[key], 15)
        self.t = lbl(title)
        self.n = lbl("" if key in ("storage", "home") else "0")
        lay.addWidget(self.i)
        lay.addWidget(self.t, 1)
        lay.addWidget(self.n)
        self.set_active(False)

    def set_count(self, n):
        self.n.setText(str(n))
        self.n.setVisible(bool(self.n.text()))

    def set_active(self, on):
        if on:
            styled(self, "fb", f"background: {C['accent_soft']}; border-radius: 7px;")
            fg = C["accent_light"]
            self.n.setStyleSheet(f"background: {C['accent']}; color: {C['on_accent']}; border-radius: 8px; padding: 0 6px; font-size: 11px;")
        else:
            styled(self, "fb", "background: transparent; border-radius: 7px;")
            fg = "#9bbca8"
            self.n.setStyleSheet(f"color: {C['dim']}; font-size: 12px; padding: 0 6px;")
        self.i.setPixmap(T.icon_pixmap(FOLDER_ICONS[self.key], 15, fg))
        self.t.setStyleSheet(f"color: {fg}; font-size: 13px;")
        self.n.setVisible(bool(self.n.text()))


class Sidebar(QFrame):
    folder_changed = Signal(str)
    tag_changed = Signal(object)
    settings_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setStyleSheet(f"#Sidebar {{ background: {C['side']}; border-right: 1px solid {C['side_line']}; }}")
        self.setFixedWidth(210)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 16, 12, 12)
        v.setSpacing(4)

        logo = QHBoxLayout()
        logo.setSpacing(9)
        mark = QFrame()
        mark.setFixedSize(30, 30)
        mark.setStyleSheet(f"background: {C['accent']}; border-radius: 8px;")
        ml = QVBoxLayout(mark)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(ico("note", 17, C["on_accent"]), 0, Qt.AlignmentFlag.AlignCenter)
        logo.addWidget(mark)
        logo.addWidget(lbl("Блокнот 3D", C["bright"], 15))
        logo.addStretch(1)
        v.addLayout(logo)
        v.addSpacing(18)

        self.folders = {}
        home = FolderButton("home", "Главная")
        home.setToolTip("Сводка: что в работе, какой этап дальше, идеи")
        home.clicked.connect(lambda: self.folder_changed.emit("home"))
        self.folders["home"] = home
        v.addWidget(home)
        v.addSpacing(10)
        v.addWidget(lbl("Папки", C["dim"], 11))
        for key, title in STATUS_TITLES.items():
            fb = FolderButton(key, title)
            fb.clicked.connect(lambda k=key: self.folder_changed.emit(k))
            self.folders[key] = fb
            v.addWidget(fb)
        big = FolderButton("big", "Большие проекты")
        big.setToolTip("Связанные проекты: персонаж, фон и сцена, где всё вместе")
        big.clicked.connect(lambda: self.folder_changed.emit("big"))
        self.folders["big"] = big
        v.addWidget(big)
        v.addSpacing(10)
        v.addWidget(lbl("Файлы", C["dim"], 11))
        fb = FolderButton("storage", "Хранилище")
        fb.setToolTip("Готовые рендеры, временные кадры, свои папки")
        fb.clicked.connect(lambda: self.folder_changed.emit("storage"))
        self.folders["storage"] = fb
        v.addWidget(fb)
        v.addSpacing(14)

        v.addWidget(lbl("Теги", C["dim"], 11))
        self.tags_box = QWidget()
        self.tags_flow = FlowLayout(self.tags_box, 5)
        v.addWidget(self.tags_box)
        self.active_tag = None
        v.addStretch(1)

        week = styled(QFrame(), "week", f"background: {C['card']}; border-radius: 9px;")
        wl = QVBoxLayout(week)
        wl.setContentsMargins(10, 9, 10, 9)
        wl.setSpacing(2)
        wl.addWidget(lbl("На этой неделе", C["muted"], 11))
        self.week_total = lbl("0 м", C["bright"], 19)
        wl.addWidget(self.week_total)
        self.week_chart = WeekChart()
        wl.addWidget(self.week_chart)
        v.addWidget(week)
        v.addSpacing(6)
        settings = btn("Настройки", "settings", flat=True)
        settings.clicked.connect(self.settings_clicked)
        v.addWidget(settings, 0, Qt.AlignmentFlag.AlignLeft)

    def set_folder(self, key):
        for k, fb in self.folders.items():
            fb.set_active(k == key)

    def update_data(self, projects, tags, week):
        for k, fb in self.folders.items():
            if k not in ("storage", "home", "big"):
                fb.set_count(sum(1 for p in projects if p.status == k))
        if [self.tags_flow.itemAt(i).widget().property("tag") for i in range(self.tags_flow.count())] != tags \
                or getattr(self, "_drawn_tag", None) != self.active_tag:
            self._drawn_tag = self.active_tag
            while self.tags_flow.count():
                self.tags_flow.takeAt(0).widget().deleteLater()
            for t in tags:
                bg, fg = T.tag_color(t)
                on = t == self.active_tag
                b = QPushButton(t)
                b.setProperty("tag", t)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setStyleSheet(f"QPushButton {{ background: {fg if on else bg}; color: {bg if on else fg};"
                                f" border-radius: 9px; padding: 2px 9px; font-size: 11px; }}")
                b.clicked.connect(lambda _=False, t=t: self._toggle_tag(t))
                self.tags_flow.addWidget(b)
            if not tags:
                hint = lbl("нет", C["dim"], 11)
                hint.setProperty("tag", None)
            self.tags_box.updateGeometry()
        total = sum(v for _, v in week)
        self.week_total.setText(fmt_duration(total))
        self.week_chart.set_data(week)

    def _toggle_tag(self, t):
        self.active_tag = None if self.active_tag == t else t
        self.tag_changed.emit(self.active_tag)


# ------------------------------------------------------------------ карточка проекта

class ProjectCard(ClickFrame):
    launch = Signal(object)
    start = Signal(object)
    W = 304

    def __init__(self, project, big=False):
        super().__init__()
        self.project = project
        self.big = big
        self.accept_cover_drop(project)
        styled(self, "card", f"background: {C['card']}; border: 1px solid {C['border']}; border-radius: 12px;")
        self.setFixedWidth(self.W)
        self.setFixedHeight(290 if big else 136)
        if big:
            v = QVBoxLayout(self)
            v.setContentsMargins(8, 8, 8, 10)
            v.setSpacing(8)
            self.cover = Cover(self.W - 18, 166, 8, "camera")
            v.addWidget(self.cover)
            body = QVBoxLayout()
            body.setContentsMargins(4, 0, 4, 0)
            v.addLayout(body)
        else:
            h = QHBoxLayout(self)
            h.setContentsMargins(10, 10, 10, 10)
            h.setSpacing(12)
            self.cover = Cover(90, 112, 8, "box")
            h.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignTop)
            body = QVBoxLayout()
            h.addLayout(body, 1)
        body.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name = lbl("", C["bright"], 14)
        top.addWidget(self.name, 1)
        self.badge = QWidget()
        self.badge_lay = QHBoxLayout(self.badge)
        self.badge_lay.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.badge)
        self.play = QPushButton()
        self.play.setIcon(T.icon("play", 13, C["on_accent"]))
        self.play.setFixedSize(28, 24)
        self.play.setToolTip("Открыть в Блендере")
        self.play.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play.setStyleSheet(f"QPushButton {{ background: {C['accent']}; border-radius: 6px; padding: 0; }}"
                                f"QPushButton:hover {{ background: {C['accent_hover']}; }}")
        self.play.clicked.connect(lambda: self.launch.emit(self.project))
        top.addWidget(self.play)
        body.addLayout(top)
        self.desc = lbl("", "#a9cbb6", 12)
        self.desc.setStyleSheet("color: #a9cbb6; font-size: 12px; font-style: italic;")
        body.addWidget(self.desc)
        self.sub = lbl("", C["muted"], 12)
        body.addWidget(self.sub)
        self.segments = Segments()
        self.bar = Bar(C["render"], 5)
        body.addSpacing(2)
        body.addWidget(self.segments)
        body.addWidget(self.bar)
        body.addSpacing(2)
        self.foot = lbl("", C["dim"], 11)
        body.addWidget(self.foot)
        if not big:
            body.addStretch(1)
        self.start_btn = StartButton("Начать работу", "small")
        self.start_btn.clicked.connect(lambda: self.start.emit(self.project))
        body.addWidget(self.start_btn)
        self._cover_key = None
        self.refresh()

    def refresh(self):
        p = self.project
        self.name.setText(p.name)
        self.name.setToolTip(p.name)
        cover_key = (str(p.cover_path()), p.blend_path)
        cover_path = p.cover_path()
        try:
            cover_key += (cover_path.stat().st_mtime if cover_path else 0,)
        except OSError:
            pass
        if cover_key != self._cover_key:
            self._cover_key = cover_key
            self.cover.set_pixmap(project_cover(p, 700 if self.big else 300))
        while self.badge_lay.count():
            self.badge_lay.takeAt(0).widget().deleteLater()

        r = p.render_state()
        self.bar.hide()
        self.segments.hide()
        if r.get("active"):
            self.badge_lay.addWidget(chip("Рендер", "#2a3014", C["render"]))
            total = max(1, int(r.get("frame_end", 1)) - int(r.get("frame_start", 1)) + 1)
            done = int(r.get("frames_done", 0))
            elapsed = time.time() - float(r.get("started", time.time()))
            if done and total > 1:
                eta = elapsed / done * (total - done)
                self.sub.setText(f"Кадр {done} из {total} · ~{fmt_duration(eta)}")
                self.bar.set_value(done / total)
            else:
                self.sub.setText(f"Рендер идёт · {fmt_duration(elapsed)}")
                self.bar.set_value(0, busy=True)
            self.bar.show()
        elif p.status == "done":
            self.badge_lay.addWidget(chip("Готово", C["accent_dark"], "#b8f5d0"))
            n = len(p.render_files())
            self.sub.setText(f"{n} {plural(n, 'кадр', 'кадра', 'кадров')} рендера" if n else "Рендеров пока нет")
        elif p.status == "idea":
            moods = p.data["idea"].get("moods") or []
            self.sub.setText(" · ".join(moods) if moods else "Идея на будущее")
            self.badge_lay.addWidget(chip("Идея", "#2c3a17", C["render"]))
        else:
            self.sub.setText(f"Этап {p.stage + 1} из {len(p.stages)} · {p.stage_name}")
            self.segments.set_state(len(p.stages), p.stage)
            self.segments.show()
        self.sub.setMaximumWidth(self.W - (40 if self.big else 140))
        idea = p.data["idea"]
        logline = (idea.get("logline") or "").strip()
        desc_full = (idea.get("description") or "").strip()
        text = logline or desc_full
        text = " ".join(text.split())
        if text:
            self.desc.setText(self.desc.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight,
                                                                 self.W - (40 if self.big else 140)))
            tip = "\n\n".join(t for t in (logline, desc_full) if t)
            self.desc.setToolTip(tip[:1200])
        else:
            self.desc.setText("Нет описания — добавь в «Идея»" if p.status != "done" else "")
            self.desc.setToolTip("")
        self.desc.setStyleSheet(f"color: {'#a9cbb6' if text else C['dim']}; font-size: 12px;"
                                f" font-style: {'italic' if text else 'normal'};")
        warn = len(p.stats().get("missing_images") or [])
        foot = [fmt_duration(p.time_total()), fmt_ago(p.last_touched())]
        if warn:
            foot.append(f"⚠ {warn}")
            self.foot.setToolTip("Не найдены текстуры: " + ", ".join(p.stats().get("missing_images")[:10]))
        else:
            self.foot.setToolTip("")
        self.foot.setText(" · ".join(foot))
        is_idea = p.status == "idea"
        self.start_btn.setVisible(is_idea)
        self.foot.setVisible(not is_idea)
        self.play.setVisible(not is_idea)
        room = self.W - (60 if self.big else 175) - (self.badge.sizeHint().width() if self.badge_lay.count() else 0)
        self.name.setText(self.name.fontMetrics().elidedText(p.name, Qt.TextElideMode.ElideRight, max(60, room)))
        self.foot.setStyleSheet(f"color: {C['warn_icon'] if warn else C['dim']}; font-size: 11px;")
        self.play.setToolTip("Открыть в Блендере" if p.blend_exists() else "Привязать или создать .blend")


# ------------------------------------------------------------------ сетка

class GridPage(QWidget):
    project_clicked = Signal(object)
    launch_clicked = Signal(object)
    start_clicked = Signal(object)
    new_clicked = Signal()
    query_changed = Signal()

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 10)
        v.setSpacing(14)
        head = QHBoxLayout()
        self.title_icon = ico("work", 20, C["accent"])
        head.addWidget(self.title_icon)
        self.title = lbl("В работе", C["bright"], 20)
        head.addWidget(self.title)
        self.count = lbl("", C["dim"], 13)
        head.addWidget(self.count)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по проектам")
        self.search.addAction(T.icon("search", 14, C["dim"]), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(230)
        self.search.textChanged.connect(self.query_changed)
        head.addWidget(self.search)
        new = btn("Новый проект", "add", accent=True)
        new.clicked.connect(self.new_clicked)
        head.addWidget(new)
        v.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.holder = QWidget()
        self.grid = QGridLayout(self.holder)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.holder)
        v.addWidget(self.scroll, 1)
        self.empty = lbl("", C["dim"], 14, wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty)
        self.cards: dict[str, ProjectCard] = {}
        self.order: list[str] = []
        self._cols = 0
        self._big = False

    def set_projects(self, projects, status, tag):
        self.title.setText(STATUS_TITLES[status])
        self.title_icon.setPixmap(T.icon_pixmap(FOLDER_ICONS[status], 20, C["accent"]))
        big = status == "done"
        ids = [p.id for p in projects]
        if ids != self.order or big != self._big:
            for c in self.cards.values():
                c.hide()  # чтобы старая карточка не мелькнула до удаления
                c.deleteLater()
            self.cards = {}
            for p in projects:
                card = ProjectCard(p, big)
                card.clicked.connect(lambda p=p: self.project_clicked.emit(p))
                card.launch.connect(self.launch_clicked)
                card.start.connect(self.start_clicked)
                self.cards[p.id] = card
            self.order, self._big, self._cols = ids, big, 0
            self._layout()
        else:
            for p in projects:
                self.cards[p.id].project = p
                self.cards[p.id].accept_cover_drop(p)
                self.cards[p.id].refresh()
        self.count.setText(str(len(projects)) if projects else "")
        if projects:
            self.empty.hide()
        else:
            self.empty.show()
            q = self.search.text().strip()
            self.empty.setText(f"Ничего не нашлось по «{q}»" if q else f"Тег «{tag}»: в этой папке пусто" if tag else {
                "active": "Начни первый проект: нажми «Новый проект» сверху.",
                "done": "Сюда попадают готовые проекты. В проекте: ⋯ → Перенести в «Завершённые».",
                "idea": "Записывай сюда идеи на будущее, чтобы не забыть.",
            }[status])

    def flash(self, pid):
        """Подсветить карточку (идея только что переехала сюда)."""
        card = self.cards.get(pid)
        if card is None:
            return
        old = card.styleSheet()
        card.setStyleSheet(f"#card {{ background: #1b3a27; border: 2px solid {C['accent']}; border-radius: 12px; }}")
        self.scroll.ensureWidgetVisible(card)
        QTimer.singleShot(1800, lambda: card.setStyleSheet(old) if card.parent() is not None else None)

    def _layout(self):
        avail = self.scroll.viewport().width()
        cols = max(1, (avail + 12) // (ProjectCard.W + 12))
        if cols == self._cols and self.grid.count() == len(self.order):
            return
        self._cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        for r in range(self.grid.rowCount()):
            self.grid.setRowStretch(r, 0)
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 0)
        for i, pid in enumerate(self.order):
            self.grid.addWidget(self.cards[pid], i // cols, i % cols)
        rows = (len(self.order) + cols - 1) // cols
        self.grid.setRowStretch(rows, 1)
        self.grid.setColumnStretch(cols, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._layout)


# ------------------------------------------------------------------ окно

class MainWindow(QMainWindow):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.library = Library(config.library)
        self._apply_config()
        self.status = "active"
        self.tag = None
        self.quitting = False
        self._render_seen: dict[str, bool] = {}
        self.proc: QProcess | None = None

        self.setWindowTitle("Блокнот 3D")
        self.setWindowIcon(T.app_icon())
        self.resize(1240, 820)
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.sidebar = Sidebar()
        h.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.grid_page = GridPage()
        self.project_page = ProjectPage()
        self.storage_page = StoragePage(self.library, self.blender_exe)
        self.big_page = BigPage(self._big_card)
        self.dashboard = Dashboard()
        self.stack.addWidget(self.dashboard)
        self.stack.addWidget(self.grid_page)
        self._from_home = False
        self._from_big = False
        self._trail = []  # проекты, из которых перешли по связи: «Назад» возвращает к ним
        self.dashboard.open_project.connect(lambda p: self.open_project(p, from_home=True))
        self.dashboard.launch.connect(self.launch)
        self.dashboard.new_project.connect(lambda: self.new_project("active"))
        self.dashboard.new_idea.connect(lambda: self.new_project("idea"))
        self.dashboard.start_idea.connect(self.start_idea)
        self.dashboard.show_folder.connect(self.show_folder)
        cover_hub.dropped.connect(self._cover_dropped)
        self.stack.addWidget(self.project_page)
        self.stack.addWidget(self.storage_page)
        self.stack.addWidget(self.big_page)
        self.big_page.new_clicked.connect(self.make_big)
        self.big_page.add_clicked.connect(self.link_dialog)
        self.project_page.all_projects = lambda: self.projects
        self.project_page.link_requested.connect(self.link_dialog)
        self.project_page.linked_opened.connect(self.open_linked)
        self.project_page.unlink_requested.connect(self.unlink)
        self.storage_page.changed.connect(lambda: (self.refresh(), self._update_storage_badge()))
        self.project_page.storage_requested.connect(self.show_storage)
        self._polls = 0
        self._follow_failed = {}
        QTimer.singleShot(6000, self._auto_check_updates)

        self.sidebar.folder_changed.connect(self.show_folder)
        self.sidebar.tag_changed.connect(self._set_tag)
        self.sidebar.settings_clicked.connect(self.open_settings)
        self.grid_page.project_clicked.connect(self.open_project)
        self.grid_page.launch_clicked.connect(self.launch)
        self.grid_page.start_clicked.connect(lambda p: self.start_idea(p, show=True))
        self.project_page.start_requested.connect(self.start_idea)
        self.grid_page.new_clicked.connect(self.new_project)
        self.grid_page.query_changed.connect(self.refresh)
        self.project_page.back_requested.connect(self.back)
        self.project_page.launch_requested.connect(self.launch)
        self.project_page.trash_requested.connect(self.trash)
        self.project_page.changed.connect(lambda: self.refresh(rescan=False))

        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(T.app_icon(), self)
            self.tray.setToolTip("Блокнот 3D")
            menu = QMenu()
            menu.addAction("Открыть Блокнот 3D", self.show_normal)
            menu.addSeparator()
            menu.addAction("Выход", self.quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason: self.show_normal()
                                        if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()
        self._tray_hint_shown = False

        self.projects = []
        self.refresh()
        self.show_folder("home")
        self._update_storage_badge()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2500)

    # ------------------------------------------------------------ данные

    def refresh(self, rescan=True):
        if rescan:
            self.projects = self.library.scan()
        self._sync_desktop()
        projects = self.projects
        tags = self.library.all_tags(projects)
        if self.tag and self.tag not in tags:
            self.tag = None
            self.sidebar.active_tag = None
        self.sidebar.update_data(projects, tags, self.library.week(projects))
        big = links.groups(projects)
        self.sidebar.folders["big"].set_count(len(big))
        if self.stack.currentWidget() is self.big_page:
            self.big_page.set_groups(big)
        q = self.grid_page.search.text().strip().lower()
        shown = [p for p in projects if p.status == self.status
                 and (not self.tag or self.tag in (p.data.get("tags") or []))
                 and (not q or q in p.name.lower() or q in (p.data["idea"].get("logline") or "").lower()
                      or q in (p.data["idea"].get("description") or "").lower()
                      or any(q in t.lower() for t in p.data.get("tags") or []))]
        self.grid_page.set_projects(shown, self.status, self.tag)
        if self.stack.currentWidget() is self.dashboard:
            self.dashboard.refresh(projects, self.library.week(projects))

    def poll(self):
        page = self.project_page
        busy = page.save_timer.isActive()
        if not busy:
            self.refresh()
        if self.stack.currentWidget() is page and page.project is not None:
            page.refresh_live()
        if self.stack.currentWidget() is self.storage_page:
            self.storage_page.poll()
        if self._polls % 4 == 0:
            self._update_storage_badge()
        self._polls += 1
        self._check_renders()

    def _update_storage_badge(self):
        """У «Хранилища» в боковой панели показываем, сколько места занимают временные кадры."""
        from .storage_page import dir_stats
        _files, size, frames = dir_stats(self.library.storage_root / FRAMES_DIR)
        for _p, d in self.library.inside("frames"):
            _f, s2, n2 = dir_stats(d)
            size, frames = size + s2, frames + n2
        fb = self.sidebar.folders["storage"]
        fb.set_count(fmt_size(size) if frames else "")
        fb.setToolTip(f"Временные кадры: {frames} · {fmt_size(size)}. Собери в видео и удали, чтобы освободить место."
                      if frames else "Готовые рендеры, временные кадры, свои папки")

    def _check_renders(self):
        for p in self.projects:
            r = p.render_state()
            active = bool(r.get("active"))
            was = self._render_seen.get(p.id)
            self._render_seen[p.id] = active
            if was and not active and self.tray and not r.get("cancelled") and not r.get("stale"):
                frames = int(r.get("frames_done", 0))
                dur = float(r.get("finished", time.time())) - float(r.get("started", time.time()))
                self.tray.showMessage("Рендер завершён",
                                      f"{p.name} · {frames} {plural(frames, 'кадр', 'кадра', 'кадров')} за {fmt_duration(dur)}",
                                      T.app_icon(), 8000)

    # ------------------------------------------------------------ навигация

    def show_folder(self, key):
        self.project_page._flush()
        if key == "home":
            self.sidebar.set_folder(key)
            self.stack.setCurrentWidget(self.dashboard)
            self.dashboard.refresh(self.projects, self.library.week(self.projects), force=True)
            self.dashboard.scroll.verticalScrollBar().setValue(0)
            return
        if key == "storage":
            self.sidebar.set_folder(key)
            self.stack.setCurrentWidget(self.storage_page)
            self.storage_page.reload()
            return
        if key == "big":
            self.sidebar.set_folder(key)
            self.stack.setCurrentWidget(self.big_page)
            self.refresh(rescan=False)
            return
        self.status = key
        self.sidebar.set_folder(key)
        self.stack.setCurrentWidget(self.grid_page)
        self.refresh(rescan=False)

    def show_storage(self, path):
        self.project_page._flush()
        self.sidebar.set_folder("storage")
        self.stack.setCurrentWidget(self.storage_page)
        self.storage_page.show_path(Path(path))

    def _set_tag(self, tag):
        self.tag = tag
        if self.stack.currentWidget() is self.big_page:
            self.sidebar.set_folder(self.status)
        self.stack.setCurrentWidget(self.grid_page)
        self.refresh(rescan=False)

    def open_project(self, project, from_home=False, from_big=False):
        self._from_home, self._from_big = from_home, from_big
        self._trail.clear()
        self.project_page.load(project)
        self._set_back_title()
        self.stack.setCurrentWidget(self.project_page)

    def _set_back_title(self):
        """Куда ведёт кнопка «Назад», если не в папку самого проекта."""
        title = self._trail[-1].name if self._trail else "Главная" if self._from_home \
            else "Большие проекты" if self._from_big else None
        if title:
            self.project_page.back_btn.setText(title.replace("&", "&&"))

    def open_linked(self, project):
        """Перейти из проекта в связанный; «Назад» вернёт обратно."""
        cur = self.project_page.project
        if cur is not None:
            self._trail.append(cur)
        self.project_page.load(project)
        self._set_back_title()

    # ---- большие проекты ----
    def _big_card(self, p):
        card = ProjectCard(p)
        card.clicked.connect(lambda: self.open_project(card.project, from_big=True))
        card.launch.connect(self.launch)
        card.start.connect(self.start_idea)
        return card

    def link_dialog(self, project):
        self.project_page._flush()
        d = LinkDialog(self, project, self.projects)
        if d.exec():
            for other in d.chosen():
                links.link(project, other, d.kind())
            self._after_project_change(project)

    def unlink(self, project, other):
        self.project_page._flush()
        links.unlink(project, other)
        self._after_project_change(project)

    def make_big(self):
        d = BigDialog(self, self.projects)
        if not d.exec():
            return
        main = d.main() or self.library.create(d.name.text().strip(), "active")
        for p in d.chosen():
            links.link(main, p, links.PARTS)
        self.refresh()
        self.open_project(main, from_big=True)

    def _cover_dropped(self, project, mime):
        """Картинку кинули на карточку проекта на «Главной» или в папке."""
        path, errors = cover_from_mime(project, mime)
        if path is None:
            QMessageBox.information(self, "Обложка", "Не получилось взять картинку:\n" + "\n".join(errors[:5]))
            return
        self.refresh()
        if self.stack.currentWidget() is self.dashboard:
            self.dashboard.refresh(self.projects, self.library.week(self.projects), force=True)

    def start_idea(self, project, show=False):
        """Идея → «В работе». show: перейти в папку «В работе» и подсветить карточку."""
        page = self.project_page
        if page.project is project:
            page._flush()
        project.data["status"] = "active"
        project.log("Идея пошла в работу", "stage")
        project.save()
        self.refresh()  # тут же создастся папка на рабочем столе, если проект привязан к .blend
        on_page = self.stack.currentWidget() is page and page.project is project
        if on_page:
            self.status = "active"
            self.sidebar.set_folder("active")
            page.load(project)
            self._set_back_title()
        elif show:
            self.show_folder("active")
            self.grid_page.flash(project.id)
        desk = desktop_link.current(project)
        if self.tray:
            self.tray.showMessage("Поехали! 🚀", f"«{project.name}» теперь в работе."
                                  + (f"\nПапка на рабочем столе: {desk.name}" if desk else ""), T.app_icon(), 5000)

    def _follow_blend(self, p) -> bool:
        """Раскладка «Рядом с .blend-файлом»: папки идут за привязанным файлом."""
        if p.layout != "blend" or time.monotonic() - self._follow_failed.get(p.id, -1e9) < 30:
            return False
        try:
            base = self.library.blend_base(p)
            return base is not None and p.follow_blend(base)
        except OSError as e:
            self._follow_failed[p.id] = time.monotonic()
            print("[Блокнот 3D] папки рядом с .blend:", e)
            return False

    def _sync_desktop(self):
        """Папки проектов на рабочем столе: создать для проектов в работе с .blend, переименовать за проектом."""
        page = self.project_page
        for p in self.projects:
            if page.project is p and page.save_timer.isActive():
                continue
            followed = self._follow_blend(p)
            try:
                changed = desktop_link.sync(p) or followed
            except OSError:
                changed = followed
            try:
                changed = folder_icon.sync(p) or changed  # иконка папки из обложки
            except OSError:
                pass
            if changed:
                p.save()
                if page.project is p:
                    page._fill_chips()

    def back(self):
        self.project_page._flush()
        while self._trail:
            prev = self._trail.pop()
            if prev in self.projects:
                self.project_page.load(prev)
                self._set_back_title()
                return
        if self._from_home:
            self._from_home = False
            self.refresh()
            self.show_folder("home")
            return
        if self._from_big:
            self._from_big = False
            self.refresh()
            self.show_folder("big")
            return
        p = self.project_page.project
        if p is not None:
            self.status = p.status
            self.sidebar.set_folder(self.status)
        self.stack.setCurrentWidget(self.grid_page)
        self.refresh()

    # ------------------------------------------------------------ проекты

    def new_project(self, status=None):
        exe = self.blender_exe(ask=False)
        d = NewProjectDialog(self, status or self.status, has_blender=bool(exe))
        if not d.exec():
            return
        data = d.result_data()
        p = self.library.create(data["name"], data["status"], data["tags"])
        if data["blend_mode"] == "existing":
            p.data["blend_path"] = data["blend_path"]
            p.save()
        self.status = p.status
        self.sidebar.set_folder(self.status)
        self.refresh()
        self.open_project(p)
        if data["blend_mode"] == "new":
            self.create_blend(p, launch_after=False)

    def trash(self, project):
        if QMessageBox.question(self, "Удалить проект",
                                f"Убрать «{project.name}» в корзину библиотеки?\n\n"
                                f"Папка проекта переедет в «{self.library.root / '_корзина'}», "
                                f"оттуда её можно вернуть. Сам .blend-файл, если он лежит не в папке проекта, не трогаем."
                                + ("\nРендеры и рефы рядом с ним тоже останутся на месте."
                                   if project.files_base != project.folder else "")
                                + ("\nРендеры в твоей папке для рендеров тоже останутся на месте."
                                   if project.final_path != project.layout_path("final") else "")) \
                != QMessageBox.StandardButton.Yes:
            return
        self.project_page.project = None
        try:
            desktop_link.remove(project)  # только ссылки на столе; сами рендеры едут в корзину вместе с проектом
            project.save()
        except OSError:
            pass
        self.library.trash(project)
        self.stack.setCurrentWidget(self.grid_page)
        self.refresh()

    # ------------------------------------------------------------ Блендер

    def blender_exe(self, ask=True) -> str:
        exe = self.config.blender_exe
        if exe and Path(exe).is_file():
            return exe
        exe = blender.find_blender()
        if exe:
            self.config.blender_exe = exe
            self.config.save()
            return exe
        if not ask:
            return ""
        QMessageBox.information(self, "Где Блендер?", "Не нашёл Блендер. Укажи файл blender.exe.")
        f, _ = QFileDialog.getOpenFileName(self, "blender.exe", "", "blender.exe (blender.exe);;Программы (*.exe)")
        if f:
            self.config.blender_exe = f
            self.config.save()
        return f or ""

    def launch(self, project):
        if not project.blend_exists():
            box = QMessageBox(self)
            box.setWindowTitle("Нет файла .blend")
            box.setText(f"У проекта «{project.name}» пока нет файла Блендера." if not project.blend_path
                        else f"Файл не найден:\n{project.blend_path}")
            pick = box.addButton("Выбрать .blend", QMessageBox.ButtonRole.AcceptRole)
            create = box.addButton("Создать новый", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is pick:
                f, _ = QFileDialog.getOpenFileName(self, "Файл проекта", "", "Blender (*.blend)")
                if not f:
                    return
                project.data["blend_path"] = f
                project.log("Привязан файл .blend")
                project.save()
                self._after_project_change(project)
            elif box.clickedButton() is create:
                self.create_blend(project, launch_after=True)
                return
            else:
                return
        exe = self.blender_exe()
        if not exe:
            return
        try:
            blender.launch(exe, project.blend_path)
        except OSError as e:
            QMessageBox.warning(self, "Не запустилось", f"Не получилось запустить Блендер:\n{e}")

    def create_blend(self, project, launch_after):
        exe = self.blender_exe()
        if not exe:
            return
        target = project.folder / f"{safe_name(project.name)}.blend"
        n = 2
        while target.exists():
            target = project.folder / f"{safe_name(project.name)} ({n}).blend"
            n += 1
        dlg = QProgressDialog("Создаю файл .blend…", None, 0, 0, self)
        dlg.setWindowTitle("Блокнот 3D")
        dlg.setMinimumDuration(0)
        dlg.show()
        self.proc = QProcess(self)
        args = blender.create_blend_args(exe, target)

        def done(*_):
            dlg.close()
            if target.is_file():
                project.data["blend_path"] = str(target)
                project.log("Создан новый .blend", "save")
                project.save()
                self._after_project_change(project)
                if launch_after:
                    blender.launch(exe, str(target))
            else:
                out = bytes(self.proc.readAll()).decode("utf-8", "ignore").strip().splitlines()[-3:]
                QMessageBox.warning(self, "Не получилось", "Блендер не создал файл.\n" + "\n".join(out))

        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.finished.connect(done)
        self.proc.start(args[0], args[1:])

    def _after_project_change(self, project):
        if self.project_page.project is project:
            self.project_page.render_all()
        self.refresh(rescan=False)

    # ------------------------------------------------------------ прочее

    def open_settings(self):
        old = str(self.config.library)
        data = self.config.data
        look = (data.get("lang", LANG), data.get("tint", "green"))
        desk = data.get("desktop_folders", True)
        d = SettingsDialog(self, self.config)
        ok = d.exec()
        if str(self.config.library) != old:  # сменили или перенесли библиотеку (перенос сохраняется сразу)
            self._switch_library()
        if not ok:
            return
        self._apply_config()
        if desk and not data["desktop_folders"]:
            for p in self.projects:
                if desktop_link.current(p) is not None:
                    desktop_link.remove(p)
                    p.data.pop(desktop_link.KEY, None)  # включишь настройку снова — папка вернётся
                    p.save()
        if d.layout_all.isChecked():
            self.apply_layout(self.projects, data["layout"])
        self.refresh()
        if look != (data["lang"], data["tint"]):
            if QMessageBox.question(self, "Настройки", "Язык и цвет поменяются после перезапуска. Перезапустить сейчас?") \
                    == QMessageBox.StandardButton.Yes:
                self.restart()

    def _apply_config(self):
        from . import storage as st
        d = self.config.data
        self.library.new_layout = d.get("layout", "storage")
        st.OUTSIDE = d.get("renders_folder", "") if d.get("renders_outside") else ""
        st.OUTSIDE_SEEN = list(d.get("renders_seen") or [])
        from PySide6.QtCore import QStandardPaths as Q
        L = Q.StandardLocation
        places = [Q.writableLocation(x) for x in (L.DesktopLocation, L.DocumentsLocation, L.DownloadLocation,
                                                  L.PicturesLocation, L.MoviesLocation, L.HomeLocation)]
        self.library.common_dirs = {st.norm_path(os.path.realpath(x)) for x in [*places, desktop_link.desktop_dir()] if x}
        desktop_link.ENABLED = bool(self.config.data.get("desktop_folders", True))
        hide = bool(self.config.data.get("hide_service", False))
        if hide or st.HIDE_SERVICE:  # включили или выключили: пройтись по всем проектам
            st.HIDE_SERVICE = hide
            for folder in (Path(self.config.library) / "projects").glob("*"):
                for name in st.SERVICE_FILES:
                    st.set_hidden(folder / name, hide)

    def apply_layout(self, projects, mode):
        """Перенести рендеры и рефы проектов внутрь их папок, к .blend или обратно в хранилище."""
        notes = {"project": "Рендеры теперь внутри папки проекта", "blend": "Рендеры теперь рядом с .blend-файлом",
                 "storage": "Рендеры теперь в общем хранилище"}
        errors = []
        self.project_page._flush()
        for p in projects:
            if p.layout == mode:
                continue
            try:
                p.set_layout(mode, self.library.blend_base(p) if mode == "blend" else None)
                p.log(notes[mode])
                p.save()
            except OSError as e:
                errors.append(f"{p.name}: {e}")
        if errors:
            QMessageBox.warning(self, "Перенос файлов", "Не получилось, файлы остались на месте:\n" + "\n".join(errors[:5]))

    def restart(self):
        import os
        import subprocess
        import sys
        from . import resources
        cmd = [sys.executable] + ([] if resources.FROZEN else [str(resources.SOURCE_ROOT / "main.py")]) + ["--wait"]
        subprocess.Popen(cmd, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}, close_fds=True)
        self.quit()

    # ------------------------------------------------------------ обновления

    def _auto_check_updates(self):
        import time
        from . import updater
        d = self.config.data
        if not updater.FROZEN or not d.get("auto_update", True) or time.time() - d.get("update_checked", 0) < updater.DAY:
            return
        d["update_checked"] = int(time.time())
        self.config.save()
        self.check_updates(quiet=True)

    def check_updates(self, quiet=False, parent=None):
        from . import updater
        where = parent or self
        self._checker = updater.Checker()
        self._checker.found.connect(lambda info: self._offer_update(info, quiet, where))
        if not quiet:
            self._checker.nothing.connect(lambda: QMessageBox.information(
                where, "Обновления", f"У тебя последняя версия: {updater.VERSION}."))
            self._checker.failed.connect(lambda e: QMessageBox.warning(
                where, "Обновления", f"Не получилось проверить обновления.\n\n{e}"))
        self._checker.run()

    def _offer_update(self, info, quiet, where):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from . import updater
        if quiet and info["version"] == self.config.data.get("skip_version"):
            return
        box = QMessageBox(where)
        box.setWindowTitle("Обновление")
        box.setText(f"Вышла версия {info['version']}, у тебя {updater.VERSION}.")
        box.setInformativeText(info["notes"] or "")
        can = updater.FROZEN and bool(info["url"])
        go = box.addButton("Обновить" if can else "Открыть страницу", QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton("Пропустить эту версию", QMessageBox.ButtonRole.RejectRole) if quiet else None
        box.addButton("Позже", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is skip:
            self.config.data["skip_version"] = info["version"]
            self.config.save()
        elif box.clickedButton() is go:
            if can:
                self._download_update(info, where)
            else:
                QDesktopServices.openUrl(QUrl(info["page"]))

    def _download_update(self, info, where):
        from PySide6.QtWidgets import QProgressDialog
        from . import updater
        dlg = QProgressDialog("Скачиваю обновление…", "Отмена", 0, 100, where)
        dlg.setWindowTitle("Обновление")
        dlg.setMinimumDuration(0)
        self._loader = updater.Downloader(info)
        self._loader.progress.connect(dlg.setValue)
        dlg.canceled.connect(lambda: setattr(self._loader, "stop", True))

        def done(path):
            dlg.close()
            updater.install(Path(path))
            self.quit()

        def failed(e):
            dlg.close()
            if not self._loader.stop:
                QMessageBox.warning(where, "Обновление", f"Обновление не скачалось, ничего не поменялось.\n\n{e}")
        self._loader.done.connect(done)
        self._loader.failed.connect(failed)
        self._loader.run()

    def _switch_library(self):
        self.library = Library(self.config.library)
        self._apply_config()
        self.storage_page.set_library(self.library)
        self.project_page.project = None
        self.refresh()
        self.show_folder("home")
        self._update_storage_badge()

    def move_library(self, parent=None) -> bool:
        """Перенести всю библиотеку в другую папку. True, если перенесли."""
        import threading
        from . import library_move as lm
        parent = parent or self
        old = Path(self.config.library)
        if lm.blender_running():
            if QMessageBox.question(parent, "Блендер открыт",
                                    "Блендер сейчас открыт. Если он что-то сохранит или отрендерит во время переноса, "
                                    "файл может уйти в старую папку.\n\nЗакрой Блендер и нажми «Да», чтобы продолжить.") \
                    != QMessageBox.StandardButton.Yes:
                return False
        start = str(Path.home())
        chosen = QFileDialog.getExistingDirectory(parent, "Куда перенести библиотеку", start)
        if not chosen:
            return False
        target = lm.suggest_target(Path(chosen), old)
        err = lm.check_target(old, target)
        if err:
            QMessageBox.warning(parent, "Перенос библиотеки", err)
            return False
        if lm.is_onedrive(target) and QMessageBox.question(
                parent, "Это тоже OneDrive",
                f"{target}\n\nЭта папка тоже в OneDrive, рендеры будут закачиваться в облако. Всё равно перенести сюда?") \
                != QMessageBox.StandardButton.Yes:
            return False
        files, size = lm.scan(old)
        if QMessageBox.question(parent, "Перенос библиотеки",
                                f"Перенести всё ({files} {plural(files, 'файл', 'файла', 'файлов')}, {fmt_size(size)})\n\n"
                                f"из  {old}\nв  {target}\n\nПроекты, рендеры, временные кадры и корзина переедут вместе, "
                                "пути в проектах и папки на рабочем столе обновятся сами.") \
                != QMessageBox.StandardButton.Yes:
            return False

        # пока переносим — ничего не пишем в старую папку
        self.timer.stop()
        self.project_page._flush()
        self.project_page.project = None
        self.stack.setCurrentWidget(self.dashboard)
        mover = lm.Mover(old, target)
        dlg = QProgressDialog("Переношу библиотеку…", None, 0, 1000, parent)
        dlg.setWindowTitle("Перенос библиотеки")
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.setMinimumWidth(460)
        dlg.show()
        th = threading.Thread(target=mover.run, daemon=True)
        th.start()
        while not mover.finished:
            dlg.setValue(int(1000 * mover.done / max(1, mover.total)))
            dlg.setLabelText(f"Переношу: {mover.current}\n{fmt_size(mover.done)} из {fmt_size(mover.total)}")
            QApplication.processEvents()
            th.join(0.05)
        dlg.close()

        moved_any = (target / "projects").is_dir()
        if moved_any:
            self.config.library = str(target)
            self.config.save()  # сразу: Блендер берёт папку библиотеки из этого файла
            self._switch_library()
            try:
                lm.relink_desktop(self.projects)
            except OSError as e:
                mover.errors.append(f"папки на рабочем столе: {e}")
        self.timer.start()
        if mover.errors:
            QMessageBox.warning(parent, "Перенос библиотеки",
                                "Перенёс, но не всё прошло гладко:\n\n" + "\n".join(mover.errors[:8])
                                + f"\n\nТо, что не перенеслось, осталось в:\n{old}")
        else:
            QMessageBox.information(parent, "Готово", f"Библиотека теперь здесь:\n{target}"
                                    + ("\n\nСтарые файлы на всякий случай лежат в Корзине Windows." if mover.copied else ""))
            if self.tray:
                self.tray.showMessage("Библиотека перенесена", str(target), T.app_icon(), 5000)
        return moved_any

    def sync_addon(self):
        """Аддон сам ставится/обновляется во всех версиях Блендера. Сообщаем, только если что-то поменялось."""
        from . import addon_sync
        try:
            report = addon_sync.sync(self.blender_exe(ask=False))
        except Exception as e:
            print("[Блокнот 3D] аддон:", e)
            return
        if report["written"] and self.tray:
            vers = ", ".join(report["written"])
            self.tray.showMessage("Аддон для Блендера готов",
                                  f"Версия {report['version']} стоит в Блендере {vers} и работает во всех проектах. "
                                  "Если Блендер открыт, перезапусти его.", T.app_icon(), 8000)

    def show_normal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit(self):
        self.quitting = True
        self.project_page._flush()
        QApplication.quit()

    def closeEvent(self, e):
        self.project_page._flush()
        if self.tray and not self.quitting:
            e.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage("Блокнот 3D работает в трее",
                                      "Слежу за рендерами. Выход: правый клик по иконке → Выход.",
                                      T.app_icon(), 5000)
            return
        super().closeEvent(e)
