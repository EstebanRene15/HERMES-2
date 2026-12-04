# Hipótesis propuestas para la fase B (síntesis I4)

Síntesis I4 de Hermes v2.1 (fase A), 2026-10-28. Sale de `indices.md` (I1), `oro_eurusd.md` (I2) y
`ejecucion_noticias.md` (I3). **Nada de esto se corrió en la fase A.** Cada hipótesis se pre-registra en
`state/edge-log.md` ANTES de correrla (regla 7). La numeración final la pone el integrador (la siguiente libre
en el edge-log es H23). Aquí se llaman HP-1 a HP-7 y van **ordenadas por prior**, de la más probable a la menos
probable. Que ninguna pase es un resultado válido y final (regla 5).

Lo que pidió Esteban está cubierto así: un bot actual condicionado a días de evento (HP-5, ruptura de apertura
solo en días con dato alto a las 08:30), un filtro de riesgo (HP-1, la posición abierta al FOMC) y una hipótesis
por bot (nq_orb y es_orb: HP-1, HP-2, HP-5, HP-6; eur_orb: HP-1, HP-4; xau_asia: HP-7).

## Resumen

| HP | Bot | Tipo | Prior | n exploración | n holdout hoy | ¿Puede pasar la puerta (n ≥ 200 en holdout)? |
|---|---|---|---|---|---|---|
| HP-1 | nq_orb, es_orb, eur_orb | riesgo (FOMC a las 14:00) | alto | ≈ 38 operaciones (n efectivo ≈ 30) | ≈ 35, solo si pasa la exploración | no aplica: es riesgo, no ventaja |
| HP-2 | nq_orb, es_orb | costo de ejecución (entrada de las 10:00) | medio | ≈ 70 NQ y ≈ 76 ES (≈ 90 con CB_CONF) | no medible (el CFD no tiene 1 min de 2023 en adelante); forward | no aplica: es costo |
| HP-3 | conocimiento del cerebro | descriptiva (deriva previa a las 10:00) | bajo-medio | 86 días (≈ 130 con CB_CONF) | no se usa; forward | no: conocimiento |
| HP-4 | eur_orb | ventaja (solo largos, con control de tendencia) | bajo-medio | ≈ 330 | ≈ 165 | no hoy; hacia febrero de 2027 |
| HP-5 | nq_orb, es_orb | ventaja (solo días con dato alto a las 08:30) | bajo | ≈ 139 por instrumento | ≈ 142 | no hoy; hacia mediados de 2028 |
| HP-6 | nq_orb, es_orb | ventaja (solo con volumen relativo alto en la barra de rango) | bajo | ≈ 435 por instrumento | ≈ 460 | sí |
| HP-7 | xau_asia | ventaja (entrar después del fix de Tokio) | bajo | ≈ 740 | ≈ 335 | sí |

El prior es un juicio del sintetizador con la evidencia de I1–I3, no un número medido. "Bajo" significa que la
variante tendría que multiplicar por 2 a 5 la ventaja bruta que ya medimos para pasar, algo que la literatura
sugiere como posible pero no probable.

## Reglas comunes (valen para las siete)

**Particiones (spec B.2, `hermes/multiactivo/datos.py`).**
- NQ, ES: exploración = futuros MNQ/MES de 1 minuto (`datos/mnq_1m.parquet`, `datos/mes_1m.parquet`),
  2019-05-06 → 2022-12-30, agregados a 15 min cuando la estrategia es de 15 min. Holdout = CFD USTEC.f y US500.f
  M15 del bróker, 2023-01-03 → hoy.
- XAU: exploración = CFD XAUUSD M15, 2022-08-15 → 2025-06-30. Holdout 2025-07-01 → hoy.
- EUR: exploración = CFD EURUSD M15, 2022-10-31 (primer dato real) → 2025-06-30. Holdout 2025-07-01 → hoy.
- El holdout solo se abre para una hipótesis pre-registrada que pase su piloto. Fuera de eso solo se lee para el
  costo (spread). Nada de este documento leyó precios del holdout.

**Costos (como `hermes/multiactivo/backtest.py`).** Costo por operación = 1,2 × spread de la barra de entrada
(base) y 2,0 × spread (estrés). R = (pnl en puntos − costo) / riesgo inicial en puntos. En la exploración de NQ y
ES (futuros, sin spread) el spread es la mediana del CFD por hora ET; en el holdout y en XAU/EUR es el campo
`spread` de la barra. Stop y objetivo en la misma barra cuentan como stop.

**Sensibilidad de evento (se reporta, no es criterio).** Las barras no ven el spread del minuto del dato
(EN-10). En NQ y ES se reporta además: (a) stops re-simulados con 1 minuto (llenado = peor entre el stop y la
apertura del minuto que lo cruza, I3-H5) y (b) 3 × spread en las entradas de las 10:00:00 de días con dato a las
10:00. Si el resultado cambia de signo con la sensibilidad, se dice.

**Piloto y puerta (las de la Fase 2, edge-log 2026-10-27).** Piloto en exploración: n ≥ 100, expectancy > 0 en
base y en estrés, p < 0,05 sin corregir (t de una cola sobre la media de R). Se reporta además el p con Šidák
sobre las celdas de ventaja de esta ronda (V = 6: HP-4 1, HP-5 2, HP-6 2, HP-7 1; α por celda ≈ 0,0085).
Puerta en holdout: n ≥ 200, expectancy > 0 neta en base y estrés, p con Šidák sobre las candidatas < 0,05. La
puerta nunca se relaja.

**Precondiciones.** HP-4, HP-5 y HP-7 tienen una precondición descriptiva que prueba el mecanismo sin mirar el R
de la estrategia. Si la precondición falla, el backtest de esa variante no se corre y la variante no se gasta.

**Conteo de variantes.** Celdas de ventaja: 6 (suman al conteo del proyecto: 7.152 + lotes automáticos + 6).
Pruebas de riesgo, costo o descriptivas: HP-1, HP-2, HP-3 y las tres precondiciones; se pre-registran y se
reportan, pero no son variantes de ventaja.

**Frecuencia de las operaciones.** H18: 883 operaciones en ≈ 922 sesiones de NQ (0,96 por sesión), 890 en ES
(0,97), 664 en ≈ 691 de EUR (0,96). H20 en XAU: 740 en 751 noches de domingo a jueves (0,985). Sesiones
contadas con calendario hábil, sin leer precios.

**Potencia.** Efecto mínimo detectable (una cola 5 %, potencia 80 %) ≈ 2,49 × DE / √n. DE del R: 1,03–1,13
(NQ, ES), 1,20 (EUR), 1,28 (H20 en XAU) (tabla de I3). Ventaja bruta medida: H18 +0,05 a +0,10 R, H20 +0,03 a
+0,09 R. Costo medio de spread por operación: NQ 0,030 R, ES 0,054 R, EUR ≈ 0,08 R, XAU H20 ≈ 0,05 R (estrés
= 2 veces eso).

### Eventos por tramo (partes del calendario de K1 y K2 al 2026-10-28; provisional hasta que K3 publique `eventos_macro.csv`)

| Evento | Por año | NQ/ES expl. | NQ/ES holdout | XAU expl. | EUR expl. | XAU/EUR holdout |
|---|---|---|---|---|---|---|
| CPI | 12 | 44 | 45 | 34 | 32 | 15 |
| NFP | 12 | 43 | 45 | 34 | 32 | 15 |
| RETAIL | 12 | 44 | 46 | 35 | 32 | 16 |
| GDP_ADV | 4 | 14 | 15 | 11 | 10 | 5 |
| PPI | 12 | 44 | 45 | 34 | 32 | 15 |
| ISM_MFG | 12 | 43 | 46 | 34 | 32 | 16 |
| ISM_SRV | 12 | 43 | 46 | 34 | 32 | 16 |
| FOMC programado | 8 | 28 | 30 | 23 | 22 | 10 |
| ECB (con las no programadas) | 8 | 31 | 30 | 23 | 21 | 10 |
| Días con CPI, NFP, RETAIL o GDP_ADV a las 08:30 | ≈ 40 | 145 | 148 | 113 | 105 | 49 |
| Días con dato a las 10:00 (ISM_MFG, ISM_SRV, JOLTS, UMICH) | ≈ 45 | 165 | 167 | 124 | 116 | 58 |

CB_CONF (Conference Board, último martes del mes a las 10:00) no está en las partes de K1; I1 e I3 recomiendan
agregarlo como impacto medio. **Lo raro no llega a n ≥ 200:** un bot que opere solo un tipo de evento mensual
(≈ 11,5 operaciones al año) tardaría unos 17 años en juntar 200 en el holdout; uno de FOMC o de BCE (≈ 8 al
año), unos 26.

---

## HP-1. La posición de H18 abierta al FOMC (filtro de riesgo) — prior alto

- **Bots:** nq_orb, es_orb, eur_orb (H18 rr 2,0). xau_asia no aplica (no está abierto a las 14:00).
- **Afirmación falsable:** en días de FOMC programado (comunicado 14:00 ET), las operaciones H18 todavía abiertas
  a las 13:45 tienen una desviación estándar de ΔR_post = R final bruto − R a mercado al cierre de la barra de las
  13:30 (13:45 ET) mayor que la de las operaciones abiertas a las 13:45 en días sin FOMC (Brown-Forsythe de una
  cola, p < 0,05), con razón de desviaciones estimada ≥ 1,5. Prueba agrupada de los tres bots (el R ya está
  normalizado); por bot solo se describe. **Se refuta** si p ≥ 0,05 o si la razón es < 1,5.
- **Secundario, solo reporte:** diferencia de medias entre salir a las 13:45 y mantener. No tiene potencia (error
  estándar ≈ 0,13 R con n ≈ 38): no se puede afirmar que salir antes "no cuesta".
- **Mecanismo y fuentes:** la volatilidad del S&P el día del FOMC es cerca de 40 % mayor y la víspera cerca de la
  mitad (Bomfim, FEDS 2000-50 `[texto]`); el FOMC dispara el volumen sin saltos de precio igual de grandes
  (Bollerslev, Li y Xue 2018 `[texto]`); en FX el volumen queda alto más de una hora (Chaboud et al., IFDP 823
  `[texto]`); la práctica institucional es estar plano alrededor del FOMC (MyFundedFutures `[texto]`, BIS 2020
  `[texto]`). La deriva previa al FOMC, que podría haber favorecido a los largos, desapareció después de 2015
  (Kurov, Wolfe y Gilbert `[abstract]`).
- **Datos y partición:** exploración. NQ y ES con futuros a 15 min (2019-05-06 → 2022-12-30, 28 FOMC
  programados); EUR con CFD M15 (2022-10-31 → 2025-06-30, 22 FOMC). Operaciones de
  `output/multiactivo/fase2/ops_exploracion_H18_{NQ,ES,EUR}_rr2p0.csv` y las barras para el precio de las 13:45.
  Se excluyen las reuniones no programadas. Holdout solo si pasa (NQ/ES 30 FOMC, EUR 10).
- **Horizonte:** de las 13:45 a la salida de la operación (15:45 o antes por stop u objetivo).
- **Costos:** el modelo cobra el spread una vez por operación, así que salir antes no cambia el costo en el
  modelo y ΔR_post es bruto. En vivo una salida a mercado a las 13:45 paga medio spread de esa hora.
- **n esperado:** exploración ≈ 38 operaciones en FOMC (NQ ≈ 16, ES ≈ 14, EUR ≈ 8) frente a ≈ 1.190 abiertas a
  las 13:45 en otros días. NQ y ES del mismo día están muy correlacionados, así que el n efectivo es menor (≈ 30).
  Holdout ≈ 35 (NQ ≈ 17, ES ≈ 14, EUR ≈ 4).
- **Potencia:** buena para la dispersión (con razón real de 1,5 y normalidad, ≈ 0,9; menos con R acotado y la
  correlación NQ–ES). Nula para la media.
- **Puerta:** no aplica (no es ventaja). Si se confirma, cerrar H18 a las 13:45 los días de FOMC es un cambio de
  estrategia con entrada en `state/rules-changed.md` (regla 7) y la evidencia de esta prueba. El cerebro no
  puede hacerlo con `pausar_hasta`: H18 no entra después de las 11:30, así que pausar no toca esa exposición.

## HP-2. Retrasar la entrada de las 10:00 en días con dato a las 10:00 (costo de ejecución) — prior medio

- **Bots:** nq_orb, es_orb. eur_orb no se puede medir (no hay EUR a 1 minuto en su exploración).
- **Afirmación falsable:** en MNQ y MES de 1 minuto de la exploración, para las operaciones H18 rr 2,0 con entrada
  a las 10:00:00 en días con dato de EE. UU. a las 10:00 (ISM_MFG, ISM_SRV, JOLTS, UMICH, y CB_CONF si K3 lo
  agrega), entrar en la apertura del minuto 10:02 en vez de las 10:00 cambia el R bruto medio en menos de ±0,03 R
  (TOST, α 5 %, por contrato). Misma señal, mismos precios de stop y de objetivo, R en unidades del riesgo
  original. Si el stop o el objetivo se tocan antes de las 10:02, la operación retrasada no se abre y vale 0.
  **Se refuta** si el intervalo de 90 % de ΔR sale de ±0,03 R. Si es más ancho sin salirse, el resultado es
  inconcluso y no se cambia nada.
- **Control:** la misma diferencia en las entradas de las 10:00:00 de días sin dato a las 10:00 (≈ 320 en NQ y
  ≈ 350 en ES).
- **Mecanismo y fuentes:** el ajuste a la noticia empieza a los 10 s y termina hacia los 40 s, con sobrerreacción
  corregida en los minutos 2–3 (Ederington y Lee `[abstract]`); los creadores de mercado rápidos abren el spread
  el minuto antes y lo cierran el minuto después (FCA OP63 `[texto]`); en el dato el precio salta casi sin volumen
  con el spread abierto (Fleming y Remolona `[texto]`/`[abstract]`). El bot en vivo manda la orden entre las
  10:00:00 y las 10:00:20 (ciclo de 20 s de `hermes/bots/bot.py`) y bloquea la señal sin reintento si el spread
  supera 3 × la mediana de la hora (hallazgo de código de I3). **En contra:** la deriva previa de los datos de las
  10:00 (Kurov et al. `[texto]`) implica que el resto del ajuste va en la dirección de la ruptura de la barra de
  las 09:45, y retrasar perdería ese tramo. HP-3 mide si esa deriva existe en nuestros datos.
- **Datos y partición:** solo exploración (2019-05-06 → 2022-12-30) con `datos/mnq_1m.parquet` y
  `datos/mes_1m.parquet`, cruzando las entradas de `ops_exploracion_H18_{NQ,ES}_rr2p0.csv` con el calendario C.1.
  Holdout no medible: no tenemos el CFD a 1 minuto de 2023 a 2025 (si el tope de 100.000 barras del terminal vale
  también para M1, son unos tres meses, todos de 2026). La confirmación es forward, con barras M1 y ticks del
  bróker en solo lectura.
- **Horizonte:** la operación (10:00 o 10:02 → salida).
- **Costos:** el futuro no tiene spread, así que ΔR es bruto. La otra mitad (cuánto spread se ahorra) se mide
  forward con ticks (I3-H1). **Regla de decisión:** retrasar solo si la cota inferior del intervalo de ΔR es mayor
  que menos el ahorro de spread medido, en R.
- **n esperado:** con las partes de K1 hay 165 días con dato a las 10:00 en la exploración (18 % de las sesiones);
  si las entradas de las 10:00 se reparten igual, ≈ 70 en NQ y ≈ 76 en ES; ≈ 88 y ≈ 95 si se agrega CB_CONF. El
  número exacto sale del cruce con C.1.
- **Potencia:** depende de la DE de ΔR, que se mide con los mismos datos. Con DE ≈ 0,2 R y n ≈ 70 el error
  estándar es ≈ 0,024 R y el intervalo de 90 % (± 0,04 R) no cabe en ±0,03 R: la equivalencia no se puede
  demostrar (harían falta ≈ 380 entradas). Con DE ≈ 0,1 R la potencia sería ≈ 0,6. Lo más probable es un
  resultado inconcluso, y entonces no se cambia nada.
- **Puerta:** no aplica (ejecución). Cualquier cambio en la entrada del bot pasa por `state/rules-changed.md`
  (regla 7).

## HP-3. Deriva previa de los datos de las 10:00 en MNQ y MES (descriptiva) — prior bajo-medio

- **Para:** el conocimiento del cerebro (qué esperar de la barra de las 09:45 en días de ISM). Además informa
  HP-2.
- **Afirmación falsable:** en días con ISM_MFG o ISM_SRV a las 10:00 (y CB_CONF si existe en C.1), el signo del
  retorno de MNQ, y por separado el de MES, entre la apertura de las 09:30 y el cierre del minuto 09:59 coincide
  con el signo de 10:00 → 10:05 en más del 50 % de los días (binomial de una cola, p < 0,05 por contrato; se
  reporta Šidák sobre 2 porque son casi los mismos días). **Se refuta** si la proporción es ≤ 0,5 o p ≥ 0,05.
- **Mecanismo y fuentes:** Kurov, Sancetta, Strasser y Wolfe (BCE WP 1901 `[texto]`) encuentran deriva desde unos
  30 min antes en 7 de 21 anuncios, cinco a las 10:00, con 44 % del ajuste antes del dato en promedio (E-mini
  2008–2014); cerca del 60 % de los saltos de 10:00 a 10:05 del futuro del S&P coinciden con un dato (Miao et al.
  `[texto]`). En contra: el efecto se publicó en 2016 y 2019, los autores ven menos deriva donde el dato tiene
  embargo estricto, y la deriva previa al FOMC se apagó después de publicarse.
- **Datos y partición:** solo exploración, MNQ y MES de 1 minuto, 2019-05-06 → 2022-12-30. Proxy de la sorpresa
  = signo de la reacción 10:00 → 10:05 (no tenemos consenso de analistas). El holdout no sirve (el CFD M15 no
  resuelve 10:00 → 10:05); se acumula forward.
- **Horizonte:** 09:30 → 10:05.
- **Costos:** no aplica (descriptiva, sin operación).
- **n esperado:** 86 días (43 ISM_MFG + 43 ISM_SRV en las partes de K1); ≈ 130 con CB_CONF.
- **Potencia:** si la coincidencia real fuera 0,60, ≈ 0,58 con n = 86 y ≈ 0,74 con n = 130; si fuera 0,55,
  ≈ 0,2–0,3.
- **Puerta:** no. Es conocimiento, nunca una regla de entrada por sí sola.

## HP-4. eur_orb solo largos, con control de tendencia — prior bajo-medio

- **Bot:** eur_orb (H18 rr 2,0 en EURUSD).
- **Precondición (mecanismo, descriptiva):** en EUR M15 de exploración, la media por día de d = retorno por hora
  de 11:00 → 15:45 ET menos retorno por hora de 02:00 → 08:15 ET es mayor que cero (t pareada de una cola,
  p < 0,05; n ≈ 690 días). Restar por hora dentro del mismo día quita la tendencia. Si falla, HP-4 se cierra sin
  correr el backtest.
- **Por qué hace falta el control:** en la exploración el EUR subió 19,4 % (de 0,98751 a 1,17889, primer y último
  cierre de `datos/mt5/eur_m15.parquet` entre 2022-10-31 y 2025-06-30; cálculo de I4), unos 2,6 pb por día hábil.
  Si esa deriva fuera pareja en las 24 horas, una operación larga de 6 horas ganaría ≈ 0,6 pb ≈ 0,05 R por pura
  tendencia (riesgo mediano de 14 pb), y la diferencia largos menos cortos sería ≈ 0,09 R. Eso es más que el umbral
  de 0,05 R de OE-H1, que tal como está escrita confunde tendencia con mecanismo.
- **Afirmación del bot:** H18 rr 2,0 en EURUSD tomando solo las rupturas al alza (las bajistas no se operan) tiene
  expectancy > 0 en base y estrés con p < 0,05 en el piloto, y pasa la puerta en el holdout. **Requisito
  adicional, más estricto que la puerta:** se reporta el R de los largos descontando la deriva media del tramo
  (deriva por hora × horas en posición / riesgo). Si pasa solo sin descontar, se declara "pasa por tendencia" y
  no es ventaja.
- **Mecanismo y fuentes:** el dólar sube antes de cada fix y baja después, unos 2,5 pb por día, y las monedas del
  G9 salvo el yen se aprecian contra el dólar en horas de EE. UU. (Krohn, Mueller y Whelan, 1999–2019 `[texto]`;
  euro de 11:00 a 17:00 ET ≈ +6,9 % anualizado, t 6,8, fila reconstruida de la tabla y cotejada con el texto); el
  EUR/USD rindió +10,0 % anualizado en la sesión de EE. UU. y −8,4 % en la europea, rentable neto de costos de EBS
  (Breedon y Ranaldo, BNS 2011, 1997–2007 `[texto]`); en días de FOMC el dólar pierde contra el G10 (Mueller,
  Tahbaz-Salehi y Vedolin `[texto]`). Tamaño esperado: del orden de 1 pb por hora de diferencia entre las dos
  franjas (cálculo de I4 con las cifras de Krohn et al.).
- **En contra:** anomalía publicada (2011, 2021 y 2024) que pudo decaer. Techo de ≈ 0,19 R por operación (2,7 pb
  diarios sobre 14 pb de riesgo, OE-04) frente a un costo de ≈ 0,10 R base y ≈ 0,16 R estrés: para empatar en
  estrés los largos necesitan ≈ 0,16 R brutos.
- **Datos y partición:** EUR CFD M15. Exploración 2022-10-31 → 2025-06-30. Holdout 2025-07-01 → hoy.
- **Horizonte:** la operación (entrada 10:00–11:45 → 15:45). La precondición usa franjas fijas en ET (las
  semanas de desfase de horario mueven los fixes una hora; se aceptan como ruido).
- **Costos:** 1,2 × y 2,0 × el spread de la barra de entrada.
- **n esperado:** exploración ≈ 330 largos (la mitad de 664; el reparto real por dirección no se miró, para no
  contaminar). Holdout ≈ 165 hoy (≈ 343 días hábiles × 0,96 × 0,5). **Puerta:** no se alcanza hoy; con ≈ 120
  largos por año, n ≥ 200 hacia febrero de 2027.
- **Potencia:** efecto mínimo detectable ≈ 0,16 R en el piloto y ≈ 0,23 R con n = 165. La precondición tiene
  buena potencia si el efecto conserva al menos la mitad de su tamaño publicado (t ≈ 2; con el tamaño completo
  t ≈ 4, suponiendo una DE diaria de d de unos 6 pb por hora, que se mide).

## HP-5. nq_orb y es_orb solo en días con dato alto a las 08:30 (bot condicionado a evento) — prior bajo

- **Bots:** nq_orb, es_orb (H18 rr 2,0 sin otro cambio). EUR queda fuera: n de holdout ≈ 49 días y OE-H5 predice
  que en EUR no mejora.
- **Días (fijados por código, no por la columna impacto):** CPI, NFP, RETAIL o GDP_ADV a las 08:30 ET en
  `datos/calendario/eventos_macro.csv`. El PPI queda fuera por evidencia (no significativo en Gilbert et al.).
- **Precondición (mecanismo de costo, descriptiva, I1-H2):** en la exploración, el rango de la barra de las 09:30
  esos días es al menos 1,25 veces la mediana de los días sin ningún evento de EE. UU. del calendario entre las
  08:00 y las 10:30, y el costo en R (spread / riesgo) es al menos 20 % menor (Mann-Whitney de una cola, p < 0,05,
  y cociente de medianas en el umbral). Si falla, HP-5 se cierra sin correr el backtest.
- **Afirmación del bot:** H18 operando solo esos días tiene expectancy > 0 en base y estrés con p < 0,05 en el
  piloto de cada contrato, y pasa la puerta en el holdout.
- **Mecanismo y fuentes:** (1) costo: tras el dato la volatilidad sigue alta unos 15 min en el futuro (Miao et al.
  `[texto]`) y cerca de una hora en divisas (Andersen et al. 2003 `[texto]`), y el volumen de EUR/USD queda alto
  unas dos horas tras NFP (Chaboud et al. `[texto]`). Un rango más ancho a las 09:30 baja el spread medido en R.
  (2) señal: el momentum intradía es más fuerte en días de noticias macro (Gao et al. `[abstract]`) y la ruptura
  de apertura rinde más con volumen anormal, +0,08 R frente a −0,02 R por operación (Zarattini, Barbon y Aziz
  `[texto]`, acciones 2016–2023, solo comisiones, sin revisión por pares).
- **En contra:** la media se ajusta en minutos y lo que sigue es independiente del primer minuto (Andersen et al.
  2007 `[texto]`, Ederington y Lee `[abstract]`); tras aperturas grandes hubo reversiones que el costo casi anula
  (Grant, Wolf y Yu `[abstract]`). El ahorro de costo es chico: con un rango 1,25 veces mayor el costo base baja de
  0,036 a 0,029 R en NQ y de 0,065 a 0,052 R en ES. Casi toda la mejora tendría que venir de la señal.
- **Datos y partición:** exploración = futuros MNQ/MES a 15 min, 2019-05-06 → 2022-12-30. Holdout = CFD
  USTEC.f/US500.f M15, 2023-01-03 → hoy.
- **Horizonte:** la operación (señal 09:45–11:30 → salida 15:45).
- **Costos:** 1,2 × y 2,0 × el spread; más la sensibilidad de evento de las reglas comunes.
- **n esperado:** exploración 145 días (K1) → ≈ 139 operaciones en NQ y ≈ 140 en ES. Holdout 148 días hasta el
  2026-10-27 → ≈ 142. **Puerta:** no se alcanza hoy. Con ≈ 38 operaciones al año, n ≥ 200 hacia mediados de 2028.
  Si pasa el piloto antes, queda como candidata en espera, corriendo en modo tubería y etiquetada como no-edge
  (regla 9), hasta juntar n ≥ 200.
- **Potencia:** efecto mínimo detectable ≈ 0,23 R por contrato, frente a una ventaja bruta de H18 de +0,05 a
  +0,10 R. Solo se vería un efecto 2 a 4 veces mayor que el incondicional.
- **Alternativa no recomendada:** sumar ISM_MFG y FOMC al conjunto (I1-H3) llevaría el holdout a ≈ 200 hoy, pero
  mezcla tres mecanismos distintos (dato ya absorbido a las 08:30, entrada en el segundo del dato a las 10:00 y
  posición abierta a las 14:00). Si el integrador la prefiere, debe reemplazar a HP-5, no sumarse.

## HP-6. nq_orb y es_orb solo con volumen relativo alto en la barra de rango — prior bajo

- **Bots:** nq_orb, es_orb.
- **Afirmación falsable:** H18 rr 2,0 operando solo cuando el volumen de la barra 09:30–09:45 es mayor o igual
  que la mediana del volumen de esa misma barra en las 14 sesiones previas (solo pasado) tiene expectancy > 0 en
  base y estrés con p < 0,05 en el piloto, y pasa la puerta en el holdout. Umbral y ventana fijados por I1 antes
  de ver resultados, sin grilla.
- **Mecanismo y fuentes:** la ruptura de apertura funciona en "acciones en juego" (Zarattini, Barbon y Aziz
  `[texto]`; en QQQ, Zarattini y Aziz `[texto]`, sin deslizamiento); el momentum intradía es más fuerte en días de
  alto volumen (Gao et al. `[abstract]`). Generaliza HP-5 a los días de noticia que no están en el calendario.
- **En contra:** las familias de momentum intradía ya fallaron con costos en nuestros datos (H4, H11, H17 en
  `state/edge-log.md`); los resultados de Zarattini et al. son sin deslizamiento y con parámetros elegidos en la
  misma muestra; reversión tras aperturas grandes (Grant, Wolf y Yu `[abstract]`).
- **Datos y partición:** exploración = futuros MNQ/MES con volumen real del CME, agregados a 15 min, 2019-05-06 →
  2022-12-30. Holdout = CFD M15 con `tick_volume` (otra medida; el umbral relativo a la propia mediana la hace
  comparable, pero el cambio de medición se declara en el pre-registro).
- **Horizonte:** la operación. **Costos:** 1,2 × y 2,0 × el spread, más la sensibilidad de evento.
- **n esperado:** ≈ 435 por contrato en exploración (la mitad de 883 y 890, menos 14 sesiones de arranque).
  Holdout ≈ 460. **Puerta:** alcanzable hoy.
- **Potencia:** efecto mínimo detectable ≈ 0,13 R en piloto y en holdout. El filtro tendría que más o menos
  duplicar la ventaja bruta.

## HP-7. xau_asia entrando después del fix de Tokio — prior bajo

- **Bot:** xau_asia (H20 en XAUUSD).
- **Precondición (mecanismo, pareada, descriptiva, OE-H2):** en XAU M15 de exploración, en las noches de domingo
  a jueves, el retorno POR HORA desde la apertura de la primera barra que empieza a las 10:00 de Tokio o después
  (21:00 ET con horario de verano de EE. UU., 20:00 ET sin él) hasta el cierre de la barra de las 02:30 es mayor
  que el retorno por hora desde la apertura de la barra de las 18:15 hasta esa misma barra (t pareada de una cola,
  p < 0,05; n ≈ 740 noches). Por hora, porque los tramos tienen largos distintos y una deriva pareja favorecería
  al tramo largo. Corte en el fix de Tokio y no en la apertura de la SGE (elegido antes de correr). Si falla, HP-7
  se cierra sin correr el backtest.
- **Afirmación del bot:** H20 con entrada en la apertura de esa barra (21:00 o 20:00 ET) en vez de las 18:15, la
  misma salida (cierre de la barra de las 02:30) y stop de 3 × ATR(14) calculado en la barra previa a la entrada,
  tiene expectancy > 0 en base y estrés con p < 0,05 en el piloto, y pasa la puerta en el holdout.
- **Mecanismo y fuentes:** el dólar se aprecia antes del fix de Tokio y se deprecia después (cartera del dólar
  −5,0 % y +5,3 % anualizado alrededor de Tokio; euro del fix a las 02:00 ET +5,89 %; Krohn, Mueller y Whelan
  `[texto]`). Que el oro, cotizado en dólares, siga ese patrón es una inferencia nuestra: el paper no estudia el
  oro. Contexto: el oro tendió a subir de noche (Blose y Gondhalekar `[abstract]`) y la sesión diurna de la SGE
  abre a las 20:00–21:00 ET (SGE `[texto]`). Costo: el spread mediano de XAU es 0,19 en las horas de 20 y 21 ET
  frente a 0,21 a las 18 (`output/multiactivo/mapas/por_hora_xau.csv`, exploración), un ahorro de ≈ 0,005 R base.
- **En contra:** una ventana más corta captura menos deriva; el vínculo intradía oro–dólar no está medido en la
  fuente; el efecto nocturno del oro se ha debilitado.
- **Contaminación declarada:** el informe del WGC de 2026 (el oro subió en horas de Asia en el primer semestre de
  2026) cae dentro del holdout de XAU. Esta hipótesis sale de Krohn et al. (1999–2019), no de ese informe, pero el
  pre-registro debe decir que el informe se leyó.
- **Datos y partición:** XAU CFD M15. Exploración 2022-08-15 → 2025-06-30. Holdout 2025-07-01 → hoy.
- **Horizonte:** la noche (21:00 o 20:00 → 02:45 ET). **Costos:** 1,2 × y 2,0 × el spread de la barra de entrada.
- **n esperado:** ≈ 740 en exploración y ≈ 335 en el holdout hoy (≈ 340 noches × 0,985). **Puerta:** alcanzable.
- **Potencia:** efecto mínimo detectable ≈ 0,12 R en piloto y ≈ 0,17 R en holdout, frente a una ventaja bruta de
  H20 en XAU de ≈ +0,09 R.

---

## Lo que no entra en esta ronda y por qué

| Hipótesis | Destino |
|---|---|
| I1-H1, I1-H7, I1-H10 | Descriptivas que ya cubre el estudio de eventos de la pieza E (`ratio_15m`, `ratio_60m`, movimientos por evento). |
| I1-H2 | Es la precondición de HP-5. |
| I1-H3 | Reemplazada por HP-5 (un solo mecanismo). Ver la alternativa en HP-5. |
| I1-H4 | Es HP-3. |
| I1-H5 | Es HP-6. |
| I1-H6 | Es HP-1 (precio a mercado de las 13:45, agrupada en tres bots). |
| I1-H8 | Aplazada. La reversión de apertura (Boyarchenko et al.) era significativa solo jueves y viernes en 1998–2019 y comparte mecanismo con la deriva nocturna que desapareció en 2021. Partir H18 por dirección sumaría variantes con prior bajo. |
| I1-H9 | Aplazada. Contradice HP-6 con evidencia más débil (Grant et al., solo resumen) y n ≈ 90. |
| OE-H1 | Reformulada como HP-4. Tal como está escrita la confunde la subida de 19,4 % del EUR en la exploración. |
| OE-H2 | Es la precondición de HP-7. |
| OE-H3 | Aplazada. El condicional "noche tras día bajista" es una inferencia desde acciones (Boyarchenko et al.), sin fuente para el oro, y el informe del WGC de 2026 ya se leyó y cae en el holdout de XAU. |
| OE-H4, OE-H6, OE-H7, OE-H8 | Descriptivas con n de 21 a 58. El estudio de eventos de la pieza E da los cocientes por evento (BCE y FOMC). El fin de mes (OE-H8) puede agregarse luego como descriptiva. |
| OE-H5 | Fuera: prior contrario y n de holdout ≈ 49 días. Queda descriptiva en `bots.por_evento` de la pieza E. |
| I3-H1, I3-H2 | No son backtests: son medición forward del spread por tick del bróker (solo lectura). Son la mitad de costo de HP-2. |
| I3-H3 | Es HP-2. |
| I3-H4 | Métrica de tubería forward (deslizamiento de stops en la bitácora). No es evidencia de edge (regla 9). |
| I3-H5 | Entra como sensibilidad obligatoria de HP-5 y HP-6 (stops re-simulados a 1 minuto). |
| I3-H6 | Chequeo determinista, no estadístico. Con las partes de K1 y K2 al 2026-10-28, ningún evento cae entre las 18:15 y las 02:45 ET dentro de los tramos de XAU. Los dos únicos de esa franja (FOMC_PC del 2020-03-15 a las 18:30 y ECB del 2020-03-18 a las 18:49, ambos de emergencia) son anteriores a la exploración de XAU. Conclusión operativa: el cerebro no debería pausar xau_asia por eventos del calendario. |
| I3-H7, I3-H8 | Descriptivas que cubre la pieza E (rango por evento y spread por evento). |
| I3-H9 | Sin potencia (≈ 40 por grupo, efecto mínimo detectable ≈ 0,55 R). |

## Notas para el integrador

- **Contaminación del holdout.** WGC 2026 (XAU) y las filas de EA-MPD posteriores al 2025-06-30 (EUR) caen en el
  holdout. Ninguna hipótesis de aquí se eligió con ellos, pero el pre-registro debe decir que existen.
- **Hallazgo de código (I3, no corregido por I4):** `hermes/bots/bot.py` marca la barra como vista antes del
  chequeo de spread. Si el primer tick de las 10:00 trae un spread mayor que 3 × la mediana de la hora, la señal se
  pierde sin reintento: el bot en vivo puede saltarse justo las entradas de días con dato que el backtest sí toma.
  Cambiarlo es cambio de estrategia (regla 7). HP-2 da la evidencia del lado del precio.
- **CB_CONF.** I1 e I3 piden agregarlo al calendario (medio, NQ y ES, último martes a las 10:00). Cambia el n de
  HP-2 y HP-3, no su diseño.
- **Pre-registrar pocas.** I3 recomienda de 3 a 5. Si hay que recortar, se sostienen solas HP-1 y HP-2 (riesgo y
  costo, pareadas o de dispersión, con más potencia) más una de ventaja con puerta alcanzable (HP-6 o HP-7).
  HP-5 es la que pidió Esteban, pero no alcanza la puerta antes de 2028.
