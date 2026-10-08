# Bitácora de cambios a las reglas

Toda modificación a parámetros, sizing, ventanas horarias o reglas de riesgo va
acá, fechada y con la evidencia que la motivó.

Si un cambio no tiene evidencia detrás, no es un cambio: es una racionalización.

Formato:
## [fecha] — qué cambió
- **Antes:**
- **Después:**
- **Evidencia:**
- **Aprobado por:** Esteban

---

## 2026-09-07 — Creación del sistema
- **Antes:** n/a
- **Después:** Hermes v1. Mercado: micro futuros CME (MES principal, MNQ
  secundario). Ventana de ejecución: 8:30–11:00 COL. Presupuesto: <US$200.
  Autonomía nivel 1.
- **Evidencia:** presupuesto disponible, calidad de datos del CME frente a CFD,
  durabilidad de operadores de futuros, liquidez de la apertura RTH.
- **Aprobado por:** Esteban

## 2026-10-07 — Motor v1.1: correcciones antes de investigar con datos reales
- **Antes:** (1) `fin_dia` salía en la apertura del día siguiente; (2) stops con gap
  se llenaban al precio del stop; (3) con expectancy negativa el "p de una cola"
  era el de dos colas; (4) régimen por reglas recalculado por ventana (primeras
  ~200 barras de cada OOS sin percentil → "rango"); (5) sin `--contrato`, MNQ se
  valoraba con point value de MES ($5 en vez de $2).
- **Después:** cierre al último close del día; fill a la apertura si abre más allá
  del stop; p = 1 − p₂/2 si media < 0; régimen causal sobre serie completa;
  contrato inferido del nombre del archivo. Pruebas en `tests/test_engine.py`.
- **Evidencia:** revisión de código + pruebas unitarias (5/5 pasan). Todos los
  cambios son conservadores (empeoran o dejan igual el resultado, nunca lo inflan),
  salvo (4), que es neutral. No cambian hipótesis, grillas ni la puerta.
- **Aprobado por:** pendiente de Esteban (cambio de motor, no de reglas de riesgo)

## 2026-10-07 — Motor v1.2: excursión no realizada y salida por max_bars
- **Antes:** el P&L diario para el simulador prop solo veía P&L cerrado, sin el
  pico ni el valle no realizados dentro de cada trade, así que subestimaba el
  riesgo del trailing intradía (Apex). La salida por `max_bars` podía caer en la
  primera barra del día siguiente.
- **Después:** el backtest registra `mfe_usd` y `mae_usd` por trade (aproximación
  OHLC conservadora) y `daily_from_trades` los usa para el pico y el valle
  intradía. `max_bars` sale al cierre de la última barra revisada. El generador
  sintético gana `reversion` y `drift_mult` para calibración (el default no cambia).
  Simulador prop: una evaluación aprobada ANTES de incumplir cuenta como aprobada
  (antes, aprobar el día 20 y caer el día 50 contaba como fracaso, y eso
  subestimaba la probabilidad de aprobar). Se agrega `muere_antes_%`.
  El P&L diario para el simulador incluye los días hábiles OOS sin operaciones
  (P&L 0). Antes, una estrategia que opera 1 de cada 5 días "vivía" 5 veces más
  rápido en el bootstrap. Ahora se simula solo con ≥ 100 trades OOS.
- **Evidencia:** pruebas `test_mae_mfe_y_diario`, `test_sin_lookahead_en_senales`,
  `test_prop_aprobar_antes_de_morir_cuenta` y
  `test_apex_trailing_intradia_mata_con_ganancia_devuelta` (9/9 pasan).
- **Aprobado por:** pendiente de Esteban (cambio de motor)

## 2026-10-07 — PROPUESTA (NO APLICADA): conteo de multiplicidad en la puerta
- **Hoy:** p corregido = Šidák con V = combinaciones × pliegues (≈180–370 con 5
  años). Es lo que manda, y se mantiene para todos los veredictos de Fase 1.
- **Propuesta:** V = número de procedimientos de selección evaluados (12 celdas:
  estrategia × contrato × clasificador), Bonferroni. El walk-forward ya protege
  el OOS del sesgo de selección in-sample; contar cada pliegue como una prueba
  independiente castiga dos veces la misma búsqueda.
- **Evidencia:** C2 (227 corridas nulas sin costos, el peor caso): con V=12, FPR
  0.4% (IC95% 0–2.0%), muy por debajo del 5%; por dataset completo 1/80.
  C4/C5: la potencia sube de forma importante (edge +0.2R con n=700: de 52% a 83%).
- **Riesgo:** el nulo sintético no tiene colas gordas ni clustering de volatilidad
  reales; la FPR en datos reales podría ser algo mayor. Mitigación: la puerta
  sigue exigiendo pasar también en estrés y, después, forward test (Fase 3).
- **Condición:** solo se adopta, si se adopta, ANTES de correr datos reales y
  con aprobación explícita. Adoptarla después de un "casi pasa" está prohibido.
- **Aprobado por:** pendiente — decisión de Esteban
