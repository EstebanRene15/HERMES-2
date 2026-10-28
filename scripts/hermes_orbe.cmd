@echo off
rem Hermes — lanzador (Programador de tareas: HermesOrbe, al iniciar sesión). Abre la interfaz y el orbe.
cd /d "%~dp0.."
start "" ".venv\Scripts\pythonw.exe" "scripts\hermes_app.pyw" %*
