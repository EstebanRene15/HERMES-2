@echo off
rem Hermes — lanzador del orbe (Programador de tareas: HermesOrbe, al iniciar sesión, interactivo).
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
if not exist output\agente mkdir output\agente
".venv\Scripts\python.exe" -X utf8 -m hermes.cli orbe --modo tuberia >> output\agente\orbe.log 2>&1
