# Холмс: порядок аудита (версия 2026-12-04)

1. `python -I tools/barrymore/state_probe.py --md` — факты (версии, сервисы, задачи, свежесть отчётов, штат).
2. Гигиена: `git status --porcelain`, `git branch -vv -a`, `git log --since=14.days --stat`; расхождение `main` и `origin/release/*` через `git rev-list --left-right --count`.
3. Предыдущий отчёт: самый поздний по ИМЕНИ ФАЙЛА `Memory/Engineering/Reports/Report-*-holmes-audit.md` с датой не позже сегодняшней (дату брать из `date +%F`). Статусы находок: new / persisting / resolved.
4. Безопасность: гостевая статика и Origin в `auth_gate.py` ↔ `dashboard-server.py`; секреты и адреса — по `riskscan-patterns.md`; привязка `127.0.0.1`.
5. Противоречия документов: `python -I tools/barrymore/path_check.py Docs/Map.md` (пути, которых нет в git и не игнорируются).
6. Формат: ВЫЖИМКА ≤8 строк → `---` → ПОДРОБНО (Вывод / Ключевые факты / Варианты / Риски / Рекомендация / Что нужно от Sovereign).
Правило: нет источника — «гипотеза»; значения секретов не приводить; адреса не приводить.
