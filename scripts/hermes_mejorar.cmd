@echo off
rem Hermes — lanzador del ciclo de auto-mejora (Programador de tareas: HermesMejorar, diario 17:30 hora local).
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
if not exist output\mejora mkdir output\mejora
".venv\Scripts\python.exe" -X utf8 -m hermes.cli mejorar --max-variantes 24 >> output\mejora\bucle.log 2>&1
