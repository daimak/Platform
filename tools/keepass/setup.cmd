@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Секреты в базу KeePass
python "C:\Work\Platform\tools\keepass\setup.py" %*
echo.
pause
