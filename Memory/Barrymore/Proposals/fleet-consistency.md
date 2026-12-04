# Предложение: согласование штата и ссылок (НЕ применено, штат — решение Sovereign)

Источник: Ватсон 2026-12-04. Вариант B (рекомендован Ватсоном) = п.1–4.

1. `Memory/Council/board.json:30`: «Паганель» → «Франклин», passport → `Memory/Agents/Franklin.md` (id `paganel` оставить). Строка 33: «Сайрус Смит» → «Торвальдс», passport → `Memory/Agents/Torvalds.md` (id `cyrus-smith` оставить). `updated` → 2026-12-04.
2. `Memory/Agents/README.md:43`: «Паганель» → «Франклин», «Сайрус Смит» → «Торвальдс»; число паспортов сверить.
3. `estate-staff.json`: `passport` у `analyst` → `Memory/Agents/Analyst.md`; у гостя `senku` → `Memory/Agents/Senku.md` (cli-staff и chief-of-staff — null).
4. `estate-staff.json`: `version` 7 → 8, `updated` → 2026-12-04, в `comment` — про переименования (id сохранены), Сэнку, заполненные passport.
5. После правок: `python -I tools/barrymore/state_probe.py --md`; проверить дашборд (читает файл с диска).
Без v8: выполнить п.1–3.
