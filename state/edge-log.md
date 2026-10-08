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
