# Base de conocimiento de Hermes: noticias, sesiones y ejecución

Fase A de Hermes v2.1 (2026-10-27/28). Aquí está lo que Hermes sabe por investigación externa sobre cómo las
noticias macro, los bancos centrales y las sesiones mueven a Nasdaq 100 (NQ), S&P 500 (ES), oro (XAU) y
EUR/USD (EUR), y qué significa para los cuatro bots (nq_orb, es_orb, eur_orb, xau_asia).

**Nada de esto es evidencia de ventaja.** Son hallazgos de otros, con otras muestras y otros costos. Solo cuenta lo
que pase la puerta con nuestros datos y costos (reglas 4 y 5 de CLAUDE.md). Las hipótesis nuevas se pre-registran
en `state/edge-log.md` antes de correrlas (regla 7).

## Archivos

| Archivo | Qué es | Pieza |
|---|---|---|
| `indices.md` | 14 hallazgos sobre NQ y ES alrededor de datos macro, el FOMC y la sesión de Nueva York (saltos, deriva previa, deriva pre-FOMC, deriva nocturna, momentum intradía, ruptura de apertura) y 10 hipótesis I1-H1 a I1-H10. | I1 |
| `oro_eurusd.md` | 19 hallazgos OE-01 a OE-19 sobre EUR/USD (datos de EE. UU., fixes, BCE, FOMC) y oro (nóminas, Fed, tasas reales, LBMA, Shanghái, deriva de Asia), reloj ET/Bogotá y 8 hipótesis OE-H1 a OE-H8. | I2 |
| `ejecucion_noticias.md` | 14 hallazgos EN-01 a EN-14 sobre liquidez y spreads en el dato, deriva previa, velocidad de ajuste, stops, eventos relámpago, spreads de CFD, práctica institucional, qué es "alto impacto", la reacción del precio como proxy de la sorpresa y sobreajuste; resumen operativo por bot y 9 hipótesis I3-H1 a I3-H9. | I3 |
| `fuentes.json` | Las 81 fuentes de las tres investigaciones, sin duplicados, con `verificada` y el nivel de lectura al inicio de `nota`. | I4 |
| `digest.md` | Resumen compacto para el prompt del cerebro (≈ 3.900 caracteres): hechos con números y la fuente en dos o tres palabras. | I4 |
| `hipotesis_propuestas.md` | 7 hipótesis falsables para la fase B (HP-1 a HP-7), ordenadas por prior, con mecanismo, partición, costos, n en exploración y holdout, potencia y si alcanzan la puerta. Más la lista de lo que no entra y por qué. | I4 |

## Cómo lo usa Hermes

- `hermes/conocimiento.py`, función `digest()`: lee `digest.md` y le agrega "Medido por Hermes" (de 3 a 6 líneas
  con números de `output/multiactivo/noticias/estudio_eventos.json` y de `output/conocimiento/calibracion.json`).
  El total se corta en `[conocimiento] digest_max` (5.000 por defecto) recortando el final de `digest.md`. Por
  eso `digest.md` va primero con lo de nuestros bots y no debe pasar de unos 3.950 caracteres: así caben hasta
  unos 1.000 de lo medido sin recortar nada.
- El digest entra en los prompts del cerebro de `revisar_bots`, `auditoria_bots`, briefing y lectura (no en el
  veto), en el contexto del protocolo diario (`contexto_protocolo`) y en la herramienta de lectura
  `ver_conocimiento` de la conversación.
- `hipotesis_propuestas.md` es insumo para el integrador, que pre-registra en `state/edge-log.md` antes de
  correr. La fase A no corrió ninguna.
- `fuentes.json` es la referencia completa. Los documentos `.md` citan URL y autores; la tabla final de
  `ejecucion_noticias.md` cita los `id`.

## Cómo leer las fuentes

Nivel al inicio de cada `nota` en `fuentes.json` (y entre corchetes en los `.md`):

| Nivel | Significado | Fuentes |
|---|---|---|
| `[texto]` | Se abrió el texto completo (PDF o página) y las cifras citadas salen de ahí. | 51 |
| `[datos]` | Se descargó el archivo de datos y el cálculo es nuestro (EA-MPD del BCE). | 1 |
| `[abstract]` | Solo el resumen o la ficha. No se citan cifras que no estén en el resumen. | 22 |
| `[no verificado]` | No se pudo abrir ninguna fuente que lo diga. `verificada` = false y nada de ahí se usa. | 7 |

Total 81: 74 con `verificada` = true. Sitios que bloquearon el acceso automatizado o no respondieron (se respetó y
no se buscaron espejos): SSRN (403), cmegroup.com (tiempo agotado), ams.org (403, se usó la versión de los
autores), los repositorios de Curtin, del Banco de Canadá y de la Manchester Metropolitan University (403), el
PDF de Umeå (certificado inválido), EUR-Lex (vacío). Dos documentos son imágenes escaneadas sin texto (NY Fed
SR 27 y NBER w5783).

Las fuentes que aparecían en más de una investigación se fusionaron en una sola entrada y la `nota` dice cuáles
eran los `id` originales (Gilbert et al. 2016, Kurov et al. 2016, Lucca y Moench, Kurov, Wolfe y Gilbert 2021,
Andersen et al. 2003, Elder et al. 2012 y el white paper de CME).

## Mapa por bot

| Bot | Dónde mirar | Hipótesis propuestas |
|---|---|---|
| nq_orb, es_orb (H18 en USTEC.f y US500.f) | `indices.md` hallazgos 1 a 6, 11, 12 y 14; `ejecucion_noticias.md` EN-01, EN-05 a EN-08, EN-11, EN-12 y el resumen por bot | HP-1, HP-2, HP-3, HP-5, HP-6 |
| eur_orb (H18 en EURUSD) | `oro_eurusd.md` OE-01 a OE-11; `ejecucion_noticias.md` EN-03, EN-10, EN-13 | HP-1, HP-4 |
| xau_asia (H20 en XAUUSD) | `oro_eurusd.md` OE-12 a OE-19; `ejecucion_noticias.md` EN-09 | HP-7 |

## Advertencias que hay que tener presentes

- **Holdout contaminado si se usa mal.** El informe del WGC de 2026 (el oro sube en horas de Asia) describe el
  holdout de XAU (2025-07-01 en adelante) y las filas de EA-MPD posteriores al 2025-06-30 caen en el holdout de
  EUR. Ninguno se usa para elegir hipótesis; si alguna se inspirara en ellos, ese holdout deja de ser limpio.
- **Cifras de tablas de PDF desalineadas** (Faust et al. tabla 4, Rogers et al. tabla 6, Elder et al. tabla 5 y
  la fila del euro de Krohn et al.): están marcadas en los documentos. Las tres primeras no entran en el digest.
  De Krohn et al. el digest usa solo la cifra del texto (unos 2,5 pb por fix).
- **Régimen.** La exploración de NQ y ES (2019-05 a 2022-12) contiene el pico de sensibilidad al CPI de 2021-2022.
  La deriva previa al FOMC desapareció después de 2015 y la deriva nocturna del S&P desde 2021, ambas después de
  publicarse. Lo que funcione por evento en exploración puede no sobrevivir.
- **Tendencia en EUR.** El EUR subió 19,4 % en su exploración (0,98751 a 1,17889, `datos/mt5/eur_m15.parquet`).
  Toda prueba de dirección en EUR necesita control de tendencia (ver HP-4).
- **Definiciones distintas.** I1 cuenta 63 % (NQ) y 53 % (ES) de operaciones H18 abiertas a las 14:00, e I3
  cuenta 60 % y 50 % con salida después de las 14:00. La diferencia es de definición, no de datos.
- **Hora de la subasta de la tarde de Shanghái sin resolver** (15:00 según las reglas de la SGE de 2019, 14:15
  según Kitco). Nada depende de ella.
- **Calendario.** Los conteos de eventos de `hipotesis_propuestas.md` salen de las partes de K1 y K2
  (`datos/calendario/partes/`) al 2026-10-28 y son provisionales hasta que K3 publique
  `datos/calendario/eventos_macro.csv`. CB_CONF (Conference Board) todavía no está.

## Cómo mantenerla

- Hallazgo nuevo: formato C.2 (afirmación, tamaño con números, muestra y periodo, fuente con autores, institución,
  año y URL, qué significa para nuestros bots, cómo lo probaríamos con horizonte y n). Marcar el nivel de lectura.
- Fuente nueva: entrada en `fuentes.json` con las nueve claves (`id, titulo, autores, institucion, anio, url,
  tipo, verificada, nota`), `tipo` = paper, nota o datos, y el nivel entre corchetes al inicio de `nota`. Sin
  duplicar URL ni obra.
- `digest.md`: solo hechos verificados, con números y la fuente en dos o tres palabras, sin markdown pesado, por
  debajo de unos 3.950 caracteres. Lo de nuestros bots va primero. Nada del holdout.
- Una hipótesis nueva se pre-registra en `state/edge-log.md` antes de correrla. Cambiar reglas, parámetros,
  puerta o motor exige entrada fechada en `state/rules-changed.md`.
