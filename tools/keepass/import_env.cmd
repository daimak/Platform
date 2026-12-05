@echo off
chcp 65001 >nul
rem Перенос секретов из Workspace\.env в базу KeePassXC. Мастер-пароль вводится в этом окне.
rem Дописать --check в конец команды — только сверка, без записи.
python "C:\Work\Platform\tools\keepass\import_env.py" --db "C:\Users\madm\KeePass\platform.kdbx" %*
echo.
pause
