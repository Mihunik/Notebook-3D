"""Общие виджеты: подписи, кнопки, кольцо прогресса, обложки, график недели."""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QImage, QImageReader, QLinearGradient,
                           QPainter, QPainterPath, QPen, QPixmap, QPolygonF)
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import theme as T
from .lang import LANG
from .blender import read_blend_thumbnail

C = T.C


# ------------------------------------------------------------------ текст

def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n)
    if LANG == "en":
        return one if n == 1 else many
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def fmt_duration(secs: float) -> str:
    secs = int(secs)
    h, m = secs // 3600, (secs % 3600) // 60
    if h:
        return f"{h} ч {m:02d} м"
    return f"{m} м"


def fmt_ago(ts: float) -> str:
    if not ts:
        return "—"
    d = time.time() - ts
    if d < 90:
        return "только что"
    if d < 3600:
        return f"{int(d // 60)} мин назад"
    dt = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    if dt.date() == today:
        return f"сегодня {dt:%H:%M}"
    days = (today - dt.date()).days
    if days == 1:
        return f"вчера {dt:%H:%M}"
    if days < 7:
        return f"{days} {plural(days, 'день', 'дня', 'дней')} назад"
    return f"{dt:%d.%m.%Y}"


def fmt_ts(iso: str) -> str:
    try:
        return fmt_ago(datetime.fromisoformat(iso).timestamp())
    except (TypeError, ValueError):
        return ""


def fmt_size(n: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit in ("Б", "КБ") else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def open_path(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def reveal_file(path) -> None:
    """Открыть папку и выделить в ней файл."""
    path = os.path.normpath(str(path))
    if sys.platform == "win32" and os.path.exists(path):
        import threading
        threading.Thread(target=_select_in_explorer, args=(path,), daemon=True).start()  # Проводник думает до секунды
    else:
        open_path(os.path.dirname(path))


def _select_in_explorer(path: str) -> bool:
    """«explorer /select» путается в именах с запятой и не всегда выделяет файл, поэтому просим саму Windows."""
    import ctypes
    import subprocess
    try:
        shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
        ole.CoInitializeEx(None, 0x2)
        shell.ILCreateFromPathW.argtypes = [ctypes.c_wchar_p]
        shell.ILCreateFromPathW.restype = ctypes.c_void_p
        shell.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong]
        shell.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell.ILFree.argtypes = [ctypes.c_void_p]
        item = shell.ILCreateFromPathW(path)
        try:
            if item and shell.SHOpenFolderAndSelectItems(item, 0, None, 0) == 0:
                return True
        finally:
            shell.ILFree(item)
            ole.CoUninitialize()
    except OSError:
        pass
    subprocess.Popen(f'explorer /select,"{path}"')
    return False


# ------------------------------------------------------------------ фабрики

def lbl(text="", color=None, size=None, weight=None, wrap=False) -> QLabel:
    w = QLabel(text)
    css = [f"color: {color or C['text']};"]
    if size:
        css.append(f"font-size: {size}px;")
    if weight:
        css.append(f"font-weight: {weight};")
    w.setStyleSheet(" ".join(css))
    w.setWordWrap(wrap)
    return w


def ico(name: str, px=16, color=None) -> QLabel:
    w = QLabel()
    w.setPixmap(T.icon_pixmap(name, px, color))
    w.setFixedSize(px + 2, px + 2)
    w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return w


def btn(text="", icon_name=None, accent=False, flat=False, tip=None, icon_px=15) -> QPushButton:
    b = QPushButton(text)
    if accent:
        b.setProperty("accent", "true")
    if flat:
        b.setProperty("flat", "true")
    if icon_name:
        color = C["on_accent"] if accent else (C["muted"] if flat else C["soft"])
        b.setIcon(T.icon(icon_name, icon_px, color))
        b.setIconSize(QSize(icon_px, icon_px))
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class StartButton(QPushButton):
    """Большая кнопка «Начать работу» для идей: зелёный градиент, ракета, у большой — мягкое свечение."""

    def __init__(self, text="Начать работу", size="big", parent=None):
        super().__init__("  " + text, parent)
        big = size == "big"
        px = 20 if big else 14
        self.setIcon(T.icon("rocket", px, "#06210f"))
        self.setIconSize(QSize(px, px))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Перенести идею в «В работе»: появятся этапы, учёт времени и папка на рабочем столе")
        h, fs, r, pad = (54, 17, 14, 30) if big else ((34, 13, 9, 14) if size == "mid" else (28, 12, 8, 10))
        self.setFixedHeight(h)
        self.setStyleSheet(
            f"QPushButton {{ color: #06210f; font-size: {fs}px; font-weight: 600; border: none;"
            f" border-radius: {r}px; padding: 0 {pad}px;"
            " background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #b6f36a, stop:0.5 #4ee08e, stop:1 #2fc7a0); }"
            " QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
            " stop:0 #c9ff80, stop:0.5 #6af0a3, stop:1 #45dcb4); }"
            " QPushButton:pressed { background: #2fae74; }")
        if big:
            from PySide6.QtCore import QVariantAnimation, QEasingCurve
            from PySide6.QtWidgets import QGraphicsDropShadowEffect
            glow = QGraphicsDropShadowEffect(self)
            glow.setOffset(0, 0)
            glow.setColor(QColor(78, 224, 142, 90))
            # Размер свечения постоянный, меняется только яркость: от смены радиуса Qt заново считает границы
            # кнопки, и при масштабе экрана 125–175% текст дрожит на доли пикселя.
            glow.setBlurRadius(28)
            self.setGraphicsEffect(glow)
            self._anim = QVariantAnimation(self)
            self._anim.setStartValue(90)
            self._anim.setKeyValueAt(0.5, 220)
            self._anim.setEndValue(90)
            self._anim.setDuration(2600)
            self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
            self._anim.setLoopCount(-1)
            self._anim.valueChanged.connect(lambda v: glow.setColor(QColor(78, 224, 142, v)))

    def showEvent(self, e):
        if hasattr(self, "_anim"):
            self._anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        if hasattr(self, "_anim"):
            self._anim.stop()
        super().hideEvent(e)


def styled(w: QWidget, name: str, css: str) -> QWidget:
    w.setObjectName(name)
    w.setStyleSheet(f"#{name} {{ {css} }}")
    return w


def chip(text: str, bg: str, fg: str, icon_name=None) -> QWidget:
    w = QFrame()
    styled(w, "chip", f"background: {bg}; border-radius: 9px;")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(8, 1, 8, 1)
    lay.setSpacing(4)
    if icon_name:
        lay.addWidget(ico(icon_name, 11, fg))
    lay.addWidget(lbl(text, fg, 11))
    return w


def section_title(text: str, icon_name: str | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    if icon_name:
        lay.addWidget(ico(icon_name, 13, C["muted"]))
    lay.addWidget(lbl(text, C["muted"], 12))
    lay.addStretch(1)
    return w


def clear_layout(layout: QLayout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


# ------------------------------------------------------------------ картинки

_pix_cache: dict = {}


def load_pixmap(path, max_side: int = 400) -> QPixmap | None:
    path = str(path)
    try:
        m = os.path.getmtime(path)
    except OSError:
        return None
    key = (path, m, max_side)
    if key in _pix_cache:
        return _pix_cache[key]
    if path.lower().endswith(".blend"):
        thumb = read_blend_thumbnail(path)
        if not thumb:
            _pix_cache[key] = None
            return None
        w, h, data = thumb
        img = QImage(data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        img = img.flipped(Qt.Orientation.Vertical) if hasattr(img, "flipped") else img.mirrored(False, True)
    else:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        size = reader.size()
        if size.isValid() and max(size.width(), size.height()) > max_side:
            reader.setScaledSize(size.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio))
        img = reader.read()
        if img.isNull():
            _pix_cache[key] = None
            return None
    pm = QPixmap.fromImage(img)
    if len(_pix_cache) > 400:
        _pix_cache.clear()
    _pix_cache[key] = pm
    return pm


def project_cover(project, max_side=600) -> QPixmap | None:
    path = project.cover_path()
    if path:
        pm = load_pixmap(path, max_side)
        if pm:
            return pm
    if project.blend_exists():
        return load_pixmap(project.blend_path, max_side)
    return None


def draw_cover(p: QPainter, rect: QRectF, pm: QPixmap | None, radius: float, glyph="image", grid=True):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.save()
    p.setClipPath(path)
    if pm and not pm.isNull():
        scaled = pm.scaled(rect.size().toSize() * 2, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
        sw, sh = scaled.width() / 2, scaled.height() / 2
        target = QRectF(rect.center().x() - sw / 2, rect.center().y() - sh / 2, sw, sh)
        p.drawPixmap(target, scaled, QRectF(scaled.rect()))
    else:
        p.fillRect(rect, QColor("#1c3326"))
        if grid:
            p.setPen(QPen(QColor("#22402f"), 1))
            step = 22
            x = rect.left()
            while x < rect.right():
                p.drawLine(int(x), int(rect.top()), int(x), int(rect.bottom()))
                x += step
            y = rect.top()
            while y < rect.bottom():
                p.drawLine(int(rect.left()), int(y), int(rect.right()), int(y))
                y += step
        g = min(rect.width(), rect.height()) * 0.32
        p.drawPixmap(QRectF(rect.center().x() - g / 2, rect.center().y() - g / 2, g, g),
                     T.icon_pixmap(glyph, int(g), "#3a6b4f"), QRectF(0, 0, g * 2, g * 2))
    p.restore()


# ------------------------------------------------------------------ виджеты

class _CoverHub(QObject):
    """Картинку кинули на карточку проекта: главное окно ставит её обложкой."""
    dropped = Signal(object, object)  # проект, QMimeData


cover_hub = _CoverHub()


class ClickFrame(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cover_project = None
        self._drop_overlay = None

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    # ---- карточка проекта принимает картинку как обложку ----
    def accept_cover_drop(self, project):
        self._cover_project = project
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        from .imports import has_images
        if self._cover_project is not None and has_images(e.mimeData()):
            e.acceptProposedAction()
            if self._drop_overlay is None:
                o = QLabel("Отпусти — будет обложкой", self)
                o.setAlignment(Qt.AlignmentFlag.AlignCenter)
                o.setWordWrap(True)
                o.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                o.setStyleSheet(f"background: rgba(10,40,24,215); color: {C['bright']}; font-size: 15px;"
                                f" border: 2px dashed {C['accent']}; border-radius: 10px;")
                self._drop_overlay = o
            self._drop_overlay.setGeometry(self.rect())
            self._drop_overlay.show()
            self._drop_overlay.raise_()
        else:
            super().dragEnterEvent(e)

    def dragLeaveEvent(self, e):
        if self._drop_overlay is not None:
            self._drop_overlay.hide()
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        if self._drop_overlay is not None:
            self._drop_overlay.hide()
        if self._cover_project is None:
            return super().dropEvent(e)
        from .imports import copy_mime
        e.acceptProposedAction()
        md, project = copy_mime(e.mimeData()), self._cover_project
        QTimer.singleShot(0, lambda: cover_hub.dropped.emit(project, md))


class Cover(QWidget):
    """Картинка с закруглёнными углами (или сетка-заглушка)."""
    clicked = Signal()

    def __init__(self, w: int, h: int, radius=8, glyph="image", parent=None):
        super().__init__(parent)
        self.setFixedSize(w, h)
        self.radius = radius
        self.glyph = glyph
        self.pm: QPixmap | None = None
        self.caption = ""
        self.play = False  # поверх кадра значок «плей»: это видео

    def set_pixmap(self, pm):
        self.pm = pm
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        draw_cover(p, QRectF(self.rect()), self.pm, self.radius, self.glyph, grid=self.width() > 60)
        if self.caption:
            p.setPen(QColor(C["bright"]))
            f = QFont(T.UI_FONT)
            f.setPixelSize(11)
            p.setFont(f)
            r = QRectF(4, self.height() - 18, self.width() - 8, 16)
            p.fillRect(QRectF(0, self.height() - 19, self.width(), 19), QColor(0, 0, 0, 110))
            p.drawText(r, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.caption)
        if self.play and self.pm is not None:
            c = QPointF(self.width() / 2, self.height() / 2)
            k = min(1.0, self.height() / 120)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 16, 11, 170))
            p.drawEllipse(c, 19 * k, 19 * k)
            p.setBrush(QColor("#ffffff"))
            p.drawPolygon(QPolygonF([c + QPointF(-5, -8) * k, c + QPointF(-5, 8) * k, c + QPointF(9, 0) * k]))
        p.end()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class RemovableCover(Cover):
    """Миниатюра с крестиком «удалить», который появляется при наведении.
    С send=True внизу ещё кнопка «В Блендер». С always=True кнопка удаления видна всегда."""
    remove_requested = Signal()
    send_requested = Signal()
    _removed_at = 0.0

    def __init__(self, w: int, h: int, radius=8, glyph="image", parent=None, send=False, always=False):
        super().__init__(w, h, radius, glyph, parent)
        self.always = always
        self.send_btn = None
        if send:
            self.send_btn = QPushButton(" В Блендер", self)
            self.send_btn.setIcon(T.icon("upload", 12, "#0b1a11"))
            self.send_btn.setToolTip("Закинуть этот реф в открытый Блендер: появится в сцене у 3D-курсора,\n"
                                     "лицом к тебе, в коллекции «Референсы»")
            self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.send_btn.setStyleSheet(
                f"QPushButton {{ background: {C['accent']}; color: #0b1a11; border: none; border-radius: 6px;"
                " padding: 3px 6px; font-size: 11px; font-weight: 600; }"
                " QPushButton:hover { background: #9af0c0; }")
            self.send_btn.setFixedSize(w - 12, 24)
            self.send_btn.move(6, h - 30)
            self.send_btn.hide()
            self.send_btn.clicked.connect(self.send_requested)
        self.del_btn = QPushButton(self)
        self.del_btn.setIcon(T.icon("delete", 13, "#ffd6d6"))
        self.del_btn.setFixedSize(26, 26)
        self.del_btn.setToolTip("Удалить (уйдёт в Корзину Windows)")
        self.del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.del_btn.setStyleSheet("QPushButton { background: rgba(10,18,13,200); border: none; border-radius: 13px; padding: 0; }"
                                   "QPushButton:hover { background: #b83a3a; }")
        self.del_btn.move(w - 30, 4)
        self.del_btn.setVisible(always)
        self.del_btn.clicked.connect(self._remove)

    def _remove(self):
        if self.always:  # плитки сдвигаются, и второй щелчок двойного клика попал бы по соседней
            now = time.monotonic()
            if now - RemovableCover._removed_at < 0.6:
                return
            RemovableCover._removed_at = now
        self.remove_requested.emit()

    def enterEvent(self, e):
        self.del_btn.show()
        if self.send_btn is not None:
            self.send_btn.show()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.del_btn.setVisible(self.always)
        if self.send_btn is not None:
            self.send_btn.hide()
        super().leaveEvent(e)


def move_to_recycle_bin(path) -> bool:
    """В Корзину Windows: если передумал, можно вернуть."""
    from PySide6.QtCore import QFile
    ok = QFile.moveToTrash(str(path))
    return bool(ok[0] if isinstance(ok, tuple) else ok)


class ProgressRing(QWidget):
    def __init__(self, size=62, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.value = 0.0

    def set_value(self, v: float):
        self.value = max(0.0, min(1.0, v))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = self.width()
        r = QRectF(4, 4, s - 8, s - 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(C["bg"]))
        p.drawEllipse(r)
        pen = QPen(QColor(C["border"]), 5)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(C["accent"]))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        if self.value > 0:
            p.drawArc(r, 90 * 16, int(-self.value * 360 * 16))
        p.setPen(QColor(C["bright"]))
        f = QFont(T.UI_FONT)
        f.setPixelSize(int(s * 0.23))
        p.setFont(f)
        p.drawText(QRectF(0, 0, s, s), Qt.AlignmentFlag.AlignCenter, f"{round(self.value * 100)}%")
        p.end()


class Segments(QWidget):
    """Полоска этапов на карточке."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self.n, self.cur, self.all_done = 7, 0, False

    def set_state(self, n, cur, all_done=False):
        self.n, self.cur, self.all_done = n, cur, all_done
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        gap = 3
        w = (self.width() - gap * (self.n - 1)) / max(1, self.n)
        for i in range(self.n):
            if self.all_done or i < self.cur:
                col = C["accent"]
            elif i == self.cur:
                col = C["accent_light"]
            else:
                col = "#22382b"
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(i * (w + gap), 0, w, 5), 2, 2)
        p.end()


class Bar(QWidget):
    def __init__(self, color=None, height=6, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.value = 0.0
        self.color = color or C["accent"]
        self.busy = False
        self._phase = 0.0

    def set_value(self, v, busy=False):
        self.value = max(0.0, min(1.0, v))
        self.busy = busy
        self._phase = (time.time() % 2) / 2
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        h = self.height()
        p.setBrush(QColor("#22382b"))
        p.drawRoundedRect(QRectF(0, 0, self.width(), h), h / 2, h / 2)
        p.setBrush(QColor(self.color))
        if self.busy:
            w = self.width() * 0.3
            x = (self.width() + w) * self._phase - w
            p.drawRoundedRect(QRectF(max(0, x), 0, min(w, self.width() - max(0, x)), h), h / 2, h / 2)
        elif self.value > 0:
            p.drawRoundedRect(QRectF(0, 0, max(h, self.width() * self.value), h), h / 2, h / 2)
        p.end()


class WeekChart(QWidget):
    DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(46)
        self.data = []

    def set_data(self, data):
        self.data = data
        self.update()

    def paintEvent(self, _):
        if not self.data:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        n = len(self.data)
        gap = 3
        w = (self.width() - gap * (n - 1)) / n
        top = max(1, max(v for _, v in self.data))
        bar_h = self.height() - 15
        f = QFont(T.UI_FONT)
        f.setPixelSize(9)
        p.setFont(f)
        for i, (day, v) in enumerate(self.data):
            frac = v / top
            h = max(3, bar_h * frac)
            col = C["accent"] if i == n - 1 else ("#2fae68" if frac > 0.6 else "#2a6b45" if frac > 0.25 else "#1f4a32")
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(i * (w + gap), bar_h - h, w, h), 2, 2)
            p.setPen(QColor(C["dim"]))
            p.drawText(QRectF(i * (w + gap) - 2, bar_h + 2, w + 4, 12), Qt.AlignmentFlag.AlignCenter,
                       self.DAYS[day.weekday()])
        p.end()


class FlowLayout(QLayout):
    def __init__(self, parent=None, spacing=5):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            hint = it.sizeHint()
            nx = x + hint.width() + self._sp
            if nx - self._sp > rect.right() and line > 0:
                x, y = rect.x(), y + line + self._sp
                nx = x + hint.width() + self._sp
                line = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line = max(line, hint.height())
        return y + line - rect.y()
