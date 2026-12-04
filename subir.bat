@echo off
cd /d "%~dp0"
git pull --rebase --autostash origin main || (echo Hubo un conflicto al bajar cambios. No se subio nada. & pause & exit /b 1)
git add -A
git commit -m "Cambios desde %COMPUTERNAME% %DATE% %TIME:~0,5%"
git push origin main
pause
