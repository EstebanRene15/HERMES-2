Hallazgos de otros (fase A, fuentes en references/conocimiento/) con otras muestras y costos. Ninguno es ventaja probada en nuestros bots. Horas de Nueva York (ET). Bogotá va una hora menos con el horario de verano de EE. UU. (marzo a noviembre) e igual el resto del año.

Pruebas de Hermes con datos propios (Fase 3, pre-registradas el 2026-10-28, output/multiactivo/noticias/)
- FOMC: una posición de H18 abierta a las 13:45 tiene después 2,1 veces la dispersión de un día normal (exploración n 36, holdout n 46, p < 0,001) y la media no cambia. Es riesgo puro, no ventaja ni desventaja. Por eso H18 sale a las 13:45 los días de FOMC (rules-changed 2026-10-28; rige cuando los bots se relanzan).
- Ningún dato da dirección. El sentido de los primeros 15 min se repite en los 45 siguientes solo 50 a 52 % de las veces (n 370 a 530 por instrumento). Operar la reacción no tiene base.
- Un dato alto mueve a 15 min 3 a 6 veces una hora normal (NQ 3,2, ES 3,5, oro 5,9, EUR 6,2) y un dato medio 1,4 a 2,4 veces.
- En ES el sentido de 09:30 a 10:00 coincide con el de la reacción al ISM (10:00 a 10:05) 64 % de los días (n 84, p corregido 0,01). En NQ no (56 %). Es conocimiento, no regla de entrada.
- En días de CPI, NFP o ventas el rango de la barra 09:30 es solo 1,1 veces el normal: el ORB no abarata su costo esos días.

Indicadores sobre nuestros bots (Fase 4, pre-registrada el 2026-10-29, output/multiactivo/indicadores/)
- 39 filtros (EMA50, EMA200, SMA20 diaria, RSI, ADX, MACD, rango 09:30 o ATR, VWAP) y ninguno pasa la puerta. Los bots no cambian; su panel del MT5 y la señal muestran qué filtro habría dejado operar.
- xau_asia con EMA50 a favor: exploración +0,087 R en estrés (p 0,04, corregido 0,78) y holdout +0,13 R (n 184, p 0,11). Sin filtro, el holdout dio +0,10 R. Lo bueno cayó en la subida del oro de sep-2025 a mar-2026.
- En EUR, operar el ORB a favor de la tendencia (EMA, RSI, VWAP) rindió peor que en contra. Es pista, no regla.

Nuestros bots (exploración de Hermes)
- H18 y H20 tienen ventaja bruta de +0,03 a +0,10 R y el spread del CFD cuesta 0,03 a 0,10 R por operación. Ningún bot pasó la puerta.
- Casi la mitad de las entradas de nq_orb, es_orb y eur_orb son a las 10:00 en punto, la hora del ISM. La mitad o más de las de índices y 39 % de las de EUR siguen abiertas a las 14:00 del FOMC.
- xau_asia (18:15 a 02:45) no cruza ningún dato programado de EE. UU. ni de la zona euro. Su riesgo es un evento no programado con poca liquidez.
- Con 40 a 80 eventos por tramo solo se detectan efectos enormes, y probar muchas variantes fabrica ganadores falsos (Bailey et al.). Pausar alrededor de un dato se justifica por riesgo y costo, nunca como ventaja.

Cómo llega un dato al precio
- El futuro del S&P absorbe el dato en menos de un minuto y la volatilidad sigue alta unos 15 min (Miao et al., 2001-2010). En divisas tarda cerca de una hora (Andersen et al.).
- El ajuste empieza a los 10 segundos y acaba hacia los 40. La sobrerreacción se corrige en los minutos 2 y 3 (Ederington y Lee).
- Hubo salto en el 77 % de los NFP y el 57 % de los CPI. Una desviación estándar de sorpresa del ISM movió el S&P +0,34 % en 5 min (Miao et al.).
- Por desviación estándar de sorpresa el bono a 2 años se movió 4,2 pb con NFP, 2,6 con ISM manufacturero, 2,1 con ventas minoristas, 1,6 con PIB adelantado, 1,1 con CPI subyacente y 0,7 con CPI general. IPP, vivienda y duraderos casi nada (Fed, 1997-2015).
- Siete datos tuvieron deriva unos 30 min antes en el E-mini, cinco a las 10:00 (ISM, Conference Board, vivienda), con 44 % del ajuste antes del dato. CPI y NFP no (BCE, 2008-2014).
- La subida previa al FOMC (+49 pb en 24 h, 1994-2011) desapareció después de 2015 (NY Fed, Kurov et al.). La deriva nocturna del S&P de 02:00 a 03:00 es casi cero desde 2021 (NY Fed 2026).
- La víspera del FOMC la volatilidad del S&P fue cerca de la mitad de lo normal y el día de la decisión cerca de 40 % mayor (Fed, 1989-1998).

Liquidez y costo
- El minuto antes del dato los creadores de mercado rápidos de GBP/USD abren su spread más de 30 % y quitan más de 30 % de profundidad. El minuto después vuelven (FCA 2023).
- El bróker admite que el spread se abre con datos, sin dar cifras (BlackBull), y las barras M15 no ven ese pico.
- En horas de Asia la libra cayó cerca de 9 % en minutos el 7-oct-2016, con stops en cadena (BIS 2017).

Euro y dólar
- En EUR/USD la mayor volatilidad del día es a las 08:30 y el fix de Londres de las 11:00 concentra el volumen, más a fin de mes (FSB 2014). Tras NFP o PIB el volumen se multiplica por seis y sigue alto unas dos horas (Fed, 1999-2004).
- El dólar sube unos 2,5 pb antes de cada fix (Tokio, BCE, Londres) y baja lo mismo después (Krohn et al., 1999-2019). El euro rindió +10 % anualizado en la sesión de EE. UU. y -8,4 % en la europea (BNS, 1997-2007).
- BCE: decisión 08:15 y conferencia 08:45 ET, una hora más tarde en semanas de desfase de horario. La conferencia mueve el euro 2 a 3 veces más que la decisión, mediana del evento 0,27 % en 2022-2025 (BCE, EA-MPD).

Oro
- Las nóminas son el dato que más mueve el oro. A las 08:30 su volatilidad de 5 min pasa de 0,11 % a 0,20 % y se calma en unos 10 min. Una economía mejor de lo esperado lo baja (Elder et al., 2002-2008).
- El fix de Tokio cae 20:55 ET en verano y 19:55 en invierno, dentro de la noche de xau_asia. Subastas del LBMA 05:30 y 10:00 ET.
- El oro tendió a subir de noche y bajar de día en COMEX 1985-2012, cada vez menos (Blose y Gondhalekar).
- En años el oro cae 13 % por cada punto de tasa real y sube con la inflación esperada, pero en el día eso explica casi nada (Chicago Fed 2021).
