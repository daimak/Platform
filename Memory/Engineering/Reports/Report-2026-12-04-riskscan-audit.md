# RiskScan · аудит свежих правок · 2026-12-04 (сохранил Бэрримор из ответа агента)

## ВЫЖИМКА
- Uncommitted: только untracked брифинг в `Memory/Barrymore/Briefings/`; `git diff HEAD --stat` пуст · git status · P-
- Новых секретоподобных строк в коммитах за 14 дней нет (проверены `Workspace/main.py`, `run_agent.py`, `dashboard-server.py`) · git log -p · P-
- `Workspace/main.py`: удалена строка-заглушка ANTHROPIC_API_KEY (dummy) · ab21bac · снижение риска
- Сервер привязан к 127.0.0.1 · `dashboard-server.py:2972` · ок
- P2: `shell=True`, `tunnel_cmd` из `arena.json` идёт в оболочку · `dashboard-server.py:307`
- P2: учётные данные мишеней отдаются в `GET /api/sandbox/pentest/status` · `dashboard-server.py:270` (роут :814)
- P2: `--tg-token` в argv (виден в списке процессов) · `orders_monitor.py:264`
- Утечка токена в логи закрыта (маскирование) · `orders_monitor.py:226`
- Решение Sovereign: применять ли три патча (`Memory/Barrymore/Proposals/P2-security-patches.md`); агент ничего не правил.

---
## ПОДРОБНО
Окно 14 дней: коммиты 2daf3be, 3287c5b, ab21bac, 7c7da12, 2babeb4, b726518, 28822b1, 668a9be. Нового риска нет; три P2 прошлого прогона остаются. Содержимое `eVo/dashboard/*.js` (brief.js, app.js) на XSS детально не разбиралось, гипотез нет. Список удалённых файлов (`--diff-filter=D HEAD~30`) шире окна и в выводы не взят.

Изменения чувствительных файлов в окне: `Workspace/main.py` (ab21bac), `tools/agents/run_agent.py` (2d94613, добавлен token_logger, секретов в добавленных строках нет), `tools/barrymore/dashboard-server.py` (b726518, +28/−4, в основном фиксы). `auth_gate.py`, `security-targets.json`, `registry.json`, `.env*` в окне не менялись.

Патчи и оценка риска регрессии — в `Memory/Barrymore/Proposals/P2-security-patches.md`. Порядок: патч 3, затем 2 (после проверки фронта), патч 1 — после просмотра `tunnel_cmd` в `arena.json` (файл вне git, агент его не открывал).
