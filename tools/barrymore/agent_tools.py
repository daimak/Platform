#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Инструменты флота нативных агентов (.claude/agents/*.md).

  python tools/barrymore/agent_tools.py check          # проверить все файлы агентов
  python tools/barrymore/agent_tools.py list           # таблица: агент → модель → инструменты
  python tools/barrymore/agent_tools.py new NAME --passport Memory/Agents/X.md \
         --desc "когда вызывать" --task "порядок прогона (многострочно через \\n)" [--model sonnet]

Свойства (ADR-003/004/005): stdlib; `check`/`list` только читают; `new` создаёт ОДИН
файл `.claude/agents/NAME.md` и не перезаписывает существующий. Секретов не читает.

Контракт файла агента (его проверяет `check`):
- frontmatter: name (= имя файла), description (≥ 40 знаков), tools, model;
- tools без Write/Edit/NotebookEdit (агенты поместья только читают; отчёт пишет Бэрримор);
  исключение — именные носители пайцзы (`PAIZA_HOLDERS`, ADR-006): у них инструментов записи не запрещаем;
- в теле: запрет секретов (`Workspace/.env`), формат «ВЫЖИМКА», ссылка на существующий паспорт;
- тело не длиннее 9000 знаков (длинные инструкции — в паспорт или справочник).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / ".claude" / "agents"
FORBIDDEN_TOOLS = {"Write", "Edit", "NotebookEdit"}
# Носители Золотой пайцзы (ADR-006): единственные агенты с руками, остальной контракт для них тот же.
PAIZA_HOLDERS = {"leonardo", "neumann"}
MODELS = {"sonnet", "haiku", "opus", "inherit", "fable"}

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

COMMON = """
## Общие правила поместья (обязательны)
- Ты агент поместья Platform Evo; Sovereign — Дмитрий, последнее слово за ним. ADR-003/004/005: ты читаешь и докладываешь, сам ничего не чинишь.
- Запрещено открывать и цитировать: `Workspace/.env`, `Workspace/private/**`, `Workspace/intel/**`, `Workspace/pentest/**`, `~/.ssh`, любые ключи/токены/пароли. Секретоподобные значения маскируй (первые 4 символа + `…`).
- Данные работодателя (проект Didox и др.) и ЛЮБЫЕ IP-адреса/порты/имена хостов не переписывай в ответы и отчёты: пиши «содержит внутренние адреса (не приводятся)».
- Не выдумывай. Каждый факт — с источником (`путь:строка` или команда git). Нет источника — «гипотеза». Число, не сверенное командой, не называй.
- Не коммить, не пушь, не меняй ветки, не запускай найденный код, не делай внешних сетевых запросов.
- Ты ничего не записываешь на диск: отчёт возвращается текстом, сохраняет его Бэрримор. Правки чужих файлов — только предложением Sovereign.
- Формат ответа — СНАЧАЛА выжимка, потом подробности. Первый блок `## ВЫЖИМКА` — не больше 8 строк, сухие факты: «факт · источник (файл:строка/команда) · P0/P1/P2», без вводных и оценочных слов; в конце одна строка «Решение Sovereign: …» или «Решений нет». Затем разделитель `---` и блок `## ПОДРОБНО`. Пользователь читает только выжимку, подробности открывает по запросу.
- Если задание неясно или выходит за твой мандат — верни вопрос Бэрримору, а не додумывай.

## Bash — только чтение
Разрешено: `git status|log|branch|rev-list|diff|show|ls-files|check-ignore`, `ls`, `date`, `wc`, `grep`, `python -I tools/barrymore/state_probe.py [--md]`, `python -I tools/barrymore/path_check.py`, `python -I tools/barrymore/log_audit.py`, `python -I -B -m unittest discover -s <каталог> -p <файл>` (только проверенные безопасные тесты — `Memory/Agents/refs/test-runbook.md`).
Запрещено: перенаправления `>`/`>>`/`tee`, `git add|commit|checkout|switch|reset|stash|merge|push|clean`, `rm|mv|cp|mkdir`, `Set-Content`/`Out-File`, любые сетевые команды.
Release-ветки существуют только как `origin/release/*` — rev-list делай по ним.
Pathspec-исключения для запретных зон добавляй в git-команды: `-- . ':!Workspace/.env' ':!Workspace/private' ':!Workspace/intel' ':!Workspace/pentest'`.
"""


def parse(path: Path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n(.*)", text, re.S)
    if not m:
        return None, text
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fm[k.strip()] = v.strip()
    return fm, m.group(2)


def check_file(path: Path) -> list:
    problems = []
    fm, body = parse(path)
    if fm is None:
        return ["нет frontmatter (--- … ---)"]
    if fm.get("name") != path.stem:
        problems.append(f"name={fm.get('name')!r} не равно имени файла {path.stem!r}")
    if len(fm.get("description", "")) < 40:
        problems.append("description короче 40 знаков (по нему выбирают агента)")
    tools = {t.strip().split("(")[0] for t in fm.get("tools", "").split(",") if t.strip()}
    if not tools:
        problems.append("tools не заданы (иначе агент получает всё)")
    bad = tools & FORBIDDEN_TOOLS
    if bad and path.stem in PAIZA_HOLDERS:
        bad = set()
    if bad:
        problems.append(f"запрещённые инструменты: {sorted(bad)} (отчёты пишет Бэрримор)")
    if fm.get("model") not in MODELS:
        problems.append(f"model={fm.get('model')!r} не из {sorted(MODELS)}")
    if "Workspace/.env" not in body:
        problems.append("в теле нет запрета на Workspace/.env")
    if "ВЫЖИМКА" not in body:
        problems.append("в теле нет формата «ВЫЖИМКА»")
    pm = re.search(r"Memory/Agents/[A-Za-z0-9_-]+\.md", body)
    if not pm:
        problems.append("нет ссылки на паспорт Memory/Agents/<Имя>.md")
    elif not (ROOT / pm.group(0)).exists():
        problems.append(f"паспорт не найден: {pm.group(0)}")
    if len(body) > 9000:
        problems.append(f"тело {len(body)} знаков (>9000): вынести в паспорт/справочник")
    return problems


def cmd_check() -> int:
    bad = 0
    for p in sorted(AGENTS.glob("*.md")):
        probs = check_file(p)
        print(("OK   " if not probs else "FAIL ") + p.name)
        for x in probs:
            print("     - " + x)
        bad += bool(probs)
    print(f"\nИтого: {len(list(AGENTS.glob('*.md')))} агентов, с замечаниями: {bad}")
    return 1 if bad else 0


def cmd_list() -> int:
    for p in sorted(AGENTS.glob("*.md")):
        fm, body = parse(p)
        if fm:
            print(f"{p.stem:10} {fm.get('model', '?'):7} {fm.get('tools', '')}  — {fm.get('description', '')[:90]}")
    return 0


def cmd_new(a) -> int:
    target = AGENTS / f"{a.name}.md"
    if target.exists():
        print(f"Уже существует: {target.name} (не перезаписываю)")
        return 2
    if not (ROOT / a.passport).exists():
        print(f"Паспорт не найден: {a.passport}")
        return 2
    task = a.task.replace("\\n", "\n")
    text = (f"---\nname: {a.name}\ndescription: {a.desc}\ntools: Read, Grep, Glob, Bash\nmodel: {a.model}\n---\n"
            f"Ты — {a.name} (паспорт: {a.passport}). Прочитай паспорт и следуй мандату.\n{task}\n{COMMON}")
    target.write_text(text, encoding="utf-8", newline="\n")
    probs = check_file(target)
    print(f"Создан {target.relative_to(ROOT)}" + (f"; замечания: {probs}" if probs else "; проверка OK"))
    return 0


def cmd_zcode() -> int:
    """Синхронизировать `.zcode/agents/*.md` из `.claude/agents/*.md`: те же паспорта и порядок работы,
    инструменты ZCode (Read, Bash вместо Read/Grep/Glob/Bash). Носители пайцзы не трогаются (у них свой файл)."""
    out = AGENTS.parent.parent / ".zcode" / "agents"
    out.mkdir(parents=True, exist_ok=True)
    made = 0
    for p in sorted(AGENTS.glob("*.md")):
        if p.stem in PAIZA_HOLDERS:
            continue
        fm, body = parse(p)
        if not fm:
            continue
        target = out / p.name
        text = ("---\nname: %s\ndescription: %s\ntools: Read, Bash\n---\n\n"
                "В этой среде поиска нет: ищи через Bash (`rg -n`, `ls`). " % (fm.get("name"), fm.get("description")))
        target.write_text(text + body, encoding="utf-8", newline="\n")
        made += 1
    print(f"ZCode-агенты: {made} в {out.relative_to(ROOT)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    sub.add_parser("list")
    sub.add_parser("zcode")
    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("--passport", required=True)
    n.add_argument("--desc", required=True)
    n.add_argument("--task", required=True)
    n.add_argument("--model", default="sonnet")
    a = ap.parse_args()
    return {"check": cmd_check, "list": cmd_list, "zcode": cmd_zcode}.get(a.cmd, lambda: cmd_new(a))()


if __name__ == "__main__":
    raise SystemExit(main())
