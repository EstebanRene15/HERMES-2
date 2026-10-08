# Hoja de ruta — Hermes

Cada fase tiene un criterio de paso objetivo. No se avanza sin cumplirlo.
El propósito de las puertas es que la decisión de arriesgar dinero la tome la
evidencia y no el entusiasmo.

**Fase actual: 1 — ronda completa con datos reales (2026-10-08): NINGUNA
hipótesis (H1–H6) pasa la puerta; Fase 1b (mapa de anomalías con holdout, 199
pruebas) no produjo candidatas; H7–H9 descartadas por diseño (overnight prohibido
por las firmas, muestra insuficiente, evidencia débil). Hermes v1.1 entregado como
herramienta de investigación con motor auditado (v1.4). El tramo de confirmación
2023→2026 sigue intocable. Siguiente experimento con sentido: H8 (eventos) sobre
ES/NQ 2010→, que requiere autorización de gasto (~US$41) todavía pendiente.**

---

## Fase 0 — Infraestructura (costo $0) — COMPLETA

- [x] Simulador de reglas prop (`hermes/core/prop_sim.py`) — 3 modos de trailing reales, vectorizado
- [x] Motor de backtesting con modelo de costos y control de lookahead (probado)
- [x] Clasificador de régimen (reglas + GMM por pliegue, con caché)
- [x] Walk-forward con corrección por búsqueda múltiple y escenarios base/estrés
- [x] Seis familias de estrategia implementadas (3 originales + 3 de reemplazo)
- [x] Pipeline de datos: `hermes datos` (vista previa / `--confirmar --tope`), `hermes validar`
      (VALIDACION.md + exclusiones.json). Datos MES/MNQ 2019-05 → 2026-10 descargados (US$19.12)
- [x] Reglas en `config/propfirms.json` verificadas contra help centers oficiales el
      2026-10-08 (precios NO verificados; re-verificar el día de cualquier compra)
- [x] Esquema de journal operativo
- [x] Módulo de señales con sizing contra el piso y estado de la puerta (`hermes senal`)
- [x] Paquete, CLI, config única, manifiestos, pruebas (67), ruff, `verificar.ps1`

**Puerta:** poder reproducir la curva de equity de una cuenta bajo reglas reales
a partir de una lista de operaciones. ✔ (`prop_sim.simulate`, probado con las 3 firmas)

---

## Fase 1 — Investigación (costo $0 + datos)

Hipótesis evaluadas con datos reales (micro, 2019-05 → 2026-10):

1. Reversión al VWAP (H1) — NO PASA
2. Opening range 30 min (H2) — NO PASA
3. Barrido de liquidez (H3) — NO PASA
4. Momentum primera → última media hora (H4) — NO PASA
5. Opening range en 5 min con stops amplios (H5) — NO PASA
6. Reversión con objetivo = VWAP en día de rango (H6) — NO PASA

**Puerta:** expectancy positiva neta de costos en walk-forward out-of-sample,
con al menos 200 operaciones y p corregido < 0.05, en base y estrés. Reportar
cuántas variantes se probaron — **5.488 en 20 celdas** (`output/fase1_micro`).

Estado: **no superada**. El resultado válido es volver a Fase 1 con hipótesis
nuevas pre-registradas. No es "pasemos igual con la mejor de las seis".
Pendientes: historia larga ES/NQ (requiere nueva autorización de gasto, ~US$41);
decisión de Esteban sobre el conteo de multiplicidad (no cambia esta ronda:
p_global_V20 = 1 en todas las celdas).

---

## Fase 2 — Calibración de ejecución (4 semanas, costo $0–15) — BLOQUEADA

Requiere al menos una celda que pase Fase 1. Replay bar a bar con
`hermes senal --ultimas N` sobre la celda aprobada.

**Puerta:** la ejecución manual replica el backtest dentro de un margen definido
de antemano sobre al menos 100 operaciones.

---

## Fase 3 — Forward test (4 semanas, costo $0) — BLOQUEADA

**Puerta:** sobrevive un mes completo bajo las reglas de la firma objetivo, con
desempeño consistente con Fases 1 y 2.

---

## Fase 4 — Primera evaluación real (~$35–157) — BLOQUEADA

Comprar en promoción. Una sola cuenta. Reserva intacta. Re-verificar reglas y
precio en el help center ese día.

**Puerta:** primer retiro cobrado y verificado.

---

## Fase 5 — Escala — BLOQUEADA

Solo tras varios ciclos de retiro cobrados.

**Nota sobre dedicarse full time:** esa decisión no pertenece a esta hoja de
ruta. Requiere varios meses de retiros cobrados, colchón de gastos
independiente del trading, y una conversación honesta sobre costo de
oportunidad — Esteban tiene un perfil que abre puertas en mesas
institucionales, y el trading retail fondeado no es el único camino hacia
quant trader o portfolio manager. Vale la pena revisar ambos.
