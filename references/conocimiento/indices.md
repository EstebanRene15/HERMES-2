# Nasdaq 100 y S&P 500 alrededor de noticias macro y dentro del día

Investigación I1 de Hermes v2.1 (fase A), 2026-10-27. Alcance: futuros y CFD de Nasdaq 100 (NQ, USTEC.f)
y S&P 500 (ES, US500.f) alrededor de datos macro de EE. UU., del FOMC y en la sesión de Nueva York.
Pregunta guía: qué dice la literatura que pueda servir a `nq_orb` y `es_orb`, con qué tamaño, en qué
periodo, y cómo lo comprobaríamos con NUESTROS datos y particiones (spec B.2). Nada de esto es evidencia
de edge: son hipótesis por probar con pre-registro (regla 7) y puerta (regla 4).

Todas las horas son de Nueva York (ET). Bogotá = ET − 1 h mientras EE. UU. está en horario de verano
(marzo → noviembre) e igual a ET el resto del año.

## Cómo leer este documento

- **Nivel de verificación** de cada fuente: `[texto]` = abrí el texto completo (PDF o página) y los
  números citados salen de ahí; `[abstract]` = solo pude abrir el resumen o la ficha bibliográfica, y no
  cito números que no estén en ese resumen; `[no verificado]` = no pude abrir ninguna fuente que lo diga.
- SSRN devolvió 403 al acceso automatizado y el sitio de CME Group no respondió (tiempo agotado); se
  respetó el bloqueo y se buscaron versiones en sitios institucionales o de los autores.
- Cada hallazgo sigue el formato C.2: afirmación, tamaño, muestra y periodo, fuente, qué significa para
  nuestros bots y cómo lo probaríamos.

## Contexto de nuestros bots (de `output/multiactivo/fase2/`)

`nq_orb` y `es_orb` = H18 con rr 2,0: rango = barra de 15 min de las 09:30; entre 09:45 y 11:30 la primera
barra que cierra fuera del rango entra a favor en la apertura de la barra siguiente; stop al otro lado del
rango; objetivo 2 R; salida al cierre de la barra 15:30 (15:45). Operan el CFD de BlackBull con spread real.

| Bot | n (exploración) | exp. base (R) | exp. estrés (R) | p | spread medio (R) | exp. por año 2019 / 2020 / 2021 / 2022 |
|---|---|---|---|---|---|---|
| nq_orb | 883 | +0,030 | +0,007 | 0,19 | 0,030 | −0,062 / −0,026 / +0,075 / +0,100 |
| es_orb | 890 | −0,010 | −0,053 | 0,60 | 0,054 | (ver `resultados.json`) |

Fuente: `output/multiactivo/fase2/resultados.json` (exploración MNQ/MES 2019-05-06 → 2022-12-30).

Dos datos de calendario que pesan para todo lo que sigue (contados en
`output/multiactivo/fase2/ops_exploracion_H18_{NQ,ES}_rr2p0.csv`, sin condicionar por eventos):

- **El 45 % de las entradas de NQ (394 de 883) y el 48 % de las de ES (426 de 890) ocurren a las
  10:00:00 exactas**, es decir, en el mismo instante en que salen el ISM, la confianza del consumidor del
  Conference Board, JOLTS o la Universidad de Michigan.
- **El 63 % de las operaciones de NQ (558) y el 53 % de las de ES (470) siguen abiertas a las 14:00**, la
  hora del comunicado del FOMC.
- Desviación estándar del R en estrés: 1,04 (NQ) y 1,13 (ES). Con eso, el efecto mínimo detectable (una
  cola 5 %, potencia 80 %) es ≈ 0,39 R con n ≈ 44 días de un solo tipo de evento y ≈ 0,23 R con
  n ≈ 150 días de evento contra el resto. Las pruebas por tipo de evento casi no tienen potencia.

---

## Hallazgo 1. Las noticias macro se incorporan al futuro en minutos, y su signo en acciones depende del ciclo

- **Afirmación:** los datos macro de EE. UU. producen saltos en la media condicional de los futuros; casi
  todo el efecto sistemático está en el intervalo de 5 minutos que sigue al dato. En acciones, la misma
  noticia real "buena" baja el S&P 500 en expansión y lo sube en contracción; las sorpresas de inflación
  pesan negativamente en expansión.
- **Tamaño:** solo el coeficiente contemporáneo (primer intervalo de 5 min) es significativo; los retornos
  extremos de 5 min están a unas diez desviaciones estándar o más de la media. Con la muestra completa la
  respuesta del S&P 500 casi no es significativa; aparece al separar expansión (jul-1998 → feb-2001) y
  contracción (mar-2001 → dic-2002).
- **Muestra y periodo:** futuros del S&P 500 (con Globex desde las 08:20) y otros 8 contratos, retornos de
  5 min; S&P 500 desde 1994, estimación conjunta jul-1998 → dic-2002 (15.764 retornos de 5 min).
  Expectativas: encuesta MMS.
- **Fuente:** Andersen, Bollerslev, Diebold y Vega, "Real-time price discovery in global stock, bond and
  foreign exchange markets", Federal Reserve Board IFDP 871 (2006); publicado en Journal of International
  Economics 73(2), 251–277 (2007). https://www.federalreserve.gov/pubs/ifdp/2006/871/ifdp871.pdf `[texto]`
- **Qué significa para nq_orb y es_orb:** un dato de las 08:30 ya está en el precio del futuro mucho antes
  de las 09:30; la barra de rango de H18 no "ve" la sorpresa sino el reposicionamiento posterior. Como el
  signo de la reacción depende del régimen, no tiene sentido una regla fija del tipo "dato fuerte = largo".
  El proxy de sorpresa que sí podemos usar (sin consenso de analistas) es el signo de la reacción del precio.
- **Cómo lo probaríamos:** con MNQ/MES 1 min de exploración, |retorno| de t a t+5, t+15 y t+60 min en días
  de evento frente a la misma hora sin evento (lo calcula la pieza E en `estudio_eventos.json`, campos
  `ratio_15m`, `ratio_60m`, `persistencia`). n ≈ 44 CPI y ≈ 43 NFP en exploración.

## Hallazgo 2. Qué anuncios mueven más: nóminas, IPC subyacente e ISM; el IPP y otros casi nada

- **Afirmación:** el impacto en precio difiere mucho entre anuncios. Las nóminas no agrícolas (NFP) y el
  ISM tienen impacto grande y significativo; inicios de vivienda, bienes duraderos y el IPP (PPI) no. El
  impacto se explica en parte por el "valor intrínseco" del dato (cuánto ayuda a predecir PIB, inflación y
  tasa de fondos federales), sobre todo por su oportunidad (salir temprano en el mes) y su relación con
  los fundamentales.
- **Tamaño:** las sorpresas de NFP explican más del 20 % de la variación (R²) frente al 2 % de la tasa de
  desempleo, que sale a la misma hora; el IPC subyacente tiene más impacto que el general. El valor
  intrínseco explica entre el 6 % y el 18 % de la variación del impacto entre anuncios. NFP es el de mayor
  impacto en Treasuries sin ser el de mayor valor intrínseco (los autores sugieren posible sobrerreacción).
- **Muestra y periodo:** 36 variables macro de EE. UU., enero 1997 → diciembre 2015, cambios diarios de
  rendimientos de Treasuries (6 meses a 5 años). **Ojo: es mercado de bonos, no de índices.**
- **Fuente:** Gilbert, Scotti, Strasser y Vega, "Is the Intrinsic Value of Macroeconomic News
  Announcements Related to their Asset Price Impact?", Federal Reserve Board FEDS 2015-046 (rev. dic-2016);
  Journal of Monetary Economics 92, 78–95 (2017).
  https://www.federalreserve.gov/econresdata/feds/2015/files/2015046r1pap.pdf `[texto]`
- **Qué significa para nq_orb y es_orb:** respalda marcar como impacto alto NFP y CPI (con atención al
  subyacente) y tratar el PPI como medio. El ISM, por salir temprano en el mes, merece al menos impacto
  medio para índices, y cae dentro de la ventana de H18 (10:00).
- **Cómo lo probaríamos:** ranking por evento del `ratio_15m` de NQ y ES en exploración (pieza E). Si el
  ranking de nuestros datos no pone NFP y CPI arriba, el criterio de "alto" del calendario se revisa con
  evidencia (regla 7). n ≈ 44 por evento mensual.

## Hallazgo 3. Saltos del futuro del S&P 500: NFP y CPI a las 08:30, ISM y confianza a las 10:00, y la apertura

- **Afirmación:** la mayoría de los saltos de precio del futuro del S&P 500 en las ventanas de los datos se
  explican por esos datos. La noticia se absorbe en menos de un minuto, pero la volatilidad queda elevada
  unos 15 minutos. También hay muchos saltos en los 5 minutos que siguen a la apertura de las 09:30.
- **Tamaño:** el 78 % de los saltos entre 08:30 y 08:35 siguen a un dato de las 08:30; de 90 informes de
  empleo, 69 (77 %) tuvieron salto; en CPI la proporción es 57 %. Cerca del 60 % de los saltos de 10:00 a
  10:05 coinciden con un dato de las 10:00; la confianza del consumidor es la que más (18 % de sus
  publicaciones con salto). Una sorpresa positiva de una desviación estándar en el ISM mueve el futuro
  +0,34 % en los 5 minutos siguientes. En días con noticia y salto, la volatilidad de 08:30 a 08:35 es
  0,296 % frente a 0,041 % del intervalo de referencia; solo los tres intervalos de 5 min tras las 08:30 son
  significativos (≈ 15 min). Saltos medios: 0,46 % en el pit y 0,20 % en Globex.
- **Muestra y periodo:** futuro estándar del S&P 500, pit enero 2001 → diciembre 2010 y Globex julio 2003 →
  diciembre 2010, retornos de 5 min.
- **Fuente:** Miao, Ramchander y Zumwalt, "S&P 500 Index-Futures Price Jumps and Macroeconomic News",
  Journal of Futures Markets 34(10), 980–1001 (2014); manuscrito aceptado en el repositorio de Colorado
  State University. https://mountainscholar.org/bitstreams/d3310179-d7e5-4bbd-9827-adafb974b9c9/download
  `[texto]` (la referencia de volumen y páginas sale de la búsqueda, no la abrí en la revista).
- **Qué significa para nq_orb y es_orb:** en días de NFP o CPI el exceso de volatilidad de las 08:30 ya se
  apagó a las 09:30, pero la apertura misma trae saltos propios. Y el ISM o la confianza del consumidor a
  las 10:00 pueden disparar un salto justo cuando H18 entra (45–48 % de las entradas son a las 10:00:00).
- **Cómo lo probaríamos:** con MNQ/MES 1 min de exploración, |retorno| 10:00→10:05 y 10:00→10:15 en días de
  ISM_MFG, ISM_SRV y confianza del Conference Board frente a días sin dato (n ≈ 44 por tipo). En el holdout
  solo se mira el spread del CFD en la barra de las 10:00 de esos días (es costo, permitido por B.2).

## Hallazgo 4. Dentro del horario de Nueva York, los anuncios más importantes son FOMC, ISM y confianza del consumidor

- **Afirmación:** apoyados en la evidencia previa que citan (Andersen et al. 2003, Lee 2012 y otros), los
  autores toman como los anuncios de mayor impacto medio en precio dentro del horario regular al FOMC, el ISM
  manufacturero, el ISM de servicios y la confianza del consumidor (Conference Board). Alrededor
  del FOMC hay subidas grandes de volumen sin saltos de precio igual de grandes; la elasticidad
  volumen-volatilidad es menor que uno (desacuerdo entre inversionistas) y baja más con la incertidumbre.
- **Tamaño:** cualitativo (elasticidades; no hay un tamaño de movimiento citable para nuestros fines).
- **Muestra y periodo:** SPY a 1 minuto, 10-abr-2001 → 30-sep-2014; 109 FOMC, 160 ISM manufacturero, 158 ISM
  servicios, 160 confianza del consumidor; 2.130 momentos de anuncio intradía.
- **Fuente:** Bollerslev, Li y Xue, "Volume, Volatility, and Public News Announcements", Review of Economic
  Studies 85(4), 2005–2041 (2018), Duke University.
  https://public.econ.duke.edu/~boller/Published_Papers/restud_18.pdf `[texto]`
- **Qué significa para nq_orb y es_orb:** el calendario debería incluir la confianza del consumidor del
  Conference Board (no está en la lista de códigos de C.1) además de ISM_MFG e ISM_SRV, porque caen a las
  10:00, en plena ventana de entrada de H18.
- **Cómo lo probaríamos:** propuesta para K1/K3: código `CB_CONF` (último martes del mes, 10:00, fuente
  conference-board.org), impacto medio, instrumentos NQ;ES. Medición igual que el hallazgo 3.

## Hallazgo 5. Antes de algunos datos de las 10:00 el futuro se mueve en la dirección "correcta" unos 30 minutos antes

- **Afirmación:** en 7 de 21 anuncios que mueven mercado hay deriva previa significativa en el E-mini S&P
  500 y en el futuro del bono a 10 años, en la dirección de la sorpresa, empezando unos 30 minutos antes de
  la hora oficial. Los siete son ISM de servicios, ventas pendientes de vivienda, ISM manufacturero, ventas
  de vivienda usada, confianza del consumidor (Conference Board), producción industrial y PIB preliminar.
  CPI y NFP no están entre ellos. Los autores lo atribuyen a filtraciones y a pronósticos propietarios, y
  encuentran menos deriva en los datos publicados con procedimientos estrictos de seguridad.
- **Tamaño:** la deriva previa es en promedio cerca de la mitad del ajuste total (44 % de media en los 7
  anuncios y los dos mercados; en el E-mini va de 15 % en confianza del consumidor a 69 % en ISM de
  servicios). Para comparar: una sorpresa de una desviación estándar en el PIB adelantado mueve el E-mini
  +0,171 % entre t−5 s y t+5 min (R² 0,22), y una desviación estándar de los retornos de 5 min es 0,12 %.
  Beneficio estimado de operar antes del dato en el E-mini ≈ 20 millones de USD por año desde 2008.
- **Muestra y periodo:** E-mini S&P 500 y futuro del T-note a 10 años, segundo a segundo, enero 2008 →
  marzo 2014; 30 anuncios; extensión a 2003 con datos de minuto.
- **Fuente:** Kurov, Sancetta, Strasser y Wolfe, "Price drift before U.S. macroeconomic news: private
  information about public announcements?", ECB Working Paper 1901 (2016); publicado en Journal of
  Financial and Quantitative Analysis 54(1), 449–479 (2019).
  https://ecb.europa.eu/pub/pdf/scpwps/ecbwp1901.lv.pdf `[texto]` (datos de la versión publicada tomados de
  la búsqueda, no de la revista).
- **Qué significa para nq_orb y es_orb:** la barra de señal de las 09:45 (09:45–10:00) contiene justamente la
  ventana de deriva previa de los datos de las 10:00. Si la deriva sigue viva en 2019–2022, una ruptura en
  esa barra en día de ISM o confianza anticiparía la dirección del dato, y la entrada a las 10:00 cae en el
  instante de la publicación (con el spread del CFD ensanchado). El efecto puede haber cambiado: la muestra
  termina en 2014.
- **Cómo lo probaríamos:** en MNQ/MES de exploración, en días de ISM_MFG, ISM_SRV y CB_CONF, ¿el signo de
  09:30→09:59 coincide con el signo de 10:00→10:05 más del 50 % de las veces? (binomial de una cola; n ≈ 130).
  Proxy de sorpresa = signo de la reacción 10:00→10:05, sin consenso de analistas.

## Hallazgo 6. Deriva previa al FOMC: grande hasta 2011, solo con rueda de prensa hasta 2018, y desaparecida después de 2015 según un estudio posterior

- **Afirmación:** desde 1994 el S&P 500 subió en promedio en las 24 horas previas a los anuncios programados
  del FOMC mucho más que en cualquier otra ventana; la subida se concentra en la mañana del día del FOMC y
  después del anuncio el índice queda plano en promedio. Otros datos macro (NFP, CPI y otros siete) no
  generan deriva previa en acciones. La volatilidad realizada y el volumen del E-mini son más bajos en la
  ventana previa y saltan en el anuncio.
- **Tamaño:** +49 pb de 14:00 a 14:00 (t > 4,5) frente a menos de 0,5 pb en las demás ventanas; ≈ 3,89 %
  anual dentro de la ventana frente a 0,88 % el resto de días, es decir ≈ 80 % del exceso de retorno
  realizado desde 1994; comprar a las 14:00 del día previo y vender 15 minutos antes del anuncio daba
  Sharpe anualizado 1,14. El E-mini muestra casi el mismo patrón.
- **Evolución:** de abril 2011 a junio 2018, solo en reuniones con rueda de prensa: ≈ 40 pb desde la apertura
  del día previo hasta el mediodía del día del FOMC y ≈ 30 pb más hasta el final de la rueda de prensa; sin
  rueda de prensa no hubo exceso significativo (Lucca y Moench, Liberty Street Economics, 2018). Con la
  muestra extendida a diciembre 2019, la deriva "prácticamente desapareció después de 2015", con y sin
  rueda de prensa (Kurov, Wolfe y Gilbert, 2021; solo pude leer el resumen).
- **Muestra y periodo:** 131 reuniones programadas, septiembre 1994 → marzo 2011 (índice SPX y E-mini).
- **Fuentes:** Lucca y Moench, "The Pre-FOMC Announcement Drift", NY Fed Staff Report 512 (2011, rev. 2013);
  Journal of Finance 70(1), 329–371 (2015).
  https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr512.pdf `[texto]` ·
  Lucca y Moench, "The Pre-FOMC Announcement Drift: More Recent Evidence", Liberty Street Economics, NY Fed,
  26-nov-2018. https://libertystreeteconomics.newyorkfed.org/2018/11/the-pre-fomc-announcement-drift-more-recent-evidence.html
  `[texto]` · Kurov, Wolfe y Gilbert, "The disappearing pre-FOMC announcement drift", Finance Research
  Letters 40 (2021). https://ideas.repec.org/a/eee/finlet/v40y2021ics1544612320315956.html `[abstract]`
- **Qué significa para nq_orb y es_orb:** si la deriva siguiera viva, los largos de H18 en la mañana del FOMC
  saldrían favorecidos; la evidencia más reciente que pude ver dice que se fue después de 2015. Lo que sí es
  seguro es el salto de volatilidad a las 14:00 con el 53–63 % de nuestras operaciones aún abiertas. Con
  ≈ 28 reuniones programadas en exploración (≈ 30 en el holdout) no hay muestra para un bot de FOMC: la
  puerta pide n ≥ 200.
- **Cómo lo probaríamos:** descriptivo en exploración: retorno de MES/MNQ de 14:00 del día previo a 13:55 del
  día de FOMC (n ≈ 28); y, para el riesgo, la dispersión del R de las operaciones H18 abiertas a las 14:00 en
  días de FOMC frente a días sin FOMC (n ≈ 15–18 por instrumento: potencia muy baja, acumular con el holdout).

## Hallazgo 7. Ciclo del FOMC: la prima de las acciones se ganó en las semanas pares contadas desde la última reunión

- **Afirmación:** entre 1994 y 2013 todo el exceso de retorno de las acciones se ganó en las semanas 0, 2, 4
  y 6 del ciclo del FOMC (contando desde el día previo a la reunión). Los autores lo ligan a noticias de la
  Fed (reuniones internas de la Junta y comunicación informal), no a otros datos macro.
- **Tamaño:** exceso medio por semana 0,57 % (semana 0, días −1 a 3), 0,30 % (semana 2), 0,42 % (semana 4) y
  0,61 % (semana 6), frente a ≈ 0, −0,17 %, −0,17 % y −0,12 % en las semanas −1, 1, 3 y 5. En datos diarios,
  +13,6 pb por día en la semana 0 y +10 pb en las semanas 2, 4 y 6 frente a las impares (ambos al 1 %).
  Quedarse fuera en semanas impares subía el Sharpe de ≈ 0,4 a 0,8.
- **Muestra y periodo:** 160 reuniones programadas, 1994 → 2013, mercado de EE. UU. (datos de Ken French) y
  otros mercados.
- **Fuente:** Cieslak, Morse y Vissing-Jorgensen, "Stock Returns over the FOMC Cycle", borrador del
  2-oct-2015 (NYU Stern); publicado en Journal of Finance 74(5), 2201–2248 (2019).
  http://www.stern.nyu.edu/sites/default/files/assets/documents/cycle_paper_cieslak_morse_vissingjorgensen.pdf
  `[texto]` (los números son del borrador de 2015; la versión publicada la vi solo en ficha:
  https://ideas.repec.org/a/bla/jfinan/v74y2019i5p2201-2248.html). No encontré evidencia publicada que
  pudiera abrir sobre su comportamiento después de 2013.
- **Qué significa para nq_orb y es_orb:** es un efecto de días o semanas sobre la dirección del mercado; H18
  es simétrico (largos y cortos) e intradía. Relevancia baja.
- **Cómo lo probaríamos:** no lo propongo como hipótesis: sumaría variantes (multiplicidad) con poca
  probabilidad previa. A lo sumo, descriptivo: retorno diario de MES/MNQ en semanas pares e impares 2019–2022.

## Hallazgo 8. Los días de anuncios macro pagan más a las acciones (a horizonte diario)

- **Afirmación:** los retornos y los Sharpe del mercado son más altos los días con anuncios programados de
  inflación, desempleo o tasas.
- **Tamaño:** exceso medio de 11,4 pb los días de anuncio frente a 1,1 pb el resto, 1958 → 2009; más del
  60 % de la prima anual acumulada se gana esos días; Sharpe unas 10 veces mayor.
- **Muestra y periodo:** índice de mercado de EE. UU., 1958 → 2009.
- **Fuente:** Savor y Wilson, "How Much Do Investors Care About Macroeconomic Risk? Evidence from Scheduled
  Economic Announcements", Journal of Financial and Quantitative Analysis 48(2), 343–375 (2013).
  https://ideas.repec.org/a/cup/jfinqa/v48y2013i02p343-375_00.html `[abstract]`
- **Qué significa para nq_orb y es_orb:** sugiere un posible sesgo alcista los días de evento, pero es diario
  y viejo. No basta para inclinar H18 a largos.
- **Cómo lo probaríamos:** dentro de la prueba de H18 en días de evento (hipótesis I1-H3), separar largos y
  cortos solo como descriptivo, sin convertirlo en variante.

## Hallazgo 9. Deriva nocturna del S&P 500 (02:00–03:00) y reversión de apertura; la deriva desapareció desde 2021

- **Afirmación:** el futuro del S&P 500 tuvo retornos positivos grandes en la apertura de Europa, sobre todo
  de 02:00 a 03:00, como pago a quien absorbe los desequilibrios de órdenes del cierre de EE. UU. Es
  asimétrico: tras ventas fuertes al cierre hay reversión nocturna fuerte; tras subidas fuertes, casi nada.
  Además, en la sesión de EE. UU. hay una "reversión de apertura": retornos negativos justo antes de las
  09:30 que siguen negativos en promedio hasta las 12:00, planos hasta las 15:00, y positivos solo en los
  últimos 75 minutos antes del cierre de las 16:15.
- **Tamaño (1998–2019):** 02:00–03:00 ≈ +3,6 % anualizado; toda la noche (16:15 → 09:30) +2,6 % anualizado
  frente a +4,3 % de cierre a cierre. Tras el tercil de cierres más vendedores (−81 % anualizado al
  cierre), la noche europea rinde +12,4 % y la hora 02:00–03:00 +7,5 % anualizado; tras el tercil más
  comprador, −1,5 % (Asia) y −5,1 % (Europa). La reversión de apertura es significativamente negativa solo
  jueves y viernes.
- **Evolución:** de enero 2021 a diciembre 2025 (1.245 días) la ventana 02:00–03:00, que daba ≈ 3,7 % anual
  en 1998–2020 (5.691 días), promedió casi cero; lo mismo en el E-mini Nasdaq-100 (NQ) y el Dow. La
  dispersión del desequilibrio de cierre bajó de 6,5 % a 2,9 % (desviación estándar del volumen firmado
  relativo), y los autores atribuyen a eso la caída.
- **Fuentes:** Boyarchenko, Larsen y Whelan, "The Overnight Drift", NY Fed Staff Report 917 (feb-2020, rev.
  ago-2022); Review of Financial Studies 36(9), 3502–3547 (2023).
  https://www.newyorkfed.org/research/staff_reports/sr917 `[abstract]` · Boyarchenko, Larsen y Whelan,
  "The Overnight Drift in U.S. Equity Returns", Liberty Street Economics, 26-may-2021.
  https://libertystreeteconomics.newyorkfed.org/2021/05/the-overnight-drift-in-us-equity-returns `[texto]` ·
  Boyarchenko, Larsen y Whelan, "The Disappearing Overnight Drift", Liberty Street Economics, 1-jul-2026.
  https://libertystreeteconomics.newyorkfed.org/2026/07/the-disappearing-overnight-drift/ `[texto]`
- **Qué significa para nq_orb y es_orb:** la deriva nocturna no toca a H18 y ya no está. La reversión de
  apertura sí cae en su ventana (entradas 10:00–11:45): si seguía en 2019–2022, los largos de H18 cargan un
  viento en contra hasta el mediodía y los cortos uno a favor. Es un efecto pequeño frente al spread y podría
  haberse ido con la deriva nocturna (mismo mecanismo de desequilibrios).
- **Cómo lo probaríamos:** en MNQ/MES de exploración, retorno medio 09:30→12:00 por día de la semana, y
  expectancy de H18 largos frente a cortos (n ≈ 440 por lado e instrumento). Si no hay diferencia, se descarta
  cualquier sesgo direccional para H18.

## Hallazgo 10. Momentum intradía: el resto del día predice la última media hora, sobre todo con dealers cortos en gamma

- **Afirmación:** el retorno desde el cierre previo hasta las 10:00 predice el de la última media hora en el
  SPY, más en días volátiles, de alto volumen, de recesión y de noticias macro (Gao, Han, Li y Zhou). En más
  de 60 futuros, incluidos ES y NQ, el retorno del "resto del día" predice mejor la última media hora, y el
  efecto viene sobre todo de la cobertura de gamma de creadores de mercado de opciones y ETF apalancados; se
  revierte en los días siguientes (Baltussen, Da, Lammers y Martens).
- **Tamaño (Baltussen et al.):** en el panel de futuros de índices, el retorno del resto del día es el mejor
  predictor (t = 7,29 y R² fuera de muestra de 2,88 %, el más alto de las especificaciones). En el S&P 500
  (tabla 7, 1996–2020), con exposición neta de gamma negativa la pendiente es 6,63 (t 4,78, R² 3,58 %) y con
  gamma no negativa 0,82 (t 1,03, R² 0,05 %): sin dealers cortos en gamma el efecto casi desaparece. Sharpe
  de 0,87 a 1,73 por clase de activo sin costos; los autores dicen que en el futuro del S&P 500 el Sharpe
  neto sigue positivo con un costo de un tick. (La maqueta de la tabla 2 en el PDF se lee mal; solo cito lo
  que el texto confirma.)
- **Muestra y periodo:** Gao et al.: SPY 1993 → 2013 y 10 ETF más. Baltussen et al.: 17 futuros de índices,
  16 de bonos, 21 de materias primas y 8 de divisas, diciembre 1974 → mayo 2020; gamma del S&P 500 enero 1996 →
  mayo 2020.
- **Fuentes:** Gao, Han, Li y Zhou, "Market intraday momentum", Journal of Financial Economics 129(2),
  394–414 (2018). https://ideas.repec.org/a/eee/jfinec/v129y2018i2p394-414.html `[abstract]` (SSRN
  bloqueado) · Baltussen, Da, Lammers y Martens, "Hedging demand and market intraday momentum", Journal of
  Financial Economics 142, 377–403 (2021), copia en la página del autor (Notre Dame).
  https://academicweb.nd.edu/~zda/intramom.pdf `[texto]`
- **Lo que ya midió Hermes (no repetir):** H4 (Gao et al.) dio −0,039 R en MES y −0,016 R en MNQ fuera de
  muestra; H11 (Baltussen et al.) +0,005 R en MNQ, cribada en el piloto; H17 (Fase 2) sin ventaja ni en bruto
  (`state/edge-log.md`). La familia "momentum de cierre" quedó cerrada por regla.
- **Qué significa para nq_orb y es_orb:** no justifica alargar la salida de H18 de las 15:45 al cierre:
  nuestros propios datos 2019–2022 no muestran ese efecto con costos. Su lectura útil es otra: el momentum
  intradía es más fuerte en días de noticias macro y alta volatilidad, lo mismo que se ve en las rupturas
  (hallazgo 11). Eso apoya probar H18 condicionado a días de evento (I1-H3), no una variante nueva de cierre.
- **Cómo lo probaríamos:** no hay prueba nueva; queda como respaldo del mecanismo de I1-H3.

## Hallazgo 11. Ruptura del rango de apertura (ORB): ganancias publicadas brutas de spread, y concentradas en días con volumen anormal

- **Afirmación:** en QQQ (Nasdaq-100), un ORB de 5 minutos (dirección de la primera vela, stop en el otro
  extremo, objetivo 10 R o cierre) habría batido a comprar y mantener en 2016–2023. En 7.000 acciones, el
  mismo ORB sin filtro rinde poco; mejora mucho solo en "acciones en juego" (volumen relativo alto por
  noticias). Una variante de momentum intradía en el SPY (salir del "área de ruido" del día, primera entrada a
  las 10:00, stops dinámicos) da Sharpe 1,33 con costos estimados. Holmberg, Lönnbark y Lundström reportan
  un ORB con retornos significativamente mayores que cero y acierto mayor que un juego justo (solo vi el
  resumen, sin cifras; su palabra clave es futuros de petróleo).
- **Tamaño:** QQQ: 1.795 operaciones (51 % largas), acierto 24 %, +0,13 R por operación, 31 % anual, Sharpe
  1,12, con comisión de 0,0005 USD por acción y **sin deslizamiento**; el mejor stop (5 % del ATR de 14 días,
  salida al cierre) sale de una búsqueda en la misma muestra, sin fuera de muestra. Acciones: ORB de 5 min
  en todas, +3,2 % anual y Sharpe 0,48; con volumen relativo < 100 % −0,02 R por operación, > 100 %
  +0,08 R, > 30 veces +0,38 R. SPY: 2007 → inicio de 2024, +1.985 % neto, 19,6 % anual, volatilidad 14,3 %,
  Sharpe 1,33, acierto diario ≈ 43 %, con comisión 0,0035 USD por acción y deslizamiento 0,001 USD por acción
  (medido con más de 1.000 órdenes reales en abril 2024); el Sharpe sube con el VIX.
- **Muestra y periodo:** QQQ 1-ene-2016 → 17-feb-2023; acciones de EE. UU. 2016 → 2023; SPY 2007 → 2024.
- **Fuentes:** Zarattini y Aziz, "Can Day Trading Really Be Profitable?", Concretum Research y Peak Capital
  Trading, SSRN 4416622 (abr-2023, rev. sep-2025).
  https://concretumgroup.com/wp-content/uploads/2026/02/Can-Day-Trading-Really-Be-Profitable.pdf `[texto]` ·
  Zarattini, Barbon y Aziz, "A Profitable Day Trading Strategy For The U.S. Equity Market", SSRN 4729284
  (feb-2024). https://concretumgroup.com/wp-content/uploads/2026/02/A-Profitable-Day-Trading-Strategy-For-The-U.S.-Equity-Market.pdf
  `[texto]` · Zarattini, Aziz y Barbon, "Beat the Market: An Effective Intraday Momentum Strategy for S&P500
  ETF (SPY)", Swiss Finance Institute RP 24-97 (may-2024, rev. feb-2025), repositorio de la Universidad de
  St. Gallen. https://alexandria.unisg.ch/server/api/core/bitstreams/a99aba00-f967-49b3-aceb-f544dc386e0b/content
  `[texto]` · Holmberg, Lönnbark y Lundström, "Assessing the profitability of intraday opening range breakout
  strategies", Umeå Economic Studies 845 (2012); Finance Research Letters 10(1), 27–33 (2013).
  https://swopec.hhs.se/umnees/abs/umnees0845.htm `[abstract]` (el PDF de Umeå dio error de certificado y no
  se forzó). Los tres primeros son documentos de trabajo de practicantes, sin revisión por pares.
- **Qué significa para nq_orb y es_orb:** cuadra con nuestro diagnóstico de la Fase 2: H18 tiene ventaja
  bruta (+0,05 a +0,10 R) y el spread del CFD (0,030 R en NQ, 0,054 R en ES) se la come; el ORB publicado en
  QQQ asume cero deslizamiento. La pista operable es el filtro: el ORB funciona donde hay volumen anormal
  por noticias. En índices, el equivalente son los días de evento macro o de volumen relativo alto en la
  barra de rango. Un rango más ancho en esos días también abarata el spread medido en R.
- **Cómo lo probaríamos:** I1-H3 (días de evento), I1-H5 (volumen relativo de la barra 09:30–09:45, con el
  volumen real de MNQ/MES en exploración y el tick_volume del CFD en el holdout) e I1-H2 (costo en R).
  No copiar el stop de 5 % del ATR: es un óptimo dentro de la muestra.

## Hallazgo 12. Reversiones intradía tras aperturas grandes en el futuro del S&P 500

- **Afirmación:** tras movimientos grandes en la apertura, el futuro de índices tiende a revertir dentro del
  día, más tras aperturas alcistas; pero ajustando por un proxy del spread la significancia cae mucho y no es
  claro que se pueda explotar.
- **Tamaño:** no disponible en el resumen (umbral y tamaño de la reversión no citados).
- **Muestra y periodo:** futuros de índices bursátiles de EE. UU., noviembre 1987 → septiembre 2002.
- **Fuente:** Grant, Wolf y Yu, "Intraday price reversals in the US stock index futures market: A 15-year
  study", Journal of Banking & Finance 29(5), 1311–1327 (2005).
  https://researchwith.montclair.edu/en/publications/intraday-price-reversals-in-the-us-stock-index-futures-market-a-1/
  `[abstract]`
- **Qué significa para nq_orb y es_orb:** en días de apertura extrema (gap o barra 09:30 muy grande) la
  ruptura a favor del movimiento inicial podría fallar más. Contradice en parte el hallazgo 11 (volumen
  anormal ayuda): los datos deben decidir, con una sola prueba pre-registrada.
- **Cómo lo probaríamos:** I1-H9: expectancy de H18 cuando el gap 16:00→09:30 o el rango de la barra 09:30
  está en el decil superior de sus 60 días previos, rupturas a favor del movimiento inicial frente a rupturas
  en contra (n ≈ 90 por instrumento en exploración).

## Hallazgo 13. Días de CPI: las acciones caen con sorpresas de inflación, más cuando las expectativas de inflación están altas

- **Afirmación:** la reacción media de las acciones de EE. UU. a sorpresas de inflación es fuertemente
  negativa y varía en el tiempo; es mayor cuando las expectativas de inflación y la brecha del producto están
  altas, y en esos periodos son más sensibles las empresas grandes, de beta alta y de bajo valor en libros a
  mercado (crecimiento). Los autores lo explican por el canal de expectativas de política monetaria y usan
  retornos de cierre a apertura alrededor del dato.
- **Tamaño:** no verificado. El resumen del Banco de la República no trae cifras; la cifra que circula
  (−0,18 % por cada 0,1 pp de sorpresa en el IPC subyacente mensual) solo la vi en un resumen secundario
  (Quantpedia), con el paper en SSRN bloqueado. **No usarla como dato.**
- **Complemento descriptivo (LSEG):** en las 7 sorpresas de CPI de al menos 0,3 pp frente a la encuesta de
  Reuters (todas en 2021–2022, 6 de ellas al alza), el futuro del S&P 500 cayó en promedio −0,31 % tras las
  sorpresas al alza y el bono a 10 años subió +2,8 pb. La encuesta acertó el dato publicado ≈ 36 % de las
  veces en 2014–2020 y ≈ 22 % en 2021–2025. Ojo de calidad: el documento dice que el CPI sale a las 07:30
  ET (es a las 08:30 ET) y n = 7.
- **Fuentes:** Gil de Rubio Cruz, Osambela, Palazzo, Palomino y Suarez, "Inflation surprises and equity
  returns", Junta de la Reserva Federal (seminario del Banco de la República de Colombia, 18-oct-2023; SSRN
  4280699). https://banrep.gov.co/es/seminario-macroeconomia-inflation-surprises-and-equity-returns
  `[abstract]` · Jacob (LSEG Data & Analytics), "How markets react to CPI surprises: a tick-by-tick analysis
  using LSEG Tick History" (sin fecha, posterior a 2025).
  https://www.lseg.com/content/dam/data-analytics/en_us/documents/ebooks/lseg-tick-history-research-paper-how-markets-react-to-cpi-surprises.pdf
  `[texto]`
- **Qué significa para nq_orb y es_orb:** el tramo de exploración (2019-05 → 2022-12) contiene el régimen de
  máxima sensibilidad al CPI (2021–2022) y el holdout (2023→) probablemente uno más tranquilo: cualquier
  filtro de CPI aprendido en exploración puede no sobrevivir. Por la composición del Nasdaq-100 (grande,
  beta alta, crecimiento) es razonable esperar que NQ reaccione más que ES al CPI en ese régimen; esto es
  una inferencia mía, no una afirmación de los autores.
- **Cómo lo probaríamos:** I1-H7 (cociente NQ/ES del |movimiento| 08:30→09:30 en días de CPI frente a NFP y
  días normales, n ≈ 44 CPI, 12 de ellos en 2022).

## Hallazgo 14. La apertura de Nueva York después de un dato de las 08:30 (síntesis)

Lo que dicen juntas las fuentes anteriores, sin afirmaciones nuevas:

- El futuro absorbe la noticia en menos de un minuto (Miao et al.) y el efecto sistemático está en los
  primeros 5 minutos (Andersen et al.); el exceso de volatilidad dura ≈ 15 minutos (Miao et al.). A las
  09:30 el dato de las 08:30 ya está en el precio del futuro.
- La apertura de las 09:30 trae sus propios saltos (Miao et al., 09:35) y el cierre a apertura recoge la
  reacción del contado al dato (Gil de Rubio Cruz et al.).
- Entre 1998 y 2019 el S&P 500 promedió retornos negativos de las 09:30 a las 12:00, significativos solo
  jueves y viernes (Boyarchenko et al.); tras aperturas grandes hubo reversiones, que el costo casi anula
  (Grant et al., 1987–2002).
- No encontré un estudio que pudiera abrir y que mida directamente si, en días con dato de las 08:30, la
  ruptura del rango de apertura de NY rinde distinto. Eso lo medimos nosotros: la pieza E lo deja
  descriptivo (`bots.<id>.por_evento`) y la fase B lo prueba con pre-registro (I1-H2, I1-H3).

---

## Hipótesis candidatas para la fase B (NO se corren en la fase A)

Todas usan las particiones fijas: piloto en exploración (MNQ/MES 1 min, 2019-05-06 → 2022-12-30) y
confirmación en el holdout (CFD USTEC.f/US500.f, 2023-01-03 →), con costos del CFD por hora ET (base 1,2 ×
spread, estrés 2,0 × spread). Los n por evento son aproximados (≈ 44 CPI, ≈ 43 NFP, ≈ 28 FOMC programados y
2 no programados, ≈ 44 por ISM o confianza en exploración; ≈ 45, ≈ 44 y ≈ 30 en el holdout) hasta que el
calendario de K3 dé los exactos. Si se pre-registran, cada una suma variantes al conteo del proyecto.

1. **I1-H1 (volatilidad del dato):** en MNQ y MES de exploración, la mediana de |retorno| de t a t+15 min en
   días de CPI y de NFP es al menos 3 veces la de días sin evento alto a la misma hora, y entre t+15 y
   t+60 el exceso baja de 1,5 veces (n ≈ 44 y ≈ 43; calibración forward con C.6).
2. **I1-H2 (rango y costo):** en días con dato alto de las 08:30, el rango de la barra 09:30–09:45 de NQ y ES
   es al menos 1,25 veces el de días sin evento y el spread del CFD medido en R de H18 es al menos 20 %
   menor (n ≈ 180 días de evento y ≈ 700 sin evento en exploración).
3. **I1-H3 (H18 en días de evento):** la expectancy neta en estrés de H18 rr 2,0 en NQ y ES es mayor en días
   con CPI, NFP, FOMC o ISM manufacturero que en días sin evento alto (Welch de una cola, p < 0,05; n ≈ 150
   días de evento por instrumento en exploración, ≈ 160 en el holdout; efecto mínimo detectable ≈ 0,23 R).
4. **I1-H4 (deriva previa de las 10:00):** en días de ISM manufacturero, ISM de servicios y confianza del
   consumidor, el signo del retorno 09:30→09:59 de MNQ/MES coincide con el de la reacción 10:00→10:05 en más
   del 50 % de los casos (binomial de una cola, n ≈ 130 en exploración).
5. **I1-H5 (volumen relativo):** las operaciones H18 cuyo volumen en la barra 09:30–09:45 es al menos la
   mediana de esa barra en los 14 días previos tienen mayor R neto en estrés que las demás (n ≈ 400–480 por
   grupo en exploración con volumen real; tick_volume del CFD en el holdout).
6. **I1-H6 (FOMC y la posición abierta):** en días de FOMC, la desviación estándar del R de las operaciones
   H18 abiertas a las 14:00 es al menos 1,5 veces la de días sin FOMC, sin diferencia de media (n ≈ 15–18 por
   instrumento en exploración: baja potencia, se acumula con el holdout); si se cumple, sustenta no tener
   H18 abierto a las 14:00 esos días (solo reduce riesgo).
7. **I1-H7 (CPI y Nasdaq):** en días de CPI de la exploración, el cociente |movimiento 08:30→09:30| de NQ
   sobre el de ES es mayor que en días de NFP y que en días sin evento, y mayor en 2022 que en 2019–2021
   (n ≈ 44 CPI, 12 en 2022).
8. **I1-H8 (reversión de apertura):** el retorno medio de MES y MNQ entre 09:30 y 12:00 es negativo en la
   exploración y las señales H18 cortas tienen mayor expectancy neta que las largas (n ≈ 440 por lado e
   instrumento); si no, se descarta cualquier sesgo direccional para H18.
9. **I1-H9 (aperturas extremas):** cuando el gap 16:00→09:30 o el rango de la barra 09:30 está en el decil
   superior de sus 60 días previos, las rupturas H18 a favor del movimiento inicial tienen menor expectancy
   que las demás (n ≈ 90 por instrumento en exploración).
10. **I1-H10 (pre-FOMC, control descriptivo):** el retorno de MES/MNQ entre las 14:00 del día previo y las
    13:55 del día de FOMC programado no es distinguible de cero en 2019–2022 (n ≈ 28); no es candidata a bot
    por tamaño de muestra.

## Lo que no pude verificar

- CME Group: "Economic Indicators" (white paper sobre rango del E-mini en días de datos) y la nota InFocus de
  septiembre 2022 con el movimiento implícito por opciones para el CPI. El sitio no respondió (tiempo
  agotado dos veces); no se usan sus cifras.
- Cifras de Gil de Rubio Cruz et al. (SSRN bloqueado; solo resumen cualitativo).
- Resultados numéricos de Holmberg et al. (certificado inválido en el PDF de Umeå; no se forzó), de Grant et
  al., de Gao et al. y de Kurov, Wolfe y Gilbert (solo resúmenes).
- Ninguna fuente abierta mide la evolución del ciclo del FOMC después de 2013 ni la de la deriva pre-FOMC
  entre 2020 y 2026.
