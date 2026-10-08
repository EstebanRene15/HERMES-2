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
