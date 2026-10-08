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
