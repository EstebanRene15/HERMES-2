# REPORTE FASE 1 — Hermes

**Fecha:** 2026-10-07 · **Estado: INCOMPLETO. Falta la investigación con datos reales.**
**Autonomía:** nivel 1 · **Motor:** v1.2 (9/9 pruebas pasan)

---

## 1. Resumen ejecutivo

- **No existe todavía un veredicto de Fase 1 sobre MES/MNQ reales.** Los datos
  vienen de Databento, y descargarlos requiere tu API key y tu aprobación del
  gasto (regla dura 2). Este entorno tampoco tiene salida de red hacia Databento.
  No se tocó ni un crédito.
- Lo que sí quedó hecho y verificado:
  1. Motor auditado. Se corrigieron **9 defectos** que inflaban o distorsionaban
     resultados: overnight, gaps, p de una cola, régimen, valoración de MNQ, salida
     por max_bars, P&L no realizado para trailing, conteo de aprobaciones prop y
     compresión del tiempo en el bootstrap prop (no contaba los días sin operar).
  2. **Calibración:** en 227 mercados nulos (sin edge y sin costos) la puerta dio
     0 falsos positivos. En mercados con edge sembrado de ~+0.2R neto lo detecta
     la mitad de las veces.
  3. Pipeline completo de un solo comando (`fase1.py`): 3 estrategias × 2 contratos
     × 2 clasificadores × base/estrés + supervivencia prop. Se probó de punta a
     punta con 5 años sintéticos y tarda unos 17 minutos.
  4. Las tres hipótesis quedaron **pre-registradas** en `state/edge-log.md`, con
     el criterio de rechazo escrito antes de ver datos.
- **Hallazgo principal, independiente de los datos:** con stops de 1–1.5 ATR en 1
  minuto, los costos consumen **0.07–0.16R por trade**. Además, la corrección de
  multiplicidad actual (grilla × pliegues, V≈180–370) exige t≈3.6. Un edge real
  de +0.10R neto pasaría la puerta solo ~4% de las veces, incluso con 700 trades.
  Lo más probable es que las tres familias, tal como están, **no pasen**. Eso no
  quiere decir que el mercado no tenga edge: la combinación de costo relativo y
  potencia estadística juega en contra.

## 2. Tabla de veredictos por estrategia / contrato / escenario

| Estrategia | Contrato | Clasificador | Base (0.5 tick) | Estrés (1.0 tick) | Veredicto |
|---|---|---|---|---|---|
| vwap_reversion | MES | reglas / GMM | pendiente | pendiente | **pendiente de datos** |
| opening_range | MES | reglas / GMM | pendiente | pendiente | **pendiente de datos** |
| liquidity_sweep | MES | reglas / GMM | pendiente | pendiente | **pendiente de datos** |
| vwap_reversion | MNQ | reglas / GMM | pendiente | pendiente | **pendiente de datos** |
| opening_range | MNQ | reglas / GMM | pendiente | pendiente | **pendiente de datos** |
| liquidity_sweep | MNQ | reglas / GMM | pendiente | pendiente | **pendiente de datos** |

Cuando lleguen los datos, la tabla sale de `output/fase1/veredictos.csv`. PASA
exige la puerta en base **y** en estrés.

## 3. Calibración del pipeline (lo único medido hasta ahora)

| Prueba | Resultado | Lectura |
|---|---|---|
| Nulo con costos (60 corridas) | exp OOS −0.10 a −0.17R; 0 falsos positivos | sin edge se pierde lo que cuestan los costos |
| Nulo sin costos (227 corridas) | FPR sin corregir 2.6%; motor 0%; V=12 0.4% (IC95% ≤2%) | la puerta no fabrica edges; el motor sesga ~−0.03R en contra (conservador) |
| Costo implícito por trade | OR 0.07R · vwap 0.14R · sweep 0.16R | edge bruto < ~0.15R no sobrevive |
| Control positivo, edge +0.20R neto, n≈735 | pasa 2/4 (motor) · 3/4 (V=12) | detecta, con potencia limitada |
| Potencia analítica, n=700 | +0.10R: 4% · +0.20R: 52% (motor) / 20% · 83% (V=12) | la puerta actual sacrifica potencia |
| Auditoría de lookahead | señales idénticas con y sin futuro | sin fuga de información |

Archivos: `output/calibracion/` (local). Scripts: `calibracion.py`,
`control_positivo.py`, `potencia.py`.

## 4. Análisis por régimen y hora

Pendiente de datos reales. `fase1.py` genera `regimen_*.csv`, `hora_*.csv` (ET y
hora Colombia) y `anio_*.csv` para cada celda en el escenario base.

Dato de calibración que importa para interpretar: en sintético, **liquidity_sweep
produce ~10–70 trades OOS en 5 años con el clasificador por reglas** (y ~230–290
con GMM, que etiqueta más barras como rango). Es probable que no llegue a 200 con
reglas aunque el efecto exista.

## 5. Supervivencia prop

Pendiente de datos reales. El simulador quedó corregido en tres puntos:
1. Ahora incluye el P&L no realizado dentro de cada trade. Es lo que de verdad
   mata cuentas Apex por trailing intradía.
2. Una evaluación aprobada antes de incumplir cuenta como aprobada.
3. El bootstrap incluye los días sin operar. Antes, una estrategia que opera 1 de
   cada 5 días "vivía" 5 veces más rápido en el simulador.

Métrica de decisión: `aprob_%` contra `muere_antes_%` por firma y por tamaño
(1–10 contratos), 1000 trayectorias de 60 días hábiles, bootstrap por bloques de
5 días. Solo se simula con ≥100 trades OOS.

Recordatorio: las reglas en `config/propfirms.json` tienen campos con confianza
media o baja. Hay que verificarlas en el help center antes de cualquier decisión
con dinero.

## 6. Limitaciones

- Sin datos reales no hay veredicto. Todo lo de la sección 3 es sobre datos
  sintéticos: valida la medición, no el mercado.
- El nulo sintético no tiene colas gordas ni clustering de volatilidad, así que la
  FPR en datos reales puede ser algo mayor.
- Con barras de 1 minuto, el orden stop/objetivo dentro de una barra es
  desconocido (se asume stop) y el MAE/MFE es una aproximación OHLC.
- La serie continua por volumen no está ajustada por roll: afecta los niveles del
  día previo en los días de roll (`validar` los lista).
- Comisión fija de $1.24 RT por contrato; la de cada firma puede ser distinta.
- Los cambios de motor v1.1/v1.2 están pendientes de tu aprobación
  (`state/rules-changed.md`).

## 7. Recomendación de siguiente paso

**Paso inmediato (requiere tu decisión de dinero):**

1. Abre una cuenta en Databento. Las cuentas nuevas reciben US$125 en créditos
   gratuitos, que vencen a los 6 meses.
2. Corre la vista previa (no gasta nada):
   `python descargar_datos.py databento --simbolos ES NQ MES MNQ --desde 2010-06-07`
3. Pégame el costo. Barras de 1 minuto de cuatro contratos son ~1 GB o menos;
   debería caber dentro de los créditos, pero el número exacto lo da la
   vista previa.
4. Si apruebas: `--confirmar`, y luego `python fase1.py --mes datos/mes_1m.csv --mnq datos/mnq_1m.csv`.
   Recomiendo correrlo **también** con ES/NQ desde 2010, para triplicar la muestra.

**Decisión metodológica, antes de ver datos (solo tú puedes tomarla):**
¿Mantener V = grilla × pliegues o pasar a V = 12 celdas? La evidencia está en
`rules-changed.md`. Si no decides, se queda la actual (la más estricta). Lo que
no se puede es cambiarla después de ver un "casi pasa".

**Si ninguna familia pasa, las 3 hipótesis siguientes mejor fundamentadas**
(diseñadas para atacar el problema de costo relativo y potencia):

1. **Momentum intradía de la primera media hora → última media hora.** El retorno
   de 09:30–10:00 ET predice el de 15:30–16:00. Está documentado en la literatura
   para el S&P 500 (Gao, Han, Li y Zhou, *JFE* 2018). Es un trade por día con un
   movimiento grande frente al costo, sin grilla (cero parámetros libres:
   multiplicidad mínima). Con ES desde 2010 son ~4.000 días.
2. **opening_range en barras de 5 minutos con stops más amplios (≥1 ATR de 5 min).**
   Es la misma hipótesis económica, pero con costo/R ~2–3 veces menor. Hay que
   pre-registrarla como hipótesis nueva, no como "variante" de la que falló.
3. **Reversión al VWAP con objetivo = VWAP**, como dice la hipótesis original, en
   lugar de rr fijo (hoy el código usa rr × stop). Solo en días de rango
   clasificados con información del día previo (ATR diario bajo percentil 40),
   para no depender del clasificador intradía.

---

*Este reporte se reescribe completo cuando `fase1.py` corra sobre datos reales.
Se habla en expectancy, distribuciones y probabilidad de supervivencia; no hay
proyección de retornos.*
