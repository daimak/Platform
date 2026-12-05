@echo off
chcp 65001 >nul
rem Временный токен облака: выпуск и шифрованное хранение. Вводится только мастер-пароль базы.
rem Дописать в конец: --status (только проверить сохранённый токен), --no-env, --reset-creds.
python "C:\Work\Platform\tools\keepass\sc_token.py" %*
echo.
pause
