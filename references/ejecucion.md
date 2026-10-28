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
.\.venv\Scripts\hermes orbe                                              # v2.0: interfaz + orbe (igual que el acceso directo)
.\.venv\Scripts\hermes interfaz                                          # v2.0: solo el servidor del orbe (voz, micrófono, Claude Code)
.\.venv\Scripts\hermes ejecutar --broker simulado --dias 3 --modo observar   # replay sin terminal
```

## El orbe y la voz (v2.0)

Desde v2.0 la interfaz es la de Kairós, con Hermes como nombre. Hay tres procesos:

- **`hermes interfaz`** (`hermes/interfaz/servidor.py`): servidor HTTP solo en `127.0.0.1:8791`, con token
  nuevo en cada arranque y cabecera Host obligatoria. Lleva la conversación con Claude Code, la voz, el
  micrófono, los avisos, el menú, los permisos y la hibernación. Si el gestor no corre, lo lanza.
  Log: `output/agente/interfaz.log`.
- **`orbe\HermesOrbe.exe`** (C# 5 / WPF, un solo archivo `orbe/HermesOrbe.cs`, se compila con
  `orbe\compilar.ps1` y el csc de Windows): solo dibuja estados y manda lo que se escribe.
- **El gestor y los bots**, sin cambios.

El acceso directo «Hermes» (`scripts\hermes_app.pyw`) levanta la interfaz si no responde, abre el orbe y
termina. Cerrar el orbe no detiene nada.

**Orbe.** Esfera de 74 px abajo a la derecha. Colores por estado: reposo cian que respira, escuchando
verde agua, pensando violeta, hablando azul, alerta ámbar, gris desconectado y azul apagado hibernando.
Se arrastra sin salirse de la pantalla y recuerda la posición en `state/orbe.cfg`. Un clic o
**Ctrl+Alt+Espacio** abre la barra para escribir. Enter envía, Esc limpia y calla. La respuesta sale en
un panel de vidrio con «Tú: …» y se oculta sola.

**Menú de clic derecho**, en este orden:

1. Escribir a Hermes.
2. Hablar.
3. Silenciar.
4. Responder en voz alta (se guarda).
5. Nueva conversación.
6. Estado de la cuenta.
7. Pausar todo.
8. Reanudar.
9. Informe del día.
10. Verificar bitácora.
11. Cerrar todo (kill), que pide autorización.
12. Hibernar, Despertar o Arrancar.
13. Volver a la esquina.
14. Cerrar el orbe.

**Hibernar** cierra lo abierto con el kill switch, espera hasta 90 s, detiene el gestor y los bots
(`taskkill` solo a pids de Python) y apaga la interfaz. Un clic en el orbe la despierta.

**Permisos.** Claude Code no corre `kill_switch`, `iniciar_agente` ni `detener_agente` sin autorización. El
orbe se pone ámbar con los botones **Permitir** y **Denegar**. También se puede contestar «sí» o «no»
por voz o por escrito. A los 120 s sin respuesta, se deniega.

**Voz.** Una sola voz, «Microsoft Jorge» (es-MX), la voz natural del Narrador de Windows 11, local y sin
internet. Se expone a SAPI con NaturalVoiceSAPIAdapter v0.2.9 y se instala una vez con
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\instalar_voz.ps1`, que pide UAC una vez para
regsvr32. Si Jorge no está, Hermes nunca habla con otra voz de Windows: pasa a Piper es_MX-ald y, si
tampoco está, solo muestra el texto.

Antes de hablar, el texto pasa por `para_voz()`, que dice las siglas como se pronuncian. Los avisos que
Hermes inicia solo pasan por `estilo_jarvis()`, que antepone «Señor, un aviso.» o el saludo de la hora
de Bogotá. El micrófono sigue con Vosk y la palabra «hermes».

**Claude.** Todo va por Claude Code con la sesión del plan Max, sin API key: la conversación, el
briefing, el veto, las lecturas y las auditorías. Las herramientas de Hermes llegan a Claude Code por el
servidor MCP `hermes.interfaz.mcp_hermes`, que lanza la CLI en cada turno.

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

Desde v1.9.1 corre por Claude Code, con la sesión del plan Max, y desde v2.0 sin ninguna llamada a la API
de Anthropic. Si la CLI `claude` no está o no responde, el cerebro queda inactivo y el agente sigue con la
capa determinista.

## Voz (v1.7, histórico; desde v2.0 ver «El orbe y la voz»)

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

## Uso de Claude (v2.0)

No hay créditos de la API en juego: todo va contra la sesión del plan Max por Claude Code. Desde v2.0 no
queda ninguna llamada a la API de Anthropic ni lectura de `ANTHROPIC_API_KEY`. La variable puede seguir en
el entorno, pero ningún código la usa y se quita del entorno de cada subproceso de la CLI.

## Hablar con Hermes (v1.7.2)

Escribe o di lo que quieras en el orbe, en lenguaje natural: "¿cómo vamos?", "¿por qué no has
entrado?", "frena un rato", "sigue", "¿qué pensaste en los últimos diez minutos?", "cierra todo ya",
"arranca en modo observar". Claude entiende la petición, lee el estado real con herramientas y actúa.
Lo que no puede hacer desde la conversación: abrir o cerrar una posición suelta, cambiar límites,
config o código (te dirá que eso va por `state/rules-changed.md` o por tu MT5). El kill switch solo
lo activa si lo pides de forma inequívoca.

Desde v2.0 la conversación va por Claude Code con `--resume`, con las herramientas por MCP y los permisos
por el orbe. Si Claude Code no responde, Hermes lo dice en el panel.

## El orbe mínimo (v1.7.3, histórico; reemplazado en v2.0)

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
Desktop (Cowork, conectores de Gmail, Drive y Calendar, memoria de la app). Desde v2.0 la búsqueda web es
la de Claude Code (WebSearch y WebFetch), sin costo aparte.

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

**Presupuesto.** Histórico de v1.8, cuando cada llamada se cobraba a la cuenta de la API. Desde v2.0 todo
va contra la suscripción Claude Max y el registro de gasto ya no suma. El gasto se registra en `output/agente/cerebro_gasto.json`. Tope de 3 USD por
día operativo (las lecturas paran al 85 %) y 100 USD en total; con esos topes los 100 USD rinden
al menos 6–7 semanas de mercado aunque se llegue al tope cada día. Se ajusta en `[cerebro]` de `config/hermes.toml` (cambio de reglas).

**La clave.** Ya no hace falta: `scripts\configurar_clave_api.cmd` se eliminó en v2.0.
