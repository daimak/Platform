# Сводка прогона агентов 2026-12-03 (сохранил Бэрримор)

Субагенты не могут писать файлы, поэтому полные отчёты Холмса, RiskScan, Франклина и Ватсона существуют только как тексты в сессии. Здесь — выжимки, вошедшие в доклад `Memory/Barrymore/Briefings/Brief-2026-12-03-2330.md`. При необходимости прогон повторяют командой `/barrymore audit` и сохраняют отчёты целиком.

- **RiskScan (14 дней):** P0/P1 нет; P2: `shell=True` в `dashboard-server.py:307`, токен TG через `--tg-token` (`orders_monitor.py:264`), учётные данные мишеней в статусе пентеста.
- **Холмс:** P0 прошлого аудита закрыт; P1: гостевая статика (`auth_gate.py:29`), конфликт Origin (`auth_gate.py:243` против `dashboard-server.py:1030`); журнал и версии отстают.
- **Ватсон:** журнал отстаёт от git (E-060 от 22.11), предложены поправки E-061…E-064; старые имена в `board.json`/`Agents/README.md`; `passport: null` у Senku и Analyst.
- **Франклин:** 9 пунктов устаревшего в README, Map, AI-ONBOARDING, copilot-instructions, PLATFORM, SYSTEM_SUMMARY, CURRENT.
