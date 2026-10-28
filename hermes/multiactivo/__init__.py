"""
Hermes — multiactivo (Fase 2, 2026-10-27)
Investigación y bots para cuatro instrumentos CFD de BlackBull: Nasdaq (USTEC.f), S&P 500 (US500.f),
oro (XAUUSD) y euro-dólar (EURUSD), en barras de 15 minutos.

  datos.py        descarga del MT5 (gratis, 100.000 barras M15 ≈ 4 años) y futuros CME ya comprados
  mapas.py        mapas de calor de movimientos grandes por hora × día y por sesión (solo exploración)
  estrategias.py  hipótesis H15–H19 pre-registradas en state/edge-log.md (mismo código en backtest y en vivo)
  backtest.py     simulación con spread real por hora, escenarios base/estrés, p corregido, piloto y holdout
"""
