@echo off
rem Hermes — instala las tareas programadas de Windows para que el agente, el orbe y el ciclo de
rem mejora corran solos (al iniciar sesión y, el ciclo de mejora, cada día a las 16:30 hora local
rem = 17:30 ET). Ejecutar UNA vez haciendo doble clic (no requiere administrador).
rem Hermes no puede instalarlas por sí mismo: crear persistencia es decisión de Esteban.
setlocal
set ROOT=%~dp0..
for %%I in ("%ROOT%") do set ROOT=%%~fI
schtasks /Create /F /TN "HermesAgente"  /TR "\"%ROOT%\scripts\hermes_agente.cmd\""  /SC ONLOGON /RL LIMITED /IT
schtasks /Create /F /TN "HermesOrbe"    /TR "\"%ROOT%\scripts\hermes_orbe.cmd\""    /SC ONLOGON /RL LIMITED /IT
schtasks /Create /F /TN "HermesMejorar" /TR "\"%ROOT%\scripts\hermes_mejorar.cmd\"" /SC DAILY /ST 16:30 /RL LIMITED
echo.
echo Tareas creadas. Para arrancarlas ahora sin reiniciar sesion:
echo   schtasks /Run /TN HermesAgente   ^&^&   schtasks /Run /TN HermesOrbe
echo Para quitarlas:  schtasks /Delete /F /TN HermesAgente  (y HermesOrbe, HermesMejorar)
pause
