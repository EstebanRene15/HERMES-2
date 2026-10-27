# Ejecución con MT5 — guía de operación

Desde v1.4 Hermes ejecuta órdenes vía MetaTrader 5; desde v1.5 gestiona la cuenta como cartera
(varias celdas, límites de cuenta, sizing por riesgo) y tiene un orbe de control. En qué cuenta se
usa (demo o real) y cuándo lo decide Esteban (rules-changed 2026-10-26). Hermes imprime y registra
`CUENTA DEMO` o `CUENTA REAL` al conectar; no bloquea ninguna de las dos.

## Estado de la cuenta actual (sonda 2026-10-26, segunda cuenta)

| Dato | Valor |
|---|---|
| Servidor / cuenta | BlackBullMarkets-Demo · 937447 · 10.000 USD · DEMO |
| Hora del servidor | UTC+3 medido; `tz_broker = "auto"` lo recalcula en cada arranque |
| Micro futuros CME | no existen; sustitutos CFD sobre el futuro |
| MES → `US500.f` | 'SPX500 Index (Futures)': 50 USD/pt/lote, vol 0,01..10 paso 0,01 → 0,1 lote = un MES; spread ≈ 1,0 pt fuera de RTH |
| MNQ → `USTEC.f` | 'NAS100 Index (Futures)': 20 USD/pt/lote → 0,1 lote = un MNQ; spread ≈ 3,3 pts fuera de RTH |
| Operabilidad | ambos `trade_mode = 4` (operables) |
| Algo Trading | **apagado** en la sonda: la guardia bloquea órdenes hasta que Esteban lo active (botón de la barra superior de MT5) |

Los CFD son otro instrumento: el spread (1 pt en US500.f) ya supera el costo completo que la Fase 1
modeló para MES (0,5 pt). Lo que mida esta cuenta es tubería, no edge, y sus costos no son los del
backtest. La primera cuenta probada (MetaQuotes-Demo, 100.000 USD) tenía los índices deshabilitados.

Límites para 10.000 USD: riesgo 25 USD/operación (0,25 %), pérdida diaria 100 (1 %), piso de cuenta
9.500 (−5 %), 4 operaciones/día, 2 posiciones, tope de spread por contrato MES 6 ticks / MNQ 16 ticks.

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

## Límites de la cuenta (`[agente.limites]`, 10.000 USD de referencia)

| Límite | Valor | Qué hace |
|---|---|---|
| Riesgo por operación | 25 USD (0,25 %) | manda el volumen: 25 / (puntos de stop × USD por punto por lote) |
| Pérdida diaria | 100 USD (1 %) | cierra todo y no abre más ese día |
| Pérdida total | 500 USD (5 %) → piso 9.500 | cierra todo y se detiene hasta decisión de Esteban |
| Operaciones/día | 4 | en toda la cuenta |
| Posiciones simultáneas | 2 (una por símbolo) | |
| Volumen por orden | ≤ 10 lotes | tope duro además del sizing (máximo del broker) |
| Spread | MES ≤ 6 ticks, MNQ ≤ 16 ticks (`[agente.spread_max_ticks]`) | |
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

## Cerebro: Claude como segunda cabeza (v1.7)

`[cerebro] activo = true`. Antes de cada orden, el agente le muestra a Claude la señal, el estado de la
cuenta y los últimos pensamientos del vigilante y le pide `continuar` o `pausar`. Un `pausar` bloquea esa
entrada (queda en `eventos.jsonl` como `cerebro`). Claude nunca puede forzar una orden, relajar la guardia
ni cambiar límites. Al cierre (≥ 16:00 ET) escribe `output/agente/<fecha>/auditoria.md` y copia sus
propuestas a `state/propuestas/<fecha>.md`, como texto para Esteban. Tope 60 llamadas/día.

Requiere `ANTHROPIC_API_KEY` en el entorno (clave de la API de Anthropic, pago por uso; la cuenta de chat
de Claude no sirve para esto). Sin ella el cerebro queda inactivo y lo avisa en el log una vez:

```powershell
[Environment]::SetEnvironmentVariable('ANTHROPIC_API_KEY', 'sk-ant-...', 'User')
```

## Voz (v1.7)

`[voz] activa = true`. Al abrir el orbe, Hermes saluda y empieza a escuchar el micrófono. Di **«hermes»**
y luego el comando (`estado`, `posiciones`, `por qué no opera`, `pausar`, `reanudar`, `cerrar todo`,
`iniciar tubería`, `detener`…); responde hablando y por escrito. Las preguntas libres van a Claude si
hay clave. Botón **Voz** para apagar/encender la escucha. Anuncia órdenes, cierres, kill y piso aunque
nadie pregunte (`hablar_eventos`). TTS: edge-tts con voz `es-CO-GonzaloNeural` (requiere internet; sin
ella cae a la voz local de Windows, en inglés). STT: Vosk offline, modelo en `datos/modelos/`.

## Auto-mejora (v1.7)

```powershell
.\.venv\Scripts\hermes mejorar                 # un ciclo: auditoría de tubería, reselección, mutaciones, informe
.\.venv\Scripts\hermes mejorar --bucle --hora 17:30   # cada día a las 17:30 ET
```

Informe en `output/mejora/<fecha>/informe.md`, línea resumen en `state/mejoras.md`. Las mutaciones
quedan pre-registradas en `state/edge-log.md` antes de correr y solo se prueban en exploración
(≤ 2022-12-30). Nada pasa a vivo sin la puerta de Fase 1.

## Que corra solo: tareas programadas (v1.7.1)

Los procesos lanzados desde una sesión de Claude Code mueren cuando esa sesión termina. Para que el
agente, el orbe y el ciclo de mejora corran solos y sobrevivan a reinicios, ejecuta **una vez**
`scripts\instalar_tareas.cmd` (doble clic, sin administrador). Crea tres tareas del Programador de
Windows: `HermesAgente` y `HermesOrbe` al iniciar sesión, `HermesMejorar` diaria a las 16:30 hora
local (17:30 ET). Para arrancarlas sin reiniciar: `schtasks /Run /TN HermesAgente` y `/TN HermesOrbe`.
Logs: `output\agente\agente.log`, `output\agente\orbe.log`, `output\mejora\bucle.log`.

## Créditos de la API (cerebro y chat del orbe)

La clave está guardada en `ANTHROPIC_API_KEY` (ámbito usuario). El cerebro y el chat libre del orbe
necesitan **saldo** en console.anthropic.com → Plans & Billing; sin saldo la API responde "credit
balance too low", el cerebro lo registra una vez y el agente sigue con la capa determinista. Cada
llamada gasta créditos: con el tope de 60 llamadas/día y effort bajo, una sesión normal son centavos.

## Hablar con Hermes (v1.7.2)

Escribe o di lo que quieras en el orbe, en lenguaje natural: "¿cómo vamos?", "¿por qué no has
entrado?", "frena un rato", "sigue", "¿qué pensaste en los últimos diez minutos?", "cierra todo ya",
"arranca en modo observar". Claude entiende la petición, lee el estado real con herramientas y actúa.
Lo que no puede hacer desde la conversación: abrir o cerrar una posición suelta, cambiar límites,
config o código (te dirá que eso va por `state/rules-changed.md` o por tu MT5). El kill switch solo
lo activa si lo pides de forma inequívoca.

Requiere `ANTHROPIC_API_KEY` **con créditos** en la cuenta de la API. Si falta saldo o red, la cabecera
del orbe dice `Claude OFF (motivo)` y Hermes responde con la capa determinista (comandos cortos:
`estado`, `posiciones`, `pausar`, `reanudar`, `kill`…).

## El orbe mínimo (v1.7.3)

Sin ventanas. **Clic** en la esfera: aparece una barra de una línea; escribe y Enter (Esc la cierra).
La respuesta sale como una **viñeta** junto al orbe y se desvanece sola (clic para cerrarla). **Clic
derecho**: menú corto (estado, pausar, reanudar, iniciar/detener agente, voz, kill, salir). Arrastra
la esfera donde quieras. Con la voz activa, di «hermes» y la frase: la respuesta llega hablada y en
viñeta. Mientras Claude piensa, el orbe late y la viñeta muestra «…».

## Qué puede hacer Claude desde el orbe (y qué no)

Puede: leer el estado real, pensamientos, señales, trades, ranking, límites, auditorías; pausar,
reanudar, iniciar/detener el agente; kill switch solo con petición inequívoca; **buscar en la web y
leer páginas** (noticias, calendario macro, documentación); leer y listar archivos del repo; anotar
lo que dictes en `state/notas.md`; correr `ranking`, `mejora` (sin backtests) y `reporte`.

No puede: abrir o cerrar posiciones sueltas, cambiar límites, config o código, escribir fuera de las
notas, correr otros comandos. Tampoco tiene lo que es exclusivo del producto claude.ai / Claude
Desktop (Cowork, conectores de Gmail, Drive y Calendar, memoria de la app): la API no lo expone.
Requiere créditos en la cuenta de la API; cada búsqueda web también cuesta.

## Sesiones y cerebro (v1.8)

Hermes opera las tres sesiones de Globex, cada una con su propia celda y su propio cierre (horas ET,
Bogotá una hora menos mientras Nueva York esté en horario de verano):

| Sesión | Entradas | Cierre | Celda |
|---|---|---|---|
| Asia | 18:00–02:30 | 02:55 | opening_range_5m MNQ |
| Londres (incluye preapertura NY 08:00–09:30) | 03:00–09:00 | 09:25 | opening_range_5m MNQ |
| NY | 09:30–15:30 | 15:55 | vwap_pullback MNQ |

Ninguna pasa la puerta: es modo tubería. El día operativo va de 18:00 a 18:00 ET; el journal de la
fecha D contiene Asia de la noche anterior, Londres y NY.

**Claude como cerebro.** Durante la sesión activa Claude lee el mercado cada 20 minutos, abre cada
sesión con un briefing que busca en la web el calendario y las noticias, veta o deja pasar cada
orden y audita el día. Puede suspender entradas y cerrar posiciones de Hermes para reducir riesgo;
no puede abrir, agrandar, mover stops ni cambiar límites. Todo queda en `eventos.jsonl` (tipos
`lectura`, `briefing`, `cerebro`) y en `briefing_<sesion>.md`.

**Presupuesto.** Cada llamada se cobra a la cuenta de la API (console.anthropic.com), no a la
suscripción Claude Max. El gasto se registra en `output/agente/cerebro_gasto.json`. Tope de 3 USD por
día operativo (las lecturas paran al 85 %) y 100 USD en total; con esos topes los 100 USD rinden
al menos 6–7 semanas de mercado aunque se llegue al tope cada día. Se ajusta en `[cerebro]` de `config/hermes.toml` (cambio de reglas).

**La clave.** Doble clic en `scripts\configurar_clave_api.cmd`: pide la clave oculta (empieza por
`sk-ant-api03-`), la guarda en el entorno de usuario y la prueba. El agente y el orbe la toman solos
en menos de un minuto.
