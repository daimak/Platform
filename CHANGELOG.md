# Changelog

All changes in Platform are tracked here.

## Format
YYYY-MM-DD | change | reason | RFC

2026-06-30 | init decision system (D-001) | introduce structured thinking | RFC-001

2026-06-30

- Introduced Memory subsystem.
- Introduced Context Snapshots.
- Defined thinking versioning concept.
- Added architectural principle P9 (Evolution through MVP).

2026-10-19 | record first Gemini API test | added learning protocol and experiment log |

2026-10-22 | consolidate root docs into README, Docs, Notes | stop competing entry points |

2026-10-25 | engineering journal Memory/Engineering/ (protocol E-000, full audit E-001–E-008, secrets fix S-3) | durable cross-session engineering context | —

2026-10-25 | contour restructure: claude-chief-of-staff/ and Backup/ moved out of repo; graphify-out untracked; Interface/ removed; byte-identical duplicates dropped; Workspace/CURRENT.md renamed to notes-memory-design.md | one repository = one system | RFC-001

2026-10-25 | ADR consolidated into Core/Architecture/ADR (ADR-001..005 + INDEX); dangling ADR refs fixed | single ADR numbering space | RFC-001

2026-10-25 | RFC/ process created (README + RFC-001); D-002 branch model (develop / feature_X.Y.Z / release_X.Y.Z) | agreed change and release process | RFC-001

2026-10-25 | audit report archived: Memory/Archive/Reports/Report-2026-10-25-audit.md | record E-008 deliverable | —

2026-10-25 | Barrymore Morning Brief: deterministic generator + autonomous LLM agent (local FreeLLMAPI gateway, stdlib-only, ADR-003/004 compliant) | give Barrymore its own brains | —

2026-10-25 | Barrymore UX: map beacon removed, painted plaque is now the clickable entry; unread "Morning Brief" link under the plaque; user guide Docs/Barrymore.md | user request | —

2026-10-25 | Barrymore plaque becomes pure HTML over clean art: background swapped to Clear_main (painted text gone), portrait barrymore.png as separate layer, live greeting + task counter (tasks.js), "Review" link, geometry on CSS variables | user request | —

2026-10-26 | map layout: full-width frame with atmospheric blurred backdrop (no black bars, nothing cropped, plaque stays on-screen on 16:10); agent passports introduced in Memory/Agents (Barrymore partial-active, Solomon & Holmes drafts aligned with ADR-003/004) | user request + co-worked with second AI | —

2026-10-26 | new island "Holmes Study" on the map (beacon + modal + RU/EN), sidebars toggle; all 10 modals verified clickable | co-worked with second AI | —

2026-10-29 | Barrymore brief refresh button in dashboard; loopback-only local server runs the existing generator and returns the fresh report to the open modal | refresh Morning Brief on demand | —

2026-10-29 | Barrymore dashboard starts at Windows logon; source fingerprints avoid unchanged LLM runs; explicit Done tasks retain history for 48h before archival | persistent brief and task lifecycle | —

2026-10-29 | Platform v1.8.3: Tashkent time, silent Windows startup, cached Morning Brief, durable Barrymore task history and Graphify project report | on-demand, low-noise project overview | —

2026-10-29 | Maelstorm research beacons and translucent island markers | clarify island roles and reduce map clutter until hover | —

2026-10-29 | Platform v1.8.4: AI Sandbox usage ledger and security contour, Hunter cabinet in Core Citadel, project onboarding and context handoff | improve AI visibility, controlled safety checks, and continuity between sessions | —

2026-11-07 | Platform v1.8.7: planet button and worlds menu on index, world map v2 base (World_map_v2.png + generation prompt), excursion report-first tab with hard numbers, classic window controls in island modals, agents fleet panel (agents.html, dashboard-server +318 lines), kanban entity types (task/change/epic) and creation dates on cards, secret-gate phase 2 (RED on staged), ITIL task types API, evofind search, orders-triage radar | ship accepted night+day work as a version | —

2026-11-07 | cloud polygon kit Workspace/cloud/: bootstrap.sh, cloud-init for DigitalOcean and Yandex Cloud, compose stacks (DVWA, Juice Shop, n8n, Uptime Kuma, WireGuard), k3s installer, probe script, onboarding spec | one-command security/lab polygons on free cloud tiers | —

2026-11-07 | cloud workshop VM: Platform deployed to Yandex Cloud (Ubuntu 24.04, systemd dashboard service, loopback + SSH-tunnel access, read-only deploy key, runbook Docs/CLOUD-VM-RUNBOOK-2026-11-07-ZCode.md) | month-to-income workshop and showcase for the agent estate; dashboard stays private (one-way door) | —

2026-11-07 | templating protocol (Docs/TEMPLATING.md): Jinja2 templates in templates/ as source of truth, private per-host vars in Workspace/private/vars (untracked), renderer tools/render_templates.py with placeholder-safe repo mode, runbook converted to template | infra coordinates out of session memory and out of the public repo | —

2026-11-07 | cloud VM security lab: docker + compose, apt toolkit, practice targets from cloud kit bound to loopback only (fixes: compose 0.0.0.0 bindings and missing empty .env for secretless services) | docker bypasses ufw; lab targets must never face the internet; inventory kept in private zone | —

2026-11-07 | agent peer notes ("Заметка соседу"): agents may append one short note-to-a-neighbor line to routine LLM reports (run_agent.py -> Workspace/agents/peer-notes.jsonl, untracked); Barrymore plaque shows unread counter, digest panel in steward modal, GET/POST /api/peer-notes; Morning Brief gains one-line digest; ops: one-command dashboard restart script tools/ops/restart-dashboard.ps1 | agents occasionally show initiative and cross-talk at near-zero cost; launch stays manual (leash mode) | —
2026-11-09 | release 1.8.8: COMMAND CENTER штаб (топливо/конвейер/артефакты/ждёт-слова/деньги/сигналы + /api/tokens/usage), обсерватория Maelstorm (воронка/корабли/шлюпки), 14 драфт-миров + 13 превью (worlds-draft, выбор за Sovereign), принцип P12 нейтральность инструмента, план Dark Watch, intel-картотека выведена из git (visibility rule) | consolidation of 08-09.11 sessions | —

2026-11-14 | release 1.8.81: штаб v2 — живое топливо (кольцо запаса в днях на оценке 440M + бюджет-полоса «в наличии/израсходовано»), 4 темы с кнопкой-циклом (Рассвет/Орхидея/Альянс/Бункер), меню-компас (одна иконка вместо шести), оживление (светлячки/дыхание фона/блеск заголовка/подъём панелей), многослойный фон с авророй-дрейфом, виньеткой и зерном; фикс «полос в Магадан» (minmax(0,1fr)+wrap); лейн «Витрина продаж»: стенд-витрина (/board/ демо-дашборд, /demo/ Excel, /uslugi.html), пинг-сторожка 15 мин, кворки ×3, OLX-объявление, Fiverr/Upwork-пакет, каналы+КП | consolidation of 13-14.11 sales-lane sessions | —

2026-11-15 | release 1.8.9: nav-dock v6 — ядро Эво в шапке слева сверху на ВСЕХ экранах (assets/logo-core.png, панель дверей раскрывается по диагонали вправо-вниз, плашка Бэрримора не накрывается, док справа-снизу снят); агенты: «тихая карта» v=6 (подписи по щелчку, тумблер 🗺/🏷) + канбан-приёмка рейсов (POST /api/voyages/verdict → voyage-verdicts.jsonl вне git, кнопки «всё норм»/«доработка») + Соломон-экскурсовод; money-map.html в штабе (дверь «🗺 Карта денег», 4 ревизии C1–C4 ждут вайб-выбор); витрина: STATUS, uslugi, outreach-база 30 адресатов (A:17), ташкентские каналы (platforms-tashkent, tashkent-channels, yandex-uslugi-uz), board/landing, скрипты пинг-сторожки; чистка Vision: 13 устаревших доков сняты (восстановимы из истории) | consolidation of 14-15.11 sessions | —

2026-11-20 | release 1.9.0: поколение «Институты» — Зал правления (council.html + council.js + /api/council/*, council_dispatch.py, диспуты через шлюз :31415, шкала CEO-0..5, Соломон модератор CEO-1, собрание #1 «Деньги к 04.12»), Зал стендапа (standup.html, доклады в standup-data.json), Команда eVo (staff-table.html — живая SVG-оргсхема: CEO-атом с ломаными орбитами, фон = карта мира с потоками); auth-gate на ВМ (443→8767, роли admin/agent/member/guest, инвайты-ссылки, rate-limit, P0 traversal fixed, auth_gate.py + dashboard-server.py); sign-lab (варианты Леонардо/Паганель); job_search_results_salary.json; favicon-32x32 на всех экранах, BOM вычищен с 37 файлов, пинг-лог витрины и scratch/ вне git | generation bump: платформа получила институты управления | —

2026-11-22 | штат v7 (estate-staff.json): поля island/resident_of у 18 членов — домены хозяев E-042 закреплены (Бэрримор/mainEstate, Холмс/holmesStudy, Ватсон/memoryLibrary, Гефест/aiSandbox, Магеллан/navigator, Сайрус Смит/workshop, Немо/harbor, Паганель/knowledgeArchive, Бендер/tradingQuarter, Синдбад/sinbadMarket, Леонардо/leonardoStudy, Maelstorm — три острова массивом), Хантер — резидент Магеллана (E-041); модалки островов дашборда показывают «👑 Хозяин» + жильцов (app.js v21, кэш /api/staff; фикс: резидент с заполненным resident_of не считается хозяином — Хантер на navigator раньше Магеллана в списке); README каталога паспортов актуализирован (состояние на 22.11) | закрыт кадровый хвост трудоустройства хозяев островов (E-042, E-060) | —

2026-12-05 | Команда Леонардо: `bridge.py staff`, `free -a <сотрудник>` (паспорт — промпт), пакетная обработка, `agent_tools.py zcode` (ZCode-агенты из `.claude/agents/`) | делегировать ЛЕОНАРДО часть задач штату; рутина — на FreeLLMAPI | —

2026-12-05 | Три мозга: мост `tools/llm/bridge.py` (`status`/`free`/`claude`), `Docs/THREE-BRAINS.md`, ключ FreeLLMAPI восстановлен в `Workspace/.env` | подружить z.ai, Claude Code и FreeLLMAPI; шлюз был отрезан | —

2026-12-05 | Золотая пайцза Леонардо: `Memory/Agents/PAIZA-LEONARDO.md`, ADR-006 (именное исключение из ADR-003/004), определения `.zcode/agents/leonardo.md` и `.claude/agents/leonardo.md`, инструкция `C:\Work\Didox\AGENTS.md`; паспорт, штат, CURRENT | убрать «глухой телефон» в Didox Stage: командир без рук | ADR-006
2026-12-05 | Квотермейн принят в штат: паспорт `Memory/Agents/Quartermain.md`, CEO-2 советник по экспедициям, испытательный срок; агенты `.claude/.zcode/agents/quartermain.md`; штат v8 (18) | слово Sovereign 05.12 «заводи Квотермейна»; был концептом без паспорта | —
2026-12-05 | Мельсторм уволен, Архимед принят капитаном Engine Core Atoll (CEO-4, Core Citadel, испытательный срок, read-only); Life Tree Sanctuary — свободное место без хозяина; штат v9, агенты Claude/ZCode | слово Дмитрия 05.12: «освободить Мельсторма от должности и нанять механика», «остановимся на Архимеде», «Life tree — отдельное место, там не будет хозяина» | E-071
2026-12-05 | Кадровые назначения делегированы Бэрримору (паспорт, п. 2.6; режим `staff` в навыке `/barrymore`); его первое решение — Atlas Outpost передан Магеллану как форпост Navigation Observatory; штат v10 | слово Дмитрия 05.12: «делает сам или передаёт ещё кому-то, но в любом случае контролирует и отчитывается мне» | E-072
2026-12-05 | Протокол командной работы `Memory/Agents/TEAMWORK.md`; строка эскалации в 19 паспортах и правилах моста; отчёт `Report-2026-12-05-teamwork-night.md` (три команды, 14 сотрудников, два тура, три лидера) | слово Sovereign 05.12: задача даётся команде, лидер собирает референс; архипелаги без жильцов | —

2026-12-03 | native Barrymore: skill /barrymore, tools/barrymore/state_probe.py, subagents in .claude/agents/ (Holmes, Watson, RiskScan, Franklin, Torvalds), summary-first report format; navigation docs and STATE/CURRENT actualized to 1.9.0; LOG E-061..E-064 | Barrymore as real orchestrator with code-verified facts; documents out of sync with VERSION | —
2026-12-05 | Сэнку оформлен в штат: CEO-4, капитан Maelstrom Observatory, на службе; отчёт С-2 «Наука против хрупкости» (протокол измерений скрапер-контура); штат v11 (19) | слово Дмитрия 05.12: «дай задание Сэнку, по выполнении пусть сходит к Бэрримору и тот оформит его в штат с правами на обсерваторию» | E-073
2026-12-05 | Нанят Джон фон Нейман: CEO-1, главный инженер, испытательный срок; паспорт `Memory/Agents/Neumann.md`, агенты `.claude/.zcode/agents/neumann.md`; Серебряная пайцза `Memory/Agents/PAIZA-NEUMANN.md`, ADR-007; штат v12 (20) | слово Дмитрия 05.12: «нанять фон Нэймана, дать Серебряную пайцзу — расширенные полномочия, может создавать учетные данные, но пусть сначала построит их хранилище» | ADR-007, E-075
2026-12-05 | Архимед разбужен: отчёт А-1 «Реестр решений» + А-2 «Точки отказа Платформы» (`Report-2026-12-05-archimedes-A1-A2.md`) | слово Дмитрия 05.12: «Архимеда буди и пусть работает» | E-074
2026-12-05 | Н-1 «Хранилище секретов»: команда подумала (9 + 4 ответов через шлюз), лидер фон Нейман собрал схему (`Report-2026-12-05-neumann-N1-secrets-vault.md`); находки — secret-гейт не стоит, ротация ключей и резерв KeePassXC не сделаны | слово Дмитрия 05.12: «хранение секретов — одна из важнейших задач… пусть команда подумает» | E-076
2026-12-05 | Н-1 этап 0: прототип `tools/vault/` доведён до 11 из 11 тестов; исправлен молчаливый выход `run` с кодом 0 | отчёт Н-1 (этап 0) | E-077
2026-12-05 | Н-1: KeePassXC 2.8.0 поставлен (портативно), `tools/keepass/import_env.py` — перенос `.env` в базу без печати значений, репетиция на тестовой базе | решение Дмитрия | E-078
2026-12-05 | Н-1: настоящий перенос `.env` в базу (2 из 2); `tools/keepass/sc_token.py` — выпуск и проверка временного токена стенда одной командой, доступ к панели в базе, адреса только в локальном файле; 10 тестов | слово Дмитрия 05.12: «прикрути его к нам в управление секретами» | E-079
2026-12-05 | Н-1: `tools/keepass/import_files.py` — перенос лежащих открыто файлов (SSH-ключи, kube, Docker, Claude) в базу вложениями без удаления исходников; поправка описи: ключей в коде нет | слово Дмитрия 05.12: «суй все что плохо лежит в KeePass, но исходники пока не удаляй» | E-079
2026-12-05 | Н-1: сверен факт: работает база KeePassXC, переносы `.env`, ключей и файлов, токен в хранилище стенда до ~06.12; автовыпуск токена по доступу из базы даёт 401 — отложен; 16 тестов; `RESTORE.md` исправлен | слово Дмитрия 05.12: «записывай только то что реально получилось и работает»; решение «ждем постоянный токен» | E-080
2026-12-05 | шесть задач штата М-1…М-6 через бесплатный шлюз: шаблоны Docs/Templates/mute-decision-pack.md и risk-matrix.md, отчёт Report-2026-12-05-staff-six-tasks.md | Дмитрий попросил раздать штату небольшие задачи; в репозиторий уложено только сверенное по файлам | E-081
2026-12-05 | import_files.py: режим `--only-plan` (перенос только пунктов списка, без встроенного набора); два переноса руками Дмитрия во вторую базу — 13 записей, сверка ок | пользователю нужна одна база со всеми ключами на этапе разработки | E-082
