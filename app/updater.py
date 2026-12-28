"""Обновления из GitHub Releases.

Программа смотрит последний релиз своего репозитория, скачивает exe, сверяет размер и SHA-256,
которые считает сам GitHub, и подменяет себя после выхода. Без суммы ничего не ставится:
тогда предлагается только открыть страницу релиза.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .storage import config_dir

VERSION = "1.10.0"
REPO = "Mihunik/Notebook-3D"
API = os.environ.get("BN_UPDATE_API") or f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET = "Bloknot-3D.exe"
PAGE = f"https://github.com/{REPO}/releases/latest"
DAY = 24 * 3600
MAX_SIZE = 300 * 1024 * 1024
FROZEN = bool(getattr(sys, "frozen", False))


def parse(tag: str):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (tag or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def _allowed(url: str) -> bool:
    if url.startswith("https://github.com/"):
        return True
    test = os.environ.get("BN_UPDATE_API")  # только для проверки на локальном сервере
    return bool(test) and url.startswith(test.rsplit("/", 1)[0] + "/")


def _open(url: str, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Notebook-3D-updater",
                                               "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(req, timeout=timeout)


def latest() -> dict | None:
    """Описание новой версии или None, если обновлять нечего."""
    with _open(API) as r:
        data = json.loads(r.read(2_000_000).decode("utf-8"))
    ver = parse(data.get("tag_name", ""))
    if not ver or ver <= parse(VERSION) or data.get("draft") or data.get("prerelease"):
        return None
    asset = next((a for a in data.get("assets") or [] if a.get("name") == ASSET), None)
    url = (asset or {}).get("browser_download_url", "")
    digest = (asset or {}).get("digest") or ""
    sha = digest[7:].lower() if digest.startswith("sha256:") else ""
    ok = bool(asset) and _allowed(url) and re.fullmatch(r"[0-9a-f]{64}", sha) is not None \
        and 0 < int(asset.get("size") or 0) <= MAX_SIZE
    return {"version": ".".join(map(str, ver)), "notes": (data.get("body") or "").strip()[:1500],
            "url": url if ok else "", "size": int((asset or {}).get("size") or 0), "sha256": sha if ok else "",
            "page": data.get("html_url") if str(data.get("html_url", "")).startswith("https://github.com/") else PAGE}


def download(info: dict, progress=None, cancelled=lambda: False) -> Path:
    """Скачать exe во временный файл и проверить его. Ошибка, если что-то не сходится."""
    folder = config_dir() / "update"
    folder.mkdir(parents=True, exist_ok=True)
    part, done = folder / (ASSET + ".part"), folder / (ASSET + ".new")
    h, got = hashlib.sha256(), 0
    with _open(info["url"], timeout=30) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 16):
            if cancelled():
                raise InterruptedError("отменено")
            got += len(chunk)
            if got > info["size"]:
                raise ValueError("файл больше, чем обещал GitHub")
            h.update(chunk)
            f.write(chunk)
            if progress:
                progress(int(got * 100 / info["size"]))
    if got != info["size"] or h.hexdigest() != info["sha256"]:
        part.unlink(missing_ok=True)
        raise ValueError("контрольная сумма не сошлась, файл удалён")
    done.unlink(missing_ok=True)
    part.rename(done)
    return done


def install(new_exe: Path, target: Path | None = None) -> None:
    """После выхода программы заменить exe новым (старый остаётся в update\\previous.exe) и запустить."""
    target = Path(target or sys.executable)
    keep = new_exe.parent / "previous.exe"

    def q(p):
        return "'" + str(p).replace("'", "''") + "'"
    script = (f"$new={q(new_exe)};$exe={q(target)};$old={q(keep)};"
              "Copy-Item -LiteralPath $exe -Destination $old -Force -ErrorAction SilentlyContinue;"
              "for($i=0;$i -lt 120;$i++){Start-Sleep -Milliseconds 500;"
              "try{Move-Item -LiteralPath $new -Destination $exe -Force -ErrorAction Stop;break}catch{}};"
              "$env:PYINSTALLER_RESET_ENVIRONMENT='1';Start-Process -FilePath $exe")
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                      "-EncodedCommand", enc], creationflags=flags, close_fds=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


class Checker(QObject):
    found = Signal(dict)
    nothing = Signal()
    failed = Signal(str)

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            info = latest()
        except Exception as e:
            self.failed.emit(str(e))
            return
        if info:
            self.found.emit(info)
        else:
            self.nothing.emit()


class Downloader(QObject):
    progress = Signal(int)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, info):
        super().__init__()
        self.info, self.stop = info, False

    def run(self):
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        try:
            path = download(self.info, self.progress.emit, lambda: self.stop)
        except Exception as e:
            self.failed.emit(str(e))
            return
        self.done.emit(str(path))
