@echo off
rem Hermes - lanzador (Programador de tareas: HermesAgente, al iniciar sesion).
rem Desde la Fase 2 (2026-10-27) arranca a Hermes como GESTOR: lanza y vigila los bots (uno por
rem instrumento, [bots] en config\hermes.toml). Log en output\agente\gestor.log; cada bot en output\bots\ID\bot.log.
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
if not exist output\agente mkdir output\agente
".venv\Scripts\python.exe" -X utf8 -m hermes.cli gestor >> output\agente\gestor.log 2>&1
