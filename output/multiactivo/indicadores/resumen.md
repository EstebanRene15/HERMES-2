# Fase 4 — filtros de indicadores sobre los 4 bots (39 variantes)

Pre-registro: state/edge-log.md 2026-10-29 (commit 799c8e2). Exploración solamente salvo candidatas.
H18 con la salida de las 13:45 los días de FOMC (operativa vigente). Costos base 1,2 × spread, estrés 2,0 ×.

## nq_orb (H18 · NQ · 2019-05-06 → 2022-12-30)

Sin filtro: n 883, R base +0.028, estrés +0.004, p 0.208.

| Filtro | n | R base | R estrés | p | p Šidák | dejadas − quitadas (p) | piloto |
|---|---|---|---|---|---|---|---|
| F1 EMA50 a favor | 782 | +0.038 | +0.015 | 0.143 | 0.998 | +0.091 (0.45) | no |
| F2 EMA200 a favor | 627 | +0.046 | +0.023 | 0.123 | 0.994 | +0.062 (0.43) | no |
| F3 tendencia diaria (SMA20) a favor | 491 | +0.041 | +0.018 | 0.183 | 1.000 | +0.029 (0.67) | no |
| F4 RSI14 a favor (> 50 largo, < 50 corto) | 826 | +0.029 | +0.005 | 0.209 | 1.000 | +0.007 (0.97) | no |
| F5 RSI14 sin agotamiento (< 70 largo, > 30 corto) | 599 | -0.007 | -0.032 | 0.568 | 1.000 | -0.110 (0.13) | no |
| F6 ADX14 Wilder > 20 | 666 | +0.037 | +0.014 | 0.172 | 0.999 | +0.037 (0.66) | no |
| F7 MACD 12/26/9 a favor | 705 | +0.027 | +0.003 | 0.245 | 1.000 | -0.007 (0.93) | no |
| F8 rango estrecho (≤ mediana 20 días) | 449 | +0.027 | -0.002 | 0.296 | 1.000 | -0.001 (0.99) | no |
| F9 rango amplio (> mediana 20 días) | 415 | +0.031 | +0.015 | 0.251 | 1.000 | +0.006 (0.93) | no |
| F10 VWAP de sesión a favor | 824 | +0.041 | +0.018 | 0.120 | 0.993 | +0.200 (0.21) | no |

Mejor en exploración (mayor R en estrés): F2. Sin puerta no es evidencia.

## es_orb (H18 · ES · 2019-05-06 → 2022-12-30)

Sin filtro: n 890, R base -0.010, estrés -0.052, p 0.601.

| Filtro | n | R base | R estrés | p | p Šidák | dejadas − quitadas (p) | piloto |
|---|---|---|---|---|---|---|---|
| F1 EMA50 a favor | 759 | -0.004 | -0.047 | 0.539 | 1.000 | +0.038 (0.73) | no |
| F2 EMA200 a favor | 629 | +0.013 | -0.030 | 0.385 | 1.000 | +0.076 (0.37) | no |
| F3 tendencia diaria (SMA20) a favor | 498 | -0.040 | -0.085 | 0.792 | 1.000 | -0.069 (0.37) | no |
| F4 RSI14 a favor (> 50 largo, < 50 corto) | 818 | -0.013 | -0.056 | 0.636 | 1.000 | -0.048 (0.75) | no |
| F5 RSI14 sin agotamiento (< 70 largo, > 30 corto) | 658 | -0.040 | -0.085 | 0.820 | 1.000 | -0.118 (0.15) | no |
| F6 ADX14 Wilder > 20 | 658 | -0.008 | -0.051 | 0.577 | 1.000 | +0.004 (0.96) | no |
| F7 MACD 12/26/9 a favor | 694 | -0.022 | -0.065 | 0.702 | 1.000 | -0.057 (0.55) | no |
| F8 rango estrecho (≤ mediana 20 días) | 451 | -0.005 | -0.060 | 0.538 | 1.000 | +0.009 (0.91) | no |
| F9 rango amplio (> mediana 20 días) | 419 | -0.018 | -0.047 | 0.638 | 1.000 | -0.016 (0.83) | no |
| F10 VWAP de sesión a favor | 814 | -0.006 | -0.049 | 0.566 | 1.000 | +0.037 (0.81) | no |

Mejor en exploración (mayor R en estrés): F2. Sin puerta no es evidencia.

## xau_asia (H20 · XAU · 2022-08-15 → 2025-06-30)

Sin filtro: n 740, R base +0.035, estrés -0.002, p 0.231.

| Filtro | n | R base | R estrés | p | p Šidák | dejadas − quitadas (p) | piloto |
|---|---|---|---|---|---|---|---|
| F1 EMA50 a favor | 390 | +0.123 | +0.087 | 0.039 | 0.784 | +0.186 (0.05) | sí |
| F2 EMA200 a favor | 418 | +0.088 | +0.053 | 0.091 | 0.976 | +0.123 (0.19) | no |
| F3 tendencia diaria (SMA20) a favor | 467 | +0.054 | +0.020 | 0.179 | 1.000 | +0.053 (0.59) | no |
| F4 RSI14 a favor (> 50 largo, < 50 corto) | 395 | +0.055 | +0.019 | 0.202 | 1.000 | +0.044 (0.64) | no |
| F5 RSI14 sin agotamiento (< 70 largo, > 30 corto) | 703 | +0.045 | +0.007 | 0.179 | 1.000 | +0.197 (0.33) | no |
| F6 ADX14 Wilder > 20 | 397 | +0.009 | -0.024 | 0.440 | 1.000 | -0.055 (0.56) | no |
| F7 MACD 12/26/9 a favor | 383 | +0.091 | +0.054 | 0.081 | 0.963 | +0.117 (0.22) | no |
| F8 rango estrecho (≤ mediana 20 días) | 362 | +0.073 | +0.029 | 0.163 | 0.999 | +0.076 (0.42) | no |
| F9 rango amplio (> mediana 20 días) | 353 | +0.001 | -0.025 | 0.490 | 1.000 | -0.064 (0.50) | no |

Mejor en exploración (mayor R en estrés): F1. Sin puerta no es evidencia.

## eur_orb (H18 · EUR · 2022-10-31 → 2025-06-30)

Sin filtro: n 664, R base +0.006, estrés -0.059, p 0.447.

| Filtro | n | R base | R estrés | p | p Šidák | dejadas − quitadas (p) | piloto |
|---|---|---|---|---|---|---|---|
| F1 EMA50 a favor | 452 | -0.053 | -0.116 | 0.834 | 1.000 | -0.185 (0.07) | no |
| F2 EMA200 a favor | 412 | -0.060 | -0.124 | 0.852 | 1.000 | -0.174 (0.07) | no |
| F3 tendencia diaria (SMA20) a favor | 350 | -0.025 | -0.091 | 0.653 | 1.000 | -0.066 (0.48) | no |
| F4 RSI14 a favor (> 50 largo, < 50 corto) | 491 | -0.049 | -0.112 | 0.824 | 1.000 | -0.211 (0.05) | no |
| F5 RSI14 sin agotamiento (< 70 largo, > 30 corto) | 561 | -0.006 | -0.074 | 0.550 | 1.000 | -0.081 (0.51) | no |
| F6 ADX14 Wilder > 20 | 491 | +0.017 | -0.048 | 0.377 | 1.000 | +0.040 (0.71) | no |
| F7 MACD 12/26/9 a favor | 417 | -0.012 | -0.076 | 0.582 | 1.000 | -0.049 (0.61) | no |
| F8 rango estrecho (≤ mediana 20 días) | 344 | -0.080 | -0.162 | 0.883 | 1.000 | -0.179 (0.05) | no |
| F9 rango amplio (> mediana 20 días) | 300 | +0.087 | +0.038 | 0.092 | 0.976 | +0.148 (0.11) | no |
| F10 VWAP de sesión a favor | 445 | -0.060 | -0.122 | 0.862 | 1.000 | -0.200 (0.05) | no |

Mejor en exploración (mayor R en estrés): F9. Sin puerta no es evidencia.

## Holdout (1 candidatas)

- xau_asia F1: n 184, R base +0.139, estrés +0.132, p Šidák 0.111467: **NO PASA**

## Aplicación: ningún filtro pasa: los bots no cambian su decisión (regla 5).
