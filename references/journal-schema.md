# Esquema de journal — Hermes

El journal no es un diario. Es la fuente de datos con la que se detectan patrones
de comportamiento que ningún backtest puede mostrar, porque el backtest no
incluye al operador.

Guardar como CSV o JSONL para poder analizarlo con pandas.

## Campos por operación

| Campo | Tipo | Notas |
|---|---|---|
| `trade_id` | str | |
| `fecha` | date | |
| `hora_entrada` | time | Hora Colombia |
| `hora_salida` | time | |
| `instrumento` | str | MES, MNQ |
| `direccion` | str | long / short |
| `contratos` | int | |
| `precio_entrada` | float | |
| `precio_salida` | float | |
| `stop_inicial` | float | Obligatorio. Sin stop definido no hay R-múltiplo |
| `objetivo` | float | |
| `pnl_bruto` | float | |
| `comision` | float | |
| `pnl_neto` | float | |
| `r_multiplo` | float | pnl_neto / riesgo inicial en dólares |
| `setup` | str | Nombre de la estrategia validada |
| `regimen` | str | tendencia / rango / expansion |
| `en_plan` | bool | ¿Estaba en el brief pre-mercado? |
| `tamano_autorizado` | bool | ¿El sizing era el permitido? |
| `salida_por_regla` | bool | ¿Salió por la regla o por decisión emocional? |
| `calidad_decision` | int | 1–5, independiente del resultado |
| `nota` | str | Breve. Qué se vio, qué se pensó |

### Campos que agrega el agente demo (v1.4, `output/demo/<fecha>/trades.jsonl`)

| Campo | Tipo | Notas |
|---|---|---|
| `modo` | str | `observar` / `senal` / `tuberia`. Solo `senal` sobre una celda con PASA cuenta como Fase 2 |
| `evidencia_de_edge` | bool | `false` en `tuberia`: mide fills y latencia, no edge |
| `slippage_pts` | float | entrada real − cierre de la señal, adverso positivo. Modelo: 0.5 tick base / 1.0 estrés |
| `motivo_salida` | str | stop / objetivo / tiempo / cierre_forzado / guardia / interrupcion |

## Los tres campos que importan más

`en_plan`, `tamano_autorizado` y `salida_por_regla` son booleanos aburridos y son
lo más valioso del journal. Permiten separar dos preguntas que se confunden todo
el tiempo:

- ¿El sistema funciona? → mirar solo operaciones con los tres en `true`
- ¿El operador sigue el sistema? → mirar la proporción de `true`

Si el sistema funciona y el operador no lo sigue, agregar estrategias nuevas no
arregla nada.

## Separar decisión de resultado

`calidad_decision` se califica sobre el proceso, nunca sobre el P&L. Una
operación bien ejecutada que perdió es un 5. Una operación fuera de plan que
ganó es un 1 — y es la más peligrosa de todas, porque el resultado refuerza la
conducta equivocada.

Cuando Hermes revise el journal, reportar siempre la matriz cruzada de
`calidad_decision` contra resultado. La celda de decisiones malas con resultado
bueno es la que predice los problemas del mes siguiente.

## Métricas de la revisión semanal

- Expectancy en R por setup
- Win rate y R promedio de ganadoras contra perdedoras
- Desempeño por hora de entrada y por régimen
- Proporción de operaciones en plan
- Máximo drawdown y racha perdedora más larga
- Desviación contra el backtest: real menos esperado, en R

## Métricas de comportamiento

Menos comunes y más predictivas:

- **P&L por tiempo transcurrido desde la última pérdida.** Si las operaciones
  inmediatamente posteriores a una pérdida rinden peor, hay revenge trading
  medible.
- **Tamaño contra drawdown de la sesión.** Debería ser plano o decreciente. Si
  crece, es la señal de alerta más costosa que existe.
- **Operaciones por sesión contra P&L de la sesión.** Si el número de
  operaciones sube en días malos, hay sobreoperación por frustración.
