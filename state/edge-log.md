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

---

## 2026-10-08 — RESULTADOS Fase 1 con datos reales (micro: MES/MNQ 2019-05-06 → 2026-10-07)

- **Datos:** Databento ohlcv-1m `.v.0`, RTH 09:30–16:00 ET. MES 1.815 días (102
  excluidos), MNQ 1.814 días (103 excluidos). `datos/VALIDACION.md`.
- **Costos:** $1.24 RT/contrato + 0.5 tick/lado (base) / 1.0 (estrés). 4 contratos.
- **Walk-forward:** IS 120 d / OOS 30 d, 56 pliegues (40–50 en celdas con pocas señales).
- **Corrida:** `output/fase1_micro` (manifiesto con commit y hash de datos), 20 celdas,
  **5.488 variantes** de backtest in-sample en base (el estrés no es búsqueda), 102 s.
- **Veredicto global: NINGUNA celda pasa la puerta.** Ni H1–H3 ni H4–H6, ni en MES ni
  en MNQ, ni con reglas ni con GMM. 18 de 20 celdas tienen expectancy OOS negativa
  en base; las 2 positivas (MNQ/gmm liquidity_sweep +0.064R, p_1cola 0.089; MNQ/gmm
  opening_range_5m +0.021R, p_1cola 0.28) están lejos de la significancia incluso
  sin corregir, y la segunda es negativa en USD (R positivo por asimetría de riesgos).
- **Lectura por familia:** las reversiones (H1, H6) son las peores en MES (−0.21 a
  −0.23R, t ≈ −5 a −8: pierden de forma sistemática, no por ruido). Las rupturas (H2,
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
| vwap_reversion / MES / reglas | 2449 | -0.2107 | -12.48 | 1.0000 | 1.0000 | 1.0000 | -0.2855 | 1.0000 | -0.56 | 448 (8×56) | `{"atr_stop": 1.5, "rr": 1.5, "banda_sd": 2.5}` | **NO PASA** |
| vwap_reversion / MES / gmm | 2095 | -0.1763 | -10.92 | 1.0000 | 1.0000 | 1.0000 | -0.2522 | 1.0000 | -1.27 | 448 (8×56) | `{"atr_stop": 1.5, "rr": 1.5, "banda_sd": 2.5}` | **NO PASA** |
| opening_range / MES / reglas | 1510 | -0.1410 | -13.21 | 0.9998 | 1.0000 | 1.0000 | -0.2113 | 1.0000 | -1.98 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| opening_range / MES / gmm | 1647 | -0.1633 | -14.66 | 1.0000 | 1.0000 | 1.0000 | -0.2229 | 1.0000 | -0.95 | 336 (6×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MES / reglas | 628 | -0.1123 | -3.53 | 0.9792 | 1.0000 | 1.0000 | -0.1731 | 1.0000 | -0.47 | 224 (4×50) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MES / gmm | 767 | -0.1693 | -13.19 | 0.9998 | 1.0000 | 1.0000 | -0.2264 | 1.0000 | -0.41 | 224 (4×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| momentum_intradia / MES / ninguno | 1669 | -0.0483 | -18.92 | 0.9994 | 1.0000 | 1.0000 | -0.0641 | 1.0000 | -0.01 | 56 (1×56) | `{"dummy": 0}` | **NO PASA** |
| opening_range_5m / MES / reglas | 1233 | -0.0309 | -3.84 | 0.8370 | 1.0000 | 1.0000 | -0.0535 | 1.0000 | +2.25 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| opening_range_5m / MES / gmm | 1111 | -0.0147 | -4.61 | 0.6684 | 1.0000 | 1.0000 | -0.0308 | 1.0000 | +1.61 | 224 (4×56) | `{"atr_stop": 2.0, "rr": 2.0}` | **NO PASA** |
| vwap_target / MES / ninguno | 1032 | -0.2310 | -12.46 | 1.0000 | 1.0000 | 1.0000 | -0.3182 | 1.0000 | +0.24 | 224 (4×40) | `{"atr_stop": 1.0, "banda_sd": 2.0}` | **NO PASA** |
| vwap_reversion / MNQ / reglas | 2177 | -0.0625 | -5.15 | 0.9863 | 1.0000 | 1.0000 | -0.0798 | 1.0000 | +3.29 | 448 (8×56) | `{"atr_stop": 1.5, "rr": 2.0, "banda_sd": 2.5}` | **NO PASA** |
| vwap_reversion / MNQ / gmm | 1784 | -0.0785 | -5.80 | 0.9938 | 1.0000 | 1.0000 | -0.0997 | 1.0000 | +2.72 | 448 (8×56) | `{"atr_stop": 1.0, "rr": 1.5, "banda_sd": 2.5}` | **NO PASA** |
| opening_range / MNQ / reglas | 1527 | -0.0609 | -15.72 | 0.9480 | 1.0000 | 1.0000 | -0.0660 | 1.0000 | +2.03 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 2.0}` | **NO PASA** |
| opening_range / MNQ / gmm | 1587 | -0.0461 | -16.85 | 0.8901 | 1.0000 | 1.0000 | -0.0607 | 1.0000 | +2.08 | 336 (6×56) | `{"atr_stop": 1.5, "rr": 3.0}` | **NO PASA** |
| liquidity_sweep / MNQ / reglas | 587 | -0.0540 | -11.35 | 0.8302 | 1.0000 | 1.0000 | -0.0676 | 1.0000 | +2.01 | 224 (4×48) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| liquidity_sweep / MNQ / gmm | 911 | +0.0643 | +17.33 | 0.0893 | 1.0000 | 1.0000 | +0.0533 | 1.0000 | +0.49 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| momentum_intradia / MNQ / ninguno | 1676 | -0.0168 | -21.99 | 0.9383 | 1.0000 | 1.0000 | -0.0197 | 1.0000 | +0.07 | 56 (1×56) | `{"dummy": 0}` | **NO PASA** |
| opening_range_5m / MNQ / reglas | 1261 | -0.0141 | -23.34 | 0.6733 | 1.0000 | 1.0000 | -0.0199 | 1.0000 | +1.11 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| opening_range_5m / MNQ / gmm | 1004 | +0.0215 | -14.39 | 0.2832 | 1.0000 | 1.0000 | +0.0079 | 1.0000 | +0.62 | 224 (4×56) | `{"atr_stop": 1.0, "rr": 2.0}` | **NO PASA** |
| vwap_target / MNQ / ninguno | 449 | -0.0288 | -4.31 | 0.6498 | 1.0000 | 1.0000 | -0.0554 | 1.0000 | -3.61 | 224 (4×28) | `{"atr_stop": 1.0, "banda_sd": 2.5}` | **NO PASA** |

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
| MNQ_gmm_base_liquidity_sweep | apex_50k_intraday | 3 | 10.6 | 54.0 | 291 | -1,700 |
| MNQ_gmm_base_liquidity_sweep | mffu_50k_rapid_eod | 6 | 6.7 | 67.0 | 353 | -2,337 |
| MNQ_gmm_base_liquidity_sweep | topstep_50k_combine | 8 | 27.4 | 69.1 | 1,017 | -2,194 |
| MNQ_gmm_base_opening_range_5m | apex_50k_intraday | 4 | 10.7 | 86.0 | -103 | -1,963 |
| MNQ_gmm_base_opening_range_5m | mffu_50k_rapid_eod | 6 | 11.5 | 77.9 | -256 | -2,488 |
| MNQ_gmm_base_opening_range_5m | topstep_50k_combine | 10 | 28.2 | 70.8 | 1,987 | -2,150 |

Lectura: incluso en las dos celdas con R > 0, la probabilidad de aprobar una
evaluación en 60 días nunca supera el 28% y la de incumplir antes de aprobar está
entre 54% y 86%. Ninguna combinación firma/tamaño es defendible. Esto NO es una
recomendación de firma: es la demostración numérica de por qué la puerta de
capital sigue cerrada.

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
