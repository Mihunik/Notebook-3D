"""Папка «Большие проекты», блок «Связанные проекты» на странице проекта и их диалоги."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLineEdit, QMenu,
                               QRadioButton, QScrollArea, QVBoxLayout, QWidget)

from . import links
from . import theme as T
from .dialogs import BaseDialog, field
from .storage import STATUS_TITLES
from .widgets import (C, Bar, ClickFrame, Cover, FlowLayout, btn, clear_layout, ico, lbl, plural, project_cover,
                      section_title, styled)

ROLES = {links.PARTS: "Часть", links.OWNER: "Всё вместе", links.RELATED: "Связан"}


def state_text(p) -> str:
    if p.status == "done":
        return "готово"
    if p.status == "idea":
        return "идея"
    return f"{p.stage_name} · {round(p.progress() * 100)}%"


# ------------------------------------------------------------------ диалоги

class ProjectChecks(QScrollArea):
    """Список проектов с галочками."""

    def __init__(self, projects, note=lambda p: ""):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(2, 4, 2, 4)
        v.setSpacing(9)
        self.boxes = []
        for p in projects:
            extra = note(p)
            text = f"{p.name}   ·   {STATUS_TITLES[p.status]}" + (f"   ·   {extra}" if extra else "")
            b = QCheckBox(text.replace("&", "&&"))
            v.addWidget(b)
            self.boxes.append((p, b))
        v.addStretch(1)
        self.setWidget(w)
        self.setFixedHeight(min(260, max(60, 28 * len(self.boxes) + 16)))

    def chosen(self) -> list:
        return [p for p, b in self.boxes if b.isChecked() and b.isEnabled()]


class LinkDialog(BaseDialog):
    """Связать открытый проект с другими."""

    def __init__(self, parent, project, projects):
        super().__init__(parent, "Связать проекты", "link", 480)
        now = {q.id: role for role, q in links.linked(project, projects)}
        others = [p for p in projects if p.id != project.id]
        if not others:
            self.body.addWidget(lbl("Пока связывать не с чем: создай ещё один проект.", C["soft"], 13, wrap=True))
            close = btn("Понятно", accent=True)
            close.clicked.connect(self.reject)
            self.buttons.addWidget(close)
            return
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.group = QButtonGroup(self)
        name = project.name.replace("&", "&&")
        start = links.OWNER if links.OWNER in now.values() and links.PARTS not in now.values() else links.PARTS
        for key, text in ((links.PARTS, f"В «{name}» всё собирается вместе, выбранные — его части"),
                          (links.OWNER, f"«{name}» — часть выбранного проекта"),
                          (links.RELATED, "Просто связаны, главного нет")):
            r = QRadioButton(text)
            r.setProperty("key", key)
            r.setChecked(key == start)
            self.group.addButton(r)
            v.addWidget(r)
        self.body.addWidget(field("Как они связаны", w))
        self.list = ProjectChecks(others, lambda p: f"сейчас: {ROLES[now[p.id]].lower()}" if p.id in now else "")
        self.body.addWidget(field("С чем связать", self.list))
        self.error = lbl("", C["danger"], 12)
        self.body.addWidget(self.error)
        self.add_ok_cancel("Связать")

    def _try_accept(self):
        if not self.list.chosen():
            self.error.setText("Отметь хотя бы один проект")
            return
        self.accept()

    def kind(self) -> str:
        return next(b.property("key") for b in self.group.buttons() if b.isChecked())

    def chosen(self) -> list:
        return self.list.chosen()


class BigDialog(BaseDialog):
    """Собрать большой проект: где всё вместе и из каких частей."""

    def __init__(self, parent, projects):
        super().__init__(parent, "Большой проект", "shapes", 480)
        self.main_box = QComboBox()
        self.main_box.addItem("Создать новый проект", None)
        for p in projects:
            self.main_box.addItem(p.name, p.id)
        self.projects = projects
        self.body.addWidget(field("Где всё собирается вместе", self.main_box))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Общая сцена")
        self.name_field = field("Название", self.name)
        self.body.addWidget(self.name_field)
        self.list = ProjectChecks(projects)
        self.body.addWidget(field("Из каких проектов состоит", self.list))
        self.error = lbl("", C["danger"], 12)
        self.body.addWidget(self.error)
        self.main_box.currentIndexChanged.connect(self._main_changed)
        self.add_ok_cancel("Собрать")

    def _main_changed(self):
        main = self.main_box.currentData()
        self.name_field.setVisible(main is None)
        for p, b in self.list.boxes:
            b.setEnabled(p.id != main)
            b.setVisible(p.id != main)  # сам себе не часть
        self.error.setText("")

    def _try_accept(self):
        if self.main() is None and not self.name.text().strip():
            self.error.setText("Впиши название проекта")
            self.name.setFocus()
            return
        if not self.list.chosen():
            self.error.setText("Отметь хотя бы один проект")
            return
        self.accept()

    def main(self):
        return next((p for p in self.projects if p.id == self.main_box.currentData()), None)

    def chosen(self) -> list:
        return self.list.chosen()


# ------------------------------------------------------------------ блок на странице проекта

class LinkTile(ClickFrame):
    menu_requested = Signal()

    def __init__(self, role, p):
        super().__init__()
        styled(self, "linktile", f"background: {C['card']}; border: 1px solid {C['border']}; border-radius: 10px;")
        self.setFixedSize(262, 62)
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 7, 5, 7)
        h.setSpacing(10)
        cover = Cover(56, 46, 7, "box")
        cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        cover.set_pixmap(project_cover(p, 200))
        h.addWidget(cover)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = lbl("", C["bright"], 13)
        name.setText(name.fontMetrics().elidedText(p.name, Qt.TextElideMode.ElideRight, 140))
        col.addWidget(name)
        text = f"{ROLES[role]} · {state_text(p)}"
        sub = lbl("", C["accent_light"] if role == links.OWNER else C["muted"], 11)
        sub.setText(sub.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 146))
        col.addWidget(sub)
        h.addLayout(col, 1)
        more = btn("", "more", flat=True, tip="Ещё", icon_px=13)
        more.clicked.connect(self.menu_requested)
        h.addWidget(more)
        self.more = more
        self.setToolTip(f"{p.name}\n{text}")

    def contextMenuEvent(self, _):
        self.menu_requested.emit()


class LinksCard(QWidget):
    """«Связанные проекты» на странице проекта."""
    link_clicked = Signal()
    open_clicked = Signal(object)
    launch_clicked = Signal(object)
    unlink_clicked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.addWidget(section_title("Связанные проекты", "link"))
        self.info = lbl("", C["dim"], 12)
        h.addWidget(self.info, 1)
        add = btn("Связать", "add", flat=True, icon_px=12)
        add.setToolTip("Персонаж, фон и общая сцена — разные проекты? Свяжи их, и они появятся в «Больших проектах»")
        add.clicked.connect(self.link_clicked)
        h.addWidget(add)
        v.addLayout(h)
        self.box = QWidget()
        self.flow = FlowLayout(self.box, 8)
        v.addWidget(self.box)
        self._sig = None

    @staticmethod
    def signature(items):
        return [(role, p.id, p.name, state_text(p), str(p.cover_path()), p.blend_path) for role, p in items]

    def set_items(self, items):
        sig = self.signature(items)
        if sig == self._sig:
            return
        self._sig = sig
        clear_layout(self.flow)
        for role, p in items:
            tile = LinkTile(role, p)
            tile.clicked.connect(lambda p=p: self.open_clicked.emit(p))
            tile.menu_requested.connect(lambda t=tile, p=p: self._menu(t, p))
            self.flow.addWidget(tile)
        self.box.setVisible(bool(items))
        own = [p for role, p in items if role == links.PARTS]
        if own:
            done = sum(1 for p in own if p.status == "done")
            self.info.setText(f"частей готово: {done} из {len(own)}")
        else:
            self.info.setText("" if items else "Делаешь одну сцену по частям? Свяжи её проекты")
        self.box.updateGeometry()

    def _menu(self, tile, p):
        m = QMenu(self)
        m.addAction(T.icon("next", 14), "Перейти в проект", lambda: self.open_clicked.emit(p))
        if p.blend_exists():
            m.addAction(T.icon("play", 14), "Открыть в Блендере", lambda: self.launch_clicked.emit(p))
        m.addSeparator()
        m.addAction(T.icon("close", 14), "Убрать связь", lambda: self.unlink_clicked.emit(p))
        m.exec(tile.more.mapToGlobal(tile.more.rect().bottomLeft()))


# ------------------------------------------------------------------ папка «Большие проекты»

class GroupBox(QFrame):
    add_clicked = Signal(object)

    def __init__(self, group, make_card):
        super().__init__()
        styled(self, "grp", f"background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 14px;")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 14)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(9)
        h.addWidget(ico("shapes" if group.main else "link", 17, C["accent"]))
        self.title = lbl("", C["bright"], 16)
        h.addWidget(self.title)
        self.info = lbl("", C["muted"], 12)
        h.addWidget(self.info)
        h.addStretch(1)
        if group.main:
            add = btn("Добавить часть", "add", flat=True, icon_px=12)
            add.clicked.connect(lambda: self.add_clicked.emit(self.group.main))
            h.addWidget(add)
        v.addLayout(h)
        self.bar = Bar(C["accent"], 5)
        v.addWidget(self.bar)
        holder = QWidget()
        flow = FlowLayout(holder, 12)
        self.cards = {}
        for p in group.members:
            cell = QWidget()
            c = QVBoxLayout(cell)
            c.setContentsMargins(0, 0, 0, 0)
            c.setSpacing(4)
            role = links.OWNER if p is group.main else links.PARTS if group.main else links.RELATED
            c.addWidget(lbl(ROLES[role], C["accent_light"] if role == links.OWNER else C["dim"], 11))
            self.cards[p.id] = make_card(p)
            c.addWidget(self.cards[p.id])
            flow.addWidget(cell)
        v.addWidget(holder)
        self.update_group(group)

    def update_group(self, g):
        self.group = g
        self.title.setText(self.title.fontMetrics().elidedText(g.title, Qt.TextElideMode.ElideRight, 420))
        self.title.setToolTip(g.title)
        n = len(g.members)
        info = [f"{n} {plural(n, 'проект', 'проекта', 'проектов')}"]
        if g.main:
            info.append(f"частей готово: {g.done} из {len(g.others)}")
        info.append(f"{round(g.progress * 100)}%")
        self.info.setText(" · ".join(info))
        self.bar.set_value(g.progress)
        for p in g.members:
            card = self.cards[p.id]
            card.project = p
            card.accept_cover_drop(p)
            card.refresh()


class BigPage(QWidget):
    new_clicked = Signal()
    add_clicked = Signal(object)

    def __init__(self, make_card):
        super().__init__()
        self.make_card = make_card
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 18, 22, 10)
        v.setSpacing(14)
        head = QHBoxLayout()
        head.addWidget(ico("shapes", 20, C["accent"]))
        head.addWidget(lbl("Большие проекты", C["bright"], 20))
        self.count = lbl("", C["dim"], 13)
        head.addWidget(self.count)
        head.addStretch(1)
        new = btn("Собрать большой проект", "add", accent=True)
        new.clicked.connect(self.new_clicked)
        head.addWidget(new)
        v.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.col = QVBoxLayout(holder)
        self.col.setContentsMargins(0, 0, 0, 0)
        self.col.setSpacing(14)
        self.col.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(holder)
        v.addWidget(self.scroll, 1)
        self.empty = lbl("Здесь живут проекты из нескольких частей: персонаж отдельно, фон отдельно, а потом всё вместе.\n"
                         "Нажми «Собрать большой проект» сверху.", C["dim"], 14, wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty)
        self.boxes: list[GroupBox] = []
        self._keys = None

    def set_groups(self, groups):
        keys = [g.key for g in groups]
        if keys != self._keys:
            self._keys = keys
            clear_layout(self.col)
            self.boxes = []
            for g in groups:
                box = GroupBox(g, self.make_card)
                box.add_clicked.connect(self.add_clicked)
                self.col.addWidget(box)
                self.boxes.append(box)
        else:
            for box, g in zip(self.boxes, groups):
                box.update_group(g)
        self.count.setText(str(len(groups)) if groups else "")
        self.scroll.setVisible(bool(groups))
        self.empty.setVisible(not groups)
