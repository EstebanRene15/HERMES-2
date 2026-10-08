# Uso del motor — Hermes v1.0 (motor v1.3)

Referencia corta para usar el paquete desde Python o entender qué hace cada
comando. La instalación y el flujo diario están en `README.md`.

## Capas

```
hermes.core.data        cargar_csv · filtrar_rth · excluir_dias · añadir_indicadores · preparar (caché) · sintetico
hermes.core.regime      regimen_reglas (causal, serie completa) · RegimeGMM (fit en IS, predict congelado)
hermes.core.strategies  vwap_reversion · opening_range · liquidity_sweep · momentum_intradia · opening_range_5m · vwap_target · momentum_cierre (ronda 3, requiere tramo)
hermes.core.engine      simular_salidas (puntos) · aplicar_costos · backtest · metricas · test_permutacion
hermes.core.walkforward walk_forward · walk_forward_escenarios · RegimenPorPliegue · fechas_pliegues
hermes.core.prop_sim    PropRules.from_config · simulate · montecarlo · daily_from_trades · sampler_bloques
hermes.core.signal      Validacion · EstadoCuenta · PresupuestoRiesgo · escanear · SenalOperativa.tarjeta
```

## Ejemplo mínimo

```python
from hermes.config import cfg
from hermes.core import data as D
from hermes.core.engine import CostModel
from hermes.core.prop_sim import contratos_desde_config
from hermes.core.walkforward import walk_forward_escenarios

c = cfg()
bars = D.preparar("datos/mes_1m.parquet", D.leer_exclusiones(c.ruta("exclusiones"), "datos/mes_1m.parquet"), c.ruta("cache"))
mes = contratos_desde_config(c.contratos)["MES"]
res = walk_forward_escenarios(bars, "opening_range", {"base": CostModel(mes, 0.5, 0.5), "estres": CostModel(mes, 1.0, 1.0)},
                              contratos=4, dias_is=120, dias_oos=30, grilla=c.grilla("opening_range"))
print(res["base"]["metricas"]["expectancy_R"], res["base"]["n_pruebas"])
```

## Convenciones que no se negocian

- Señal al cierre de i, entrada en apertura de i+1. Stop primero si stop y objetivo
  caen en la misma barra. Gap más allá del stop → fill en la apertura. Sin overnight.
- `n_pruebas` = combinaciones × pliegues evaluados; va directo a Šidák (`p_corregido`).
- Las estrategias en `SIN_REGIMEN` ignoran el clasificador y se evalúan una vez por contrato.
- `hermes fase1 --desde D --hasta H` recorta a las sesiones `[D − dias_is, H]` (IS de calentamiento) para que el
  primer OOS empiece en D; las estrategias con `requiere_tramo = true` solo corren así (protege el holdout 2023→).
- `RegimenPorPliegue` con GMM se comparte entre estrategias y escenarios del mismo
  contrato; su caché Parquet lleva en el nombre el hash de datos, IS/OOS y la semilla.
- Cambiar grillas, ventanas, puerta o costos = entrada en `state/rules-changed.md`.

## Salidas de `hermes fase1`

| Archivo | Contenido |
|---|---|
| `matriz.csv` | una fila por contrato × clasif × escenario × estrategia (n, exp R/USD, PF, t, p_1cola, p_corr, variantes, degradación, params del último pliegue, puerta) |
| `veredictos.csv` | por celda de selección: base + estrés, `p_global_V{n}`, PASA / NO PASA |
| `prop_sizing.csv` | bootstrap prop por firma y tamaño para celdas con exp OOS > 0 (`uso` = decision / solo informativo) |
| `trades_*.csv`, `pliegues_*.csv` | trades OOS y parámetros elegidos por pliegue |
| `regimen_*.csv`, `hora_*.csv`, `anio_*.csv` | análisis del escenario base |
| `validaciones.json` | lo que lee `hermes senal` |
| `resumen.json`, `manifiesto.json` | totales, exclusiones, duración; commit, hash de datos, semillas |

## Calibración

`hermes calibrar nulo|positivo|potencia` reproduce C1–C5 de `state/edge-log.md`.
En sintético cualquier edge es artefacto del generador: solo sirve para medir la
medición.
