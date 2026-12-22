"""Тёмно-зелёная тема: цвета, стили, иконки."""
from __future__ import annotations
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
C = {'bg': '#101a14', 'side': '#0b130e', 'side_line': '#1a2a20', 'card': '#15221a', 'card2': '#13261b', 'raised': '#1a2e22', 'raised_hover': '#22392b', 'dialog': '#122019', 'input': '#0c1510', 'border': '#24402f', 'border2': '#2a4d3a', 'accent': '#3ddc84', 'accent_hover': '#5be69a', 'accent_dark': '#1f5c3a', 'accent_soft': '#163222', 'accent_light': '#7fe0a8', 'pending': '#15201a', 'text': '#d4e8dc', 'bright': '#effaf3', 'soft': '#b8dcc6', 'muted': '#7a9a86', 'dim': '#5d7d6a', 'on_accent': '#08170f', 'warn_bg': '#2a3014', 'warn_fg': '#e3ee9a', 'warn_icon': '#c4d65a', 'render': '#c4e07a', 'danger': '#f09595'}
STICKY = [('olive', '#34421a', '#e6f0b8', '#c4e07a'), ('teal', '#15403a', '#c2ece6', '#5fd6c8'), ('green', '#1b3a28', '#cdeedb', '#7fe0a8'), ('moss', '#2c3a17', '#dfe9b0', '#a9c95a'), ('mint', '#173a33', '#c9efe4', '#6fe0c0')]
TAG_COLORS = [('#1d3b2c', '#8fe3b4'), ('#16363a', '#7fd6d0'), ('#2c3a17', '#c4e07a'), ('#173a33', '#6fe0c0'), ('#243a1a', '#a9d67a')]
ACTIVITY_COLORS = {'stage': '#3ddc84', 'save': '#5fd6c8', 'idea': '#c4e07a', 'render': '#a3c9b4', 'photo': '#6fe0c0', 'info': '#7a9a86'}
GLYPHS = {'play': '\ue768', 'add': '\ue710', 'close': '\ue711', 'check': '\ue73e', 'edit': '\ue70f', 'delete': '\ue74d', 'settings': '\ue713', 'folder': '\ue8b7', 'folder_open': '\ue838', 'bulb': '\uea80', 'camera': '\ue722', 'photo': '\ueb9f', 'clock': '\ue823', 'calendar': '\ue787', 'tag': '\ue8ec', 'warning': '\ue7ba', 'search': '\ue721', 'pin': '\ue718', 'history': '\ue81c', 'more': '\ue712', 'back': '\ue72b', 'color': '\ue790', 'sun': '\ue706', 'video': '\ue714', 'done': '\ue930', 'work': '\ue90f', 'box': '\ue7b8', 'movie': '\ue8b2', 'mixer': '\ue9e9', 'note': '\ue70b', 'list': '\ue8fd', 'versions': '\ue81c', 'shapes': '\ue8a9', 'image': '\ueb9f', 'dot': '\uea3a', 'refresh': '\ue72c', 'link': '\ue71b'}
GLYPHS.update({'storage': '\ue7b8', 'folder_add': '\ue8f4', 'paste': '\ue77f', 'upload': '\ue898', 'film': '\ue8b2', 'rename': '\ue8ac', 'up': '\ue74a', 'copy': '\ue8c8', 'file': '\ue7c3', 'build': '\ue714', 'home': '\ue80f', 'next': '\ue72a', 'rocket': '\ue7c1', 'trophy': '\ue734', 'clean': '\uea99', 'external': '\ue8a7'})
FALLBACK = {'play': '▶', 'add': '+', 'close': '✕', 'check': '✓', 'back': '←', 'more': '⋯'}
STAGE_ICONS = {'idea': 'bulb', 'modeling': 'box', 'modelling': 'box', 'sculpting': 'box', 'sculpt': 'box', 'textures': 'color', 'texturing': 'color', 'materials': 'color', 'lighting': 'sun', 'light': 'sun', 'animation': 'movie', 'render': 'camera', 'rendering': 'camera', 'compositing': 'mixer', 'comp': 'mixer', 'идея': 'bulb', 'моделинг': 'box', 'модель': 'box', 'скульпт': 'box', 'текстуры': 'color', 'материалы': 'color', 'свет': 'sun', 'анимация': 'movie', 'рендер': 'camera', 'композ': 'mixer', 'композинг': 'mixer', 'постобработка': 'mixer'}
ICON_FONT = ''
UI_FONT = 'Segoe UI'

def init_fonts():
    global ICON_FONT, UI_FONT
    fams = set(QFontDatabase.families())
    for f in ('Segoe Fluent Icons', 'Segoe MDL2 Assets'):
        if f in fams:
            ICON_FONT = f
            break
    for f in ('Segoe UI Variable Text', 'Segoe UI', 'Inter'):
        if f in fams:
            UI_FONT = f
            break

def icon_pixmap(name: str, px: int=16, color: str | None=None, dpr: float=2.0) -> QPixmap:
    pm = QPixmap(int(px * dpr), int(px * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setPen(QColor(color or C['text']))
    if ICON_FONT:
        font = QFont(ICON_FONT)
        text = GLYPHS.get(name, GLYPHS['dot'])
    else:
        font = QFont(UI_FONT)
        text = FALLBACK.get(name, '•')
    font.setPixelSize(int(px * 0.9))
    p.setFont(font)
    p.drawText(QRectF(0, 0, px, px), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return pm

def icon(name: str, px: int=16, color: str | None=None) -> QIcon:
    return QIcon(icon_pixmap(name, px, color))

def stage_icon_name(stage: str) -> str:
    return STAGE_ICONS.get(stage.strip().lower(), 'dot')

def tag_color(tag: str) -> tuple[str, str]:
    return TAG_COLORS[sum(map(ord, tag)) % len(TAG_COLORS)]

def sticky_color(key: str):
    for s in STICKY:
        if s[0] == key:
            return s
    return STICKY[0]

def draw_logo(size: int) -> QImage:
    """Логотип: зелёный блокнот на пружинке с 3D-кубом на обложке."""
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 256, size / 256)
    p.setPen(Qt.PenStyle.NoPen)
    bg = QLinearGradient(0, 0, 256, 256)
    bg.setColorAt(0, QColor('#2a7a4f'))
    bg.setColorAt(1, QColor('#0b1f14'))
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(4, 4, 248, 248), 56, 56)
    p.setBrush(QColor(255, 255, 255, 18))
    p.drawRoundedRect(QRectF(4, 4, 248, 124), 56, 56)
    p.setBrush(QColor(0, 0, 0, 90))
    p.drawRoundedRect(QRectF(70, 54, 132, 168), 16, 16)
    p.setBrush(QColor('#d4f5e2'))
    p.drawRoundedRect(QRectF(70, 46, 128, 166), 14, 14)
    cover = QLinearGradient(60, 40, 200, 210)
    cover.setColorAt(0, QColor('#6ff0a8'))
    cover.setColorAt(1, QColor('#25a862'))
    p.setBrush(cover)
    p.drawRoundedRect(QRectF(60, 40, 132, 166), 14, 14)
    p.setBrush(QColor('#c4e07a'))
    p.drawPolygon(QPolygonF([QPointF(150, 40), QPointF(170, 40), QPointF(170, 86), QPointF(160, 77), QPointF(150, 86)]))
    for i in range(5):
        y = 58 + i * 30
        p.setBrush(QColor('#0b1f14'))
        p.drawRoundedRect(QRectF(46, y, 30, 11), 5.5, 5.5)
        p.setBrush(QColor('#9fdcbc'))
        p.drawRoundedRect(QRectF(49, y + 2.5, 24, 6), 3, 3)
    cx, cy, r = (128, 132, 40)
    k = r * 0.866
    top = QPolygonF([QPointF(cx, cy - r), QPointF(cx + k, cy - r / 2), QPointF(cx, cy), QPointF(cx - k, cy - r / 2)])
    left = QPolygonF([QPointF(cx - k, cy - r / 2), QPointF(cx, cy), QPointF(cx, cy + r), QPointF(cx - k, cy + r / 2)])
    right = QPolygonF([QPointF(cx + k, cy - r / 2), QPointF(cx, cy), QPointF(cx, cy + r), QPointF(cx + k, cy + r / 2)])
    p.setBrush(QColor('#effaf3'))
    p.drawPolygon(top)
    p.setBrush(QColor('#14402a'))
    p.drawPolygon(left)
    p.setBrush(QColor('#0b2a1b'))
    p.drawPolygon(right)
    pen = QPen(QColor('#0b1f14'), 3)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for poly in (top, left, right):
        p.drawPolygon(poly)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(11, 31, 20, 110))
    p.drawRoundedRect(QRectF(96, 186, 64, 6), 3, 3)
    p.end()
    return img
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

def app_icon() -> QIcon:
    ic = QIcon()
    for size in ICON_SIZES:
        ic.addPixmap(QPixmap.fromImage(draw_logo(size)))
    return ic

def stylesheet() -> str:
    c = C
    return f'''\n    * {{ font-family: "{UI_FONT}"; font-size: 13px; color: {c['text']}; }}\n    QMainWindow, #Root {{ background: {c['bg']}; }}\n    QDialog, QMessageBox, QInputDialog {{ background: {c['dialog']}; }}\n    QLabel {{ background: transparent; }}\n    QScrollArea {{ border: none; background: transparent; }}\n    QScrollArea > QWidget > QWidget {{ background: transparent; }}\n    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}\n    QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 3px; min-height: 30px; }}\n    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}\n    QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 3px; min-width: 30px; }}\n    QScrollBar::handle:hover {{ background: {c['border2']}; }}\n    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width: 0; height: 0; background: none; }}\n    QLineEdit, QPlainTextEdit, QTextEdit, QDateEdit, QComboBox, QSpinBox {{\n        background: {c['input']}; border: 1px solid {c['border']}; border-radius: 6px;\n        padding: 6px 8px; color: {c['bright']}; selection-background-color: {c['accent_dark']};\n    }}\n    QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QDateEdit:focus, QComboBox:focus {{ border-color: {c['accent']}; }}\n    QComboBox QAbstractItemView {{ background: {c['dialog']}; border: 1px solid {c['border2']}; selection-background-color: {c['accent_dark']}; }}\n    QPushButton {{ background: {c['raised']}; color: {c['soft']}; border: none; border-radius: 6px; padding: 7px 12px; }}\n    QPushButton:hover {{ background: {c['raised_hover']}; }}\n    QPushButton:pressed {{ background: {c['accent_soft']}; }}\n    QPushButton[accent="true"] {{ background: {c['accent']}; color: {c['on_accent']}; }}\n    QPushButton[accent="true"]:hover {{ background: {c['accent_hover']}; }}\n    QPushButton[flat="true"] {{ background: transparent; color: {c['muted']}; padding: 4px 6px; }}\n    QPushButton[flat="true"]:hover {{ background: {c['raised']}; color: {c['bright']}; }}\n    QPushButton::menu-indicator {{ width: 0; }}\n    QMenu {{ background: {c['dialog']}; border: 1px solid {c['border2']}; padding: 4px; }}\n    QMenu::item {{ padding: 6px 22px 6px 12px; border-radius: 4px; }}\n    QMenu::item:selected {{ background: {c['accent_dark']}; color: {c['bright']}; }}\n    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}\n    QToolTip {{ background: {c['dialog']}; color: {c['bright']}; border: 1px solid {c['border2']}; padding: 4px; }}\n    QCheckBox {{ spacing: 8px; background: transparent; }}\n    QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {c['border2']}; background: {c['input']}; }}\n    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}\n    QRadioButton {{ spacing: 8px; background: transparent; }}\n    QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {c['border2']}; background: {c['input']}; }}\n    QRadioButton::indicator:checked {{ background: {c['accent']}; border: 3px solid {c['input']}; }}\n    QProgressDialog QProgressBar, QProgressBar {{ background: {c['input']}; border: none; border-radius: 3px; text-align: center; color: transparent; max-height: 6px; }}\n    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 3px; }}\n    '''
