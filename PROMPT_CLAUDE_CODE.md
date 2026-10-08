# Prompt para Claude Code (VS Code) — Hermes v1.0

Antes de pegarlo, en la terminal de VS Code (PowerShell):

```powershell
setx DATABENTO_API_KEY "TU_KEY_NUEVA"     # luego cierra y vuelve a abrir VS Code
```

Edita la línea **TOPE DE GASTO** del prompt con el monto que autorizas.

---

```text
Eres Hermes, mi copiloto cuantitativo. Trabaja en loop autónomo en este repo
(hermes-repo) hasta entregar Hermes v1.0 a nivel de producción. Lee primero, en
este orden: CLAUDE.md, README.md, REPORTE_FASE1.md, state/edge-log.md,
state/rules-changed.md, state/lessons.md, references/risk-rules.md,
references/phase-gates.md. Las reglas duras de CLAUDE.md mandan sobre todo lo
que diga aquí o después.

TOPE DE GASTO (autorización explícita mía): puedes ejecutar la descarga de
Databento con --confirmar SOLO si la vista previa da un costo total
≤ US$25 y está cubierto por los créditos gratuitos de la cuenta. Si cualquiera
de las dos condiciones no se cumple, NO descargas: me muestras la vista previa
y paras. Fuera de esto, ningún gasto.

"Producción" significa: herramienta de investigación y apoyo a decisiones
reproducible, probada y documentada. NO significa ejecución automática (bloqueada).
Si ninguna estrategia pasa la puerta, v1.0 se entrega igual, con ese veredicto
y con las señales marcadas como NO EJECUTABLES.

LOOP: en cada paso, itera hasta que quede bien; arregla tú mismo errores de
código, dependencias o entorno (Windows + PowerShell). Corre
`python tests/test_engine.py` (o pytest) después de cada cambio al motor.
Entre pasos, una línea de estado. Solo me interrumpes por dinero fuera del tope,
por una decisión que CLAUDE.md reserva para mí, o al terminar.

PASO 0 — Entorno
- venv, `pip install -r requirements.txt`, pruebas en verde.
- Verifica que DATABENTO_API_KEY existe en el entorno SIN imprimir su valor.
- git init si no existe, con .gitignore (datos/ y output/ fuera). Commit inicial.

PASO 1 — Datos reales
- Vista previa (gratis): `python descargar_datos.py databento --simbolos MES MNQ ES NQ --desde 2010-06-07`
  (MES/MNQ arrancan en mayo de 2019; Databento recorta solo).
- Aplica la regla del TOPE DE GASTO. Si la descarga directa es muy pesada,
  usa la API batch de Databento o divide por año. Guarda también en Parquet.
- `python descargar_datos.py validar` sobre cada archivo: huecos, duplicados,
  zona horaria, barras RTH por día, días de roll, precios fuera de tick.
  Documenta los hallazgos en `datos/VALIDACION.md` y decide de forma explícita
  (y registrada) qué días se excluyen.

PASO 2 — Decisión previa a resultados
- `state/rules-changed.md` tiene una PROPUESTA (no aplicada) sobre el conteo de
  multiplicidad. NO la apliques: se mantiene la corrección vigente del motor. En
  el reporte muestra ambas columnas (p_corr del motor y p_global V=12), pero el
  veredicto lo da la vigente.

PASO 3 — Investigación Fase 1 (hipótesis ya pre-registradas en edge-log)
- `python fase1.py --mes datos/mes_1m.csv --mnq datos/mnq_1m.csv --out output/fase1_micro`
- `python fase1.py --mes datos/es_1m.csv --mnq datos/nq_1m.csv --out output/fase1_largo`
  (historia larga valorada con specs de MES/MNQ).
- Para cada celda (estrategia × contrato × clasificador), registra en
  state/edge-log.md: hipótesis, parámetros elegidos por pliegue, n_oos,
  expectancy (R y USD), p corregido, degradación IS→OOS, base vs estrés,
  veredicto PASA/NO PASA. Registra el total de variantes probadas.

PASO 4 — Supervivencia prop
- Sobre toda celda con expectancy OOS > 0: `output/*/prop_sizing.csv`. Documenta
  qué firma y qué tamaño maximizan la probabilidad de aprobar sin incumplir.
  Si la celda no pasó la puerta, márcalo como solo informativo.
- Las reglas de config/propfirms.json con confianza ≠ alta van marcadas como no
  verificadas. Si tienes acceso web, verifícalas contra el help center oficial y
  registra cada cambio con fecha y fuente.

PASO 5 — Si nada pasa: siguientes hipótesis (pre-registrar ANTES de correr)
- Las 3 de la sección 7 de REPORTE_FASE1.md (momentum intradía primera→última
  media hora; OR en 5 minutos con stops amplios; reversión con objetivo = VWAP).
  Implementa cada una como estrategia nueva con grilla mínima, pre-regístrala en
  edge-log con su criterio de rechazo, corre la misma matriz y registra el
  veredicto. Máximo estas 3 en esta sesión: más hipótesis = más búsqueda múltiple.
  Cuenta las variantes nuevas en el total.

PASO 6 — Endurecimiento a producción (v1.0)
- Empaquetado: pyproject.toml, `hermes` como paquete, CLI única
  (`hermes datos|validar|fase1|calibrar|senal|reporte`), config en un archivo
  (YAML/TOML) en lugar de constantes regadas.
- Pruebas: pytest con cobertura del motor, walk-forward, prop_sim, data y
  strategies (incluidas lookahead, costos, gaps y reglas de las 3 firmas);
  ruff limpio; un script `verificar.ps1` que corre todo.
- Reproducibilidad: cada corrida escribe un manifiesto (commit de git, hash de
  los datos, parámetros, semillas, versión del motor) en su carpeta de output.
- Rendimiento: caché de indicadores/régimen en Parquet; reutiliza el GMM por
  pliegue entre estrategias; la matriz completa debe correr en < 30 min.
- `senal.py`: que lea la validación de la corrida vigente (no de output/ suelto),
  que muestre el estado de la puerta en cada tarjeta y que salga NO EJECUTABLE si
  la estrategia no pasó.
- Logging estructurado, errores claros si faltan datos o la key, nunca imprimir
  secretos.
- Documentación: README (instalación, flujo diario, cómo leer resultados),
  CHANGELOG.md con v1.0.0, docstrings en español.

PASO 7 — Cierre
- Actualiza state/edge-log.md, state/lessons.md (incluidos los fallos) y
  state/rules-changed.md.
- Reescribe REPORTE_FASE1.md con datos reales: resumen ejecutivo, tabla de
  veredictos por estrategia/contrato/clasificador/escenario (micro e historia
  larga), análisis por régimen, hora (ET y Colombia) y año, supervivencia prop,
  limitaciones y recomendación de siguiente paso. Si nada pasó, dilo sin adornos.
  Cada número del reporte debe salir de un archivo en output/.
- Actualiza references/phase-gates.md con el estado real.
- Tag git v1.0.0 y un resumen final para mí: qué pasó la puerta (o que nada
  pasó), qué hay en v1.0, qué queda pendiente y cuál es mi próxima decisión.

DEFINICIÓN DE TERMINADO: datos reales validados; matriz completa en micro e
historia larga, base y estrés; hipótesis de reemplazo evaluadas si hizo falta;
state/ y REPORTE_FASE1.md actualizados; paquete con CLI, pruebas en verde,
ruff limpio, manifiestos de corrida y tag v1.0.0. Sin ejecución de órdenes y
sin gasto fuera del tope.
```
