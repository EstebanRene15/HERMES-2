# REPORTE FASE 1 — Hermes v1.3.0

**Fecha:** 2026-10-08 18:50 ET (17:50 COL) · **Motor:** v1.4 · **Commit:** `013f8bd7e9` · **Autonomía:** nivel 1 · **Hermes no ejecuta órdenes.**

Corrida micro: `output\fase1_micro` · historia larga ES/NQ: **no corrida** (ver limitaciones) · tramo: `output\ronda3_piloto` · tramo: `output\ronda4_piloto`

---

## 1. Resumen ejecutivo

- **Ninguna celda pasa la puerta de Fase 1.** Ninguna combinación estrategia × contrato × clasificador cumple n_oos ≥ 200, expectancy > 0 neta de costos y p corregido < 0.05 en base **y** estrés. Es un resultado válido y final para estas hipótesis: no se "pasa igual con la mejor".
- Datos reales: MES 1815 días RTH (2019-05-06 → 2026-10-07, 102 días excluidos); MNQ 1814 días RTH (2019-05-06 → 2026-10-07, 103 días excluidos).
- Se evaluaron **26 celdas de selección** y **5638 variantes** de backtest in-sample (grilla × pliegues, sumadas sobre todas las celdas; el estrés no cuenta como búsqueda). La corrección del motor (Šidák por celda) es la que manda; la columna p_global es la propuesta NO aplicada de `rules-changed.md`, mostrada solo como referencia.
- Mejor expectancy OOS base en micro: opening_range_5m/MNQ/gmm con +0.0051R (n=954, p_corr 1.0000, veredicto NO PASA).
- Todas las señales de `hermes senal` para celdas que no pasaron salen **NO EJECUTABLES** (tamaño 0).

## 2a. Veredictos — micro (MES/MNQ reales)

Puerta: n_oos ≥ 200, expectancy > 0 neta de costos, p corregido < 0.05 en base (0.5 tick/lado) **y** estrés (1.0 tick/lado). Comisión $1.24 RT/contrato, 4 contratos. Walk-forward IS 120 d / OOS 30 d rodante.

| Estrategia | Contrato | Clasif. | n_oos | exp base (R) | exp base (USD) | p_corr base | p_global V20 base | exp estrés (R) | p_corr estrés | degr. IS→OOS | variantes | Veredicto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| vwap_reversion | MES | reglas | 2552 | -0.2182 | -14.19 | 1.0000 | 1.0000 | -0.2982 | 1.0000 | -38% | 448 | **NO PASA** |
| vwap_reversion | MES | gmm | 2023 | -0.1853 | -12.46 | 1.0000 | 1.0000 | -0.2580 | 1.0000 | -66% | 448 | **NO PASA** |
| opening_range | MES | reglas | 1511 | -0.1637 | -15.50 | 1.0000 | 1.0000 | -0.2324 | 1.0000 | -111% | 336 | **NO PASA** |
| opening_range | MES | gmm | 1641 | -0.1792 | -15.48 | 1.0000 | 1.0000 | -0.2384 | 1.0000 | -62% | 336 | **NO PASA** |
| liquidity_sweep | MES | reglas | 667 | -0.1425 | -6.31 | 1.0000 | 1.0000 | -0.1997 | 1.0000 | -32% | 224 | **NO PASA** |
| liquidity_sweep | MES | gmm | 780 | -0.2219 | -12.58 | 1.0000 | 1.0000 | -0.2799 | 1.0000 | -44% | 224 | **NO PASA** |
| momentum_intradia | MES | ninguno | 1669 | -0.0386 | -16.15 | 1.0000 | 1.0000 | -0.0544 | 1.0000 | -2% | 56 | **NO PASA** |
| opening_range_5m | MES | reglas | 1235 | -0.0340 | -8.22 | 1.0000 | 1.0000 | -0.0467 | 1.0000 | 245% | 224 | **NO PASA** |
| opening_range_5m | MES | gmm | 1077 | -0.0057 | -1.52 | 1.0000 | 1.0000 | -0.0324 | 1.0000 | 120% | 224 | **NO PASA** |
| vwap_target | MES | ninguno | 997 | -0.2649 | -14.13 | 1.0000 | 1.0000 | -0.3457 | 1.0000 | -18% | 224 | **NO PASA** |
| vwap_reversion | MNQ | reglas | 1928 | -0.0604 | -7.03 | 1.0000 | 1.0000 | -0.0835 | 1.0000 | 524% | 448 | **NO PASA** |
| vwap_reversion | MNQ | gmm | 2066 | -0.0688 | -4.53 | 1.0000 | 1.0000 | -0.0635 | 1.0000 | 257% | 448 | **NO PASA** |
| opening_range | MNQ | reglas | 1529 | -0.0606 | -15.67 | 1.0000 | 1.0000 | -0.0682 | 1.0000 | 217% | 336 | **NO PASA** |
| opening_range | MNQ | gmm | 1567 | -0.0649 | -19.18 | 1.0000 | 1.0000 | -0.0853 | 1.0000 | 316% | 336 | **NO PASA** |
| liquidity_sweep | MNQ | reglas | 615 | -0.0289 | -11.15 | 1.0000 | 1.0000 | -0.0466 | 1.0000 | 90% | 224 | **NO PASA** |
| liquidity_sweep | MNQ | gmm | 804 | -0.0000 | -10.79 | 1.0000 | 1.0000 | -0.0122 | 1.0000 | 143% | 224 | **NO PASA** |
| momentum_intradia | MNQ | ninguno | 1676 | -0.0157 | -18.20 | 1.0000 | 1.0000 | -0.0186 | 1.0000 | 4% | 56 | **NO PASA** |
| opening_range_5m | MNQ | reglas | 1259 | -0.0182 | -25.52 | 1.0000 | 1.0000 | -0.0260 | 1.0000 | 116% | 224 | **NO PASA** |
| opening_range_5m | MNQ | gmm | 954 | +0.0051 | -25.79 | 1.0000 | 1.0000 | -0.0008 | 1.0000 | 90% | 224 | **NO PASA** |
| vwap_target | MNQ | ninguno | 362 | -0.1076 | -15.30 | 1.0000 | 1.0000 | -0.1331 | 1.0000 | 1276% | 224 | **NO PASA** |

Fuente: `output\fase1_micro\veredictos.csv` · `matriz.csv` tiene la fila completa por escenario.

## 2b. Veredictos — corrida con tramo `ronda3_piloto` (--desde/--hasta; ver línea Tramo)

Puerta: n_oos ≥ 200, expectancy > 0 neta de costos, p corregido < 0.05 en base (0.5 tick/lado) **y** estrés (1.0 tick/lado). Comisión $1.24 RT/contrato, 4 contratos. Walk-forward IS 120 d / OOS 30 d rodante.

Tramo: MES 2019-05-06 → 2022-12-30 (896 sesiones, primer OOS 2019-10-29); MNQ 2019-05-06 → 2022-12-30 (896 sesiones, primer OOS 2019-10-29). Estrategia pre-registrada en `state/edge-log.md` (piloto en exploración; la confirmación 2023→ solo se corre si el piloto pasa su criterio). H1–H6 no se repiten.

| Estrategia | Contrato | Clasif. | n_oos | exp base (R) | exp base (USD) | p_corr base | p_global V2 base | exp estrés (R) | p_corr estrés | degr. IS→OOS | variantes | Veredicto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| momentum_cierre | MES | ninguno | 315 | -0.0031 | +6.48 | 1.0000 | 1.0000 | -0.0154 | 1.0000 | 4% | 25 | **NO PASA** |
| momentum_cierre | MNQ | ninguno | 329 | +0.0046 | +18.53 | 1.0000 | 1.0000 | +0.0017 | 1.0000 | -44% | 25 | **NO PASA** |

Fuente: `output\ronda3_piloto\veredictos.csv` · `matriz.csv` tiene la fila completa por escenario.

## 2c. Veredictos — corrida con tramo `ronda4_piloto` (--desde/--hasta; ver línea Tramo)

Puerta: n_oos ≥ 200, expectancy > 0 neta de costos, p corregido < 0.05 en base (0.5 tick/lado) **y** estrés (1.0 tick/lado). Comisión $1.24 RT/contrato, 4 contratos. Walk-forward IS 120 d / OOS 30 d rodante.

Tramo: MES 2019-05-06 → 2022-12-30 (896 sesiones, primer OOS 2019-10-29); MNQ 2019-05-06 → 2022-12-30 (896 sesiones, primer OOS 2019-10-29). Estrategia pre-registrada en `state/edge-log.md` (piloto en exploración; la confirmación 2023→ solo se corre si el piloto pasa su criterio). H1–H6 no se repiten.

| Estrategia | Contrato | Clasif. | n_oos | exp base (R) | exp base (USD) | p_corr base | p_global V4 base | exp estrés (R) | p_corr estrés | degr. IS→OOS | variantes | Veredicto |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| compresion_15m | MES | ninguno | 1090 | -0.1596 | -18.11 | 1.0000 | 1.0000 | -0.2029 | 1.0000 | -13% | 25 | **NO PASA** |
| vwap_pullback | MES | ninguno | 788 | -0.2110 | -12.52 | 1.0000 | 1.0000 | -0.2877 | 1.0000 | 15% | 25 | **NO PASA** |
| compresion_15m | MNQ | ninguno | 964 | -0.0229 | +7.62 | 1.0000 | 1.0000 | -0.0334 | 1.0000 | -5035% | 25 | **NO PASA** |
| vwap_pullback | MNQ | ninguno | 780 | +0.0527 | +11.85 | 0.9963 | 1.0000 | +0.0356 | 0.9998 | -9% | 25 | **NO PASA** |

Fuente: `output\ronda4_piloto\veredictos.csv` · `matriz.csv` tiene la fila completa por escenario.

## 3. Calibración del pipeline (Hermes probándose a sí mismo)

| Prueba | Resultado | Lectura |
|---|---|---|
| Nulo sin costos (227 corridas) | FPR sin corregir 0.9%; motor 0.0%; V=12 0.0% | exp OOS media -0.069R: la puerta no fabrica edges |
| Nulo con costos (55 corridas) | exp OOS media -0.142R; falsos positivos 0/55 | sin edge se pierde lo que cuestan los costos |
| Control positivo drift 0.02 (4 semillas) | exp media -0.055R, n≈708, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.04 (4 semillas) | exp media -0.038R, n≈711, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.08 (4 semillas) | exp media +0.028R, n≈721, pasa 0/4 | potencia del pipeline |
| Control positivo drift 0.15 (4 semillas) | exp media +0.176R, n≈735, pasa 1/4 | potencia del pipeline |

Archivos: `output/calibracion/`. Detalle en `state/edge-log.md` (C1–C5).

## 4. Análisis por régimen, hora y año (escenario base, OOS)

Celdas: exp OOS en R (n). Clasificador por reglas; las estrategias sin régimen aparecen una sola vez. Hora en ET; la columna COL es la hora Colombia modal (ET−1 en verano de EE. UU., igual en invierno).

### MES — micro

**Por hora de entrada**

| Hora ET | Hora COL | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|---|
| 9 | 8 | -0.246 (941) | — | -0.202 (253) | — | — | -0.253 (329) |
| 10 | 9 | -0.185 (1014) | -0.148 (1293) | -0.173 (257) | — | -0.042 (1007) | -0.213 (420) |
| 11 | 10 | -0.240 (588) | -0.255 (218) | -0.027 (152) | — | +0.001 (228) | -0.412 (242) |
| 12 | 11 | +0.321 (9) | — | +0.907 (5) | — | — | +1.406 (6) |
| 15 | 14 | — | — | — | -0.039 (1669) | — | — |

**Por año**

| Año | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|
| 2019 | -0.429 (93) | -0.340 (32) | +0.180 (19) | +0.018 (39) | -0.422 (22) | -0.369 (124) |
| 2020 | -0.153 (333) | -0.161 (219) | -0.261 (51) | -0.051 (241) | -0.033 (183) | -0.356 (39) |
| 2021 | -0.300 (409) | -0.189 (204) | -0.175 (109) | -0.039 (246) | -0.032 (165) | -0.291 (295) |
| 2022 | -0.049 (148) | -0.195 (252) | +0.373 (38) | -0.051 (246) | -0.074 (209) | — |
| 2023 | -0.309 (585) | -0.178 (212) | -0.192 (137) | +0.026 (241) | -0.056 (171) | -0.260 (312) |
| 2024 | -0.128 (528) | -0.183 (209) | -0.109 (116) | -0.063 (245) | +0.005 (171) | -0.176 (210) |
| 2025 | -0.078 (239) | -0.105 (224) | -0.143 (109) | -0.046 (240) | +0.003 (183) | -1.153 (1) |
| 2026 | -0.317 (217) | -0.087 (159) | -0.294 (88) | -0.062 (171) | +0.018 (131) | +0.027 (16) |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | vwap_reversion (reglas) | vwap_reversion (gmm) | opening_range (reglas) | opening_range (gmm) | liquidity_sweep (reglas) | liquidity_sweep (gmm) | momentum_intradia (ninguno) | opening_range_5m (reglas) | opening_range_5m (gmm) | vwap_target (ninguno) |
|---|---|---|---|---|---|---|---|---|---|---|
| expansion | — | — | -0.171 (614) | -0.222 (842) | — | — | +0.022 (230) | -0.097 (523) | -0.030 (522) | -0.127 (84) |
| rango | -0.218 (2552) | -0.185 (2023) | — | — | -0.182 (513) | -0.218 (472) | -0.045 (1285) | — | — | -0.308 (680) |
| tendencia | — | — | -0.159 (897) | -0.134 (799) | -0.012 (154) | -0.228 (308) | -0.075 (154) | +0.012 (712) | +0.017 (555) | -0.189 (233) |

### MNQ — micro

**Por hora de entrada**

| Hora ET | Hora COL | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|---|
| 9 | 8 | -0.061 (817) | — | +0.058 (227) | — | — | -0.170 (143) |
| 10 | 9 | -0.100 (663) | -0.064 (1325) | -0.014 (236) | — | -0.012 (1034) | -0.149 (139) |
| 11 | 10 | +0.010 (434) | -0.041 (204) | -0.184 (146) | — | -0.045 (225) | +0.056 (75) |
| 12 | 11 | -0.345 (14) | — | -0.156 (6) | — | — | +0.380 (5) |
| 15 | 14 | — | — | — | -0.016 (1676) | — | — |

**Por año**

| Año | vwap_reversion | opening_range | liquidity_sweep | momentum_intradia | opening_range_5m | vwap_target |
|---|---|---|---|---|---|---|
| 2019 | -0.558 (48) | -0.231 (29) | +0.124 (21) | +0.104 (40) | -0.451 (24) | -0.093 (128) |
| 2020 | +0.009 (126) | -0.169 (234) | +0.036 (53) | +0.014 (240) | -0.164 (198) | -0.614 (8) |
| 2021 | -0.092 (402) | -0.057 (212) | -0.081 (97) | -0.051 (247) | +0.100 (179) | -0.520 (30) |
| 2022 | -0.186 (124) | +0.025 (250) | +0.444 (14) | -0.001 (246) | +0.033 (219) | — |
| 2023 | -0.105 (406) | -0.080 (215) | -0.065 (123) | -0.041 (243) | -0.001 (169) | -0.126 (90) |
| 2024 | +0.072 (503) | +0.065 (213) | -0.045 (125) | -0.022 (246) | +0.035 (174) | +0.046 (106) |
| 2025 | -0.085 (201) | -0.076 (212) | -0.156 (103) | +0.002 (241) | -0.027 (161) | — |
| 2026 | -0.059 (118) | -0.129 (164) | +0.114 (79) | -0.034 (173) | -0.046 (135) | — |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | vwap_reversion (reglas) | vwap_reversion (gmm) | opening_range (reglas) | opening_range (gmm) | liquidity_sweep (reglas) | liquidity_sweep (gmm) | momentum_intradia (ninguno) | opening_range_5m (reglas) | opening_range_5m (gmm) | vwap_target (ninguno) |
|---|---|---|---|---|---|---|---|---|---|---|
| expansion | — | — | -0.137 (753) | -0.090 (877) | — | — | -0.009 (207) | -0.109 (616) | -0.026 (493) | -0.146 (62) |
| rango | -0.060 (1928) | -0.069 (2066) | — | — | -0.050 (485) | -0.035 (456) | -0.010 (1307) | — | — | -0.051 (212) |
| tendencia | — | — | +0.014 (776) | -0.033 (690) | +0.050 (130) | +0.046 (348) | -0.067 (162) | +0.069 (643) | +0.039 (461) | -0.218 (88) |

### MES — ronda3_piloto

**Por hora de entrada**

| Hora ET | Hora COL | momentum_cierre |
|---|---|---|
| 15 | 14 | -0.003 (315) |

**Por año**

| Año | momentum_cierre |
|---|---|
| 2019 | -0.123 (12) |
| 2020 | -0.017 (95) |
| 2021 | -0.048 (102) |
| 2022 | +0.066 (106) |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | momentum_cierre (ninguno) |
|---|---|
| expansion | +0.089 (89) |
| rango | -0.064 (187) |
| tendencia | +0.077 (39) |

### MNQ — ronda3_piloto

**Por hora de entrada**

| Hora ET | Hora COL | momentum_cierre |
|---|---|---|
| 15 | 14 | +0.005 (329) |

**Por año**

| Año | momentum_cierre |
|---|---|
| 2019 | +0.091 (16) |
| 2020 | -0.001 (90) |
| 2021 | -0.047 (115) |
| 2022 | +0.051 (108) |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | momentum_cierre (ninguno) |
|---|---|
| expansion | +0.133 (73) |
| rango | -0.048 (213) |
| tendencia | +0.049 (43) |

### MES — ronda4_piloto

**Por hora de entrada**

| Hora ET | Hora COL | compresion_15m | vwap_pullback |
|---|---|---|---|
| 10 | 9 | -0.207 (242) | -0.192 (623) |
| 11 | 10 | -0.084 (248) | -0.160 (86) |
| 12 | 11 | -0.130 (235) | -0.323 (43) |
| 13 | 12 | -0.339 (184) | -0.418 (26) |
| 14 | 13 | -0.055 (181) | -0.823 (10) |

**Por año**

| Año | compresion_15m | vwap_pullback |
|---|---|---|
| 2019 | -0.220 (64) | -0.364 (47) |
| 2020 | -0.142 (333) | -0.113 (267) |
| 2021 | -0.158 (376) | -0.359 (241) |
| 2022 | -0.167 (317) | -0.140 (233) |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | compresion_15m (ninguno) | vwap_pullback (ninguno) |
|---|---|---|
| expansion | -0.006 (212) | -0.111 (316) |
| rango | -0.192 (859) | -0.284 (434) |
| tendencia | -0.404 (19) | -0.210 (38) |

### MNQ — ronda4_piloto

**Por hora de entrada**

| Hora ET | Hora COL | compresion_15m | vwap_pullback |
|---|---|---|---|
| 10 | 9 | +0.055 (217) | +0.067 (611) |
| 11 | 10 | +0.032 (217) | -0.049 (84) |
| 12 | 11 | -0.114 (219) | +0.076 (50) |
| 13 | 12 | -0.140 (162) | -0.423 (19) |
| 14 | 13 | +0.045 (149) | +0.546 (16) |

**Por año**

| Año | compresion_15m | vwap_pullback |
|---|---|---|
| 2019 | -0.239 (62) | -0.175 (43) |
| 2020 | +0.007 (301) | +0.065 (261) |
| 2021 | -0.093 (325) | +0.149 (251) |
| 2022 | +0.075 (276) | -0.025 (225) |

**Por régimen (etiqueta del clasificador al entrar)**

| Régimen | compresion_15m (ninguno) | vwap_pullback (ninguno) |
|---|---|---|
| expansion | +0.056 (223) | +0.048 (367) |
| rango | -0.035 (726) | +0.045 (365) |
| tendencia | -0.597 (15) | +0.148 (48) |

## 4b. Fase 1b — mapa de anomalías (exploración con holdout)

Tramo de exploración hasta 2022-12-30 (MES 896 días; MNQ 896 días); el tramo posterior queda intocable. **199 pruebas**, umbral pre-registrado |t| ≥ 3.5 y ≥ 1.0 tick neto: **0 candidatas**. Pre-registro y lectura en `state/edge-log.md`; gráficos en `output/graficos/`.

| Ítem | Contrato | Prueba | n | Efecto | Unidad | t | Neto (ticks) |
|---|---|---|---|---|---|---|---|
| 6_lead_lag | MES→MNQ | corr_k+0 | 346149 | +0.918 | corr | +1363.5 | n/d |
| 1_autocorr | MNQ | rho_h1 | 347581 | +0.027 | corr | +15.8 | n/d |
| 6_lead_lag | MES→MNQ | corr_k+1 | 345259 | +0.021 | corr | +12.6 | n/d |
| 6_lead_lag | MNQ→MES | corr_k-1 | 345259 | +0.020 | corr | +11.7 | n/d |
| 1_autocorr | MNQ | continuacion_h1 | 347581 | +0.507 | ticks | +9.9 | -2.97 |
| 6_lead_lag | MES→MNQ | corr_k+2 | 344369 | -0.015 | corr | -8.6 | n/d |
| 6_lead_lag | MNQ→MES | corr_k-2 | 344369 | -0.013 | corr | -7.5 | n/d |
| 6_lead_lag | MNQ | ret1m_MNQ_en_direccion_MES_k1 | 308748 | +0.417 | ticks | +7.2 | -3.06 |
| 6_lead_lag | MES | ret1m_MES_en_direccion_MNQ_k1 | 336098 | +0.095 | ticks | +7.0 | -1.90 |
| 1_autocorr | MNQ | rho_h5 | 68085 | -0.026 | corr | -6.9 | n/d |

Las 10 pruebas con mayor |t|. Costo de un round-turn de 1 contrato en ticks: MES 2.0, MNQ 3.5, MGC 2.3. La columna *Neto* descuenta ese costo en las pruebas operables. La interpretación está en las notas del analista (§8). Fuente: `output/exploracion/resumen.csv`.

## 5. Supervivencia prop

**Micro**

Bootstrap por bloques de 5 días del P&L diario OOS (incluye días sin operar), 1.000 trayectorias de 60 días hábiles, 1–10 contratos, tres firmas. Métrica de decisión: `aprob_%` (aprueba antes de incumplir) contra `muere_antes_%`. **Solo cuenta como decisión lo que pasó la puerta; el resto es informativo.**

| Celda | Uso | Firma | Verificada | Contratos | Aprueba % | Muere antes % | Días medianos | P&L medio | P&L p10 |
|---|---|---|---|---|---|---|---|---|---|
| MNQ_gmm_base_opening_range_5m | solo informativo | topstep_50k_combine ← | sí | 8 | 20.5 | 78.0 | 14 | 78 | -2,208 |
| MNQ_gmm_base_opening_range_5m | solo informativo | apex_50k_intraday | NO | 4 | 9.4 | 87.9 | 26 | -166 | -1,959 |
| MNQ_gmm_base_opening_range_5m | solo informativo | mffu_50k_rapid_eod | NO | 6 | 8.3 | 81.9 | 27 | -594 | -2,733 |

← = combinación firma/tamaño que maximiza la probabilidad de aprobar sin incumplir dentro de la celda. Tabla completa: `prop_sizing.csv`.

**Ronda3_piloto**

Bootstrap por bloques de 5 días del P&L diario OOS (incluye días sin operar), 1.000 trayectorias de 60 días hábiles, 1–10 contratos, tres firmas. Métrica de decisión: `aprob_%` (aprueba antes de incumplir) contra `muere_antes_%`. **Solo cuenta como decisión lo que pasó la puerta; el resto es informativo.**

| Celda | Uso | Firma | Verificada | Contratos | Aprueba % | Muere antes % | Días medianos | P&L medio | P&L p10 |
|---|---|---|---|---|---|---|---|---|---|
| MNQ_ninguno_base_momentum_cierre | solo informativo | topstep_50k_combine ← | sí | 6 | 21.5 | 62.2 | 31 | 222 | -2,066 |
| MNQ_ninguno_base_momentum_cierre | solo informativo | apex_50k_intraday | NO | 4 | 13.2 | 47.5 | 36 | 313 | -1,759 |
| MNQ_ninguno_base_momentum_cierre | solo informativo | mffu_50k_rapid_eod | NO | 8 | 9.4 | 61.9 | 34 | 535 | -2,470 |

← = combinación firma/tamaño que maximiza la probabilidad de aprobar sin incumplir dentro de la celda. Tabla completa: `prop_sizing.csv`.

**Ronda4_piloto**

Bootstrap por bloques de 5 días del P&L diario OOS (incluye días sin operar), 1.000 trayectorias de 60 días hábiles, 1–10 contratos, tres firmas. Métrica de decisión: `aprob_%` (aprueba antes de incumplir) contra `muere_antes_%`. **Solo cuenta como decisión lo que pasó la puerta; el resto es informativo.**

| Celda | Uso | Firma | Verificada | Contratos | Aprueba % | Muere antes % | Días medianos | P&L medio | P&L p10 |
|---|---|---|---|---|---|---|---|---|---|
| MNQ_ninguno_base_vwap_pullback | solo informativo | topstep_50k_combine ← | sí | 4 | 25.6 | 66.6 | 27 | 439 | -2,041 |
| MNQ_ninguno_base_vwap_pullback | solo informativo | apex_50k_intraday | NO | 3 | 14.3 | 73.7 | 35 | 261 | -1,742 |
| MNQ_ninguno_base_vwap_pullback | solo informativo | mffu_50k_rapid_eod | NO | 4 | 11.7 | 65.2 | 38 | 426 | -2,101 |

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

Interpretación de Hermes sobre la corrida `output/fase1_micro` (2026-10-08, motor
v1.4 con fills conservadores). Los números citados están en `veredictos.csv`,
`matriz.csv` y los `regimen_/hora_/anio_*.csv`.

- **Las reversiones en 1 minuto pierden de forma sistemática en MES.** vwap_reversion
  y vwap_target dan t ≈ −5 a −8 con n ≈ 1.000–2.500 (−0.19 a −0.26R). No es ruido ni
  solo costo: la entrada "al volver dentro de la banda" compra justo cuando el
  movimiento continúa. En MNQ el mismo patrón es menos negativo (−0.06 a −0.11R).
- **Bajar el costo relativo ayuda, pero no alcanza.** opening_range_5m mejora a
  opening_range en ~0.1R por trade (MES: −0.16 → −0.03R; MNQ: −0.06 → −0.02R),
  la magnitud que la calibración C3 atribuía a los costos. Lo que queda después es
  ≈ 0 o negativo: la ruptura del rango de apertura no tiene edge bruto medible.
- **Momentum primera→última media hora (H4):** −0.04R (MES) y −0.02R (MNQ) con
  n ≈ 1.670 y cero parámetros libres. El efecto de Gao et al. (2018), si existe en
  estos años, no sobrevive a un stop de un rango de apertura y a los costos de 4 micros.
- **La única celda con R > 0** (MNQ/gmm opening_range_5m +0.005R, p_1cola 0.45,
  P&L medio −$26 por trade) es ruido. Con el motor v1.3 (fills optimistas) había dos
  celdas marginalmente positivas; con fills realistas la mejor (liquidity_sweep
  MNQ/gmm) quedó en 0.000R. La supervivencia prop lo confirma: ≤ 21% de aprobar en
  60 días con 78–88% de incumplir antes.
- **Por hora:** no hay franja con n ≥ 200 y expectancy positiva en MES. En MNQ las
  pocas franjas positivas tienen n < 100 o magnitud < 0.1R. Las celdas de 12:00 ET
  (n < 25) son residuales de la ventana y no se leen.
- **Por año:** ningún año es positivo para las seis familias a la vez; los años
  "buenos" de una celda son muestras diminutas. La degradación IS→OOS > 1 en la
  mayoría de celdas dice que el grid search eligió ruido en cada pliegue.
- **Por régimen:** con el clasificador por reglas, el único subconjunto con n > 200 y
  R ≥ 0 de magnitud apreciable es liquidity_sweep en MNQ/tendencia (ver
  `regimen_MNQ_reglas_base_liquidity_sweep.csv`), lejos de la significancia una vez
  contada la búsqueda. Sería, como mucho, insumo para UNA hipótesis nueva
  pre-registrada, no una conclusión.
- **Qué cambia la propuesta de multiplicidad:** nada en esta ronda. p_global_V20 = 1
  en las 20 celdas porque los p sin corregir ya son ≥ 0.45.
- **Fase 1b (exploración con holdout):** 199 pruebas, 0 candidatas. La
  microestructura de 1 min (autocorrelación +0.027 en MNQ, lead-lag MES→MNQ 0.021 a
  1 min, reversión a 5 min) es real pero mide 0.1–0.5 ticks, por debajo del costo
  de un round-turn. H7–H9 descartadas por diseño (overnight prohibido por las tres
  firmas; muestra insuficiente para eventos sin ES/NQ; sin evidencia con costos
  para patrones de velas).

### Ronda 3 (2026-10-08): cribado de H8/H12 y piloto de H11

- **Método:** `/office-hours` + `/plan-eng-review` con lectura fría independiente
  (`docs/designs/hipotesis-h8-h11-h12.md`). De tres candidatas, dos se cribaron sin
  tocar datos: H8 (eventos CPI/NFP) porque la literatura muestra incorporación en
  5–10 min, porque ≈ 11 eventos por IS quedan bajo `min_trades_is = 30` (ningún pliegue
  válido ni con ES/NQ) y porque la potencia no alcanza; H12 (clímax de volumen) por signo
  ambiguo y sin evidencia intradía con costos. **Recomendación: no comprar ES/NQ por H8.**
- **H11 (`momentum_cierre`, Baltussen et al. 2021):** piloto pre-registrado sobre
  2019–2022 (tramo ya visto por la Fase 1b), 50 variantes, criterio Sharpe/trade ≥ 0.10.
  Resultado: MES −0.003R (n 315), MNQ +0.005R (n 329), Sharpe/trade −0.006 / +0.011.
  Cribada; la confirmación 2023→ no se tocó. Con stops de 0.5 ATR diario el 94–97 % de
  las salidas son por tiempo: la última media hora, condicionada a un día de movimiento
  ≥ 0.5 ATR, es una moneda al aire (win rate 48–49 %).
- **Lo que cambia la lectura del proyecto:** resuelto el costo relativo (0.01–0.02R), el
  límite es la potencia de la puerta con V = pliegues: un edge del tamaño publicado
  (Sharpe/trade 0.06–0.10) pasaría ≈ 10–20 % de las veces. Es una decisión de diseño de
  Esteban (multiplicidad), no un problema que se arregle con más hipótesis.

### Ronda 4 (2026-10-08): RR fijo 1:3 (H13 compresión de 15 min, H14 continuación en el VWAP)

- Pedido de Esteban: "estrategias donde pueda buscar un rr promedio 1:3". Se declaró antes de
  correr que el RR no crea edge (punto de equilibrio ≈ 28 % de aciertos con costo 0.1R) y se
  pre-registraron dos estructuras con stop natural y objetivo 3R, piloto en 2019–2022.
- Resultado (`output/ronda4_piloto`, 100 variantes): ninguna pasa. El objetivo de 3R se toca el
  15–26 % de las veces, lo que predice el azar con "stop primero". MES pierde con t ≈ −3.5 en
  ambas (stops de 6–8 puntos barridos por el ruido); MNQ queda en ≈ 0 (mejor celda:
  vwap_pullback +0.053R, Sharpe/trade 0.03). RR realizado en objetivo: 2.8–3.0R.
- Conclusión para Esteban: un RR 1:3 es alcanzable como forma de pago (los objetivos pagan
  ≈ 2.9R cuando se tocan), pero no hay estructura intradía en micros, en este catálogo, que
  acierte más del ≈ 28 % necesario. La decisión siguiente es de diseño, no de hipótesis.

---

*Generado por `hermes reporte`. Cada número sale de un archivo en `output/`. Se habla en expectancy, distribuciones y probabilidad de supervivencia; no hay proyección de retornos.*
