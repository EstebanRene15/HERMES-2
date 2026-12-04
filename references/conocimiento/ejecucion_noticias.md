# Ejecución, costos y práctica institucional alrededor de noticias de alto impacto

Investigación I3 de Hermes v2.1 (fase A), 2026-10-27. Alcance: qué pasa con la liquidez, los spreads, los
stops y los huecos alrededor de los datos macro y de los bancos centrales; qué hacen los equipos
institucionales; qué anuncios son "alto impacto" según la evidencia (no según un sitio de calendario); cómo
usar la reacción del precio como proxy de la sorpresa; y el riesgo de sobreajuste al condicionar estrategias
a eventos que pasan pocas veces al año. Pregunta guía: qué cambia para `nq_orb`, `es_orb`, `eur_orb` y
`xau_asia`, y cómo lo comprobaríamos con NUESTROS datos y particiones (spec B.2).

Nada de esto es evidencia de edge. Son hechos de microestructura y de costo que sirven para filtros de
riesgo y para hipótesis que se pre-registran (regla 7) y pasan por la puerta (regla 4). Lo que midan los
bots en modo tubería es fidelidad de la tubería, no edge (regla 9).

Horas en Nueva York (ET). Bogotá = ET − 1 h mientras EE. UU. está en horario de verano (hasta el
2026-11-01) e igual a ET el resto del año. Ejemplos: 08:30 ET = 07:30 Bogotá en verano; 10:00 ET = 09:00;
14:00 ET = 13:00; 18:15 ET = 17:15; 02:30 ET = 01:30.

## Cómo leer este documento

- **Nivel de verificación** de cada fuente: `[texto]` = abrí el texto completo (PDF o página) y los números
  citados salen de ahí; `[abstract]` = solo pude abrir el resumen o la ficha bibliográfica, y no cito números
  que no estén en ese resumen; `[no verificado]` = no pude abrir ninguna fuente que lo diga.
- Sitios que rechazaron el acceso automatizado o no respondieron (se respetó el bloqueo, no se buscaron
  espejos): ams.org (403), curate.curtin.edu.au (403), oar-rao.bank-banque-canada.ca (403), eur-lex (página
  vacía), cmegroup.com (tiempo agotado tres veces). El informe sr27 de la Fed de Nueva York (Fleming y
  Remolona 1997) está escaneado como imagen y no se pudo leer; de ese trabajo cito solo el resumen.
- Cada hallazgo sigue el formato C.2: afirmación, tamaño, muestra y periodo, fuente, qué significa para
  nuestros bots y cómo lo probaríamos con nuestros datos.
- Los hallazgos que se solapan con `indices.md` (I1) y `oro_eurusd.md` (I2) se citan aquí solo por su lado de
  ejecución y costo, con referencia cruzada.

## Contexto de nuestros bots: lo que dicen nuestros archivos

Contado el 2026-10-27 sobre `output/multiactivo/fase2/ops_exploracion_*.csv` (exploración), el modelo de
costos de `hermes/multiactivo/backtest.py` y `hermes/multiactivo/datos.py`, el código de entrada de
`hermes/bots/bot.py` y las fechas de CPI y NFP de `references/eventos_cpi_nfp_2010_2026.json` (confianza
media según su propia nota; el calendario C.1 de K3 dará los conteos definitivos). Son conteos y
desviaciones, sin expectancy condicionada a eventos (eso lo calcula la pieza E en `estudio_eventos.json`).

| Bot (estrategia) | n expl. | entradas a las 10:00:00 | ops en día de CPI o NFP | salida después de 14:00 | DE del R base | spread / riesgo (cociente de medianas) |
|---|---|---|---|---|---|---|
| nq_orb (H18 NQ rr 2,0) | 883 | 394 (45 %) | 78 | 531 (60 %) | 1,03 | 1,79 / 83 pts = 0,022 R |
| es_orb (H18 ES rr 2,0) | 890 | 426 (48 %) | 81 | 441 (50 %) | 1,12 | 0,70 / 16,5 pts = 0,042 R |
| eur_orb (H18 EUR rr 2,0) | 664 | 317 (48 %) | 60 | 259 (39 %) | 1,20 | 0,00011 / 0,00151 = 0,073 R |
| H18 XAU rr 2,0 (referencia) | 708 | 316 (45 %) | 59 | 385 (54 %) | 1,05 | 0,17 / 7,355 = 0,023 R |
| xau_asia (H20 XAU) | 740 | 0 (entra 18:15) | 34 entran el día del dato (después de él) y 67 la víspera | no aplica (sale 02:30) | 1,28 | 0,21 / 5,185 = 0,040 R |

Hechos de ejecución que salen del código y pesan en todo lo que sigue:

1. **Casi la mitad de las entradas de H18 caen a las 10:00:00 exactas** (la barra 09:45 cierra fuera del
   rango y se entra en la apertura de la barra de las 10:00). Es el mismo instante en que salen el ISM
   manufacturero y de servicios, la confianza del Conference Board, JOLTS, ventas de viviendas, pedidos de
   fábrica y otros datos de las 10:00.
2. **El bot en vivo revisa cada 20 s** (`Bot.correr(intervalo_s=20)`), así que la orden de las 10:00 sale entre
   las 10:00:00 y las 10:00:20 aprox., dentro de la ventana en que el precio todavía se está ajustando
   (hallazgo EN-06).
3. **Filtro de spread del bot:** si en ese primer tick el spread es mayor que 3 × la mediana de esa hora, la
   señal queda bloqueada y no se reintenta en esa barra (`_entrar` marca la barra como vista antes del
   chequeo). En un día de dato a las 10:00 el bot vivo puede saltarse justo las operaciones que el backtest sí
   toma: divergencia vivo/backtest concentrada en días de evento. La mediana de referencia sale del campo
   `spread` de las barras M15 del CFD, que según usuarios del foro de MQL5 es el spread mínimo de la barra
   (no oficial; EN-10).
4. **Modelo de costo del backtest:** costo por operación = 1,2 × spread de la barra de entrada (base) y 2,0 ×
   (estrés). En la exploración de NQ y ES (futuros sin spread) ese spread es la mediana del CFD a esa hora
   (`con_spread`): por construcción no ve el spread de un minuto de dato. En XAU y EUR es el campo `spread`
   de la barra M15. El stop se llena al precio del stop, salvo un hueco entre barras (se usa la apertura); un
   salto dentro de la barra de 15 min se llena al stop exacto.
5. **xau_asia no se cruza con ningún dato programado de EE. UU. o de la zona euro**: entra a las 18:15 y sale
   a las 02:30, antes del primer dato de Europa y de las 08:30 de EE. UU. Su riesgo de evento es no
   programado y en horas de Asia (EN-09).

Eventos por partición (CPI / NFP, del JSON de referencia): NQ y ES exploración 44 / 43, holdout hasta hoy 44 /
45; XAU exploración 34 / 34; EUR exploración 32 / 32; XAU y EUR holdout 14 / 15.

---

## A. Liquidez y spreads antes y después del dato

### EN-01. En el mercado de bonos, los grandes movimientos son de anuncios, y el ajuste va en dos etapas

- **Afirmación:** los 25 cambios de precio más bruscos de un año de bonos del Tesoro ocurrieron en días de
  anuncio, casi todos dentro de los 15 minutos siguientes. En el anuncio el precio salta casi sin volumen y
  con el spread muy abierto (los dealers protegen su inventario); después llega una segunda etapa más larga
  con volumen alto, volatilidad persistente y spreads moderadamente abiertos.
- **Tamaño:** los 25 mayores cambios de 5 min cayeron en días de anuncio y 24 de 25 dentro de 15 min del
  dato. El mayor fue −0,59 % (14 pb de rendimiento) con el informe de empleo del 5 de agosto de 1994. Por tipo:
  10 tras empleo, 6 tras IPP, 5 tras ventas minoristas, 3 tras ingreso personal, 2 tras CPI, 2 tras PIB (en 8
  casos salieron dos informes juntos), 3 tras cambios de la tasa objetivo y 1 tras una subasta. Las cifras de
  spread de la segunda etapa están en el trabajo de 1999, que solo pude leer como resumen.
- **Muestra y periodo:** nota del Tesoro a 5 años, datos GovPX, intervalos de 5 min, 23-ago-1993 →
  19-ago-1994.
- **Fuente:** Fleming y Remolona, "What Moves the Bond Market?", FRBNY Economic Policy Review 3(4), 1997,
  https://www.newyorkfed.org/research/epr/97v03n4/9712flem.pdf `[texto]`. Etapas y spreads: Fleming y
  Remolona, "Price Formation and Liquidity in the U.S. Treasury Market: The Response to Public Information",
  Journal of Finance 54(5), 1999, https://ideas.repec.org/a/bla/jfinan/v54y1999i5p1901-1915.html
  `[abstract]`.
- **Qué significa para nuestros bots:** el patrón "salto sin volumen + spread abierto" es exactamente lo que
  enfrenta una orden a mercado en el segundo del dato. Para H18 eso es la entrada de las 10:00:00 en días
  con dato a las 10:00. Para las 08:30, la primera etapa terminó mucho antes de la barra de rango de las
  09:30, pero la segunda (volumen y volatilidad altos) puede seguir viva.
- **Cómo lo probaríamos:** con barras de 1 min de MNQ y MES (exploración 2019-05-06 → 2022-12-30) no hay spread,
  pero sí volumen y rango: medir rango y volumen del minuto t, t+1 … t+15 de cada CPI, NFP e ISM frente a la
  misma hora en días sin evento (n ≈ 44 CPI, 43 NFP; ISM según C.1). Lo descriptivo lo hace la pieza E; esta
  pieza propone además I3-H1 e I3-H2 (spread por tick).

### EN-02. En FX, los creadores de mercado de alta frecuencia retiran liquidez el minuto antes y vuelven enseguida

- **Afirmación:** en la plataforma interdealer de FX, los HFT retiran liquidez justo antes de los datos macro
  programados y la reponen apenas se publica el dato; los dealers bancarios la retiran menos. En un evento
  extremo no programado (el franco suizo en 2015) los HFT desaparecieron del libro media hora.
- **Tamaño:** en GBP/USD, el spread cotizado relativo de los HFT sube más de 30 % en el minuto anterior al
  anuncio y su profundidad en el mejor nivel baja más de 30 %; el de los dealers sube cerca de 10 %. En el
  primer minuto después del anuncio, el spread de los HFT en GBP/USD es incluso más estrecho que en periodos
  sin noticia (en AUD/USD, apenas más alto). En la ruptura del piso del franco (15-ene-2015, hacia las 09:30
  hora del Reino Unido) el franco subió cerca de 30 % frente al euro en pocos minutos; los HFT retiraron casi
  toda su liquidez y volvieron a los 30 minutos aprox.
- **Muestra y periodo:** Refinitiv Matching, GBP/USD y AUD/USD, 28-oct-2012 → 5-jun-2015, con identificación de
  HFT y dealers.
- **Fuente:** Huang, O'Neill, Ranaldo y Yu, "HFTs and Dealer Banks: Liquidity and Price Discovery in FX
  Trading", FCA Occasional Paper 63, enero 2023, https://www.fca.org.uk/publication/occasional-papers/op63.pdf
  `[texto]`.
- **Qué significa para nuestros bots:** el bróker de CFD toma precios de proveedores de liquidez como estos;
  la ventana peligrosa es corta (el minuto antes y los primeros segundos), no la hora entera. Para H18 la
  solución barata es no mandar la orden en el segundo del dato, sino uno a tres minutos después; para el
  filtro de spread del bot, reintentar en vez de bloquear.
- **Cómo lo probaríamos:** I3-H1 (spread por tick del bróker en el minuto del dato contra días sin dato) e
  I3-H3 (efecto en R de retrasar la entrada, con futuros de 1 min).

### EN-03. En EUR/USD el volumen se multiplica por seis tras NFP y PIB y tarda una a dos horas en normalizarse

- **Afirmación:** los datos de EE. UU. disparan el volumen interdealer de EUR/USD y USD/JPY incluso cuando
  salen en línea con lo esperado; el precio salta en pocos minutos y la volatilidad se queda alta entre 10 y 20
  minutos.
- **Tamaño:** el volumen de EUR/USD justo después de las 08:30 es unas seis veces mayor los días de PIB o de
  nóminas que los días sin anuncio (unas cinco veces en USD/JPY). Con nóminas, el volumen de EUR/USD sigue
  por encima de lo normal unas dos horas; en general vuelve cerca de lo normal en una hora. El movimiento de
  la media condicional "se completa en pocos minutos" y es en la práctica un salto. PIB, la tasa objetivo y
  nóminas tienen los efectos mayores y más largos sobre la volatilidad; el IPP, el menor volumen de los cinco
  datos de las 08:30 estudiados. El FOMC produce un pico menor que las 08:30 pero un volumen alto por más de una
  hora.
- **Muestra y periodo:** EBS (volumen y cotizaciones operables), EUR/USD y USD/JPY, ene-1999 → ene-2004, datos
  por minuto.
- **Fuente:** Chaboud, Chernenko, Howorka, Krishnasami Iyer, Liu y Wright, "The High-Frequency Effects of U.S.
  Macroeconomic Data Releases on Prices and Trading Activity in the Global Interdealer Foreign Exchange
  Market", Federal Reserve Board IFDP 823, noviembre 2004,
  https://www.federalreserve.gov/pubs/ifdp/2004/823/ifdp823.htm `[texto]` (el texto no trae cifras de
  spreads). Ver también OE-01 en `oro_eurusd.md`.
- **Qué significa para nuestros bots:** en `eur_orb`, los días de NFP la barra de rango de las 09:30 cae dentro
  de las dos horas de volumen alto. El rango sale más ancho, el stop más lejos y, con riesgo fijo de 25 USD, el
  tamaño más chico; el spread pesa menos en R. No es un filtro de exclusión, es un cambio de costo por R.
- **Cómo lo probaríamos:** EUR M15 del CFD (exploración 2022-10-31 → 2025-06-30): rango de la barra 09:30 y
  spread de la barra de entrada en R, días de NFP (n ≈ 32) frente al resto. Es la versión EUR de I1-H2.

## B. Calma previa y deriva previa

### EN-04. La víspera del FOMC el mercado está en calma; el día del anuncio, la volatilidad sube y más si hay sorpresa

- **Afirmación:** la volatilidad condicional del S&P 500 es anormalmente baja el día anterior a las reuniones
  programadas del FOMC (desde que la Fed anuncia el mismo día, 1994) y alta el día de la decisión; la parte
  sorpresa de la decisión casi duplica el efecto, y las sorpresas al alza pesan más que a la baja.
- **Tamaño:** la víspera, la volatilidad condicional es cerca de la mitad de su nivel típico (muestra posterior
  a 1993); el día de la decisión, cerca de 40 % por encima. Restringido a los días de sorpresa, el coeficiente
  del efecto noticia pasa de 0,42 a 0,79 mientras el de la víspera queda en −0,49.
- **Muestra y periodo:** S&P 500 diario, jun-1989 → dic-1998, sorpresas medidas con futuros de fondos
  federales.
- **Fuente:** Bomfim, "Pre-Announcement Effects, News, and Volatility: Monetary Policy and the Stock Market",
  Finance and Economics Discussion Series 2000-50, Federal Reserve Board, noviembre 2000,
  https://www.federalreserve.gov/pubs/feds/2000/200050/200050pap.pdf `[texto]`. Publicado en Journal of
  Banking & Finance 27(1), 2003 (ficha en https://ideas.repec.org/a/eee/jbfina/v27y2003i1p133-151.html, no
  abierta).
- **Qué significa para nuestros bots:** en días de FOMC, 50–60 % de las operaciones H18 de índices siguen
  abiertas a las 14:00 (tabla de contexto): toman el "storm" sin haberlo elegido. Para `xau_asia`, las noches
  de víspera (FOMC o NFP al día siguiente) deberían ser más tranquilas; eso cambia el tamaño típico del
  movimiento, no necesariamente el signo de la deriva.
- **Cómo lo probaríamos:** I1-H6 ya propone medir la dispersión del R de H18 abierto a las 14:00 en días de
  FOMC. Aquí: I3-H7 (rango nocturno de XAU la víspera de NFP y FOMC frente al resto, exploración XAU
  2022-08-15 → 2025-06-30, n ≈ 34 NFP y ≈ 23 FOMC).

### EN-05. Antes de varios datos de las 10:00 el precio empieza a moverse en la dirección correcta 30 minutos antes

- **Afirmación:** 7 de 21 anuncios que mueven el mercado muestran deriva previa sustancial en el E-mini
  S&P 500 y en el futuro del bono a 10 años; arranca unos 30 minutos antes de la hora oficial y explica en
  promedio cerca de la mitad del ajuste total. Cinco de esos siete son datos de las 10:00.
- **Tamaño:** los siete con deriva fuerte son ISM de servicios, ventas pendientes de viviendas, ISM
  manufacturero, ventas de viviendas usadas, confianza del Conference Board (todos a las 10:00), producción
  industrial (09:15) y PIB preliminar (08:30). La fracción del movimiento que ocurre antes del dato va de 15 %
  (confianza del Conference Board) a 69 % (ISM de servicios); el promedio entre los siete y los dos mercados es
  44 %. Estiman unos 20 millones de USD al año de ganancias por operar antes del dato en el E-mini desde 2008.
- **Muestra y periodo:** E-mini S&P 500 y futuro del Treasury a 10 años, datos por segundo, ene-2008 →
  mar-2014, 30 anuncios de EE. UU. (21 mueven el mercado); extensión con datos por minuto desde 2003.
- **Fuente:** Kurov, Sancetta, Strasser y Wolfe, "Price drift before U.S. macroeconomic news: private
  information about public announcements?", ECB Working Paper 1901, mayo 2016,
  https://www.ecb.europa.eu/pub/pdf/scpwps/ecbwp1901.en.pdf `[texto]`. Publicado en JFQA 54(1), 2019. Ver
  también el hallazgo 5 de `indices.md`.
- **Qué significa para nuestros bots:** en días de ISM o de confianza, la barra 09:45 que dispara la señal de
  H18 se forma justo dentro de la ventana de deriva informada (09:30 → 10:00), y la entrada se hace en el
  segundo del dato. Desde la ejecución: la señal puede estar cargada de información previa (bueno) pero la
  orden se ejecuta en el peor instante de liquidez (malo). Retrasar la entrada uno a tres minutos conserva la
  señal y evita el pico de spread.
- **Cómo lo probaríamos:** I1-H4 mide la deriva 09:30 → 09:59 contra la reacción 10:00 → 10:05; aquí I3-H3
  mide el costo de oportunidad de retrasar la entrada de H18 de 10:00 a 10:02 con futuros de 1 min.

## C. Velocidad de ajuste, huecos y stops

### EN-06. El grueso del ajuste ocurre en el primer minuto; hay sobrerreacción que se corrige en el segundo o tercer minuto

- **Afirmación:** en futuros de tasas y de divisas, el grueso del ajuste a un anuncio mayor ocurre en el
  primer minuto; la volatilidad queda sustancialmente alta unos 15 minutos y algo elevada varias horas, pero
  los ajustes posteriores son básicamente independientes del retorno del primer minuto. Con datos de 10
  segundos, el precio empieza a moverse en los primeros 10 segundos y termina el ajuste en unos 40 segundos,
  con una sobrerreacción que se corrige en el segundo o tercer minuto.
- **Tamaño:** primer minuto = la mayor parte del ajuste; volatilidad alta ≈ 15 min; ajuste en 10 → 40 s;
  corrección de la sobrerreacción en los minutos 2–3 (cifras del resumen; las tablas no las pude abrir).
- **Muestra y periodo:** futuros de tasas de interés y de divisas de EE. UU., datos tick a tick (la ficha no da
  el periodo).
- **Fuente:** Ederington y Lee, "How Markets Process Information: News Releases and Volatility", Journal of
  Finance 48(4), 1993, https://ideas.repec.org/a/bla/jfinan/v48y1993i4p1161-91.html `[abstract]`; Ederington y
  Lee, "The Short-Run Dynamics of the Price Adjustment to New Information", JFQA 30(1), 1995,
  https://ideas.repec.org/a/cup/jfinqa/v30y1995i01p117-134_00.html `[abstract]`.
- **Qué significa para nuestros bots:** una orden a mercado enviada entre las 10:00:00 y las 10:00:20 (H18 en
  vivo) cae dentro de la ventana de ajuste y de posible sobrerreacción. Esperar dos o tres minutos evita lo
  peor; esperar más no gana mucho en costo y empieza a cambiar la estrategia. "Independiente del primer
  minuto" también dice que perseguir la dirección del primer minuto no es, por sí solo, una ventaja.
- **Cómo lo probaríamos:** I3-H3 (retraso pareado 10:00 → 10:02 en MNQ/MES 1 min); la persistencia 0→15 y 15→60
  ya la mide la pieza E (`persistencia` en C.3).

### EN-07. La carrera del primer segundo es de máquinas de baja latencia y deja poca ganancia

- **Afirmación:** el SPY y el E-mini responden a la sorpresa macro en 5 milisegundos, con una intensidad de
  negociación que se multiplica por más de 100; aun así, la ganancia por ser rápido es pequeña y no ha crecido
  aunque la velocidad sí.
- **Tamaño:** respuesta en 5 ms; intensidad × más de 100; ganancias de unos 19.000 USD (SPY) y 50.000 USD (ES)
  por evento para todo el mercado de traders rápidos.
- **Muestra y periodo:** SPY y E-mini S&P 500 alrededor de anuncios macro de EE. UU. (el periodo exacto no está
  en el resumen).
- **Fuente:** Chordia, Green y Kottimukkalur, "Rent Seeking by Low-Latency Traders: Evidence from Trading on
  Macroeconomic Announcements", Review of Financial Studies 31(12), 2018,
  https://ideas.repec.org/a/oup/rfinst/v31y2018i12p4650-4687..html `[abstract]`.
- **Qué significa para nuestros bots:** "operar la noticia" en el segundo del dato con un CFD minorista,
  barras de 15 min y un ciclo de 20 s no es una estrategia posible. Lo único realista es operar después del
  ajuste (minutos u horas) o no operar ese rato. Cualquier hipótesis de "entrada en noticia" tiene que estar a
  horizonte de 15–60 min y medirse con costos de evento.
- **Cómo lo probaríamos:** no hace falta probarlo; sirve como regla de diseño: ninguna hipótesis nueva de la
  fase B debería depender de entrar en el primer minuto del dato.

### EN-08. Los stops se agrupan en niveles obvios y, cuando se disparan, aceleran el movimiento

- **Afirmación:** las órdenes stop-loss generan realimentación positiva: cuando el precio cruza niveles donde
  se agrupan, la tendencia se acelera más que al cruzar niveles arbitrarios; el efecto dura horas, no días, y
  es mayor y más largo que el de las órdenes de toma de ganancia.
- **Tamaño:** en el libro de órdenes del Royal Bank of Scotland (9.655 órdenes, más de 55.000 millones de USD,
  USD/JPY, GBP/USD y EUR/USD, 1-ago-1999 → 11-abr-2000), los stop-loss son 43 % de las órdenes por volumen y
  45 % por valor; cerca de 10 % de todas las órdenes están en niveles terminados en 00. El 14,3 % de los stops
  de compra ejecutados piden niveles terminados en 01–10 frente a 6,9 % en 90–99 (se agrupan justo pasado el
  número redondo). Tras cruzar un número redondo, el dólar-marco se mueve en promedio 0,061 % en 15 min contra
  0,054 % tras un número arbitrario (mayor en 51 de 58 intervalos de 10 días).
- **Muestra y periodo:** órdenes de RBS (fechas arriba) y cotizaciones por minuto de USD/DEM, USD/JPY y GBP/USD
  en horario de Nueva York, ene-1996 → abr-1998.
- **Fuente:** Osler, "Stop-Loss Orders and Price Cascades in Currency Markets", Federal Reserve Bank of New
  York Staff Report 150, junio 2002, https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf
  `[texto]`.
- **Qué significa para nuestros bots:** el stop de H18 está en el otro extremo del rango de las 09:30, un nivel
  que ve todo el que opera la ruptura de apertura: es un sitio de stops agrupados. En un día de dato, un salto
  que barre ese nivel se ejecuta peor que el precio del stop, y el backtest de 15 min lo llena al stop exacto
  si el salto es dentro de la barra. El riesgo de 25 USD por operación puede convertirse en más de 1 R en esos
  días.
- **Cómo lo probaríamos:** I3-H5 (re-simular con barras de 1 min el llenado de los stops de H18 de NQ y ES en
  exploración y comparar la pérdida realizada en días de evento contra días normales) e I3-H4 (deslizamiento
  real de stops en la bitácora, forward).

### EN-09. Un evento relámpago en horas de Asia: −9 % en minutos, pausa del futuro y huecos entre operaciones

- **Afirmación:** el 7-oct-2016 la libra cayó cerca de 9 % contra el dólar en las primeras horas de Asia y luego
  recuperó buena parte. Pesaron la hora del día (liquidez baja), las coberturas de opciones, la ejecución de
  stop-loss y el cierre de posiciones al cruzar niveles clave, y personal fuera del huso horario principal con
  menos experiencia y límites de riesgo más bajos.
- **Tamaño:** de 1,2600 a 1,2494 en unos 8 segundos (00:07:03 → 00:07:11 hora de Londres = 19:07 ET del 6-oct);
  a las 00:07:15 el CME activó su "velocity logic", que pausa el futuro 10 segundos, y los spreads del contado
  se abrieron mucho; pasado 1,22 se ven huecos entre operaciones; a las 00:07:34 (19 s después) llegó a 1,20 y
  agotó las órdenes de compra en reposo de varias plataformas.
- **Muestra y periodo:** un evento, analizado con datos de alta frecuencia por el Banco de Inglaterra y el
  Comité de Mercados del BIS.
- **Fuente:** BIS Markets Committee, "The sterling 'flash event' of 7 October 2016", Markets Committee Papers 9,
  enero 2017, https://www.bis.org/publications/sterling-flash-event-7-october-2016.pdf `[texto]`.
- **Qué significa para nuestros bots:** `xau_asia` opera justo en ese tipo de horario (18:15 → 02:30 ET). Su
  riesgo de evento no está en el calendario: es no programado, en liquidez delgada, y un stop puede llenarse
  muy lejos de su nivel. El tamaño fijo por R y el stop de 3 × ATR ayudan, pero no protegen de un hueco. Para
  los CFD de índices, cuando el futuro entra en pausa (velocity logic o límites), el precio del CFD puede
  congelarse o abrir el spread.
- **Cómo lo probaríamos:** con XAU M15 de exploración, contar las barras de 18:15 → 02:30 con |retorno| mayor que
  5 desviaciones típicas de su hora y medir cuántos stops de H20 cayeron en ellas (descriptivo; n esperado muy
  bajo, < 10). Forward: I3-H4 cubre también los stops de `xau_asia`.

## D. Spreads de CFD minoristas en NFP y CPI

### EN-10. El spread del CFD se abre en el dato, pero ni el bróker ni los reguladores publican cuánto; nuestras barras no lo ven

- **Afirmación:** el propio bróker reconoce que el spread se abre con anuncios económicos, decisiones de bancos
  centrales, aperturas de mercado y baja liquidez, sin dar cifras. Una medición comercial de muchos brókers en
  un NFP encontró que el spread se duplica en los segundos previos, que algunos brókers se apartan y cotizan
  unos 10 pips en el dato, y que vuelve a lo normal en segundos. Los reguladores europeo y británico limitaron
  el apalancamiento minorista, pero no encontré en sus textos cifras de spreads en noticias. El campo `spread`
  de las barras de MT5 probablemente es el mínimo de la barra (no oficial), así que nuestras barras M15
  subestiman el costo del minuto del dato.
- **Tamaño:**
  - BlackBull Markets (nuestro bróker): causas listadas, sin números `[texto]`.
  - TradeProofer (publicado en FXStreet, 4-may-2018, NFP): 13:29:28 → 13:29:54 GMT el spread se duplica;
    13:29:54 → 13:30:01 incluso el spread promedio mínimo llega a 0,6 "o más" (unidad no dicha) y algunos
    brókers cotizan unos 10 pips; 13:30:01 → 13:30:07 vuelve rápido a lo normal. Un solo evento, fuente
    comercial, sin par ni número de brókers en el texto `[texto]`.
  - ESMA (medidas definitivas de 2018, aplican desde el 1-ago-2018 a CFD): apalancamiento máximo 30:1 en pares
    mayores, 20:1 en oro e índices mayores; cierre de posiciones cuando el margen cae al 50 % del mínimo;
    protección de saldo negativo por cuenta `[texto]`.
  - FCA PS19/18 (julio 2019): hace permanentes esas medidas en el Reino Unido; estima que la protección de
    saldo negativo ahorra a los clientes minoristas unos 6 millones de libras al año `[texto]`.
  - Foro de MQL5: "no hay información oficial de MetaQuotes, pero según pruebas de usuarios el consenso es que
    es el spread mínimo de la barra" (Fernando Carreiro, 2022-12-21, citado en un hilo de 2024) `[texto]`, la
    afirmación misma no está verificada oficialmente.
- **Muestra y periodo:** ver cada fuente.
- **Fuentes:** https://blackbull.com/en/support/why-spreads-may-widen/ ;
  https://www.fxstreet.com/analysis/may-nfp-shock-resilience-201805041329 ;
  https://www.esma.europa.eu/press-news/esma-news/esma-adopts-final-product-intervention-measures-cfds-and-binary-options ;
  https://www.fca.org.uk/publication/policy/ps19-18.pdf ; https://www.mql5.com/en/forum/470329 .
- **Qué significa para nuestros bots:** (1) El estrés de 2,0 × spread de la Fase 2 está calibrado con spreads
  de barras normales o mínimos; en un minuto de dato el multiplicador real puede ser mayor. Con los cocientes
  de la tabla de contexto, cada vez que el spread de entrada se multiplica por k, la entrada cuesta (k − 1) ×
  medio spread de más: con k = 5 serían unos +0,04 R en NQ y XAU, +0,08 R en ES y +0,15 R en EUR, del mismo
  orden que toda la ventaja bruta de H18 (+0,05 a +0,10 R, `state/edge-log.md`). Esos k son ilustrativos: el k
  real del bróker no está medido. (2) El filtro de 3 × la mediana horaria del bot compara contra una mediana
  hecha con spreads mínimos de barra, así que se dispara más fácil en el dato y bloquea sin reintento. (3) La
  protección de saldo negativo y el cierre al 50 % de margen no importan con 25 USD de riesgo, pero recuerdan
  que el hueco es un riesgo que el regulador da por real.
- **Cómo lo probaríamos:** I3-H1 (spread por tick en el minuto del dato), I3-H2 (sesgo del campo `spread` de la
  barra). Los ticks del bróker se leen con MT5 en solo lectura; el holdout se puede usar para costo (spec B.2),
  y si el historial de ticks del bróker es corto, se mide forward.

## E. Qué hacen los equipos institucionales

### EN-11. Controles de pausa, retiro de liquidez el minuto antes y ventanas planas en reglas de firmas

- **Afirmación:** la práctica documentada no es "operar la noticia", sino controlar la ejecución alrededor de
  ella: los algoritmos de ejecución de FX tienen controles para acelerar, pausar o abortar cuando cambian las
  condiciones, e interruptores que detienen la ejecución por falta de liquidez o volatilidad inexplicada; los
  creadores de mercado rápidos se retiran el minuto antes del dato (EN-02); los traders informados esperan a
  los últimos 30 minutos para minimizar la exposición a otros riesgos (EN-05); y las firmas de fondeo exigen
  estar planos alrededor de los datos de nivel 1.
- **Tamaño:**
  - BIS (2020): controles "en vuelo" para acelerar, pausar o abortar; "kill switch" por mal funcionamiento,
    falta de liquidez, volatilidad inexplicada o actividad inusual. En marzo de 2020 la volatilidad de FX se
    multiplicó por más de cuatro y los spreads empeoraron, sobre todo para órdenes grandes; los proveedores
    reportaron más del doble del volumen de algoritmos de ejecución. Los eventos relámpago de FX suelen
    juntar concentración de stop-loss y personal menos experto fuera del huso principal. Encuesta a 70
    participantes.
  - MyFundedFutures (política de noticias, fechada 2026-08-31 en la página): nivel 1 para todos = reuniones del
    FOMC, minutas del FOMC, informe de empleo y CPI; "no puede haber posiciones ni órdenes (incluidas límite)
    abiertas 2 minutos antes y después" del dato, en las cuentas Rapid Sim Funded y Pro Sim Funded; permitido en
    evaluaciones y planes Builder. La regla ya está resumida en `config/propfirms.json`.
- **Muestra y periodo:** BIS: encuesta y entrevistas del grupo de estudio, 2019–2020. Reglas de la firma: vigentes
  a la fecha de la página.
- **Fuente:** BIS Markets Committee, "FX execution algorithms and market functioning", Markets Committee Papers
  13, octubre 2020, https://www.bis.org/publications/fx-execution-algorithms-and-market-functioning.pdf
  `[texto]`; MyFundedFutures, "News Trading Policy",
  https://help.myfundedfutures.com/en/articles/8230009-news-trading-policy `[texto]`.
- **Qué significa para nuestros bots:** las ventanas sin operar que usa la industria son cortas (2 min a cada
  lado en la firma; el minuto antes en los HFT) y centradas en pocos datos (FOMC, empleo, CPI). Nuestros bots
  ya cumplen casi todo por construcción: H18 no opera antes de las 09:45 ni entra después de las 11:30, y
  `xau_asia` no toca ninguna hora programada. El hueco real está en (a) la entrada de las 10:00:00 con datos de
  las 10:00 y (b) la posición abierta a las 14:00 en días de FOMC (y de minutas). Reducir tamaño no hace falta
  como regla general porque el riesgo por operación es fijo en USD y el stop se ensancha solo en días agitados;
  lo que sí hace falta es medir cuánto se sale el R realizado de −1 en los stops de esos días (I3-H4, I3-H5).
  Si algún día los bots operan en una cuenta de fondeo, la ventana de 2 min de la firma es obligatoria.
- **Cómo lo probaríamos:** no es una hipótesis de edge. Es una regla de riesgo que el cerebro ya puede aplicar
  con "pausar_hasta" (C.8) sin tocar límites; cerrar posiciones abiertas antes de un evento sí cambia la
  estrategia y necesitaría entrada en `state/rules-changed.md` (regla 7) con la evidencia de I1-H6.

## F. Qué es "alto impacto" según la evidencia

### EN-12. Pocos datos explican casi todo: nóminas, ISM, ventas minoristas, PIB adelantado, FOMC, y el CPI según el régimen

- **Afirmación:** la evidencia de varias décadas coincide en una lista corta. Nóminas (NFP) es el dato con mayor
  efecto en bonos, divisas y metales; luego vienen el ISM manufacturero, las ventas minoristas, el PIB
  adelantado y las decisiones de la Fed. El CPI salía con impacto modesto en 1997–2015; su importancia cambia
  con el régimen (la literatura habla de un "sabor del mes" en qué dato manda). El IPP, inicios de vivienda y
  bienes duraderos casi no mueven bonos.
- **Tamaño (cambio diario del rendimiento a 2 años por 1 desviación estándar de sorpresa, R² entre
  paréntesis, ene-1997 → dic-2015):** NFP 4,22 pb (0,27); ISM manufacturero 2,57 pb (0,17); ventas minoristas
  2,09 pb (0,13); ventas sin autos 1,70 (0,08); PMI de Chicago 1,65 (0,08); PIB adelantado 1,63 (0,07, 76 obs.);
  Fed de Filadelfia 1,58 (0,07); ingreso por hora 1,26 (0,02); peticiones de subsidio −1,15 (0,04, semanal);
  CPI subyacente 1,13 (0,04); CPI general 0,70 (0,01); IPP 0,25 (no significativo); inicios de vivienda 0,15 (no
  significativo); bienes duraderos 0,46 (no significativo). En el mismo trabajo, las nóminas tienen R² de más de
  20 % contra 2 % de la tasa de desempleo, que sale a la misma hora.
  - NY Fed (1998–2007, 13 indicadores, reacciones a 30 min y hasta las 16:00): solo nóminas, PIB adelantado y un
    informe manufacturero del sector privado (no nombrado en el comunicado; probablemente el ISM, no
    verificado) tienen efectos económicamente significativos y persistentes; los demás son "transitorios o
    erráticos". Los bonos reaccionan más y las acciones menos.
  - Bonos 1993–1994: de los 25 mayores movimientos de 5 min, 10 siguieron a empleo, 6 a IPP, 5 a ventas
    minoristas, 2 a CPI (EN-01), en un año en que el IPP sí movía.
  - FX 1999–2004: nóminas y PIB, el mayor volumen; IPP, el menor (EN-03). FX "6 años" (NBER 2002): las
    sorpresas producen saltos de la media condicional y las malas noticias pesan más que las buenas.
  - Metales 2002–2008: los datos de las 08:30, sobre todo nóminas y bienes duraderos, tienen el mayor impacto;
    una mejora económica inesperada baja el oro y la plata.
- **Muestra y periodo:** ver cada línea.
- **Fuentes:** Gilbert, Scotti, Strasser y Vega, "Is the Intrinsic Value of Macroeconomic News Announcements
  Related to their Asset Price Impact?", FEDS 2015-046 (rev. dic-2016),
  https://www.federalreserve.gov/econresdata/feds/2015/files/2015046r1pap.pdf `[texto]` (tabla 2); Bartolini,
  Goldberg y Sacarny, "How Economic News Moves Markets", Current Issues in Economics and Finance 14(6), FRBNY,
  2008, comunicado https://www.newyorkfed.org/newsevents/news/research/2008/rp080908 `[abstract]` (el PDF del
  artículo dio 404); Fleming y Remolona 1997 (EN-01) `[texto]`; Chaboud et al. 2004 (EN-03) `[texto]`; Andersen,
  Bollerslev, Diebold y Vega, "Micro Effects of Macro Announcements: Real-Time Price Discovery in Foreign
  Exchange", NBER WP 8959, 2002, https://www.nber.org/papers/w8959 `[abstract]`; Elder, Miao y Ramchander,
  "Impact of macroeconomic news on metal futures", Journal of Banking & Finance 36(1), 2012,
  https://mountainscholar.org/handle/10217/206884 `[abstract]`.
- **Qué significa para nuestros bots:** el "alto" por defecto de C.1 (CPI, NFP, FOMC, BCE) deja fuera al ISM
  manufacturero, que en bonos pesa más que el CPI en 1997–2015 y que cae a las 10:00, en la entrada de H18. La
  evidencia sugiere marcar como "alto" también ISM_MFG, RETAIL y GDP_ADV, y dejar ISM_SRV, CLAIMS, UMICH, JOLTS
  y PPI como "medio" hasta que nuestro estudio de eventos (C.3, `ratio_15m`) diga otra cosa. El CPI debe
  quedar "alto" por el régimen 2021–2023, pero con la medición propia por año. La confianza del Conference
  Board y las ventas de viviendas (10:00) no están en la lista de códigos de C.1 y sí aparecen en EN-05 con
  deriva previa: conviene agregarlas como "medio" (decisión del integrador y de K3).
- **Cómo lo probaríamos:** la pieza E mide `ratio_15m` y `ratio_60m` por evento con MNQ/MES 1 min y XAU/EUR M15
  de exploración; la clasificación final alto/medio debería salir de esa tabla (por ejemplo, alto si la
  mediana de |movimiento| a 15 min es al menos el doble de la de días sin evento a la misma hora), registrada
  como criterio antes de mirar los resultados por bot.

## G. La reacción del precio como proxy de la sorpresa

### EN-13. El signo de la reacción sirve como proxy, con tres cuidados: ventana, mezcla de noticias y deriva previa

- **Afirmación:** sin datos de consenso, el signo de la reacción del precio en una ventana corta alrededor del
  dato es el proxy natural de la sorpresa. Tres cuidados documentados: (1) en bancos centrales, la reacción
  mezcla noticia de política y noticia sobre la economía; casi la mitad de los anuncios del BCE mueven tasas y
  acciones en el mismo sentido, que no es lo que haría una sorpresa de política pura; (2) parte del ajuste
  ocurre antes del dato (EN-05), así que una ventana que empieza en t pierde hasta la mitad; (3) la reacción
  inmediata en promedio no se revierte en el día (NY Fed 1998–2007: tamaño del efecto parecido a 30 min y al
  cierre, más preciso el inmediato), y los ajustes posteriores al primer minuto son independientes de él
  (EN-06).
- **Tamaño:** BCE 1999–2016, 283 anuncios, ventana desde 10 min antes del comunicado hasta 20 min después del
  comunicado o del final de la rueda de prensa: 63 anuncios con tasas y acciones al alza a la vez y 73 a la
  baja a la vez (136 de 283, 48 %), clasificados como choques de información; el resto, como choques de
  política. Tasas = OIS de 1 mes a 2 años; acciones = Euro Stoxx 50.
- **Muestra y periodo:** ver arriba.
- **Fuente:** Jarociński y Karadi, "The macroeconomic impact of news about policy and news about the economy in
  ECB announcements", ECB Research Bulletin 50, 21-sep-2018,
  https://www.ecb.europa.eu/pub/economic-research/resbull/2018/html/ecb.rb180921.en.html `[texto]` (el trabajo
  completo es ECB WP 2133, 2018, y AEJ: Macroeconomics 12(2), 2020, no abiertos); Bartolini et al. 2008
  `[abstract]`; Kurov et al. 2016 `[texto]`; Ederington y Lee 1993 `[abstract]`.
- **Qué significa para nuestros bots:** para condicionar H18 a "la sorpresa del día", el proxy recomendable es
  el signo del movimiento del propio instrumento desde 30 min antes del dato hasta 15 min después (por ejemplo,
  08:00 → 08:45 para un dato de las 08:30), y para FOMC y BCE conviene registrar también si índices y tasas (o
  índices y EUR/USD, u oro) se movieron en el mismo sentido o en sentidos opuestos. Con ese proxy se puede
  preguntar si las rupturas de H18 a favor de la reacción rinden distinto que las rupturas en contra.
- **Cómo lo probaríamos:** I3-H9 (H18 a favor y en contra del signo de la reacción 08:00 → 08:45 en días de CPI y
  NFP, MNQ/MES exploración). Ojo con la potencia: ≈ 40 operaciones por grupo e instrumento.

## H. Sobreajuste al condicionar a eventos raros

### EN-14. Con 40 a 80 eventos por partición, solo se pueden ver efectos enormes; y las anomalías de eventos se apagan

- **Afirmación:** cuantas más configuraciones se prueban, más fácil es encontrar un backtest bueno por azar; la
  longitud mínima de la muestra crece con el logaritmo del número de pruebas. Condicionar a eventos reduce la
  muestra efectiva a decenas de días por partición, y las anomalías de eventos publicadas tienden a
  desaparecer (la deriva previa al FOMC).
- **Tamaño:**
  - Con solo 5 años de datos no deberían probarse más de 45 configuraciones independientes, o casi se garantiza
    un Sharpe anual dentro de muestra de 1 con Sharpe esperado fuera de muestra de 0; con 2 años, bastan 7
    configuraciones para eso. Cota práctica: MinBTL < 2 ln(N) / E[max]² años.
  - Para un factor nuevo, el umbral razonable de t es mayor que 3,0, no 2,0.
  - Deriva previa al FOMC: el S&P 500 subió en promedio 49 pb en las 24 h previas a los anuncios programados
    desde 1994 (cerca de 80 % del exceso de retorno anual de las acciones, sep-1994 → mar-2011); con la muestra
    extendida a dic-2019 la deriva "esencialmente desapareció después de 2015".
  - Nuestros números (tabla de contexto): efecto mínimo detectable (una cola 5 %, potencia 80 %, dos grupos)
    para R de H18 en días de CPI o NFP contra el resto en exploración: 0,30 R (NQ), 0,32 R (ES), 0,36 R (XAU),
    0,40 R (EUR); para entradas de las 10:00 contra el resto en NQ: 0,17 R; en el holdout de XAU y EUR (≈ 26 días
    de CPI o NFP con operación contra ≈ 250): 0,56 R; para H20 en noches post-FOMC (≈ 20 contra 720): 0,72 R. La
    ventaja bruta de H18 es +0,05 a +0,10 R.
- **Muestra y periodo:** ver cada fuente; los nuestros salen de `output/multiactivo/fase2/` (exploración).
- **Fuente:** Bailey, Borwein, López de Prado y Zhu, "Pseudo-Mathematics and Financial Charlatanism: The Effects
  of Backtest Overfitting on Out-of-Sample Performance", Notices of the AMS 61(5), 2014 (versión de los
  autores, 1-abr-2014, https://carmamaths.org/jon/backtest.pdf `[texto]`; ams.org devolvió 403); Harvey, Liu y Zhu,
  "... and the Cross-Section of Expected Returns", NBER WP 20592, 2014, https://www.nber.org/papers/w20592
  `[abstract]`; Lucca y Moench, "The Pre-FOMC Announcement Drift", FRBNY Staff Report 512 (rev. ago-2013),
  https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr512.pdf `[texto]`; Kurov, Wolfe y
  Gilbert, "The disappearing pre-FOMC announcement drift", Finance Research Letters 40, 2021,
  https://ideas.repec.org/a/eee/finlet/v40y2021ics1544612320315956.html `[abstract]`.
- **Qué significa para nuestros bots:** (1) Un filtro de "no operar en días de X" no se puede validar por el
  cambio en la expectancy de H18: los efectos de costo que importan (0,01 a 0,10 R) están muy por debajo del
  efecto mínimo detectable (0,17 a 0,72 R). Hay que validarlo midiendo el costo directamente (spread y
  deslizamiento por tick, pareado), no por R. (2) Cada filtro por evento pre-registrado es una variante más
  (regla 4): el proyecto ya va en 7.140 + lotes automáticos; conviene pre-registrar pocas (3 a 5), definidas
  desde la literatura y no desde los mapas de calor. (3) Lo que funcionó en 2019–2022 por eventos puede no
  seguir: el holdout de XAU y EUR tiene apenas 14 CPI y 15 NFP, sin potencia para confirmar nada por tipo de
  evento. (4) Los filtros que solo reducen riesgo (no entrar en el segundo del dato, pausar antes de un evento)
  se justifican por costo y riesgo, nunca como fuente de edge, y no relajan la puerta (regla 5).
- **Cómo lo probaríamos:** con pruebas pareadas de costo (I3-H1, I3-H2, I3-H3, I3-H5) que comparan la misma
  operación con dos ejecuciones distintas y por eso tienen mucha más potencia que comparar R entre grupos.

---

## Qué significa para cada bot (resumen operativo; nada se aplica sin regla 7)

**`nq_orb` y `es_orb` (H18 en USTEC.f y US500.f)**
- Ventana crítica: 10:00:00–10:02 ET (09:00–09:02 Bogotá en verano) en días con dato de las 10:00 (ISM,
  Conference Board, ventas de viviendas, JOLTS, UMich). Ahí entra casi la mitad de las operaciones. Propuesta
  de bajo costo, por probar: en esos días, mandar la orden a las 10:02 y no a las 10:00:00; y que el filtro de
  spread del bot reintente durante 2–3 minutos en vez de bloquear la señal de la barra (cambio de código del
  bot = pieza P o C, fuera de esta pieza; cambio de reglas = regla 7).
- Días de 08:30 (CPI, NFP, ventas minoristas, PIB): no hay exposición directa (el rango es la barra 09:30);
  el rango sale más ancho y el costo pesa menos en R (I1-H2). No hace falta excluirlos.
- FOMC 14:00 (13:00 Bogotá en verano) y rueda de prensa 14:30: 50–60 % de las operaciones de índices siguen
  abiertas. Con "pausar_hasta" el cerebro solo evita entradas nuevas, y H18 ya no entra después de las 11:30;
  la exposición es la posición abierta. Cerrarla antes de las 14:00 es un cambio de estrategia (I1-H6).
- Stops: el backtest los llena al precio exacto dentro de la barra; en días de evento el llenado real será
  peor (I3-H5, I3-H4).

**`eur_orb` (H18 en EURUSD)**
- Igual que índices a las 10:00 (48 % de entradas a las 10:00:00): el dólar reacciona al ISM.
- Días de NFP: volumen de EUR/USD alto hasta dos horas después de las 08:30, así que la barra de rango de las
  09:30 se forma en mercado agitado (EN-03).
- Días de BCE: decisión y rueda de prensa por la mañana de Nueva York (horas exactas del calendario K2); la
  ventana de evento que usan los investigadores del BCE termina 20 min después del final de la rueda de prensa
  (EN-13), que puede solaparse con la barra de rango de las 09:30. A medir con EUR M15.
- Es el bot donde el spread pesa más en R (0,073 R por spread completo): cualquier multiplicador de spread en
  el dato le pega más que a los demás.

**`xau_asia` (H20 en XAUUSD)**
- No toca ningún dato programado de EE. UU. ni de la zona euro: el filtro por calendario C.1 no le aplica. Si
  el cerebro pausa `xau_asia` por un evento de mañana, solo le quita operaciones sin reducir un riesgo que ese
  bot tenga.
- Su riesgo es no programado y en horas de Asia: eventos relámpago, huecos y stops lejos de su nivel (EN-09).
  Tamaño fijo por R y stop de 3 × ATR ya existen; el deslizamiento de sus stops se mide forward (I3-H4).
- Entra a las 18:15, 15 minutos después de la reapertura diaria, cuando el spread mediano de sus entradas (0,21)
  es mayor que el de las entradas de H18 en XAU a las 10:00 (0,17) (medianas de los archivos de operaciones de
  exploración). La víspera de NFP y de FOMC el mercado debería estar más tranquilo (EN-04, I3-H7).

## Hipótesis candidatas para la fase B (NO se corren en la fase A)

Se suman a las de `indices.md` (I1-H1 a I1-H10) y `oro_eurusd.md`; no repito I1-H2 (rango y costo en días de
08:30), I1-H4 (deriva previa de las 10:00) ni I1-H6 (FOMC con posición abierta). Las de costo (H1, H2, H3, H5)
son pareadas y no son hipótesis de edge: no suman variantes a la puerta, pero sí se pre-registran.

1. **I3-H1 (spread en el minuto del dato):** con ticks del bróker en solo lectura (holdout permitido solo para
   costo, y forward), la mediana del spread de US500.f, USTEC.f, XAUUSD y EURUSD en el primer minuto de CPI, NFP
   y de los datos de las 10:00 es al menos 2 veces la de la misma ventana en días sin evento, y baja a ≤ 1,2
   veces antes del minuto 3; n ≈ 6 CPI o NFP y ≈ 40 días con dato de las 10:00 cada 3 meses forward, más lo que
   haya de historia de ticks.
2. **I3-H2 (el campo spread de la barra subestima):** en al menos 80 % de los eventos altos, el campo `spread`
   de la barra M15 del bróker que contiene el dato es menor que la mediana del spread por tick de su primer
   minuto (mismos datos y n que I3-H1); si se cumple, el estrés de 2,0 × spread no cubre los días de evento.
3. **I3-H3 (retrasar la entrada de las 10:00):** en MNQ y MES de 1 min de exploración (2019-05-06 →
   2022-12-30), entrar a la apertura del minuto 10:02 en vez de 10:00 en las operaciones H18 con entrada a las
   10:00 en días con dato a las 10:00 cambia el R bruto en menos de ±0,03 R en promedio (diferencia pareada,
   misma señal y mismo stop; n ≈ 394 entradas a las 10:00 en NQ y 426 en ES, de las que el calendario C.1 dirá
   cuántas son días con dato).
4. **I3-H4 (deslizamiento de stops en evento, tubería):** en la bitácora de los 4 bots, la mediana del
   deslizamiento de los stops ejecutados a ±5 min de un evento alto es al menos 2 veces la de los stops fuera de
   evento; horizonte 6 meses forward, n esperado bajo (≈ 5–20 stops en evento; hoy la bitácora no tiene
   operaciones); métrica de tubería, no de edge (regla 9).
5. **I3-H5 (stops que el modelo de 15 min llena al precio exacto):** re-simulando con barras de 1 min de
   MNQ y MES de exploración los stops de H18 (llenado = peor entre el stop y la apertura del minuto que lo
   cruza), la proporción de stops con pérdida peor que −1,05 R es al menos el triple en días de CPI, NFP, ISM o
   FOMC que en días sin evento (n ≈ 30 stops en días de CPI o NFP por instrumento, más ISM y FOMC según C.1).
6. **I3-H6 (xau_asia y el calendario):** cruzando las 740 operaciones H20 de XAU de exploración con C.1, ninguna
   ventana 18:15 → 02:30 contiene un evento programado alto o medio de EE. UU. o la zona euro (si aparece alguno,
   se revisa); de cumplirse, el cerebro no debe pausar `xau_asia` por eventos del calendario C.1.
7. **I3-H7 (calma de víspera en el oro):** en XAU M15 de exploración, la mediana del rango 18:15 → 02:30 de las
   noches previas a NFP y a FOMC es menor que 0,9 veces la del resto de noches (n ≈ 34 NFP y ≈ 23 FOMC;
   descriptiva, define si conviene esperar movimientos menores, no un filtro de edge).
8. **I3-H8 (rango de EUR en días de BCE y NFP):** en EUR M15 de exploración (2022-10-31 → 2025-06-30), el rango de
   la barra 09:30 los días de BCE y de NFP es al menos 1,3 veces el de días sin evento alto (n ≈ 22 BCE y ≈ 32
   NFP), con el spread de entrada en R correspondientemente menor.
9. **I3-H9 (H18 a favor de la reacción):** en días de CPI y NFP, las rupturas H18 en el mismo sentido que el
   movimiento 08:00 → 08:45 del futuro (proxy de la sorpresa) tienen mayor R neto en estrés que las rupturas en
   sentido contrario, en MNQ y MES de exploración (n ≈ 40 por grupo e instrumento; efecto mínimo detectable ≈
   0,55 R, así que solo es candidata si se acepta que probablemente no tenga potencia; acumular con holdout).

## Lo que no se pudo verificar

- Cifras de spreads en la segunda etapa de Fleming y Remolona (1999): el Staff Report 27 de la Fed de Nueva
  York es una imagen escaneada sin texto; solo uso el resumen del artículo publicado.
- CME Group, "Liquidity Insights: October 2018 Employment Numbers" (profundidad y spread del E-mini alrededor
  del dato de empleo) y el "Economic Indicators White Paper": cmegroup.com no respondió (tiempo agotado tres
  veces). No uso sus cifras; las réplicas en sitios de terceros no se consultaron.
- Smales, O'Grady y Yang (2015) sobre costos de transacción del oro en anuncios: el repositorio de Curtin dio
  403.
- Jiang, Lo y Valente, Bank of Canada Staff WP 2014-56 (HFT alrededor de anuncios en Treasuries): el
  repositorio del Banco de Canadá dio 403.
- La regla de noticias de FTMO: solo encontré resúmenes de terceros con ventanas distintas (2 y 4 min); no se usa.
- Ninguna fuente oficial (BlackBull, ESMA, FCA) da cifras del spread de CFD minoristas en NFP o CPI; la única
  cifra (TradeProofer) es comercial, de un evento, y sin par ni unidad clara. El multiplicador real del bróker
  queda por medir (I3-H1).
- Que el campo `spread` de las barras de MT5 sea el mínimo de la barra: solo hay consenso de usuarios del foro,
  no documentación de MetaQuotes.
- Las horas de la decisión y la rueda de prensa del BCE y la duración de la rueda de prensa: las da el
  calendario de K2, no esta pieza.

## Fuentes

| id | Fuente | Nivel |
|---|---|---|
| fleming_remolona_1997_epr | Fleming y Remolona, What Moves the Bond Market?, FRBNY EPR, 1997 | texto |
| fleming_remolona_1999_jf | Fleming y Remolona, Price Formation and Liquidity in the U.S. Treasury Market, JF, 1999 | abstract |
| huang_oneill_ranaldo_yu_2023_fca | Huang, O'Neill, Ranaldo y Yu, HFTs and Dealer Banks, FCA OP 63, 2023 | texto |
| chaboud_et_al_2004_ifdp823 | Chaboud et al., High-Frequency Effects of U.S. Data Releases (EBS), Fed IFDP 823, 2004 | texto |
| bomfim_2000_feds | Bomfim, Pre-Announcement Effects, News, and Volatility, FEDS 2000-50 | texto |
| kurov_sancetta_strasser_wolfe_2016_ecb | Kurov et al., Price drift before U.S. macroeconomic news, ECB WP 1901, 2016 | texto |
| ederington_lee_1993_jf | Ederington y Lee, How Markets Process Information, JF, 1993 | abstract |
| ederington_lee_1995_jfqa | Ederington y Lee, Short-Run Dynamics of the Price Adjustment, JFQA, 1995 | abstract |
| chordia_green_kottimukkalur_2018_rfs | Chordia, Green y Kottimukkalur, Rent Seeking by Low-Latency Traders, RFS, 2018 | abstract |
| osler_2002_sr150 | Osler, Stop-Loss Orders and Price Cascades in Currency Markets, FRBNY SR 150, 2002 | texto |
| bis_mc_2017_sterling | BIS Markets Committee, The sterling 'flash event' of 7 October 2016, 2017 | texto |
| bis_mc_2020_fx_algos | BIS Markets Committee, FX execution algorithms and market functioning, 2020 | texto |
| gilbert_scotti_strasser_vega_2016_feds | Gilbert, Scotti, Strasser y Vega, Intrinsic Value of Macro Announcements, FEDS 2015-046r1 | texto |
| bartolini_goldberg_sacarny_2008_nyfed | Bartolini, Goldberg y Sacarny, How Economic News Moves Markets, FRBNY, 2008 | abstract (comunicado) |
| andersen_bollerslev_diebold_vega_2002_nber | Andersen, Bollerslev, Diebold y Vega, Micro Effects of Macro Announcements, NBER WP 8959 | abstract |
| elder_miao_ramchander_2012_jbf | Elder, Miao y Ramchander, Impact of macroeconomic news on metal futures, JBF, 2012 | abstract |
| jarocinski_karadi_2018_ecb_rb | Jarociński y Karadi, ECB Research Bulletin 50, 2018 | texto |
| bailey_borwein_lopezdeprado_zhu_2014 | Bailey et al., Pseudo-Mathematics and Financial Charlatanism, Notices AMS, 2014 | texto (versión de autores) |
| harvey_liu_zhu_2014_nber | Harvey, Liu y Zhu, ... and the Cross-Section of Expected Returns, NBER WP 20592 | abstract |
| lucca_moench_2013_sr512 | Lucca y Moench, The Pre-FOMC Announcement Drift, FRBNY SR 512 | texto |
| kurov_wolfe_gilbert_2021_frl | Kurov, Wolfe y Gilbert, The disappearing pre-FOMC announcement drift, FRL, 2021 | abstract |
| esma_2018_cfd_medidas | ESMA, medidas definitivas de intervención sobre CFD y opciones binarias, 2018 | texto |
| fca_2019_ps19_18 | FCA, PS19/18 Restricting contract for difference products sold to retail clients, 2019 | texto |
| blackbull_spreads_widen | BlackBull Markets, Why spreads may widen (soporte) | texto |
| tradeproofer_2018_nfp_fxstreet | TradeProofer en FXStreet, May NFP Shock Resilience, 2018 | texto (comercial) |
| mql5_foro_mqlrates_spread | Foro de MQL5, Historical Data of MqlRates (spread de barra), 2024 | texto (foro) |
| myfundedfutures_news_policy | MyFundedFutures, News Trading Policy | texto |

Las URL completas están en cada hallazgo y en las entradas que esta pieza entrega para `fuentes.json`.
