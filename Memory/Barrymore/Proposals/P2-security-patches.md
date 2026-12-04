# Предложение: три патча P2 (НЕ применены)

Источник: RiskScan 2026-12-04; номера строк на HEAD `2daf3be`. Применять только по слову Sovereign, по одному, с проверкой. Рекомендуемый порядок: 3 → 2 → 1.

## Патч 3 · токен Telegram через окружение (риск регрессии низкий)
`tools/orders_monitor.py`:
```diff
 import argparse
+import os
@@
-    ap.add_argument("--tg-token", default=None, help="токен Telegram-бота для пуша")
+    ap.add_argument("--tg-token", default=os.environ.get("ORDERS_TG_TOKEN"),
+                    help="токен TG-бота; предпочтительно через env ORDERS_TG_TOKEN (argv виден в списке процессов)")
```
В докстроке (строка ~19) заменить `--tg-token XXX` на `ORDERS_TG_TOKEN=<TOKEN>`. Старый вызов с флагом продолжает работать; переменную задать там, где запущено дежурство (`--loop`).

## Патч 2 · не отдавать creds в статусе пентеста (риск средний)
`tools/barrymore/dashboard-server.py` ~:270:
```diff
-            "creds": t.get("creds"),
+            "has_creds": bool(t.get("creds")),
```
Сначала проверить потребителя: `grep -n "creds" eVo/dashboard/*.js` — фронт может показывать значение. Смягчённый вариант: оставить, но отдавать только для учебных мишеней и при loopback-Host (проверка около :659 — подтвердить). Контекст: сервер слушает 127.0.0.1 (:2972), риск ограничен локальными процессами и DNS-rebinding/CSRF из браузера.

## Патч 1 · запуск туннеля без оболочки (риск средний)
`tools/barrymore/dashboard-server.py` ~:283, :307:
```diff
-    import subprocess
+    import subprocess, shlex
@@
-    subprocess.Popen(cmd, shell=True,
-                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
+    try:
+        argv = shlex.split(cmd, posix=(os.name != "nt"))
+    except ValueError as error:
+        return {"ok": False, "error": f"tunnel_cmd не разбирается: {error}"}
+    subprocess.Popen(argv, shell=False,
+                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
```
Ломается, если `tunnel_cmd` в `arena.json` использует конвейеры, `&&`, редиректы, переменные оболочки или пути с пробелами без кавычек. Перед применением прочитать `tunnel_cmd` вручную (файл вне git, внутри могут быть адреса). Эксплуатация требует доступа к `arena.json`/`cloud-vm.json` на диске, не из HTTP.
