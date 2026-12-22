"""Аддон ставится сам и один раз на всё.

Файл аддона кладётся в папку автозагрузки Блендера (scripts/startup) каждой версии, которая есть
на компе. Скрипты оттуда Блендер запускает при каждом старте сам: не нужно ничего включать в
настройках, и он работает во всех проектах сразу. Программа при каждом запуске сверяет файл и
тихо обновляет его, если вышла новая версия; новую версию Блендера тоже подхватит сама.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .blender import ADDON_FILE

STARTUP_NAME = "bloknot3d_autostart.py"
LEGACY_NAME = "blender_notebook.py"  # так аддон назывался, когда его ставили вручную через Preferences
MIN_BLENDER = [4, 2]


def config_root() -> Path:
    env = os.environ.get("BN_BLENDER_CONFIG")  # для проверок: подменить папку настроек Блендера
    if env:
        return Path(env)
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Blender Foundation" / "Blender"


def addon_version(text: str) -> str:
    m = re.search(r'"version":\s*\((\d+),\s*(\d+),\s*(\d+)\)', text)
    return ".".join(m.groups()) if m else "?"


def blender_versions(exe: str = "") -> list[str]:
    """Версии, для которых ставим: уже запускавшиеся (есть папка настроек) + версия указанного blender.exe."""
    found = set()
    root = config_root()
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir() and re.fullmatch(r"\d+\.\d+", d.name):
                found.add(d.name)
    key = lambda v: [int(x) for x in v.split(".")]
    if exe and Path(exe).is_file():
        # рядом с blender.exe лежит папка с номером версии (5.3); у Steam там бывают и старые, берём новейшую
        near = [d.name for d in Path(exe).parent.iterdir() if d.is_dir() and re.fullmatch(r"\d+\.\d+", d.name)]
        if near:
            found.add(max(near, key=key))
    return sorted((v for v in found if key(v) >= MIN_BLENDER), key=key)


def status(exe: str = "") -> list[tuple[str, str]]:
    """[(версия Блендера, версия аддона или '')]"""
    out = []
    for ver in blender_versions(exe):
        f = config_root() / ver / "scripts" / "startup" / STARTUP_NAME
        try:
            out.append((ver, addon_version(f.read_text(encoding="utf-8"))))
        except OSError:
            out.append((ver, ""))
    return out


def sync(exe: str = "") -> dict:
    """Положить/обновить аддон во всех версиях. Вернёт {'written': [...], 'ok': [...], 'errors': [...]}."""
    src = ADDON_FILE.read_text(encoding="utf-8")
    report = {"written": [], "ok": [], "errors": [], "version": addon_version(src)}
    for ver in blender_versions(exe):
        scripts = config_root() / ver / "scripts"
        targets = [scripts / "startup" / STARTUP_NAME]
        legacy = scripts / "addons" / LEGACY_NAME
        if legacy.is_file():  # если раньше ставили вручную, обновляем и ту копию (она главнее, когда включена)
            targets.append(legacy)
        changed = False
        try:
            for t in targets:
                try:
                    same = t.read_text(encoding="utf-8") == src
                except OSError:
                    same = False
                if not same:
                    t.parent.mkdir(parents=True, exist_ok=True)
                    tmp = t.with_name(t.name + ".tmp")
                    tmp.write_text(src, encoding="utf-8")
                    os.replace(tmp, t)
                    changed = True
            report["written" if changed else "ok"].append(ver)
        except OSError as e:
            report["errors"].append(f"{ver}: {e}")
    return report
