# CHANGELOG — Hermes

## v1.1.0 — 2026-10-08

### Fase 1b — mapa de anomalías con holdout
- `hermes explorar`: 7 ítems pre-registrados (autocorrelación por horizonte, hora × día
  de semana, retorno condicionado por deciles, gap overnight, primera→última media
  hora, lead-lag MES↔MNQ, extremos de 2σ) sobre el tramo de exploración 2019-05 →
  2022-12; el tramo 2023→ queda intocable. Cada efecto con t por clúster de día e
  IC bootstrap por bloques. **199 pruebas, 0 candidatas** (nada supera el costo de
  un round-turn).
- Cribado por diseño de H7 (multi-día: incompatible con reglas prop), H8 (eventos:
  n insuficiente sin ES/NQ) y H9 (CNN de velas: sin evidencia con costos).

### Gráficos
- `hermes analizar`: PNG desde output/ (lead-lag, autocorrelación, mapa hora×día,
  deciles con IC, expectancy por celda base vs estrés, equity OOS por contrato).
  Paleta validada; ningún número nace en el gráfico.

### Motor v1.4 — correcciones de la auditoría independiente (fills adversos por trade; efecto agregado mixto)
- Stop y objetivo redondeados a la grilla de ticks en dirección adversa; objetivo con
  trade-through; `max_bars` exacto; señal en última barra del día descartada.
- RTH = 09:30–15:59 (390 barras). Indicadores sobre la serie completa y exclusión de
  días después (niveles previos sin contaminación de roll).
- Prop: límite diario corta el día en −DLL; días mínimos = días operados; calendario
  OOS con pliegues inactivos; caché GMM verificada por índice.
- `compat_v12=True` reproduce v1.2 (la regresión exacta sigue en verde). Efecto por celda
  mixto (7/20 mejoran en base, el resto empeora); ningún veredicto cambia.
- Guardia del holdout: `hermes explorar --hasta` posterior a 2022-12-30 se rechaza salvo
  `--forzar-holdout` (queda en el manifiesto). `--confirmar` exige `--tope`.
  `Validacion.aprobada` exige corrida archivada con veredicto PASA.
- Suite: 83 → 110 pruebas tras la auditoría de pruebas (gstack `/test-audit`): puerta,
  Šidák, fuga IS→OOS, `[ejecucion]` en el walk-forward, sizing, caché por hash, lock
  EOD, señal con corrida PASA, descarga con tope, validación con defectos, roll
  nocturno, CLI.
- Reglas prop: campos `overnight_permitido` / `cierre_obligatorio_et` verificados en
  los help centers (las tres firmas prohíben overnight).

### Reporte y auditoría
- `REPORTE_FASE1.md` incluye la sección 4b (Fase 1b).
- Auditoría independiente del motor (agente): hallazgos en `state/rules-changed.md`
  (motor v1.4) y lecciones 15–17 en `state/lessons.md`.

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
