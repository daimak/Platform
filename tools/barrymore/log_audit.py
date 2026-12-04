#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""log_audit — проверка нумерации журнала Memory/Engineering/LOG.md (для Ватсона).

  python tools/barrymore/log_audit.py [путь_к_LOG.md]

Понимает: заголовки `## E-NNN | …`, поправки `E-NNN-CORR`, составные `E-A + E-B`,
диапазоны «E-002…E-006 в составе E-001». Печатает: последний номер, дубли, пропуски,
нарушения порядка дат. Только чтение, stdlib. Код возврата 1 при дублях/пропусках.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HEAD = re.compile(r"^#{2,3}\s+(E-\d+(?:-CORR)?)(?:\s*\+\s*(E-\d+))?\s*\|\s*([0-9]{4}-[0-9]{2}-[0-9]{2})?", re.M)
RANGE = re.compile(r"E-(\d+)\s*(?:…|\.\.\.|–|-)\s*E-(\d+)")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def analyze(text: str) -> dict:
    heads, dates, nums, corr = [], [], [], []
    for m in HEAD.finditer(text):
        ident, plus, date = m.group(1), m.group(2), m.group(3)
        heads.append(ident)
        if ident.endswith("-CORR"):
            corr.append(ident)
            continue
        nums.append(int(ident[2:]))
        if plus:
            nums.append(int(plus[2:]))
        if date:
            dates.append((ident, date))
    covered = set(nums)
    # диапазоны учитываем только в заголовках и строках «в составе», а не в прозе
    for line in text.splitlines():
        if line.lstrip().startswith("#") or "в составе" in line:
            for a, b in RANGE.findall(line):
                covered.update(range(int(a), int(b) + 1))
    dups = sorted({n for n in nums if nums.count(n) > 1})
    top = max(nums) if nums else 0
    gaps = [n for n in range(min(nums) if nums else 0, top + 1) if n not in covered]
    # порядок дат нестрогий: допускаем записи задним числом; фиксируем только явные «скачки назад» >31 дня
    back = []
    from datetime import date as D
    prev = None
    for ident, d in dates:
        try:
            cur = D.fromisoformat(d)
        except ValueError:
            continue
        if prev and (prev[1] - cur).days > 31:
            back.append(f"{ident} ({d}) после {prev[0]} ({prev[1].isoformat()})")
        prev = (ident, cur)
    return {"last": top, "headers": len(heads), "corrections": corr, "duplicates": dups,
            "gaps": gaps, "date_jumps_back": back}


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "Memory" / "Engineering" / "LOG.md"
    r = analyze(path.read_text(encoding="utf-8-sig", errors="replace"))
    print(f"Последняя запись: E-{r['last']:03d}; заголовков: {r['headers']}; поправок CORR: {len(r['corrections'])}")
    print(f"Дубли: {r['duplicates'] or 'нет'}")
    print(f"Пропуски (не покрытые составными/диапазонами): {['E-%03d' % g for g in r['gaps']] or 'нет'}")
    if r["date_jumps_back"]:
        print("Даты назад > 31 дня: " + "; ".join(r["date_jumps_back"]))
    return 1 if (r["duplicates"] or r["gaps"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
