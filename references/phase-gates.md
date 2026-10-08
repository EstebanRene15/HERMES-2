# Hoja de ruta — Hermes

Cada fase tiene un criterio de paso objetivo. No se avanza sin cumplirlo.
El propósito de las puertas es que la decisión de arriesgar dinero la tome la
evidencia y no el entusiasmo.

**Fase actual: 1 — motor v1.2 verificado y calibrado (2026-10-07); investigación bloqueada solo por datos reales**

---

## Fase 0 — Infraestructura (2 semanas, costo $0)

Construir el aparato de medición antes de medir nada.

- [x] Simulador de reglas prop (`scripts/core/prop_sim.py`) — 3 modos de trailing reales
- [x] Motor de backtesting con modelo de costos y control de lookahead
- [x] Clasificador de régimen (reglas + GMM)
- [x] Walk-forward con corrección por búsqueda múltiple
- [x] Las 3 familias de estrategia implementadas
- [~] Pipeline de datos: `descargar_datos.py` listo (vista previa, --confirmar, validar). Falta la descarga (requiere API key y aprobación de gasto)
- [~] Reglas cargadas en config/propfirms.json — PENDIENTE verificación contra
      help center oficial (ver references/verificacion-reglas.md)
- [x] Esquema de journal operativo
- [x] Módulo de señales con sizing contra el piso (`scripts/senal.py`)

**Puerta:** poder reproducir la curva de equity de una cuenta bajo reglas reales
a partir de una lista de operaciones.

---

## Fase 1 — Investigación (4–6 semanas, costo $0)

Testear tres familias de estrategia, condicionadas por régimen y hora:

1. Reversión a la media en bordes de valor (VAH/VAL, bandas de VWAP)
2. Opening range / initial balance en la apertura RTH
3. Barrido de liquidez y recuperación en niveles de sesión

Capa transversal: clasificador de régimen intradía (tendencia / rango /
expansión de volatilidad) usando ATR, volumen relativo y estructura de perfil.
Reutilizar el enfoque GMM de la tesis.

**Puerta:** expectancy positiva neta de costos en walk-forward out-of-sample,
con al menos ~200 operaciones y significancia evaluada. Reportar cuántas
variantes se probaron — el sobreajuste por búsqueda múltiple es el modo de falla
dominante en esta fase.

Si ninguna familia pasa, el resultado válido es volver a Fase 1 con hipótesis
nuevas. No es "pasemos igual con la mejor de las tres".

---

## Fase 2 — Calibración de ejecución (4 semanas, costo $0–15)

Replay bar a bar. El objetivo no es validar la estrategia — eso ya se hizo en
Python. Es medir la brecha entre el sistema y el operador.

**Puerta:** la ejecución manual replica el backtest dentro de un margen definido
de antemano sobre al menos 100 operaciones.

Si la brecha es grande, el problema es el operador, no el sistema. Se corrige
antes de avanzar, no después.

---

## Fase 3 — Forward test (4 semanas, costo $0)

Simulado en tiempo real, con reglas prop simuladas y journal completo.

**Puerta:** sobrevive un mes completo bajo las reglas de la firma objetivo, con
desempeño consistente con Fases 1 y 2.

---

## Fase 4 — Primera evaluación real (~$35–50)

Comprar en promoción. Una sola cuenta. Reserva intacta.

**Puerta:** primer retiro cobrado y verificado.

---

## Fase 5 — Escala

Solo tras varios ciclos de retiro cobrados. Recién acá tiene sentido conversar
sobre diversificar entre firmas o aumentar capital asignado.

**Nota sobre dedicarse full time:** esa decisión no pertenece a esta hoja de
ruta. Requiere varios meses de retiros cobrados, colchón de gastos
independiente del trading, y una conversación honesta sobre costo de
oportunidad — Esteban tiene un perfil que abre puertas en mesas
institucionales, y el trading retail fondeado no es el único camino hacia
quant trader o portfolio manager. Vale la pena revisar ambos.
