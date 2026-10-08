# REPORTE FASE 1 — Hermes v1.0.0

**Fecha:** 2026-10-08 12:09 ET (11:09 COL) · **Motor:** v1.3 · **Commit:** `460d8c02af` (árbol sucio) · **Autonomía:** nivel 1 · **Hermes no ejecuta órdenes.**

Corrida micro: `output\fase1_micro` · historia larga ES/NQ: **no corrida** (ver limitaciones)

---

## 1. Resumen ejecutivo

- **Ninguna celda pasa la puerta de Fase 1.** Ninguna combinación estrategia × contrato × clasificador cumple n_oos ≥ 200, expectancy > 0 neta de costos y p corregido < 0.05 en base **y** estrés. Es un resultado válido y final para estas hipótesis: no se "pasa igual con la mejor".
- Datos reales: MES 1815 días RTH (2019-05-06 → 2026-10-07, 102 días excluidos); MNQ 1814 días RTH (2019-05-06 → 2026-10-07, 103 días excluidos).
- Se evaluaron **20 celdas de selección** y **5488 variantes** de backtest in-sample (grilla × pliegues, sumadas sobre todas las celdas; el estrés no cuenta como búsqueda). La corrección del motor (Šidák por celda) es la que manda; la columna p_global es la propuesta NO aplicada de `rules-changed.md`, mostrada solo como referencia.
- Mejor expectancy OOS base en micro: liquidity_sweep/MNQ/gmm con +0.0643R (n=911, p_corr 1.0000, veredicto NO PASA).
- Todas las señales de `hermes senal` para celdas que no pasaron salen **NO EJECUTABLES** (tamaño 0).

## 2a. Veredictos — micro (MES/MNQ reales)

Puerta: n_oos ≥ 200, expectancy > 0 neta de costos, p corregido < 0.05 en base (0.5 tick/lado) **y** estrés (1.0 tick/lado). Comisión $1.24 RT/contrato, 4 contratos. Walk-forward IS 120 d / OOS 30 d rodante.

| Estrategia | Contrato | Clasif. | n_oos | exp base (R) | exp base (USD) | p_corr base | p_global V20 base | exp estrés (R) | p_corr estrés | degr. IS→OOS | variantes | Veredicto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vwap_reversion | MES | reglas | 2449 | -0.2107 | -12.48 | 1.0000 | 1.0000 | -0.2855 | 1.0000 | -56% | 448 | **NO PASA** |
| vwap_reversion | MES | gmm | 2095 | -0.1763 | -10.92 | 1.0000 | 1.0000 | -0.2522 | 1.0000 | -127% | 448 | **NO PASA** |
| opening_range | MES | reglas | 1510 | -0.1410 | -13.21 | 1.0000 | 1.0000 | -0.2113 | 1.0000 | -198% | 336 | **NO PASA** |
| opening_range | MES | gmm | 1647 | -0.1633 | -14.66 | 1.0000 | 1.0000 | -0.2229 | 1.0000 | -95% | 336 | **NO PASA** |
| liquidity_sweep | MES | reglas | 628 | -0.1123 | -3.53 | 1.0000 | 1.0000 | -0.1731 | 1.0000 | -47% | 224 | **NO PASA** |
| liquidity_sweep | MES | gmm | 767 | -0.1693 | -13.19 | 1.0000 | 1.0000 | -0.2264 | 1.0000 | -41% | 224 | **NO PASA** |
| momentum_intradia | MES | ninguno | 1669 | -0.0483 | -18.92 | 1.0000 | 1.0000 | -0.0641 | 1.0000 | -1% | 56 | **NO PASA** |
| opening_range_5m | MES | reglas | 1233 | -0.0309 | -3.84 | 1.0000 | 1.0000 | -0.0535 | 1.0000 | 225% | 224 | **NO PASA** |
| opening_range_5m | MES | gmm | 1111 | -0.0147 | -4.61 | 1.0000 | 1.0000 | -0.0308 | 1.0000 | 161% | 224 | **NO PASA** |
| vwap_target | MES | ninguno | 1032 | -0.2310 | -12.46 | 1.0000 | 1.0000 | -0.3182 | 1.0000 | 24% | 224 | **NO PASA** |
| vwap_reversion | MNQ | reglas | 2177 | -0.0625 | -5.15 | 1.0000 | 1.0000 | -0.0798 | 1.0000 | 329% | 448 | **NO PASA** |
| vwap_reversion | MNQ | gmm | 1784 | -0.0785 | -5.80 | 1.0000 | 1.0000 | -0.0997 | 1.0000 | 272% | 448 | **NO PASA** |
| opening_range | MNQ | reglas | 1527 | -0.0609 | -15.72 | 1.0000 | 1.0000 | -0.0660 | 1.0000 | 203% | 336 | **NO PASA** |
| opening_range | MNQ | gmm | 1587 | -0.0461 | -16.85 | 1.0000 | 1.0000 | -0.0607 | 1.0000 | 208% | 336 | **NO PASA** |
| liquidity_sweep | MNQ | reglas | 587 | -0.0540 | -11.35 | 1.0000 | 1.0000 | -0.0676 | 1.0000 | 201% | 224 | **NO PASA** |
| liquidity_sweep | MNQ | gmm | 911 | +0.0643 | +17.33 | 1.0000 | 1.0000 | +0.0533 | 1.0000 | 49% | 224 | **NO PASA** |
| momentum_intradia | MNQ | ninguno | 1676 | -0.0168 | -21.99 | 1.0000 | 1.0000 | -0.0197 | 1.0000 | 7% | 56 | **NO PASA** |
| opening_range_5m | MNQ | reglas | 1261 | -0.0141 | -23.34 | 1.0000 | 1.0000 | -0.0199 | 1.0000 | 111% | 224 | **NO PASA** |
| opening_range_5m | MNQ | gmm | 1004 | +0.0215 | -14.39 | 1.0000 | 1.0000 | +0.0079 | 1.0000 | 62% | 224 | **NO PASA** |
| vwap_target | MNQ | ninguno | 449 | -0.0288 | -4.31 | 1.0000 | 1.0000 | -0.0554 | 1.0000 | -361% | 224 | **NO PASA** |

Fuente: `output\fase1_micro\veredictos.csv` · `matriz.csv` tiene la fila completa por escenario.

## 3. Calibración del pipeline (Hermes probándose a sí mismo)

| Prueba | Resultado | Lectura |
|---|---|---|
| Nulo sin costos (227 corridas) | FPR sin corregir 2.6%; motor 0.0%; V=12 0.4% | exp OOS media -0.038R: la puerta no fabrica edges |
| Nulo con costos (56 corridas) | exp OOS media -0.122R; falsos positivos 0/56 | sin edge se pierde lo que cuestan los costos |
| Control positivo drift 0.02 (4 semillas) | exp media -0.038R, n≈709, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.04 (4 semillas) | exp media -0.020R, n≈711, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.08 (4 semillas) | exp media +0.041R, n≈721, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.15 (4 semillas) | exp media +0.195R, n≈735, pasa 2/4 | potencia del pipeline |

Archivos: `output/calibracion/`. Detalle en `state/edge-log.md` (C1–C5).

## 4. Análisis por régimen, hora y año (escenario base, OOS)

Celdas: exp OOS en R (n). Clasificador por reglas; las estrategias sin régimen aparecen una sola vez. Hora en ET; la columna COL es la hora Colombia modal (ET−1 en verano de EE. UU., igual en invierno).

### MES — micro

**Por hora de entrada**

| Hora ET | Hora COL | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|---|
| 9 | 8 | -0.212 (901) | — | -0.147 (221) | — | — | -0.221 (342) |
| 10 | 9 | -0.186 (965) | -0.126 (1292) | -0.144 (252) | — | -0.042 (1004) | -0.161 (427) |
| 11 | 10 | -0.257 (574) | -0.230 (218) | -0.043 (150) | — | +0.020 (229) | -0.400 (257) |
| 12 | 11 | +0.244 (9) | — | +0.907 (5) | — | — | +1.434 (6) |
| 15 | 14 | — | — | — | -0.048 (1669) | — | — |

**Por año**

| Año | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|
| 2019 | -0.537 (57) | -0.329 (32) | +0.166 (17) | +0.017 (39) | -0.457 (22) | -0.341 (123) |
| 2020 | -0.227 (260) | -0.132 (219) | -0.214 (51) | -0.069 (241) | -0.008 (183) | -0.174 (39) |
| 2021 | -0.268 (421) | -0.121 (204) | -0.165 (116) | -0.041 (246) | -0.022 (165) | -0.297 (310) |
| 2022 | -0.008 (139) | -0.157 (252) | +0.410 (35) | -0.060 (246) | -0.030 (209) | — |
| 2023 | -0.304 (581) | -0.154 (212) | -0.151 (113) | +0.019 (241) | -0.046 (171) | -0.190 (313) |
| 2024 | -0.132 (507) | -0.236 (209) | -0.037 (110) | -0.069 (245) | -0.032 (171) | -0.175 (231) |
| 2025 | -0.066 (271) | -0.053 (223) | -0.132 (105) | -0.059 (240) | -0.048 (182) | +0.128 (16) |
| 2026 | -0.237 (213) | -0.097 (159) | -0.280 (81) | -0.077 (171) | +0.041 (130) | — |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | vwap_reversion (reglas) | vwap_reversion (gmm) | opening_range (reglas) | opening_range (gmm) | liquidity_sweep (reglas) | liquidity_sweep (gmm) | momentum_intradia (ninguno) | opening_range_5m (reglas) | opening_range_5m (gmm) | vwap_target (ninguno) |
|---|---|---|---|---|---|---|---|---|---|---|
| expansion | — | — | -0.152 (610) | -0.176 (802) | — | — | +0.011 (229) | -0.085 (517) | -0.052 (502) | -0.142 (106) |
| rango | -0.211 (2449) | -0.176 (2095) | — | — | -0.131 (498) | -0.140 (446) | -0.053 (1286) | — | — | -0.242 (690) |
| tendencia | — | — | -0.134 (900) | -0.152 (845) | -0.041 (130) | -0.210 (321) | -0.093 (154) | +0.008 (716) | +0.016 (609) | -0.239 (236) |

### MNQ — micro

**Por hora de entrada**

| Hora ET | Hora COL | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|---|
| 9 | 8 | -0.050 (854) | — | +0.007 (206) | — | — | -0.051 (181) |
| 10 | 9 | -0.088 (786) | -0.066 (1323) | -0.018 (232) | — | -0.014 (1035) | -0.106 (179) |
| 11 | 10 | -0.037 (514) | -0.028 (204) | -0.176 (143) | — | -0.016 (226) | +0.165 (85) |
| 12 | 11 | -0.223 (23) | — | -0.614 (6) | — | — | +0.304 (4) |
| 15 | 14 | — | — | — | -0.017 (1676) | — | — |

**Por año**

| Año | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|
| 2019 | -0.419 (116) | -0.212 (29) | +0.125 (19) | +0.084 (40) | -0.362 (24) | -0.095 (126) |
| 2020 | -0.020 (213) | -0.153 (232) | +0.017 (52) | +0.009 (240) | -0.142 (198) | -0.527 (8) |
| 2021 | -0.065 (383) | -0.047 (212) | -0.026 (99) | -0.054 (247) | +0.096 (179) | -0.315 (46) |
| 2022 | -0.151 (145) | +0.026 (250) | +0.251 (13) | -0.004 (246) | +0.044 (219) | — |
| 2023 | -0.107 (386) | -0.115 (215) | -0.176 (113) | -0.033 (243) | +0.018 (169) | +0.043 (159) |
| 2024 | +0.021 (580) | +0.074 (213) | -0.010 (121) | -0.014 (246) | +0.041 (175) | -0.026 (95) |
| 2025 | +0.069 (195) | -0.088 (212) | -0.117 (96) | +0.001 (241) | -0.050 (162) | +0.893 (15) |
| 2026 | -0.132 (159) | -0.125 (164) | -0.045 (74) | -0.046 (173) | -0.072 (135) | — |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | vwap_reversion (reglas) | vwap_reversion (gmm) | opening_range (reglas) | opening_range (gmm) | liquidity_sweep (reglas) | liquidity_sweep (gmm) | momentum_intradia (ninguno) | opening_range_5m (reglas) | opening_range_5m (gmm) | vwap_target (ninguno) |
|---|---|---|---|---|---|---|---|---|---|---|
| expansion | — | — | -0.137 (750) | -0.112 (272) | — | — | -0.018 (206) | -0.100 (617) | -0.045 (149) | -0.108 (72) |
| rango | -0.063 (2177) | -0.078 (1784) | — | — | -0.064 (479) | +0.029 (298) | -0.011 (1308) | — | — | +0.021 (274) |
| tendencia | — | — | +0.013 (777) | -0.032 (1315) | -0.011 (108) | +0.081 (613) | -0.066 (162) | +0.068 (644) | +0.033 (855) | -0.106 (103) |

## 5. Supervivencia prop

**Micro**

Bootstrap por bloques de 5 días del P&L diario OOS (incluye días sin operar), 1.000 trayectorias de 60 días hábiles, 1–10 contratos, tres firmas. Métrica de decisión: `aprob_%` (aprueba antes de incumplir) contra `muere_antes_%`. **Solo cuenta como decisión lo que pasó la puerta; el resto es informativo.**

| Celda | Uso | Firma | Verificada | Contratos | Aprueba % | Muere antes % | Días medianos | P&L medio | P&L p10 |
|---|---|---|---|---|---|---|---|---|---|
| MNQ_gmm_base_liquidity_sweep | solo informativo | topstep_50k_combine ← | sí | 8 | 27.4 | 69.1 | 21 | 1,017 | -2,194 |
| MNQ_gmm_base_liquidity_sweep | solo informativo | apex_50k_intraday | NO | 3 | 10.6 | 54.0 | 40 | 291 | -1,700 |
| MNQ_gmm_base_liquidity_sweep | solo informativo | mffu_50k_rapid_eod | NO | 6 | 6.7 | 67.0 | 41 | 353 | -2,337 |
| MNQ_gmm_base_opening_range_5m | solo informativo | topstep_50k_combine ← | sí | 10 | 28.2 | 70.8 | 13 | 1,987 | -2,150 |
| MNQ_gmm_base_opening_range_5m | solo informativo | apex_50k_intraday | NO | 4 | 10.7 | 86.0 | 28 | -103 | -1,963 |
| MNQ_gmm_base_opening_range_5m | solo informativo | mffu_50k_rapid_eod | NO | 6 | 11.5 | 77.9 | 30 | -256 | -2,488 |

← = combinación firma/tamaño que maximiza la probabilidad de aprobar sin incumplir dentro de la celda. Tabla completa: `prop_sizing.csv`.

Las reglas en `config/propfirms.json` con confianza ≠ alta están marcadas **NO verificadas** (columna *Verificada*). Antes de cualquier decisión con dinero hay que confirmarlas en el help center oficial (`references/verificacion-reglas.md`).

## 6. Limitaciones

- Barras de 1 minuto: el orden stop/objetivo dentro de la barra es desconocido (se asume stop) y MAE/MFE es aproximación OHLC. Sesgo conservador (~−0.03R medido en C2).
- Serie continua por volumen sin ajuste de roll; se excluye el primer día RTH de cada contrato (`datos/VALIDACION.md`).
- Slippage fijo por tick; en apertura y noticias el real puede ser mayor que el escenario de estrés.
- Comisión fija $1.24 RT/contrato; la de cada firma puede diferir.
- La muestra micro empieza en mayo de 2019 (MES/MNQ). ES/NQ desde 2010 NO se descargaron: el costo total (US$60.18) superaba el tope autorizado de US$25; se descargó solo MES+MNQ (US$19.12).
- El clasificador GMM se ajusta por pliegue (120 días): sus etiquetas no son comparables entre pliegues.
- Multiplicidad: p_corr castiga grilla × pliegues; con 5–7 años son V≈200–500 por celda y exige t≈3.6–3.8. Un edge real pequeño (+0.1R) rara vez pasa esta puerta (C5). Es una decisión de diseño pendiente de Esteban, no se cambia después de ver resultados.

## 7. Recomendación de siguiente paso

1. **No comprar ninguna evaluación.** La puerta de capital (`references/risk-rules.md`) no se cumple.
2. Decisión metodológica pendiente de Esteban (antes de nuevas corridas): mantener V = grilla × pliegues o pasar a V = celdas (propuesta en `state/rules-changed.md`). La columna p_global muestra qué habría cambiado; adoptarla ahora, después de ver resultados, está prohibido por diseño.
3. Hipótesis nuevas solo con argumento de edge bruto ≥ 0.25R o costo relativo menor (barras de 5–15 min, menos trades, stops más amplios). Pre-registrar en `state/edge-log.md` antes de correr.
4. Si se quiere más muestra: historia larga ES/NQ (US$41) requiere nueva autorización de gasto.

## 8. Notas del analista

Interpretación de Hermes sobre la corrida `output/fase1_micro` (2026-10-08). Los
números citados están en `veredictos.csv`, `matriz.csv` y los `regimen_/hora_/anio_*.csv`.

- **Las reversiones en 1 minuto pierden de forma sistemática en MES.** vwap_reversion
  y vwap_target dan t ≈ −5 a −8 con n > 1.000 (−0.18 a −0.23R). No es ruido ni
  solo costo: la entrada "al volver dentro de la banda" compra justo cuando el
  movimiento continúa. En MNQ el mismo patrón es menos negativo (−0.03 a −0.08R).
- **Bajar el costo relativo ayuda, pero no alcanza.** opening_range_5m mejora a
  opening_range en ~0.1R por trade (MES: −0.14 → −0.03R; MNQ: −0.06 → −0.01R),
  exactamente la magnitud que la calibración C3 atribuía a los costos. Lo que queda
  después es ≈ 0 o negativo: la ruptura del rango de apertura no tiene edge bruto
  medible en esta muestra.
- **Momentum primera→última media hora (H4):** −0.05R (MES) y −0.02R (MNQ) con
  n ≈ 1.670 y cero parámetros libres. El efecto de Gao et al. (2018), si existe en
  estos años, no sobrevive a un stop de un rango de apertura y a los costos de 4 micros.
- **Las dos celdas con R > 0** (MNQ/gmm liquidity_sweep +0.064R, MNQ/gmm
  opening_range_5m +0.021R) no son candidatas: p_1cola 0.09 y 0.28 sin corregir,
  la segunda es negativa en USD, y elegirlas por mirar la tabla sería búsqueda
  múltiple no registrada. La supervivencia prop lo confirma: ≤ 28% de aprobar en 60
  días con 54–86% de incumplir antes.
- **Por hora:** no hay ninguna franja con n ≥ 200 y expectancy positiva en ninguna
  estrategia de MES. En MNQ, 11:00 ET para vwap_target (+0.165R, n=85) y 09:00 ET
  para liquidity_sweep (+0.007R, n=206) no alcanzan ni la muestra ni la magnitud.
  Las celdas de 12:00 ET (n < 25) son residuales de la ventana y no se leen.
- **Por año:** no hay un año en que las seis familias sean positivas a la vez; los
  años "buenos" de una celda (p. ej. vwap_target MNQ 2025, +0.89R con n=15) son
  muestras diminutas. La degradación IS→OOS > 1 en la mayoría de celdas dice que
  el grid search eligió ruido en cada pliegue.
- **Por régimen:** con reglas, liquidity_sweep en MNQ/tendencia da +0.08R (n=613)
  y opening_range_5m en MNQ/tendencia +0.03R (n=855): son los únicos subconjuntos
  con n > 200 y R > 0, y ambos están lejos de la significancia una vez contada la
  búsqueda. Serían, como mucho, insumo para UNA hipótesis nueva pre-registrada,
  no una conclusión.
- **Qué cambia la propuesta de multiplicidad:** nada en esta ronda. p_global_V20 = 1
  en las 20 celdas porque los p sin corregir ya son ≥ 0.09.

---

*Generado por `hermes reporte`. Cada número sale de un archivo en `output/`. Se habla en expectancy, distribuciones y probabilidad de supervivencia; no hay proyección de retornos.*
