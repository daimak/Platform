# Предложение: гостевая статика и Origin в auth_gate (НЕ применено)

Источник: Холмс 2026-12-04. Правки `auth_gate.py` — ревью, бэкап, откат; только по слову Sovereign.

## Гостевая статика (P1)
`GUEST_STATIC_EXACT` включает `brief.js` (`auth_gate.py:29`); `guest_static_ok` (`:266-273`) пропускает любой `.js` с префиксом `solomon`, т.е. `solomon-data.js` (финансовые цели, дедлайны). `brief.js` содержит приватный адрес LAN, планы пентеста, имена переменных ключей.
- **Вариант 1 (минимальный):** убрать `brief.js` из `GUEST_STATIC_EXACT`; `guest_static_ok` возвращает False для `brief.js`, `*-data.js`, `*-live.js`; префикс заменить точным совпадением имени. grep гостевых страниц `command-center/agents/solomon.html` ссылок на `brief.js` не нашёл — проверить сессией гостя: `/command-center.html`, `/agents.html`, `/solomon.html`, `/style.css`, `/languages.js` = 200; `/brief.js`, `/solomon-data.js` = 404.
- **Вариант 2 (стабы):** гостю — санитизированные `demo-static/brief.js`, `solomon-data.js` (генерация в `make-demo-api.py`). Надёжнее, дороже; после варианта 1.

## Origin (P1)
`auth_gate.py:243` вырезает `origin`; `dashboard-server.py:1030-1041` требует его → 403 на POST admin/agent.
- **A (рекомендован):** гейт подставляет `Origin: http://<host>` для аутентифицированных admin/agent запросов (не для login/face). CSRF держится на SameSite/HttpOnly-сессии.
- **B:** бэк пропускает проверку при заголовке `X-Evo-Role` от гейта. Минус: заголовок подделывается локальным процессом.

## Приватные данные в `brief.js` (в git и в origin)
2 вхождения приватного адреса LAN. Чистить надо источник генерации и регенерировать; в истории git адрес уже есть — решение Sovereign: чистить историю или принять.
