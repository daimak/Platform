#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""path_check — сверка путей, упомянутых в документе, с git (для Франклина/Холмса).

  python tools/barrymore/path_check.py Docs/Map.md

Для каждого пути-в-обратных-кавычках (`dir/file.ext`) печатает статус:
  OK       — есть в git (git ls-files)
  ignored  — нет в git, но игнорируется (.gitignore): ожидаемо для рантайм-файлов
  MISSING  — нет в git и не игнорируется: кандидат на «битую ссылку»
Файлы НЕ открываются и не читаются (кроме самого документа); приватные зоны только
сверяются строкой. Только stdlib, только чтение. Код возврата 1, если есть MISSING.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATH_RE = re.compile(r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-*]+)+/?|[A-Za-z0-9_\-]+\.(?:md|py|js|html|json|ps1|css|yml|yaml|txt))`")
SKIP_PREFIX = ("/api/", "http", "release/", "origin/")
SHORTHAND = re.compile(r"\.\w+(/\w+)+$")  # «x.html/css/js» — сокращение, не путь

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def git(*args: str) -> str:
    r = subprocess.run(("git",) + args, cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout


def extract(text: str) -> list:
    """Уникальные пути из текста документа с номерами строк."""
    seen, out = set(), []
    for n, line in enumerate(text.splitlines(), 1):
        for m in PATH_RE.finditer(line):
            p = m.group(1)
            if p.startswith(SKIP_PREFIX) or "*" in p or p in seen or SHORTHAND.search(p):
                continue
            seen.add(p)
            out.append((n, p))
    return out


def classify(path: str, tracked: set) -> str:
    clean = path.rstrip("/")
    if clean in tracked or any(t.startswith(clean + "/") for t in tracked):
        return "OK"
    if "/" not in clean and any(t.rsplit("/", 1)[-1] == clean for t in tracked):
        return "OK"  # голое имя файла: есть где-то в репозитории
    for cand in (path, clean):
        if subprocess.run(["git", "check-ignore", "-q", cand], cwd=ROOT).returncode == 0:
            return "ignored"
    return "MISSING"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    doc = (ROOT / sys.argv[1]).resolve()
    try:
        rel = doc.relative_to(ROOT).as_posix()
    except ValueError:
        print("Отказ: документ вне корня репозитория")
        return 2
    if rel.startswith(("Workspace/.env", "private/", "intel/", "pentest/")):
        print("Отказ: запретная зона")
        return 2
    tracked = set(git("ls-files").splitlines())
    rows = [(n, p, classify(p, tracked)) for n, p in extract(doc.read_text(encoding="utf-8-sig", errors="replace"))]
    for n, p, st in rows:
        if st != "OK":
            print(f"{st:8} {sys.argv[1]}:{n}  {p}")
    miss = sum(1 for r in rows if r[2] == "MISSING")
    print(f"\nПутей: {len(rows)}, OK: {sum(1 for r in rows if r[2] == 'OK')}, "
          f"ignored: {sum(1 for r in rows if r[2] == 'ignored')}, MISSING: {miss}")
    return 1 if miss else 0


if __name__ == "__main__":
    raise SystemExit(main())
