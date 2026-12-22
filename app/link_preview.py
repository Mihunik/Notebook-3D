"""Ссылки в заметках: подсветка, клик открывает, у видео с Ютуба — превью и название.

Превью и название берутся у самого Ютуба (картинка i.ytimg.com и oEmbed) и кэшируются на диске
в папке настроек, так что второй раз без интернета тоже покажутся.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QPainter, QPainterPath, QPixmap, QPolygonF, QSyntaxHighlighter,
                           QTextCharFormat)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QSizePolicy, QVBoxLayout, QWidget

from .storage import config_dir

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"«»]+", re.IGNORECASE)
YT_RE = re.compile(r"(?:youtube\.com/(?:watch\?(?:[^\s#]*&)?v=|shorts/|embed/|live/|v/)|youtu\.be/|"
                   r"music\.youtube\.com/watch\?(?:[^\s#]*&)?v=)([A-Za-z0-9_-]{11})", re.IGNORECASE)


def find_urls(text: str) -> list[tuple[int, int, str]]:
    out = []
    for m in URL_RE.finditer(text or ""):
        url = m.group(0).rstrip(".,;:!?)]}'")
        out.append((m.start(), m.start() + len(url), url))
    return out


def youtube_id(url: str) -> str | None:
    m = YT_RE.search(url or "")
    return m.group(1) if m else None


def youtube_links(text: str) -> list[tuple[str, str]]:
    """[(url, id)] без повторов, по порядку."""
    seen, out = set(), []
    for _s, _e, url in find_urls(text):
        vid = youtube_id(url)
        if vid and vid not in seen:
            seen.add(vid)
            out.append((url, vid))
    return out


def open_url(url: str):
    if not re.match(r"https?://", url, re.IGNORECASE):
        url = "https://" + url
    QDesktopServices.openUrl(QUrl(url))


# ---------------------------------------------------------------- загрузка превью

class _Fetcher(QObject):
    ready = Signal(str)  # id видео: появились картинка или название

    def __init__(self):
        super().__init__()
        self.net = QNetworkAccessManager(self)
        self.cache = config_dir() / "youtube"
        self.pending: set[str] = set()
        self.failed: set[str] = set()
        self._pix: dict[str, QPixmap] = {}

    def _thumb_file(self, vid) -> Path:
        return self.cache / f"{vid}.jpg"

    def _info_file(self, vid) -> Path:
        return self.cache / f"{vid}.json"

    def pixmap(self, vid) -> QPixmap | None:
        if vid in self._pix:
            return self._pix[vid]
        f = self._thumb_file(vid)
        if f.is_file():
            pm = QPixmap(str(f))
            if not pm.isNull():
                self._pix[vid] = pm
                return pm
        return None

    def info(self, vid) -> dict:
        try:
            return json.loads(self._info_file(vid).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def request(self, vid):
        """Скачать, чего ещё нет. Ответ придёт сигналом ready(vid)."""
        if vid in self.pending or vid in self.failed:
            return
        need_pic = self.pixmap(vid) is None
        need_info = not self._info_file(vid).is_file()
        if not (need_pic or need_info):
            return
        self.pending.add(vid)
        self.cache.mkdir(parents=True, exist_ok=True)
        left = {"n": int(need_pic) + int(need_info), "ok": False}

        def done(reply: QNetworkReply, kind: str):
            data = bytes(reply.readAll().data())
            ok = reply.error() == QNetworkReply.NetworkError.NoError and data
            if ok:
                try:
                    if kind == "pic":
                        pm = QPixmap()
                        if pm.loadFromData(data):
                            self._thumb_file(vid).write_bytes(data)
                            self._pix[vid] = pm
                            left["ok"] = True
                    else:
                        j = json.loads(data.decode("utf-8"))
                        self._info_file(vid).write_text(json.dumps(
                            {"title": j.get("title", ""), "author": j.get("author_name", "")}, ensure_ascii=False),
                            encoding="utf-8")
                        left["ok"] = True
                except (OSError, ValueError):
                    pass
            reply.deleteLater()
            left["n"] -= 1
            if left["n"] == 0:
                self.pending.discard(vid)
                if not left["ok"]:
                    self.failed.add(vid)  # нет интернета/видео удалено: не долбим до перезапуска
                self.ready.emit(vid)

        def get(url, kind):
            req = QNetworkRequest(QUrl(url))
            req.setTransferTimeout(15000)
            req.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
            r = self.net.get(req)
            r.finished.connect(lambda r=r: done(r, kind))

        if need_pic:
            get(f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg", "pic")
        if need_info:
            get(f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={vid}", "info")


_fetcher: _Fetcher | None = None


def fetcher() -> _Fetcher:
    global _fetcher
    if _fetcher is None:
        _fetcher = _Fetcher()
    return _fetcher


# ---------------------------------------------------------------- виджеты

class LinkHighlighter(QSyntaxHighlighter):
    def __init__(self, doc, color: str):
        super().__init__(doc)
        self.fmt = QTextCharFormat()
        self.set_color(color)

    def set_color(self, color: str):
        self.fmt.setForeground(QColor(color))
        self.fmt.setFontUnderline(True)
        self.rehighlight()

    def highlightBlock(self, text):
        for s, e, _u in find_urls(text):
            self.setFormat(s, e - s, self.fmt)


class LinkTextEdit(QPlainTextEdit):
    """Текст стикера: ссылки подчёркнуты, клик по ссылке открывает её (Ctrl+клик — просто поставить курсор)."""

    def __init__(self, text="", link_color="#9fd8ff"):
        super().__init__(text)
        self.hl = LinkHighlighter(self.document(), link_color)
        self.viewport().setMouseTracking(True)
        self._press = None

    def url_at(self, pos) -> str | None:
        cur = self.cursorForPosition(pos)
        block = cur.block()
        col = cur.positionInBlock()
        # курсор ставится между символами: проверяем, что мышь правда над текстом ссылки
        if not self.cursorRect(cur).adjusted(-8, -2, 8, 2).contains(pos):
            return None
        for s, e, url in find_urls(block.text()):
            if s <= col <= e:
                return url
        return None

    def mouseMoveEvent(self, e):
        over = self.url_at(e.position().toPoint()) and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.IBeamCursor)
        self.setToolTip("Открыть ссылку (Ctrl+клик — редактировать)" if over else "")
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        self._press = e.position().toPoint()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        pos = e.position().toPoint()
        if (e.button() == Qt.MouseButton.LeftButton and self._press is not None
                and (pos - self._press).manhattanLength() < 4
                and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier)
                and not self.textCursor().hasSelection()):
            url = self.url_at(pos)
            if url:
                open_url(url)
        self._press = None


class _Thumb(QWidget):
    W, H = 128, 72

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.W, self.H)
        self.pm: QPixmap | None = None

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 6, 6)
        p.setClipPath(path)
        if self.pm and not self.pm.isNull():
            sc = self.pm.scaled(self.W * 2, self.H * 2, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                Qt.TransformationMode.SmoothTransformation)
            src = QRectF((sc.width() - self.W * 2) / 2, (sc.height() - self.H * 2) / 2, self.W * 2, self.H * 2)
            p.drawPixmap(r, sc, src)
        else:
            p.fillRect(r, QColor(0, 0, 0, 90))
        # кнопка «плей» как на Ютубе
        bw, bh = 30, 21
        b = QRectF(r.center().x() - bw / 2, r.center().y() - bh / 2, bw, bh)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 0, 0, 230))
        p.drawRoundedRect(b, 6, 6)
        p.setBrush(QColor("white"))
        c = b.center()
        p.drawPolygon(QPolygonF([c + QPointF(-4, -5), c + QPointF(6, 0), c + QPointF(-4, 5)]))
        p.end()


class YouTubeCard(QFrame):
    """Превью видео в стикере: картинка + название + канал. Клик — открыть видео."""
    HEIGHT = 84

    def __init__(self, url: str, vid: str, fg: str, head: str):
        super().__init__()
        self.url, self.vid = url, vid
        self.setObjectName("yt")
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"Открыть видео на Ютубе\n{url}")
        self.setStyleSheet("QFrame#yt { background: rgba(0,0,0,55); border-radius: 8px; }"
                           "QFrame#yt:hover { background: rgba(0,0,0,95); }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 6, 8, 6)
        lay.setSpacing(9)
        self.thumb = _Thumb()
        lay.addWidget(self.thumb)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setStyleSheet(f"color: {fg}; font-size: 12px; background: transparent;")
        self.title.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.author = QLabel()
        self.author.setStyleSheet(f"color: {head}; font-size: 11px; background: transparent;")
        col.addWidget(self.title, 1)
        col.addWidget(self.author)
        lay.addLayout(col, 1)
        f = fetcher()
        f.ready.connect(self._on_ready)
        self._fill()
        f.request(vid)

    def _on_ready(self, vid):
        if vid == self.vid:
            self._fill()

    def _fill(self):
        f = fetcher()
        self.thumb.pm = f.pixmap(self.vid)
        self.thumb.update()
        info = f.info(self.vid)
        self.full_title = info.get("title") or ("Видео на Ютубе" if self.vid in f.failed else "Загружаю превью…")
        self.author.setText(("▶ " + info["author"]) if info.get("author") else "▶ YouTube")
        self._fit_title()

    def _fit_title(self):
        """Название в две строки, длинное — с многоточием."""
        text = getattr(self, "full_title", "")
        w = max(40, self.title.width())
        fm = self.title.fontMetrics()
        flags = int(Qt.TextFlag.TextWordWrap)
        limit = fm.lineSpacing() * 2 + 1
        if fm.boundingRect(0, 0, w, 1000, flags, text).height() > limit:
            words = text.split()
            while words and fm.boundingRect(0, 0, w, 1000, flags, " ".join(words) + "…").height() > limit:
                words.pop()
            text = " ".join(words) + "…"
        self.title.setText(text)
        self.title.setToolTip(self.full_title)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_title)  # после того как раскладка выставит ширину подписи

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            open_url(self.url)
        super().mouseReleaseEvent(e)
