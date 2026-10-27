# Patrones detectados

Lecciones extraídas del journal y de las revisiones. Deben ser específicas y
accionables, con la evidencia que las respalda.

Mal: "necesito más disciplina"
Bien: "3 de las últimas 4 pérdidas grandes fueron entradas después de las 11:00
      COL, fuera de la ventana validada"

---


## 2026-10-07 — Lecciones de la construcción y calibración

1. **El costo es la mitad de la historia en 1 minuto.** En un mercado sin edge los
   costos restan 0.07–0.16R por trade (C3). Cualquier hipótesis nueva debe argumentar
   un edge bruto ≥ 0.25R o bajar el costo relativo con stops más amplios o menos
   trades. Si no, no vale la pena testearla.
2. **Contar la multiplicidad es una decisión de diseño, no un detalle.** Contar
   grilla × pliegues (V≈180–370) deja una puerta casi inalcanzable para edges
   realistas (C5). La alternativa debe decidirse ANTES de ver datos reales, nunca
   después de un "casi pasa".
3. **El tamaño de muestra manda más que la estrategia.** Con 5 años de MES, OR
   genera ~700 trades OOS y sweep ~10. Una hipótesis que no puede generar ≥ 400
   trades OOS en el histórico disponible no se puede validar: se descarta por
   diseño o se busca más historia (ES/NQ desde 2010).
4. **Revisar el motor antes de creerle.** Se encontraron 6 errores en v1.0
   (overnight, gaps, p de una cola, régimen, valoración de MNQ, salida por
   max_bars) y faltaba la excursión no realizada para el trailing de Apex. Todos
   inflaban o distorsionaban resultados. Las pruebas en `tests/` deben pasar antes
   de cada corrida.
5. **Nunca valorar MNQ con specs de MES.** Pasar el contrato explícito o dejar que
   se infiera del nombre del archivo.
6. **Proceso:** el pipeline de datos depende de una acción humana (API key y
   aprobación de gasto). Es correcto por regla, pero conviene descargar una sola
   vez la historia más larga posible para no volver a pasar por la puerta de gasto.

## 2026-10-08 — Lecciones de la primera ronda con datos reales (v1.0)

7. **Las reversiones en 1 minuto pierden de forma sistemática en MES, no por ruido.**
   vwap_reversion y vwap_target dan t ≈ −5 a −8 con n > 1.000 (−0.18 a −0.23R).
   Una entrada "al volver dentro de la banda" en 1 minuto compra justo cuando el
   movimiento continúa. Si se vuelve a probar reversión, debe ser con otra
   definición de extensión (p. ej. en 5–15 min) y pre-registrada como hipótesis nueva.
8. **El costo relativo explica ~0.1R, no todo.** opening_range_5m mejora a
   opening_range en ~0.1R por trade (MES: −0.14 → −0.03R) como predecía C3, pero
   sigue sin ser positiva. Bajar el costo es necesario, no suficiente.
9. **MNQ es menos malo que MES para todas las familias**, pero "menos malo" no es
   edge: las dos únicas celdas con R > 0 tienen p_1cola 0.09 y 0.28 sin corregir.
   No se eligen celdas por mirar la tabla: eso es búsqueda múltiple no registrada.
10. **Orden de registro.** El smoke test del pipeline corrió H4 sobre datos reales
    antes de escribir la entrada de pre-registro (la hipótesis ya estaba fijada en
    el reporte y la config). Falla de orden, no de contenido; la regla operativa
    nueva es: escribir la entrada en edge-log ANTES de cualquier comando que toque
    datos reales, incluidos los smoke tests. Para probar el pipeline se usa sintético.
11. **El gasto se decide con la vista previa en la mano.** El total de 4 contratos
    (US$60) superaba el tope; con MES+MNQ (US$19) alcanzó para la pregunta
    principal. La historia larga sigue pendiente y es una decisión de dinero aparte.
12. **Vectorizar sin cambiar la hipótesis exige una prueba de regresión literal.**
    Copiar el motor viejo a `tests/referencia_v12/` y exigir igualdad exacta de
    señales, trades y simulador prop fue lo que permitió ir de 17 min a 100 s sin
    discutir si los números "parecen" iguales.
13. **Las reglas prop cambian y las fuentes terciarias mienten por omisión.** Topstep
    pasó a 55% de consistencia; Apex bajó el drawdown intradía 50K a $2.000 y quitó
    el mínimo de días; ninguna fuente de afiliados lo tenía bien. Verificar contra el
    help center el día de la compra, no antes.
15. **Un auditor que no escribió el código encuentra lo que el autor no ve.** La
    auditoría independiente (agente, lectura + scripts sobre los trades reales)
    encontró tres sesgos que inflaban ≈0.5 tick/trade: precios de stop/objetivo
    fuera de la grilla, "toque = fill" en objetivos y niveles previos contaminados
    tras excluir un día. Ninguno cambió un veredicto, pero habrían hecho pasar más
    fácil a una estrategia marginal. Regla operativa: auditoría independiente antes
    de cada tag.
16. **Excluir un día no es borrarlo.** Los indicadores que miran al día previo deben
    calcularse sobre la serie completa y excluir después; si no, la exclusión
    desplaza la contaminación un día.
17. **Redondear al tick es parte del modelo de costos.** Con stops de ~1 ATR de 1 min
    (6–10 ticks), medio tick de redondeo es 5–8 % del riesgo por trade.
18. **"Conservador por construcción" no implica "conservador en agregado".** Afirmé que
    el motor v1.4 "no mejora ningún resultado"; la revisión midió 7/20 celdas mejor en
    base. Las reglas de fill sí son adversas, pero el paquete traía cambios no
    monótonos. Regla: toda afirmación de dirección de un cambio se verifica con
    `veredictos.csv` antes vs después, y se escribe el número.
19. **La suite verde no es evidencia de protección.** 8 de 11 mutaciones sobrevivían a
    83 pruebas en verde (puerta, Šidák, fuga IS→OOS, fills, sizing). Las pruebas que
    valen afirman el valor exacto o la desigualdad que importa, no que "existe una
    columna". Mutar el código es la forma barata de saber qué protege la suite.
20. **La evidencia se firma sobre commit limpio.** Un manifiesto con `sucio: true`
    no reproduce nada: commit del código → corrida → commit de salidas → tag, en ese orden.
14. **GMM por pliegue no es un clasificador estable.** Sus etiquetas se reasignan en
    cada ventana de 120 días; sirve como filtro adaptativo, no para comparar
    "régimen tendencia" entre años. Si se quiere análisis por régimen comparable,
    usar el de reglas.

## 2026-10-08 — Lecciones de la ronda 3 (cribado H8/H12, piloto H11)

21. **Resuelto el costo, el cuello es la potencia.** Con stops de 0.5 ATR diario el costo
    cae a 0.01–0.02R, pero V ≈ 25–30 pliegues exige t ≈ 2.9 y las anomalías intradía
    publicadas en índices dan Sharpe/trade 0.06–0.10: P(pasar) ≈ 10–20 % aunque el efecto
    exista. Una hipótesis nueva debe argumentar Sharpe/trade ≥ 0.15 **o** n ≥ 1.300, no
    solo "edge bruto ≥ 0.25R" (lección 1, que era por costos de 1 minuto).
22. **Lectura fría antes de escribir código.** H8 y H12 cayeron por literatura, muestra y
    `min_trades_is` en una revisión de 5 minutos de un agente independiente; implementarlas
    habría costado horas y dos celdas de multiplicidad sin posibilidad de pasar.
23. **Piloto en el tramo quemado antes de gastar el holdout.** H11 se cribó con 50 variantes
    sobre 2019–2022 (ya visto por la Fase 1b) sin tocar 2023→. Regla: toda hipótesis con
    P(pasar) baja pasa primero por un piloto con criterio pre-registrado.
24. **El walk-forward criba por frecuencia.** `min_trades_is = 30` con IS de 120 sesiones
    exige ≥ 0.25 señales por sesión; CPI+NFP dan ≈ 11 por IS → ningún pliegue válido.
    Cualquier hipótesis de eventos o baja frecuencia muere ahí antes que en la puerta:
    contarlo como criterio de viabilidad (lección 3 ampliada).
25. **Árbol de trabajo con CRLF e índice con LF.** Cualquier reescritura de archivo infla
    el diff a archivo completo (2.000 líneas por 267 reales). Normalizar a LF antes de
    revisar (`git ls-files --eol`); `verificar.ps1` no lo detecta.
26. **El generador sintético pierde la barra 09:30 tras el cambio de horario** (suma días
    en tiempo absoluto): ~1/3 de los días sintéticos de 2025 arrancan a las 10:30 y las
    estrategias con máscara de minuto exacto (H4, H11) no operan ese día. En datos reales
    el 100 % de los días abre a las 09:30. Arreglar el generador cambiaría C1–C5 (misma
    semilla, distinta serie): deuda registrada, no corregida en esta versión.
27. **Una estrategia sin señales rompía el walk-forward** (índice vacío sin tz). 117
    pruebas en verde no lo cubrían porque todas las estrategias emiten señales. Corregido
    con prueba (`test_walkforward_estrategia_sin_senales_no_rompe`).
28. **Proceso:** el límite de sesión de la API cortó la voz externa de ingeniería; `/review`
    y `/test-audit` se hicieron en línea (misma cabeza que escribió el código). Menos
    independencia que en v1.1: la próxima auditoría externa del motor sigue pendiente.

## 2026-10-08 — Lecciones de la ronda 4 (RR 1:3)

29. **El RR no es una fuente de edge, es una forma de pago.** Con objetivo 3R y stop 1R, el
    objetivo se tocó el 15–26 % de las veces en cuatro celdas: lo que predice un paseo aleatorio
    con "stop primero". Una estrategia 3:1 necesita exactamente el mismo edge direccional que una
    1:1; solo lo reparte distinto (pocos aciertos grandes). Pedir "RR 1:3" no cambia la pregunta
    de investigación, que sigue siendo dónde está la dirección.
30. **Stops estructurales pequeños en MES se barren.** Con stops de 6–8 puntos (inside bar de
    15 min, mínimo del pullback) MES pierde con t ≈ −3.5 en ambas estructuras; MNQ, con stops
    proporcionales de 26–36 puntos, queda en ≈ 0. Mismo patrón que H1/H6 (lección 7) y que el
    costo relativo (lección 1): en MES el ruido de 1 minuto es del tamaño del stop.
31. **El RR realizado es menor que el nominal.** El 3R se define sobre el cierre de la señal; el
    motor mide R sobre la entrada real: la mediana del pago en objetivo fue 2.82–2.97R y el
    riesgo real sube con el gap de apertura. Toda hipótesis con objetivo fijo debe declarar el RR
    sobre la entrada, no sobre la señal.
32. **Catálogo agotado para intradía en micros con la puerta vigente.** Tras cuatro rondas
    (momentum/ruptura ×4, reversión ×3, eventos, microestructura, compresión, VWAP como soporte)
    nada supera ≈ +0.05R OOS ni Sharpe/trade 0.03 en el mejor caso. La siguiente decisión no es
    otra hipótesis: es de diseño (multiplicidad, cuenta propia vs. prop, escala temporal).

## 2026-10-26 — Lecciones de la pista D (agente de ejecución)

33. **Separar tubería de edge.** Conectar una estrategia con expectancy negativa a una demo no
    dice nada del edge, pero sí mide lo que ningún backtest mide: slippage real, latencia, zona
    horaria del broker, comportamiento del kill switch. Por eso el modo `tuberia` existe y el
    journal lo etiqueta `evidencia_de_edge = false`: que nadie, ni Hermes, confunda un buen día
    de demo con una validación.
34. **Los límites que quedan se hacen código, no texto.** Kill switch, pérdida diaria, cierre
    forzado y una posición a la vez viven en la guardia, no solo en CLAUDE.md. Un límite que
    depende de que alguien lo recuerde no es un límite. (La restricción demo/real que esta
    lección citaba originalmente fue retirada por Esteban el mismo día: la decisión de cuenta
    es suya, y Hermes la registra, no la impone.)
35. **El vigilante decide antes de la orden, no después.** El orden del ciclo es señal → guardia
    → vigilante → orden. Si el vigilante solo comentara después, sería un diario, no una
    supervisión. `pausar` bloquea la entrada de esa barra; `detener` (atraso > 30 min o spread
    5× el máximo) la de todas hasta que el contexto cambie.

## 2026-10-26 — Lecciones de la Fase 1c (alta frecuencia)

36. **Significativo no es operable.** La continuación a 1 min en MNQ tiene t ≈ 10 (n 338 mil) y
    vale 0,5 ticks; el costo de ida y vuelta es 3,5. Un efecto puede ser real, enorme en t y
    económicamente nulo para quien paga spread y comisión. La columna que manda es el neto en
    ticks, no la t.
37. **El costo relativo crece al acortar el horizonte.** A 1 min el |retorno| mediano de MES es
    3 ticks y el costo 2: hay que acertar el 75 % con objetivo de 4 ticks. A 60 min el mismo costo
    es el 5 % del movimiento. Acortar horizonte no "da más oportunidades": da más veces el mismo
    peaje. La alta frecuencia es un negocio de costo cero (maker, rebates, prioridad), no de señal.
38. **Antes de comprar datos más finos, preguntar qué hueco cierran.** Los datos de tick (US$140–680)
    medirían con más precisión el mismo hueco de 3 ticks; no lo cierran. Solo se compran si una
    hipótesis los necesita para existir (p. ej. desequilibrio de libro), y esa hipótesis además
    requeriría una ruta de ejecución que Hermes no tiene.

## 2026-10-26 — Lecciones de la Fase 1d y del bucle de mejora

39. **Fuera de NY hay menos movimiento con el mismo peaje.** Londres mueve la mitad por barra que NY y Asia un
    cuarto, con 12 % y 9 % del volumen; las familias de reversión y ruptura pierden más ahí (−0,35 a −0,49R en
    MES). Buscar sesiones nuevas no cambia la ecuación costo/movimiento, la empeora.
40. **El generador automático es una máquina de multiplicidad: hay que contarla.** Cada lote de mutaciones se
    pre-registra con su número de variantes antes de correr y el acumulado del proyecto (7.109 + lotes
    automáticos) se mantiene en el edge-log. Un bucle que "mejora" sin contar lo que prueba solo fabrica
    falsos positivos.
