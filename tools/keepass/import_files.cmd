@echo off
chcp 65001 >nul
cd /d "%~dp0"
python "C:\Work\Platform\tools\keepass\import_files.py" --db "C:\Users\madm\KeePass\platform.kdbx" %*
echo.
pause
