"""Собирает английскую версию: из app/ делает app_en/, из аддона — blender_notebook_en.py.

Русские строки заменяются по словарю tools/en.json {русская строка: английская}.
Строки с пометкой «# keep» в конце строки кода не трогаются: это имена папок и ключи данных,
они должны быть одинаковыми в обоих языках.

    py tools/make_en.py          собрать (ошибка, если чего-то нет в словаре)
    py tools/make_en.py --list   показать непереведённое
"""
import ast
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DICT = ROOT / "tools" / "en.json"
CYR = re.compile("[а-яёА-ЯЁ]")
SKIP = {"build_video.py"}


def docstrings(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            b = n.body[0]
            if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant):
                out.add(id(b.value))
    return out


def walk(src, on_string):
    """Вызвать on_string для каждой русской строки; если вернула текст — подставить."""
    tree, lines = ast.parse(src), src.splitlines()
    skip = docstrings(tree)
    for n in ast.walk(tree):  # отладочный print никто не видит
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "print":
            skip |= {id(x) for x in ast.walk(n)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and CYR.search(n.value) and id(n) not in skip:
            if "# keep" in lines[n.lineno - 1] or "# keep" in lines[n.end_lineno - 1]:
                continue
            new = on_string(n.value)
            if new is not None:
                n.value = new
    return tree


def sources():
    yield from ((p, ROOT / "app_en" / p.name) for p in sorted((ROOT / "app").glob("*.py")))
    a = ROOT / "blender_addon"
    yield a / "blender_notebook.py", a / "blender_notebook_en.py"


def main():
    table = json.loads(DICT.read_text(encoding="utf-8")) if DICT.is_file() else {}
    missing = {}
    out = []
    for src, dst in sources():
        text = src.read_text(encoding="utf-8")
        if src.name in SKIP:
            out.append((dst, text))
            continue

        def tr(s, name=src.name):
            if s not in table:
                missing.setdefault(s, name)
            return table.get(s)
        code = ast.unparse(walk(text, tr))
        if src.name == "lang.py":
            code = code.replace("LANG = 'ru'", "LANG = 'en'")
        out.append((dst, code + "\n"))
    if missing:
        (ROOT / "tools" / "missing.json").write_text(json.dumps(list(missing), ensure_ascii=False), encoding="utf-8")
        if "--list" in sys.argv:
            for i, s in enumerate(missing):
                print(i, json.dumps(s, ensure_ascii=False)[1:-1], sep="|")
        print(f"нет перевода: {len(missing)}")
        return 1
    shutil.rmtree(ROOT / "app_en", ignore_errors=True)
    for dst, code in out:
        dst.parent.mkdir(exist_ok=True)
        dst.write_text(code, encoding="utf-8")
    print("app_en собран, строк в словаре:", len(table))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
