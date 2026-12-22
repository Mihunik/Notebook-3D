"""Где лежат иконка, аддон и скрипт сборки видео.

Из исходников: рядом с программой. В собранном .exe файлы распаковываются во временную папку,
которая исчезает после выхода, поэтому копируем их в постоянную: на иконку ссылаются папки
на рабочем столе и ярлык.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .lang import LANG

FROZEN = bool(getattr(sys, "frozen", False))
SOURCE_ROOT = Path(__file__).resolve().parent.parent
FILES = (Path("assets/Блокнот 3D.ico"),  # keep
         Path("blender_addon") / ("blender_notebook_en.py" if LANG == "en" else "blender_notebook.py"),
         Path("app/build_video.py"))


def _root() -> Path:
    if not FROZEN:
        return SOURCE_ROOT
    bundle = Path(getattr(sys, "_MEIPASS", SOURCE_ROOT))
    target = Path(os.environ.get("BN_CONFIG_DIR") or Path.home() / ".blender_notebook") / "runtime"
    try:
        for rel in FILES:
            src, dst = bundle / rel, target / rel
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        return target
    except OSError as e:
        print("[Блокнот 3D] не смог распаковать файлы:", e)
        return bundle


ROOT = _root()
ICO, ADDON, BUILD_VIDEO = (ROOT / rel for rel in FILES)
