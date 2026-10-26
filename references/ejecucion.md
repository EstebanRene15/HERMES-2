# Ejecución con MT5 — guía de operación

Desde v1.4 Hermes ejecuta órdenes vía MetaTrader 5; desde v1.5 gestiona la cuenta como cartera
(varias celdas, límites de cuenta, sizing por riesgo) y tiene un orbe de control. En qué cuenta se
usa (demo o real) y cuándo lo decide Esteban (rules-changed 2026-10-26). Hermes imprime y registra
`CUENTA DEMO` o `CUENTA REAL` al conectar; no bloquea ninguna de las dos.

## Estado de la cuenta actual (sonda 2026-10-26)

| Dato | Valor |
|---|---|
| Servidor / cuenta | MetaQuotes-Demo · 10013316188 · 100.000 USD · DEMO |
| Hora del servidor | UTC+2 (`tz_broker = "Etc/GMT-2"`); el vigilante avisa si se desfasa |
| Micro futuros CME | **no existen** en este servidor |
| Sustitutos | MES → `US500`, MNQ → `USTEC` (índices CFD, 1 USD/pt/lote, paso 0,1 lote, spread 0,3 / 0,9 pts) |
| Operabilidad | `US500`, `USTEC`, `US500M`, `USTECH100M`: `trade_mode = 0` → **no operables en esta demo** |
| Algo Trading | **apagado** en el terminal: toda orden sería rechazada |

Con eso, hoy el agente puede **observar** (datos, régimen, señales, pensamientos) pero la guardia
bloquea cualquier orden por "símbolo no operable" y "Algo Trading desactivado". Para operar hace falta:

1. Activar el botón **Algo Trading** en el terminal MT5 (barra superior) y, en Herramientas → Opciones →
   Asesores Expertos, permitir el trading algorítmico.
2. Una cuenta demo en un broker que permita operar esos índices CFD (la mayoría de brokers de CFD lo
   permiten en demo) **o**, mejor para la investigación de Hermes, un broker de futuros con MT5 (p. ej.
   AMP Futures) donde MES y MNQ existan de verdad. Ajustar `[agente.simbolos]` y `tz_broker`.

Los CFD son otro instrumento: nada de la evidencia de Fase 1 (hecha sobre MES/MNQ reales) transfiere
tal cual. Lo que mida la cuenta en CFD es tubería, no edge.

## Qué hace `hermes ejecutar`

Un ciclo por barra de 1 minuto y por celda (estrategia × contrato):

| Paso | Módulo | Qué pasa |
|---|---|---|
| 1 | `agente.Cartera` | foto de la cuenta: balance, equity, posiciones y trades del día de toda la cuenta |
| 2 | `broker.py` | barras cerradas del símbolo en ET, tick, especificación (valor del punto, paso de volumen, operable) |
| 3 | `core/data.py`, `core/regime.py` | RTH, indicadores (VWAP, ATR, OR...), régimen por reglas |
| 4 | `core/strategies.py`, `core/signal.py` | la estrategia sobre la última barra cerrada → tarjeta; volumen = riesgo / (stop × valor del punto) |
| 5 | `guardia.py` | kill switch, piso de cuenta, pérdida diaria, cierre forzado, pausa, operable, Algo Trading, datos, ventana, ops/día, una posición por símbolo, posiciones por cuenta, spread, volumen, modo |
| 6 | `vigilante.py` | datos, mercado, spread, eventos CPI/NFP, slippage real, cuenta, posición, señal, puerta → `continuar / pausar / detener` + pensamiento |
| 7 | `broker.py` | orden a mercado con SL/TP solo si hay señal, la guardia permite y el vigilante dice continuar |
| 8 | `journal.py` | `output/agente/<fecha>/` (`eventos`, `vigilia`, `trades`) y `output/agente/estado.json` para el orbe |

Misma lógica que el motor: decisión al cierre de la barra i, fill en la i+1, una posición por símbolo,
salida por stop, objetivo o `max_bars`, nunca overnight (cierre forzado 15:55 ET).

## Límites de la cuenta (`[agente.limites]`, 100.000 USD de referencia)

| Límite | Valor | Qué hace |
|---|---|---|
| Riesgo por operación | 250 USD (0,25 %) | manda el volumen: 250 / (puntos de stop × USD por punto por lote) |
| Pérdida diaria | 1.000 USD (1 %) | cierra todo y no abre más ese día |
| Pérdida total | 5.000 USD (5 %) → piso 95.000 | cierra todo y se detiene hasta decisión de Esteban |
| Operaciones/día | 4 | en toda la cuenta |
| Posiciones simultáneas | 2 (una por símbolo) | |
| Volumen por orden | ≤ 50 lotes | tope duro además del sizing |
| Spread | ≤ 4 ticks de MES/MNQ (1 pt) | |
| Ventana / cierre | 09:30–15:30 ET / 15:55 ET | |

Cambiarlos es un cambio de reglas: entrada fechada en `state/rules-changed.md`.

## Cartera y modos

`[agente.cartera] estrategias = "auto"` (o `--cartera auto`): por contrato, la celda archivada con
mejor evidencia. `hermes ejecutar --ranking` imprime la tabla completa con el motivo de cada celda.
Selección del 2026-10-26: **MNQ → vwap_pullback** (candidata de tubería, NO PASA); **MES → ninguna**.
Lista explícita: `--cartera "vwap_pullback:MNQ,opening_range:MES"`. Celda única: `--estrategia X --contrato Y`.

| Modo | Envía órdenes | Para qué |
|---|---|---|
| `observar` (default) | nunca | conexión, datos, zona horaria, pensamientos |
| `tuberia` | sí, volumen por riesgo | medir fills, slippage real y latencia sobre una celda que NO pasó la puerta. **No es evidencia de edge** |
| `senal` | solo celdas con veredicto **PASA** archivado | hoy ninguna: equivale a `observar` |

## Comandos

```powershell
.\.venv\Scripts\hermes ejecutar --ranking                               # qué celdas elegiría y por qué
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo observar --ciclos 5  # conexión y datos
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo observar             # sesión completa (Ctrl+C)
.\.venv\Scripts\hermes ejecutar --broker mt5 --modo tuberia              # opera con riesgo fijo
.\.venv\Scripts\hermes orbe                                              # esfera flotante + chat
.\.venv\Scripts\hermes ejecutar --broker simulado --dias 3 --modo observar   # replay sin terminal
```

## El orbe (`hermes orbe`)

Esfera siempre visible (arrastrable; clic = panel; clic derecho = cerrar). Color: gris sin agente
o estado viejo, verde continuar, ámbar pausa, rojo kill/detener/piso. Late con posición abierta y
muestra el P&L del día. El panel tiene estado, pensamientos, posiciones, botones **Iniciar / Detener
/ Pausar / Reanudar / KILL** y un chat. Comandos del chat: `estado`, `posiciones`, `pnl`, `por qué no
opera`, `estrategia`, `puerta`, `límites`, `señales`, `pensamientos`, `pausar`, `reanudar`, `kill`,
`iniciar [observar|tuberia|senal]`, `detener`. El orbe lanza al agente como subproceso
(`output/agente/agente.log`) y se comunica por archivos: `estado.json`, `state/PAUSA`, `state/KILL_SWITCH`.

Preguntas libres: con `[orbe] claude = true` y `ANTHROPIC_API_KEY` en el entorno, van a la API de
Claude con el estado y los últimos pensamientos como contexto. Viene apagado porque gasta créditos
(regla 2); activarlo es decisión de Esteban. Instalar el SDK: `pip install -e ".[orbe]"`.

## Kill switch y pausa

```powershell
New-Item state\KILL_SWITCH -ItemType File   # cierra todo y bloquea
New-Item state\PAUSA -ItemType File         # no abre nuevas; lo abierto sigue con su stop/objetivo
Remove-Item state\PAUSA, state\KILL_SWITCH  # reanudar
```

## Puerta de tubería (propuesta, antes de Fase 2)

≥ 5 sesiones en vivo sin `alerta datos`; ≥ 20 fills en `tuberia` con slippage real medio ≤ 1,0 tick;
0 posiciones overnight; kill switch probado en vivo. Nada de esto dice si hay edge. Eso solo lo dice la
puerta de Fase 1, y hoy ninguna celda la pasa.
