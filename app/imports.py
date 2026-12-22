"""Добавление картинок перетаскиванием и через буфер обмена (Ctrl+V).

Понимает:
  * файлы из Проводника (одна или много картинок, или целая папка);
  * картинку, перетащенную из браузера (берём саму картинку или качаем по ссылке);
  * скриншот в буфере обмена (Win+Shift+S, PrtScr) и скопированную в браузере картинку.
"""
from __future__ import annotations

import shutil
import urllib.request
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from .storage import QT_IMAGE_EXT, unique_path

WEB_EXT = QT_IMAGE_EXT | {".avif"}
MAX_DOWNLOAD = 40 * 1024 * 1024


def has_images(mime: QMimeData) -> bool:
    if mime.hasImage():
        return True
    for url in mime.urls():
        if url.isLocalFile():
            p = Path(url.toLocalFile())
            if p.is_dir() or p.suffix.lower() in QT_IMAGE_EXT:
                return True
        elif url.scheme() in ("http", "https"):
            return True
    return False


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def _save_qimage(img: QImage, target: Path, prefix: str) -> Path | None:
    if img.isNull():
        return None
    dst = unique_path(target, f"{prefix}_{_stamp()}.png")
    return dst if img.save(str(dst), "PNG") else None


def _download(url: str, target: Path) -> Path | None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Bloknot3D)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        data = r.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD or not data:
        return None
    img = QImage.fromData(data)
    if img.isNull():
        return None
    name = Path(urllib.request.url2pathname(url.split("?")[0].split("#")[0])).name
    ext = Path(name).suffix.lower()
    if ext not in QT_IMAGE_EXT:
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(ctype)
        if not ext:  # формат, который не все программы откроют: сохраним как png
            return _save_qimage(img, target, "реф")
        name = f"реф_{_stamp()}{ext}"
    dst = unique_path(target, name[:80] or f"реф_{_stamp()}{ext}")
    dst.write_bytes(data)
    return dst


def import_mime(mime: QMimeData, target: Path, prefix="картинка") -> tuple[list[Path], list[str]]:
    """Сохранить всё, что похоже на картинки, в папку target. Вернёт (новые файлы, ошибки)."""
    target.mkdir(parents=True, exist_ok=True)
    added: list[Path] = []
    errors: list[str] = []
    local, web = [], []
    for url in mime.urls():
        if url.isLocalFile():
            local.append(Path(url.toLocalFile()))
        elif url.scheme() in ("http", "https"):
            web.append(url.toString())

    for src in local:
        files = [f for f in src.rglob("*") if f.is_file()] if src.is_dir() else [src]
        for f in files:
            if f.suffix.lower() not in QT_IMAGE_EXT:
                continue
            dst = unique_path(target, f.name)
            try:
                shutil.copy2(f, dst)
                added.append(dst)
            except OSError as e:
                errors.append(f"{f.name}: {e}")
    if added or (local and not web and not mime.hasImage()):
        return added, errors

    # Браузер обычно отдаёт и саму картинку, и ссылку на неё. Картинку из памяти берём сразу:
    # это быстрее и работает даже для сайтов, которые не дают скачать файл напрямую.
    if mime.hasImage():
        img = mime.imageData()
        if isinstance(img, QImage):
            saved = _save_qimage(img, target, prefix)
            if saved:
                return [saved], errors
    for url in web:
        try:
            saved = _download(url, target)
            if saved:
                added.append(saved)
                break
            errors.append("по ссылке не картинка")
        except Exception as e:  # сеть, 403 и т.п.
            errors.append(f"не скачалось: {e}")
    return added, errors


def copy_mime(md: QMimeData) -> QMimeData:
    """Данные перетаскивания живут только во время события: копируем, чтобы обработать после."""
    out = QMimeData()
    if md.hasUrls():
        out.setUrls(md.urls())
    if md.hasImage():
        out.setImageData(md.imageData())
    return out


def apply_cover(project, path: Path | None):
    """Поставить обложку и сохранить проект. Старый файл из папки cover уходит в Корзину."""
    from .widgets import move_to_recycle_bin
    old = project.set_cover(path)
    project.log("Сменил обложку" if path else "Обложка снова автоматическая", "photo")
    project.save()
    if old is not None and not move_to_recycle_bin(old):
        try:
            old.unlink()
        except OSError:
            pass


def cover_from_mime(project, mime: QMimeData) -> tuple[Path | None, list[str]]:
    """Картинку из перетаскивания или буфера обмена — в обложку проекта."""
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        added, errors = import_mime(mime, project.cover_dir, "обложка")
    finally:
        QApplication.restoreOverrideCursor()
    if not added:
        return None, errors or ["нет картинки"]
    for extra in added[1:]:  # кинули несколько: берём первую
        try:
            extra.unlink()
        except OSError:
            pass
    apply_cover(project, added[0])
    return added[0], errors


def cover_from_clipboard(project) -> tuple[Path | None, list[str]]:
    mime = QApplication.clipboard().mimeData()
    if mime is None or not has_images(mime):
        return None, ["в буфере обмена нет картинки"]
    return cover_from_mime(project, mime)


def paste_into(target: Path, prefix="скрин") -> tuple[list[Path], list[str]]:
    mime = QApplication.clipboard().mimeData()
    if mime is None or not has_images(mime):
        return [], ["в буфере обмена нет картинки"]
    return import_mime(mime, target, prefix)
