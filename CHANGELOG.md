# CHANGELOG — Hermes

## v1.0.0 — 2026-10-08

Primera versión de producción: herramienta de investigación y apoyo a decisiones,
reproducible, probada y documentada. **No ejecuta órdenes** (nivel de autonomía 1).

### Datos reales
- Descarga Databento (GLBX.MDP3, ohlcv-1m, serie continua `.v.0`) de MES y MNQ
  2019-05 → 2026-10 (US$19.12, dentro del tope autorizado). ES/NQ no descargados
  (US$60.18 total superaba el tope).
- `hermes validar`: huecos, duplicados, zona horaria, barras RTH por día, rolls,
  precios fuera de tick, días *degraded*. Escribe `datos/VALIDACION.md` y
  `datos/exclusiones.json` (cierres tempranos, día tras roll, degradados).

### Investigación
- Matriz Fase 1 completa en micro: 6 estrategias (3 originales + 3 de reemplazo
  pre-registradas) × 2 contratos × clasificadores × base/estrés + supervivencia prop.
- **Veredicto: ninguna celda pasa la puerta.** 20 celdas, 5.488 variantes.
- Reporte con doble columna de multiplicidad (`p_corr` del motor, que manda, y
  `p_global_V20` de referencia).

### Motor v1.3 (resultados idénticos a v1.2, verificado por regresión)
- Señales vectorizadas; recorrido en puntos compartido entre escenarios de costo;
  GMM por pliegue compartido entre estrategias con caché Parquet; simulador prop
  sobre arrays. Matriz completa: 192 s (antes ~17 min en sintético).
- Nuevos indicadores causales: `atr_dia_prev_pct`, `atr_5m`, `cierre_5m`.
- Estrategias nuevas: `momentum_intradia`, `opening_range_5m`, `vwap_target`.

### Producción
- Paquete `hermes` con CLI única: `hermes datos|validar|fase1|calibrar|senal|reporte`.
- Configuración única `config/hermes.toml` (puerta, costos, walk-forward, grillas, prop).
- Manifiesto por corrida (`manifiesto.json`: commit, hash de datos, parámetros,
  semillas, versiones) y puntero `output/vigente.json`.
- `hermes senal` lee la validación de la corrida vigente y emite **NO EJECUTABLE**
  (tamaño 0) si la celda no pasó la puerta.
- Logging estructurado con hora ET y Colombia; secretos enmascarados.
- 72 pruebas (motor, regresión v1.2, walk-forward, estrategias, lookahead, prop con
  reglas de las 3 firmas, datos/validación/caché, manifiesto, pipeline end-to-end,
  reporte, señal NO EJECUTABLE, CLI);
  `ruff` limpio; `verificar.ps1`.
- Reglas prop verificadas contra help centers oficiales (ver `state/rules-changed.md`).

### Scripts de compatibilidad
`fase1.py`, `descargar_datos.py`, `senal.py`, `calibracion.py`, `control_positivo.py`,
`potencia.py` y `run_research.py` siguen funcionando y delegan en el paquete.

## v1.2 (motor) — 2026-10-07
MAE/MFE por trade, salida por `max_bars` correcta, aprobación antes de incumplir,
bootstrap con días sin operar. Ver `state/rules-changed.md`.

## v1.1 (motor) — 2026-10-07
Sin overnight, stop con gap, p de una cola, régimen causal, contrato inferido del archivo.
