# Oro (XAU/USD) y EUR/USD alrededor de noticias y por sesiones

Investigación I2 de la fase A de Hermes v2.1 (2026-10-27). Base de conocimiento para el cerebro y para
pre-registrar hipótesis de la fase B. Nada de esto es evidencia de edge: son hallazgos de otros, con
otras muestras y otros costos. Solo cuenta lo que pase la puerta con NUESTROS datos (reglas 4 y 5).

Bots a los que aplica (config/hermes.toml [bots], references/bots.md):

- **eur_orb**: H18 en EURUSD (CFD BlackBull). Rango = barra M15 de las 09:30 ET. Entradas 09:45–11:30 ET,
  stop al otro lado del rango, objetivo 2 R, salida 15:45 ET. Exploración (state/edge-log.md, ronda 1):
  n = 664, +0,005 R base, −0,060 R estrés, p = 0,46, spread medio 0,08 R por operación
  (output/multiactivo/fase2/exploracion.csv).
- **xau_asia**: H20 en XAUUSD (CFD). Largo a la apertura de la barra 18:15 ET (domingo a jueves), salida
  02:45 ET, stop 3 × ATR(14). Exploración: n = 740, +0,035 R base, −0,002 R estrés, p = 0,23, spread
  medio 0,05 R por operación.
- Diagnóstico de la Fase 2: ventaja bruta pequeña en H18 y H20 que el spread del CFD se come.

Cómo leer cada hallazgo: afirmación, tamaño con números, muestra y periodo, fuente, qué significa para
nuestros bots y cómo lo probaríamos con nuestros datos (particiones de la spec B.2: XAU exploración
2022-08-15 → 2025-06-30, EUR 2022-10-31 → 2025-06-30, holdout 2025-07-01 → intocable). "Cálculo nuestro"
marca una cuenta hecha por I2 sobre los números de la fuente. "Solo abstract" marca que no se leyó el
texto completo.

## Reloj de referencia (hora de Nueva York y de Bogotá)

Bogotá es UTC−5 todo el año: igual a ET en invierno de EE. UU. y una hora menos en verano. Las horas
europeas caen una hora MÁS TARDE en ET durante las semanas de desfase (EE. UU. ya cambió de horario y
Europa no, en marzo; o Europa ya volvió y EE. UU. no, a finales de octubre). Krohn, Mueller y Whelan lo
señalan en su nota 11.

| Evento | Hora local | ET verano | ET invierno | Bogotá (verano / invierno) | Fuente |
|---|---|---|---|---|---|
| Fix de Tokio | 09:55 Tokio | 20:55 | 19:55 | 19:55 / 19:55 | Krohn, Mueller y Whelan |
| Apertura sesión diurna de la SGE | 09:00 Pekín | 21:00 | 20:00 | 20:00 / 20:00 | SGE (horario) |
| Subasta de referencia SGE mañana | 10:15 Pekín | 22:15 | 21:15 | 21:15 / 21:15 | SGE (reglas 2019, anexo 2) |
| Subasta de referencia SGE tarde | 15:00 Pekín (reglas 2019); 14:15 según Kitco | 03:00 (02:15) | 02:00 (01:15) | 02:00 (01:15) | conflicto, ver OE-17 |
| Cierre sesión diurna SGE | 15:30 Pekín | 03:30 | 02:30 | 02:30 / 02:30 | SGE (horario) |
| Subasta LBMA oro AM | 10:30 Londres | 05:30 | 05:30 | 04:30 / 05:30 | LBMA, IBA |
| Fix del BCE (concertación) | 14:15 Fráncfort | 08:15 | 08:15 | 07:15 / 08:15 | Krohn, Mueller y Whelan |
| Decisión del BCE (desde 21-07-2022) | 14:15 Fráncfort | 08:15 | 08:15 | 07:15 / 08:15 | BCE, nota de prensa 27-06-2022 |
| Conferencia del BCE (desde 21-07-2022) | 14:45 Fráncfort | 08:45 | 08:45 | 07:45 / 08:45 | ídem |
| Datos de EE. UU. de las 08:30 | 08:30 Nueva York | 08:30 | 08:30 | 07:30 / 08:30 | FSB 2014 |
| Datos de las 10:00 y vencimiento de opciones FX (corte NY) | 10:00 Nueva York | 10:00 | 10:00 | 09:00 / 10:00 | FSB 2014; Breedon y Ranaldo |
| Subasta LBMA oro PM | 15:00 Londres | 10:00 | 10:00 | 09:00 / 10:00 | LBMA, IBA |
| Fix WM/Reuters (WMR) | 16:00 Londres | 11:00 | 11:00 | 10:00 / 11:00 | Krohn, Mueller y Whelan; Evans |
| Decisión del FOMC | tarde de Nueva York | 14:15 en las muestras 1994–2010 | — | — | Mueller y otros; Faust y otros (la hora vigente la fija el calendario K1) |

Ventanas de nuestros bots en Bogotá: eur_orb rango 08:30–08:45 en verano (09:30–09:45 en invierno),
salida 14:45 (15:45). xau_asia entra 17:15 (18:15) y sale 01:45 (02:45).

## EUR/USD

### OE-01. Los datos de EE. UU. mueven el dólar de golpe; la volatilidad tarda una hora en asentarse

- **Afirmación.** La sorpresa de un dato macro (dato menos expectativa) produce un salto inmediato en el
  tipo de cambio y casi nada después; la volatilidad, en cambio, se ajusta despacio. Los datos que salen
  antes dentro de su grupo pesan más (el CPI pesa más que el PPI aunque salga después).
- **Tamaño.** Una desviación estándar de sorpresa en las nóminas no agrícolas (NFP) mueve el DM/$ un
  0,16 %, cuando solo el 0,7 % de los retornos de 5 minutos supera el 0,10 % y el spread del DM/$ rondaba
  el 0,06 %. En regresiones solo con observaciones de anuncio, el R² suele estar cerca de 0,3 y a veces
  llega a casi 0,6. La volatilidad completa su ajuste tras unos 12 intervalos de 5 minutos
  (una hora). Solo 7 de 40 anuncios mueven todas las monedas. "Malas noticias pesan más que buenas", pero
  esa asimetría casi no aparece en Libra/$ ni en Euro/$ para nóminas y balanza comercial.
- **Muestra.** Retornos de 5 minutos de Olsen, 3-1-1992 → 30-12-1998 (2.189 días), DM, libra, yen,
  franco suizo y una serie Euro/$ (el texto leído no explica cómo construyen el euro antes de 1999).
- **Fuente.** Andersen, Bollerslev, Diebold y Vega, "Micro Effects of Macro Announcements: Real-Time Price
  Discovery in Foreign Exchange", NBER WP 8959 (2002), publicado en American Economic Review 93(1), 2003.
  https://www.nber.org/system/files/working_papers/w8959/w8959.pdf
- **Para nuestros bots.** eur_orb arma su rango a las 09:30, una hora después de los datos de las 08:30.
  En días de NFP o CPI el precio ya saltó, pero la volatilidad sigue alta justo en la barra del rango: el
  rango será más ancho (stop más lejos) y la ruptura no tiene por qué tener más continuación, porque el
  ajuste de la media ya ocurrió.
- **Cómo lo probaríamos.** Con el calendario (datos/calendario/eventos_macro.csv) y EUR M15 de
  exploración: rango de la barra 09:30 en días de NFP o CPI frente a días sin evento alto, y R de eur_orb
  en ambos grupos. Horizonte: la operación (09:45 → 15:45 ET). n ≈ 64 días de evento en exploración y
  ≈ 30 en holdout. Ver hipótesis OE-H5.

### OE-02. Con 16 años de datos: nóminas y FOMC mueven el euro, el CPI casi no (1987–2002)

- **Afirmación.** Ventanas de 20 minutos (5 antes, 15 después). PIB, solicitudes de subsidio, nóminas,
  ventas minoristas, balanza comercial, desempleo y la decisión del FOMC son significativos al 1 % en
  DM/euro y libra; una sorpresa de relajación de la Fed deprecia el dólar. El CPI no es significativo en
  ese periodo.
- **Tamaño.** Nóminas: −0,13 pb por cada mil empleos de sorpresa en DM/euro (R² 0,21), es decir, unos
  13 pb de apreciación del dólar por 100.000 empleos de más (cálculo nuestro). Una sorpresa de 1 punto en
  el PIB adelantado aprecia el dólar unos 10 pb. Desviación estándar en la ventana del anuncio frente a la
  misma ventana en días sin dato (DM/euro, tabla 4): nóminas 2,99 veces, FOMC 1,88 veces, PIB 2,25 veces,
  CPI 1,47 veces (orden de columnas leído de la tabla extraída del PDF; verificar antes de usarlo como
  número duro).
- **Muestra.** Olsen, 5 minutos, 1987 → 2002; FOMC desde marzo de 1995 (ventana 14:10–14:30 ET).
- **Fuente.** Faust, Rogers, Wang y Wright, "The High-Frequency Response of Exchange Rates and Interest
  Rates to Macroeconomic Announcements", Federal Reserve Board, IFDP 784 (2003).
  https://www.federalreserve.gov/pubs/ifdp/2003/784/ifdp784.pdf
- **Para nuestros bots.** El FOMC cae dentro de la ventana de eur_orb (la posición sigue abierta hasta las
  15:45 ET): es un riesgo de salto, no una señal. El CPI moviendo poco el euro en 1987–2002 no dice nada del
  régimen 2022–2025, con inflación alta; nuestro estudio de eventos (pieza E) lo medirá.
- **Cómo lo probaríamos.** Ratio de |movimiento| de 15 y 60 min en la barra del evento frente a días sin
  evento (estudio_eventos.json, mov_abs_pct y ratio_15m). n ≈ 22 FOMC y ≈ 32 CPI en exploración de EUR.

### OE-03. En EUR/USD la mayor volatilidad del día es a las 08:30 ET; el fix de Londres concentra volumen, no tanto volatilidad

- **Afirmación.** En 1 minuto, el fix WMR de las 16:00 de Londres genera el mayor pico de volumen del día,
  pero la mayor volatilidad media ocurre con los datos de EE. UU. de las 08:30 ET; el vencimiento de
  opciones de las 10:00 ET también tiene más volatilidad que el fix. El volumen y el desbalance de órdenes
  del fix son mayores a fin de mes y de trimestre.
- **Tamaño.** Volumen del minuto del fix al menos 10 veces el volumen medio por minuto en la mayoría de las
  monedas; algunos días ese minuto pasa del 10 % del volumen diario de la plataforma. Recomendación:
  ampliar la ventana de cálculo de 1 a unos 5 minutos (se aplicó desde el 15-02-2015, según Krohn, Mueller
  y Whelan, nota 8).
- **Muestra.** EBS y Thomson Reuters, abril → septiembre de 2013, siete monedas (gráficos de EUR/USD).
- **Fuente.** Financial Stability Board, "Foreign Exchange Benchmarks, Final Report" (30-09-2014).
  http://www.fsb.org/uploads/r_140930.pdf
- **Para nuestros bots.** La barra de las 10:00 ET suma datos (ISM, JOLTS, Michigan) y el corte de
  opciones de Nueva York. En nuestro mapa de EUR (output/multiactivo/mapas/por_hora_eur.csv, exploración)
  la hora de las 10 ET tiene la mayor proporción de movimientos grandes del día (0,326, frente a 0,24 a las
  8 y 0,26 a las 9). Muchas rupturas de eur_orb se disparan ahí.
- **Cómo lo probaríamos.** Separar las entradas de eur_orb por la barra que dispara la ruptura (09:45,
  10:00, ...) y por día con o sin dato de las 10:00 en el calendario. Descriptivo; n ≈ 660 operaciones en
  exploración.

### OE-04. El dólar sube antes de cada fix y baja después: patrón en W alrededor del reloj

- **Afirmación.** El dólar se aprecia contra las nueve monedas G9 antes de los fixes de Tokio (09:55
  Tokio), del BCE (14:15 Fráncfort) y de Londres (16:00) y se deprecia después. Todas las monedas salvo el
  yen se aprecian contra el dólar en horas de EE. UU. y se deprecian de noche. Explicación propuesta:
  demanda de dólares que los intermediarios cubren antes del fix (riesgo de inventario).
- **Tamaño (anualizado, euro, tabla I).** 17:00 → fix de Tokio: −4,54 % (t −8,8). Fix de Tokio → 02:00 ET:
  +5,89 % (t 9,3). 02:00 → 08:15 ET (antes del fix del BCE): −8,87 % (t −7,2). Fix de Londres (11:00 ET)
  → 17:00 ET: +6,87 % (t 6,8). Día completo: +0,92 % (t 0,4). Cartera del dólar: −5,0 % / +5,3 % alrededor
  de Tokio, −4,2 % antes del BCE y +4,6 % después de Londres; t entre 4,5 y 11,7. En pb por día son unos
  2,5 pb de subida del dólar antes de cada fix y lo mismo de bajada después (texto del paper); para el
  euro tras el fix de Londres, unos 2,7 pb por día si se divide 6,87 % entre 252 días (cálculo nuestro).
  Con el spread completo de cotizaciones indicativas, las estrategias de reversión dan retornos negativos;
  con la mitad del spread, Sharpe entre 0,12 y 1,03.
- **Muestra.** Refinitiv Tick History, enero de 1999 → diciembre de 2019 (5.264 días), G9 contra el dólar;
  flujo de órdenes de Refinitiv Matching y CME 2006–2019.
- **Fuente.** Krohn, Mueller y Whelan, "Foreign Exchange Fixings and Returns Around the Clock", Bank of
  Canada Staff WP 2021-48; publicado en Journal of Finance 79(1), 541–578, 2024 (DOI 10.1111/jofi.13306,
  verificado en el repositorio de Warwick). https://www.bankofcanada.ca/wp-content/uploads/2021/10/swp2021-48.pdf
- **Para nuestros bots.** (1) eur_orb mantiene la posición de 11:00 a 15:45 ET, justo la ventana en que el
  euro tiende a subir: sesgo a favor de las rupturas al alza. El riesgo inicial de eur_orb en la
  exploración tiene mediana 14 pb (p25 9,8, p75 19,2; ops_exploracion_H18_EUR_rr2p0.csv): 2,7 pb serían
  como mucho unos 0,19 R (techo, porque la operación no cubre siempre toda la franja 11:00–17:00 y muchas
  cierran antes por stop u objetivo), frente a un spread medio de 0,08 R por operación. (2) xau_asia cruza el fix de Tokio: si el oro se comporta en parte como el anti-dólar, la noche
  se partiría en una primera mitad floja y una segunda fuerte. Es una inferencia nuestra, no del paper.
- **Cómo lo probaríamos.** OE-H1 (largos frente a cortos en eur_orb) y OE-H2 (partir la noche de XAU en
  el fix de Tokio). n ≈ 660 operaciones de EUR y ≈ 740 noches de XAU en exploración.

### OE-05. Cada moneda tiende a depreciarse en sus propias horas de mercado

- **Afirmación.** El EUR/USD cae en horas europeas y sube en horas de EE. UU.; el patrón aparece también en
  el flujo de órdenes (los participantes compran divisa extranjera en sus horas). En EUR/USD, una
  estrategia simple (corto en la mañana europea, largo en la tarde de EE. UU.) fue rentable con costos de
  EBS. Ya lo habían visto Cornett y otros (1995, futuros del IMM 1977–1991) y Ranaldo (2009, 1993–2005),
  según lo resume este paper.
- **Tamaño.** EUR/USD, retorno anualizado: sesión europea −8,4 % (participación de días positivos 0,44),
  sesión de EE. UU. +10,0 % (0,53), ambas significativas al 1 %. Neto de costos: +6 % y +7 % anual, Sharpe
  1,3 y 0,9. La diferencia entre sesiones es estable año a año salvo en 2004. El dólar se apreció contra
  el euro en 15 de los últimos 20 feriados del 4 de julio.
- **Muestra.** EBS, enero de 1997 → junio de 2007, datos horarios; sesiones en hora de Nueva York (Europa
  02:00–10:00, EE. UU. 08:00–16:00, aproximadamente).
- **Fuente.** Breedon y Ranaldo, "Intraday patterns in FX returns and order flow", Swiss National Bank
  Working Paper 2011-04 (versión de noviembre de 2010). La publicación en Journal of Money, Credit and
  Banking (2013) solo se vio en buscadores.
  https://www.snb.ch/public/asset/en/www-snb-ch/publications/research/working-papers/2011/working_paper_2011_04/publications0_en/working_paper_2011_04.n.pdf
- **Para nuestros bots.** Mismo sentido que OE-04 y otra muestra (1997–2007): la tarde de EE. UU. favorece
  al euro. Si el efecto sobrevive en 2022–2025, eur_orb debería ganar más en largos que en cortos.
- **Cómo lo probaríamos.** OE-H1. Además, descriptivo: retorno medio de EUR por sesión en exploración
  (ya está la base en output/multiactivo/mapas/por_sesion_eur.csv, que hoy mide movimientos grandes y no
  retorno con signo).

### OE-06. Alrededor del fix WMR hay volatilidad extraordinaria y reversión, sobre todo a fin de mes

- **Afirmación.** Contra lo que predice un modelo de trading competitivo, los precios muestran
  volatilidad extraordinaria y correlación serial negativa alrededor del fix de las 16:00 de Londres. En
  días normales del mes la reversión es mínima; a fin de mes los cambios antes del fix son mayores y
  revierten en los primeros minutos.
- **Tamaño.** Días dentro del mes: reversiones de alrededor de 1 pb en el primer minuto tras el fix y luego
  nada. Coeficientes de reversión (cambio post-fix sobre cambio pre-fix) entre −0,07 y −0,61, significativos
  en casi todos los pares salvo EUR/USD, CHF/USD y CAD/GBP. Cambios atípicos (sobre el p95 de los minutos
  lejos del fix) en el minuto previo a las 16:00: más de 3 veces la tasa normal en días dentro del mes en
  los cuatro pares principales; a fin de mes, entre 4 y 12 veces (más de 10 veces en JPY/USD y USD/GBP).
  Ventana del fix: 1 minuto hasta el 15-02-2015, luego 5 minutos (dato de Krohn, Mueller y Whelan).
- **Muestra.** 21 pares, 2004 → 2013, datos de EBS para 2007, 2010 y 2013.
- **Fuente.** Evans, "Forex Trading and the WMR Fix", Journal of Banking and Finance 87 (2018), versión
  MPRA 81583 (25-09-2017), Georgetown University. https://mpra.ub.uni-muenchen.de/81583/1/MPRA_paper_81583.pdf
- **Para nuestros bots.** Para EUR/USD la reversión del fix no es significativa: no hay una regla de
  "fade del fix" que valga la pena con nuestro spread. Lo útil es el fin de mes: más volatilidad en la barra
  de las 11:00 ET (12:00 en semanas de desfase) mientras eur_orb está abierto.
- **Cómo lo probaríamos.** OE-H8: |retorno| de la barra M15 que contiene las 16:00 de Londres el último día
  hábil del mes frente al resto. n ≈ 32 fines de mes en exploración. Horizonte 15 min.

### OE-07. Estacionalidad intradía del EUR/USD: tres picos, spread mínimo en el solape Londres–Nueva York

- **Afirmación.** En EBS, el EUR/USD tiene tres picos de actividad (apertura de Tokio, mañana de Londres y
  solape Londres–Nueva York) y tres valles (almuerzo de Tokio, almuerzo de Londres y 21–22 GMT). La
  volatilidad se mueve con la actividad; el spread es mínimo en el solape y máximo en las horas 21–22 GMT.
  Nueva York no muestra forma de U.
- **Tamaño.** Cualitativo en el texto (los niveles están en gráficos). Horas 18–22 GMT con el spread
  "inequívocamente" más alto.
- **Muestra.** EBS, cotizaciones firmes y transacciones de USD/JPY y EUR/USD, 1-1-1999 → 31-12-2001.
- **Fuente.** Ito y Hashimoto, "Intra-Day Seasonality in Activities of the Foreign Exchange Markets:
  Evidence from the Electronic Broking System", NBER WP 12413 (2006); Journal of the Japanese and
  International Economies 20(4), 2006. https://www.nber.org/papers/w12413.pdf
- **Para nuestros bots.** Las 21–22 GMT son las 17–18 ET en verano: el cambio de día y la pausa del broker.
  En nuestro CFD el spread de EUR sube de 0,00011 a 0,00023 en la hora de las 17 ET (por_hora_eur.csv) y
  el de XAU es 0,21 a las 18 ET frente a 0,17 de 8 a 10 ET (por_hora_xau.csv). xau_asia entra a las 18:15,
  la hora más cara de su ventana.
- **Cómo lo probaríamos.** Costo, no hipótesis de edge: medir el spread real de la barra de entrada de
  xau_asia con el que registra el bot en vivo (fidelidad de tubería, regla 9).

### OE-08. Decisiones del BCE: la conferencia mueve el EUR/USD más que la decisión; la base EA-MPD es pública y gratis

- **Afirmación.** El BCE comunica en dos pasos: una nota con la decisión y luego la conferencia de prensa.
  La información de la nota mueve sobre todo la parte corta de la curva; la de la conferencia tiene otros
  factores (orientación futura, compras de activos). La base EA-MPD (Euro Area Monetary Policy event-study
  Database) publica los cambios intradía de tasas OIS, bonos, STOXX50, bancos y de EUR/USD, EUR/GBP y
  EUR/JPY en tres ventanas: nota, conferencia y evento completo.
- **Ventanas (hora de Fráncfort).** Hasta junio de 2022: nota de 13:25–13:35 a 14:00–14:10; conferencia de
  14:15–14:25 a 15:40–15:50. Desde julio de 2022: nota de 13:55–14:05 a 14:30–14:40; conferencia de
  14:30–14:40 a 15:55–16:05 (hoja Notes del archivo). EUR/USD en puntos porcentuales.
- **Horario del BCE.** Desde el 21-07-2022 la decisión se publica a las 14:15 CET (antes 13:45) y la
  conferencia empieza a las 14:45 CET (antes 14:30): 08:15 y 08:45 ET.
- **Disponibilidad.** Descargable gratis: https://www.ecb.europa.eu/pub/pdf/annex/Dataset_EA-MPD.xlsx
  (HTTP 200, xlsx de 377 KB descargado el 2026-10-27; "Last update: 4 November 2025"; 315 fechas de
  política del 07-01-1999 al 30-10-2025).
- **Tamaño (cálculo nuestro sobre EA-MPD, |ΔEUR/USD| en %).** Reuniones dentro de nuestra exploración de
  EUR (2022-10-31 → 2025-06-30, n = 21): nota mediana 0,10 (p80 0,24); conferencia mediana 0,22 (p80 0,34);
  evento completo mediana 0,27 (p80 0,63, máximo 1,15). 1999–2014: nota 0,07, conferencia 0,225, evento
  0,215 (n = 228 y 185). La conferencia mueve el euro unas 2 a 3 veces más que la decisión.
- **Fuente.** Altavilla, Brugnolini, Gürkaynak, Motto y Ragusa, "Measuring euro area monetary policy",
  ECB Working Paper 2281 (2019), publicado en Journal of Monetary Economics 108 (2019).
  https://www.ecb.europa.eu/pub/pdf/scpwps/ecb.wp2281~3303fd281b.en.pdf ; nota de prensa del BCE del
  27-06-2022: https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr220627~73acedf868.en.html
- **Para nuestros bots.** En días de BCE la conferencia (08:45 ET, preguntas hasta cerca de las 09:45) se
  superpone con la barra del rango de eur_orb (09:30–09:45). En semanas de desfase de horario la decisión
  cae a las 09:15 ET y la conferencia a las 09:45 ET, encima de la primera entrada posible. Rango más ancho
  y ruptura contaminada por las preguntas a la presidenta.
- **Cómo lo probaríamos.** OE-H6 (rango de la barra 09:30 en días BCE). n = 21 en exploración: solo
  descriptivo, sirve para decidir si el cerebro pausa eur_orb esos días ("pausar_hasta", C.8), no para
  afirmar edge. Con EA-MPD además podemos usar el signo del movimiento de EUR/USD en la ventana del evento
  como proxy de la sorpresa (sin datos de consenso).

### OE-09. En la conferencia del BCE pesan las frases sobre la evolución futura de precios

- **Afirmación.** Las sorpresas en la tasa mueven el EUR/USD justo después de la nota; en la declaración
  introductoria, lo que más pesa son las frases con mirada hacia adelante sobre precios, porque explican la
  decisión y guían la senda esperada.
- **Tamaño.** No disponible (solo abstract).
- **Muestra.** Datos de alta frecuencia de EUR/USD alrededor de reuniones del BCE (periodo no visible en el
  abstract), modelo AR-FIGARCH para nivel y volatilidad.
- **Fuente.** Conrad y Lamla, "The High-Frequency Response of the EUR-US Dollar Exchange Rate to ECB
  Monetary Policy Announcements", KOF Working Paper 07-174, ETH Zúrich (2007); versión en Journal of Money,
  Credit and Banking 42(7), 2010 (solo abstract). https://ideas.repec.org/p/kof/wpskof/07-174.html
- **Para nuestros bots.** Refuerza OE-08: el riesgo para eur_orb está en la conferencia, no en la nota.
- **Cómo lo probaríamos.** Incluido en OE-H6.

### OE-10. Una sorpresa de relajación de la Fed sube el euro; una del BCE en la crisis también lo subió

- **Afirmación.** Con política no convencional, una sorpresa expansiva de la Fed, del Banco de Inglaterra
  o del Banco de Japón deprecia su moneda; la del BCE (medida con el diferencial Italia–Alemania) apreció
  el euro, porque redujo la huida a los bunds y la duda sobre la unión monetaria.
- **Tamaño.** Una sorpresa de la Fed que baja el bono a 10 años 25 pb sube el euro un 0,86 % contra el
  dólar (error estándar 0,09) en la ventana estrecha (15 min antes a 15 min después). Libra +0,66 %, yen
  +1,21 %. Número leído de la tabla 6 extraída del PDF, con columnas mal alineadas en la extracción:
  verificar en el original antes de usarlo.
- **Muestra.** Fed noviembre de 2008 → junio de 2013; BCE desde agosto de 2007; datos intradía de futuros.
- **Fuente.** Rogers, Scotti y Wright, "Evaluating Asset-Market Effects of Unconventional Monetary
  Policy: A Cross-Country Comparison", Federal Reserve Board, IFDP 1101 (2014); Economic Policy 29(80).
  https://www.federalreserve.gov/pubs/ifdp/2014/1101/ifdp1101.pdf
- **Para nuestros bots.** El FOMC es el evento de mayor riesgo dentro de la ventana de eur_orb; el signo
  del movimiento del euro en la hora siguiente es un proxy usable de la sorpresa de la Fed.
- **Cómo lo probaríamos.** OE-H7 (volatilidad de EUR tras el FOMC y efecto de cerrar antes). n ≈ 22 días
  en exploración.

### OE-11. Los días de FOMC el dólar pierde contra el resto, y el movimiento ocupa todo el día

- **Afirmación.** Una estrategia corta en dólares gana mucho más los días con FOMC programado. A diferencia
  de las acciones (deriva previa al anuncio), en divisas el retorno se reparte entre antes y después del
  anuncio. La volatilidad realizada es normal antes y después, pero se dispara alrededor del anuncio.
- **Tamaño.** Cartera de monedas de tasa alta: 16,83 pb el día de FOMC frente a 1,67 pb los demás días;
  cartera de tasa baja: 5,71 frente a −0,55 pb. Dólar australiano: 21,76 frente a 0,98 pb (t 2,7). Las
  diferencias son significativas en todas las monedas G10 salvo yen, franco suizo y corona noruega (o sea,
  también en el euro) cuando se mide de 16:00 a 16:00 ET; no lo son medidas de 14:15 a 14:15.
- **Muestra.** Olsen, 5 minutos, 1-1-1994 → 31-12-2010: 136 días de FOMC y 4.107 sin FOMC.
- **Fuente.** Mueller, Tahbaz-Salehi y Vedolin, "Exchange Rates and Monetary Policy Uncertainty",
  Systemic Risk Centre (LSE) Discussion Paper 54 (2016); Journal of Finance 72(3), 2017.
  https://www.fmg.ac.uk/sites/default/files/publications/dp-54.pdf
- **Para nuestros bots.** En días de FOMC, sesgo a favor del euro durante la ventana de eur_orb (mismo
  sentido que OE-04 y OE-05) y salto de volatilidad en la tarde.
- **Cómo lo probaríamos.** Dentro de OE-H1 y OE-H7 (largos frente a cortos en días FOMC). n ≈ 22: solo
  descriptivo.

## Oro

### OE-12. El oro reacciona en minutos a los datos de las 08:30, sobre todo a las nóminas

- **Afirmación.** Los futuros de oro reaccionan rápido y fuerte a las sorpresas de EE. UU.; el bloque de
  las 08:30 (nóminas y pedidos de bienes duraderos) pesa más. Datos que muestran una economía mejor de lo
  esperado bajan el oro. La volatilidad sube con las noticias y el efecto se disipa en unos 10 minutos.
- **Tamaño.** Nóminas: coeficiente −0,305 en el retorno de 5 minutos por una desviación estándar de
  sorpresa (t −6,5, R² ajustado 0,35; leído de la tabla 5 de la versión de trabajo; la unidad, porcentaje,
  se infiere del ejemplo del texto: bienes duraderos ≈ 0,06 % por desviación estándar). CPI: 0,018, no
  significativo. Volatilidad realizada de 5 minutos alrededor de las 08:30: de 0,107 % a 0,199 % (t > 13);
  una desviación estándar de sorpresa en nóminas sube la volatilidad 0,14 puntos, el 116 % de la media del
  intervalo 08:30–08:35 en días sin dato (0,12 %). Sin asimetría en la respuesta del retorno a nóminas.
- **Muestra.** COMEX, intradía, enero de 2002 → diciembre de 2008 (horario de corros 08:20–13:30); 1.584
  anuncios; 609 días con dato de las 08:30 para el oro.
- **Fuente.** Elder, Miao y Ramchander, "Impact of macroeconomic news on metal futures", Journal of
  Banking & Finance 36(1), 51–65 (2012); versión de trabajo del 7-6-2011, Colorado State University.
  https://mountainscholar.org/bitstreams/21623442-a01d-45a6-879d-d645e781e52a/download
- **Para nuestros bots.** xau_asia entra a las 18:15 ET, nueve horas y media después del dato: la
  reacción ya está en el precio. Si la noche siguiente a un dato grande se comporta distinto, no es por
  ajuste lento del dato sino por otra cosa (flujo asiático, reversión). El CPI sin efecto en 2002–2008 no
  vale para 2022–2025.
- **Cómo lo probaríamos.** OE-H4 (persistencia del signo de la reacción al dato hacia la noche asiática).
  n ≈ 58 noches tras CPI o FOMC en exploración de XAU.

### OE-13. Empleo, PIB, CPI e ingreso personal son los anuncios que más mueven la volatilidad del oro

- **Afirmación.** La volatilidad intradía del oro en COMEX tiene un patrón diario fuerte; de 23 anuncios
  de EE. UU., empleo, PIB, CPI e ingreso personal tienen el mayor efecto.
- **Tamaño.** No disponible (solo abstract).
- **Muestra.** Futuros de oro de COMEX, intradía (periodo no visible en el abstract).
- **Fuente.** Cai, Cheung y Wong, "What moves the gold market?", Journal of Futures Markets 21(3),
  257–278 (2001). Solo abstract: https://ideas.repec.org/a/wly/jfutmk/v21y2001i3p257-278.html
- **Para nuestros bots.** Coherente con nuestro mapa de XAU: las horas de 8, 9 y 10 ET concentran los
  movimientos grandes (0,25, 0,33 y 0,31 de las barras; por_hora_xau.csv), fuera de la ventana de
  xau_asia.
- **Cómo lo probaríamos.** Ya lo cubre el estudio de eventos de la pieza E para XAU.

### OE-14. El oro reacciona más a una Fed más blanda de lo esperado que a una más dura

- **Afirmación.** Con datos de alta frecuencia, el retorno y la volatilidad del oro 5 minutos después del
  FOMC son más sensibles a sorpresas de relajación que de endurecimiento; el ajuste sigue más allá de los
  5 minutos.
- **Tamaño.** No disponible (solo abstract; el texto completo está en un repositorio que devolvió 403 y no
  se intentó por otra vía).
- **Muestra.** No visible en el abstract.
- **Fuente.** Awartani, Hussain y Virk, "How do the gold intra-day returns and volatility react to
  monetary policy shocks?", International Review of Financial Analysis 95, 103486 (2024).
  https://pure.kfupm.edu.sa/en/publications/how-do-the-gold-intra-day-returns-and-volatility-react-to-monetar/
- **Para nuestros bots.** La noche de un FOMC (miércoles) xau_asia entra a las 18:15 ET con el ajuste ya
  muy avanzado; la asimetría sugiere mirar por separado las noches tras una reacción alcista del oro
  (proxy de "Fed más blanda").
- **Cómo lo probaríamos.** Dentro de OE-H4, separando por el signo de la reacción del oro a la decisión.
  n ≈ 23 FOMC en exploración de XAU: solo descriptivo.

### OE-15. Fundamentales del oro: tasas reales, expectativas de inflación y pesimismo

- **Afirmación.** El precio real del oro baja cuando suben las tasas reales de largo plazo y sube con las
  expectativas de inflación y con el pesimismo de los hogares. La relación con tasas reales no aparece
  antes de 2001.
- **Tamaño.** Niveles anuales: +1 punto de tasa real baja el oro real un 13,1 %; +1 punto de inflación
  esperada a 10 años lo sube un 37 %; una desviación estándar de pesimismo (8,1 puntos) lo sube un 9,7 %;
  R² 0,87. Innovaciones trimestrales: −3,4 % por punto de tasa real; R² 0,12. Diario (2003–2021): retorno
  logarítmico del oro sobre cambio del rendimiento TIPS −0,011 y sobre la inflación implícita +0,027, ambos
  al 1 %, R² 0,012.
- **Muestra.** Trimestral 1971 T1 → 2021 T1; anual 1971–2019; diario 7-1-2003 → 12-2-2021 (LBMA y Fed).
- **Fuente.** Barsky, Epstein, Lafont-Mueller y Yoo, "What Drives Gold Prices?", Chicago Fed Letter 464,
  Federal Reserve Bank of Chicago (2021). https://www.chicagofed.org/publications/chicago-fed-letter/2021/464
- **Para nuestros bots.** Es contexto para el análisis fundamental del cerebro (por qué se mueve el oro en
  semanas), no una regla de entrada: con R² diario de 0,012 no sirve para el horizonte de una noche.
- **Cómo lo probaríamos.** No es comprobable con nuestros datos actuales (no tenemos TIPS). Se usaría
  como texto del digest, no como hipótesis.

### OE-16. Subastas LBMA del oro: 10:30 y 15:00 de Londres; el viejo fix filtraba información

- **Afirmación.** El LBMA Gold Price se fija dos veces al día en subastas electrónicas de ICE Benchmark
  Administration (IBA), a las 10:30 y a las 15:00 hora de Londres, en dólares por onza; plata a las 12:00;
  platino a las 09:45 y 14:00. IBA administra el precio del oro desde marzo de 2015. Con el fix anterior,
  los futuros GC y el ETF GLD reaccionaban apenas empezaba la sesión de fijación, antes de publicarse el
  resultado.
- **Tamaño (fix viejo, 2007–2012).** Tras el inicio del fix de la tarde: volumen más de 50 % y volatilidad
  más de 40 % por encima de su referencia previa. Ventaja de unos 10 pb en los 4 minutos siguientes para quien sabía cómo iba la fijación, más 4 pb
  posibles en los 2 minutos finales; las operaciones de los primeros minutos predicen la dirección del fix
  entre 80 % y 95 % en los fixes con mayor movimiento. Variación media de 4 USD por onza en los 15 minutos
  siguientes al inicio. Duración mediana de la fijación 8 minutos (media 11,3).
- **Muestra.** Futuros GC y GLD, 1-1-2007 → 31-12-2012; submuestra 18-8-2011 → 31-12-2012.
- **Fuentes.** LBMA, "LBMA Precious Metal Prices – Summary": https://www.lbma.org.uk/lbma-prices-summary ;
  IBA, "LBMA Precious Metals Prices – Benchmark statement" (actualizado 01-07-2026):
  https://ice.com/publicdocs/Precious_Metals_Benchmark_statement.pdf ; Caminschi y Heaney, "Fixing a Leaky
  Fixing: Short-term market reactions to the London PM gold price fixing", Journal of Futures Markets
  34(11), 2014 (versión aceptada, University of Western Australia):
  https://api.research-repository.uwa.edu.au/ws/files/4725264/A0205_use_this.pdf
- **Para nuestros bots.** La subasta de la tarde cae a las 10:00 ET, la misma hora que los datos de las
  10:00: explica parte del pico de nuestro mapa de XAU. No toca a xau_asia (18:15 → 02:45). La subasta de la
  mañana (05:30 ET) queda fuera de la ventana de xau_asia, después de su salida. Los números del viejo fix
  no aplican a la subasta electrónica actual.
- **Cómo lo probaríamos.** Solo si en algún momento se opera oro en la mañana de Nueva York: estudio de
  la barra de las 10:00 ET en el estudio de eventos (pieza E).

### OE-17. Asia en el oro: horario de Shanghái y quién descubre el precio

- **Afirmación.** La Shanghai Gold Exchange (SGE) opera de 09:00 a 15:30 hora de Pekín y tiene sesión
  nocturna de 20:00 a 02:30. Sus subastas de referencia del oro (Shanghai Gold) son a las 10:15 y, según
  las reglas oficiales enmendadas en noviembre de 2019, a las 15:00; Kitco publica 10:15 y 14:15. El
  descubrimiento de precio entre Londres (spot) y Nueva York (futuros) lo lideran en promedio los futuros de
  Nueva York, con mucha variación dentro del día y entre años. En 2011 el volumen de oro era 86,75 % del
  Reino Unido, 9,89 % de EE. UU. y 1,38 % de China. En los futuros de oro chinos, desde que existe la sesión
  nocturna, la primera media hora de la noche predice el resto (momentum intradía).
- **Tamaño.** Horarios exactos (arriba). Volúmenes de 2011 (Lucey y otros, tabla 1). Para Hauptfleisch y
  otros y Ma y otros, sin números (solo abstract).
- **Muestra.** Lucey y otros: 25 años, ventanas de 4 meses. Hauptfleisch y otros: intradía, 17 años.
  Ma y otros: futuros de oro y plata chinos (periodo no visible).
- **Fuentes.** SGE, horario de negociación: https://en.sge.com.cn/eng_trading_ProductsIntroduce ; SGE,
  "Detailed Rules ... on Benchmark Price Trading" (enmendadas en noviembre de 2019, anexo 2):
  https://en.sge.com.cn/upload/file/202001/17/RnByn7qMIWiZca3s.pdf ; Kitco:
  https://www.kitco.com/price/fixes/shanghai-benchmark ; Hauptfleisch, Putniņš y Lucey, "Who Sets the
  Price of Gold? London or New York", Journal of Futures Markets 36(6), 564–586 (2016), solo abstract:
  https://econpapers.repec.org/article/wlyjfutmk/v_3a36_3ay_3a2016_3ai_3a6_3ap_3a564-586.htm ; Lucey,
  Larkin y O'Connor, "London or New York: where and when does the gold price originate?", Applied
  Economics Letters 20(8), 2013 (versión aceptada):
  https://knowledge.lancashire.ac.uk/id/eprint/6563/1/oconnor_6563_London%20or%20New%20York%20%282%29.pdf ;
  Ma, Bouri, Xu y Zhou, "The 'night effect' of intraday trading: Evidence from Chinese gold and silver
  futures markets", Global Finance Journal 64 (2025), solo abstract:
  https://ideas.repec.org/a/eee/glofin/v64y2025ics1044028325000110.html
- **Para nuestros bots.** La ventana de xau_asia (18:15 → 02:45 ET) contiene el fix de Tokio, la apertura
  diurna de la SGE (20:00–21:00 ET) y la subasta de la mañana de Shanghái (21:15–22:15 ET); la subasta de la
  tarde cae cerca o después de la salida según el horario de verano y según cuál de las dos horas sea la
  vigente. Que Nueva York lidere el precio en promedio sugiere que la noche asiática es sobre todo flujo de
  demanda física, no información nueva.
- **Cómo lo probaríamos.** Variante de OE-H2 con el corte en la apertura de la SGE en lugar del fix de
  Tokio (son 1 hora de diferencia: elegir UNA antes de correr para no inflar variantes). Antes, resolver el
  conflicto de la hora de la subasta de la tarde con una fuente oficial de la SGE más reciente.

### OE-18. La "deriva de Asia": el oro tiende a subir de noche y a bajar en el día de Occidente

- **Afirmación.** En COMEX, los retornos de noche (cierre a apertura) del futuro de oro más cercano son
  significativamente positivos y los del día significativamente negativos; lo mismo en el ETF GLD, el fix
  de Londres, mineras y fondos de oro. Los autores lo leen como precio "demasiado alto" a la apertura de
  cada mercado. La asimetría se debilitó mucho con los años, pero sigue. Una tesis de maestría encuentra
  forma de sombrero: el oro sube en horas del Este y baja el resto del día. El Consejo Mundial del Oro
  (WGC) describe lo mismo en el primer semestre de 2026: los rebotes en horas de Asia y los retrocesos en
  horas de EE. UU.
- **Tamaño.** Blose y Gondhalekar: sin números en el abstract; 1985–2012. Blose, Gondhalekar y Kort: el
  abstract dice que los resultados son económicamente importantes aun con costos de transacción (sin
  números). Donati y Jung: Sharpe hasta 1,61 antes de costos; con costos rinden menos que el mercado,
  aunque siguen algo rentables (abstract). WGC 2026: el texto no da cifras por sesión (están en un gráfico); las cifras que circulan en
  prensa (Asia +13 %, EE. UU. −15 % en lo que iba de 2026) NO se verificaron.
- **Muestra.** Blose y Gondhalekar: COMEX 1985–2012. Blose, Gondhalekar y Kort: periodo no visible.
  Donati y Jung: no visible. WGC: primer semestre de 2026 hasta el 26 de junio, datos de 20 minutos;
  sesiones en hora de Nueva York equivalentes a Asia 22:00–07:00 UTC (18:00–03:00 ET en verano), Europa
  07:00–12:00 UTC y EE. UU. 12:00–21:00 UTC.
- **Fuentes.** Blose y Gondhalekar, "Overnight gold returns", Applied Economics Letters 21(18), 1269–1272
  (2014), solo abstract: https://ideas.repec.org/a/taf/apeclt/v21y2014i18p1269-1272.html ; Blose,
  Gondhalekar y Kort, "Overnight versus day returns in gold and gold related assets", Journal of Economics
  and Finance 42(3), 526–549 (2018), solo abstract:
  https://ideas.repec.org/a/spr/jecfin/v42y2018i3d10.1007_s12197-017-9403-0.html ; Donati y Jung, "Gold
  Price Dynamics Around the Clock", tesis de maestría, Copenhagen Business School (2019), solo abstract:
  https://research.cbs.dk/en/studentProjects/gold-price-dynamics-around-the-clock/ ; World Gold Council,
  "Gold Mid-Year Outlook 2026": https://www.gold.org/goldhub/research/gold-mid-year-outlook-2026 y su nota
  de prensa (1-7-2026): https://www.gold.org/download/file/20940/Mid_Year_Outlook_2026_Press_Release.pdf
- **Para nuestros bots.** Es el mecanismo que respalda H20: nuestra exploración midió +0,035 R base y
  −0,002 R estrés (n = 740, p = 0,23), una deriva pequeña que el spread se come, coherente con un efecto
  que se debilitó con los años. Ojo: el patrón de dólar de OE-04 y OE-05 (dólar débil en horas de EE. UU.)
  empujaría el oro al alza en el día de Nueva York, al revés de lo que se observa: la deriva del oro no es
  solo un efecto dólar (inferencia nuestra).
  **Advertencia de contaminación:** el informe del WGC describe 2026, que está dentro de nuestro holdout de
  XAU (2025-07-01 →). No debe usarse para elegir ni ajustar hipótesis de xau_asia; si una hipótesis se
  inspira en él, el holdout de XAU deja de ser una prueba limpia de esa hipótesis.
- **Cómo lo probaríamos.** OE-H3: condicionar la deriva de Asia al signo del oro en la sesión de EE. UU.
  previa (la versión con nuestros datos del "día negativo, noche positiva"). n ≈ 370 noches por grupo en
  exploración.

### OE-19. Estacionalidad intradía de la volatilidad: lo que dicen otros y lo que ya midió Hermes

- **Afirmación.** La volatilidad del DM/$ se explica en buena parte por el patrón de actividad del día, los
  anuncios y la persistencia tipo ARCH (Andersen y Bollerslev 1998, solo abstract). En EUR/USD, máxima a
  las 08:30 ET (OE-03), con tres picos de actividad (OE-07). En oro, picos en la apertura de COMEX y en los
  datos de las 08:30, 09:15 y 10:00 (OE-12).
- **Tamaño (dato de Hermes, exploración, output/multiactivo/mapas/).** Proporción de barras M15 con
  movimiento grande por hora ET. XAU: 8 h 0,248; 9 h 0,325; 10 h 0,306; sesión de Asia 0,052 frente a NY
  0,151 (por_sesion_xau.csv). Movimiento medio sobre spread en XAU: 13,6 a 15,5 de 8 a 10 ET, 4,5 a 8,4 en
  las horas de 18 a 02. EUR: 10 h 0,326; 9 h 0,264; 8 h 0,240; Asia 0,029 (por_sesion_eur.csv).
- **Fuente.** Andersen y Bollerslev, "Deutsche Mark-Dollar Volatility: Intraday Activity Patterns,
  Macroeconomic Announcements, and Longer Run Dependencies", Journal of Finance 53(1), 219–265 (1998),
  solo abstract: https://www.kellogg.northwestern.edu/academics-research/research/detail/1998/deutsche-mark-dollar-volatility-intraday-activity-patterns-macroeconomic-announcements/
  ; más OE-03, OE-07 y OE-12.
- **Para nuestros bots.** xau_asia vive en las horas donde el movimiento es más chico frente al spread:
  ahí está su problema de costo, no en la dirección. eur_orb vive en las horas donde el EUR más se mueve.
- **Cómo lo probaríamos.** Ya medido (mapas). Para xau_asia, cualquier variante que acorte la noche o
  cambie la hora de entrada debe recalcular el costo con el spread de esas horas, no con el promedio.

## Hipótesis candidatas para la fase B (NO se corren en la fase A)

Todas con datos que ya tenemos (CFD M15 de XAU y EUR del broker, calendario de K1 a K3, operaciones
archivadas de la exploración en output/multiactivo/fase2/) y con el signo del precio como proxy de la
sorpresa. Cada una es una variante nueva que suma al conteo del proyecto (regla 4). n de holdout aproximado
para 2025-07-01 → 2026-10-27.

- **OE-H1 (eur_orb, dirección).** En la exploración de EUR (2022-10-31 → 2025-06-30), las operaciones
  largas de H18 rr 2 tienen R neto medio mayor que las cortas en al menos 0,05 R. Mecanismo: el euro se
  aprecia en horas de EE. UU. y después del fix de Londres (OE-04, OE-05, OE-11). Horizonte: la operación
  (09:45 → 15:45 ET). n ≈ 660 (≈ 330 por lado), holdout ≈ 330. Costos: base y estrés de la Fase 2. Se
  refuta si la diferencia es ≤ 0 o p ≥ 0,05.
- **OE-H2 (xau_asia, fix de Tokio).** En las mismas noches, el retorno de XAU desde el fix de Tokio (20:55
  ET con horario de verano de EE. UU., 19:55 sin él) hasta las 02:45 ET es mayor que el de 18:15 ET hasta
  el fix. Mecanismo: el dólar sube antes del fix de Tokio y baja después (OE-04). Horizonte: cada tramo de
  la noche. n ≈ 740 noches en exploración (2022-08-15 → 2025-06-30), holdout ≈ 330. Prueba pareada; se
  refuta si la diferencia media es ≤ 0 o p ≥ 0,05.
- **OE-H3 (xau_asia, reversión de EE. UU.).** El R de H20 (18:15 → 02:45 ET) es mayor en noches en que el
  oro cayó en la sesión de EE. UU. previa (08:15 → 16:45 ET) que en noches en que subió. Mecanismo: "día
  negativo, noche positiva" (OE-18). n ≈ 370 por grupo en exploración, ≈ 165 en holdout. Costos de H20.
  Se refuta si la diferencia es ≤ 0 o p ≥ 0,05.
- **OE-H4 (xau_asia, noches tras evento alto).** En noches que siguen a un día con CPI o FOMC, el signo de
  la reacción del oro en los 60 minutos posteriores al dato no predice el signo de la noche asiática:
  P(mismo signo) entre 0,40 y 0,60. Mecanismo: el oro incorpora el dato en minutos (OE-12, OE-14). n ≈ 58
  noches en exploración (CPI ≈ 35, FOMC ≈ 23), ≈ 25 en holdout. Potencia baja: solo descriptiva; se
  refuta si P sale de ese intervalo con p < 0,05.
- **OE-H5 (eur_orb, datos de las 08:30).** En días de NFP o CPI, el rango de la barra 09:30 de EUR es al
  menos 1,2 veces la mediana de días sin evento alto, y la expectancy de H18 rr 2 esos días no es mayor
  que en días normales. Mecanismo: el precio salta y no deriva; la volatilidad dura una hora (OE-01,
  OE-02). n ≈ 64 días de evento en exploración, ≈ 30 en holdout. Horizonte: la operación.
- **OE-H6 (eur_orb, BCE).** En días de reunión del BCE, el rango de la barra 09:30 de EUR es al menos 1,5
  veces el normal. Mecanismo: la conferencia (08:45 ET, 09:45 en semanas de desfase) mueve el EUR/USD 2 a 3
  veces más que la decisión (OE-08). n = 21 en exploración (contado en EA-MPD), ≈ 10 en holdout: solo
  descriptiva, para decidir una pausa del cerebro, no para afirmar edge.
- **OE-H7 (eur_orb, FOMC).** En días de FOMC, el |movimiento| de EUR desde la hora de la decisión hasta
  las 15:45 ET es al menos 2 veces el de la misma franja en días normales, y cerrar eur_orb 15 minutos
  antes de la decisión no cambia el R medio en más de 0,05 R. Mecanismo: OE-02, OE-10, OE-11. n ≈ 22 días
  en exploración, ≈ 10 en holdout: solo descriptiva.
- **OE-H8 (EUR, fin de mes y fix WMR).** El último día hábil de cada mes, el |retorno| de EUR en la barra
  M15 que contiene las 16:00 de Londres (11:00 ET; 12:00 ET en semanas de desfase) es al menos 1,5 veces el
  de los demás días. Mecanismo: OE-03, OE-06. n ≈ 32 fines de mes en exploración, ≈ 16 en holdout.
  Horizonte 15 min. Si se confirma, el cerebro lo trata como riesgo de eur_orb, no como señal.

## Lo que no se pudo verificar

- Las cifras por sesión del WGC para 2026 (Asia +13 %, EE. UU. −15 %): solo están en prensa, no en el texto
  del WGC que se abrió. Además caen en el holdout de XAU.
- La hora de la subasta de la tarde de Shanghái: reglas oficiales de 2019 dicen 15:00; Kitco dice 14:15.
- Los tamaños de Cai y otros (2001), Awartani y otros (2024), Conrad y Lamla (2007/2010), Hauptfleisch y
  otros (2016), Blose y otros (2014, 2018), Ma y otros (2025) y Donati y Jung (2019): solo abstract.
- Rosa (2011, Journal of Banking & Finance) sobre el FOMC y el tipo de cambio: sin texto libre; no se cita.
- El repositorio de la Manchester Metropolitan University (Awartani y otros) y un artículo de Business
  Standard devolvieron 403: se respetó el bloqueo y no se buscó por vías alternativas.
- Varias cifras salen de tablas extraídas de PDF con columnas desalineadas (Faust y otros tabla 4, Rogers
  y otros tabla 6, Elder y otros tabla 5): se indica en cada caso.
