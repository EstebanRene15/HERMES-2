# Bitácora de hipótesis testeadas

Registrar TODA hipótesis, pase o falle. Las que fallan valen igual o más:
evitan volver a probar lo mismo dentro de seis meses.

Formato por entrada:

## [fecha] — Nombre de la hipótesis
- **Hipótesis:** enunciado falsable, condicionado por régimen y hora
- **Criterio de rechazo:** definido ANTES de correr
- **Datos:** instrumento, período, resolución
- **Costos modelados:** comisión y slippage
- **Variantes probadas:** cuántas (relevante para sobreajuste)
- **Resultado:** expectancy, n, significancia, drawdown
- **Supervivencia prop:** salida de prop_sim.py
- **Veredicto:** pasa / falla / requiere más datos
- **Notas:**

---


## 2026-10-07 — PRE-REGISTRO Fase 1 (escrito ANTES de ver datos reales)

Criterio de rechazo común a las tres (no se modifica después de ver resultados):
NO PASA si en el OOS concatenado del walk-forward (IS 120 d / OOS 30 d, rodante)
falla cualquiera de: n_oos ≥ 200, expectancy > 0 neta de costos, p corregido
(Šidák sobre grilla × pliegues, el del motor) < 0.05 — en el escenario base
(0.5 tick/lado) **y** en el de estrés (1.0 tick/lado). Se evalúa por contrato
(MES, MNQ) y por clasificador (reglas, GMM): 12 celdas de selección.
Costos: comisión $1.24 RT/contrato + slippage. 4 contratos.

### H1 — vwap_reversion
- **Hipótesis:** en régimen de rango, entre 09:30 y 12:00 ET (08:30–11:00 COL en
  verano EE. UU.), el cierre que vuelve dentro de la banda ±kσ del VWAP tras
  cerrar fuera tiene expectancy > 0 apostando a la reversión.
- **Grilla:** atr_stop {1.0, 1.5} × rr {1.5, 2.0} × banda {2.0, 2.5} = 8.
- **Veredicto:** pendiente de datos reales.

### H2 — opening_range
- **Hipótesis:** en régimen de tendencia o expansión, la primera ruptura del rango
  de los primeros 30 min (con buffer 0.1·ATR) entre 10:00 y 11:30 ET continúa.
- **Grilla:** atr_stop {1.0, 1.5} × rr {1.5, 2.0, 3.0} = 6.
- **Veredicto:** pendiente de datos reales.

### H3 — liquidity_sweep
- **Hipótesis:** en rango o tendencia, entre 09:30 y 12:00 ET, un barrido del máximo
  o mínimo RTH del día previo que se recupera en ≤ 5 barras revierte.
- **Grilla:** atr_stop {1.0, 1.5} × rr {2.0, 3.0} = 4.
- **Riesgo conocido:** muestra. En calibración salió con mediana de ~10 trades OOS
  en 5 años; es probable que no llegue a 200 aunque el efecto exista.
- **Veredicto:** pendiente de datos reales.

---

## 2026-10-08 — PRE-REGISTRO Fase 1b: mapa de anomalías con holdout (escrito ANTES de correr)

**Motivo.** Ninguna de H1–H6 pasó. Esteban pide buscar "puntos fuertes" y construir
una estrategia con ventaja estadística. Mirar la tabla de resultados y elegir el
subconjunto que mejor se ve es búsqueda múltiple no registrada (regla 5). El diseño
que lo evita:

- **Partición fija de los datos (no se cambia después):**
  - *Exploración:* 2019-05-06 → 2022-12-30 (MES y MNQ). Acá se mira todo lo que
    está listado abajo, sin veredictos.
  - *Confirmación:* 2023-01-03 → 2026-10-07. **Intocable** hasta que las hipótesis
    salidas de la exploración estén pre-registradas con criterio de rechazo. Ahí se
    aplica la puerta de Fase 1 (walk-forward, base y estrés).
- **Qué se mira en exploración (lista cerrada; cada ítem cuenta como una prueba):**
  1. Autocorrelación de retornos intradía por horizonte h ∈ {1, 5, 15, 30, 60} min
     (retornos no solapados dentro del día) y variance ratio. 5 pruebas × 2 contratos.
  2. Retorno medio por hora ET (09–15) × día de semana: 7 × 5 × 2 = 70 pruebas.
  3. Retorno de los siguientes 30 min condicionado al decil de: distancia al VWAP
     en σ, volumen relativo, percentil del ATR intradía, retorno de los 15 min previos.
     4 variables × 10 deciles × 2 = 80 pruebas.
  4. Gap overnight (apertura 09:30 vs cierre previo) → retorno 09:30–10:30:
     correlación y retorno medio por signo del gap. 2 × 2 = 4 pruebas.
  5. Primera media hora → última media hora (cruda, ya evaluada como H4): 1 × 2.
  6. Lead-lag MES↔MNQ: correlación cruzada de retornos de 1 min con retardo
     k ∈ {−5..5}: 11 × 2 direcciones = 22 pruebas.
  7. Continuación/reversión tras movimiento extremo: retorno de los 15 min
     siguientes cuando |retorno 5 min| > 2σ del día, por signo: 2 × 2 = 4 pruebas.
  **Total: ~194 pruebas.** Umbral para "merece pre-registro": |t| ≥ 3.5
  (≈ Bonferroni 194 a 5%) **y** efecto medio ≥ 1 tick neto por operación
  equivalente (el costo RT base de 1 contrato MES es 2.5 ticks ≈ $3.74; una
  anomalía de 0.3 ticks no es operable aunque sea significativa).
- **Salida:** `output/exploracion/` con un CSV por ítem, `resumen.csv` con todas las
  pruebas (efecto, t, n, IC bootstrap por bloques de días), gráficos, y una lista
  de **máximo 3** hipótesis candidatas con su justificación económica. Esas 3 se
  pre-registran acá y se corren en confirmación con la puerta. Nada más.
- **Lo que NO se hace:** ajustar grillas de H1–H6 con lo que se vea; mirar el tramo
  de confirmación antes del pre-registro; usar modelos externos (CNN de velas) sin
  su propia entrada de pre-registro.

### Resultado Fase 1b (corrido 2026-10-08, `output/exploracion`, 199 pruebas, 896 días por contrato)

**Candidatas que cruzan el umbral pre-registrado (|t| ≥ 3.5 y ≥ 1 tick neto): 0.**

Lo que sí aparece (significativo, pero no operable con costos de 1 contrato):
- **Autocorrelación de 1 min en MNQ:** ρ = +0.026 (t = 15.3). Operado como
  "seguir el minuto anterior" rinde +0.50 ticks brutos por minuto; el costo RT es
  3.48 ticks → −2.98 netos. En MES ρ = +0.006 (t = 3.5), irrelevante.
- **Reversión a 5 min en ambos:** ρ = −0.026 (t ≈ −6.8/−6.9); operada rinde
  −0.24 ticks (MES) y −0.90 (MNQ) brutos: ni siquiera el signo ayuda.
- **Lead-lag MES → MNQ a k = 1 min:** corr 0.019 (t = 11.4), y MNQ → MES 0.018
  (t = 10.5): simétrico, es co-movimiento con rezago de microestructura, no un
  contrato que "avise" al otro. Operado: +0.41 ticks brutos en MNQ (costo 3.48),
  +0.09 en MES (costo 2.0). A k ≥ 2 el signo se invierte (−0.014).
- **Hora × día de semana:** lo más alto es jueves 09:00 (MNQ +57 ticks, t = 3.18;
  MES +12 ticks, t = 3.03) con 184 días. Por debajo del umbral y es 1 de 70
  celdas: esperable por azar. No se pre-registra.
- **Gap overnight, primera→última media hora, extremos de 2σ, deciles de
  VWAP/volumen/ATR/retorno previo:** todo |t| < 3 y casi todo con el signo de la
  reversión, que después de costos es pérdida.

**Lectura:** la microestructura de 1 minuto tiene estructura estadística real
(autocorrelación positiva a 1 min, negativa a 5 min, co-movimiento MES/MNQ) pero
de magnitud 0.1–0.5 ticks: solo es explotable por quien no paga spread ni
comisión. Con 4 micros y órdenes a mercado no hay anomalía en este catálogo que
merezca pre-registro. **El tramo de confirmación 2023→2026 queda sin tocar.**

**Qué sigue (propuesta, no acción):** las hipótesis con alguna base económica
que quedan por fuera de este catálogo son de escala mayor (15–60 min o diaria):
(a) momentum/reversión de varios días en MNQ condicionado a volatilidad,
(b) sesgo direccional alrededor de eventos programados (FOMC, CPI, NFP) con
stops amplios. Ambas necesitan pre-registro y, probablemente, la historia larga
ES/NQ para tener n suficiente. Gráficos: `hermes analizar` → `output/graficos/`.

### Cribado por diseño de H7–H9 (2026-10-08, sin correr datos; lección 3)

Esteban delegó la decisión. Antes de pre-registrar, cada candidata se cribó por
viabilidad **con lo que hay** (micro 2019–2026, puerta n_oos ≥ 200, reglas prop):

- **H7 — momentum/reversión multi-día (hold 5 días) condicionado a volatilidad.**
  Muestra suficiente (≈300 trades OOS con una posición cada 5 días). **Descartada
  por diseño:** las tres firmas prohíben posiciones overnight, verificado en sus
  help centers el 2026-10-08 (Topstep: plano antes de 15:10 CT; Apex: antes de
  16:59 ET; MFFU Rapid: liquidación a las 16:10 ET y el overnight incumple la
  cuenta; además exige estar plano 2 min antes y después de cada dato). Una estrategia de
  varios días solo sirve en cuenta propia, que el presupuesto del proyecto
  (< US$200) excluye. No se corre; si el objetivo cambia a cuenta propia, se
  pre-registra entonces.
- **H8 — sesgo direccional en eventos programados (CPI/NFP 08:30 ET, FOMC 14:00).**
  Intradía, compatible con prop. **Descartada por muestra:** CPI + NFP ≈ 24
  eventos/año × 7.4 años ≈ 178 en toda la muestra; el OOS del walk-forward cubre
  ~75% → ≈ 130 < 200. FOMC: ≈ 60 eventos en total. No alcanza la puerta aunque el
  efecto exista. Con ES/NQ desde 2010 (≈ 400 eventos CPI+NFP) sí sería viable:
  queda condicionada a esa compra (no autorizada todavía).
- **H9 — reconocimiento de patrones en gráficos (CNN de velas, Jiang-Kelly-Xiu).**
  **Descartada en esta ronda:** evidencia publicada en acciones diarias sin costos;
  en intradía con costos no hay nada replicable; el modelo tiene miles de
  parámetros efectivos y la corrección por multiplicidad honesta lo deja sin
  potencia con 1.800 días. Se reconsidera solo con una variante de pocos
  parámetros (p. ej. 3–5 patrones definidos a mano en 15 min) y pre-registro.

Resultado: **no hay hipótesis nueva que valga la pena correr con los datos actuales.**
El siguiente experimento con sentido es H8 sobre ES/NQ 2010→, y eso requiere la
autorización de gasto que sigue pendiente.

---

## 2026-10-08 — RESULTADOS Fase 1 con datos reales (micro: MES/MNQ 2019-05-06 → 2026-10-07)

- **Datos:** Databento ohlcv-1m `.v.0`, RTH 09:30–16:00 ET. MES 1.815 días (102
  excluidos), MNQ 1.814 días (103 excluidos). `datos/VALIDACION.md`.
- **Costos:** $1.24 RT/contrato + 0.5 tick/lado (base) / 1.0 (estrés). 4 contratos.
- **Walk-forward:** IS 120 d / OOS 30 d, 56 pliegues (40–50 en celdas con pocas señales).
- **Corrida:** `output/fase1_micro` (manifiesto con commit y hash de datos), 20 celdas,
  **5.488 variantes** de backtest in-sample en base (el estrés no es búsqueda), 185 s.
  **Motor v1.4** (fills conservadores tras la auditoría; la corrida v1.3 previa, con
  números ligeramente menos negativos, quedó en el commit `b9e540d` y no cambiaba
  ningún veredicto).
- **Veredicto global: NINGUNA celda pasa la puerta.** Ni H1–H3 ni H4–H6, ni en MES ni
  en MNQ, ni con reglas ni con GMM. 19 de 20 celdas tienen expectancy OOS ≤ 0 en
  base; la única positiva (MNQ/gmm opening_range_5m +0.005R, p_1cola 0.45) es ruido
  puro y negativa en USD. Con v1.3 había dos celdas marginalmente positivas
  (liquidity_sweep MNQ/gmm +0.064R, p_1cola 0.09): con fills realistas quedó en 0.000R.
- **Lectura por familia:** las reversiones (H1, H6) son las peores en MES (−0.19 a
  −0.26R, t ≈ −5 a −8: pierden de forma sistemática, no por ruido). Las rupturas (H2,
  H5) y el momentum (H4) están cerca de cero menos costos en MNQ. Pasar de 1 a 5
  minutos (H5 vs H2) mejora ~0.1R por trade en MES, consistente con C3 (el costo
  relativo era la mitad del problema), pero no alcanza a ser positivo.
- **Degradación IS→OOS:** en la mayoría de celdas > 1 (el OOS es peor que cero con
  IS positivo): el grid search ajusta ruido. Valores negativos aparecen cuando el IS
  también es negativo.
- **p_global_V20** (propuesta no aplicada) = 1.0 en todas: la decisión de
  multiplicidad no cambia nada en esta corrida.

| Celda (estrategia / contrato / clasif) | n_oos | exp base R | exp base USD | p_1cola | p_corr | p_global_V20 | exp estrés R | p_corr estrés | degr. IS→OOS | variantes (combos×pliegues) | params último pliegue | Veredicto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vwap_reversion / MES / reglas | 2552 | -0.2182 | -14.19 | 1.0000 | 1.0000 | 1.0000 | -0.2982 | 1.0000 | -0.38 | 448 (8×56) | `{"atr_stop": 1.5, "rr": 1.5, "banda_sd": 2.5}` | **NO PASA** |
| vwap_reversion / MES / gmm | 2023 | -0.1853 | -12.46 | 1.0000 | 1.0000 | 1.0000 | -0.2580 | 1.0000 | -0.66 | 448 (8×56) | `{"atr_stop": 1.0, "rr": 2.0, "banda_sd": 2.5}` | **NO PASA** |
| opening_range / MES / reglas | 1511 | -0.1637 | -15.50 | 1.0000 | 1.0000 | 1.0000 | -0.2324 | 1.0000 | -1.11 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| opening_range / MES / gmm | 1641 | -0.1792 | -15.48 | 1.0000 | 1.0000 | 1.0000 | -0.2384 | 1.0000 | -0.62 | 336 (6×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MES / reglas | 667 | -0.1425 | -6.31 | 0.9962 | 1.0000 | 1.0000 | -0.1997 | 1.0000 | -0.32 | 224 (4×51) | `{"atr_stop": 1.5, "rr": 3.0}` | **NO PASA** |
| liquidity_sweep / MES / gmm | 780 | -0.2219 | -12.58 | 1.0000 | 1.0000 | 1.0000 | -0.2799 | 1.0000 | -0.44 | 224 (4×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| momentum_intradia / MES / ninguno | 1669 | -0.0386 | -16.15 | 0.9945 | 1.0000 | 1.0000 | -0.0544 | 1.0000 | -0.02 | 56 (1×56) | `{"dummy": 0}` | **NO PASA** |
| opening_range_5m / MES / reglas | 1235 | -0.0340 | -8.22 | 0.8598 | 1.0000 | 1.0000 | -0.0467 | 1.0000 | +2.45 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| opening_range_5m / MES / gmm | 1077 | -0.0057 | -1.52 | 0.5678 | 1.0000 | 1.0000 | -0.0324 | 1.0000 | +1.20 | 224 (4×56) | `{"atr_stop": 2.0, "rr": 2.0}` | **NO PASA** |
| vwap_target / MES / ninguno | 997 | -0.2649 | -14.13 | 1.0000 | 1.0000 | 1.0000 | -0.3457 | 1.0000 | -0.18 | 224 (4×37) | `{"atr_stop": 1.0, "banda_sd": 2.0}` | **NO PASA** |
| vwap_reversion / MNQ / reglas | 1928 | -0.0604 | -7.03 | 0.9761 | 1.0000 | 1.0000 | -0.0835 | 1.0000 | +5.24 | 448 (8×56) | `{"atr_stop": 1.5, "rr": 2.0, "banda_sd": 2.5}` | **NO PASA** |
| vwap_reversion / MNQ / gmm | 2066 | -0.0688 | -4.53 | 0.9922 | 1.0000 | 1.0000 | -0.0635 | 1.0000 | +2.57 | 448 (8×56) | `{"atr_stop": 1.0, "rr": 1.5, "banda_sd": 2.5}` | **NO PASA** |
| opening_range / MNQ / reglas | 1529 | -0.0606 | -15.67 | 0.9492 | 1.0000 | 1.0000 | -0.0682 | 1.0000 | +2.17 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| opening_range / MNQ / gmm | 1567 | -0.0649 | -19.18 | 0.9587 | 1.0000 | 1.0000 | -0.0853 | 1.0000 | +3.16 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MNQ / reglas | 615 | -0.0289 | -11.15 | 0.6994 | 1.0000 | 1.0000 | -0.0466 | 1.0000 | +0.90 | 224 (4×49) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MNQ / gmm | 804 | -0.0000 | -10.79 | 0.5002 | 1.0000 | 1.0000 | -0.0122 | 1.0000 | +1.43 | 224 (4×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| momentum_intradia / MNQ / ninguno | 1676 | -0.0157 | -18.20 | 0.9287 | 1.0000 | 1.0000 | -0.0186 | 1.0000 | +0.04 | 56 (1×56) | `{"dummy": 0}` | **NO PASA** |
| opening_range_5m / MNQ / reglas | 1259 | -0.0182 | -25.52 | 0.7224 | 1.0000 | 1.0000 | -0.0260 | 1.0000 | +1.16 | 224 (4×56) | `{"atr_stop": 2.0, "rr": 2.0}` | **NO PASA** |
| opening_range_5m / MNQ / gmm | 954 | +0.0051 | -25.79 | 0.4467 | 1.0000 | 1.0000 | -0.0008 | 1.0000 | +0.90 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 1.5}` | **NO PASA** |
| vwap_target / MNQ / ninguno | 362 | -0.1076 | -15.30 | 0.9215 | 1.0000 | 1.0000 | -0.1331 | 1.0000 | +12.76 | 224 (4×28) | `{"atr_stop": 1.5, "banda_sd": 2.5}` | **NO PASA** |

- **Supervivencia prop (solo informativo: ninguna celda pasó):** ver bloque
  "Prop" más abajo y `output/fase1_micro/prop_sizing.csv`.
- **Historia larga ES/NQ:** NO corrida (datos no descargados, fuera del tope de gasto).
- **Veredicto H1–H6:** NO PASA. Las seis hipótesis quedan cerradas tal como se
  formularon. Re-probarlas con otra grilla sería búsqueda múltiple no registrada.

### Supervivencia prop (SOLO INFORMATIVO — ninguna celda pasó la puerta)
Bootstrap por bloques de 5 días del P&L diario OOS base (con días sin operar), 1.000
trayectorias de 60 días, 1–10 contratos, reglas verificadas el 2026-10-08. Mejor
tamaño por firma = el que maximiza `aprob_%`:

| Celda | Firma | Contratos | Aprueba % | Muere antes % | P&L medio | P&L p10 |
|---|---|---|---|---|---|---|
| MNQ_gmm_base_opening_range_5m | apex_50k_intraday | 4 | 9.4 | 87.9 | -166 | -1,959 |
| MNQ_gmm_base_opening_range_5m | mffu_50k_rapid_eod | 6 | 8.3 | 81.9 | -594 | -2,733 |
| MNQ_gmm_base_opening_range_5m | topstep_50k_combine | 8 | 20.5 | 78.0 | 78 | -2,208 |

Lectura: en la única celda con R > 0 (y P&L medio negativo en USD), la
probabilidad de aprobar una evaluación en 60 días no supera el 21% y la de
incumplir antes de aprobar está entre 78% y 88%. Ninguna combinación firma/tamaño
es defendible. Esto NO es una recomendación de firma: es la demostración numérica
de por qué la puerta de capital sigue cerrada.

---

## 2026-10-08 — PRE-REGISTRO hipótesis de reemplazo H4–H6 (escrito ANTES de la corrida de la matriz)

Origen: sección 7 del REPORTE_FASE1 del 2026-10-07 (diseñadas antes de ver datos
reales). Mismo criterio de rechazo que H1–H3: NO PASA si en el OOS concatenado
(IS 120 d / OOS 30 d) falla cualquiera de n_oos ≥ 200, expectancy > 0 neta,
p corregido del motor < 0.05, en base (0.5 tick/lado) **y** estrés (1.0). Costos
$1.24 RT + slippage, 4 contratos. Implementación en `hermes/core/strategies.py`,
grillas en `config/hermes.toml`. **Límite: estas 3 y ninguna más en esta sesión.**

### H4 — momentum_intradia (primera → última media hora)
- **Hipótesis:** el signo del retorno 09:30–10:00 ET (cierre de la barra 09:59 −
  apertura de 09:30) predice el signo del retorno 15:30–16:00 (Gao, Han, Li y
  Zhou, JFE 2018). Señal al cierre de 15:30, entrada en la apertura de 15:31,
  salida al cierre del día. Stop de desastre = 1 × rango de apertura (or_high −
  or_low); objetivo a 50 rangos (nunca se toca: la salida es por tiempo).
- **Parámetros libres:** cero (grilla de 1 combinación). V = pliegues.
- **No usa clasificador de régimen:** una celda por contrato (no 2).
- **Riesgo conocido:** un trade por día → n_oos ≈ 1.600 en micro; la R se define
  por el rango de apertura, así que R-múltiplos pequeños por diseño.
- **Nota de proceso:** antes de escribir esta entrada se corrió un smoke test del
  pipeline (`output/smoke`, `--rapido`, 50 paths) que incluyó H4 y H2 sobre datos
  reales. La hipótesis, el stop y la ausencia de grilla estaban ya fijados en el
  reporte y en `config/hermes.toml`; no se modificó nada después de verlo. Se
  registra como falla de orden, no de contenido.

### H5 — opening_range_5m (OR en bloques de 5 min, stops amplios)
- **Hipótesis:** la misma de H2 (continuación de la primera ruptura del rango de
  30 min entre 10:00 y 11:30 ET en tendencia/expansión), pero decidida al cierre
  de cada bloque de 5 minutos y con stop = atr_stop × ATR de 5 min (14 bloques,
  solo bloques cerrados). Costo por R ~2–3× menor que H2.
- **Grilla:** atr_stop {1.0, 2.0} × rr {1.5, 2.0} = 4. Buffer 0.1 × ATR_5m fijo.
  max_bars 120 (2 h) fijo. Primera ruptura por lado y día.
- **Se evalúa con reglas y GMM** (usa el clasificador): 2 celdas por contrato.

### H6 — vwap_target (reversión con objetivo = VWAP, día de rango por info previa)
- **Hipótesis:** en días cuyo ATR diario previo está bajo el percentil 40 de su
  historia (rank expansivo, causal), el cierre que vuelve dentro de la banda ±kσ
  del VWAP tras cerrar fuera revierte hasta el VWAP. Objetivo = VWAP al momento de
  la señal (no rr fijo). Ventana 09:30–12:00 ET.
- **Grilla:** atr_stop {1.0, 1.5} × banda {2.0, 2.5} = 4. Regla fija sin grilla:
  |VWAP − entrada| ≥ 0.5 × stop (si no, no hay trade).
- **No usa clasificador de régimen:** una celda por contrato.

Celdas de selección totales en micro con H1–H6: 12 (H1–H3) + 4 (H5) + 2 (H4) +
2 (H6) = 20. La columna `p_global_V20` del reporte usa ese número; el veredicto
lo da `p_corr` del motor.

---

## 2026-10-08 — Recalibración del pipeline con motor v1.4 (misma batería C1–C5)

Los archivos de `output/calibracion/` se regeneraron con los fills conservadores
(revisión adversarial: la calibración previa era de v1.3). Mismas semillas.

- **C1' nulo con costos** (20 semillas, 55 corridas válidas): expectancy OOS media
  −0.19R (vwap), −0.11R (OR), −0.12R (sweep). Falsos positivos 0/55.
- **C2' nulo sin costos** (80 semillas, 227 corridas): expectancy media **−0.069R**
  (antes −0.03R): el redondeo adverso y el trade-through añaden ≈ 0.04R de sesgo
  conservador. FPR sin corregir **0.9 %** (antes 2.6 %); motor 0 %; V=12 0 %;
  solo grilla 0.4 %.
- **C4' control positivo** (opening_range, 4 semillas por nivel): drift 0.02/0.04 →
  −0.06/−0.04R, pasa 0/4; drift 0.08 → +0.03R, 0/4; drift 0.15 → **+0.18R** (antes
  +0.20R), pasa **1/4** (antes 2/4) con la corrección del motor.
- **C5' potencia analítica:** sin cambio (no depende del motor).
- **Lectura:** el motor v1.4 es más conservador de lo que era (sesgo −0.07R en el
  nulo) y la puerta sigue sin fabricar edges. El precio es potencia: un edge
  sembrado de +0.18R neto pasa 1 de 4 veces. Refuerza la decisión pendiente de
  Esteban sobre el conteo de multiplicidad; no la toma.

## 2026-10-07 — Calibración del pipeline (Hermes probándose a sí mismo)

No son hipótesis de mercado: son pruebas de que la medición funciona.
Reproducible con `calibracion.py`, `control_positivo.py`, `potencia.py`.
Resultados en `output/calibracion/`.

### C1 — Mercado nulo con costos reales (20 semillas × 3 estrategias × ~5 años)
- **Datos:** paseo aleatorio, volatilidad intradía en U, sin tendencia ni reversión.
- **Resultado:** expectancy OOS media −0.17R (vwap), −0.10R (OR), −0.10R (sweep);
  OR negativa en 20/20 semillas. Falsos positivos de la puerta: 0/60.
- **Lectura:** sin edge, el sistema pierde lo que cuestan los costos. Correcto.

### C2 — Mercado nulo SIN costos (aísla la estadística; 80 semillas, 227 corridas válidas)
- **Resultado:** expectancy media −0.03R (sesgo conservador del supuesto "stop
  primero" y del fill con gap). Falsos positivos (exp > 0 y p < 0.05):
  sin corrección 6/227 = 2.6% (IC95% 1.1–5.4%); corrección del motor 0/227
  (IC95% 0–1.1%); Šidák solo grilla 1/227 = 0.4%; Bonferroni 12 celdas 1/227 = 0.4%
  (IC95% 0–2.0%). Tasa por dataset completo (cualquiera de las 3 con V=12): 1/80.
- Incluso sin corregir, el OOS del walk-forward queda por debajo del 5%: la
  selección in-sample no contamina el OOS.
- **Lectura:** la puerta no fabrica edges. El motor sesga ~−0.03R en contra:
  conservador y aceptable.

### C3 — Costo implícito por trade
- Diferencia de expectancy con y sin costos en el nulo: ~0.07R (OR), ~0.14R (vwap),
  ~0.16R (sweep). **Un edge bruto menor a ~0.15R no sobrevive a los costos** con
  stops de 1–1.5 ATR de 1 minuto.

### C4 — Control positivo (edge de tendencia sembrado, opening_range, 4 semillas por nivel)
- drift 0.02–0.08 (edge neto −0.04R a +0.04R): pasa 0/12. Correcto.
- drift 0.15 (edge neto medio +0.195R, n≈735): pasa 2/4 con la corrección del
  motor (V=234); pasaría 3/4 con Bonferroni sobre 12 celdas.
- **Lectura:** el pipeline detecta edges reales. Con la corrección actual, uno de
  +0.2R se detecta la mitad de las veces.

### C5 — Potencia analítica (`potencia.py`, estrategia 2:1)
- La corrección del motor exige t ≈ 3.56 (V≈276). Con n=700, un edge neto de
  +0.10R pasa 4% de las veces y uno de +0.20R el 52%. Con V=12 serían 20% y 83%.
- **Lectura:** la puerta actual es muy segura contra falsos positivos y muy
  propensa a falsos negativos. Ver propuesta en `rules-changed.md` (NO aplicada).

---

## 2026-10-08 — Ronda 3: cribado de H8/H11/H12 y PRE-REGISTRO de H11 (escrito ANTES de tocar datos reales)

**Origen.** Encargo de Esteban (sesión autónoma, gasto cero: no eligió entre comprar
ES/NQ o no, y la regla dura 2 exige confirmación explícita). Método: `/office-hours` →
`/plan-eng-review` (diseño completo en `docs/designs/hipotesis-h8-h11-h12.md`) con dos
lecturas frías independientes (subagentes). Vista previa Databento ES+NQ ohlcv-1m
2010-06-07 → 2026-10-08: **US$41.07** (no descargado). Lo único que se calculó sobre
datos reales antes de esta entrada fueron **conteos de frecuencia de condiciones en el
tramo de exploración (≤ 2022-12-30), sin ningún retorno** (tabla en el diseño).

### H8 — continuación de la reacción a CPI/NFP (candidata obligatoria): CRIBADA POR DISEÑO
- **Definición evaluada:** en días de CPI/NFP (calendario BLS 2010→2026,
  `references/eventos_cpi_nfp_2010_2026.json`, 399 fechas, confianza media), signo del
  movimiento premercado close 08:29 → close 09:29 predice 09:31 → 12:00; stop amplio
  (max(|reacción|, 0.25 ATR_d)); FOMC excluido por muestra (≈ 8/año).
- **Por qué no se corre (tres razones independientes, cualquiera basta):**
  1. *Muestra:* 89 eventos en el tramo de confirmación, 176 en toda la muestra micro,
     390 desde 2010 (ES/NQ). Con el walk-forward vigente (IS 120 sesiones,
     `min_trades_is = 30`) hay ≈ 11 eventos por IS → **ningún pliegue válido, n_oos = 0**,
     ni siquiera con ES/NQ, salvo cambiando reglas del motor para acomodar la hipótesis.
  2. *Evidencia:* la literatura en futuros de índice (Andersen-Bollerslev-Diebold-Vega
     2003/2007; Fleming-Remolona 1999) muestra incorporación casi completa del dato en
     5–10 min; lo que persiste es volatilidad, no deriva direccional a horas. Las primas
     documentadas (Savor-Wilson 2013; Lucca-Moench 2015) son overnight/premercado,
     inoperables bajo las reglas prop.
  3. *Potencia:* sd del tramo 09:31→12:00 ≈ 0.3 ATR_d; una deriva creíble ≤ 0.03 σ_d da
     ≤ 0.07R bruto → t ≈ 1.4 con n = 400, lejos del t ≈ 2.9 que exige la puerta.
- **Recomendación registrada:** NO comprar ES/NQ por H8. Si Esteban quiere ES/NQ por
  otra razón (más muestra para hipótesis diarias), es otra decisión.

### H12 — reversión tras clímax de volumen en bloques de 15 min: CRIBADA POR DISEÑO
- **Definición evaluada:** al cierre de un bloque de 15 min con volumen ≥ 2.5× la
  mediana reciente y rango ≥ 1.5 ATR15, cierre en el 25 % extremo → entrada contraria
  (provisión de liquidez: Campbell-Grossman-Wang 1993; Nagel 2012). Frecuencia medida en
  exploración ≈ 0.9 bloques/día antes del filtro de cierre.
- **Por qué no se corre:** (1) la evidencia citada es diaria/cross-sectional en acciones;
  no hay nada publicado para futuros de índice intradía con costos; (2) en el futuro más
  líquido del mundo un bloque de 3× volumen y 1.5× rango es casi siempre noticia, y con
  información pública el modelo predice continuación, no reversión: **signo ambiguo =
  hipótesis mal planteada**; (3) sería la 4ª prueba de la familia reversión (H1, H3, H6
  con t −5 a −8; ítem 7 de la exploración con |t| < 3 y magnitud sub-tick); (4) la
  mediana de 26 bloques está confundida con la curva en U del volumen. Queda como
  idea solo si alguien la reformula con signo definido y evidencia intradía.

### H11 — `momentum_cierre` (2ª y última prueba de la familia "momentum de cierre")
- **Hipótesis (falsable):** en días en que |close(15:30) − open(09:30)| ≥ 0.5 × ATR_d
  (ATR_d = media móvil de 14 sesiones del rango RTH diario, del día previo), el retorno
  15:31 → 15:59 ET tiene el signo del movimiento del día. Mecanismo: rebalanceo de ETFs
  apalancados proporcional al retorno del día (Cheng & Madhavan 2009; Shum, Hejazi,
  Haryanto & Rodier 2016) y demanda de cobertura de dealers (Baltussen, Da, Lammers &
  Martens, JFE 2021: predictor = retorno open→15:30, ventana 15:30–16:00). Más fuerte en
  Nasdaq-100 (TQQQ/SQQQ) → MNQ es la celda principal por mecanismo; la puerta se aplica
  igual a las dos celdas.
- **Nota de honestidad (frontera con H4):** H4 (`momentum_intradia`, Gao et al. 2018)
  usó el predictor "primera media hora" sin condición, y ya corrió sobre toda la muestra
  incluida la confirmación (−0.04R / −0.02R). H11 cambia predictor (retorno acumulado
  del día), añade condición de magnitud y stop distinto; no es un afinado paramétrico,
  pero es la segunda extracción de la misma familia y por eso el pre-registro no es
  ciego para la familia. **Es la última: no habrá H13 de momentum de cierre.** Esteban
  puede vetarla antes de correr si no acepta la frontera.
- **Regla exacta:** señal al cierre de la barra 15:30 (minuto exacto; si falta la barra,
  no hay señal ese día); entrada en la apertura de 15:31; dirección = signo(close 15:30 −
  open 09:30); stop de desastre = 0.5 × ATR_d desde el cierre de la señal; objetivo lejano
  (50 × ATR_d, no se toca: la salida es por tiempo); salida `fin_dia` al cierre de 15:59;
  `max_bars` 60; sin clasificador de régimen; 4 contratos; costos y fills v1.4.
- **Grilla:** 1 combinación (`umbral_atr = 0.5`, `stop_atr = 0.5`, fijos por este
  pre-registro). V = pliegues de cada celda. Celdas: 2 (MES, MNQ).
- **Criterio de rechazo en dos etapas (fijado antes de correr):**
  - *Etapa 1 — piloto en el tramo de exploración* (2019-05-06 → 2022-12-30, ya "quemado"
    por la Fase 1b; `hermes fase1 --hasta 2022-12-30`), sin veredicto de puerta. Pasa a
    la etapa 2 solo si en el OOS base de al menos un contrato: expectancy > 0 **y**
    `sharpe_trade` (media/sd de R por trade, columna del motor) ≥ 0.10. Si no, H11 queda
    NO PASA (cribada en piloto) y la confirmación sigue intacta.
  - *Etapa 2 — confirmación* (`hermes fase1 --desde 2023-01-03`, con las 120 sesiones
    previas como IS de calentamiento para que el primer OOS empiece exactamente el
    2023-01-03): puerta de Fase 1 completa, n_oos ≥ 200, expectancy > 0 neta, p_corr
    (Šidák, V = pliegues) < 0.05, en base (0.5 tick/lado) **y** estrés (1.0).
- **Muestra esperada:** ≈ 38 % de las sesiones (medido en exploración a las 15:00) →
  piloto ≈ 300 trades OOS por contrato; confirmación ≈ 350.
- **Potencia declarada antes de correr:** con ≈ 30 pliegues la puerta exige t ≈ 2.9. Con
  Sharpe/trade 0.08 (tamaño publicado) y n = 350: P(pasar) ≈ 10 %; con 0.15: ≈ 50 %.
  **NO PASA es el resultado más probable aunque el efecto exista.** Se corre igual porque
  es la única hipótesis con evidencia en futuros de índice con costos, n suficiente y
  costo relativo ≈ 0.01–0.02R.
- **Comandos (exactos):**
  `hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --estrategias momentum_cierre --hasta 2022-12-30 --out output/ronda3_piloto --no-vigente`
  y, solo si el piloto pasa,
  `hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --estrategias momentum_cierre --desde 2023-01-03 --out output/ronda3_confirmacion --no-vigente`.
- **Variantes de la sesión (a completar con la corrida):** 1 combo × pliegues por celda.
- **Lo que NO se hace:** correr H1–H6; mirar el tramo de confirmación antes del piloto;
  cambiar umbral/stop después de ver el piloto; añadir celdas.
- **Veredicto:** pendiente (piloto).

### RESULTADO Ronda 3 — etapa 1 (piloto de H11 en exploración, corrido 2026-10-08)

- **Corrida:** `output/ronda3_piloto` (código en commit `57c6b49`, árbol limpio; hash de
  datos y exclusiones en `manifiesto.json`). Comando exacto del pre-registro
  (`--estrategias momentum_cierre --hasta 2022-12-30 --no-vigente`). 15 s.
- **Tramo:** 2019-05-06 → 2022-12-30, 896 sesiones por contrato; primer OOS 2019-10-29.
  **La confirmación 2023→ no se tocó.**
- **Variantes:** 1 combinación × 25 pliegues × 2 celdas = **50** (base; el estrés no es
  búsqueda). Total de variantes de la sesión: 50. Celdas de selección: 2.

| Celda | n_oos | exp base R | exp base USD | t | p_1cola | p_corr | Sharpe/trade | exp estrés R | p_corr estrés | degr. IS→OOS | salidas | Criterio piloto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| momentum_cierre / MES | 315 | −0.0031 | +6.48 | −0.10 | 0.54 | 1.000 | −0.006 | −0.0154 | 1.000 | +0.04 | fin_dia 297, stop 18 | **NO PASA** |
| momentum_cierre / MNQ | 329 | +0.0046 | +18.53 | +0.19 | 0.42 | 1.000 | +0.011 | +0.0017 | 1.000 | −0.44 | fin_dia 320, stop 9 | **NO PASA** |

- **Criterio pre-registrado:** expectancy base > 0 **y** Sharpe/trade ≥ 0.10 en al menos
  un contrato. MNQ cumple el signo (+0.0046R) pero su Sharpe/trade es 0.011, diez veces
  por debajo del umbral; MES es negativa. **H11 queda cribada en el piloto; la etapa 2
  (confirmación) NO se corre.**
- **Lectura:** con stops de 0.5 ATR_d casi todo sale por tiempo (94–97 %), así que el
  resultado es el retorno crudo de la última media hora condicionado al movimiento del
  día: win rate 48–49 %, expectancy ≈ 0 ± 0.01R (≈ +$6 a +$19 por trade sobre un riesgo
  de $517–873). El efecto de Baltussen et al., si existe en 2019–2022 en micros, es
  menor que 0.01 σ del trade: indistinguible de cero con n ≈ 320 y muy lejos del
  Sharpe/trade ≈ 0.15 que exigiría la puerta. El costo no fue el problema (≈ 0.01–0.02R).
- **Supervivencia prop (solo informativo; nada pasó):** `prop_sizing.csv`: mejor caso
  Topstep 50K con 6 MNQ, 21.5 % de aprobar y 62 % de incumplir antes.
- **Veredicto:** **NO PASA** (cribada en piloto). H11 cerrada: era la segunda y última
  prueba de la familia "momentum de cierre" (H4 fue la primera). No habrá H13 de esa familia.
- **Variantes acumuladas del proyecto:** 5.488 (H1–H6) + 199 pruebas (Fase 1b) + 50 (H11).

---

## 2026-10-08 — Ronda 4: PRE-REGISTRO de H13 y H14 con RR fijo 1:3 (escrito ANTES de tocar datos reales)

**Origen.** Esteban (en el chat, tras el cierre de v1.2.0): "estoy buscando estrategias donde
pueda buscar un rr promedio 1:3, sigue modelando". Gasto cero. Mismo método: pre-registro,
piloto en exploración, confirmación solo si el piloto pasa.

**Lo que el RR 1:3 implica (declarado antes de correr).** Un objetivo de 3R con stop de 1R no
crea edge: cambia la forma del pago. En un paseo aleatorio P(tocar +3R antes que −1R) = 25 %;
con costo c por trade el punto de equilibrio es w* = (1 + c)/4 ≈ 28 % con c = 0.1R. H2 y H3
ya incluían rr = 3.0 en su grilla y perdieron; la exploración mide continuación ≈ 0 a 15–60
min. Por eso las dos hipótesis de esta ronda no apuestan a "momentum" genérico sino a dos
estructuras con stop natural pequeño y mecanismo propio: compresión → expansión, y soporte
de ejecución institucional en el VWAP. Prior honesto: bajo. Costo relativo: stops de 3–8 pts
MES → 0.08–0.2R (más alto que en la ronda 3; el 3R lo compensa solo si w > 28–30 %).

**Lo que se midió antes de esta entrada (solo conteos, tramo de exploración ≤ 2022-12-30):**
inside bars de 15 min entre 10:00 y 14:29: MES 2.67/día (rango medio 6.1 pts; ATR diario
medio 49.2), MNQ 2.24/día (26.5 pts; ATR_d 207). Primer regreso al VWAP tras extensión de 2σ:
≈ 0.83 por lado y día en ambos. ATR de 5 min medio: MES 5.6, MNQ 22.9.

### H13 — `compresion_15m` (inside bar de 15 min → ruptura, objetivo 3R)
- **Hipótesis:** tras un bloque de 15 min contenido dentro del rango del bloque anterior
  (compresión), la primera ruptura del rango comprimido durante el bloque siguiente recorre
  3× el riesgo antes de volver al extremo opuesto. Mecanismo: agrupamiento de volatilidad
  (compresión precede expansión; Crabel 1990, NR4/NR7) con dirección dada por el primer
  cierre fuera del rango.
- **Regla exacta:** bloques de 15 min desde 09:30 (k = 0, 1, …). Bloque k es "inside" si
  hi_k ≤ hi_{k−1} y lo_k ≥ lo_{k−1} (mismo día) y (hi_k − lo_k) ≥ 0.5 × ATR_5m (evita rangos
  de 1–2 ticks). Setup válido solo durante el bloque k+1, con k ∈ [2, 19] (señales entre
  10:00 y 14:44 ET). Señal larga: primera barra de 1 min del bloque k+1 con close > hi_k;
  corta: close < lo_k. Una señal por setup; si una barra cumple ambas, no hay señal.
  Entrada en la apertura de la barra siguiente. Stop = lo_k − 1 tick (largo) / hi_k + 1 tick
  (corto). Objetivo = cierre de señal ± 3 × (cierre − stop). `max_bars` 390 (hasta `fin_dia`).
  Sin régimen. 4 contratos, fills v1.4.
- **Grilla:** 1 combinación (`rr = 3.0`, `min_rango_atr5 = 0.5`, fijos). V = pliegues.

### H14 — `vwap_pullback` (continuación tras regreso al VWAP en día de tendencia, objetivo 3R)
- **Hipótesis:** en un día en que el precio ya se extendió más de 2σ por encima (debajo) del
  VWAP, el primer regreso que toca el VWAP y cierra del lado de la tendencia continúa 3× el
  riesgo antes de perder el mínimo (máximo) del regreso. Mecanismo: ejecución institucional
  referenciada al VWAP (algoritmos VWAP compran bajo el VWAP en días alcistas), que lo
  convierte en soporte/resistencia dinámico. Es continuación, no reversión: lo opuesto de
  H1/H6 (que entraban contra la extensión).
- **Regla exacta:** largo en la barra i (10:00–14:30 ET) si (a) alguna barra previa del mismo
  día cerró por encima de vwap + 2σ, (b) low_i ≤ vwap_i y close_i > vwap_i, (c) riesgo =
  close_i − stop ≥ 0.25 × ATR_5m con stop = min(low_{i−2..i}) − 0.1 × ATR_5m. Corto simétrico
  con vwap − 2σ, high_i ≥ vwap_i, close_i < vwap_i, stop = max(high_{i−2..i}) + 0.1 × ATR_5m.
  Primera señal por lado y día. Objetivo = close ± 3 × riesgo. `max_bars` 390 (`fin_dia`).
  Sin régimen. 4 contratos, fills v1.4.
- **Grilla:** 1 combinación (`rr = 3.0`, `buffer_atr5 = 0.1`, `min_riesgo_atr5 = 0.25`, fijos).

### Criterio de rechazo (fijado antes de correr; igual para H13 y H14, por separado)
- *Etapa 1 — piloto en exploración* (`--hasta 2022-12-30`, 2019-05-06 → 2022-12-30), sin
  veredicto de puerta. Una hipótesis pasa a la etapa 2 solo si en el OOS base de al menos
  un contrato: expectancy > 0 **y** `sharpe_trade` ≥ 0.10. (Con pago 3:1, un win rate del
  30 % da expectancy ≈ +0.2R y Sharpe/trade ≈ 0.11: el umbral exige exactamente una
  estrategia 3:1 "decente".) Si no, queda NO PASA (cribada en piloto).
- *Etapa 2 — confirmación* (`--desde 2023-01-03`): puerta de Fase 1 completa en base y estrés.
- **Potencia declarada:** con n ≈ 500–900 y V ≈ 26 pliegues, un Sharpe/trade real de 0.11
  pasaría la puerta ≈ 30–60 % de las veces; uno de 0.05, < 10 %.
- **Muestra esperada en el piloto:** H13 ≈ 600–900 trades OOS por contrato (una posición a la
  vez limita); H14 ≈ 500–700.
- **Comandos exactos:**
  `hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --estrategias compresion_15m vwap_pullback --hasta 2022-12-30 --out output/ronda4_piloto --no-vigente`
  y, por cada hipótesis que pase el piloto,
  `hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --estrategias <la que pasó> --desde 2023-01-03 --out output/ronda4_confirmacion --no-vigente`.
- **Celdas:** 4 (2 estrategias × 2 contratos). **Variantes:** 1 combo × pliegues × 4 celdas
  (≈ 100). Se completa con la corrida.
- **Lo que NO se hace:** grilla de rr (3 es la hipótesis de Esteban, no un parámetro a
  buscar); afinar buffers tras ver el piloto; correr H1–H6, H11; mirar 2023→ antes del piloto.
- **Veredicto:** pendiente (piloto).

### RESULTADO Ronda 4 — piloto de H13 y H14 (RR 1:3) en exploración (corrido 2026-10-08)

- **Corrida:** `output/ronda4_piloto` (código en commit `8e5efcc`, árbol limpio; manifiesto con hash
  de datos). Comando exacto del pre-registro. 16 s. Tramo 2019-05-06 → 2022-12-30 (896 sesiones por
  contrato; primer OOS 2019-10-29). **La confirmación 2023→ no se tocó.**
- **Variantes:** 1 combinación × 25 pliegues × 4 celdas = **100** (base). Celdas de selección: 4.

| Celda | n_oos | exp base R | exp USD | win | t | p_1cola | Sharpe/trade | exp estrés R | objetivo tocado | stop | R realizado en objetivo (mediana) | Criterio piloto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| compresion_15m / MES | 1090 | −0.160 | −18.1 | 28.0 % | −3.41 | 0.9997 | −0.103 | −0.203 | 15.5 % | 69.4 % | 2.93 | **NO PASA** |
| compresion_15m / MNQ | 964 | −0.023 | +7.6 | 31.6 % | −0.46 | 0.68 | −0.015 | −0.033 | 16.0 % | 64.9 % | 2.97 | **NO PASA** |
| vwap_pullback / MES | 788 | −0.211 | −12.5 | 24.9 % | −3.56 | 0.9998 | −0.127 | −0.288 | 23.0 % | 74.4 % | 2.82 | **NO PASA** |
| vwap_pullback / MNQ | 780 | +0.053 | +11.8 | 28.7 % | +0.84 | 0.20 | +0.030 | +0.036 | 25.9 % | 70.6 % | 2.93 | **NO PASA** |

- **Criterio pre-registrado:** expectancy base > 0 **y** Sharpe/trade ≥ 0.10 en algún contrato, por
  hipótesis. H13: negativa en ambos. H14: MNQ positiva (+0.053R) pero Sharpe/trade 0.030, tres veces
  por debajo del umbral; MES claramente negativa (t = −3.6). **Ninguna pasa a la etapa 2.**
- **Lectura:** la tasa a la que se toca el objetivo de 3R (15–26 %) es la que predice un paseo
  aleatorio con "stop primero" (≤ 25 %): ninguna de las dos estructuras aporta dirección. En MES
  ambas pierden de forma sistemática (t ≈ −3.5): los stops de 6–8 puntos se barren antes de que el
  precio recorra 18–25. En MNQ el mismo diseño queda en ≈ 0 ± costos. El RR 1:3 hizo exactamente lo
  que se declaró antes de correr: cambió la forma del pago (win rate 25–32 %, pagos de ≈ 2.9R), no
  creó edge. El riesgo medio por trade con 4 contratos fue $118–291.
- **Supervivencia prop (solo informativo):** vwap_pullback/MNQ aparece en `prop_sizing.csv`
  (expectancy > 0) sin que nada haya pasado la puerta.
- **Veredicto:** H13 y H14 **NO PASAN** (cribadas en piloto). Cerradas.
- **Variantes acumuladas del proyecto:** 5.488 (H1–H6) + 199 (Fase 1b) + 50 (H11) + 100 (H13–H14).

## 2026-10-26 — PRE-REGISTRO Fase 1c: ¿hay sitio para alta frecuencia? (escrito ANTES de correr)

**Motivo.** Esteban pide "realizar el research para hacerlo de alta frecuencia". Hermes
no tiene datos de tick ni ruta de ejecución sub-minuto (el agente corre un ciclo por
barra de 1 min contra MT5; el servidor demo son CFD con spread de 0,3–0,9 pts). Lo que
sí se puede responder con lo que hay, a costo cero y sin tocar el holdout, es si existe
predictibilidad explotable a 1–5 minutos neta de costos. La Fase 1b ya midió la
autocorrelación cruda a 1 min: MNQ ρ₁ = +0,027 (t 15,8), continuación +0,51 ticks brutos
vs. 3,48 ticks de costo RT → neto −2,97; MES ρ₁ = +0,008, +0,005 ticks. Esta ronda mira
si al CONDICIONAR (tamaño de barra, volumen, hora, régimen) alguna celda supera el costo.

- **Datos:** MES y MNQ 1 min, RTH, tramo de exploración 2019-05-06 → 2022-12-30. El
  tramo de confirmación 2023 → no se toca.
- **Costos:** los del motor: comisión 1,24 USD RT + 0,5 tick por lado → MES 1,99 ticks RT,
  MNQ 3,48 ticks RT (1 contrato). Se reporta además el costo del proxy CFD de la cuenta
  actual (spread US500 0,30 pts ≈ 1,2 ticks; USTEC 0,9 pts ≈ 3,6 ticks) como referencia.
- **Lista cerrada de pruebas (`hermes explorar --hf`, `hermes/exploracion_hf.py`):**
  continuación operable a horizonte h ∈ {1, 2, 3, 5} barras (entrada al cierre de la
  barra t en la dirección de su retorno, salida al cierre de t+h, eventos no solapados),
  condicionada a 9 estados: incondicional; |r_t| ≥ 2σ y ≥ 3σ (σ = desviación móvil de 60
  barras, rezagada); volumen relativo ≥ 2; primeros 30 min; últimos 30 min; régimen
  tendencia / rango / expansión (clasificador por reglas). 4 × 9 × 2 contratos = **72 pruebas**.
  Signo negativo = reversión (también operable, con la misma lectura). Más un bloque
  descriptivo sin pruebas: distribución del |retorno| a 1 min en ticks y la tasa de acierto
  mínima p* = ½ + costo/(2k) que exige un objetivo/stop simétrico de k ticks.
- **Criterio (mismo que Fase 1b):** candidata si |t| ≥ 3,5 (clúster por día) **y** efecto
  neto ≥ +1 tick por operación tras el costo RT. Si hay candidata, se pre-registra un piloto
  (H15) con criterio de rechazo antes de correrlo. Si no la hay, el resultado es final:
  **no hay alta frecuencia viable con barras de 1 min y costos de participante tomador**, y
  cualquier HF de verdad requeriría datos de tick (vista previa de costo Databento, sin
  comprar), colocación y una ruta de ejecución que Hermes no tiene.
- **Lo que NO se hace:** mirar 2023 →; comprar datos; ajustar umbrales después de ver la tabla.

### Resultado Fase 1c (corrido 2026-10-26, `output/exploracion_hf`, 72 pruebas, 896 días por contrato)

- **Candidatas: 0.** Ninguna celda cumple |t| ≥ 3,5 **y** neto ≥ +1 tick.
- **Lo más significativo (y por qué no sirve):** MNQ continuación incondicional a 1 min
  +0,52 ticks brutos (t 9,9; n 338.362) → neto **−2,96** ticks; MNQ con barra ≥ 2σ a 1 min +1,77
  ticks (t 6,4) → neto −1,72; MNQ primeros 30 min a 1 min +1,59 (t 5,7) → neto −1,89. En MES la
  señal a 1 min es nula (+0,005 ticks) y a 2–5 min hay reversión pequeña (−0,08 a −0,15 ticks,
  t −4 a −5) que tampoco cubre el costo. La predictibilidad existe y es estadísticamente clara,
  pero es **7 veces menor que el costo** de un participante tomador.
- **Lo mejor neto (y por qué no sirve):** MNQ primeros 30 min a 5 min: +3,77 brutos, neto **+0,29**
  ticks, t 2,6 (n 5.371): ni significativo ni ≥ 1 tick. Es además la misma familia que H2/H5
  (apertura), ya cribada.
- **Descriptivo:** |retorno 1 min| mediana 3 ticks (MES) / 12 ticks (MNQ); p90 11 / 44. Costo RT
  futuro 1,99 / 3,48 ticks; spread del proxy CFD de la cuenta actual 1,2 / 3,6 ticks (solo el
  spread, sin comisión). Tasa de acierto mínima con objetivo/stop simétrico: MES k=4 ticks 75 %,
  k=8 62 %, k=16 56 %; MNQ k=8 72 %, k=16 61 %. Ninguna celda del scan se acerca a eso.
- **Lead-lag a 1 min (Fase 1b, ítem 6, ya archivado):** MES→MNQ k=+1 ρ 0,021 (t 12,6); operable:
  MNQ en la dirección del retorno previo de MES +0,42 ticks brutos vs. 3,48 de costo. Mismo patrón.
- **Datos de tick (vista previa Databento, gratis, nada comprado):** MES trades 2022: US$139,76
  (5,4 GB); MES trades 2019-05→2022-12: US$313,02 (12 GB); MNQ trades 2022: US$244,21; tbbo MES
  2022: US$232,94; mbp-1 MES 2022: US$293,02 (175 GB); mbp-1 MES 2019→2022: US$678,13 (405 GB).
- **Veredicto: final.** No hay alta frecuencia viable con barras de 1 min y costos de tomador, ni
  en futuros micro ni, peor, en los CFD de la demo (spread ≥ costo del futuro). La microestructura
  que un HFT captura (0,5 ticks por barra en MNQ) solo es rentable con rebates de maker, cola de
  prioridad y latencia de microsegundos: nada de eso existe en la ruta Databento-1m → Hermes → MT5
  (un ciclo por minuto, mercado contra spread). **Hermes NO recomienda comprar datos de tick** para
  perseguirlo: el costo (US$140–680) compraría una medición más fina del mismo hueco de 3 ticks,
  no una forma de cerrarlo.
- **Variantes acumuladas del proyecto:** 5.488 (H1–H6) + 199 (Fase 1b) + 50 (H11) + 100 (H13–H14) + 72 (Fase 1c).

## 2026-10-26 — PRE-REGISTRO Fase 1d: sesiones de Globex (mapa de calor y pilotos; escrito ANTES de correr)

**Motivo.** Esteban pide "un mapa de calor de los movimientos en las diferentes sesiones y el
backtesting en sesión de NY, asiática y de Londres". Los datos descargados cubren todo Globex
(18:00 → 17:00 ET, ≈ 1.131 barras/día); hasta ahora todo se midió solo en RTH de NY.

- **Sesiones (hora ET):** Asia 18:00 → 02:59 (abre Tokio 19:00), Londres 03:00 → 09:29, NY 09:30 → 15:59.
- **Datos:** MES y MNQ 1 min, tramo de exploración 2019-05-06 → 2022-12-30. Confirmación 2023 → intocable.
- **Mapa de calor (descriptivo, sin pruebas de hipótesis; `hermes sesiones`):** por hora ET × día de la
  semana y por sesión: |retorno 1 min| medio en ticks, rango medio por barra, volumen medio, retorno
  medio con signo (ticks) y su t por clúster de día, barras con |retorno| > costo RT. PNG + CSV en
  `output/sesiones/`. Sirve para saber dónde hay movimiento relativo al costo; no para elegir
  estrategias a mano (eso sería búsqueda múltiple).
- **Pilotos por sesión (`hermes fase1 --sesion londres|asia --hasta 2022-12-30 --rapido --no-vigente`):**
  el reloj se desplaza para que la sesión empiece a las 09:30 (lo que asumen las ventanas de las
  estrategias) y toda la sesión queda en una fecha. Estrategias con ventanas relativas a la apertura:
  `vwap_reversion`, `opening_range`, `liquidity_sweep`, `opening_range_5m` (clasificador por reglas;
  gmm omitido). 4 estrategias × 2 contratos × 2 sesiones = **16 celdas**; variantes = grilla × pliegues
  del motor (se registran). Walk-forward IS 120 / OOS 30, costos del motor (0,5 y 1,0 tick/lado).
- **Criterio de rechazo (mismo de los pilotos anteriores, fijado antes de correr):** NO PASA si
  expectancy OOS ≤ 0 en base o estrés, o Sharpe/trade < 0,10, o n_oos < 200. Solo una celda que
  pase el piloto se pre-registra para confirmación 2023 →; y para operarse en vivo requeriría
  además soporte de sesión en el agente (hoy opera RTH de NY) y una entrada de reglas.
- **Lo que se espera (dicho antes de ver nada):** Asia tiene rangos pequeños frente al costo
  (lección 37) → casi seguro NO PASA; Londres es la única con volumen comparable. Si todo falla,
  es un resultado final para estas familias en estas sesiones.
- **Lo que NO se hace:** mirar 2023 →; elegir celdas por el mapa de calor; relajar el criterio.

## 2026-10-26 — PRE-REGISTRO automático (hermes mejorar): mutaciones de grilla, lote de 11 (24 variantes)

Generadas por `hermes/autoinvestigacion.py` ANTES de correr. Piloto sobre el tramo de exploración (≤ 2022-12-30),
walk-forward IS 120 / OOS 30, costos del motor, clasificador por reglas. Criterio de rechazo: NO PASA si expectancy
OOS ≤ 0 en base o estrés, o n_oos < 200, o p corregido ≥ 0,05 (la puerta). Una mutación que pase el piloto se
pre-registra para confirmación 2023 →; nada se aplica en vivo sin pasar la puerta y sin entrada de reglas.

- mutación: liquidity_sweep atr_stop=0.5 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep atr_stop=2.0 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep rr=1.5 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep rr=3.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range atr_stop=0.5 (grilla base 6 combos; esta: 3)
- mutación: opening_range atr_stop=2.0 (grilla base 6 combos; esta: 3)
- mutación: opening_range rr=1.0 (grilla base 6 combos; esta: 2)
- mutación: opening_range rr=3.5 (grilla base 6 combos; esta: 2)
- mutación: opening_range_5m atr_stop=0.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range_5m atr_stop=2.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range_5m rr=1.0 (grilla base 4 combos; esta: 2)

### Resultado del lote automático 2026-10-26 (`C:\Users\Fernando Sacristan\Desktop\Hernes\hermes-repo\output\mejora\2026-10-26\piloto`): 0 de 6 celdas PASAN; mejor: {'estrategia': 'liquidity_sweep', 'contrato': 'MNQ', 'n_oos': 185, 'exp_R_base': 0.04354025357193044, 'exp_R_estres': 0.024544281896458426, 'p_corr_base': 0.9999999997027151, 'veredicto': 'NO PASA'}

### Resultado Fase 1d (corrido 2026-10-26; `output/sesiones`, `output/sesion_londres_piloto`, `output/sesion_asia_piloto`)

**Mapa de calor (exploración 2019-05 → 2022-12, Globex completo):**

| Contrato | Sesión | |ret 1 min| medio (ticks) | rango/barra (ticks) | volumen medio | share volumen | rango de sesión (ticks) | barras con |ret| > costo |
|---|---|---|---|---|---|---|---|
| MES | NY | 4,66 | 9,33 | 1.707 | 77 % | 186 | 70 % |
| MES | Londres | 2,77 | 5,24 | 271 | 12 % | 111 | 55 % |
| MES | Asia | 2,08 | 3,83 | 143 | 9 % | 96 | 45 % |
| MNQ | NY | 19,0 | 38,5 | 1.546 | 72 % | 782 | 81 % |
| MNQ | Londres | 10,3 | 20,2 | 344 | 16 % | 424 | 69 % |
| MNQ | Asia | 7,5 | 14,3 | 165 | 11 % | 362 | 58 % |

NY concentra tres cuartos del volumen y el doble de movimiento por barra que Londres; Asia mueve
la mitad que Londres con una décima del volumen de NY. El retorno medio con signo es ≈ 0 en todas
(MNQ Asia +0,037 ticks, t 2,2: no operable). PNG por hora × día en `output/sesiones/`.

**Pilotos por sesión (16 celdas, 1.200 variantes, clasificador por reglas, reloj desplazado a 09:30):**

| Sesión | Celda | n_oos | exp base | exp estrés | p corr | Veredicto |
|---|---|---|---|---|---|---|
| Londres | opening_range_5m / MNQ | 500 | +0,015R | +0,003R | 1,00 | NO PASA |
| Londres | opening_range_5m / MES | 497 | +0,018R | −0,025R | 1,00 | NO PASA |
| Londres | vwap_reversion / MES | 784 | −0,354R | −0,506R | 1,00 | NO PASA |
| Londres | opening_range / MNQ | 631 | −0,137R | −0,164R | 1,00 | NO PASA |
| Asia | opening_range_5m / MNQ | 435 | +0,019R | +0,020R | 1,00 | NO PASA |
| Asia | vwap_reversion / MES | 1.017 | −0,488R | −0,699R | 1,00 | NO PASA |
| Asia | opening_range / MES | 587 | −0,472R | −0,663R | 1,00 | NO PASA |
| (resto) | liquidity_sweep en ambas sesiones | 0–28 | — | — | — | NO PASA (sin barridos: n < 200) |

- **Candidatas al criterio de piloto: 0.** Lo mejor es opening_range_5m en MNQ (+0,02R en ambas
  sesiones, p = 1): sub-tick. Las familias de reversión y ruptura pierden más fuera de NY que dentro
  (−0,35 a −0,49R en MES): menos movimiento por barra con el mismo costo (lección 37).
- **Veredicto: final** para estas cuatro familias en Londres y Asia. No se pre-registra confirmación
  ni se añade soporte de sesión al agente (seguiría operando RTH de NY).
- **Variantes acumuladas del proyecto:** 5.488 + 199 + 50 + 100 + 72 + 1.200 (Fase 1d) = **7.109**.

## 2026-10-26 — PRE-REGISTRO automático (hermes mejorar): mutaciones de grilla, lote de 11 (24 variantes)

Generadas por `hermes/autoinvestigacion.py` ANTES de correr. Piloto sobre el tramo de exploración (≤ 2022-12-30),
walk-forward IS 120 / OOS 30, costos del motor, clasificador por reglas. Criterio de rechazo: NO PASA si expectancy
OOS ≤ 0 en base o estrés, o n_oos < 200, o p corregido ≥ 0,05 (la puerta). Una mutación que pase el piloto se
pre-registra para confirmación 2023 →; nada se aplica en vivo sin pasar la puerta y sin entrada de reglas.

- mutación: liquidity_sweep atr_stop=0.5 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep atr_stop=2.0 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep rr=1.5 (grilla base 4 combos; esta: 2)
- mutación: liquidity_sweep rr=3.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range atr_stop=0.5 (grilla base 6 combos; esta: 3)
- mutación: opening_range atr_stop=2.0 (grilla base 6 combos; esta: 3)
- mutación: opening_range rr=1.0 (grilla base 6 combos; esta: 2)
- mutación: opening_range rr=3.5 (grilla base 6 combos; esta: 2)
- mutación: opening_range_5m atr_stop=0.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range_5m atr_stop=2.5 (grilla base 4 combos; esta: 2)
- mutación: opening_range_5m rr=1.0 (grilla base 4 combos; esta: 2)

### Resultado del lote automático 2026-10-26 (`C:\Users\Fernando Sacristan\Desktop\Hernes\hermes-repo\output\mejora\2026-10-26\piloto`): 0 de 6 celdas PASAN; mejor: {'estrategia': 'liquidity_sweep', 'contrato': 'MNQ', 'n_oos': 185, 'exp_R_base': 0.04354025357193044, 'exp_R_estres': 0.024544281896458426, 'p_corr_base': 0.9999999997027151, 'veredicto': 'NO PASA'}

## 2026-10-27 — PRE-REGISTRO Fase 2 multiactivo: Nasdaq, S&P 500, oro y EUR/USD en 15 min (escrito ANTES de correr)

Pedido de Esteban (2026-10-27): un bot con ventaja estadística por instrumento (Nasdaq, S&P 500, oro,
euro-dólar), con mapa de calor de movimientos grandes por sesión. Escrito después de los mapas
descriptivos (`output/multiactivo/mapas/`, solo tramo de exploración) y ANTES de cualquier backtest.

**Datos y partición** (`hermes/multiactivo/datos.py`, nada comprado):
- NQ, ES: exploración = futuros MNQ/MES (Databento) agregados a 15 min, 2019-05-06 → 2022-12-30.
  Holdout = CFD del broker (USTEC.f, US500.f) 2023-01-03 → 2026-10-27. Respeta la partición fija del
  proyecto: 2023→ solo se abre para hipótesis pre-registradas que pasen su piloto.
- XAU, EUR: CFD del broker (XAUUSD, EURUSD) M15. Exploración 2022-08-15 / 2022-10-31 → 2025-06-30.
  Holdout 2025-07-01 → 2026-10-27, intocable hasta el piloto.
- Hora del servidor = NY + 7 h todo el año (verificado con la pausa diaria). Todas las horas son ET.

**Costos:** spread mediano del CFD por hora ET (tabla de todo el CFD: es costo, no retorno).
Base = 1,2 × spread por operación; estrés = 2,0 × spread. Entrada a la apertura de la barra siguiente
a la señal. Si stop y objetivo caen en la misma barra, cuenta el stop.

**Hipótesis (31 variantes en total, V = 31 para Šidák en exploración):**
- **H16 Ruptura del rango asiático** (NQ, ES, XAU, EUR). Rango = máximo y mínimo de las barras
  18:00 → 02:45. Entre 03:00 y 07:45, la primera barra que cierra fuera del rango entra a favor.
  Stop en el punto medio del rango, objetivo rr × riesgo con rr ∈ {1,0; 2,0}, salida por tiempo al
  cierre de la barra 10:45. Una operación por día. 8 variantes.
- **H17 Momentum intradía de NY** (Gao, Han, Li y Zhou 2018) (NQ, ES). Signo del retorno entre el
  cierre de la barra 15:45 del día anterior y el cierre de la barra 09:45. Entrada a favor a la
  apertura de la barra 15:00 o 15:30 (2 variantes), salida al cierre de la barra 15:30. Stop
  protector a 2 × ATR(14) de 15 min, que define 1 R. 4 variantes.
- **H18 Ruptura del rango de apertura de NY** (NQ, ES, XAU, EUR). Rango = barra 09:30. Entre 09:45 y
  11:30, la primera barra que cierra fuera entra a favor. Stop al otro lado del rango, rr ∈ {1,5; 2,0},
  salida al cierre de la barra 15:30. Una por día. 8 variantes.
- **H19 Reversión de movimientos grandes en Asia y Londres** (NQ, ES, XAU, EUR), inspirada en el mapa
  (tras un movimiento grande, < 50 % sigue la hora siguiente). Barra con movimiento normalizado ≥ p90
  (umbral expansivo, solo pasado) entre 19:00 y 07:45 → entrada en contra. Stop a 1 × el tamaño de
  la barra, objetivo 1 R, salida por tiempo tras k barras con k ∈ {4; 8}. Una posición a la vez.
  8 variantes.
- **H20 Deriva de Asia** (NQ, ES, XAU). Largo a la apertura de la barra 18:15 (domingo a jueves),
  salida al cierre de la barra 02:30. Stop 3 × ATR(14). 3 variantes.

**Métrica:** R neto por operación (pnl en puntos − costo) / riesgo inicial en puntos. p = t de una
cola sobre la media de R > 0.

**Piloto (exploración) → pasa a holdout si:** n ≥ 100, expectancy > 0 en base Y estrés, y p sin
corregir < 0,05. Se reporta también el p con Šidák sobre las 31 variantes.

**Confirmación (holdout) = la puerta:** n ≥ 200, expectancy > 0 neta en base Y estrés, y p corregido
por Šidák sobre el número de candidatas llevadas al holdout < 0,05. Solo lo que pase aquí es "bot con
ventaja estadística". Si nada pasa, el resultado es válido y final (regla 5); lo mejor puede correr en
modo tubería, etiquetado como no-edge.

**Variantes acumuladas del proyecto antes de esta fase:** 7.109 + lotes automáticos.

### Resultado Fase 2 ronda 1 (corrido 2026-10-27, `output/multiactivo/fase2/`, 31 variantes)

- **Candidatas al piloto: 0 de 31.** Ninguna tiene expectancy > 0 en base y estrés con p < 0,05 en la
  exploración. El holdout NO se abrió. Veredicto final para H16–H20.
- Mejores: H18 (ruptura de apertura NY) en NQ con rr 2,0: +0,030 R base, +0,007 R estrés, p = 0,19
  (n = 883); H20 (deriva de Asia) en XAU: +0,035 R base, −0,002 R estrés, p = 0,23 (n = 740).
- **Diagnóstico:** hay ventaja bruta en H18 (+0,05 a +0,10 R antes de costos en los cuatro) y en H20
  (+0,03 a +0,09 R), pero el spread del CFD cuesta 0,03–0,10 R por operación a 15 minutos y se la
  come. H16 (rango asiático), H17 (momentum de NY) y H19 (reversión de grandes) no tienen ventaja ni
  en bruto. Lección: a este horizonte el costo domina; hay que buscar donde el movimiento por
  operación sea muchas veces el spread.
- **Variantes acumuladas del proyecto:** 7.109 + lotes automáticos + 31 = 7.140 + lotes automáticos.

## 2026-10-27 — PRE-REGISTRO Fase 2 ronda 2: horizonte diario (escrito ANTES de correr)

Motivo: la ronda 1 mostró que a 15 min el spread se come la ventaja bruta. En horizonte diario el
movimiento por operación es ~10–20 veces mayor y el mismo spread pesa una fracción.

**Datos** (`hermes/multiactivo/diario.py`): cierre diario a las 16:00 ET (última barra antes de las
16:00). NQ, ES: exploración = futuros MNQ/MES 2019-05 → 2022-12-30; holdout = CFD H1 del broker
2023-01-03 → hoy. XAU: CFD H1 2019-12 → 2025-06-30 / holdout 2025-07-01 → hoy. EUR: CFD H1 2008-09 →
2025-06-30 / holdout 2025-07-01 → hoy.

**Costos:** medio spread por lado (spread mediano de la hora 15:00 ET), base × 1,2 y estrés × 2,0.
Swap por noche con las tasas actuales del broker (XAU largo −0,61 USD/oz y corto +0,23; EUR largo
−0,72 pips y corto +0,18; triple el miércoles; índices sin swap), estrés × 1,5 en contra. 1 R = ATR(20)
diario en la señal.

**Hipótesis (12 variantes, V = 12):**
- **H21 Momentum de serie de tiempo** (Moskowitz, Ooi y Pedersen 2012) (NQ, ES, XAU, EUR). Posición =
  signo de (cierre hoy − cierre hace L días), L ∈ {20; 60}, revisada cada cierre, mantenida al día
  siguiente. Unidad de prueba: R diario = (pnl − costos + swap) / ATR(20). 8 variantes.
- **H22 Retroceso con RSI(2) en tendencia** (Connors y Alvarez 2009) (NQ, ES). Largo al cierre si
  RSI(2) < u y cierre > media de 200 días, con u ∈ {5; 10}; salida al cierre en que cierre > media de
  5 días o a los 10 días. Sin stop. R por operación = (pnl − costos) / ATR(20). 4 variantes.

**Piloto y puerta:** los mismos de la ronda 1. Piloto: n ≥ 100, expectancy > 0 base y estrés,
p < 0,05 sin corregir; se reporta Šidák sobre 12. Confirmación en el holdout: n ≥ 200, expectancy > 0
base y estrés, p con Šidák sobre las candidatas < 0,05. Para H21, n cuenta días con posición.

### Resultado Fase 2 ronda 2 (corrido 2026-10-27, `output/multiactivo/fase2_diario/`, 12 variantes)

| Hip. | Inst. | Parámetros | n | Exp base (R) | Exp estrés (R) | p |
|---|---|---|---|---|---|---|
| H21 | NQ | {'L': 20} | 930 | +0.0266 | +0.0262 | 0.124 |
| H21 | NQ | {'L': 60} | 891 | +0.0114 | +0.0112 | 0.315 |
| H21 | ES | {'L': 20} | 931 | +0.0107 | +0.0098 | 0.327 |
| H21 | ES | {'L': 60} | 891 | +0.0094 | +0.0091 | 0.351 |
| H21 | XAU | {'L': 20} | 1402 | -0.0133 | -0.0237 | 0.763 |
| H21 | XAU | {'L': 60} | 1362 | +0.0049 | -0.0051 | 0.395 |
| H21 | EUR | {'L': 20} | 1403 | -0.0006 | -0.0050 | 0.514 |
| H21 | EUR | {'L': 60} | 1362 | +0.0017 | -0.0023 | 0.463 |
| H22 | NQ | {'u': 5} | 11 | +0.4384 | +0.4316 | 0.126 |
| H22 | NQ | {'u': 10} | 19 | +0.3267 | +0.3199 | 0.130 |
| H22 | ES | {'u': 5} | 13 | +0.5958 | +0.5834 | 0.119 |
| H22 | ES | {'u': 10} | 18 | +0.1883 | +0.1757 | 0.342 |

- **Candidatas al piloto: 0 de 12.** El holdout NO se abrió. Veredicto final para H21–H22.
- H21 (momentum diario) es positivo en NQ y ES en base y estrés (+0,009 a +0,027 R por día) pero sin
  significancia (p ≥ 0,12): con ~900 días no hay potencia para un efecto de ese tamaño.
- H22 (RSI(2)) tiene solo 11–19 operaciones en la exploración (la media de 200 días consume un año):
  no se puede concluir; no pasa por n.
- Dato de calidad: el H1 de EURUSD del broker antes de 2020 trae una barra por día; se descartó
  (exploración EUR = 2020-01 → 2025-06).
- **Variantes acumuladas del proyecto:** 7.140 + 12 = **7.152** + lotes automáticos.
- **Conclusión de la Fase 2 (43 variantes, 4 instrumentos, 2 horizontes):** ningún bot con ventaja
  estadística demostrada. No se lanza una tercera ronda para "encontrar algo": sería búsqueda hasta
  que salga (regla 5). Lo que sigue: medir en demo con la tubería de bots y que Hermes gestione.

## 2026-10-28 — PRE-REGISTRO Fase 3: noticias de impacto alto y medio (escrito ANTES de leer precios)

**Pedido de Esteban (2026-10-28):** backtesting e investigación profunda de cómo se comportan NQ, ES, XAU y EUR
con noticias de impacto alto y medio, para que los bots usen esa información. **No es la "tercera ronda" que la
Fase 2 descartó:** es una familia nueva con un mecanismo distinto, sacado de la literatura (en un día de dato el
rango es mayor y el mismo spread pesa menos en R; la reacción se absorbe en minutos y luego queda volatilidad).
Las hipótesis salen de `references/conocimiento/hipotesis_propuestas.md` (síntesis de la investigación con
fuentes, fase A de v2.1), escrita sin leer precios: el estudio de eventos de la fase A no llegó a correr. Antes
de esta entrada solo se contaron eventos del calendario (sin precios).

**Datos y partición** (las de la Fase 2, `hermes/multiactivo/datos.py`, nada comprado):
- NQ, ES: exploración = futuros MNQ/MES de 1 minuto (y agregados a 15 min), 2019-05-06 → 2022-12-30. Holdout = CFD
  USTEC.f / US500.f M15 del bróker, 2023-01-03 → 2026-10-27.
- XAU: exploración CFD M15 2022-08-15 → 2025-06-30. EUR: 2022-10-31 → 2025-06-30. Holdout 2025-07-01 → 2026-10-27.
- Calendario: `datos/calendario/eventos_macro.csv` (1.723 eventos 2019–2026, fuentes oficiales). Impacto alto =
  CPI, NFP, FOMC, FOMC_PC, ECB, ECB_PC; medio = el resto (RETAIL, PPI, PCE, GDP_ADV, ISM_MFG, ISM_SRV, JOLTS,
  UMICH, CLAIMS, FOMC_MIN, EZ_HICP). Las filas con nota "no programada" se excluyen de todo.
- Costos: los de la Fase 2. Base 1,2 × spread de la barra de entrada, estrés 2,0 ×. En los futuros, spread =
  mediana del CFD por hora ET.

**Descriptivo (sin veredicto, no son variantes, SOLO exploración):**
- **E1 Estudio de eventos** por código × instrumento (contrato C.3 de la especificación v2.1):
  - n y |movimiento| % a 15 y 60 min (p50, p80, p90) contra la misma hora en días sin evento de EE. UU.
    (ni alto ni medio) a esa hora.
  - Cocientes, persistencia P(signo 15→60 = signo 0→15) con intervalo de Wilson, rango del día con y sin evento,
    spread de la barra del evento contra el normal (CFD) y deriva previa (signo de −30→0 igual al de 0→15).
  - Además, alto contra medio agrupados por instrumento.
- **E2 Mapas de calor** (contrato C.4): evento × franja de 15 min, y minuto a minuto de −30 a +120 en NQ y ES.
- **E3 Bots en días de evento:** R de las operaciones archivadas de cada bot (`ops_exploracion_*`) en días de dato
  alto, medio y sin dato, con IC.
- Uso: conocimiento del cerebro y pronósticos que se califican solos. Nunca regla de entrada por sí solo.

**Pruebas con veredicto:**
- **H23 (HP-1, riesgo) — H18 abierta al FOMC.** Operaciones H18 rr 2,0 de NQ, ES y EUR todavía abiertas al cierre
  de la barra 13:30 (13:45 ET).
  - Medida: ΔR_post = R bruto final − R a mercado a las 13:45.
  - Contraste: días de FOMC programado (14:00) contra el resto.
  - Afirmación: la dispersión de ΔR_post es mayor el día de FOMC. Brown-Forsythe de una cola sobre las
    desviaciones absolutas a la mediana, agrupando los tres bots, p < 0,05, **y** razón de desviaciones ≥ 1,5.
  - Si se confirma en exploración, se repite igual en el holdout.
  - **Decisión fijada ahora:** si se confirma en los dos, se propone (entrada en `rules-changed.md`) que H18
    cierre a las 13:45 los días de FOMC. Si no, nada cambia.
  - No es ventaja: no suma variantes.
- **H24 (HP-2, ejecución) — retrasar la entrada de las 10:00 en días de dato a las 10:00.**
  - Alcance: MNQ y MES de 1 minuto. Entradas H18 rr 2,0 a las 10:00:00 en días con ISM_MFG, ISM_SRV, JOLTS, UMICH
    o PCE a las 10:00.
  - Medida: ΔR = R(entrar a la apertura del minuto 10:02) − R(10:00), con la misma señal, stop y objetivo. Si
    stop u objetivo se tocan antes de las 10:02, la retrasada vale 0.
  - Equivalencia TOST ±0,03 R (α 5 %), por contrato. Control: lo mismo en días sin dato a las 10:00.
  - Resultado: equivalente, distinto o inconcluso. Si es inconcluso, no se cambia nada.
- **H25 (HP-3, descriptiva con prueba) — deriva previa al dato de las 10:00.**
  - Alcance: MNQ y MES de 1 minuto, días con ISM_MFG o ISM_SRV.
  - Afirmación: el signo de 09:30→09:59 coincide con el de 10:00→10:05 en más del 50 % de los días.
  - Prueba: binomial de una cola por contrato, Šidák sobre 2.
  - Solo conocimiento.
- **H26 (HP-5, ventaja) — H18 rr 2,0 solo en días con CPI, NFP, RETAIL o GDP_ADV a las 08:30** (NQ, ES; 2 celdas).
  - Precondición: el rango de la barra 09:30 esos días es ≥ 1,25 × la mediana de los días sin evento de EE. UU.
    entre 08:00 y 10:30, y el costo en R es ≥ 20 % menor (Mann-Whitney de una cola, p < 0,05). Si falla, no se
    corre el backtest de ese contrato.
  - n esperado: ≈ 140 en exploración y ≈ 145 en holdout. **No puede pasar la puerta hoy (n < 200).** Si pasa el
    piloto queda como candidata en espera.
- **H27 (ventaja, nueva) — continuación de la reacción a datos de EE. UU.** (NQ, ES, XAU, EUR; 4 celdas).
  - Unidad: (fecha, t0) con t0 ∈ {08:30, 10:00} y al menos un evento de EE. UU. alto o medio a t0.
  - Señal: al cierre de la barra M15 que empieza en t0, dirección = signo(cierre − apertura) de esa barra; si es
    0, no hay operación.
  - Ejecución: entrada a la apertura de la barra siguiente, stop en el extremo opuesto de la barra de reacción,
    sin objetivo, salida al cierre de la barra que empieza en t0+45 (60 min después del dato).
  - Precondición por instrumento: persistencia (signo 15→60 = signo 0→15, a M15) > 50 %, binomial de una cola
    p < 0,05. Si falla, no se corre el backtest.
  - n en exploración: NQ/ES ≈ 530, XAU ≈ 400, EUR ≈ 375. n en holdout: NQ/ES ≈ 525, XAU/EUR ≈ 173. **XAU y EUR no
    pueden pasar la puerta hoy.**
  - Prior: **bajo**. Andersen et al. 2007 y Ederington-Lee ven el ajuste completo en minutos. Esta es la prueba
    directa de "entrar en el momento de la noticia".

**Piloto y puerta (los de la Fase 2):**
- Piloto en exploración: n ≥ 100, expectancy > 0 en base Y estrés, p < 0,05 sin corregir. Se reporta además el p
  con Šidák sobre las **6 celdas de ventaja (V = 6)**, que se cuentan aunque una precondición falle.
- Holdout solo para candidatas: n ≥ 200, expectancy > 0 neta en base Y estrés, p con Šidák sobre las candidatas
  < 0,05.
- Si nada pasa, el resultado es válido y final (regla 5).

**Contaminación declarada:**
- La investigación leyó el informe del WGC de 2026 (oro en Asia) y filas del EA-MPD posteriores a 2025-06-30, que
  caen en el holdout de XAU y EUR. Ninguna hipótesis de aquí sale de ellos.
- El calendario cubre fechas del holdout (fechas, no precios).
- El R agregado de H18 y H20 en exploración ya se conocía (Fase 2), pero no condicionado a noticias.

**Fuera de esta ronda:** HP-4, HP-6 y HP-7 de la síntesis no son de noticias: no se registran ni se corren.

**Variantes acumuladas del proyecto antes de esta fase:** 7.152 + lotes automáticos. Después: + 6.

### Resultado Fase 3 (corrido 2026-10-28 12:44 ET, `output/multiactivo/noticias/`, código `hermes/multiactivo/noticias.py`)

- **Ventaja: 0 de 6 celdas al piloto.** El holdout de ventaja NO se abrió. Veredicto final para H26 y H27.
  - H26 (ORB solo en días de CPI, NFP, RETAIL o GDP_ADV): la precondición falla en NQ y ES. El rango de la barra
    09:30 es solo 1,13 y 1,11 veces el de un día sin dato (umbral 1,25), y el costo en R baja 12 % y 10 % (umbral
    20 %). No se corre el backtest.
  - H27 (continuación de la reacción a las 08:30 y 10:00): la precondición falla en los cuatro. La persistencia
    es NQ 0,517 (n 526, p 0,23), ES 0,508 (n 512), XAU 0,499 (n 399) y EUR 0,512 (n 369). La dirección de los
    primeros 15 min no dice nada de los 45 siguientes, como predice la literatura.
- **H23 (riesgo FOMC): CONFIRMADA** en exploración y holdout. Razón de desviaciones 2,10 (n 36, p 1,7e-6) y 2,18
  (n 46, p 1,1e-6). La media no es distinta de cero. Aplicada según la regla fijada en el pre-registro:
  rules-changed 2026-10-28.
- **H24 (entrar a las 10:02 en días de dato a las 10:00): INCONCLUSO** en NQ (ΔR −0,078, IC90 −0,131 a −0,026,
  n 71) y en ES (−0,036, IC90 −0,102 a +0,031, n 78). El control (días sin dato) es equivalente a cero en los
  dos. No se cambia nada. Si algo, retrasar cuesta en NQ: la reacción sigue la ruptura.
- **H25 (deriva previa al ISM):** ES CONFIRMADA (coincide 0,643, n 84, p Šidák 0,012); NQ no (0,558, n 86, p Šidák
  0,30). Solo conocimiento para el cerebro.
- **Descriptivo (E1, exploración):**
  - Un dato alto mueve a 15 min 3,2 (NQ), 3,5 (ES), 5,9 (XAU) y 6,2 (EUR) veces la mediana normal de su hora, y
    un dato medio 1,4 a 2,4 veces.
  - P(> 2 × normal) con dato alto: 0,63 a 0,81.
  - Los mayores: FOMC y su rueda de prensa en oro y EUR (7,5 a 9,1 veces) y NFP y CPI (3,5 a 9,5 veces).
  - El campo spread de la barra M15 no ve el pico del dato: no se publica como medida de spread.
- **E3 (bots en días de dato, descriptivo):** ninguna diferencia significativa entre días de dato alto y días
  normales en ningún bot. Al revisar el código se encontró y corrigió un sesgo propio antes de publicar: la celda
  "evento dentro de la operación" usaba la salida real, que favorece a las ganadoras. Ahora usa la ventana
  planeada (nq_orb bajó de +0,36 a +0,21 R, IC −0,01 a +0,43). Es post-hoc: solo serviría como hipótesis nueva
  pre-registrada.
- **Variantes acumuladas del proyecto:** 7.152 + lotes automáticos + 6 = **7.158** + lotes automáticos.

## 2026-10-29 — PRE-REGISTRO Fase 4: filtros de indicadores sobre la operativa de los 4 bots (escrito ANTES de calcular ningún filtro)

**Pedido de Esteban (2026-10-29):** análisis de indicadores con las mejores configuraciones para la operativa de
los bots según el backtesting, y los mismos indicadores en los 4 gráficos del MT5. **No es una estrategia nueva:**
es una familia cerrada de filtros técnicos (operar / no operar) sobre las señales que YA generan los bots, con el
mismo código (`h18_orb_ny` rr 2 en NQ, ES y EUR; `h20_deriva_asia` en XAU) y el mismo simulador y costos de la
Fase 2 (`hermes/multiactivo/backtest.py`). Hasta esta entrada no se calculó ningún indicador sobre estas señales.

**Datos y partición:** los de la Fase 2. NQ y ES: exploración con futuros 2019-05-06 → 2022-12-30 y holdout CFD
2023-01-03 →. XAU: exploración 2022-08-15 → 2025-06-30. EUR: exploración 2022-10-31 → 2025-06-30 (como la
Fase 3). XAU y EUR: holdout 2025-07-01 →. Costos: base 1,2 × spread, estrés 2,0 ×.

**Indicadores (M15, solo con información hasta el CIERRE de la barra de señal `i`; las definiciones son las del
MT5, para que lo que Esteban ve en el gráfico sea lo que se probó):**
- EMA(n) del cierre: α = 2/(n+1).
- RSI(14) de Wilder (suavizado 1/14).
- ADX(14) de Wilder (el "ADX Wilder" del MT5, no el ADX del MT5).
- MACD(12, 26, 9) del MT5: principal = EMA12 − EMA26; señal = SMA9 de la principal.
- ATR(14) = media simple del rango verdadero (el ATR del MT5 y el de `estrategias.atr`).
- SMA20 diaria = media de los cierres de los 20 últimos días operativos COMPLETOS (día operativo 18:00 → 17:00
  ET; cierre = último cierre M15 del día).
- VWAP de sesión: anclado a las 18:00 ET (inicio del día operativo), precio típico (H+L+C)/3 por volumen.
  Volumen real en los futuros de exploración y volumen de ticks en el CFD (holdout y vivo). Declarado: no es la
  misma medida.
- Rango de referencia: en H18, el rango (H − L) de la barra 09:30; en H20, el ATR(14) en la barra de señal.
  Se compara con la mediana de los 20 días anteriores (todos los días, no solo los de señal; solo pasado).

**Familia de filtros (d = +1 largo, −1 corto; se opera solo si se cumple):**
- **H28 · F1 EMA50:** d · (cierre_i − EMA50_i) > 0.
- **H29 · F2 EMA200:** d · (cierre_i − EMA200_i) > 0.
- **H30 · F3 tendencia diaria:** d · (cierre_i − SMA20 diaria) > 0.
- **H31 · F4 RSI a favor:** d · (RSI14_i − 50) > 0.
- **H32 · F5 RSI sin agotamiento:** largo si RSI14_i < 70; corto si RSI14_i > 30.
- **H33 · F6 ADX:** ADX14_i > 20 (sin dirección).
- **H34 · F7 MACD:** d · (principal_i − señal_i) > 0.
- **H35 · F8 rango estrecho:** rango de referencia ≤ mediana de los 20 días anteriores.
- **H36 · F9 rango amplio:** rango de referencia > esa mediana (complemento de F8; se cuenta aparte).
- **H37 · F10 VWAP:** d · (cierre_i − VWAP_i) > 0. Solo en los bots ORB: en H20 la barra de señal es la primera
  del día operativo y el VWAP sería la propia barra.
- Celdas: F1–F9 × 4 bots + F10 × 3 = **V = 39 variantes.** No hay grilla de parámetros: las longitudes y umbrales
  de arriba son los estándar de los textos (Wilder 1978, Appel, Crabel 1990) y no se cambian.

**Prior: bajo.** Park e Irwin (2007, Journal of Economic Surveys) ven que la rentabilidad de las reglas técnicas
se desvanece después de los 90 y con costos. Los bots base no tienen ventaja (Fase 2: 0/31). Un filtro solo puede
quitar operaciones, y con R medio ≈ 0, la mitad de la muestra puede verse positiva por azar: por eso manda Šidák.

**Piloto (exploración, el de la Fase 2):** n ≥ 100, expectancy > 0 en base Y en estrés, p < 0,05 (t de una
cola sobre R base). Se reporta además el p con Šidák sobre V = 39. Descriptivo, sin veredicto: diferencia de R
medio entre operaciones que el filtro deja y las que quita (Welch, dos colas).

**Holdout:** solo para candidatas del piloto. Puerta: n ≥ 200, expectancy > 0 neta en base Y estrés, p con Šidák
sobre las candidatas < 0,05. **XAU y EUR no pueden pasar hoy**: su holdout (2025-07 →) da ≈ 85 operaciones antes de
filtrar.

**Regla de aplicación (fijada antes de correr):**
- Si un filtro pasa la puerta en un bot, se aplica a ese bot con entrada en `state/rules-changed.md` y Esteban
  puede revertirlo. Si pasan varios en el mismo bot, se aplica el de mayor expectancy en estrés en exploración.
- Si ninguno pasa, los bots NO cambian su decisión (regla 5). Igual registran en vivo la lectura de los
  indicadores y si cada filtro habría dejado operar, en la bitácora y en su estado: es evidencia hacia adelante,
  no ventaja.
- Gráficos del MT5 (lo pide Esteban; no es variante): niveles de cada bot (rango 09:30 o barra 18:00, ventana,
  señal, stop, objetivo, salida por tiempo y FOMC 13:45) y los indicadores de la familia con estas mismas
  configuraciones. El panel marca el "mejor en exploración" (mayor expectancy en estrés) y dice si pasó o no la
  puerta. El mejor en exploración, sin puerta, no es evidencia.

**Contaminación declarada:**
- El R agregado de los 4 bots en exploración ya se conocía (Fase 2), y también su R en días de dato (Fase 3, E3).
- Desde 2026-10-27, Esteban y Hermes vieron gráficos en vivo (holdout) con los bots operando, pero sin
  indicadores ni análisis condicionado.

**Variantes acumuladas del proyecto antes de esta fase:** 7.158 + lotes automáticos. Después: + 39.

### Resultado Fase 4 (corrido 2026-10-29 ~11:50 ET, `output/multiactivo/indicadores/`, código `hermes/multiactivo/indicadores.py`)

- **0 de 39 filtros pasan la puerta. Los bots no cambian su decisión (regla 5).**
- La línea base reproduce la Fase 2: nq_orb n 883, R base +0,028 (Fase 2: +0,030; la diferencia es la salida de las
  13:45 en días de FOMC, operativa vigente desde 2026-10-28).
- **Piloto: 1 candidata de 39.** xau_asia × F1 (EMA50 a favor): n 390, R base +0,123, estrés +0,087, p 0,039. Con
  Šidák sobre 39, p 0,78.
- **Holdout de la candidata (2025-07-01 → 2026-10-27):** n 184, R base +0,139, estrés +0,132, p 0,11 (Šidák sobre
  1). **NO PASA**: n < 200 y p > 0,05.
  - Lo bueno se concentra en la subida del oro de 2025-09 a 2026-03. Desde 2026-04, 5 de 7 meses son negativos.
- **Corrección del pre-registro:** dije que el holdout de XAU daba "≈ 85 operaciones antes de filtrar". Fue un error:
  H20 opera todos los días y da 343. No cambia la regla ni el veredicto.
- **Subproducto no pre-registrado (descriptivo, no es prueba):** al evaluar la candidata se calculó también xau_asia
  sin filtro en el holdout: n 343, R base +0,103, estrés +0,095, p 0,095. Ese holdout de H20 queda visto.
- **Mejor en exploración por bot** (lo que marca el panel del MT5; sin puerta no es evidencia):
  - nq_orb: F2 EMA200 (n 627, estrés +0,023, p 0,12).
  - es_orb: F2 EMA200 (n 629, estrés −0,030).
  - xau_asia: F1 EMA50 (arriba).
  - eur_orb: F9 rango amplio (n 300, estrés +0,038, p 0,09).
- En EUR, los filtros de tendencia (EMA50, EMA200, RSI y VWAP a favor) empeoran el ORB: lo dejado rinde 0,17 a
  0,21 R menos que lo quitado (p 0,05 a 0,07, sin corregir). Es una pista para una hipótesis nueva
  (contra-tendencia en EUR), no una regla.
- **Seguimiento hacia adelante:** desde hoy, los bots registran en cada señal la lectura de los indicadores y si
  cada filtro la habría dejado. Para reabrir F1 en XAU hace falta un pre-registro nuevo con datos posteriores a
  2026-10-29: el holdout de esta celda ya se usó.
- **Variantes acumuladas del proyecto:** 7.158 + lotes automáticos + 39 = **7.197** + lotes automáticos.

## 2026-11-23 — Auditoría independiente de los 4 bots: réplica, hallazgo exploratorio de las 10:00 y beta del oro (NO es pre-registro)

Pedido de Esteban (2026-11-23): auditoría completa de Hermes y de los bots, con métricas por bot y pruebas de fondeo
compatibles. Informe: `output/auditoria_2026-11-23/AUDITORIA_2026-11-23.md`; código y salidas en la misma carpeta.
Nada cambió en la configuración, el código ni los bots. **El holdout de NQ, ES y EUR no se leyó.**

- **Réplica independiente (código nuevo, sin importar `hermes`, tramo de exploración):** nq_orb 883/883, es_orb 890/890
  y eur_orb 664/664 operaciones idénticas a `output/multiactivo/fase2/ops_exploracion_*` (|ΔR| ≤ 4e-16). xau_asia en su
  versión vigente: n 736, +0,0392 R base, +0,0031 R estrés, p 0,204, igual que `h20_paridad_2026-11-13.json`.
- **Métricas de lo que ejecutan hoy** (`resultados/metricas_bots.json`): nq_orb +0,028 / +0,004 R (base / estrés), p 0,21;
  es_orb −0,010 / −0,052, p 0,60; xau_asia +0,039 / +0,003, p 0,20; eur_orb +0,006 / −0,059, p 0,45. Al 0,25 % por
  operación, la suma de los cuatro da +4,0 % al año en base y −6,4 % en estrés. Drawdown máximo por bot: 30 a 44 R.
- **Portafolio** (`resultados/portafolio.json`): correlación del R diario nq_orb–es_orb 0,62 (misma dirección el 84 % de
  los días); xau_asia–eur_orb 0,02. Drawdown máximo del par de índices: 72 R en base. Los cuatro tramos de exploración
  solo comparten 42 días.
- **Hallazgo exploratorio, post-hoc, SIN veredicto (contaminación declarada):** se partieron las operaciones de los tres
  bots de ruptura en 4 grupos (entrada a las 10:00 o después × día con o sin dato de EE. UU. a las 10:00) y se miró el
  desglose por año y por evento: 12 celdas (`replica/06_hallazgo_10am.py` → `resultados/hallazgo_10am.json`). Las 201
  entradas de las 10:00 en día de dato dan +0,263 R base (nq_orb +0,449, n 71, t 3,18, positivas los cuatro años;
  es_orb +0,148, n 78; eur_orb +0,181, n 52). Las otras 2.236 dan −0,015 R base y −0,057 R estrés: todo el saldo
  positivo de H18 sale de ese 8 %. No es prueba: es una hipótesis para pre-registrar (borrador H38 en
  `output/auditoria_2026-11-23/propuestas.md`). Coincide con lo que H24 ya midió: en esos días, entrar dos minutos
  tarde cuesta 0,078 R en NQ.
- **Chequeo de beta en xau_asia (descriptivo, exploración):** el oro subió 86,8 % en el tramo (1.778 → 3.321). Retorno
  medio de la ventana 18:15 → 02:45: +0,029 %; de cualquier ventana de 34 barras: +0,033 % (Welch p 0,78). xau_asia
  estuvo 37 % del tiempo en el mercado y capturó 34 % de la subida: es exposición larga al oro, no un efecto de sesión.
- **Pruebas de fondeo CFD** (`propfirms_cfd.json`, `resultados/fondeo_simulacion.csv`): simulador nuevo, validado contra
  un paseo aleatorio. FTMO 2-Step 10K con los 4 bots a 0,5 %: llega a cuenta fondeada 42 / 29 / 18 % (base / sin ventaja
  / estrés), pierde toda la tarifa 65 / 77 / 87 %, valor esperado +358 / +135 / +8 USD. El valor esperado cambia de signo
  cerca de −0,024 R de expectancy neta por operación; el error estándar de la media del portafolio es 0,02 R.
- **Veredicto:** el 0/43 de la Fase 2 y el 0/39 de la Fase 4 siguen en pie. Ningún bot tiene ventaja demostrada.
- **Variantes acumuladas del proyecto:** sin cambio (7.197 + lotes automáticos). Las 12 celdas de arriba son
  descriptivas y quedan declaradas como contaminación para cualquier pre-registro futuro sobre H18.

## 2026-11-23 — PRE-REGISTRO Fase 5: temporalidades, perfil de volumen y recalibración walk-forward (escrito ANTES de correr)

**Pedido de Esteban (2026-11-23, 17:12 COT):** bajar del MT5 los datos, correr el backtest de las estrategias de los 4
bots por temporalidad para ver fortalezas y debilidades, recalibrar «hasta encontrar ventaja estadística» y agregar
perfil de volumen. **Lectura que se toma:** no se busca sin límite, porque así siempre aparece algo por azar (reglas 4
y 5). Se corre una familia cerrada de V = 29 celdas con el piloto y la puerta de la Fase 2. Si nada pasa, el resultado
es válido y final. Escrito a las 17:25 COT, antes de calcular ningún retorno de estas variantes.
**Nota de registro:** el primer guardado de esta entrada en el PC (17:25) falló sin aviso: la herramienta reescribió
la versión anterior del archivo. La entrada llegó al repo a las 17:33, después de la corrida de las 29 celdas
(17:29). El texto es el que se escribió antes de correr; solo se corrigió la hora, que decía 17:45.

**Datos (nada comprado):**
- Descarga nueva del MT5 (BlackBull demo) del 2026-11-23, en `output/ronda_mt5_2026-11-23/datos_mt5/` (28 archivos,
  manifiesto con sha256). No se tocó `datos/mt5/`. Con el tope de 100.000 barras el terminal entrega: M1 desde
  2026-08-13, M5 desde 2025-07-01, M15 desde 2022-09 (2022-11 en EUR), M30 real desde 2020-06-18 con spread desde
  2020-07-01, y H1, H4 y D1 desde 2019-12 (EUR desde 2008). No hay volumen real: solo ticks.
- **M1 y M5 del MT5 caen enteros en el holdout de los 4 instrumentos: se guardan y no se leen.**
- Partición: la de la Fase 2, sin cambios. NQ y ES: exploración con futuros de 1 min, 2019-05-06 → 2022-12-30;
  holdout CFD 2023-01-03 →. XAU y EUR: exploración CFD → 2025-06-30; holdout 2025-07-01 →.
- Novedad: el M30 del MT5 da historia de exploración que no existía en M15: 2020-07-01 → 2022-12-30 en NQ y ES (la
  misma fuente que opera el bot) y 2020-07-01 → 2025-06-30 en XAU y EUR.

**Costos y simulador:** los de la Fase 2 (base 1,2 × spread; estrés 2,0 ×; entrada a la apertura de la barra
siguiente; el stop gana al objetivo en la misma barra). Código en `output/ronda_mt5_2026-11-23/codigo/`, sobre la
réplica independiente de la auditoría, que reproduce las operaciones del repo una por una.

**H39 · Temporalidad (10 celdas).** La misma regla con barras de N minutos ancladas a la hora de la estrategia.
- ORB (H18, rr 2): rango = primera barra de N min desde las 09:30; señal = primera barra que cierra fuera del rango y
  que ABRE entre las 09:30 + N y las 11:30; entrada a la apertura de la siguiente; stop al otro lado; salida al último
  cierre de barra que no pase de las 15:45 (13:45 en día de FOMC). nq_orb y es_orb: N ∈ {5, 30, 60} con futuros.
  eur_orb: N ∈ {30, 60} con el M30 del MT5, 2020-07-01 → 2025-06-30.
- Deriva de Asia (H20): señal = primera barra de N min desde las 18:00 (domingo a jueves); entrada a la apertura de la
  siguiente; stop 3 × ATR(14) de barras de N min; salida al último cierre que no pase de las 02:45. xau_asia:
  N ∈ {30, 60} con el M30 del MT5, 2020-07-01 → 2025-06-30.
- N = 60 se arma con dos barras M30, porque el H1 del MT5 no empieza a las 09:30.

**H40 · Perfil de volumen (15 celdas).** Filtros operar / no operar sobre las señales M15 vigentes de los 4 bots, en
los tramos de la Fase 4. Perfil del día operativo ANTERIOR (18:00 → 17:00 ET, con al menos 32 barras M15): 24 filas
iguales entre el mínimo y el máximo del día; el volumen de cada barra M15 se reparte parejo en su rango; POC = centro
de la fila de mayor volumen; área de valor = desde la fila del POC se añade la fila adyacente de mayor volumen (en
empate, las dos) hasta llegar al 70 %; VAH y VAL son sus bordes. Sin grilla: 24 filas y 70 % son los valores
habituales de los perfiles de TradingView. Volumen real en futuros y de ticks en CFD: no es la misma medida (como en
H37).
- **F11 apertura fuera del valor:** el precio de referencia (apertura de la barra 09:30 en ORB; cierre de la barra
  18:00 en H20) está por encima del VAH o por debajo del VAL. 4 celdas.
- **F12 a favor del POC:** d · (cierre de la barra de señal − POC) > 0. 4 celdas.
- **F13 fuera del valor y a favor:** largo con cierre de señal > VAH; corto con cierre de señal < VAL. 4 celdas.
- **F14 sin POC en el camino** (solo ORB): el POC no queda entre el cierre de la señal y ese cierre + d · 2 × riesgo,
  con riesgo = distancia del cierre de la señal al stop. 3 celdas.

**H41 · Recalibración walk-forward (4 celdas, una por bot).** Cada trimestre calendario se elige la configuración con
mayor R medio en estrés en los 12 meses anteriores (mínimo 60 operaciones cerradas antes del trimestre; si ninguna
llega, la vigente) y se opera ese trimestre. El resultado es la serie de trimestres fuera de muestra. Rejillas, que
solo sirven para elegir dentro de muestra: ORB de NQ y ES, N ∈ {5, 15, 30} × rr ∈ {1; 1,5; 2; 3} × la señal abre a
más tardar a las {10:30; 11:30; 13:00} = 36. ORB de EUR (M15, tramo de la Fase 4): N ∈ {15, 30}, 24. XAU (M15):
N ∈ {15, 30, 60} × stop de k ∈ {2, 3, 4} × ATR × salida a las {00:45; 02:45; 04:45} = 27.

**Métrica:** R neto por operación; p = t de una cola sobre R base > 0. Se reporta el p con Šidák sobre V = 29.

**Piloto (exploración):** n ≥ 100, expectancy > 0 en base Y en estrés, p < 0,05 sin corregir.

**Holdout = la puerta:** solo candidatas del piloto, una vez. n ≥ 200, expectancy > 0 en base Y estrés, p con Šidák
sobre las candidatas < 0,05. **Regla de esta fase para no gastar holdout sin poder concluir:** se abre solo si el n
esperado llega a 200 (operaciones por año en exploración × años de holdout: 3,89 en NQ y ES; 1,40 en XAU y EUR; y
1,40 para N = 5, que solo tiene M5 del MT5 desde 2025-07). Si no llega, la candidata queda en espera y el holdout de
esa celda no se toca.

**Regla de aplicación:** la de la Fase 4. Solo lo que pase la puerta cambia un bot, con entrada en
`state/rules-changed.md`. Si nada pasa, los bots no cambian (regla 5).

**Descriptivo, sin veredicto («fortalezas y debilidades»):** R de cada bot vigente por año, día de la semana,
dirección, hora de la señal, tamaño del rango (terciles frente a la mediana de 20 días), motivo de salida y MAE/MFE;
diferencia entre lo que cada filtro deja y lo que quita (Welch); y la regla en M30 y H1 con la fuente MT5 frente a
futuros en NQ y ES (2020-07-01 → 2022-12-30). Son miradas, no pruebas: quedan como contaminación para pre-registros
futuros.

**Prior: bajo.** 7.197 variantes y ninguna pasó. La ventaja bruta de H18 y H20 (0,05 a 0,10 R) se la come el spread:
una barra más corta sube el costo en R y una más larga baja el número de operaciones. Los filtros de la Fase 4,
incluido el VWAP (H37), no pasaron.

**Contaminación declarada:** el R de los 4 bots en exploración (Fases 2 a 4); el desglose de la auditoría de hoy por
hora de entrada × día de dato (12 celdas) y el chequeo de beta del oro; XAU H20 sin filtro ya visto en holdout
(2026-10-29). Para escribir esto solo se miraron conteos de barras y spreads de la descarga, no retornos.

**Variantes acumuladas del proyecto antes de esta fase:** 7.197 + lotes automáticos. Después: + 29 (las 123
configuraciones de las rejillas de H41 solo eligen dentro de muestra).

## 2026-11-23 — PRE-REGISTRO Fase 5b: H42, la entrada del domingo de xau_asia (escrito ANTES de mirar el tramo de prueba)

**Origen (post-hoc, sin valor de prueba):** en el descriptivo de la Fase 5, sobre la ventana M15 2022-08-15 →
2025-06-30, las entradas de xau_asia del domingo (la apertura de la semana) dan −0,347 R base (n 146; bruto −0,301;
stop en el 59 %) y las de lunes a jueves +0,135 R (n 590; t 2,48), con el mismo signo los cuatro años. Es 1 de unas 90
celdas descriptivas: esa ventana no cuenta como evidencia.

**H42 (riesgo / ejecución, como H23; no es hipótesis de ventaja):** la entrada del domingo rinde menos que las de
lunes a jueves. Estadístico: Δ = R base medio (domingo) − R base medio (lunes a jueves). Welch de una cola, H1: Δ < 0.

**Prueba 1, exploración no vista:** M30 del MT5, 2020-07-01 → 2022-08-14, regla H20 con barras de 30 min (la celda
xau_asia__N30 de H39, de la que solo se conoce el agregado de 2020-07 → 2025-06). Nadie ha mirado ese tramo por día
de la semana. Se confirma si Δ < 0 con p < 0,05.

**Prueba 2, holdout, una vez y solo si la prueba 1 confirma:** CFD M15 2025-07-01 → 2026-11-23 con la regla vigente.
Se confirma si Δ < 0 con p < 0,05. Abre el desglose por día del holdout de XAU H20, cuyo agregado ya se vio el
2026-10-29.

**Subproducto que se reporta, con su advertencia:** la variante «xau_asia sin domingo» con el piloto y la puerta de la
Fase 2, en la prueba 1 y, si se abre, en el holdout (n esperado ≈ 205 por año × 1,40 = 287). Advertencia fijada de
antemano: es una estrategia solo larga en oro, y el oro subió en la ventana M15 y en el holdout. Pasar la puerta ahí
mide sobre todo beta (auditoría del 2026-11-23). La prueba limpia del efecto es Δ, que compara largos contra largos.

**Regla de aplicación:** si las dos pruebas confirman, se PROPONE a Esteban que xau_asia no entre el domingo, con
borrador de entrada en `state/rules-changed.md`; decide él. Si la prueba 1 no confirma, veredicto final para H42 y el
holdout no se toca.

**Variantes acumuladas del proyecto:** 7.197 + lotes automáticos + 29 + 1 = 7.227 + lotes automáticos.

### Resultado Fase 5 y 5b (corrido 2026-11-23, 17:29 y 17:34 COT, `output/ronda_mt5_2026-11-23/`)

- **Candidatas al piloto: 0 de 29.** El holdout NO se abrió. Los bots no cambian (regla 5). Veredicto final para H39,
  H40 y H41. Informe: `output/ronda_mt5_2026-11-23/INFORME_FASE5.md`.
- La base reproduce la auditoría: nq_orb n 883, +0,028 R; es_orb n 890, −0,010; eur_orb n 664, +0,006; xau_asia n 736,
  +0,039.
- **H39 temporalidad (R base):** nq_orb 5 min −0,037 (el costo sube a 0,047 R), 30 min +0,021
  (p 0,24), 60 min 0,000; es_orb −0,046, −0,021 y −0,007; eur_orb 30 min −0,017
  (n 1127), 60 min −0,016; xau_asia 30 min +0,010 (n 1284, p 0,32), 60 min +0,010
  (p 0,20).
- **H40 perfil de volumen:** el mejor es xau_asia × F12 (a favor del POC): n 389, +0,105 base, +0,069
  estrés, p 0,060 (Šidák 0,84). Le sigue nq_orb × F12: +0,045, p 0,13. En ninguna de las 15 celdas
  la diferencia entre lo que el filtro deja y lo que quita se distingue de cero (p mínimo 0,11).
- **H41 walk-forward (base / estrés):** nq_orb +0,018 / 0,000 (p 0,34) contra +0,065 / +0,047 con los
  parámetros quietos en las mismas fechas; es_orb +0,003 / −0,031 contra +0,017 / −0,021; eur_orb +0,009 / −0,046
  contra +0,018 / −0,055; xau_asia +0,097 / +0,077 (p 0,06) contra +0,088 / +0,060. En NQ y ES se eligieron
  8 configuraciones distintas en 10 trimestres.
- **Descriptivo (sin veredicto):** con el M30 del MT5 frente a futuros en NQ y ES (2020-07 → 2022-12), misma dirección
  en 99,1 a 99,7 % de los días y correlación del R bruto de 0,99; con el spread de cada barra, es_orb en 30 min da
  −0,035 R contra −0,002 con la tabla de medianas. xau_asia en 30 min: −0,029 R antes de 2022-08-15 (n 543) y
  +0,039 después (n 741). El desglose por año, día, dirección, hora, rango y salida está en
  `resultados/fase5_descriptivo.json`: unas 90 celdas, que quedan como contaminación.
- **H42 (domingo de xau_asia): NO CONFIRMADA.** Prueba 1 (MT5 M30, 2020-07-01 → 2022-08-14): domingo n 110,
  −0,094 R; lunes a jueves n 433, −0,013 R; Δ −0,081, Welch t −1,00, p 0,16. Veredicto
  final; el holdout no se tocó. Subproducto: sin domingo, −0,013 R base y −0,033 estrés (no pasa el piloto).
  Descriptivo posterior: con la regla de 30 min, en la ventana ya vista la diferencia era −0,194 R (t −2,85): la mayor
  parte de los −0,482 R viene del stop más cercano de la regla M15. Solo se puede seguir hacia adelante, con las entradas reales.
- **Reproducción:** la corrida completa se repitió en el PC de Esteban a las 17:36 COT (`corrida_ice.log`) con los
  mismos números.
- **Sin usar:** el M1 y el M5 del MT5 (todo holdout) y el holdout de las 30 celdas.
- **Variantes acumuladas del proyecto:** 7.197 + lotes automáticos + 29 + 1 = **7.227** + lotes automáticos.
