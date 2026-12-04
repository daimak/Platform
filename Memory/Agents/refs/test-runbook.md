# Торвальдс: запуск тестов (версия 2026-12-04)

Рабочая форма (из корня репо): `python -I -B -m unittest discover -s <каталог> -p <файл>`. Dotted-форма `-m unittest tools.tests.X` под `-I` падает (нет `tools/__init__.py`, cwd убран из sys.path). `-B` — не писать `__pycache__`. До и после прогона сверить `git status`.

## Реестр безопасных тестов (проверено чтением кода)
| Тест | Пишет вне tmp? | Чем подменено | Проверено |
|---|---|---|---|
| tools/tests/test_envelope.py (14) | нет | чистые функции, I/O нет | 2026-12-04 |
| tools/tests/test_task_by.py (10, мост к tools/barrymore/test_task_store_by.py) | нет | `ACTIVE_DIR`→tmp, `log_event.DEFAULT_LOG_PATH`→tmp | 2026-12-04 |
| tools/barrymore/test_state_probe.py (5) | нет | только чтение (git, файлы) | 2026-12-04 |

Остальные ~15 тестов: перед запуском читать целиком (и импортируемые модули); безопасность держится на подмене констант — регрессия теста её ломает.

## Release-gate
`tools/evo-check.ps1` читает git и печатает ветку/чистоту/последний коммит; VERSION, CHANGELOG, `Docs/Releases/`, тесты, push-статус НЕ проверяет — сверять руками или через state_probe.
