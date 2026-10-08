# Validación de datos — Hermes

Generado: 2026-10-08 11:52 ET (10:52 COL) por `hermes validar`. Fuente: Databento GLBX.MDP3, ohlcv-1m, serie continua por volumen (`.v.0`).

## Resumen por archivo

| Archivo | Barras | Desde | Hasta | Días RTH | Dup. | OHLC inv. | Fuera de tick | Abren 09:30 | Huecos RTH (>5 min) | Incompletos | Rolls | Degradados |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `mes_1m.parquet` | 2,617,241 | 2019-05-05 | 2026-10-07 | 1917 | 0 | 0 | 0 | 100% | 54 (4) | 65 | 30 | 11 |
| `mnq_1m.parquet` | 2,618,821 | 2019-05-05 | 2026-10-07 | 1917 | 0 | 0 | 0 | 100% | 56 (4) | 65 | 30 | 11 |

## Hallazgos

### `mes_1m.parquet`

- Zona horaria: 100.0% de los días abren a las 09:30 ET (moda 09:30). La conversión UTC → America/New_York es correcta.
- Barras RTH por día: mediana 390, p05 390, mín 194, máx 390.
- Días incompletos (< 300 barras): 65. Última barra típica 12:59 ET → cierres tempranos de feriado.
- Huecos intradía en RTH: 54 (máximo 15 min). Mayores a 5 min: 2020-03-09 09:49 (14 min), 2020-03-12 09:50 (14 min), 2020-03-16 09:45 (15 min), 2020-03-18 13:11 (14 min)
- Rolls de la serie continua: 30. Días RTH afectados (niveles del día previo de otro contrato): 30.
- Días 'degraded' según Databento en el rango con RTH: 2020-02-27, 2020-02-28, 2020-05-05, 2020-06-30, 2020-07-01, 2024-09-18, 2025-09-17, 2025-09-24, 2025-11-28, 2026-03-16, 2026-04-10.
- Duplicados: 0 · no monótono: 0 · OHLC inválido: 0 · precios ≤ 0: 0 · NaN: 0 · fuera de tick 0.25: 0.

### `mnq_1m.parquet`

- Zona horaria: 100.0% de los días abren a las 09:30 ET (moda 09:30). La conversión UTC → America/New_York es correcta.
- Barras RTH por día: mediana 390, p05 390, mín 185, máx 390.
- Días incompletos (< 300 barras): 65. Última barra típica 12:59 ET → cierres tempranos de feriado.
- Huecos intradía en RTH: 56 (máximo 15 min). Mayores a 5 min: 2020-03-09 09:49 (14 min), 2020-03-12 09:50 (14 min), 2020-03-16 09:45 (15 min), 2020-03-18 13:11 (14 min)
- Rolls de la serie continua: 30. Días RTH afectados (niveles del día previo de otro contrato): 30.
- Días 'degraded' según Databento en el rango con RTH: 2020-02-27, 2020-02-28, 2020-05-05, 2020-06-30, 2020-07-01, 2024-09-18, 2025-09-17, 2025-09-24, 2025-11-28, 2026-03-16, 2026-04-10.
- Duplicados: 0 · no monótono: 0 · OHLC inválido: 0 · precios ≤ 0: 0 · NaN: 0 · fuera de tick 0.25: 0.

## Decisión de exclusión (explícita y registrada)

Se excluyen del estudio, por archivo:

1. **Cierres tempranos y feriados**: días RTH con menos de 300 barras. Son sesiones con estructura distinta (cierre 13:00 ET).
2. **Primer día RTH tras cada roll**: los niveles del día previo (máximo/mínimo/cierre) y el ATR de apertura mezclan dos contratos. Afecta directamente a liquidity_sweep y al ATR del primer tramo del día.
3. **Días 'degraded' según Databento**: posible pérdida de mensajes en la captura.

**No se excluyen** los huecos intradía: son minutos sin operaciones (2019, contrato recién listado) o halts reales del mercado (circuit breakers de marzo de 2020). El motor trabaja por barra, no por minuto.

| Archivo | Cierres tempranos | Tras roll | Degradados | Total excluidos | Días RTH restantes |
|---|---|---|---|---|---|
| `mes_1m.parquet` | 65 | 30 | 11 | 102 | 1815 |
| `mnq_1m.parquet` | 65 | 30 | 11 | 103 | 1814 |

La lista completa está en `datos/exclusiones.json` y la lee `hermes fase1` automáticamente. El manifiesto de cada corrida registra el hash del archivo de datos y las exclusiones aplicadas.
