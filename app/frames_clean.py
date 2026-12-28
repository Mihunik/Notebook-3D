"""Кнопка «Удалить все кадры»: убрать из программы кадры анимаций всех проектов.

Ищем только внутри библиотеки. Папки рядом с .blend и своя папка для рендеров не трогаются.
Кадрами считаем всё во «Временных кадрах», а в остальных рендерах — серии картинок с номерами
(от MIN_SERIES штук в одной папке). Видео, .blend и одиночные картинки остаются.
"""
from __future__ import annotations

import os
import re
import shutil
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QMessageBox, QProgressDialog, QRadioButton, QScrollArea, QVBoxLayout,
                               QWidget)

from .dialogs import BaseDialog
from .storage import FINAL_DIR, FRAMES_DIR, IN_PROJECT, RENDER_EXT, STORAGE_DIR, TEST_DIR, VIDEO_EXT, norm_path
from .widgets import C, fmt_size, lbl, move_to_recycle_bin, plural

SEQ_EXT = RENDER_EXT - VIDEO_EXT
MIN_SERIES = 24       # меньше секунды видео за серию кадров не считаем
BUSY_SECONDS = 300    # в папку только что писали: похоже, рендер ещё идёт
SERVICE = {"_info.json", "desktop.ini", "thumbs.db"}


class Series:
    """Кадры одной папки."""

    def __init__(self, folder, files, project, root):
        self.folder, self.project = Path(folder), project
        self.files = [f for f, _s, _t in files]
        self.size = sum(s for _f, s, _t in files)
        self.busy = time.time() - max(t for _f, _s, t in files) < BUSY_SECONDS
        rel = self.folder.relative_to(root)
        name = project.name if project else (rel.parts[0] if rel.parts else self.folder.name)
        rest = rel.parts if root.name == "renders" or (project and project.folder in root.parents) else rel.parts[1:]
        self.title = " · ".join([name, *rest])

    @property
    def has_video(self) -> bool:
        return self.project is None or any(f.suffix.lower() in VIDEO_EXT for f in self.project.render_files())


def _walk(root: Path):
    """(папка, [(путь, размер, время)]). По ссылкам на другие папки не ходим: там может быть чужое."""
    if os.path.isjunction(root) or os.path.islink(root):
        return
    stack = [str(root)]
    while stack:
        d = stack.pop()
        files = []
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_symlink() or e.is_junction():
                        continue
                    if e.is_dir():
                        stack.append(e.path)
                    elif os.path.splitext(e.name)[1].lower() in SEQ_EXT:
                        st = e.stat()
                        files.append((e.path, st.st_size, st.st_mtime))
        except OSError:
            continue
        if files:
            yield d, files


def find(library) -> list[Series]:
    projects = library.scan()
    storage = library.root / STORAGE_DIR
    roots = [(storage / FRAMES_DIR, None, True), (storage / FINAL_DIR, None, False), (storage / TEST_DIR, None, False)]
    for p in projects:
        roots += [(p.folder / IN_PROJECT["frames"], p, True), (p.folder / IN_PROJECT["final"], p, False),
                  (p.folder / IN_PROJECT["test"], p, False)]
        if norm_path(str(p.folder / "renders")) != norm_path(str(p.folder / IN_PROJECT["final"])):
            roots.append((p.folder / "renders", p, False))
    covers = {norm_path(str(p.folder / p.data["cover"])) for p in projects if p.data.get("cover")}
    out = []
    for root, owner, temp in roots:
        for d, files in _walk(root):
            files = [f for f in files if norm_path(f[0]) not in covers]  # обложку проекта оставляем
            if not temp and not (os.path.isfile(os.path.join(d, "_info.json")) and len(files) > 1):
                series: dict = {}
                for f in files:
                    stem, ext = os.path.splitext(os.path.basename(f[0]))
                    m = re.fullmatch(r"(.*?)\d+", stem)
                    if m:
                        series.setdefault((m.group(1).lower(), ext.lower()), []).append(f)
                files = [f for s in series.values() if len(s) >= MIN_SERIES for f in s]
            if not files:
                continue
            p = owner
            if p is None:
                rel = Path(d).relative_to(root).parts
                p = library.project_by_folder_name(rel[0]) if rel else None
            s = Series(d, files, p, root)
            s.busy = s.busy or bool(p and p.render_state().get("active"))
            out.append(s)
    return sorted(out, key=lambda s: s.title.lower())


def bin_room(path: Path) -> int:
    """Сколько байт ещё влезет в Корзину этого диска. Что не влезает, Windows удаляет сразу насовсем."""
    if os.name != "nt":
        return 1 << 62
    import ctypes
    import winreg
    drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    total = shutil.disk_usage(drive).total
    limit = total // 20
    k = ctypes.windll.kernel32
    buf = ctypes.create_unicode_buffer(80)
    try:
        if k.GetVolumeNameForVolumeMountPointW(drive, buf, 80):
            guid = buf.value[buf.value.index("{"):buf.value.index("}") + 1]
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                                                          r"\BitBucket\Volume" + "\\" + guid) as key:
                if winreg.QueryValueEx(key, "NukeOnDelete")[0]:
                    return 0
                limit = winreg.QueryValueEx(key, "MaxCapacity")[0] * 1024 * 1024
    except (OSError, ValueError):
        pass

    class Info(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("size", ctypes.c_int64), ("n", ctypes.c_int64)]
    info = Info(cb=ctypes.sizeof(Info))
    try:
        ctypes.windll.shell32.SHQueryRecycleBinW(drive, ctypes.byref(info))
    except (AttributeError, OSError):
        pass
    return max(0, limit - max(0, info.size))


def remove(series: list[Series], forever: bool, state: dict):
    """Удалить кадры. state: done — сколько файлов прошли, failed — что не вышло, stop — попросили остановиться."""
    for s in series:
        files = set(s.files)
        try:
            inside = {e.path for e in os.scandir(s.folder)}
        except OSError:
            inside = set()
        extra = [p for p in inside - files if os.path.basename(p).lower() not in SERVICE]
        if not forever and not extra and files:  # в папке только кадры: убираем её целиком, так быстрее
            if state.get("stop"):
                return
            if move_to_recycle_bin(s.folder):
                state["done"] += len(files)
                state["bytes"] += s.size
                continue
        ok = 0
        for f in s.files:
            if state.get("stop"):
                return
            try:
                size = os.path.getsize(f)
                if forever:
                    os.unlink(f)
                elif not move_to_recycle_bin(f):
                    raise OSError(f)
                state["bytes"] += size
                ok += 1
            except FileNotFoundError:
                ok += 1
            except OSError:
                state["failed"].append(f)
            state["done"] += 1
        if ok == len(s.files) and not extra:
            for name in SERVICE:
                try:
                    os.unlink(s.folder / name)
                except OSError:
                    pass
            try:
                s.folder.rmdir()  # только пустую
            except OSError:
                pass


class CleanDialog(BaseDialog):
    def __init__(self, parent, series: list[Series], library):
        super().__init__(parent, "Удалить все кадры", "delete", 600)
        self.series = series
        self.body.addWidget(lbl("Удалю отмеченные кадры. Видео, .blend и одиночные картинки останутся, "
                                "папки вне программы не трогаю.", C["soft"], 13, wrap=True))
        box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(6)
        self.checks = []
        for s in series:
            n = len(s.files)
            c = QCheckBox(f"{s.title}  —  {n} {plural(n, 'кадр', 'кадра', 'кадров')} · {fmt_size(s.size)}"
                          + ("  ·  сейчас рендерится" if s.busy else "" if s.has_video else "  ·  видео не собрано"))
            c.setToolTip(str(s.folder))
            c.setChecked(not s.busy)
            c.setEnabled(not s.busy)
            c.toggled.connect(self._update)
            self.checks.append(c)
            v.addWidget(c)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(box)
        scroll.setFixedHeight(min(320, 24 + 28 * len(series)))
        self.body.addWidget(scroll)
        self.room = bin_room(library.root)
        self.to_bin = QRadioButton("Убрать в Корзину Windows (можно вернуть; место освободится, когда очистишь Корзину)")
        self.forever = QRadioButton("Удалить насовсем (вернуть нельзя, место освободится сразу)")
        self.to_bin.setChecked(True)
        self.body.addWidget(self.to_bin)
        self.body.addWidget(self.forever)
        self.note = lbl("", C["warn_icon"], 12, wrap=True)
        self.body.addWidget(self.note)
        self.add_ok_cancel("Удалить")
        self.ok = self.buttons.itemAt(self.buttons.count() - 1).widget()
        self._update()

    def chosen(self) -> list[Series]:
        return [s for s, c in zip(self.series, self.checks) if c.isChecked()]

    def _update(self):
        got = self.chosen()
        size, n = sum(s.size for s in got), sum(len(s.files) for s in got)
        self.ok.setEnabled(bool(got))
        self.ok.setText(f"Удалить {n} {plural(n, 'кадр', 'кадра', 'кадров')} · {fmt_size(size)}" if got else "Удалить")
        fits = size <= self.room
        self.to_bin.setEnabled(fits)
        if not fits:
            self.forever.setChecked(True)
        notes = []
        if not fits:
            notes.append(f"В Корзину столько не влезет: там осталось {fmt_size(self.room)}.")
        if any(not s.has_video for s in got):
            notes.append("Там, где «видео не собрано», готового ролика в проекте нет: после удаления кадры придётся рендерить заново.")
        self.note.setText("\n".join(notes))
        self.note.setVisible(bool(notes))

    def _try_accept(self):
        got = self.chosen()
        if not got:
            return
        if self.forever.isChecked():
            n = sum(len(s.files) for s in got)
            q = QMessageBox(self)
            q.setIcon(QMessageBox.Icon.Warning)
            q.setWindowTitle("Удалить насовсем")
            q.setText(f"Удалить насовсем {n} {plural(n, 'кадр', 'кадра', 'кадров')} ({fmt_size(sum(s.size for s in got))})?")
            q.setInformativeText("Вернуть их будет нельзя.")
            yes = q.addButton("Удалить насовсем", QMessageBox.ButtonRole.DestructiveRole)
            no = q.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
            q.setDefaultButton(no)
            q.exec()
            if q.clickedButton() is not yes:
                return
        self.accept()


def run(parent, library) -> bool:
    """Показать список и удалить отмеченное. True, если что-то удаляли."""
    series = find(library)
    if not series:
        QMessageBox.information(parent, "Удалить все кадры", "Кадров анимаций в программе нет, удалять нечего.")
        return False
    d = CleanDialog(parent, series, library)
    if not d.exec():
        return False
    got, forever = d.chosen(), d.forever.isChecked()
    total = sum(len(s.files) for s in got)
    state = {"done": 0, "bytes": 0, "failed": [], "stop": False}
    bar = QProgressDialog("Удаляю кадры…", "Остановить", 0, total, parent)
    bar.setWindowTitle("Удалить все кадры")
    bar.setWindowModality(Qt.WindowModality.WindowModal)
    bar.setMinimumDuration(0)
    bar.setAutoClose(False)
    bar.setAutoReset(False)
    th = threading.Thread(target=remove, args=(got, forever, state), daemon=True)
    timer = QTimer(bar)

    def tick():
        bar.setValue(min(state["done"], total))
        if not th.is_alive():
            timer.stop()
            bar.done(0)
    timer.timeout.connect(tick)
    bar.canceled.disconnect()
    bar.canceled.connect(lambda: state.update(stop=True))
    th.start()
    timer.start(100)
    bar.exec()
    while th.is_alive():  # «Остановить»: дождаться текущего файла
        th.join(0.05)
    removed = state["done"] - len(state["failed"])
    for p in {s.project.id: s.project for s in got if s.project}.values():
        n = sum(len(s.files) for s in got if s.project is p)
        if removed == total:
            p.log(f"Удалены кадры: {n}", "render")
            p.save()
    text = f"{'Удалено' if forever else 'Убрано в Корзину'}: {removed} {plural(removed, 'кадр', 'кадра', 'кадров')}" \
           f" · {fmt_size(state['bytes'])}"
    if state["failed"]:
        text += f"\n\nНе получилось удалить {len(state['failed'])}: может, файлы открыты в другой программе."
    QMessageBox.information(parent, "Удалить все кадры", text)
    return True
