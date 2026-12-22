"""Цвет программы: при загрузке модулей сдвигает оттенок всех зелёных цветов в коде.

Все цвета в программе записаны как «#rrggbb» с зелёным в основе. Вместо второй копии каждой темы
меняем оттенок в константах модуля до его запуска. Жёлтые, красные и прочие цвета не трогаем.
"""
import colorsys
import re
import sys
from types import CodeType

HUES = {"teal": 180, "blue": 214, "purple": 265, "pink": 330, "orange": 28, "grey": None}
BASE = 148  # оттенок фирменного зелёного
HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def shift(color: str, name: str) -> str:
    r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    deg = h * 360
    if s < 0.02 or not 95 <= deg <= 172:
        return color
    hue = HUES[name]
    if hue is None:
        s *= 0.08
    else:
        h = ((hue + (deg - BASE) * 0.35) % 360) / 360
    return "#%02x%02x%02x" % tuple(round(x * 255) for x in colorsys.hls_to_rgb(h, l, s))


def _const(c, name):
    if isinstance(c, str):
        return HEX.sub(lambda m: shift(m.group(), name), c)
    if isinstance(c, tuple):
        return tuple(_const(x, name) for x in c)
    if isinstance(c, CodeType):
        return c.replace(co_consts=tuple(_const(x, name) for x in c.co_consts))
    return c


class _Loader:
    def __init__(self, loader, name):
        self.loader, self.name = loader, name

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(_const(self.loader.get_code(module.__name__), self.name), module.__dict__)

    def __getattr__(self, attr):
        return getattr(self.loader, attr)


class _Finder:
    def __init__(self, name):
        self.name = name

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(("app.", "app_en.")):
            return None
        for finder in sys.meta_path:
            if finder is self or not hasattr(finder, "find_spec"):
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                if spec.loader is not None and hasattr(spec.loader, "get_code"):
                    spec.loader = _Loader(spec.loader, self.name)
                return spec
        return None


def install(name: str):
    if name in HUES:
        sys.meta_path.insert(0, _Finder(name))
