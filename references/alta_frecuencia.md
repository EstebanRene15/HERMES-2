# Alta frecuencia — memo de investigación (Fase 1c, 2026-10-26)

**Pregunta de Esteban:** hacer el research para operar Hermes en alta frecuencia.
**Respuesta corta:** con los datos y la ruta de ejecución que Hermes tiene, no hay alta
frecuencia viable, y el resultado es final para esta pregunta. La predictibilidad a 1 minuto
existe y es estadísticamente clara, pero vale una fracción del costo de operar. Todo número de
este memo sale de `output/exploracion_hf/` (72 pruebas pre-registradas en `state/edge-log.md`
antes de correr) y de `output/exploracion/` (Fase 1b). Holdout 2023→ intacto. Nada comprado.

## 1. Qué significa "alta frecuencia" y qué tiene Hermes

| Nivel | Horizonte | Qué exige | Hermes hoy |
|---|---|---|---|
| HFT (market making, latencia) | microsegundos a segundos | datos de libro (mbp), colocación, maker/rebates, cola de prioridad | nada de eso |
| Scalping de ticks | segundos a 1–2 min | datos de tick, feed en vivo sub-segundo, órdenes límite | barras de 1 min; un ciclo por minuto contra MT5 |
| Intradía corto | 1–5 min | barras de 1 min, costos de tomador | **esto es lo que se puede medir** |

El agente (`hermes ejecutar`) decide al cierre de cada barra de 1 min y manda órdenes a mercado
contra el spread. Es la ruta de un participante tomador. Toda la pregunta se reduce a: ¿la
predictibilidad a 1–5 min paga ese peaje?

## 2. El peaje: costo por ida y vuelta, en ticks

| Instrumento | Comisión + 0,5 tick/lado (modelo del motor) | Spread del proxy CFD de la demo | |retorno 1 min| mediana / p90 |
|---|---|---|---|
| MES | 1,99 ticks (US$2,49) | US500: 1,2 ticks (0,30 pts) | 3 / 11 ticks |
| MNQ | 3,48 ticks (US$1,74) | USTEC: 3,6 ticks (0,90 pts) | 12 / 44 ticks |

Tasa de acierto mínima con objetivo y stop simétricos de k ticks (p* = ½ + costo / 2k):

| k ticks | MES futuro | MES CFD | MNQ futuro | MNQ CFD |
|---|---|---|---|---|
| 4 | 75 % | 65 % | 94 % | 95 % |
| 8 | 62 % | 57 % | 72 % | 72 % |
| 16 | 56 % | 54 % | 61 % | 61 % |
| 32 | 53 % | 52 % | 55 % | 56 % |

A 1 minuto el movimiento mediano de MES (3 ticks) es apenas 1,5 veces el costo. Ninguna
estrategia direccional sostiene 75 % de acierto. El CFD no mejora nada: su spread solo ya es
comparable al costo completo del futuro.

## 3. Lo que dicen los datos (2019-05 → 2022-12, 896 sesiones, 72 pruebas)

Continuación operable: entrar al cierre de la barra t en la dirección de su retorno, salir al
cierre de t+h. Signo negativo = reversión. Costo restado.

| Contrato | Condición | h | n | bruto (ticks) | t | neto (ticks) |
|---|---|---|---|---|---|---|
| MNQ | incondicional | 1 | 338.362 | +0,52 | 9,9 | **−2,96** |
| MNQ | barra ≥ 2σ | 1 | 19.536 | +1,77 | 6,4 | −1,72 |
| MNQ | primeros 30 min | 1 | 25.595 | +1,59 | 5,7 | −1,89 |
| MNQ | régimen expansión | 1 | 87.230 | +0,86 | 5,2 | −2,62 |
| MNQ | volumen relativo ≥ 2 | 1 | 19.689 | +1,05 | 3,8 | −2,43 |
| MNQ | primeros 30 min | 5 | 5.371 | +3,77 | 2,6 | +0,29 (no significativo) |
| MES | incondicional | 1 | 310.866 | +0,006 | 0,4 | −1,99 |
| MES | régimen rango | 3 | 76.078 | −0,15 | −4,8 | −2,14 |
| MES | incondicional | 2 | 163.554 | −0,11 | −3,9 | −2,10 |

Lead-lag a 1 minuto (Fase 1b, ítem 6): MES adelanta a MNQ un minuto con ρ = 0,021 (t 12,6);
operar MNQ en la dirección del minuto previo de MES rinde +0,42 ticks brutos. Mismo patrón.

**Candidatas con |t| ≥ 3,5 y neto ≥ +1 tick: cero.**

Lectura: en MNQ hay continuación a 1 minuto real, muy significativa, y vale medio tick. Es la
huella de la microestructura (órdenes grandes que se ejecutan en varios minutos, cobertura de
MES↔MNQ). Quien la captura es quien está del lado maker con prioridad en la cola y costo cero
por operación. Para un tomador es siete veces menor que el peaje. En MES ni siquiera existe a 1
minuto, y a 2–5 minutos aparece una reversión diminuta que tampoco cubre el costo.

## 4. ¿Y con datos de tick? Vista previa de costo (Databento, gratis, nada comprado)

| Schema | Instrumento y tramo | Costo | Tamaño |
|---|---|---|---|
| trades | MES 2022 | US$139,76 | 5,4 GB |
| trades | MES 2019-05 → 2022-12 | US$313,02 | 12 GB |
| trades | MNQ 2022 | US$244,21 | 9,4 GB |
| tbbo (trade + mejor cotización) | MES 2022 | US$232,94 | 8,9 GB |
| mbp-1 (libro nivel 1) | MES 2022 | US$293,02 | 175 GB |
| mbp-1 | MES 2019-05 → 2022-12 | US$678,13 | 405 GB |

Lo que esos datos permitirían: medir el desequilibrio de libro y el efecto de las órdenes
grandes con resolución de milisegundos. Lo que no cambian: el peaje de 2–3,5 ticks del tomador
ni el ciclo de 1 minuto del agente. Comprarlos daría una medición más fina del mismo hueco de 3
ticks. **Hermes no recomienda comprarlos** (regla 2: cualquier compra requiere tu confirmación
explícita; esta es la recomendación en contra).

## 5. Qué haría falta para hacer HFT de verdad (fuera del alcance de Hermes)

1. Acceso directo al mercado con órdenes límite y rebates de maker (no una cuenta retail ni CFD).
2. Datos de libro en vivo (mbp) y colocación cerca del matching engine de CME (Aurora).
3. Un motor en C++/Rust con latencia de microsegundos, no un ciclo de Python por minuto.
4. Capital para la infraestructura y la cola de prioridad; y aun así, competir con firmas que ya
   capturan ese medio tick.

Ninguno de los cuatro existe en este proyecto, y los dos primeros no se compran por internet.

## 6. Qué sigue (sin correr)

- La pregunta de alta frecuencia queda **cerrada** en el edge-log (Fase 1c, 0 candidatas).
- La pista que sigue abierta es la de siempre: horizontes donde el costo es pequeño frente al
  movimiento (lección 37) y la decisión de diseño pendiente sobre multiplicidad y potencia
  (`references/phase-gates.md`, "Qué sigue").
- Si Esteban quiere de todas formas comprar datos de tick, el pre-registro de qué hipótesis los
  necesita va antes de la compra, no después.
