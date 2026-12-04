@echo off
cd /d "%~dp0"
echo Bajando cambios de GitHub...
git pull --rebase --autostash origin main
pause
