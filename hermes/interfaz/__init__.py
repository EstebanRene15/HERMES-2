"""
Hermes — hermes/interfaz/
La interfaz de Hermes con el estilo de Kairós (v2.0):

  servidor.py    el "agente" para el orbe: servidor HTTP local (127.0.0.1:8791) con el estado, la
                 conversación (Claude Code), la voz, el micrófono, los avisos, el menú, los permisos y la
                 hibernación (`hermes interfaz`).
  voz_sapi.py    voz de Hermes: Microsoft Jorge por SAPI (respaldo Piper), reproducción con MCI.
  habla.py       para_voz() y estilo_jarvis(): solo cambian la forma del texto.
  mcp_hermes.py  servidor MCP (stdio) con las herramientas de Hermes para Claude Code.

El orbe (orbe/HermesOrbe.exe, C#) no tiene lógica: dibuja estados y manda lo que Esteban escribe.
"""
