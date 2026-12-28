"""Диалоги: идея проекта, новый проект, настройки, мелкие правки."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QProcess, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QDateEdit, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import blender
from . import theme as T
from .lang import LANG
from .widgets import (C, Cover, FlowLayout, RemovableCover, btn, ico, lbl, load_pixmap, move_to_recycle_bin,
                      open_path, styled)

MOODS = ["уютное", "мрачное", "сказочное", "постапок", "мультяшное", "реализм", "минимализм",
         "киберпанк", "природа", "лоу-поли"]


def field(title: str, widget: QWidget) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(lbl(title, C["accent_light"], 12))
    lay.addWidget(widget)
    return w


class BaseDialog(QDialog):
    def __init__(self, parent, title: str, icon_name: str, width=520):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        head = styled(QFrame(), "head", f"background: #0e1913; border-bottom: 1px solid #1f3a2a;")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.addWidget(ico(icon_name, 18, C["accent"]))
        hl.addWidget(lbl(title, C["bright"], 15))
        hl.addStretch(1)
        outer.addWidget(head)
        body = QWidget()
        self.body = QVBoxLayout(body)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(12)
        outer.addWidget(body)
        self.buttons = QHBoxLayout()
        self.buttons.setContentsMargins(16, 0, 16, 16)
        self.buttons.addStretch(1)
        outer.addLayout(self.buttons)

    def add_ok_cancel(self, ok_text="Сохранить"):
        cancel = btn("Отмена")
        cancel.clicked.connect(self.reject)
        ok = btn(ok_text, "check", accent=True)
        ok.setDefault(True)
        ok.clicked.connect(self._try_accept)
        self.buttons.addWidget(cancel)
        self.buttons.addWidget(ok)

    def _try_accept(self):
        self.accept()


# ------------------------------------------------------------------ идея

class IdeaDialog(BaseDialog):
    def __init__(self, parent, project):
        super().__init__(parent, "Идея проекта", "bulb", 560)
        self.project = project
        idea = project.data["idea"]

        self.logline = QLineEdit(idea.get("logline", ""))
        self.logline.setPlaceholderText("Добрый ремонтный робот в заброшенной теплице")
        self.body.addWidget(field("Одной строкой", self.logline))

        self.desc = QPlainTextEdit(idea.get("description", ""))
        self.desc.setPlaceholderText("О чём проект, что хочешь показать, какой будет финальный кадр")
        self.desc.setMinimumHeight(120)
        self.body.addWidget(field("Описание", self.desc))

        moods_box = QWidget()
        self.moods_flow = FlowLayout(moods_box, 6)
        self.mood_buttons: list[QPushButton] = []
        chosen = list(idea.get("moods") or [])
        for m in MOODS + [m for m in chosen if m not in MOODS]:
            self._add_mood(m, m in chosen)
        add_row = QHBoxLayout()
        self.mood_input = QLineEdit()
        self.mood_input.setPlaceholderText("Своё настроение")
        self.mood_input.returnPressed.connect(self._new_mood)
        add_btn = btn("", "add", tip="Добавить настроение")
        add_btn.clicked.connect(self._new_mood)
        add_row.addWidget(self.mood_input)
        add_row.addWidget(add_btn)
        mw = QWidget()
        ml = QVBoxLayout(mw)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(moods_box)
        ml.addLayout(add_row)
        self.body.addWidget(field("Настроение", mw))

        self.goal = QLineEdit(idea.get("goal", ""))
        self.goal.setPlaceholderText("Текстуры ржавчины, растения")
        self.body.addWidget(field("Что хочу прокачать", self.goal))

        refs_w = QWidget()
        self.refs_lay = QHBoxLayout(refs_w)
        self.refs_lay.setContentsMargins(0, 0, 0, 0)
        self.refs_lay.setSpacing(6)
        scroll = QScrollArea()
        scroll.setWidget(refs_w)
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(84)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.addWidget(field("Референсы · перетащи картинки в это окно или нажми Ctrl+V", scroll))
        self._fill_refs()
        self.setAcceptDrops(True)
        from PySide6.QtGui import QKeySequence, QShortcut
        sc = QShortcut(QKeySequence.StandardKey.Paste, self)
        sc.activated.connect(self._paste_refs)

        self.add_ok_cancel()

    def _paste_refs(self):
        from .imports import paste_into
        added, _ = paste_into(self.project.refs_dir, "реф")
        if added:
            self._fill_refs()

    def dragEnterEvent(self, e):
        from .imports import has_images
        if has_images(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        from .imports import import_mime
        added, errors = import_mime(e.mimeData(), self.project.refs_dir, "реф")
        e.acceptProposedAction()
        if added:
            self._fill_refs()

    def _add_mood(self, text, on):
        b = QPushButton(text)
        b.setCheckable(True)
        b.setChecked(on)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setStyleSheet(
            f"QPushButton {{ background: transparent; color: #8fb8a0; border: 1px solid {C['border']};"
            f" border-radius: 12px; padding: 3px 11px; font-size: 12px; }}"
            f"QPushButton:checked {{ background: {C['accent_dark']}; color: #b8f5d0; border-color: {C['accent']}; }}")
        self.moods_flow.addWidget(b)
        self.mood_buttons.append(b)

    def _new_mood(self):
        t = self.mood_input.text().strip().lower()
        if not t:
            return
        for b in self.mood_buttons:
            if b.text() == t:
                b.setChecked(True)
                break
        else:
            self._add_mood(t, True)
        self.mood_input.clear()

    def _fill_refs(self):
        while self.refs_lay.count():
            it = self.refs_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for path in self.project.refs():
            c = RemovableCover(76, 76, 6)
            c.set_pixmap(load_pixmap(path, 200))
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.setToolTip(f"{path.name}\nклик: открыть · крестик: удалить")
            c.clicked.connect(lambda p=path: open_path(p))
            c.remove_requested.connect(lambda p=path: self._remove_ref(p))
            self.refs_lay.addWidget(c)
        add = QPushButton()
        add.setIcon(T.icon("add", 18, C["accent_light"]))
        add.setFixedSize(76, 76)
        add.setToolTip("Добавить картинки-референсы")
        add.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px dashed #3a6b4f; border-radius: 6px; }}"
                          f"QPushButton:hover {{ background: {C['accent_soft']}; }}")
        add.clicked.connect(self._add_refs)
        self.refs_lay.addWidget(add)
        self.refs_lay.addStretch(1)

    def _remove_ref(self, path):
        if not move_to_recycle_bin(path):
            try:
                self.project.discard_file(path)
            except OSError:
                return
        self._fill_refs()

    def _add_refs(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Референсы", "", "Картинки (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if files:
            self.project.import_files(files, self.project.refs_dir)
            self._fill_refs()

    def _try_accept(self):
        idea = self.project.data["idea"]
        idea["logline"] = self.logline.text().strip()
        idea["description"] = self.desc.toPlainText().strip()
        idea["moods"] = [b.text() for b in self.mood_buttons if b.isChecked()]
        idea["goal"] = self.goal.text().strip()
        self.project.log("Обновлена идея", "idea")
        self.project.save()
        self.accept()


# ------------------------------------------------------------------ новый проект

class NewProjectDialog(BaseDialog):
    def __init__(self, parent, status="active", has_blender=True):
        super().__init__(parent, "Новый проект", "add", 500)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Робот v3")
        self.body.addWidget(field("Название", self.name))

        self.tags = QLineEdit()
        self.tags.setPlaceholderText("персонаж, заказ")
        self.body.addWidget(field("Теги через запятую", self.tags))

        sw = QWidget()
        sl = QHBoxLayout(sw)
        sl.setContentsMargins(0, 0, 0, 0)
        self.status_group = QButtonGroup(self)
        for key, title in (("active", "В работе"), ("idea", "Идеи")):
            r = QRadioButton(title)
            r.setProperty("key", key)
            r.setChecked(key == (status if status in ("active", "idea") else "active"))
            self.status_group.addButton(r)
            sl.addWidget(r)
        sl.addStretch(1)
        self.body.addWidget(field("Папка", sw))

        bw = QWidget()
        bl = QVBoxLayout(bw)
        bl.setContentsMargins(0, 0, 0, 0)
        self.blend_group = QButtonGroup(self)
        self.r_existing = QRadioButton("Выбрать существующий .blend")
        self.r_new = QRadioButton("Создать новый .blend в папке проекта")
        self.r_none = QRadioButton("Пока без файла")
        for r in (self.r_existing, self.r_new, self.r_none):
            self.blend_group.addButton(r)
            bl.addWidget(r)
        self.r_new.setEnabled(has_blender)
        (self.r_new if has_blender else self.r_none).setChecked(True)
        row = QHBoxLayout()
        self.blend_path = QLineEdit()
        self.blend_path.setPlaceholderText("Путь к .blend")
        pick = btn("Обзор…")
        pick.clicked.connect(self._pick)
        row.addWidget(self.blend_path)
        row.addWidget(pick)
        bl.addLayout(row)
        self.body.addWidget(field("Файл Блендера", bw))
        self.error = lbl("", C["danger"], 12)
        self.body.addWidget(self.error)
        self.name.textChanged.connect(lambda: self.error.setText(""))
        self.add_ok_cancel("Создать")

    def _pick(self):
        f, _ = QFileDialog.getOpenFileName(self, "Файл проекта", "", "Blender (*.blend)")
        if f:
            self.blend_path.setText(f)
            self.r_existing.setChecked(True)

    def _try_accept(self):
        if not self.name.text().strip():
            self.error.setText("Впиши название проекта")
            self.name.setFocus()
            return
        if self.r_existing.isChecked() and not Path(self.blend_path.text().strip()).is_file():
            self.error.setText("Выбери существующий .blend или другой вариант")
            return
        self.accept()

    def result_data(self) -> dict:
        status = next(b.property("key") for b in self.status_group.buttons() if b.isChecked())
        mode = "existing" if self.r_existing.isChecked() else "new" if self.r_new.isChecked() else "none"
        return {
            "name": self.name.text().strip(),
            "tags": [t.strip() for t in self.tags.text().split(",") if t.strip()],
            "status": status,
            "blend_mode": mode,
            "blend_path": self.blend_path.text().strip(),
        }


# ------------------------------------------------------------------ мелкие правки

class ListDialog(BaseDialog):
    """Список строк по одной на строку (этапы) или через запятую (теги)."""

    def __init__(self, parent, title, icon_name, items, hint, multiline=True):
        super().__init__(parent, title, icon_name, 420)
        self.multiline = multiline
        if multiline:
            self.edit = QPlainTextEdit("\n".join(items))
            self.edit.setMinimumHeight(180)
        else:
            self.edit = QLineEdit(", ".join(items))
        self.body.addWidget(field(hint, self.edit))
        self.add_ok_cancel()

    def values(self) -> list[str]:
        text = self.edit.toPlainText() if self.multiline else self.edit.text()
        sep = "\n" if self.multiline else ","
        return [t.strip() for t in text.split(sep) if t.strip()]


class DeadlineDialog(BaseDialog):
    def __init__(self, parent, current: str):
        super().__init__(parent, "Дедлайн", "calendar", 360)
        self.enabled = QCheckBox("Есть дедлайн")
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("dd.MM.yyyy")
        try:
            d = date.fromisoformat(current)
            self.date.setDate(QDate(d.year, d.month, d.day))
            self.enabled.setChecked(True)
        except (TypeError, ValueError):
            self.date.setDate(QDate.currentDate().addDays(14))
        self.date.setEnabled(self.enabled.isChecked())
        self.enabled.toggled.connect(self.date.setEnabled)
        self.body.addWidget(self.enabled)
        self.body.addWidget(self.date)
        self.add_ok_cancel()

    def value(self) -> str:
        return self.date.date().toString("yyyy-MM-dd") if self.enabled.isChecked() else ""


# ------------------------------------------------------------------ настройки

class SettingsDialog(BaseDialog):
    def __init__(self, parent, config):
        super().__init__(parent, "Настройки", "settings", 600)
        self.config = config

        lib_row = QHBoxLayout()
        self.library = QLineEdit(str(config.library))
        self.library.setReadOnly(True)
        self.library.setToolTip("Чтобы сменить папку вместе со всеми проектами, нажми «Выбрать папку»")
        b1 = btn("Выбрать папку…", "upload", accent=True,
                 tip="Перенести все проекты, рендеры и кадры в другую папку. Пути обновятся сами.")
        b1.clicked.connect(self._move_library)
        b0 = btn("", "folder_open", tip="Открыть папку библиотеки")
        b0.clicked.connect(lambda: open_path(Path(self.library.text())))
        b_other = btn("", "link", tip="Открыть другую, уже существующую библиотеку (без переноса)")
        b_other.clicked.connect(self._pick_library)
        lib_row.addWidget(self.library)
        lib_row.addWidget(b0)
        lib_row.addWidget(b_other)
        lib_row.addWidget(b1)
        lw = QWidget()
        lw.setLayout(lib_row)
        lib_row.setContentsMargins(0, 0, 0, 0)
        self.body.addWidget(field("Папка, где хранятся все проекты", lw))
        self.lib_warn = lbl("", C["warn_icon"], 12, wrap=True)
        self.body.addWidget(self.lib_warn)
        self._update_lib_warn()

        exe_row = QHBoxLayout()
        exe_row.setContentsMargins(0, 0, 0, 0)
        self.exe = QLineEdit(config.blender_exe or blender.find_blender())
        self.exe.setPlaceholderText("C:\\…\\blender.exe")
        b2 = btn("Обзор…")
        b2.clicked.connect(self._pick_exe)
        b3 = btn("Найти", "search")
        b3.clicked.connect(lambda: self.exe.setText(blender.find_blender() or self.exe.text()))
        exe_row.addWidget(self.exe)
        exe_row.addWidget(b2)
        exe_row.addWidget(b3)
        ew = QWidget()
        ew.setLayout(exe_row)
        self.body.addWidget(field("Блендер", ew))

        addon = styled(QFrame(), "addon", f"background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 8px;")
        al = QVBoxLayout(addon)
        al.setContentsMargins(12, 10, 12, 10)
        al.addWidget(lbl("Аддон для Блендера", C["bright"], 13))
        al.addWidget(lbl("Ставить ничего не нужно: программа сама кладёт аддон в автозагрузку каждой версии "
                         "Блендера и сама его обновляет. Он работает во всех проектах сразу: считает время, "
                         "следит за рендером, собирает статистику и складывает рендеры в Хранилище.",
                         C["muted"], 12, wrap=True))
        self.install_status = lbl("", C["muted"], 12, wrap=True)
        al.addWidget(self.install_status)
        row = QHBoxLayout()
        self.install_btn = btn("Проверить и обновить", "refresh")
        self.install_btn.clicked.connect(self._install)
        show = btn("Показать файл аддона", "folder_open")
        show.clicked.connect(lambda: open_path(blender.ADDON_FILE.parent))
        row.addWidget(self.install_btn)
        row.addWidget(show)
        row.addStretch(1)
        al.addLayout(row)
        self.body.addWidget(addon)
        self._show_addon_status()

        from PySide6.QtWidgets import QComboBox, QGridLayout
        look = QGridLayout()
        look.setHorizontalSpacing(12)
        look.setVerticalSpacing(8)

        def combo(row, col, title, items, value):
            box = QComboBox()
            for text, key in items:
                box.addItem(text, key)
            box.setCurrentIndex(max(0, box.findData(value)))
            look.addWidget(field(title, box), row, col)
            return box
        data = config.data
        self.lang = combo(0, 0, "Язык · Language", [
            ("Русский", "ru"),  # keep
            ("English", "en")], data.get("lang", LANG))
        self.tint = combo(0, 1, "Цвет программы", [
            ("Зелёный", "green"), ("Бирюзовый", "teal"), ("Синий", "blue"), ("Фиолетовый", "purple"),
            ("Розовый", "pink"), ("Оранжевый", "orange"), ("Серый", "grey")], data.get("tint", "green"))
        self.layout_box = combo(1, 0, "Где хранить рендеры и рефы новых проектов", [
            ("В общем хранилище", "storage"),
            ("Внутри папки проекта", "project"),
            ("Рядом с .blend-файлом", "blend")], data.get("layout", "storage"))
        self.layout_box.setToolTip("Внутри папки проекта: Ref, Texture, Prerenders, Renders и сам .blend\n"
                                   "Рядом с .blend-файлом: те же папки там, где лежит твой .blend")
        self.layout_all = QCheckBox("Переделать и уже созданные проекты")
        look.addWidget(self.layout_all, 1, 1, Qt.AlignmentFlag.AlignBottom)
        self.body.addLayout(look)
        self.outside = QCheckBox("Сохранять рендеры в своей папке, а не в программе")
        self.outside.setChecked(bool(data.get("renders_outside") and data.get("renders_folder")))
        self.body.addWidget(self.outside)
        self.out_box = QWidget()
        ol = QVBoxLayout(self.out_box)
        ol.setContentsMargins(24, 0, 0, 0)
        ol.setSpacing(4)
        out_row = QHBoxLayout()
        self.out_dir = QLineEdit(data.get("renders_folder", ""))
        self.out_dir.setReadOnly(True)
        out_row.addWidget(self.out_dir)
        b4 = btn("Выбрать…")
        b4.clicked.connect(self._pick_outside)
        out_row.addWidget(b4)
        ol.addLayout(out_row)
        self.out_note = lbl("", C["muted"], 12, wrap=True)
        ol.addWidget(self.out_note)
        self.body.addWidget(self.out_box)
        self.outside.toggled.connect(self._outside_toggled)
        self._update_outside()
        self.desktop = QCheckBox("Создавать папки проектов на рабочем столе")
        self.desktop.setChecked(bool(data.get("desktop_folders", True)))
        self.body.addWidget(self.desktop)
        self.hide_files = QCheckBox("Скрывать служебные файлы в папках проектов (project.json, live.json)")
        self.hide_files.setChecked(bool(data.get("hide_service", False)))
        self.body.addWidget(self.hide_files)
        from .updater import VERSION
        upd = QHBoxLayout()
        self.updates = QCheckBox("Проверять обновления при запуске")
        self.updates.setChecked(bool(data.get("auto_update", True)))
        upd.addWidget(self.updates)
        upd.addStretch(1)
        upd.addWidget(lbl(f"Версия {VERSION}", C["muted"], 12))
        ubtn = btn("Проверить сейчас", "link")
        ubtn.clicked.connect(lambda: self.parent().check_updates(parent=self) if hasattr(self.parent(), "check_updates") else None)
        upd.addWidget(ubtn)
        self.body.addLayout(upd)

        sc = styled(QFrame(), "sc", f"background: {C['card2']}; border: 1px solid {C['border']}; border-radius: 8px;")
        sl = QHBoxLayout(sc)
        sl.setContentsMargins(12, 10, 12, 10)
        stext = QVBoxLayout()
        stext.addWidget(lbl("Ярлык на рабочем столе", C["bright"], 13))
        self.shortcut_status = lbl("Если перенёс папку с программой, создай ярлык заново.", C["muted"], 12, wrap=True)
        stext.addWidget(self.shortcut_status)
        sl.addLayout(stext, 1)
        sbtn = btn("Создать ярлык", "link")
        sbtn.clicked.connect(self._shortcut)
        sl.addWidget(sbtn)
        self.body.addWidget(sc)
        self.add_ok_cancel()
        self.proc: QProcess | None = None

    def _shortcut(self):
        from .shortcut import create_desktop_shortcut
        try:
            create_desktop_shortcut()
            self.shortcut_status.setText("Готово: «Блокнот 3D» на рабочем столе.")
            self.shortcut_status.setStyleSheet(f"color: {C['accent']}; font-size: 12px;")
        except Exception as e:
            self.shortcut_status.setText(f"Не получилось: {e}")
            self.shortcut_status.setStyleSheet(f"color: {C['danger']}; font-size: 12px;")

    def _outside_toggled(self, on):
        if on and not self.out_dir.text() and not self._pick_outside():
            self.outside.setChecked(False)
        self._update_outside()

    def _pick_outside(self) -> bool:
        from .storage import norm_path
        d = QFileDialog.getExistingDirectory(self, "Куда сохранять рендеры", self.out_dir.text() or str(Path.home()))
        if not d:
            return False
        lib = norm_path(self.library.text())
        if norm_path(d) == lib or norm_path(d).startswith(lib + os.sep):
            QMessageBox.information(self, "Папка для рендеров", "Эта папка внутри самой программы. Выбери другую, "
                                    "например на другом диске или в «Видео».")
            return False
        self.out_dir.setText(str(Path(d)))
        self._update_outside()
        return True

    def _update_outside(self):
        from .library_move import is_onedrive
        d = self.out_dir.text()
        self.out_box.setVisible(self.outside.isChecked())
        text, color = ("Для каждого проекта тут появится папка с его именем: Renders, Prerenders и Frames. "
                       "Рендеры, которые уже есть, останутся где лежат."), C["muted"]
        if d and not Path(d).is_dir():
            text, color = ("⚠ Папка сейчас не найдена (может, диск не подключён). Пока её нет, рендеры идут в программу."), \
                C["warn_icon"]
        elif d and is_onedrive(d):
            text, color = "⚠ Папка лежит в OneDrive: рендеры будут закачиваться в облако и съедать там место.", C["warn_icon"]
        self.out_note.setText(text)
        self.out_note.setStyleSheet(f"color: {color}; font-size: 12px;")

    def _pick_library(self):
        d = QFileDialog.getExistingDirectory(self, "Открыть другую библиотеку (проекты не переносятся)", self.library.text())
        if d:
            self.library.setText(d)
            self._update_lib_warn()

    def _move_library(self):
        win = self.parent()
        if hasattr(win, "move_library") and win.move_library(self):
            self.library.setText(str(self.config.library))
            self._update_lib_warn()

    def _update_lib_warn(self):
        from .library_move import is_onedrive
        if is_onedrive(self.library.text()):
            self.lib_warn.setText("⚠ Библиотека лежит в OneDrive: рендеры и кадры анимации будут закачиваться в облако "
                                  "и съедать место. Лучше нажать «Выбрать папку…» и выбрать обычную папку.")
            self.lib_warn.show()
        else:
            self.lib_warn.hide()

    def _pick_exe(self):
        f, _ = QFileDialog.getOpenFileName(self, "blender.exe", "", "blender.exe (blender.exe);;Программы (*.exe)")
        if f:
            self.exe.setText(f)

    def _show_addon_status(self, report=None):
        from . import addon_sync
        st = addon_sync.status(self.exe.text().strip())
        if report and report["errors"]:
            text, color = "Не получилось записать: " + "; ".join(report["errors"][:3]), C["danger"]
        elif not st:
            text, color = ("Блендер на компе пока не найден. Укажи blender.exe выше или запусти Блендер один раз, "
                           "потом нажми «Проверить и обновить»."), C["warn_icon"]
        elif all(v for _, v in st):
            vers = ", ".join(b for b, _ in st)
            text = f"✓ Работает в Блендере {vers}" + (f" (аддон {st[-1][1]})" if st[-1][1] != "?" else "")
            if report and report["written"]:
                text += ". Только что обновил: если Блендер открыт, перезапусти его."
            color = C["accent"]
        else:
            missing = ", ".join(b for b, v in st if not v)
            text, color = f"Ещё не стоит в Блендере {missing}: нажми «Проверить и обновить».", C["warn_icon"]
        self.install_status.setText(text)
        self.install_status.setStyleSheet(f"color: {color}; font-size: 12px;")

    def _install(self):
        from . import addon_sync
        try:
            report = addon_sync.sync(self.exe.text().strip())
        except Exception as e:
            report = {"errors": [str(e)], "written": []}
        self._show_addon_status(report)

    def _try_accept(self):
        self.config.library = self.library.text().strip() or str(self.config.library)
        self.config.blender_exe = self.exe.text().strip()
        self.config.data.update(lang=self.lang.currentData(), tint=self.tint.currentData(),
                                layout=self.layout_box.currentData(), desktop_folders=self.desktop.isChecked(),
                                auto_update=self.updates.isChecked(), hide_service=self.hide_files.isChecked())
        out = self.out_dir.text()
        seen = [x for x in self.config.data.get("renders_seen") or [] if x != out]
        self.config.data.update(renders_outside=self.outside.isChecked() and bool(out), renders_folder=out)
        if self.outside.isChecked() and out:
            self.config.data["renders_seen"] = [*seen, out]
        self.config.save()
        self.accept()
