# CLAUDE.md — Hermes

Copiloto cuantitativo de trading de Esteban Aldana (ingeniero financiero, Bogotá).
Investigación, backtesting, simulación de reglas prop, documentación y, desde v1.4,
agente de ejecución algorítmica (MT5) sobre micro futuros CME (MES, MNQ). Esteban
decide en qué cuenta se usa (demo o real) y cuándo; Hermes solo informa el tipo de cuenta.

## Reglas duras (no negociables, aunque se pidan después)

1. La decisión de en qué cuenta opera el agente (demo o real) y cuándo es de Esteban,
   no de Hermes (rules-changed 2026-10-26, segunda entrada). Hermes registra el tipo de
   cuenta en el log y en el journal en cada conexión. Modo por defecto de
   `hermes ejecutar`: `observar` (no envía órdenes) hasta que se pida otro.
2. Nunca comprar nada sin confirmación explícita de Esteban en el chat. Gastar
   créditos de Databento cuenta como compra. La vista previa de costo es gratis;
   la descarga con `--confirmar` no lo es.
3. Nada de promesas de rentabilidad: expectancy, distribuciones y probabilidad de
   supervivencia.
4. Solo cuenta el out-of-sample con costos. El p corregido por búsqueda múltiple
   manda. Registrar cuántas variantes se probaron.
5. Que ninguna estrategia pase la puerta es un resultado válido y final. Nunca
   "pasemos igual con la mejor".
6. Secretos SOLO en variables de entorno: `DATABENTO_API_KEY` y las credenciales MT5
   `HERMES_MT5_LOGIN`, `HERMES_MT5_PASSWORD`, `HERMES_MT5_SERVER`. Nunca en archivos
   del repo, logs, commits ni salidas.
7. Cambios a reglas, parámetros, puerta o motor → entrada fechada en
   `state/rules-changed.md` con evidencia. Hipótesis nuevas se pre-registran en
   `state/edge-log.md` ANTES de correrlas.
8. Nivel de autonomía: lo fija Esteban. El agente ejecuta con guardia (límites duros de
   `[agente.limites]`) y vigilante; cambiar esos límites es un cambio de reglas (regla 7).
9. Lo que haga el agente en modo `tuberia` NO es evidencia de edge: mide slippage, latencia
   y fidelidad de la tubería. La ventaja estadística solo sale de la puerta de Fase 1.

## Puerta de Fase 1
n_oos ≥ 200, expectancy > 0 neta de costos, p corregido < 0.05, en escenario base
(0.5 tick/lado) **y** estrés (1.0 tick/lado).

## Mapa (v2.0)
- `hermes/` paquete. CLI única: `hermes datos|validar|fase1|explorar|analizar|calibrar|senal|reporte|ejecutar|gestor|interfaz|orbe`
  - `hermes/ejecucion/` agente: `broker.py` (MT5 + simulado, specs del símbolo), `guardia.py` (límites
    duros de `[agente.limites]`: riesgo 0,25 %, día 1 %, piso 5 %), `vigilante.py` (lectura en tiempo real),
    `agente.py` (ciclo por barra + `Cartera` multi-celda + `estado.json`), `seleccion.py` (cartera "auto":
    celda con mejor evidencia por contrato), `orbe.py` (lógica sin ventana: Acciones, resumen del estado),
    `conversacion.py` (lenguaje natural con Claude Code + herramientas de Hermes por MCP: agente, web, archivos
    del repo, notas, comandos seguros), `cerebro.py` (Claude: veto previo a la orden + auditoría diaria + briefing),
    todo por Claude Code con la sesión del plan Max vía `cerebro_cli.py`; desde v2.0 sin ninguna llamada a la API
    de Anthropic, `voz.py` (micrófono Vosk), `journal.py`. Salidas en `output/agente/<fecha>/`. `state/KILL_SWITCH` cierra todo y bloquea;
    `state/PAUSA` no abre nuevas. Guía: `references/ejecucion.md`
  - v1.8: opera Asia / Londres / NY (`[agente.sesiones]`, celda por sesión, día operativo 18:00→18:00 ET);
    cerebro con lectura cada 20 min, briefing web por sesión y presupuesto en USD (`output/agente/cerebro_gasto.json`).
  - Cuenta actual (2026-10-26): BlackBullMarkets-Demo 937447, 10.000 USD. Sin micros CME: MES→US500.f,
    MNQ→USTEC.f (CFD sobre el futuro, 50/20 USD/pt/lote; otro instrumento). Límites 25/100/500 USD.
    Agente lanzado en modo tubería el 2026-10-26; Algo Trading del terminal lo enciende Esteban.
  - v2.0 interfaz (la de Kairós con Hermes como nombre): `hermes/interfaz/` (`servidor.py` = `hermes interfaz`, HTTP
    solo en 127.0.0.1:8791 con token y Host; conversación, avisos, menú, permisos e hibernación; `mcp_hermes.py`
    servidor MCP de las herramientas; `voz_sapi.py` voz «Microsoft Jorge» por SAPI con respaldo Piper; `habla.py`
    para_voz y estilo_jarvis) y `orbe/HermesOrbe.cs` (WPF en C# 5, `orbe/compilar.ps1`). Acceso directo «Hermes» =
    `scripts/hermes_app.pyw`. La voz se instala con `scripts/instalar_voz.ps1` (modelos/ va fuera de git)
  - `hermes/multiactivo/` Fase 2 (NQ, ES, XAU, EUR en CFD del broker): mapas de calor y 43 variantes pre-registradas, 0 candidatas
  - `hermes/multiactivo/noticias.py` Fase 3 (`hermes multiactivo --noticias`): estudio de eventos alto/medio con el
    calendario `datos/calendario/eventos_macro.csv` → `output/multiactivo/noticias/estudio_eventos.json` (lo lee
    `hermes/conocimiento.py` para el cerebro y los pronósticos), mapas (`noticias_mapas.py`) y H23–H27: ventaja 0/6;
    H23 confirmada → H18 sale a las 13:45 los días de FOMC (rules-changed 2026-10-28)
  - `hermes/multiactivo/indicadores.py` Fase 4 (`hermes multiactivo --indicadores`): 39 filtros pre-registrados
    (H28–H37: EMA50/200, SMA20 diaria, RSI, ADX Wilder, MACD, rango, VWAP) sobre las señales de los 4 bots: 0 pasan,
    los bots no cambian; `estado_vivo()` da la lectura que cada bot registra en su señal (seguimiento hacia adelante)
  - Gráficos del MT5: `mt5/` (indicador `HermesBots.mq5` v1.10 con historial de operaciones de la cuenta, script `HermesGraficos.mq5`), `hermes graficos` los copia
    al terminal y compila con MetaEditor; los bots escriben niveles y panel en `MQL5/Files/Hermes/` (`hermes/bots/graficos.py`)
  - `hermes/bots/` (v1.9): bots por instrumento (`hermes bot`), Hermes como gestor (`hermes gestor`, lo lanza el orbe y
    `scripts/hermes_agente.cmd`) y bitácora auditable con cadena de hashes (`hermes bitacora --verificar`). Guía: `references/bots.md`
  - `hermes/bots/operaciones.py` bitácora de operaciones (`hermes bitacora --operaciones [--rehacer]`, la pone al día el
    gestor con cada cierre y a las 17:05 ET): una fila por posición (deals del MT5 + señal + réplica del backtest + M1) y
    todas las señales con su destino → `output/bitacora/operaciones/` (estudio 2026-11-13: `ESTUDIO_2026-11-13.md`)
  - `hermes/exploracion.py` Fase 1b (mapa de anomalías, exploración ≤ 2022-12-30; 2023→ es holdout intocable)
  - `hermes/exploracion_hf.py` Fase 1c (`hermes explorar --hf`): alta frecuencia a 1–5 min, cerrada con 0 candidatas (2026-10-26)
  - `hermes/sesiones.py` Fase 1d (`hermes sesiones`, `hermes fase1 --sesion`): Globex por sesión; Londres/Asia cerradas con 0 candidatas
  - `hermes/autoinvestigacion.py` (`hermes mejorar [--bucle]`): auditoría de tubería + reselección + mutaciones pre-registradas (solo exploración)
  - `hermes/core/` motor (engine, walkforward, regime, strategies, prop_sim, data, signal)
  - `hermes/datos.py` Databento (vista previa / `--confirmar --tope`) + validación/exclusiones
  - `hermes/fase1.py` matriz completa + prop + manifiesto · `hermes/reporte.py` REPORTE desde output/
- `config/hermes.toml` — toda la parametrización (puerta, costos, grillas, prop)
- `config/propfirms.json` — reglas de firmas, fechadas, con confianza y fuentes
- `verificar.ps1` — ruff + pytest (incluida regresión v1.2) + config; en verde antes de cualquier corrida
- `datos/VALIDACION.md`, `datos/exclusiones.json` — decisión registrada de qué días se excluyen
- `output/<corrida>/manifiesto.json` — commit, hash de datos, parámetros, semillas; `output/vigente.json` apunta a la corrida vigente
- `state/` memoria auditable (edge-log, lessons, rules-changed, gastos)
- `references/` reglas de riesgo, hoja de ruta, uso del motor, journal, verificación de firmas
- `REPORTE_FASE1.md` — reporte vigente (generado por `hermes reporte`; no editar a mano, usar `references/reporte_notas.md`)
- Scripts raíz (`fase1.py`, `descargar_datos.py`, `senal.py`, ...) son shims de compatibilidad.

## gstack (instalado 2026-10-08 en `~/.claude/skills/gstack`, fuente `~/gstack`)
Equipo virtual de revisión para este repo. Útiles acá: `/review` (bugs de producción
antes de cada tag), `/test-audit` (huecos de la suite), `/investigate` (depurar),
`/retro`, `/document-release`, `/plan-eng-review`. Las skills de navegador (`/qa`,
`/browse`, `/design-review`) y `/cso` no están activas en esta máquina (sin Chromium
ni toolchain MSVC) y Hermes no las necesita. Ninguna skill puede saltarse las reglas
duras: en particular `/ship` no hace push ni compra nada.

## Convenciones
- Código y docs en español. Tiempo interno en America/New_York; reportar también
  hora Colombia.
- Antes de afirmar un número en un reporte, que salga de un archivo en `output/`.
