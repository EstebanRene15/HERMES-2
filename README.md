# Hermes v1.4 — copiloto cuantitativo y agente de ejecución (micro futuros CME)

Investigación, backtesting walk-forward, simulación de reglas prop, documentación y, desde
v1.4, agente de ejecución algorítmica (MT5) para MES/MNQ. En qué cuenta se usa (demo o real)
lo decide Esteban. Las reglas duras están en `CLAUDE.md`; la guía del agente en
`references/ejecucion.md`.

```
hermes-repo/
├── hermes/                  # paquete
│   ├── cli.py               #   hermes datos|validar|fase1|calibrar|senal|reporte|ejecutar|orbe
│   ├── ejecucion/           #   agente: broker (MT5/simulado), guardia, vigilante, agente+cartera, seleccion, orbe, journal
│   ├── config.py            #   carga config/hermes.toml (única fuente de parámetros)
│   ├── datos.py             #   Databento (vista previa / --confirmar --tope) y validación
│   ├── fase1.py             #   matriz completa + prop + manifiesto + validaciones.json
│   ├── exploracion.py       #   Fase 1b: mapa de anomalías con holdout (7 ítems pre-registrados)
│   ├── graficos.py          #   PNG desde output/ (hermes analizar)
│   ├── senal.py             #   tarjetas de señal con estado de la puerta
│   ├── reporte.py           #   REPORTE_FASE1.md desde output/
│   ├── calibracion.py       #   nulo / control positivo / potencia
│   ├── manifiesto.py, log.py
│   └── core/                #   motor: data, engine, regime, strategies, walkforward, prop_sim, signal
├── config/hermes.toml       # puerta, costos, walk-forward, grillas, prop
├── config/propfirms.json    # reglas de las 3 firmas, fechadas, con confianza y fuentes
├── datos/                   # (fuera de git) CSV/Parquet, VALIDACION.md, exclusiones.json, cache/
├── output/                  # (fuera de git) corridas; output/vigente.json apunta a la vigente
├── state/                   # edge-log, lessons, rules-changed, gastos
├── references/              # reglas de riesgo, hoja de ruta, verificación de firmas
├── tests/                   # pytest (incluye regresión exacta v1.2 → v1.3)
├── verificar.ps1            # ruff + pytest + config + key
└── REPORTE_FASE1.md         # reporte vigente (generado por `hermes reporte`)
```

## Instalación (Windows, PowerShell)

```powershell
uv venv .venv --python 3.12          # o: python -m venv .venv
.\.venv\Scripts\activate
uv pip install -e ".[dev]"            # o: pip install -e ".[dev]"
.\verificar.ps1                       # ruff + pytest + config; todo debe estar en verde
```

La API key de Databento vive SOLO en el entorno (nunca en archivos del repo):

```powershell
[Environment]::SetEnvironmentVariable('DATABENTO_API_KEY', 'db-...', 'User')
```

## Flujo diario

```powershell
# 1. Datos: vista previa gratis; descarga solo con --confirmar y un --tope autorizado
hermes datos --simbolos MES MNQ --desde 2010-06-07
hermes datos --simbolos MES MNQ --desde 2010-06-07 --confirmar --tope 25

# 2. Validar y decidir exclusiones (escribe datos/VALIDACION.md y datos/exclusiones.json)
hermes validar datos/mes_1m.parquet datos/mnq_1m.parquet

# 3. Matriz completa de Fase 1 (≈3 min en micro). Escribe manifiesto y marca la corrida vigente
hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --out output/fase1_micro
hermes fase1 --mes datos/es_1m.parquet --mnq datos/nq_1m.parquet --out output/fase1_largo --no-vigente
# ronda 3: solo con tramo (piloto en exploración; confirmación 2023→ si el piloto pasa)
hermes fase1 --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --estrategias momentum_cierre --hasta 2022-12-30 --out output/ronda3_piloto --no-vigente

# 3b. Fase 1b: mapa de anomalías sobre el tramo de exploración (2023→ intocable) — sin veredictos
hermes explorar --mes datos/mes_1m.parquet --mnq datos/mnq_1m.parquet --hasta 2022-12-30

# 3c. Gráficos PNG desde output/ (exploración + corrida vigente)
hermes analizar --exploracion output/exploracion --out output/graficos

# 4. Reporte (cada número sale de output/)
hermes reporte --micro output/fase1_micro --tramo output/ronda3_piloto output/ronda4_piloto

# 5. Señales de hoy (NO EJECUTABLE si la celda no pasó la puerta)
hermes senal --contrato MES --estrategia opening_range --clasif reglas --firma mffu_50k_rapid_eod --balance 50000

# Calibración (Hermes probándose a sí mismo)
hermes calibrar nulo --seeds 0 1 2 --sin-costos
hermes calibrar positivo --drift 0.08,0.15 --seeds 0 1 2 3
hermes calibrar potencia
```

## Cómo leer los resultados

- **Solo cuenta el out-of-sample con costos.** `matriz.csv` tiene una fila por
  contrato × clasificador × escenario × estrategia; `veredictos.csv` combina base y
  estrés por celda de selección.
- **`p_corr` manda.** Es Šidák sobre grilla × pliegues de la celda. `p_global_V{n}`
  (Bonferroni × celdas) es la propuesta NO aplicada de `state/rules-changed.md`,
  mostrada como referencia.
- **Puerta de Fase 1:** n_oos ≥ 200, expectancy > 0 neta, p_corr < 0.05, en base
  (0.5 tick/lado) **y** estrés (1.0 tick/lado). Que nada pase es un resultado válido.
- **Degradación IS→OOS:** `1 − exp_oos/exp_is`. Valores grandes (> 1) = el grid
  ajustó ruido.
- **Prop:** `prop_sizing.csv` solo para celdas con expectancy OOS > 0 y ≥ 100 trades.
  `uso = solo informativo` si la celda no pasó la puerta. `firma_verificada` indica si
  todas las reglas (no precios) tienen confianza alta contra el help center.
- **Manifiesto:** `manifiesto.json` en cada carpeta de salida: commit, hash SHA-256 de
  los datos, exclusiones, parámetros, semillas, versiones. Sin manifiesto no es evidencia.

## Supuestos del backtester

- Señal al cierre de la barra i, entrada en la apertura de i+1 (sin lookahead; probado).
- Stop y objetivo en la misma barra ⇒ stop. Gap más allá del stop ⇒ fill en la apertura.
- Stop y objetivo redondeados a la grilla de ticks en dirección adversa; el objetivo
  solo se llena si el precio lo atraviesa (motor v1.4, `[ejecucion]` en la config).
- RTH = 09:30–15:59 ET (390 barras); la barra 16:00 queda fuera.
- Una posición a la vez; nunca overnight (cierre al último close del día).
- Costos siempre: $1.24 RT/contrato + slippage por lado. MAE/MFE por trade
  (aproximación OHLC) para el trailing intradía de Apex.
- Serie continua por volumen sin ajuste de roll: el primer día RTH de cada contrato
  se excluye (`datos/VALIDACION.md`).

## Datos sintéticos

`hermes.core.data.sintetico` sirve para probar el motor y calibrar la puerta. Cualquier
"edge" en sintético es artefacto del generador.

## Reproducibilidad

Mismo commit + mismo hash de datos + misma config + mismas semillas ⇒ mismos números
(`walkforward.seed`, GMM `random_state`, bootstrap prop por semilla de trayectoria,
permutación semilla 0). Los indicadores y las etiquetas GMM por pliegue se cachean en
`datos/cache/` con clave = hash del archivo + exclusiones + versión.
