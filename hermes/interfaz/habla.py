"""
Hermes — interfaz/habla.py
Cómo habla Hermes: dos funciones que SOLO cambian la forma del texto, nunca el contenido.

  para_voz(texto)                 prepara un texto para leerlo en voz alta: colapsa espacios, quita el
                                  markdown ligero, cambia siglas por como se dicen ("USD" → "dólares",
                                  "MNQ" → "eme ene cu"), "; " → ", ", "+1,2 %" → "sube 1,2 %",
                                  "-1,2 %" → "baja 1,2 %", "de el" → "del", "a el" → "al" y pone mayúscula
                                  después de punto.
  estilo_jarvis(texto, tipo)      prefijo de los avisos que Hermes inicia solo: "Buenos días, señor." en
                                  los resúmenes (según la hora de Bogotá), "Señor, un aviso." en las
                                  alertas y "Señor, …" en los demás avisos. Las respuestas a preguntas
                                  (tipo "") no llevan prefijo.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")

# Tipos de aviso que se presentan como resumen (saludo según la hora).
TIPOS_RESUMEN = frozenset({"brief", "resumen"})

# Siglas → como se dicen. Se reemplazan solo como palabra completa y respetando mayúsculas; el orden
# importa (las más largas primero: "EUR/USD" antes que "USD", "MNQ" antes que "NQ").
SIGLAS: tuple[tuple[str, str], ...] = (
    ("EUR/USD", "euro dólar"),
    ("EURUSD", "euro dólar"),
    ("XAU/USD", "oro"),
    ("XAUUSD", "oro"),
    ("XAU", "oro"),
    ("US500.f", "es and pi quinientos"),
    ("USTEC.f", "Nasdaq"),
    ("US500", "es and pi quinientos"),
    ("USTEC", "Nasdaq"),
    ("NAS100", "Nasdaq cien"),
    ("S&P", "es and pi"),
    ("P&L", "pi en el"),
    ("PnL", "pi en el"),
    ("PNL", "pi en el"),
    ("MNQ", "eme ene cu"),
    ("MES", "eme e ese"),
    ("NQ", "ene cu"),
    ("MT5", "eme te cinco"),
    ("CFDs", "ce efe des"),
    ("CFD", "ce efe de"),
    ("CME", "ce eme e"),
    ("US$", "dólares"),
    ("USD", "dólares"),
    ("ET", "hora de Nueva York"),
    ("COL", "hora de Colombia"),
    ("SL", "stop loss"),
    ("TP", "teik prófit"),
    ("OOS", "fuera de muestra"),
    ("API", "a pe i"),
    ("IA", "i a"),
    ("vs.", "contra"),
    ("vs", "contra"),
)

# "ES" (E-mini S&P) solo se cambia como sigla aislada en mayúsculas: en un texto todo en mayúsculas
# ("ESTO ES IMPORTANTE") es el verbo y se deja.
_ES = "e ese"
_SIGLAS_CONOCIDAS = {s for s, _ in SIGLAS} | {"ES"}

_BORDE_IZQ = r"(?<![\w&$])"
_BORDE_DER = r"(?![\w&])"
_RE_SIGLAS = [(re.compile(_BORDE_IZQ + re.escape(s) + _BORDE_DER), v) for s, v in SIGLAS]
_RE_ES = re.compile(_BORDE_IZQ + r"ES" + _BORDE_DER)
_RE_PALABRA = re.compile(r"[^\W\d_][\w&/]*")

_RE_ESPACIOS = re.compile(r"\s+")
_RE_PORCIENTO = re.compile(r"(?<![\w.,%])([+\-−])\s?(\d+(?:[.,]\d+)?)\s?%")
_RE_USD_ANTES = re.compile(r"(?<![\w&$])USD\s?([+\-−]?(?:\d[\d.,]*\d|\d))")
_RE_DOLAR = re.compile(r"(?<![\w$])([+\-−]?)\s?(?:US)?\$\s?(\d[\d.,]*\d|\d)")
_RE_ERRE = re.compile(r"(?<![\w.,])([+\-−]?\d+(?:[.,]\d+)?)\s?R(?![\w&/])")
_RE_MENOS = re.compile(r"−(?=\s?\d)")
_RE_DE_EL = re.compile(r"\b([Dd])e el\b")
_RE_A_EL = re.compile(r"\b([Aa]) el\b")
_RE_MAYUS = re.compile(r"([.!?…])(\s+)([¿¡\"«(]?)([a-záéíóúñü])")
_RE_TITULO = re.compile(r"^\s{0,3}#{1,6}\s+")
_RE_VINETA = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s+")


def _limpiar_markdown(texto: str) -> str:
    """Quita el markdown ligero (negritas, código, títulos, viñetas) y une las líneas en frases."""
    t = texto.replace("**", "").replace("__", "").replace("`", "")
    lineas = []
    for linea in t.splitlines():
        linea = _RE_VINETA.sub("", _RE_TITULO.sub("", linea)).strip()
        if not linea:
            continue
        lineas.append(linea)
    if len(lineas) <= 1:
        return lineas[0] if lineas else ""
    # Varias líneas: cada una sin puntuación final se cierra con punto para que la voz haga la pausa.
    partes = [x if x[-1] in ".!?…:;," else x + "." for x in lineas[:-1]] + [lineas[-1]]
    return " ".join(partes)


def _cambiar_es(texto: str) -> str:
    """'ES' → 'e ese' solo si no está rodeada de otras palabras en mayúsculas que no sean siglas."""

    def _reemplazo(m: re.Match) -> str:
        antes = _RE_PALABRA.findall(texto[: m.start()])
        despues = _RE_PALABRA.findall(texto[m.end():])
        vecinas = ([antes[-1]] if antes else []) + ([despues[0]] if despues else [])
        for v in vecinas:
            if len(v) >= 2 and v.isupper() and v not in _SIGLAS_CONOCIDAS:
                return m.group(0)
        return _ES

    return _RE_ES.sub(_reemplazo, texto)


def _erre(m: re.Match) -> str:
    numero = m.group(1)
    try:
        uno = abs(float(numero.replace("−", "-").replace(",", "."))) == 1.0
    except ValueError:
        uno = False
    return f"{numero} {'erre' if uno else 'erres'}"


def para_voz(texto: str) -> str:
    """Prepara un texto para leerlo en voz alta. Solo cambia la forma (ver el docstring del módulo)."""
    if not texto:
        return ""
    t = _limpiar_markdown(str(texto))
    t = _RE_ESPACIOS.sub(" ", t).strip()
    if not t:
        return ""
    # puntuación que la voz lee mal
    t = t.replace(" ;", ";").replace("; ", ", ")
    t = re.sub(r";$", ".", t)
    t = t.replace(" · ", ", ").replace("·", ", ").replace(" → ", ", ").replace("→", ", ")
    # porcentajes con signo: "+1,2 %" → "sube 1,2 %"; "-1,2 %" o "−1,2 %" → "baja 1,2 %"
    t = _RE_PORCIENTO.sub(lambda m: f"{'sube' if m.group(1) == '+' else 'baja'} {m.group(2)} %", t)
    # montos con "$" (una voz es-MX diría "pesos"): "$25" → "25 dólares"
    t = _RE_DOLAR.sub(lambda m: f"{m.group(1)}{m.group(2)} dólares", t)
    t = _RE_USD_ANTES.sub(lambda m: f"{m.group(1)} dólares", t)
    # R como unidad tras un número: "1,5R" → "1,5 erres", "1 R" → "1 erre"
    t = _RE_ERRE.sub(_erre, t)
    # siglas
    for patron, dicho in _RE_SIGLAS:
        t = patron.sub(dicho, t)
    t = _cambiar_es(t)
    t = re.sub(r"(?<=\s)&(?=\s)", "y", t)
    t = t.replace("dólares dólares", "dólares")
    # signo menos tipográfico que la voz no lee
    t = _RE_MENOS.sub("-", t)
    # contracciones
    t = _RE_DE_EL.sub(lambda m: m.group(1) + "el", t)
    t = _RE_A_EL.sub(lambda m: m.group(1) + "l", t)
    # mayúscula después de punto
    t = _RE_MAYUS.sub(lambda m: m.group(1) + m.group(2) + m.group(3) + m.group(4).upper(), t)
    t = _RE_ESPACIOS.sub(" ", t).replace(" ,", ",").replace(" .", ".").replace(",,", ",").strip()
    return t


# ------------------------------------------------------------------------------------- estilo --
_NOMBRES_PROPIOS = frozenset({
    "Hermes", "Esteban", "Claude", "Jorge", "Bogotá", "Colombia", "Nueva", "Londres", "Asia", "Nasdaq",
    "MetaTrader", "Databento", "Windows", "BlackBull", "Kairós", "Piper", "Vosk", "Globex",
})
# Lo que un texto externo (p. ej. uno de Claude) ya puede traer al principio. estilo_jarvis lo quita y
# pone el prefijo correcto, para no repetirlo ni dejar un saludo de otra franja horaria.
_RE_SALUDO = re.compile(
    r"^(?:buenos\s+días|buenas\s+tardes|buenas\s+noches)(?![\w])(?:\s*,?\s*señor(?![\w]))?\s*[.,;:!]*\s*",
    re.IGNORECASE,
)
_RE_VOCATIVO = re.compile(r"^señor\s*[,.;:!]+\s*", re.IGNORECASE)        # "Señor, …" (no "Señora …")
_RE_UN_AVISO = re.compile(r"^un\s+aviso\s*(?:[.:!]+\s*|$)", re.IGNORECASE)  # "un aviso." / "un aviso:"
_PREFIJO_ALERTA = "Señor, un aviso."


def saludo(ahora: datetime | None = None) -> str:
    """'Buenos días' (5–12 h), 'Buenas tardes' (12–19 h) o 'Buenas noches', con la hora de Bogotá."""
    h = _hora_bogota(ahora).hour
    if 5 <= h < 12:
        return "Buenos días"
    if 12 <= h < 19:
        return "Buenas tardes"
    return "Buenas noches"


def _hora_bogota(ahora: datetime | None) -> datetime:
    if ahora is None:
        return datetime.now(BOGOTA)
    if ahora.tzinfo is None:          # una hora sin zona se toma como hora de Bogotá
        return ahora.replace(tzinfo=BOGOTA)
    return ahora.astimezone(BOGOTA)


def _mayus_inicial(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t


def _minus_inicial(t: str) -> str:
    """Baja la inicial para seguir tras 'Señor, ' salvo nombres propios y siglas."""
    m = re.match(r"[^\s,.;:!?]+", t)
    if not m:
        return t
    palabra = m.group(0)
    if (palabra in _NOMBRES_PROPIOS or any(c.isdigit() for c in palabra)
            or not palabra[0].isupper() or (len(palabra) > 1 and not palabra[1:].islower())):
        return t
    return t[:1].lower() + t[1:]


def estilo_jarvis(texto: str, tipo: str, ahora: datetime | None = None) -> str:
    """Prefijo de los avisos que Hermes inicia solo (sección 9 de la especificación).

    tipo "brief"/"resumen" → "<saludo>, señor. <texto>" con el saludo de la hora de Bogotá
    ("Buenos días" 5–12 h, "Buenas tardes" 12–19 h, "Buenas noches" el resto);
    "alerta" → "Señor, un aviso. <texto>"; cualquier otro tipo no vacío → "Señor, <texto>";
    "" (respuestas a preguntas) → el texto sin cambios.

    Siempre se pone el prefijo que toca. Si el texto ya lo trae exacto, sale igual. Si trae otro
    principio equivalente (un saludo de otra franja, un "Señor," suelto, "un aviso:"), se quita y se
    pone el correcto, para que el saludo case con la hora y "señor" no se repita.
    """
    t = (texto or "").strip()
    tipo = (tipo or "").strip().lower()
    if not tipo or not t:
        return t
    if tipo in TIPOS_RESUMEN:
        prefijo = f"{saludo(ahora)}, señor."
        if t.startswith(prefijo):
            return t
        resto = _RE_VOCATIVO.sub("", _RE_SALUDO.sub("", t, count=1), count=1)
        return f"{prefijo} {_mayus_inicial(resto)}" if resto else prefijo
    if tipo == "alerta":
        if t.startswith(_PREFIJO_ALERTA):
            return t
        resto = _RE_UN_AVISO.sub("", _RE_VOCATIVO.sub("", t, count=1), count=1)
        return f"{_PREFIJO_ALERTA} {_mayus_inicial(resto)}" if resto else _PREFIJO_ALERTA
    resto = _RE_VOCATIVO.sub("", t, count=1)
    return f"Señor, {_minus_inicial(resto)}" if resto else "Señor."
