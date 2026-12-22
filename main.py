"""Блокнот 3D — заметки и мониторинг проектов Блендера.

Запуск:  py main.py   (или ярлык на рабочем столе)
"""
import argparse
import os
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG_DIR = Path(os.environ.get("BN_CONFIG_DIR") or Path.home() / ".blender_notebook")
if getattr(sys, "frozen", False):  # .exe: временную папку распаковки рабочей не делаем
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    os.chdir(LOG_DIR)
else:
    os.chdir(HERE)


def read_settings() -> dict:
    import json
    try:
        return json.loads((LOG_DIR / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


SETTINGS = read_settings()


def language() -> str:
    """Из настроек; при самом первом запуске — по языку Windows."""
    if SETTINGS:
        return SETTINGS.get("lang", "ru")
    try:
        import ctypes
        return "ru" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF in (0x19, 0x22, 0x23) else "en"
    except (AttributeError, OSError):
        return "ru"


LANG = language()
PKG = "app_en" if LANG == "en" else "app"


def message(text: str, error=False):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "Блокнот 3D", 0x10 if error else 0x40)
    else:
        print(text)


def log_error(exc_type, exc, tb) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = LOG_DIR / "error.log"
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S}\n")
        f.write("".join(traceback.format_exception(exc_type, exc, tb)))
    return path


def _excepthook(exc_type, exc, tb):
    """Ошибки внутри окна не роняют программу, а пишутся в лог."""
    log_error(exc_type, exc, tb)
    if sys.__stderr__:
        traceback.print_exception(exc_type, exc, tb)


def _ensure_pyside():
    """С ярлыка консоли нет: если PySide6 не стоит, ставим его в отдельном окне с прогрессом."""
    try:
        import PySide6  # noqa: F401
        return
    except ImportError:
        pass
    message("Первый запуск: нужно поставить PySide6 (около 70 МБ, нужен интернет).\n\n"
            "Сейчас откроется чёрное окно установки, это займёт минуту-две.\n"
            "Когда оно закроется, программа запустится сама.")
    exe = Path(sys.executable)
    py = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    r = subprocess.run([str(py), "-m", "pip", "install", "--user", "--disable-pip-version-check",
                        "-r", str(HERE / "requirements.txt")],
                       creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    if r.returncode != 0:
        message("Не получилось поставить PySide6. Проверь интернет и запусти ещё раз.\n\n"
                "Или поставь вручную в терминале:\npy -3 -m pip install --user PySide6-Essentials", error=True)
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--screenshot", help="(для проверки) сохранить снимок окна и выйти")
    ap.add_argument("--open", help="(для проверки) открыть проект по имени")
    ap.add_argument("--folder", help="(для проверки) открыть папку active/done/idea")
    ap.add_argument("--storage-path", help="(для проверки) открыть папку в хранилище")
    ap.add_argument("--scroll", action="store_true", help="(для проверки) прокрутить страницу проекта вниз")
    ap.add_argument("--make-shortcut", action="store_true", help="создать ярлык на рабочем столе и выйти")
    ap.add_argument("--wait", action="store_true", help="(перезапуск) дождаться, пока закроется прошлая копия")
    args = ap.parse_args()

    _ensure_pyside()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Bloknot3D.App")

    from PySide6.QtCore import QStandardPaths, QTimer
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    import tint
    tint.install(SETTINGS.get("tint", "green"))
    from importlib import import_module
    theme = import_module(f"{PKG}.theme")
    MainWindow = import_module(f"{PKG}.main_window").MainWindow
    Config = import_module(f"{PKG}.storage").Config

    app = QApplication(sys.argv)
    if args.make_shortcut:
        print(import_module(f"{PKG}.shortcut").create_desktop_shortcut())
        return

    # одна копия программы: повторный запуск просто показывает уже открытое окно
    server = None
    if not args.screenshot:
        name = f"Bloknot3D-{os.environ.get('USERNAME', 'user')}"
        for _ in range(40 if args.wait else 0):
            probe = QLocalSocket()
            probe.connectToServer(name)
            if not probe.waitForConnected(200):
                break
            probe.disconnectFromServer()
            time.sleep(0.25)
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(500):
            sock.write(b"show")
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return
        QLocalServer.removeServer(name)
        server = QLocalServer()
        server.listen(name)

    app.setApplicationName("Notebook 3D" if LANG == "en" else "Блокнот 3D")
    app.setQuitOnLastWindowClosed(False)
    theme.init_fonts()
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(theme.app_icon())

    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or str(Path.home())
    config = Config(Path(docs) / "Блокнот 3D")
    config.data.setdefault("lang", LANG)
    config.save()  # аддон Блендера читает отсюда путь к библиотеке

    win = MainWindow(config)
    win.show()

    if server is not None:
        def wake():
            conn = server.nextPendingConnection()
            if conn:
                conn.deleteLater()
            win.show_normal()
        server.newConnection.connect(wake)

    if args.folder:
        win.show_folder(args.folder)
    if args.open:
        for p in win.projects:
            if p.name == args.open:
                win.open_project(p)
    if args.storage_path:
        win.show_storage(args.storage_path)
    if not SETTINGS and not args.screenshot:
        QTimer.singleShot(300, win.open_settings)  # самый первый запуск: сразу выбрать папку, язык и цвет
    if not args.screenshot:
        QTimer.singleShot(2000, win.sync_addon)  # аддон ставится и обновляется сам
    if args.screenshot:
        def shot():
            if args.scroll:
                from PySide6.QtWidgets import QScrollArea
                sa = win.stack.currentWidget().findChild(QScrollArea)
                sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
                QApplication.processEvents()
            win.grab().save(args.screenshot)
            win.quit()
        QTimer.singleShot(1500, shot)
    sys.exit(app.exec())


if __name__ == "__main__":
    sys.excepthook = _excepthook
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        path = log_error(*sys.exc_info())
        message(f"Программа не смогла запуститься.\n\n{traceback.format_exc()[-600:]}\n\nПодробности: {path}",
                error=True)
        sys.exit(1)
