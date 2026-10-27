@echo off
rem Hermes — lanzador del agente (Programador de tareas: HermesAgente, al iniciar sesión y ahora).
rem Corre independiente de cualquier sesión de Claude Code; log en output\agente\agente.log.
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
if not exist output\agente mkdir output\agente
".venv\Scripts\python.exe" -X utf8 -m hermes.cli ejecutar --broker mt5 --modo tuberia >> output\agente\agente.log 2>&1
