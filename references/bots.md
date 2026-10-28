# Bots y Hermes como gestor (Fase 2, v1.9)

## Qué corre

`hermes gestor` (lo arranca `scripts\hermes_agente.cmd` o «iniciar» en el orbe) lanza un proceso por bot
y los vigila. Cada bot ejecuta sus órdenes en el MT5 con su número mágico; Hermes no envía órdenes de
estrategia, solo cierra posiciones para proteger la cuenta.

| Bot | Instrumento | Estrategia | Ventana (ET) | Mágico |
|---|---|---|---|---|
| nq_orb | USTEC.f | H18 ruptura del rango de apertura NY, rr 2 | entradas 09:45–11:30, salida 15:45 | 27101 |
| es_orb | US500.f | H18, rr 2 | igual | 27102 |
| xau_asia | XAUUSD | H20 deriva de Asia (largo) | entrada 18:15, salida 02:45 | 27103 |
| eur_orb | EURUSD | H18, rr 2 | entradas 09:45–11:30, salida 15:45 | 27104 |

Ninguno tiene ventaja estadística demostrada (state/edge-log.md, Fase 2: 0 de 43). Corren en modo
tubería: miden ejecución y gestión.

## Qué hace Hermes

- Límites de cuenta: pérdida del día operativo 100 USD (realizado + flotante) → pausa global y cierre;
  equity ≤ 9.500 → kill switch. La pausa por límite diario se levanta sola a las 18:00 ET.
- Bot caído (sin latido > 3 min) → lo relanza, máximo 3 veces por hora.
- Por bot: racha de 5 pérdidas o −4 R en el día → pausa hasta el siguiente día operativo. Con n ≥ 20 y
  R medio en vivo por debajo de lo esperado en estrés menos 2 errores estándar → riesgo a la mitad;
  con n ≥ 40 → pausa hasta tu decisión.
- Cada trade cerrado deja una lección (determinista y de Claude) en la bitácora y en
  `state/lecciones_bots.md`.
- Claude revisa los bots cada hora en sesión: continuar, reducir, pausar o reanudar, dentro de topes.
- A las 17:05 ET escribe el informe del día operativo con auditoría de Claude.

## Controles

- `state/KILL_SWITCH`: todos cierran y no abren. `state/PAUSA`: nadie abre.
- `state/bots/<id>/control.json`: `pausado`, `multiplicador` (0–1), `motivo`, `por`. Lo escribe Hermes;
  puedes editarlo tú (pon `"por": "esteban"` y Hermes no lo reanuda por su cuenta).

## Bitácora auditable

`output/bitacora/bitacora.jsonl`: solo anexar, cada entrada encadenada con SHA-256 a la anterior.

```
hermes bitacora --verificar          # recalcula la cadena: detecta ediciones y borrados
hermes bitacora --informe            # informe del día operativo de hoy
hermes bitacora --ultimas 30
```

Cada trade guarda: bot, estrategia, dirección, volumen, hora de entrada y salida (ET), precio
esperado y real, slippage, spread, stop y objetivo iniciales, riesgo en USD, PnL con comisión y swap,
R, motivo de salida y si es evidencia de edge (siempre «no» en tubería).

## Investigación detrás

`hermes multiactivo --datos --mapas --backtest --diario` reproduce todo:
`output/multiactivo/mapas/` (mapas de calor), `fase2/` (ronda 1) y `fase2_diario/` (ronda 2).

## Abrir Hermes

Doble clic en «Hermes» (escritorio o menú Inicio). Arranca el gestor y los bots si no están corriendo y abre
el orbe. Cerrar el orbe no detiene a los bots: para eso, clic derecho en el orbe → Detener agente, o el
kill switch. Para anclarlo a la barra de tareas: clic derecho en el acceso directo del escritorio → Mostrar
más opciones → Anclar a la barra de tareas (Windows 11 no deja que un programa lo haga por ti).

## Cerebro

El razonamiento de Hermes (revisión de bots, lecciones, veto, auditorías) corre por Claude Code con tu sesión
del plan Max: no gasta créditos de la API. Siguen en la API el briefing con búsqueda web y el chat del orbe,
porque usan herramientas de la API.
