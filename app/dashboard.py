"""Главная: сводка по всем проектам — что в работе, какой этап дальше, идеи, свежие завершённые."""
from __future__ import annotations

import time
from datetime import date, datetime

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QSizePolicy, QVBoxLayout, QWidget)

from . import theme as T
from .widgets import (C, Bar, ClickFrame, Cover, FlowLayout, ProgressRing, StartButton, btn, chip, clear_layout, fmt_ago,
                      fmt_duration, ico, lbl, plural, project_cover, styled)

MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября",
          "октября", "ноября", "декабря"]
WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def greeting() -> str:
    h = datetime.now().hour
    if 5 <= h < 12:
        return "Доброе утро"
    if 12 <= h < 18:
        return "Добрый день"
    if 18 <= h < 23:
        return "Добрый вечер"
    return "Доброй ночи"


def elided(label: QLabel, text: str, width: int, mode=Qt.TextElideMode.ElideRight):
    label.setText(label.fontMetrics().elidedText(text, mode, width))
    label.setToolTip(text if label.text() != text else "")


# ------------------------------------------------------------------ шапка

class Hero(QWidget):
    """Приветствие на градиенте с декоративными кубиками."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(168)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(28, 22, 24, 22)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.date = lbl("", "#9fe3bd", 13)
        self.hello = lbl("", C["bright"], 28)
        self.summary = lbl("", "#cfeedd", 14, wrap=True)
        col.addWidget(self.date)
        col.addWidget(self.hello)
        col.addSpacing(2)
        col.addWidget(self.summary)
        col.addStretch(1)
        lay.addLayout(col)
        lay.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addStretch(1)
        self.continue_btn = btn("Продолжить", "play", accent=True)
        self.continue_btn.setMinimumHeight(38)
        self.new_btn = btn("Новый проект", "add")
        self.new_btn.setStyleSheet("QPushButton { background: rgba(8,23,15,150); color: #d4f5e2; }"
                                   "QPushButton:hover { background: rgba(8,23,15,220); }")
        right.addWidget(self.continue_btn)
        right.addWidget(self.new_btn)
        right.addStretch(1)
        w = QWidget()
        w.setLayout(right)
        w.setFixedWidth(290)
        lay.addWidget(w)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.setClipPath(path)
        g = QLinearGradient(0, 0, r.width(), r.height())
        g.setColorAt(0, QColor("#1d6b43"))
        g.setColorAt(0.55, QColor("#14402a"))
        g.setColorAt(1, QColor("#0d2418"))
        p.fillRect(r, g)
        glow = QRadialGradient(QPointF(r.width() * 0.78, -20), r.width() * 0.45)
        glow.setColorAt(0, QColor(61, 220, 132, 70))
        glow.setColorAt(1, QColor(61, 220, 132, 0))
        p.fillRect(r, glow)
        p.setPen(QPen(QColor(127, 224, 168, 18), 1))
        for i in range(0, int(r.width()), 26):  # еле заметная штриховка
            p.drawLine(int(r.width() * 0.55) + i, 0, int(r.width() * 0.55) + i - 60, int(r.height()))
        # изометрические кубики между текстом и кнопками
        x0 = r.width() - 370
        for cx, cy, s, a in () if r.width() < 1150 else ((x0 - 120, 96, 30, 48), (x0 - 62, 44, 18, 36), (x0 - 40, 120, 13, 30),
                             (x0 - 190, 46, 11, 24)):
            self._cube(p, cx, cy, s, a)
        p.end()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # на широком окне справа рисуются кубики, на узком текст занимает их место
        self.summary.setFixedWidth(max(280, self.width() - (640 if self.width() >= 1150 else 400)))

    @staticmethod
    def _cube(p, cx, cy, s, alpha):
        h = s * 0.58
        top = [QPointF(cx, cy - s), QPointF(cx + s, cy - s + h), QPointF(cx, cy - s + 2 * h), QPointF(cx - s, cy - s + h)]
        left = [QPointF(cx - s, cy - s + h), QPointF(cx, cy - s + 2 * h), QPointF(cx, cy + 2 * h), QPointF(cx - s, cy + h)]
        right = [QPointF(cx + s, cy - s + h), QPointF(cx, cy - s + 2 * h), QPointF(cx, cy + 2 * h), QPointF(cx + s, cy + h)]
        p.setPen(QPen(QColor(184, 245, 208, alpha + 30), 1))
        for pts, col in ((top, QColor(127, 224, 168, alpha)), (left, QColor(61, 220, 132, alpha // 2)),
                         (right, QColor(20, 64, 42, alpha * 2))):
            p.setBrush(col)
            p.drawPolygon(pts)


class StatCard(QFrame):
    def __init__(self, icon_name, color, title):
        super().__init__()
        styled(self, "stat", f"background: {C['card']}; border: 1px solid {C['border']}; border-radius: 12px;")
        self.setFixedHeight(84)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(12)
        badge = styled(QFrame(), "badge", f"background: {QColor(color).darker(330).name()}; border-radius: 21px;")
        badge.setFixedSize(42, 42)
        bl = QVBoxLayout(badge)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(ico(icon_name, 19, color), 0, Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(badge)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.value = lbl("0", C["bright"], 22)
        self.title = lbl(title, C["muted"], 12)
        col.addWidget(self.value)
        col.addWidget(self.title)
        lay.addLayout(col, 1)

    def set(self, value, title=None, tip=""):
        self.value.setText(str(value))
        if title:
            self.title.setText(title)
        self.setToolTip(tip)


# ------------------------------------------------------------------ линия этапов

class StageTimeline(QWidget):
    def __init__(self, stages, cur, all_done=False):
        super().__init__()
        self.stages, self.cur, self.all_done = stages, cur, all_done
        self.setFixedHeight(48)
        self.setMinimumWidth(320)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.stages)
        if not n:
            return
        pad = 18
        w = self.width() - pad * 2
        step = w / max(1, n - 1)
        y = 12
        xs = [pad + i * step for i in range(n)] if n > 1 else [self.width() / 2]
        for i in range(n - 1):  # линии между точками
            done = self.all_done or i < self.cur
            p.setPen(QPen(QColor(C["accent"] if done else "#22382b"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(xs[i] + 8, y), QPointF(xs[i + 1] - 8, y))
        f = QFont(T.UI_FONT)
        f.setPixelSize(11)
        for i, (x, name) in enumerate(zip(xs, self.stages)):
            done = self.all_done or i < self.cur
            cur = not self.all_done and i == self.cur
            if cur:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(61, 220, 132, 55))
                p.drawEllipse(QPointF(x, y), 12, 12)
                p.setBrush(QColor(C["accent_light"]))
                p.drawEllipse(QPointF(x, y), 7.5, 7.5)
                p.setBrush(QColor(C["on_accent"]))
                p.drawEllipse(QPointF(x, y), 3, 3)
            elif done:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(C["accent"]))
                p.drawEllipse(QPointF(x, y), 7.5, 7.5)
                p.setPen(QPen(QColor(C["on_accent"]), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPolyline([QPointF(x - 3.2, y + 0.2), QPointF(x - 0.8, y + 2.6), QPointF(x + 3.4, y - 2.4)])
            else:
                p.setPen(QPen(QColor(C["border2"]), 1.6))
                p.setBrush(QColor(C["bg"]))
                p.drawEllipse(QPointF(x, y), 6, 6)
            f.setBold(cur)
            p.setFont(f)
            p.setPen(QColor(C["bright"] if cur else C["muted"] if done else C["dim"]))
            slot = step if n > 1 else 120
            text = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(slot - 4))
            p.drawText(QRectF(x - slot / 2, y + 15, slot, 16), Qt.AlignmentFlag.AlignCenter, text)
        p.end()


def pill(text, icon_name, bg, fg, bold=False) -> QFrame:
    w = styled(QFrame(), "pill", f"background: {bg}; border-radius: 11px;")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(9, 3, 10, 3)
    lay.setSpacing(5)
    lay.addWidget(ico(icon_name, 12, fg))
    t = lbl(text, fg, 12, "600" if bold else None)
    lay.addWidget(t)
    return w


# ------------------------------------------------------------------ карточки

class ActiveCard(ClickFrame):
    """Проект в работе: обложка, описание, линия этапов, что сейчас и что дальше, прогресс."""
    launch = Signal(object)

    def __init__(self, p):
        super().__init__()
        self.project = p
        self.accept_cover_drop(p)
        self.setObjectName("act")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setStyleSheet(f"QFrame#act {{ background: {C['card']}; border: 1px solid {C['border']}; border-radius: 14px; }}"
                           f"QFrame#act:hover {{ border-color: #2f6a48; background: #172a1f; }}")
        self.setFixedHeight(184)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 12, 16, 12)
        h.setSpacing(16)
        cover = Cover(230, 160, 10, "box")
        cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        cover.set_pixmap(project_cover(p, 600))
        h.addWidget(cover)

        mid = QVBoxLayout()
        mid.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name = lbl(p.name, C["bright"], 18)
        top.addWidget(self.name)
        for t in (p.data.get("tags") or [])[:2]:
            bg, fg = T.tag_color(t)
            top.addWidget(chip(t, bg, fg))
        dl = p.data.get("deadline")
        if dl:
            try:
                d = date.fromisoformat(dl)
                left = (d - date.today()).days
                txt = f"до {d:%d.%m}" + (f" · {left} дн." if left >= 0 else " · просрочен")
                top.addWidget(chip(txt, "#4a2a1a" if left < 3 else "#3a3a14", "#f0b98a" if left < 3 else "#e3e07a", "calendar"))
            except ValueError:
                pass
        top.addStretch(1)
        mid.addLayout(top)

        idea = p.data["idea"]
        text = " ".join(((idea.get("logline") or "").strip() or (idea.get("description") or "").strip()).split())
        self.desc = lbl("", "#a9cbb6" if text else C["dim"], 13)
        self.desc.setStyleSheet(f"color: {'#a9cbb6' if text else C['dim']}; font-size: 13px; font-style: {'italic' if text else 'normal'};")
        self._desc_text = text or "Без описания — нажми, чтобы открыть проект и добавить идею"
        mid.addWidget(self.desc)

        mid.addWidget(StageTimeline(p.stages, p.stage))

        foot = QHBoxLayout()
        foot.setSpacing(6)
        foot.addWidget(pill(f"Сейчас: {p.stage_name}", T.stage_icon_name(p.stage_name), C["accent_soft"], C["accent_light"], True))
        if p.stage + 1 < len(p.stages):
            nxt = p.stages[p.stage + 1]
            foot.addWidget(pill(f"Дальше: {nxt}", "next", "#22301a", C["render"]))
        else:
            foot.addWidget(pill("Финальный этап", "trophy", "#22301a", C["render"]))
        tasks = p.data.get("tasks") or []
        if tasks:
            done = sum(1 for t in tasks if t.get("done"))
            todo = next((t.get("text", "") for t in tasks if not t.get("done")), "")
            tp = pill(f"{done}/{len(tasks)}" + (f" · {todo[:28]}{'…' if len(todo) > 28 else ''}" if todo else " · все задачи готовы"),
                      "check", "#16302a", "#8fe3c8")
            tp.setToolTip("Следующая задача: " + todo if todo else "")
            foot.addWidget(tp)
        foot.addStretch(1)
        mid.addLayout(foot)
        h.addLayout(mid, 1)

        right = QVBoxLayout()
        right.setSpacing(6)
        ring = ProgressRing(86)
        ring.set_value(p.progress())
        right.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addWidget(self._meta(fmt_duration(p.time_total()), "clock"), 0, Qt.AlignmentFlag.AlignHCenter)
        right.addWidget(self._meta(fmt_ago(p.last_touched()), "history"), 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(1)
        play = btn("Открыть", "play", accent=True)
        play.setToolTip("Открыть в Блендере" if p.blend_exists() else "Привязать или создать .blend")
        play.clicked.connect(lambda: self.launch.emit(self.project))
        right.addWidget(play)
        h.addLayout(right)

    @staticmethod
    def _meta(text, icon_name):
        w = QWidget()
        l = QHBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        l.setSpacing(4)
        l.addWidget(ico(icon_name, 11, C["dim"]))
        l.addWidget(lbl(text, C["muted"], 11))
        return w

    def resizeEvent(self, e):
        super().resizeEvent(e)
        elided(self.desc, self._desc_text, max(120, self.width() - 420))


class IdeaCard(ClickFrame):
    start = Signal(object)
    W = 318

    def __init__(self, p):
        super().__init__()
        self.project = p
        self.accept_cover_drop(p)
        self.setObjectName("idea")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setStyleSheet(f"QFrame#idea {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #1f2a14, stop:1 {C['card']});"
                           f" border: 1px solid #34421a; border-radius: 14px; }}"
                           f"QFrame#idea:hover {{ border-color: #5a7a2a; }}")
        self.setFixedSize(self.W, 176)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        b = styled(QFrame(), "bulb", "background: #34421a; border-radius: 14px;")
        b.setFixedSize(28, 28)
        bl = QVBoxLayout(b)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(ico("bulb", 15, C["render"]), 0, Qt.AlignmentFlag.AlignCenter)
        top.addWidget(b)
        name = lbl("", C["bright"], 15)
        elided(name, p.name, self.W - 80)
        top.addWidget(name, 1)
        v.addLayout(top)
        idea = p.data["idea"]
        text = (idea.get("logline") or idea.get("description") or "").strip()
        d = lbl("", "#dfe9b0" if text else C["dim"], 12, wrap=True)
        d.setText((text[:120] + ("…" if len(text) > 120 else "")) if text else "Пока без описания")
        d.setMaximumHeight(36)
        v.addWidget(d)
        moods = idea.get("moods") or []
        if moods:
            row = QHBoxLayout()
            row.setSpacing(4)
            for m in moods[:3]:
                row.addWidget(chip(m, "#2c3a17", "#c4e07a"))
            row.addStretch(1)
            v.addLayout(row)
        v.addStretch(1)
        go = StartButton("Начать работу", "mid")
        go.clicked.connect(lambda: self.start.emit(self.project))
        v.addWidget(go)


class DoneTile(ClickFrame):
    def __init__(self, p):
        super().__init__()
        self.project = p
        self.setFixedSize(196, 150)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        c = Cover(196, 116, 10, "camera")
        c.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        c.set_pixmap(project_cover(p, 500))
        v.addWidget(c)
        row = QHBoxLayout()
        row.setSpacing(5)
        row.addWidget(ico("done", 12, C["accent"]))
        t = lbl("", C["soft"], 12)
        elided(t, p.name, 170)
        row.addWidget(t, 1)
        v.addLayout(row)


class RenderNow(ClickFrame):
    def __init__(self, p, r):
        super().__init__()
        self.project = p
        styled(self, "rn", "background: #1e2a12; border: 1px solid #4a5e1f; border-radius: 12px;")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(6)
        h = QHBoxLayout()
        h.addWidget(ico("camera", 15, C["render"]))
        total = max(1, int(r.get("frame_end", 1)) - int(r.get("frame_start", 1)) + 1)
        done = int(r.get("frames_done", 0))
        elapsed = time.time() - float(r.get("started", time.time()))
        h.addWidget(lbl(f"Сейчас рендерится: {p.name}", C["render"], 13, "600"))
        h.addStretch(1)
        bar = Bar(C["render"], 7)
        if done and total > 1:
            eta = elapsed / done * (total - done)
            h.addWidget(lbl(f"кадр {done} из {total} · осталось ~{fmt_duration(eta)}", "#dfe9b0", 12))
            bar.set_value(done / total)
        else:
            h.addWidget(lbl(f"идёт {fmt_duration(elapsed)}", "#dfe9b0", 12))
            bar.set_value(0, busy=True)
        v.addLayout(h)
        v.addWidget(bar)


# ------------------------------------------------------------------ страница

class Dashboard(QWidget):
    open_project = Signal(object)
    launch = Signal(object)
    new_project = Signal()
    new_idea = Signal()
    start_idea = Signal(object)
    show_folder = Signal(str)

    def __init__(self):
        super().__init__()
        self._sig = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        content = QWidget()
        self.scroll.setWidget(content)
        self.v = QVBoxLayout(content)
        self.v.setContentsMargins(22, 18, 22, 24)
        self.v.setSpacing(14)

        self.hero = Hero()
        self.hero.new_btn.clicked.connect(self.new_project)
        self.hero.continue_btn.clicked.connect(lambda: self._continue and self.open_project.emit(self._continue))
        self._continue = None
        self.v.addWidget(self.hero)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.s_active = StatCard("work", C["accent"], "в работе")
        self.s_ideas = StatCard("bulb", C["render"], "идей")
        self.s_done = StatCard("trophy", "#5fd6c8", "завершено")
        self.s_week = StatCard("clock", "#a9d67a", "за неделю")
        for s, key in ((self.s_active, "active"), (self.s_ideas, "idea"), (self.s_done, "done")):
            s.setCursor(Qt.CursorShape.PointingHandCursor)
            s.mouseReleaseEvent = lambda e, k=key: self.show_folder.emit(k)
            stats.addWidget(s, 1)
        stats.addWidget(self.s_week, 1)
        self.v.addLayout(stats)

        self.dynamic = QVBoxLayout()
        self.dynamic.setSpacing(14)
        self.v.addLayout(self.dynamic)
        self.v.addStretch(1)

    def _section(self, title, icon_name, count, folder=None):
        h = QHBoxLayout()
        h.setContentsMargins(2, 6, 0, 0)
        h.setSpacing(8)
        h.addWidget(ico(icon_name, 16, C["accent"]))
        h.addWidget(lbl(title, C["bright"], 16))
        if count:
            h.addWidget(lbl(str(count), C["dim"], 13))
        h.addStretch(1)
        if folder:
            b = btn("Все", "next", flat=True, icon_px=11)
            b.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            b.clicked.connect(lambda: self.show_folder.emit(folder))
            h.addWidget(b)
        self.dynamic.addLayout(h)

    def refresh(self, projects, week, force=False):
        sig = tuple((p.id, p._mtime, p.live().get("updated"), p.status) for p in projects) + (date.today(), datetime.now().hour)
        if sig == self._sig and not force:
            return
        self._sig = sig
        active = [p for p in projects if p.status == "active"]
        ideas = [p for p in projects if p.status == "idea"]
        done = [p for p in projects if p.status == "done"]
        total_week = sum(v for _, v in week)
        today = date.today()

        self.hero.date.setText(f"{WEEKDAYS[today.weekday()].capitalize()}, {today.day} {MONTHS[today.month - 1]}")
        self.hero.hello.setText(greeting())
        if active:
            closest = max(active, key=lambda p: p.progress())
            parts = [f"{len(active)} {plural(len(active), 'проект', 'проекта', 'проектов')} в работе"]
            if total_week:
                parts.append(f"{fmt_duration(total_week)} в Блендере за неделю")
            parts.append(f"ближе всех к финишу — «{closest.name}» ({round(closest.progress() * 100)}%)")
            self.hero.summary.setText(" · ".join(parts))
        elif ideas:
            self.hero.summary.setText(f"Проектов в работе нет, зато есть {len(ideas)} {plural(len(ideas), 'идея', 'идеи', 'идей')}. Самое время начать.")
        else:
            self.hero.summary.setText("Начни первый проект — тут будет видно всё, что ты делаешь.")
        self._continue = active[0] if active else None
        self.hero.continue_btn.setVisible(self._continue is not None)
        if self._continue:
            name = self._continue.name if len(self._continue.name) <= 22 else self._continue.name[:21] + "…"
            self.hero.continue_btn.setText(f"Продолжить «{name}»")

        self.s_active.set(len(active))
        self.s_ideas.set(len(ideas), plural(len(ideas), "идея", "идеи", "идей"))
        self.s_done.set(len(done))
        self.s_week.set(fmt_duration(total_week) if total_week else "0 м",
                        tip="Время в Блендере за последние 7 дней (считает аддон)")

        clear_layout(self.dynamic)
        for p in active:
            r = p.render_state()
            if r.get("active"):
                rn = RenderNow(p, r)
                rn.clicked.connect(lambda p=p: self.open_project.emit(p))
                self.dynamic.addWidget(rn)

        self._section("В работе", "work", len(active), "active")
        if not active:
            empty = lbl("Пока ничего не в работе. Нажми «Новый проект» или начни одну из идей ниже.", C["dim"], 13)
            empty.setContentsMargins(4, 0, 0, 0)
            self.dynamic.addWidget(empty)
        for p in active:
            card = ActiveCard(p)
            card.clicked.connect(lambda p=p: self.open_project.emit(p))
            card.launch.connect(self.launch)
            self.dynamic.addWidget(card)

        self._section("Идеи", "bulb", len(ideas), "idea")
        holder = QWidget()
        flow = FlowLayout(holder, 12)
        for p in ideas:
            c = IdeaCard(p)
            c.clicked.connect(lambda p=p: self.open_project.emit(p))
            c.start.connect(self.start_idea)
            flow.addWidget(c)
        add = QPushButton("  Записать идею")
        add.setIcon(T.icon("add", 18, C["render"]))
        add.setFixedSize(IdeaCard.W if not ideas else 170, 176)
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setStyleSheet(f"QPushButton {{ background: transparent; border: 1px dashed #4a5e1f; border-radius: 14px; color: {C['render']}; }}"
                          f"QPushButton:hover {{ background: #1e2a12; }}")
        add.clicked.connect(self.new_idea)
        flow.addWidget(add)
        self.dynamic.addWidget(holder)

        if done:
            self._section("Недавно завершённые", "trophy", len(done), "done")
            row = QHBoxLayout()
            row.setSpacing(12)
            for p in sorted(done, key=lambda p: p.last_touched(), reverse=True)[:5]:
                t = DoneTile(p)
                t.clicked.connect(lambda p=p: self.open_project.emit(p))
                row.addWidget(t)
            row.addStretch(1)
            self.dynamic.addLayout(row)
