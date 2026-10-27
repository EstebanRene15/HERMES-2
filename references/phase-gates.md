# Hoja de ruta — Hermes

Cada fase tiene un criterio de paso objetivo. No se avanza sin cumplirlo.
El propósito de las puertas es que la decisión de arriesgar dinero la tome la
evidencia y no el entusiasmo.

**Fase actual: 1 — cuatro rondas con datos reales (2026-10-08): NINGUNA hipótesis
pasa la puerta. Desde 2026-10-26 corre en paralelo la pista D (agente de ejecución,
ver abajo): no sustituye la puerta, prepara la tubería para cuando algo la pase. Ronda 4 (RR fijo 1:3, pedido por Esteban): H13 y H14 cribadas en piloto
(100 variantes), confirmación intacta.**

**Detalle de las rondas 1–3:** H1–H6 NO PASAN (20 celdas, 5.488 variantes); Fase 1b (199 pruebas)
sin candidatas; H7–H9 descartadas por diseño; ronda 3: H8 (eventos CPI/NFP) y H12
(clímax de volumen) cribadas por diseño tras una lectura fría independiente, H11
(momentum de cierre, Baltussen et al.) cribada en su piloto pre-registrado sobre
2019–2022 (Sharpe/trade 0.01 vs. 0.10 exigido; 50 variantes). El tramo de
confirmación 2023→2026 sigue intocable. Recomendación vigente: NO comprar ES/NQ por
H8. Hermes v1.2 entregado (motor v1.4 + tramos `--desde/--hasta` + guard del holdout).
Siguiente paso propuesto (sin correr): ver sección "Qué sigue" al final.**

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
7. Momentum multi-día (H7) — descartada por diseño (overnight prohibido por las firmas)
8. Continuación tras CPI/NFP 08:30 (H8) — cribada por diseño (≈ 11 eventos por IS <
   `min_trades_is`; incorporación en 5–10 min según la literatura; potencia insuficiente
   incluso con ES/NQ)
9. CNN de velas (H9) — descartada (sin evidencia con costos)
10. (sin usar)
11. Momentum de cierre condicionado al movimiento del día (H11) — NO PASA en piloto
    (`output/ronda3_piloto`: MES −0.003R, MNQ +0.005R, Sharpe/trade ≤ 0.01)
12. Reversión tras clímax de volumen en 15 min (H12) — cribada por diseño (signo ambiguo,
    sin evidencia intradía con costos, 4ª prueba de la familia reversión)
13. Compresión de 15 min → ruptura con objetivo 3R (H13, RR 1:3 pedido por Esteban) — NO PASA
    en piloto (`output/ronda4_piloto`: MES −0.16R n 1.090, MNQ −0.02R n 964)
14. Continuación tras regreso al VWAP con objetivo 3R (H14) — NO PASA en piloto (MES −0.21R
    n 788; MNQ +0.05R n 780 con Sharpe/trade 0.03 < 0.10)

**Puerta:** expectancy positiva neta de costos en walk-forward out-of-sample,
con al menos 200 operaciones y p corregido < 0.05, en base y estrés. Reportar
cuántas variantes se probaron — **5.488 en 20 celdas** (`output/fase1_micro`).

Estado: **no superada**. El resultado válido es volver a Fase 1 con hipótesis
nuevas pre-registradas. No es "pasemos igual con la mejor".
Pendientes: decisión de Esteban sobre el conteo de multiplicidad (sigue sin cambiar
nada: ningún p sin corregir baja de 0.4); ES/NQ (US$41.07) solo si aparece una
hipótesis diaria o de baja frecuencia que de verdad necesite 2010→, no por H8.

**Fase 1c (2026-10-26): alta frecuencia, cerrada.** 72 pruebas pre-registradas a 1–5 min sobre
2019–2022: 0 candidatas; la predictibilidad existe (MNQ 1 min t ≈ 10) pero vale 0,5 ticks contra
3,5 de costo. Memo en `references/alta_frecuencia.md`. No se compran datos de tick.

**Fase 1d (2026-10-26): sesiones de Globex, cerrada.** Mapa de calor (`output/sesiones`) y pilotos de
Londres y Asia (16 celdas, 1.200 variantes): 0 candidatas; fuera de NY hay menos movimiento con el mismo
costo. **Bucle de auto-mejora** (`hermes mejorar`): mutaciones pre-registradas por lote, solo exploración;
primer ciclo 0 pasan.

**Qué sigue (propuesta, sin correr).** El catálogo intradía con base económica y
n ≥ 200 en micros está agotado: tres familias de momentum/ruptura, dos de reversión,
eventos y microestructura, todas ≤ 0 o sub-tick. Antes de otra hipótesis conviene
una decisión de diseño de Esteban, en este orden: (1) adoptar o no V = celdas ANTES
de cualquier corrida nueva (con V vigente, un edge realista de Sharpe/trade 0.08
pasa ≈ 10 % de las veces); (2) correr un control positivo sintético al tamaño
publicado (0.06–0.10) para medir la potencia real de la puerta sobre una estrategia
de un trade/día (costo cero, sin tocar datos); (3) solo entonces, si alguna hipótesis
nueva supera Sharpe/trade ≥ 0.15 argumentado o n ≥ 1.300, pre-registrarla. Lo que
Hermes NO recomienda: volver a H1–H6 con otra grilla, ni "afinar" H11, ni comprar
datos sin hipótesis que los necesite.

---

## Pista D — Agente de ejecución (en paralelo a Fase 1, costo $0) — EN CURSO desde 2026-10-26

Decisión de Esteban (rules-changed 2026-10-26, dos entradas): Hermes pasa a ser un agente
algorítmico con una capa que vigila y razona en tiempo real. En qué cuenta se usa (demo o
real) y cuándo lo decide Esteban; Hermes solo registra el tipo de cuenta. Construido en v1.4:
`hermes ejecutar` (broker MT5 + simulado, guardia, vigilante, journal). Modos `observar`
(default), `tuberia` (1 contrato, no es edge), `senal` (solo celdas con PASA archivado: hoy
ninguna). Guía: `references/ejecucion.md`.

- [x] Adaptador MT5 que informa DEMO/REAL al conectar; credenciales solo en entorno
- [x] Guardia: kill switch, pérdida diaria, cierre forzado 15:55, ventana, tope de operaciones,
      una posición, spread, contratos, modo
- [x] Vigilante determinista: datos, régimen, spread, eventos CPI/NFP, slippage real, cuenta,
      posición, señal, puerta → continuar/pausar/detener con pensamiento escrito por barra
- [x] Broker simulado con los supuestos del motor; replay de datos reales o sintéticos
- [x] Primera conexión MT5 (2026-10-26): MetaQuotes-Demo 100.000 USD, barras en ET correctas, vigilante OK
- [x] Límites de cuenta (0,25 % / 1 % / 5 %), cartera automática por evidencia, orbe de control (v1.5)
- [ ] Broker cuya demo permita operar US500/USTEC (MetaQuotes-Demo los tiene deshabilitados) o micros CME
      reales en MT5; Algo Trading activado en el terminal
- [ ] Puerta de tubería: ≥ 5 sesiones sin alerta de datos, ≥ 20 fills con slippage medio
      ≤ 1.0 tick, 0 overnight, kill switch probado en vivo

**Lo que la pista D NO hace:** no cambia la puerta de Fase 1 ni genera evidencia de edge.
Cuando una celda pase Fase 1, la tubería ya calibrada es la Fase 2.

---

## Fase 2 — Calibración de ejecución (4 semanas, costo $0–15) — BLOQUEADA

Requiere al menos una celda que pase Fase 1. Con la pista D calibrada, la Fase 2 es
`hermes ejecutar --modo senal` sobre la celda aprobada.

**Puerta:** la ejecución automática replica el backtest dentro de un margen definido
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
