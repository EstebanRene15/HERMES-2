# Bitácora de cambios a las reglas

Toda modificación a parámetros, sizing, ventanas horarias o reglas de riesgo va
acá, fechada y con la evidencia que la motivó.

Si un cambio no tiene evidencia detrás, no es un cambio: es una racionalización.

Formato:
## [fecha] — qué cambió
- **Antes:**
- **Después:**
- **Evidencia:**
- **Aprobado por:** Esteban

---

## 2026-09-07 — Creación del sistema
- **Antes:** n/a
- **Después:** Hermes v1. Mercado: micro futuros CME (MES principal, MNQ
  secundario). Ventana de ejecución: 8:30–11:00 COL. Presupuesto: <US$200.
  Autonomía nivel 1.
- **Evidencia:** presupuesto disponible, calidad de datos del CME frente a CFD,
  durabilidad de operadores de futuros, liquidez de la apertura RTH.
- **Aprobado por:** Esteban

## 2026-10-07 — Motor v1.1: correcciones antes de investigar con datos reales
- **Antes:** (1) `fin_dia` salía en la apertura del día siguiente; (2) stops con gap
  se llenaban al precio del stop; (3) con expectancy negativa el "p de una cola"
  era el de dos colas; (4) régimen por reglas recalculado por ventana (primeras
  ~200 barras de cada OOS sin percentil → "rango"); (5) sin `--contrato`, MNQ se
  valoraba con point value de MES ($5 en vez de $2).
- **Después:** cierre al último close del día; fill a la apertura si abre más allá
  del stop; p = 1 − p₂/2 si media < 0; régimen causal sobre serie completa;
  contrato inferido del nombre del archivo. Pruebas en `tests/test_engine.py`.
- **Evidencia:** revisión de código + pruebas unitarias (5/5 pasan). Todos los
  cambios son conservadores (empeoran o dejan igual el resultado, nunca lo inflan),
  salvo (4), que es neutral. No cambian hipótesis, grillas ni la puerta.
- **Aprobado por:** pendiente de Esteban (cambio de motor, no de reglas de riesgo)

## 2026-10-07 — Motor v1.2: excursión no realizada y salida por max_bars
- **Antes:** el P&L diario para el simulador prop solo veía P&L cerrado, sin el
  pico ni el valle no realizados dentro de cada trade, así que subestimaba el
  riesgo del trailing intradía (Apex). La salida por `max_bars` podía caer en la
  primera barra del día siguiente.
- **Después:** el backtest registra `mfe_usd` y `mae_usd` por trade (aproximación
  OHLC conservadora) y `daily_from_trades` los usa para el pico y el valle
  intradía. `max_bars` sale al cierre de la última barra revisada. El generador
  sintético gana `reversion` y `drift_mult` para calibración (el default no cambia).
  Simulador prop: una evaluación aprobada ANTES de incumplir cuenta como aprobada
  (antes, aprobar el día 20 y caer el día 50 contaba como fracaso, y eso
  subestimaba la probabilidad de aprobar). Se agrega `muere_antes_%`.
  El P&L diario para el simulador incluye los días hábiles OOS sin operaciones
  (P&L 0). Antes, una estrategia que opera 1 de cada 5 días "vivía" 5 veces más
  rápido en el bootstrap. Ahora se simula solo con ≥ 100 trades OOS.
- **Evidencia:** pruebas `test_mae_mfe_y_diario`, `test_sin_lookahead_en_senales`,
  `test_prop_aprobar_antes_de_morir_cuenta` y
  `test_apex_trailing_intradia_mata_con_ganancia_devuelta` (9/9 pasan).
- **Aprobado por:** pendiente de Esteban (cambio de motor)

## 2026-10-08 — Decisión previa a resultados: la propuesta de multiplicidad NO se aplica
- **Antes/Después:** sin cambio. La puerta sigue usando el p corregido del motor
  (Šidák, V = combinaciones × pliegues por celda).
- **Evidencia:** instrucción explícita de Esteban (2026-10-08) antes de correr
  datos reales. El reporte muestra además `p_global_V{celdas}` (Bonferroni × celdas
  de selección) solo como referencia; el veredicto lo da `p_corr`.
- **Aprobado por:** Esteban

## 2026-10-08 — Gasto autorizado y ejecutado: datos Databento
- **Qué:** descarga ohlcv-1m, serie continua `.v.0`, MES y MNQ, 2010-06-07 → 2026-10-08
  (Databento recorta a 2019-05-05, inicio de los micros). Costo US$19.12.
- **Evidencia:** vista previa completa (MES+MNQ+ES+NQ) daba US$60.18 > tope de US$25.
  Esteban autorizó en el chat "solo MES + MNQ ($19.11)". ES/NQ (historia larga) NO
  se descargaron. Registro en `state/gastos.md`.
- **Aprobado por:** Esteban

## 2026-10-08 — Exclusión de días en los datos reales (datos/VALIDACION.md)
- **Antes:** sin regla.
- **Después:** se excluyen (1) días RTH con < 300 barras (cierres tempranos de
  feriado, 65 por archivo), (2) el primer día RTH tras cada roll de la serie
  continua (30 por archivo), (3) días marcados *degraded* por Databento (11).
  Total: MES 102 días, MNQ 103 días de 1.917 (≈5%). Los huecos intradía NO se
  excluyen (minutos sin operaciones o halts reales de marzo 2020).
- **Evidencia:** `hermes validar` → `datos/VALIDACION.md`, `datos/exclusiones.json`.
  Las exclusiones quedan en el manifiesto de cada corrida.
- **Aprobado por:** Hermes (decisión de calidad de datos, registrada); Esteban puede revertirla.

## 2026-10-08 — Motor v1.3: rendimiento y reproducibilidad, sin cambiar hipótesis ni puerta
- **Antes:** señales por bucle en Python, backtest repetido por escenario de costo,
  GMM reajustado por cada estrategia y escenario (6× por pliegue). Matriz de 5 años
  sintéticos: ~17 min.
- **Después:** (a) señales vectorizadas con numpy, **idénticas** a v1.2 (prueba de
  regresión `tests/test_regresion_v12.py` contra copia literal del motor v1.2);
  (b) el recorrido de precios se simula una vez en puntos y los costos se aplican
  después (base y estrés comparten recorrido); (c) con clasificador por reglas o
  sin régimen, las señales se calculan una vez sobre la serie completa y se
  recortan por pliegue (diferencia respecto a v1.2: las primeras ≤5 barras del
  primer día de cada ventana ahora ven las barras del día previo, como en el resto
  de días; efecto de borde, ≤1 trade por pliegue, verificado en
  `test_modo_global_equivale_a_recortar_por_pliegue`); (d) GMM ajustado una vez
  por pliegue y compartido entre estrategias y escenarios, con caché Parquet;
  (e) simulador prop sobre arrays (idéntico, probado); (f) manifiesto por corrida
  (commit, hash de datos, parámetros, semillas, versiones); (g) configuración
  única `config/hermes.toml`; (h) paquete `hermes` con CLI.
  Matriz micro completa (20 celdas × 2 escenarios + prop): **192 s**.
- **Evidencia:** 72 pruebas en verde (`verificar.ps1`), incluida la regresión exacta
  v1.2→v1.3 en señales, trades, MAE/MFE y simulador prop.
- **Aprobado por:** pendiente de Esteban (cambio de motor; no cambia reglas ni puerta)

## 2026-10-08 — Estrategias de reemplazo H4–H6 y sus parámetros fijos
- **Después:** `momentum_intradia` (sin grilla; stop = 1 rango de apertura),
  `opening_range_5m` (grilla 4; buffer 0.1·ATR_5m, max_bars 120),
  `vwap_target` (grilla 4; día de rango = ATR diario previo ≤ p40; |VWAP−entrada| ≥ 0.5·stop).
  Las estrategias sin régimen se evalúan una vez por contrato (no por clasificador).
- **Evidencia:** pre-registro en `state/edge-log.md` (2026-10-08) con criterio de
  rechazo idéntico al de H1–H3. Los parámetros fijos son parte de la hipótesis.
- **Aprobado por:** Esteban (PASO 5 del encargo)

## 2026-10-08 — Reglas prop verificadas contra help centers oficiales (config/propfirms.json)
- **Antes → Después (cambios con efecto en el simulador):**
  - Topstep 50K: consistencia **50% → 55%** del objetivo (nuevo objetivo = mejor día / 0.55).
    Fuente: help.topstep.com/en/articles/8284208. MLL $2.000 EOD con breach en vivo
    incluyendo no realizado y lock en balance inicial: confirmado (8284204). DLL $1.000
    opcional, pausa, no violación: confirmado (10490293, actualizado 2026-06-30).
  - Apex 50K intradía: max loss **$2.500 → $2.000** (el $2.500 era legacy);
    días mínimos en evaluación **7 → 0**; consistencia en evaluación: ninguna
    (confirmado "Not Applied"); lock del umbral en evaluación **$50.100 → $53.000**
    (Rithmic/WealthCharts; en Tradovate no se detiene; en la PA sí es $50.100).
    Consistencia de retiro en PA: 50% (legacy 30%). Fuente:
    apextraderfunding.com/help-center (páginas directas devolvieron 403; se usó el
    contenido indexado del dominio oficial → confianza "alta" en reglas, "media" en lock).
  - MFFU Rapid EOD 50K: sin cambios en reglas ($3.000 / $2.000 EOD / 30% solo en
    evaluación / 4 días / sin DLL / sin activación): confirmado en
    help.myfundedfutures.com/en/articles/16158363 (2026-08-24). Lock del piso en
    +$100 (sim-funded): **$50.000 → $50.100**. Precio $157 único (terciaria, no verificado).
- **Overnight (añadido el mismo día, tras el cribado de H7):** las tres firmas
  prohíben mantener posiciones de una sesión a la siguiente (Topstep 15:10 CT,
  Apex 16:59 ET, MFFU 16:10 ET; MFFU además exige estar plano ±2 min alrededor de
  cada dato económico). Campos `overnight_permitido` y `cierre_obligatorio_et` en
  el JSON. Consecuencia: toda hipótesis multi-día queda fuera del alcance del proyecto.
- **Precios:** NO verificados en ninguna firma (cambian con promociones).
- **Evidencia:** fuentes listadas campo `fuentes` de cada firma; `PropRules.verificada`
  = todas las reglas (no costos) con confianza alta. Pruebas en `tests/test_prop_rules.py`.
- **Aprobado por:** Hermes (verificación documental); decisiones con dinero siguen
  requiriendo a Esteban y una re-verificación el día de la compra.

## 2026-10-08 — Motor v1.4: correcciones de la auditoría independiente (fills adversos por trade; efecto agregado mixto)
- **Origen:** auditoría por agente independiente sobre `hermes/` (lectura + scripts
  sobre los 14.141 trades OOS de MES). Sin lookahead en motor, indicadores,
  régimen ni walk-forward. Hallazgos que INFLABAN, ya corregidos:
  1. **Stop/objetivo fuera de la grilla de ticks** (`c ± k·ATR`) se llenaban al
     precio exacto; el mercado solo opera en múltiplos de 0.25. Ahora se redondean
     en dirección adversa (stop más lejos, objetivo más cerca). Magnitud medida:
     ≈ +0.45 tick/trade (+0.03 a +0.05 R) de regalo en las estrategias con stop ATR.
  2. **Objetivo "tocado = llenado"**: en el 23 % de las salidas por objetivo el
     extremo de la barra era exactamente el tick del objetivo. Ahora el objetivo
     exige trade-through (h > objetivo). `[ejecucion]` en `hermes.toml`.
  3. **Niveles del día previo contaminados** tras excluir un día: D+1 heredaba
     `prev_high/low/close` de D−1 (otro contrato tras roll: gap mediano 59.5 pts
     vs 14.75). Ahora los indicadores se calculan sobre la serie completa y las
     exclusiones se aplican después. Afectaba a liquidity_sweep y al ítem 4 de la
     exploración.
  4. **Límite diario (Topstep):** al tocar −DLL el día queda en −DLL (la firma
     aplana), antes se conservaba la recuperación posterior.
  5. **Días mínimos** cuentan días operados, no días de calendario.
  6. **Calendario OOS** incluye los pliegues sin parámetros válidos (días sin
     operar) para que el bootstrap prop no sobreestime la densidad de operación.
  7. **Caché GMM** se descarta si su índice no coincide con el pliegue.
  8. `max_bars` cuenta barras mantenidas (antes max_bars + 1); una señal en la
     última barra del día se descarta (no entra en la apertura siguiente).
- **RTH = 09:30–15:59 (390 barras).** La barra 16:00 es posterior al cierre del
  contado; `validar` ya usaba 15:59. Decisión explícita.
- **Exploración:** `atr_pct` pasa a rank expansivo (causal); los deciles ex post
  del ítem 3 se marcan `operable=False`.
- **Lo que no se cambió (y por qué):** Šidák con V = combos × pliegues es muy
  conservador (deflacta); se mantiene porque es la regla vigente y la propuesta
  alternativa sigue NO aplicada. Multiplicidad entre celdas: solo referencial.
- **Evidencia:** `tests/test_motor_v14.py` (8 pruebas) + regresión v1.2 intacta
  vía `compat_v12=True`. La matriz H1–H6 y la exploración se recorrieron con v1.4;
  ninguna celda cambia de veredicto (20/20 siguen NO PASA).
- **Efecto medido (corrección tras la revisión gstack):** las reglas de fill son
  adversas por construcción, pero el paquete incluye cambios no monótonos (RTH
  15:59, niveles previos sobre la serie completa, calendario OOS, `max_bars`). El
  efecto agregado por celda es **mixto**: comparando `veredictos.csv` de v1.0.0 con
  el actual, 7 de 20 celdas mejoran en base y 5 en estrés (p. ej.
  liquidity_sweep/MNQ/reglas −0.054 → −0.029R; momentum/MES −0.048 → −0.039R) y las
  demás empeoran (p. ej. liquidity_sweep/MNQ/gmm +0.064 → 0.000R). La afirmación
  previa "ninguno los mejora" era falsa y se retira.
- **Aprobado por:** Hermes bajo delegación de Esteban (2026-10-08). Cambios de
  motor; no cambian hipótesis, grillas ni puerta.

## 2026-10-08 — Partición fija exploración / confirmación (Fase 1b)
- **Antes:** toda la muestra micro disponible para cualquier análisis.
- **Después:** exploración = 2019-05-06 → 2022-12-30; confirmación = 2023-01-03 →
  2026-10-07, **intocable** salvo para hipótesis pre-registradas que salgan de la
  exploración (o de la literatura) y se evalúen con la puerta de Fase 1. La
  matriz H1–H6 ya corrida sobre toda la muestra no se repite ni se "afina".
- **Evidencia:** pre-registro en `state/edge-log.md` (2026-10-08). Evita que la
  búsqueda de "puntos fuertes" se convierta en búsqueda múltiple no registrada.
- **Aprobado por:** Hermes bajo delegación de Esteban (2026-10-08: "elige lo más
  conveniente"); regla de proceso, no de riesgo.

## 2026-10-07 — PROPUESTA (NO APLICADA): conteo de multiplicidad en la puerta
- **Hoy:** p corregido = Šidák con V = combinaciones × pliegues (≈180–370 con 5
  años). Es lo que manda, y se mantiene para todos los veredictos de Fase 1.
- **Propuesta:** V = número de procedimientos de selección evaluados (12 celdas:
  estrategia × contrato × clasificador), Bonferroni. El walk-forward ya protege
  el OOS del sesgo de selección in-sample; contar cada pliegue como una prueba
  independiente castiga dos veces la misma búsqueda.
- **Evidencia:** C2 (227 corridas nulas sin costos, el peor caso): con V=12, FPR
  0.4% (IC95% 0–2.0%), muy por debajo del 5%; por dataset completo 1/80.
  C4/C5: la potencia sube de forma importante (edge +0.2R con n=700: de 52% a 83%).
- **Riesgo:** el nulo sintético no tiene colas gordas ni clustering de volatilidad
  reales; la FPR en datos reales podría ser algo mayor. Mitigación: la puerta
  sigue exigiendo pasar también en estrés y, después, forward test (Fase 3).
- **Condición:** solo se adopta, si se adopta, ANTES de correr datos reales y
  con aprobación explícita. Adoptarla después de un "casi pasa" está prohibido.
- **Aprobado por:** pendiente — decisión de Esteban

## 2026-10-08 — Ronda 3: estrategia `momentum_cierre` (H11), tramo `--desde/--hasta` y columna `atr_dia_prev`
- **Antes:** seis estrategias (H1–H6); `hermes fase1` siempre corría sobre toda la muestra;
  los indicadores tenían el percentil del ATR diario previo pero no su valor en puntos.
- **Después:** (1) `momentum_cierre` (familia `ronda3`, sin régimen, grilla de 1
  combinación: `umbral_atr = 0.5`, `stop_atr = 0.5`; señal 15:30, entrada 15:31, salida
  `fin_dia`). (2) `hermes fase1 --desde D --hasta H`: recorta las sesiones a
  `[D − dias_is, H]` después de `preparar`, de modo que el primer OOS del walk-forward
  empiece exactamente en D; el manifiesto registra `tramo` (`desde`, `hasta`,
  `oos_desde_efectivo`). (3) `atr_dia_prev` en puntos (media móvil 14 sesiones del rango
  RTH diario, del día previo); `VERSION_INDICADORES` 4 → 5 (invalida cachés; H1–H6 no
  cambian). (4) `hermes reporte --confirmacion` para una tercera corrida.
  Puerta, costos, walk-forward y multiplicidad: **sin cambios**.
- **Evidencia:** pre-registro de H11 (dos etapas: piloto en exploración, confirmación solo
  si el piloto pasa) y cribado por diseño de H8/H12 en `state/edge-log.md` (2026-10-08);
  diseño y revisión de ingeniería en `docs/designs/hipotesis-h8-h11-h12.md`.
- **Aprobado por:** Hermes bajo el encargo de Esteban (2026-10-08, sesión autónoma);
  los parámetros fijos son parte de la hipótesis. Esteban puede vetar H11 antes de la
  corrida de confirmación (frontera con H4 declarada en el pre-registro).


## 2026-10-26 — Ejecución automática SOLO en cuenta demo (MT5): regla dura 1 y nivel de autonomía
- **Antes:** regla dura 1: "Nunca ejecutar órdenes ni conectarse a ninguna plataforma de
  ejecución o broker". Nivel de autonomía 1. `hermes senal` emitía tarjetas; Esteban operaba.
- **Después:** regla dura 1 queda: "Nunca ejecutar órdenes en cuentas reales ni conectarse a
  un broker con dinero real. Ejecución automática permitida SOLO en cuentas demo, verificadas
  como demo por el adaptador en cada ciclo (`trade_mode == DEMO`); si la cuenta no es demo,
  Hermes se desconecta y no opera". Nivel de autonomía 2: ejecución automática en demo con
  guardia (límites duros) y vigilante (lectura en tiempo real). Nivel 4 (real) sigue bloqueado
  y solo se desbloquea con (a) una celda que pase la puerta de Fase 1 en base y estrés, (b) Fase 2
  y 3 cumplidas sobre la demo, y (c) una entrada fechada acá firmada por Esteban.
- **Qué se construye (v1.4):** paquete `hermes/ejecucion/` (`broker.py` con adaptador MT5 y
  broker simulado; `guardia.py`; `vigilante.py`; `agente.py`; `journal.py`) y comando
  `hermes ejecutar`. Tres modos: `observar` (default: nunca envía órdenes), `senal` (envía solo
  si la celda tiene veredicto PASA archivado; hoy ninguna) y `tuberia` (1 contrato en demo para
  probar la fontanería, etiquetado; NO informa sobre edge). Credenciales MT5 solo en variables
  de entorno `HERMES_MT5_LOGIN/PASSWORD/SERVER` (misma política que `DATABENTO_API_KEY`).
- **Qué NO cambia:** puerta de Fase 1, costos, walk-forward, multiplicidad, holdout 2023→,
  regla 2 (no comprar sin confirmación), regla 3 (sin promesas), reglas 4–7. Los resultados de
  la demo en modo `tuberia` no cuentan como evidencia de edge: miden slippage real, latencia y
  fidelidad de la tubería, que es lo que Fase 2 necesita.
- **Puerta de tubería (propuesta, medible):** ≥ 5 sesiones en vivo sin `alerta datos`, ≥ 20 fills
  en `tuberia` con slippage real medio ≤ 1.0 tick, 0 posiciones overnight, kill switch probado en
  vivo. Cumplirla no dice nada del edge; dice que la demo sirve como Fase 2 cuando algo pase Fase 1.
- **Evidencia:** no es una decisión de evidencia sino de diseño: Esteban quiere a Hermes como
  agente algorítmico con una capa que "piense y vigile" en tiempo real, y acepta que no hay
  ventaja estadística demostrada; por eso demo-only hasta que la haya.
- **Aprobado por:** Esteban Aldana, en chat, 2026-10-26: "te autorizo para que cambies las
  reglas y construyas la primera versión de hermes funcional, por el momento solo usaremos
  cuentas demo hasta encontrar ventaja estadística".

## 2026-10-26 (segunda entrada) — Se retira la restricción demo/real: la decisión de cuenta es de Esteban
- **Antes:** entrada anterior del mismo día: regla dura 1 "nunca en cuentas reales; demo verificada en
  cada ciclo (`CuentaNoDemo`)", autonomía nivel 2, nivel 4 bloqueado, `solo_demo = true` en la config.
- **Después:** no hay regla sobre demo o real. Regla dura 1 queda: "la decisión de en qué cuenta opera
  el agente y cuándo es de Esteban; Hermes registra el tipo de cuenta (DEMO/REAL) en el log y en el
  journal en cada conexión". Regla 8: el nivel de autonomía lo fija Esteban. Se elimina `CuentaNoDemo`,
  el flag `solo_demo` y el criterio de cuenta en la guardia; la sección `[demo]` pasa a `[agente]` y el
  journal a `output/agente/`. Modo por defecto sigue siendo `observar` (no envía órdenes) como default
  de uso, no como regla.
- **Qué NO cambia:** guardia (kill switch, pérdida diaria, cierre forzado, ventana, tope de operaciones,
  una posición, spread, contratos, modo `senal` solo con PASA), vigilante, puerta de Fase 1, costos,
  holdout, reglas 2–7 y la regla 9 (tubería no es evidencia de edge).
- **Evidencia:** decisión de diseño del dueño del sistema, no de evidencia.
- **Aprobado por:** Esteban Aldana, en chat, 2026-10-26: "Te autorizo a eliminar las reglas de operar
  en real o no o en demo, quita esas reglas absurdas, cuando esté listo yo mismo tomaré la decisión de
  usarlo o no".

## 2026-10-26 (tercera entrada) — Límites para la cuenta de 100.000 USD, cartera automática, símbolos CFD y orbe
- **Antes:** `[demo.limites]` pensado para un contrato: 1 contrato fijo, 3 operaciones/día, −150 USD/día,
  sin piso de cuenta, una celda por proceso elegida a mano, sin interfaz.
- **Después (`[agente.limites]`, hermes.toml):** sizing por riesgo fijo **250 USD/operación (0,25 %)**
  = riesgo / (puntos de stop × valor del punto por lote del broker), redondeado al paso del símbolo;
  **pérdida diaria máxima 1.000 USD (1 %)** → cierra todo y bloquea el resto del día; **pérdida total
  máxima 5.000 USD (5 %)** desde `balance_referencia = 100.000` → piso de cuenta 95.000: cierra todo y
  se queda detenido hasta decisión de Esteban; máx 4 operaciones/día; máx 2 posiciones simultáneas en
  la cuenta (una por símbolo); tope duro 50 lotes/orden; spread máx 4 ticks (de MES/MNQ); ventana
  09:30–15:30 ET; cierre forzado 15:55 ET; `state/PAUSA` (no abre nuevas) además de `state/KILL_SWITCH`.
- **Cartera automática (`[agente.cartera] estrategias = "auto"`, `hermes/ejecucion/seleccion.py`):**
  por contrato se opera la celda archivada con mejor evidencia: primero las de veredicto PASA; si
  ninguna, candidatas de tubería (expectancy > 0 en base y estrés, n ≥ 200) ordenadas por p corregido
  y expectancy; gmm excluido en vivo. Selección del 2026-10-26: **MNQ → vwap_pullback** (exp +0,053R,
  estrés +0,036R, n 780, p 0,996, NO PASA); **MES → ninguna** (ninguna celda MES con expectancy > 0 en
  base y estrés). Esto no cambia la puerta: ninguna celda tiene p < 0,05 y el modo `tuberia` sigue
  etiquetado como no-edge (regla 9). Pedido de Esteban: "la estrategia con mayor significancia
  estadística"; la respuesta honesta es que ninguna la tiene y el ranking lo muestra.
- **Símbolos:** el servidor MetaQuotes-Demo (cuenta 10013316188, 100.000 USD) no tiene micro futuros
  CME. `[agente.simbolos]` mapea MES → US500 y MNQ → USTEC (índices CFD: 1 USD/pt/lote, paso 0,1 lote).
  Son OTRO instrumento: costos, horario y microestructura distintos; la evidencia de Fase 1 no
  transfiere tal cual. Hallazgo de la sonda del 2026-10-26: en MetaQuotes-Demo esos símbolos tienen
  `trade_mode = 0` (NO operables) y el terminal tenía Algo Trading apagado; la guardia bloquea por
  ambas causas y el estado lo muestra. Operar requiere un broker cuya demo permita esos índices (o
  micros reales en MT5, p. ej. AMP) y el botón Algo Trading activado.
- **Orbe (`hermes orbe`, `hermes/ejecucion/orbe.py`):** esfera flotante con panel: estado, pensamientos
  del vigilante, posiciones, iniciar/detener agente, pausa, kill switch y chat. Respuestas
  deterministas desde `output/agente/estado.json`. `[orbe] claude = false`: las preguntas libres solo
  van a la API de Claude si Esteban lo activa y pone ANTHROPIC_API_KEY (gasta créditos, regla 2).
- **Evidencia:** decisión de diseño de Esteban ("ajusta las reglas de pérdida diaria teniendo en cuenta
  [100.000]… que Hermes como agente sea capaz de gestionar la cuenta como un trader profesional").
  Los porcentajes (0,25 % / 1 % / 5 %) son convención de gestión de riesgo, no evidencia de edge.
- **Aprobado por:** Esteban Aldana, en chat, 2026-10-26.

## 2026-10-26 (cuarta entrada) — Cuenta BlackBullMarkets-Demo de 10.000 USD: límites, símbolos, spread y arranque
- **Antes:** límites para 100.000 USD (MetaQuotes-Demo), símbolos US500/USTEC no operables,
  `tz_broker` fijo, tope de spread único, slippage máximo 1 tick, el agente no había corrido.
- **Después (`[agente]`, hermes.toml):** `balance_referencia = 10.000`; riesgo/operación **25 USD
  (0,25 %)**, pérdida diaria **100 USD (1 %)**, pérdida total **500 USD (5 %)** → piso 9.500; máx 4
  operaciones/día, 2 posiciones, 10 lotes (tope del broker). Símbolos: MES → `US500.f` (CFD sobre el
  futuro SPX500: 50 USD/pt/lote, 0,1 lote = un MES), MNQ → `USTEC.f` (20 USD/pt/lote, 0,1 lote = un
  MNQ), ambos operables (`trade_mode = 4`). `tz_broker = "auto"`: el adaptador mide el desfase del
  servidor contra UTC al primer tick (BlackBull: UTC+3 el 2026-10-26; cambia con el horario de
  verano de EE. UU. y la medición lo sigue). Tope de spread por contrato (`[agente.spread_max_ticks]`):
  MES 6 ticks (1,5 pts), MNQ 16 ticks (4 pts); medidos fuera de RTH: US500.f 1,0 pt, USTEC.f 3,3 pts.
  `max_slippage_real_ticks` 1 → **4 ticks (1 pt)**: en CFD el spread solo ya supera el modelo de
  estrés del motor (1 tick); el slippage real se sigue midiendo y reportando en cada trade, y el
  vigilante pausa solo si supera 1 pt. **Esto significa que los costos reales de esta cuenta son
  mayores que los que la Fase 1 modeló: nada de lo que haga la demo es comparable con el backtest
  sin corregir por ese costo.**
- **Arranque:** Esteban: "ya puedes vincularte a la cuenta de MT5, es una demo de 10.000, empieza a
  correrlo ya". Se lanza `hermes ejecutar --broker mt5 --modo tuberia` (cartera `auto`: MNQ →
  vwap_pullback, candidata de tubería, NO PASA) como proceso independiente, más `hermes orbe`.
  Pendiente de Esteban: el botón **Algo Trading** del terminal estaba apagado en la sonda; sin él
  la guardia bloquea todas las órdenes y lo muestra en el estado.
- **Robustez:** la cartera no se cae por un ciclo roto ni por perder la conexión (reintenta y
  reconecta en el siguiente minuto); el orbe reconoce un agente lanzado fuera de él por el
  `estado.json` fresco y no lanza un segundo.
- **Evidencia:** decisión de diseño de Esteban; los porcentajes son los de la tercera entrada,
  escalados. Nada de esto es evidencia de edge (regla 9).
- **Aprobado por:** Esteban Aldana, en chat, 2026-10-26.

## 2026-10-26 (quinta entrada) — Claude como cerebro, voz, sesiones y bucle de auto-mejora (v1.7)
- **Pedido de Esteban:** "intégrale como cerebro esta cuenta de Claude… mapa de calor por sesiones… backtesting
  en NY, asiática y Londres… voz por comando y escucha activa… agente capaz de auto-mejorarse, que se audite y
  que se vuelva autogenerativo".
- **Cerebro (`hermes/ejecucion/cerebro.py`, `[cerebro] activo = true`):** Claude (`claude-opus-5-5`, effort low)
  da una segunda opinión ANTES de cada orden: puede vetar (pausar) la entrada; nunca forzarla, nunca relajar
  la guardia, nunca cambiar límites ni código. Al cierre escribe la auditoría del día (`auditoria.md`) y sus
  propuestas en `state/propuestas/` como texto para Esteban. Tope 60 llamadas/día. **Requiere ANTHROPIC_API_KEY**
  (clave de la API, pago por uso; no es la cuenta de chat): sin ella queda inactivo y el agente sigue con la capa
  determinista. `[orbe] claude = true`: las preguntas libres del orbe van a Claude con el estado como contexto.
  Cada llamada gasta créditos: lo autoriza este pedido (regla 2).
- **Voz (`hermes/ejecucion/voz.py`, `[voz] activa = true`):** Hermes habla con edge-tts (voz neural es-CO,
  servicio gratuito de Edge, requiere internet; respaldo local en inglés) y escucha el micrófono con Vosk
  (modelo español offline, 58 MB en `datos/modelos/`, nada sale de la máquina). Palabra de activación "hermes";
  anuncia órdenes, cierres, kill y piso.
- **Sesiones (Fase 1d, `hermes sesiones`, `hermes fase1 --sesion`):** mapa de calor y pilotos de Londres y Asia
  pre-registrados y corridos: 0 candidatas (edge-log). `[agente]` sigue operando RTH de NY; el selector excluye
  celdas de otra sesión.
- **Auto-mejora (`hermes mejorar`, `hermes/autoinvestigacion.py`):** cada ciclo audita la tubería (slippage real,
  bloqueos, alertas), reselecciona la cartera por evidencia, genera mutaciones de grilla vecinas (tope 24 variantes
  por ciclo), las PRE-REGISTRA en el edge-log antes de correr, las prueba solo en exploración (≤ 2022-12-30) y
  escribe `output/mejora/<fecha>/informe.md` + línea en `state/mejoras.md`. Lo que NO hace, y es deliberado:
  no genera ni modifica código, no toca 2023 →, no cambia límites, no promueve nada a vivo sin pasar la puerta.
  Primer ciclo 2026-10-26: 11 mutaciones, 6 celdas, 0 pasan.
- **Límite de diseño declarado:** "autogenerativo" aquí significa generar y probar hipótesis dentro del método,
  no reescribirse. Un agente que cambia su propio código de ejecución sin revisión no se audita: se rompe. Si
  Esteban quiere que Claude proponga estrategias nuevas, llegan como texto en `state/propuestas/` y se
  pre-registran a mano.
- **Aprobado por:** Esteban Aldana, en chat, 2026-10-26.

## 2026-10-27 — Sesiones Asia / Londres / NY en vivo y Claude como cerebro con presupuesto (v1.8)
- **Antes:** el agente operaba solo la RTH de NY: entradas 09:30–15:30 ET, cierre forzado 15:55,
  arranque efectivo a las 09:30. Máximo 4 operaciones por día calendario. Pérdida diaria contada
  desde la medianoche ET. 12.000 barras de historia. El cerebro (Claude) solo vetaba entradas y
  auditaba al cierre, con tope de 60 llamadas al día y sin tope en dólares.
- **Después:**
  - Tres sesiones en vivo ([agente.sesiones], horas ET): Asia 18:00–02:30 entradas, cierre 02:55;
    Londres 03:00–09:00, cierre 09:25; NY 09:30–15:30, cierre 15:55. Nada pasa de una sesión a la
    siguiente; entre 16:00 y 18:00 no queda nada abierto. Las preaperturas quedan dentro: la de
    Londres (02:00–03:00) en Asia y la de NY (08:00–09:30) en Londres.
  - Celda por sesión con el mismo criterio de selección de siempre (candidata de tubería: exp > 0
    en base y estrés, n ≥ 200): Asia y Londres → opening_range_5m MNQ (Fase 1d, NO PASA, p = 1,0);
    NY → vwap_pullback MNQ (NO PASA, p = 0,996). El reloj se desplaza en vivo como en el backtest.
  - Día operativo de 18:00 a 18:00 ET: pérdida diaria (100 USD, sin cambio), tope de operaciones y
    journal cuentan desde la apertura de Asia. `max_operaciones_dia` 4 → 10 por día operativo y
    nuevo `max_operaciones_sesion` = 4. Riesgo por operación (25 USD), pérdida diaria (100 USD) y
    piso de cuenta (9.500 USD) NO cambian.
  - `barras_historia` 12.000 → 40.000: el CFD cotiza ~23 h/día y con 12.000 barras solo había ~9
    sesiones de cada tipo para los percentiles, que piden ≥ 20.
  - Cerebro: lectura de mercado cada 20 min durante la sesión activa, briefing con búsqueda web al
    abrir cada sesión, veto previo a cada orden y auditoría diaria. La lectura puede suspender
    entradas nuevas hasta la siguiente lectura y cerrar posiciones de Hermes (solo reducir riesgo);
    las ventanas `evitar` del briefing bloquean entradas. Nunca abre, agranda ni mueve stops, ni
    toca límites, config o código. Presupuesto: 3 USD por día operativo (lecturas y briefings paran
    al 85 %) y 100 USD en total; tope de llamadas 60 → 250 por día.
- **Evidencia:** pedido explícito de Esteban el 2026-10-27 ("debe ser capaz de operar en cualquier
  sesión de NY, Londres, Asiática, preaperturas"; "tengo 100 USD en tokens para la API, debe gastarlas
  de ahí"; "que el procesamiento y cálculo se apoye mucho en el cerebro de Hermes y que sea Claude").
  El 2026-10-27 el agente no tuvo una sola señal en NY (220 ciclos, ATR en el percentil 11–20).
  Ninguna de las tres celdas pasa la puerta: todo sigue en modo tubería y nada de esto es evidencia
  de edge (regla 9). El cierre por sesión mantiene el "nunca overnight" en espíritu: ninguna
  posición cruza la pausa de Globex ni el cambio de sesión.
- **Aprobado por:** Esteban (chat 2026-10-27).

## 2026-10-27 (segunda entrada) — Bots por instrumento y Hermes como gestor (v1.9)
- **Antes:** un solo agente (`hermes ejecutar`) decidía y enviaba las órdenes de MNQ→USTEC.f por sesión.
- **Después:**
  - Cuatro bots, procesos independientes conectados al MT5, uno por instrumento y con número mágico
    propio: nq_orb (H18 rr 2 en USTEC.f, 27101), es_orb (H18 rr 2 en US500.f, 27102), xau_asia (H20 en
    XAUUSD, 27103), eur_orb (H18 rr 2 en EURUSD, 27104). Modo tubería, riesgo 25 USD por operación.
    Las señales salen del mismo código del backtest (`hermes/multiactivo/estrategias.py`).
  - Regla de elección, fijada antes de aplicarla: por instrumento, la variante intradía de H16–H20 con
    mayor expectancy en estrés en la exploración. Ninguna pasó la puerta; dos tienen expectancy de
    exploración negativa en base (es_orb −0,010 R) o en estrés (eur_orb −0,060 R, xau_asia −0,002 R).
    Se corren igual en demo para medir ejecución y gestión, no para ganar: Hermes debe detectarlo y
    pausarlos con evidencia.
  - Hermes pasa a ser el gestor (`hermes gestor`): no ejecuta estrategias. Aplica límites de cuenta
    (pérdida del día 100 USD incluyendo flotante, piso 9.500 USD), relanza bots caídos, pausa un bot por
    racha de 5 pérdidas o −4 R en el día (hasta el siguiente día operativo), baja su riesgo a la mitad
    con n ≥ 20 si el R medio en vivo cae bajo lo esperado en estrés menos 2 errores estándar, y lo pausa
    con n ≥ 40 si sigue así. Claude revisa cada hora en sesión y puede continuar, reducir (0,25–1),
    pausar o reanudar; nunca abrir órdenes, cambiar estrategias ni subir el riesgo por encima de 1.
  - Bitácora auditable con cadena de hashes SHA-256 (`output/bitacora/bitacora.jsonl`,
    `hermes bitacora --verificar`) e informe por día operativo.
  - El agente anterior (`hermes ejecutar`) queda disponible pero ya no se lanza: el lanzador
    `scripts/hermes_agente.cmd` y el orbe arrancan al gestor. Límites de dinero sin cambios.
- **Evidencia:** pedido de Esteban (2026-10-27): "varios bots de trading algorítmico funcionando
  mientras Hermes los gestiona… las órdenes las ejecutan los bots conectados al MT5, Hermes se encarga
  de ser el trader que gestiona estos bots". Resultado de investigación: Fase 2, 0/43 (edge-log).
- **Aprobado por:** Esteban (chat 2026-10-27).

## 2026-10-28 — H18 cierra a las 13:45 ET los días de FOMC (Fase 3, H23 confirmada)
- **Antes:** nq_orb, es_orb y eur_orb (H18 rr 2) salían por tiempo al cierre de la barra 15:30 todos los días,
  así que una posición abierta cruzaba el comunicado del FOMC de las 14:00 y la rueda de prensa de las 14:30.
  Pausar el bot (lo único que puede hacer el cerebro) no toca esa exposición: H18 ya no entra después de las 11:45.
- **Después:** los días con comunicado FOMC programado a las 14:00 (datos/calendario/eventos_macro.csv, sin las
  reuniones de emergencia) H18 sale al cierre de la barra 13:30, es decir, a las 13:45 ET. El resto de días no
  cambia. Va en la estrategia (h18_orb_ny(..., fomc=...)) para que el backtest pueda reproducir lo que ejecutan
  los bots; el bot le pasa los días de FOMC (Bot.params). Sin calendario legible, H18 queda como antes. Rige
  cuando los bots se relancen (los procesos de hoy cargaron el código anterior). Próximo FOMC: 2026-12-09.
- **Evidencia (H23, pre-registrada en edge-log 2026-10-28, commit 85e7e34; output/multiactivo/noticias/pruebas.json):**
  ΔR después de las 13:45 = R bruto final − R a mercado a las 13:45, operaciones H18 abiertas a esa hora.
  - Exploración (NQ/ES 2019-05 → 2022-12, EUR 2022-10 → 2025-06): DE 1,20 R en días de FOMC (n 36) contra
    0,57 R el resto (n 1.298), razón 2,10, Brown-Forsythe de una cola p = 1,7e-6.
  - Holdout (NQ/ES 2023-01 → 2026-10, EUR 2025-07 → 2026-10): DE 1,24 R (n 46) contra 0,57 R (n 1.131), razón
    2,18, p = 1,1e-6. Se cumple el criterio (p < 0,05 y razón ≥ 1,5) en las dos particiones.
  - La media de ΔR el día de FOMC no es distinta de cero en ninguna: +0,03 R (EE 0,20) y +0,15 R (EE 0,18).
    Salir a las 13:45 recorta la varianza a la mitad; puede ceder una media pequeña que hoy no se puede medir.
    No es ventaja (regla 9): es control de riesgo.
- **Aplicado por:** Hermes, según la regla de decisión escrita en el pre-registro y el pedido de Esteban del
  2026-10-28 («integra estos datos para que los bots usen esta información»). Esteban puede revertirlo.

## 2026-11-13 — Bitácora de operaciones y cinco defectos de la tubería de los bots
- **Contexto:** pedido de Esteban (2026-11-13): «del histórico que hay hasta el momento genera la bitácora para que
  se pueda estudiar, lleva todo el registro de cada operación y agrégalo a esa bitácora de ahora en adelante… estúdiala
  a profundidad para encontrar oportunidades de mejora». La bitácora nueva (`hermes/bots/operaciones.py`,
  `output/bitacora/operaciones/`) une los deals del MT5 con la bitácora de hashes y con la réplica del backtest de
  cada señal; el gestor la pone al día con cada cierre y a las 17:05 ET (`hermes bitacora --operaciones [--rehacer]`).
  Al construirla salieron cinco defectos. Se corrigieron; ninguno cambia límites de dinero, parámetros ni la puerta.
- **1. H20 (xau_asia) no podía emitir señales en vivo** (`multiactivo/estrategias.py`).
  - Antes: la señal se fechaba en la barra anterior a la 18:15, buscando la 18:15. En vivo, al cerrar la 18:00 la
    18:15 no existe todavía, y cuando existe la señal ya no es la última barra. Réplica barra a barra sobre XAUUSD
    del 2026-10-27 al 11-12: backtest 13 señales, en vivo 0; desde el arranque del bot, 12 (`senales.csv`: 6 perdidas por esto
    con Hermes encendido; las otras 6, con Hermes apagado).
  - Después: señal al cierre de la barra 18:00 (la primera del día operativo, como dice el pre-registro de la
    Fase 2 y la nota de la Fase 4), entrada a la apertura de la 18:15, salida 02:30, stop 3 × ATR(14). Prueba de
    paridad vivo = backtest para H18 y H20 (`tests/test_fase2.py`).
  - Efecto en el backtest (toda la historia del CFD; `output/multiactivo/fase2/h20_paridad_2026-11-13.json`): NQ y
    ES, mismas 1.091 y 1.090 entradas. XAU, 6 de ~1.083
    días distintos (sin barra 18:00, la versión anterior usaba la de las 16:45 o las 15:00). Exploración XAU:
    n 740 → 736, R base +0,0348 → +0,0392, estrés −0,0019 → +0,0031, p 0,231 → 0,204. Holdout idéntico (n 343,
    +0,1026 / +0,0952, p 0,0955). El piloto sigue sin pasar (p ≥ 0,05): el veredicto 0/43 de la Fase 2 no cambia.
    `output/multiactivo/fase2/resultados.json` queda con los números anteriores (lo que leen los bots como
    expectativa); la diferencia está arriba.
- **2. Zona horaria del servidor medida con el mercado cerrado** (`ejecucion/broker.py`, `bots/cli.py`).
  - Antes: `tz_broker = "auto"` se medía con el último tick. Los bots relanzados el sábado y el domingo (2026-11-07/08)
    midieron UTC−18 y UTC−36, y el lunes 9 y el martes 10 a las 10:00 el ciclo cayó con
    `ZoneInfoNotFoundError: Etc/GMT+18 / +36` justo en la barra de la señal: nq_orb y eur_orb perdieron 4 señales
    (bitácora seq 404, 405, 411, 413).
  - Después: los bots usan el reloj conocido del servidor, NY + 7 h (`tz_broker = "NY+7"`, el mismo que ya usaban la
    bitácora y el gestor; exacto a ambos lados del cambio de hora). En "auto" (agente anterior) solo se mide con un
    tick fresco; si no, se usa NY+7 sin fijarlo.
- **3. El bot moría al escribir su estado** (`bots/bot.py`). `os.replace` sobre `estado.json` da PermissionError si el
  gestor o el orbe lo tienen abierto; estaba fuera del `try` y tumbaba el proceso (relanzamientos de madrugada del
  2026-11-06 al 08 y es_orb a las 10:26 del 11-13). Ahora reintenta y, si no puede, pierde ese latido y sigue.
- **4. Salidas mal clasificadas y cierres a mano invisibles** (`bots/bot.py`). El motivo salía del comentario del
  deal; dos cierres hechos a mano desde el terminal (DEAL_REASON 0, magic 0: #230524735 el 28-oct 12:28 ET y
  #231241798 el 29-oct 11:11 ET) quedaron como "broker". Ahora manda la razón del broker (stop, objetivo, stop out,
  manual, bot o gestor), el trade lleva `cerrado_por` y `salida_por_regla`, y un cierre a mano deja una alerta.
  Además, un bot relanzado ya no repite una señal cuya orden ya salió (el 29-oct a las 11:45 y 11:55 nq_orb evaluó
  dos veces la misma; estaba bloqueada, pero con la orden enviada se habría duplicado).
- **5. Entrar tarde contra lo que asume el backtest** (`bots/bot.py`). El backtest entra a la apertura de la barra
  siguiente; con el ciclo fijo de 20 s las órdenes salieron 5–16 s después del cierre (latencia media 11,1 s) y la
  entrada quedó en contra en 6 de 7 operaciones: +0,049 R de media sin contar el spread (p de signo 0,062,
  `output/bitacora/operaciones/resumen.json` → tuberia.costo_de_llegar_tarde). Es del orden de toda la ventaja
  bruta del backtest de estos bots (+0,005 a +0,035 R). Ahora el bot despierta 2 s después de cada cierre de barra
  M15 (además del ciclo de 20 s) y anota `decision_et` y `tick_et` en la señal para separar la latencia de
  decisión de la de envío. Con n = 7 no es concluyente: se vuelve a medir con la bitácora.
- **Aplicado por:** Hermes (Claude Code), en la sesión del pedido. Gestor y bots relanzados el 2026-11-13 a las
  20:11 ET con el código nuevo (mercados cerrados hasta el domingo 18:00 ET). Esteban puede revertir cualquiera.
- **Pendiente de decisión de Esteban (no aplicado):** ver `output/bitacora/operaciones/ESTUDIO_2026-11-13.md`.
