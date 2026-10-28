# CHANGELOG — Hermes

## v2.0.0 — 2026-10-27

### Interfaz y voz de Kairós, con Hermes como nombre; Claude Code como único cerebro
- Cambio solo de lo visual y la voz, más la eliminación de la API que pidió Esteban. La lógica de trading, el
  gestor, los bots, la guardia y la bitácora no cambian.
- `orbe/HermesOrbe.cs`: orbe WPF en C# 5, un solo archivo compilado con el csc de Windows (`orbe/compilar.ps1`).
  Esfera de 74 px con paletas por estado, barra de vidrio, panel de respuesta y menú de clic derecho. Tiene
  instancia única, atajo Ctrl+Alt+Espacio y posición y voz en `state/orbe.cfg`. Solo dibuja y manda.
- `hermes/interfaz/servidor.py` (`hermes interfaz`): HTTP solo en 127.0.0.1:8791, con token por arranque, Host
  obligatorio y cuerpo de 64 KB como máximo. Lleva la máquina de estados, los avisos de la bitácora, las opciones
  del menú y los permisos. Claude Code no corre kill_switch, iniciar_agente ni detener_agente sin «Permitir» o un
  «sí». La hibernación cierra lo abierto, detiene el gestor y los bots y apaga la interfaz.
- Voz: una sola, «Microsoft Jorge» (es-MX), por SAPI con NaturalVoiceSAPIAdapter v0.2.9 y un PowerShell
  persistente. El respaldo es Piper es_MX-ald y, si tampoco está, solo texto. `scripts/instalar_voz.ps1` es
  idempotente. `habla.py` aporta para_voz y estilo_jarvis. El micrófono Vosk se conserva.
- Desviación deliberada: MCI reproduce con «play» y sondeo de «status mode» en vez de «play wait». Un alias de MCI
  pertenece al hilo que lo abrió, y con «play wait» el silencio no corta.
- Claude Code como único cerebro. La conversación va con `--resume` y las herramientas de Hermes por MCP
  (`hermes/interfaz/mcp_hermes.py`). El briefing usa WebSearch y WebFetch de Claude Code. No queda cliente de la
  API ni lectura de ANTHROPIC_API_KEY. Se borraron `scripts/configurar_clave_api.*`.
- `pyproject.toml`: fuera los extras `orbe` (anthropic) y edge-tts, pygame y pyttsx3.
- Arreglo de integración: iniciar_agente y detener_agente, cuando los pide Claude, miran el gestor vivo, no el
  `estado.json` del agente anterior. Antes podían lanzar un segundo gestor con los bots duplicados, o no detener
  nada.
- Suite 241 → 371 pruebas.

## v1.9.1 — 2026-10-27

### Claude Code como cerebro (plan Max, sin API key) y Hermes como aplicación
- `hermes/ejecucion/cerebro_cli.py`: el cerebro corre la CLI `claude -p --output-format stream-json --verbose
  --append-system-prompt …` como subproceso sin ventana, con el texto por STDIN, `--resume` para el historial,
  timeout que mata el proceso y candado entre hilos y procesos. Sin herramientas ni conectores (`--tools ""`,
  `--strict-mcp-config`) y sin ANTHROPIC_API_KEY en su entorno: usa la sesión de la suscripción.
- Migrado a Claude Code: veto, lecturas, auditorías, reflexión por trade, revisión de bots y la pregunta simple
  del orbe. Misma interfaz (`Cerebro._preguntar` → (texto, tokens_in, tokens_out)).
- Siguen en la API, pendientes de decisión: el briefing (herramienta de búsqueda web de la API) y la
  conversación del orbe (tool use con 16 herramientas locales y 2 de servidor). El SDK `anthropic` se queda.
- `hermes app` y `scripts/hermes_app.pyw` (sin consola, una sola instancia): arranca el gestor si no corre y
  abre el orbe. Accesos directos «Hermes» en el escritorio y el menú Inicio con ícono propio (`assets/`).
- Suite 235 → 241 pruebas.

## v1.9.0 — 2026-10-27

### Fase 2 multiactivo, bots por instrumento y Hermes como gestor
- `hermes/multiactivo/`: datos M15 y H1 del broker (gratis; servidor = NY + 7 h todo el año), mapas de
  calor de movimientos grandes por hora × día y por sesión (solo exploración), y dos rondas de
  hipótesis pre-registradas con piloto y holdout: H16–H20 a 15 min (31 variantes) y H21–H22 diarias
  (12 variantes). **0 de 43 candidatas**: el holdout no se abrió. A 15 min hay ventaja bruta en la
  ruptura de apertura de NY y en la deriva de Asia, pero el spread del CFD se la come.
- `hermes/bots/`: bots (un proceso por instrumento, número mágico propio, mismas señales que el
  backtest, tamaño por riesgo, salida por tiempo, chequeo de spread anómalo), Hermes como gestor
  (límites de cuenta, latidos, reglas de pausa y reducción con evidencia, revisión de Claude cada hora,
  lección por trade, informe diario) y bitácora auditable con cadena de hashes.
- CLI: `hermes multiactivo`, `hermes bots`, `hermes bot --id`, `hermes gestor`, `hermes bitacora`.
- El orbe y `scripts/hermes_agente.cmd` arrancan al gestor; el orbe muestra los bots.
- Suite 223 → 235 pruebas.

## v1.8.0 — 2026-10-27

### Sesiones Asia / Londres / NY en vivo y Claude como cerebro con presupuesto
- El agente opera las tres sesiones de Globex con la celda de mejor evidencia de cada una (Asia y
  Londres: opening_range_5m MNQ; NY: vwap_pullback MNQ; todas NO PASA, modo tubería). Fuera de NY el
  reloj se desplaza en vivo igual que en el backtest de Fase 1d. Cada sesión tiene su ventana de
  entradas y su cierre; nada pasa de una sesión a otra ni queda abierto entre 16:00 y 18:00 ET.
- Día operativo de 18:00 a 18:00 ET para límites, operaciones y journal (`output/agente/<fecha>/`
  ahora agrupa Asia de la víspera + Londres + NY).
- Cerebro: lectura de mercado cada 20 min (sesgo, si deja entrar, qué cerraría), briefing con
  búsqueda web al abrir cada sesión (calendario, noticias, ventanas a evitar), veto y auditoría.
  Corre en un hilo aparte: el ciclo de cada minuto no espera a la API.
- Gasto de la API en USD registrado por llamada (agente y orbe) en `output/agente/cerebro_gasto.json`,
  con tope diario (3 USD) y total (100 USD); visible en `estado.json` y en el orbe.
- La clave de la API se toma en caliente del entorno de usuario de Windows: `scripts\configurar_clave_api.cmd`
  la pide oculta, la guarda, la prueba y Hermes la usa sin reiniciar.
- Límites: riesgo 25 USD, pérdida diaria 100 USD y piso 9.500 USD sin cambios; operaciones 10 por día
  operativo y 4 por sesión. Historia 40.000 barras. Entrada en `state/rules-changed.md`.
- Suite 208 → 223 pruebas.

## v1.7.3 — 2026-10-27

### Orbe mínimo (barra + viñeta) y conversación con todas las capacidades de la API
- Orbe sin ventanas ni pestañas: clic = barra de una línea para escribir; cada respuesta es una viñeta
  flotante con cola junto al orbe que se desvanece sola; clic derecho = menú corto (estado, pausar,
  reanudar, iniciar/detener, voz, kill, salir). Las llamadas a Claude corren en un hilo: la interfaz no
  se congela; el orbe late mientras piensa.
- Conversación: además de las herramientas del agente, Claude dispone de búsqueda web y lectura de
  páginas (herramientas de servidor `web_search_20260209` / `web_fetch_20260209`, con `pause_turn`
  manejado), lectura y listado de archivos del repo (solo lectura, nunca `.venv`/`.git`), notas
  dictadas (`state/notas.md`) y un subconjunto seguro de comandos de Hermes (ranking, mejora sin
  pilotos, reporte). Lo que la API no tiene y por tanto Hermes tampoco: Cowork, conectores de
  Gmail/Drive/Calendar y la memoria del producto claude.ai; se dice en la guía en vez de simularlo.
- Suite 204 → 208 pruebas.

## v1.7.2 — 2026-10-27

### Conversación en lenguaje natural con Claude como cerebro; Algo Trading encendido
- `conversacion.py`: todo lo que Esteban escribe o dice al orbe va a Claude (`claude-opus-5-5`, effort
  bajo, bucle manual de herramientas): Claude lee el estado real (estado, pensamientos, señales, trades,
  ranking, límites, auditorías) y actúa (pausar, reanudar, iniciar/detener el agente, kill switch solo
  con petición inequívoca). No puede abrir/cerrar posiciones sueltas ni cambiar límites, config o código.
  Sin clave/créditos/red cae a la capa determinista y lo dice en la cabecera del orbe.
- Hermes encendió el **Algo Trading** del terminal MT5 (Ctrl+E sobre la ventana, verificado con
  `terminal_info().trade_allowed = True`) a las 12:10 ET por pedido explícito ("ponlo a operar ya"):
  desde ese ciclo la guardia deja pasar órdenes (`operar`, sin motivos de bloqueo).
- La cuenta de la API sigue **sin créditos** (400 "credit balance too low"): la conversación con Claude
  queda lista y se activa sola cuando haya saldo. Suite 199 → 204 pruebas.

## v1.7.1 — 2026-10-27

### Clave de la API, certificados, persistencia de procesos
- Esteban entregó la clave de la API (guardada SOLO en `ANTHROPIC_API_KEY`, ámbito usuario; regla 6).
  La conexión fallaba por una recursión infinita del `truststore` de Windows dentro del SDK;
  `cerebro.cliente_anthropic()` usa el contexto SSL de certifi y funciona. La cuenta de la API
  **no tiene créditos** (400 "credit balance too low"): el cerebro lo detecta, lo avisa una vez y
  sigue con la capa determinista hasta que haya saldo.
- Los procesos lanzados desde la sesión de Claude Code murieron al cerrarse esa sesión (22:53 ET del
  26): el agente no corrió la mañana del 27. `scripts/hermes_*.cmd` + `scripts/instalar_tareas.cmd`
  registran agente, orbe y ciclo de mejora como tareas programadas de Windows (al iniciar sesión;
  mejora diaria 16:30 local = 17:30 ET). Instalarlas es decisión de Esteban (doble clic); Hermes no
  crea persistencia por su cuenta.

## v1.7.0 — 2026-10-26

### Cerebro (Claude), voz, sesiones, auto-mejora (`state/rules-changed.md`, quinta entrada)
- `cerebro.py`: Claude como segunda cabeza con veto previo a cada orden y auditoría diaria con propuestas
  (`state/propuestas/`); `[cerebro]` y `[orbe] claude = true`. Requiere ANTHROPIC_API_KEY.
- `voz.py` + orbe: TTS neural en español (edge-tts) con respaldo local, escucha continua con Vosk (offline)
  y palabra de activación "hermes"; botón Voz; anuncios hablados de órdenes/cierres/kill/piso.
- Fase 1d: `hermes sesiones` (mapa de calor Globex por hora × día y por sesión, PNG + CSV) y
  `hermes fase1 --sesion londres|asia` (reloj desplazado a 09:30). Pilotos pre-registrados: 16 celdas,
  1.200 variantes, 0 candidatas. `validaciones.json` lleva `sesion`; el selector excluye sesiones ≠ ny.
- `hermes mejorar [--bucle]` (`autoinvestigacion.py`): auditoría de tubería, reselección, mutaciones de
  grilla pre-registradas y probadas solo en exploración, informe diario. Primer ciclo: 0 pasan.
- Cartera: auditoría diaria tras el cierre; errores del cerebro nunca tumban el ciclo. Suite 185 → 199.

## v1.6.0 — 2026-10-26

### Cuenta BlackBullMarkets-Demo 10.000 USD: arranque del agente (`state/rules-changed.md`, cuarta entrada)
- Límites escalados a 10k (25 / 100 / 500 USD), símbolos `US500.f` / `USTEC.f` (CFD sobre el futuro,
  operables), `tz_broker = "auto"` (desfase del servidor medido al primer tick), tope de spread por
  contrato (`[agente.spread_max_ticks]`), slippage máximo 4 ticks para CFD (se mide y reporta siempre).
- Cartera robusta para correr sin supervisión: un ciclo roto o una desconexión no tumban el proceso
  (reintento y reconexión al minuto siguiente). El orbe reconoce un agente externo por `estado.json`.
- Primer arranque real: `hermes ejecutar --broker mt5 --modo tuberia` + `hermes orbe` como procesos
  independientes. Algo Trading del terminal: pendiente de Esteban.

## v1.5.1 — 2026-10-26

### Fase 1c — ¿alta frecuencia? (pre-registrada y corrida; 0 candidatas; veredicto final)
- Pedido de Esteban: "el research para hacerlo de alta frecuencia". Pre-registro en
  `state/edge-log.md` ANTES de correr; `hermes explorar --hf` (`hermes/exploracion_hf.py`): 72
  pruebas de continuación/reversión operable a 1–5 min condicionada (tamaño de barra, volumen,
  hora, régimen) sobre el tramo de exploración 2019–2022, netas de costos; bloque descriptivo
  (|retorno| a 1 min, costo futuro vs. spread CFD, tasa de acierto mínima).
- Resultado (`output/exploracion_hf`): ninguna celda ≥ +1 tick neto con |t| ≥ 3,5. La señal más
  fuerte (MNQ 1 min, t 9,9) vale 0,52 ticks contra 3,48 de costo. Vista previa Databento de datos
  de tick (gratis): US$140–680 según schema y tramo; **no se recomienda comprar**.
- Memo: `references/alta_frecuencia.md`. Lecciones 36–38. Suite 179 → 181 pruebas.

## v1.5.0 — 2026-10-26

### Gestión de cuenta de 100k, cartera automática, orbe (`state/rules-changed.md`, tercera entrada)
- `[agente.limites]`: sizing por riesgo fijo (250 USD = 0,25 %), pérdida diaria 1.000 (1 %), piso de
  cuenta −5.000 (5 %) con parada hasta decisión humana, 4 ops/día, 2 posiciones por cuenta, tope 50
  lotes, `state/PAUSA`. `Especificacion` del símbolo leída del broker (valor del punto por lote, paso de
  volumen, operable, stops level); volumen fraccionario; precios de SL/TP al tick del símbolo.
- `seleccion.py` + `hermes ejecutar --cartera auto|--ranking`: ranking de todas las celdas archivadas
  (PASA primero; luego candidatas de tubería con exp > 0 en base y estrés y n ≥ 200; gmm fuera). Hoy:
  MNQ → vwap_pullback (candidata, NO PASA); MES → ninguna.
- `Cartera`: varias celdas en un proceso con guardia compartida (P&L y posiciones de toda la cuenta),
  `output/agente/estado.json` por ciclo, errores de una celda aislados.
- Guardia: bloquea si el símbolo no es operable o el Algo Trading del terminal está apagado; vigilante
  detecta barras "del futuro" (tz_broker mal).
- `hermes orbe`: esfera flotante (tkinter) con panel de estado, pensamientos, posiciones, botones
  (iniciar/detener agente, pausar, reanudar, kill) y chat determinista; Claude opcional (`[orbe] claude`).
- Sonda MT5 2026-10-26: MetaQuotes-Demo 100.000 USD, servidor UTC+2, sin micros CME; US500/USTEC con
  `trade_mode = 0` (no operables) y Algo Trading apagado. Conexión en vivo verificada en modo observar.
- Suite 165 → 179 pruebas. Extras `[mt5]` y `[orbe]`.

## v1.4.1 — 2026-10-26

### Se retira la restricción demo/real (decisión de Esteban, `state/rules-changed.md` segunda entrada)
- La decisión de en qué cuenta opera el agente (demo o real) y cuándo es de Esteban. Se elimina
  `CuentaNoDemo`, el flag `solo_demo` y el criterio de cuenta en la guardia. El adaptador MT5 registra
  `CUENTA DEMO` / `CUENTA REAL` al conectar (log, consola y `inicio_sesion` del journal).
- Config: `[demo]` → `[agente]` (mismos campos menos `solo_demo`). Journal: `output/agente/<fecha>/`.
  Guía: `references/ejecucion.md`. CLAUDE.md reglas 1 y 8 reescritas.
- Sin cambios en guardia (resto), vigilante, motor, puerta ni hipótesis. 165 pruebas.

## v1.4.0 — 2026-10-26

### Agente de ejecución SOLO en cuenta demo (`hermes ejecutar`)
- Decisión de Esteban registrada en `state/rules-changed.md` (2026-10-26): regla dura 1 pasa de
  "nunca ejecutar" a "nunca en cuentas reales; demo permitida y verificada en cada ciclo"; nivel
  de autonomía 1 → 2. Demo hasta que exista ventaja estadística. CLAUDE.md actualizado (reglas 1, 6, 8, 9).
- Paquete `hermes/ejecucion/`:
  - `broker.py`: `BrokerMT5` (MetaTrader5, import perezoso, `CuentaNoDemo` si `trade_mode != DEMO`,
    barras cerradas convertidas a ET, órdenes a mercado con SL/TP, deals del día) y `BrokerSimulado`
    (replay barra a barra con los supuestos del motor: fill en apertura siguiente ± slippage, stop primero).
  - `guardia.py`: límites duros en orden de gravedad (demo, kill switch `state/KILL_SWITCH`, pérdida
    diaria, cierre forzado 15:55 ET, datos atrasados, ventana, tope de operaciones, una posición,
    spread, contratos, modo).
  - `vigilante.py`: la "parte humana": por barra lee datos, régimen/ATR/volumen, spread, eventos
    CPI/NFP, slippage real vs. modelo, cuenta y racha, posición y vencimiento, señal y decisión de
    la guardia, estado de la puerta → `continuar/pausar/detener` con pensamiento escrito.
  - `agente.py`: ciclo por barra, salida por `max_bars`, cierre por guardia, orden solo con
    guardia + vigilante a favor; `journal.py`: `eventos/vigilia/trades.jsonl` en `output/demo/<fecha>/`,
    trades con el esquema del journal más `modo` y `evidencia_de_edge`.
  - `cli.py`: modos `observar` (default), `senal` (solo PASA archivado), `tuberia` (1 contrato, etiquetado).
- `config/hermes.toml`: sección `[demo]` (`solo_demo = true`, límites, símbolos, `tz_broker`, `magic`).
- `pyproject.toml`: extra `[mt5]`. `.gitignore`: `output/demo/`, `state/KILL_SWITCH`.
- Guía: `references/ejecucion-demo.md`. Hoja de ruta: pista D en paralelo a Fase 1.
- Suite 138 → 165 pruebas (`tests/test_ejecucion.py`: guardia, simulado, MT5 falso, vigilante, agente, CLI).
- **Sin cambios** en motor, puerta, costos, walk-forward, hipótesis ni holdout. Ninguna celda pasa;
  `senal` equivale hoy a `observar`.

## v1.3.0 — 2026-10-08

### Ronda 4 de Fase 1 — RR fijo 1:3 (ninguna pasa)
- Pedido de Esteban: estrategias con RR promedio 1:3. Pre-registro (antes de tocar datos) de
  **H13 `compresion_15m`** (inside bar de 15 min → ruptura, stop en el extremo opuesto, objetivo
  3R) y **H14 `vwap_pullback`** (continuación tras regreso al VWAP con extensión previa > 2σ,
  objetivo 3R), ambas sin régimen, 1 combinación, solo con tramo.
- Piloto en exploración (`output/ronda4_piloto`, 100 variantes): **ninguna pasa el criterio**
  (expectancy > 0 y Sharpe/trade ≥ 0.10). Mejor celda: vwap_pullback/MNQ +0.053R, Sharpe/trade
  0.03. Los objetivos de 3R se tocan el 15–26 % de las veces (azar ≈ 25 %). Confirmación 2023→ intacta.
- Lecciones 29–32 (`state/lessons.md`): el RR es forma de pago, no edge; stops pequeños en MES se
  barren; RR realizado < nominal; catálogo intradía agotado con la puerta vigente.

### Herramienta
- `data.py`: `hi_15m_prev`, `lo_15m_prev`, `inside_15m_prev`, `bloque_15m` (bloques de 15 min
  cerrados, causales); `VERSION_INDICADORES` 6.
- `hermes reporte --tramo <carpetas...>`: varias corridas con tramo en el reporte (2c, 2d, …).
- Suite 130 → 138 pruebas (`tests/test_ronda4.py`).

## v1.2.0 — 2026-10-08

### Ronda 3 de Fase 1 — cribado de H8/H12 y piloto de H11 (ninguna pasa)
- Método gstack: `/office-hours` → `/plan-eng-review` con lectura fría independiente
  (`docs/designs/hipotesis-h8-h11-h12.md`), pre-registro en `state/edge-log.md` antes de
  tocar datos, `/review` + `/test-audit` en línea, `/retro`.
- **H8** (continuación tras CPI/NFP 08:30; candidata obligatoria): cribada por diseño.
  Calendario BLS 2010→2026 en `references/eventos_cpi_nfp_2010_2026.json` (89 eventos en
  confirmación, 390 desde 2010; ≈ 11 por IS < `min_trades_is`). Recomendación: no comprar
  ES/NQ (vista previa US$41.07) por esta hipótesis.
- **H12** (reversión tras clímax de volumen 15 min): cribada por diseño (signo ambiguo).
- **H11** `momentum_cierre` (Baltussen, Da, Lammers y Martens 2021; Cheng y Madhavan 2009):
  implementada, pre-registrada en dos etapas y **cribada en el piloto** sobre 2019–2022
  (`output/ronda3_piloto`: MES −0.003R n 315, MNQ +0.005R n 329, Sharpe/trade ≤ 0.01,
  50 variantes). La confirmación 2023→ sigue intocable.

### Motor y herramienta
- `hermes fase1 --desde D --hasta H`: recorte por sesiones con IS de calentamiento para
  que el primer OOS empiece exactamente en D; manifiesto con `tramo`.
- `requiere_tramo = true` en la config: una estrategia de ronda 3 no corre sin tramo
  (excluida del default con aviso; por nombre, error). Protege el holdout.
- Indicador `atr_dia_prev` en puntos (`VERSION_INDICADORES` 5).
- `hermes reporte --ronda3 <carpeta>`: tercera corrida en el reporte (sección 2c).
- Corrección: una estrategia sin señales en toda la serie rompía el walk-forward (índice
  vacío sin zona horaria). Sin efecto en resultados previos.
- Suite 117 → 130 pruebas (`tests/test_ronda3.py`); ruff limpio; cobertura 91 %.
- Documentado: árbol con CRLF e índice LF (lección 25), generador sintético y cambio de
  horario (lección 26, deuda), `gstack-review-log` rechaza el JSON en esta máquina.

## v1.1.0 — 2026-10-08

### Fase 1b — mapa de anomalías con holdout
- `hermes explorar`: 7 ítems pre-registrados (autocorrelación por horizonte, hora × día
  de semana, retorno condicionado por deciles, gap overnight, primera→última media
  hora, lead-lag MES↔MNQ, extremos de 2σ) sobre el tramo de exploración 2019-05 →
  2022-12; el tramo 2023→ queda intocable. Cada efecto con t por clúster de día e
  IC bootstrap por bloques. **199 pruebas, 0 candidatas** (nada supera el costo de
  un round-turn).
- Cribado por diseño de H7 (multi-día: incompatible con reglas prop), H8 (eventos:
  n insuficiente sin ES/NQ) y H9 (CNN de velas: sin evidencia con costos).

### Gráficos
- `hermes analizar`: PNG desde output/ (lead-lag, autocorrelación, mapa hora×día,
  deciles con IC, expectancy por celda base vs estrés, equity OOS por contrato).
  Paleta validada; ningún número nace en el gráfico.

### Motor v1.4 — correcciones de la auditoría independiente (fills adversos por trade; efecto agregado mixto)
- Stop y objetivo redondeados a la grilla de ticks en dirección adversa; objetivo con
  trade-through; `max_bars` exacto; señal en última barra del día descartada.
- RTH = 09:30–15:59 (390 barras). Indicadores sobre la serie completa y exclusión de
  días después (niveles previos sin contaminación de roll).
- Prop: límite diario corta el día en −DLL; días mínimos = días operados; calendario
  OOS con pliegues inactivos; caché GMM verificada por índice.
- `compat_v12=True` reproduce v1.2 (la regresión exacta sigue en verde). Efecto por celda
  mixto (7/20 mejoran en base, el resto empeora); ningún veredicto cambia.
- Guardia del holdout: `hermes explorar --hasta` posterior a 2022-12-30 se rechaza salvo
  `--forzar-holdout` (queda en el manifiesto). `--confirmar` exige `--tope`.
  `Validacion.aprobada` exige corrida archivada con veredicto PASA.
- Suite: 83 → 110 pruebas tras la auditoría de pruebas (gstack `/test-audit`): puerta,
  Šidák, fuga IS→OOS, `[ejecucion]` en el walk-forward, sizing, caché por hash, lock
  EOD, señal con corrida PASA, descarga con tope, validación con defectos, roll
  nocturno, CLI.
- Reglas prop: campos `overnight_permitido` / `cierre_obligatorio_et` verificados en
  los help centers (las tres firmas prohíben overnight).

### Reporte y auditoría
- `REPORTE_FASE1.md` incluye la sección 4b (Fase 1b).
- Auditoría independiente del motor (agente): hallazgos en `state/rules-changed.md`
  (motor v1.4) y lecciones 15–17 en `state/lessons.md`.

## v1.0.0 — 2026-10-08

Primera versión de producción: herramienta de investigación y apoyo a decisiones,
reproducible, probada y documentada. **No ejecuta órdenes** (nivel de autonomía 1).

### Datos reales
- Descarga Databento (GLBX.MDP3, ohlcv-1m, serie continua `.v.0`) de MES y MNQ
  2019-05 → 2026-10 (US$19.12, dentro del tope autorizado). ES/NQ no descargados
  (US$60.18 total superaba el tope).
- `hermes validar`: huecos, duplicados, zona horaria, barras RTH por día, rolls,
  precios fuera de tick, días *degraded*. Escribe `datos/VALIDACION.md` y
  `datos/exclusiones.json` (cierres tempranos, día tras roll, degradados).

### Investigación
- Matriz Fase 1 completa en micro: 6 estrategias (3 originales + 3 de reemplazo
  pre-registradas) × 2 contratos × clasificadores × base/estrés + supervivencia prop.
- **Veredicto: ninguna celda pasa la puerta.** 20 celdas, 5.488 variantes.
- Reporte con doble columna de multiplicidad (`p_corr` del motor, que manda, y
  `p_global_V20` de referencia).

### Motor v1.3 (resultados idénticos a v1.2, verificado por regresión)
- Señales vectorizadas; recorrido en puntos compartido entre escenarios de costo;
  GMM por pliegue compartido entre estrategias con caché Parquet; simulador prop
  sobre arrays. Matriz completa: 192 s (antes ~17 min en sintético).
- Nuevos indicadores causales: `atr_dia_prev_pct`, `atr_5m`, `cierre_5m`.
- Estrategias nuevas: `momentum_intradia`, `opening_range_5m`, `vwap_target`.

### Producción
- Paquete `hermes` con CLI única: `hermes datos|validar|fase1|calibrar|senal|reporte`.
- Configuración única `config/hermes.toml` (puerta, costos, walk-forward, grillas, prop).
- Manifiesto por corrida (`manifiesto.json`: commit, hash de datos, parámetros,
  semillas, versiones) y puntero `output/vigente.json`.
- `hermes senal` lee la validación de la corrida vigente y emite **NO EJECUTABLE**
  (tamaño 0) si la celda no pasó la puerta.
- Logging estructurado con hora ET y Colombia; secretos enmascarados.
- 72 pruebas (motor, regresión v1.2, walk-forward, estrategias, lookahead, prop con
  reglas de las 3 firmas, datos/validación/caché, manifiesto, pipeline end-to-end,
  reporte, señal NO EJECUTABLE, CLI);
  `ruff` limpio; `verificar.ps1`.
- Reglas prop verificadas contra help centers oficiales (ver `state/rules-changed.md`).

### Scripts de compatibilidad
`fase1.py`, `descargar_datos.py`, `senal.py`, `calibracion.py`, `control_positivo.py`,
`potencia.py` y `run_research.py` siguen funcionando y delegan en el paquete.

## v1.2 (motor) — 2026-10-07
MAE/MFE por trade, salida por `max_bars` correcta, aprobación antes de incumplir,
bootstrap con días sin operar. Ver `state/rules-changed.md`.

## v1.1 (motor) — 2026-10-07
Sin overnight, stop con gap, p de una cola, régimen causal, contrato inferido del archivo.
