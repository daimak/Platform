# Франклин: проверка навигационных документов (версия 2026-12-04)

Навигационные документы: `README.md`, `Docs/Map.md`, `Docs/AI-ONBOARDING.md`, `.github/copilot-instructions.md`, `PLATFORM.md`, `SYSTEM_SUMMARY.md`, `Memory/Context/CURRENT.md`, `Memory/Engineering/STATE.md`.

| Утверждение | Команда проверки |
|---|---|
| версия | `cat VERSION` против `python -I tools/barrymore/state_probe.py` (блок version_mentions) |
| пути существуют | `python -I tools/barrymore/path_check.py <документ>`: «MISSING» = нет в git и не игнорируется; «ignored» — не ошибка |
| возраст документа | `git log -1 --format=%cs -- <файл>` (порог устаревания задаёт Sovereign; по умолчанию 14 дней) |
| состав штата | `Memory/Agents/estate-staff.json` + `Memory/Agents/*.md` |
| непроиндексированное | `git ls-files Docs Memory/New_ideas` против имён в `Docs/Map.md` |

Шаблон таблицы: файл / устаревшее / факт+источник / предложенная замена / P0–P2. Приватные пути (`Workspace/private/**`) только сверять строкой, не открывать. Паспорт и файл агента согласованы: источники — `Core/`, `Vision/`, `Docs/Releases`, `Docs/Architecture`.
