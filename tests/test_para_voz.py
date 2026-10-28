"""v2.0: cómo habla Hermes — para_voz() (solo la forma del texto) y estilo_jarvis() (prefijos de los avisos)."""
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hermes.interfaz.habla import estilo_jarvis, para_voz  # noqa: E402


# ------------------------------------------------------------------------------ para_voz --
def test_colapsa_espacios_y_punto_y_coma():
    assert para_voz("  hola    mundo;  todo\t bien \n") == "hola mundo, todo bien"
    assert para_voz("") == ""
    assert para_voz(None) == ""
    assert para_voz("   \n\t ") == ""


@pytest.mark.parametrize("entrada, esperado", [
    ("El MNQ va +1,2 % hoy", "El eme ene cu va sube 1,2 % hoy"),
    ("cayó -1,2 % en la sesión", "cayó baja 1,2 % en la sesión"),
    ("cayó −0,8 % en la sesión", "cayó baja 0,8 % en la sesión"),
    ("subió +3% en el día", "subió sube 3 % en el día"),
    ("(+0,5 %)", "(sube 0,5 %)"),
])
def test_porcentajes_con_signo(entrada, esperado):
    assert para_voz(entrada) == esperado


def test_un_rango_no_es_una_baja():
    assert para_voz("entre 1-2 % de riesgo") == "entre 1-2 % de riesgo"


@pytest.mark.parametrize("entrada, esperado", [
    ("cerró en 10.000 USD", "cerró en 10.000 dólares"),
    ("riesgo $25 por operación", "riesgo 25 dólares por operación"),
    ("USD 100 al día", "100 dólares al día"),
    ("09:30 ET (08:30 COL)", "09:30 hora de Nueva York (08:30 hora de Colombia)"),
    ("el NQ y el MNQ", "el ene cu y el eme ene cu"),
    ("el MES y el ES", "el eme e ese y el e ese"),
    ("oro: XAU y XAUUSD", "oro: oro y oro"),
    ("el EUR/USD en MT5 vía CFD", "el euro dólar en eme te cinco vía ce efe de"),
    ("el S&P y el P&L", "el es and pi y el pi en el"),
    ("el PnL del día", "el pi en el del día"),
    ("el SL y el TP", "el stop loss y el teik prófit"),
    ("solo cuenta el OOS", "solo cuenta el fuera de muestra"),
    ("la API de la IA", "la a pe i de la i a"),
])
def test_siglas_como_se_dicen(entrada, esperado):
    assert para_voz(entrada) == esperado


def test_es_solo_como_sigla_aislada():
    # en un texto todo en mayúsculas "ES" es el verbo
    assert para_voz("ESTO ES IMPORTANTE") == "ESTO ES IMPORTANTE"
    # "es" en minúsculas nunca se toca, ni dentro de otras palabras
    assert para_voz("esto es el ESTADO") == "esto es el ESTADO"
    assert para_voz("ES sube hoy") == "e ese sube hoy"


def test_siglas_dentro_de_palabras_no_se_tocan():
    assert para_voz("METODO PRUDENTE") == "METODO PRUDENTE"
    assert para_voz("SLIDE y TOPE") == "SLIDE y TOPE"
    assert para_voz("COLOMBIA") == "COLOMBIA"


@pytest.mark.parametrize("entrada, esperado", [
    ("gané 1,5R", "gané 1,5 erres"),
    ("gané 1R hoy", "gané 1 erre hoy"),
    ("perdí 2 R", "perdí 2 erres"),
    ("expectancy +0,12R", "expectancy +0,12 erres"),
])
def test_r_como_unidad(entrada, esperado):
    assert para_voz(entrada) == esperado


def test_r_suelta_no_cambia():
    assert para_voz("el plan R de respaldo") == "el plan R de respaldo"


def test_contracciones_de_el_y_a_el():
    assert para_voz("vuelvo de el modo a el que iba") == "vuelvo del modo al que iba"
    assert para_voz("De el total, a el final") == "Del total, al final"
    # solo como palabras completas
    assert para_voz("puede el gestor para el bot") == "puede el gestor para el bot"
    assert para_voz("viene de El Salvador") == "viene de El Salvador"


def test_mayuscula_despues_de_punto():
    assert para_voz("listo. cerré todo. ¿algo más? sí.") == "listo. Cerré todo. ¿Algo más? Sí."
    # los decimales no son fin de frase
    assert para_voz("subió 1.5 puntos") == "subió 1.5 puntos"


def test_separadores_y_menos_tipografico():
    assert para_voz("Día +12.50 USD · 2 cerradas · límite −100") == "Día +12.50 dólares, 2 cerradas, límite -100"
    assert para_voz("MES→US500.f") == "eme e ese, es and pi quinientos"


def test_markdown_ligero_se_vuelve_frases():
    texto = "**Estado**:\n- MES en tubería\n- MNQ sin posiciones\n# Título\nfin"
    assert para_voz(texto) == "Estado: eme e ese en tubería. Eme ene cu sin posiciones. Título. Fin"


def test_es_idempotente_en_lo_ya_hablado():
    t = para_voz("El MNQ va +1,2 %; cerró en 10.000 USD. listo")
    assert para_voz(t) == t


# -------------------------------------------------------------------------- estilo_jarvis --
BOG = "America/Bogota"


@pytest.mark.parametrize("hora, saludo", [
    (5, "Buenos días"), (11, "Buenos días"), (12, "Buenas tardes"), (18, "Buenas tardes"),
    (19, "Buenas noches"), (23, "Buenas noches"), (0, "Buenas noches"), (4, "Buenas noches"),
])
def test_resumen_saluda_segun_la_hora_de_bogota(hora, saludo):
    ahora = datetime(2026, 10, 27, hora, 30)                 # sin zona = hora de Bogotá
    assert estilo_jarvis("el día cerró plano.", "brief", ahora) == f"{saludo}, señor. El día cerró plano."
    assert estilo_jarvis("el día cerró plano.", "resumen", ahora) == f"{saludo}, señor. El día cerró plano."


def test_resumen_convierte_la_hora_a_bogota():
    # 12:30 UTC = 07:30 en Bogotá → buenos días (no buenas tardes)
    ahora = datetime(2026, 10, 27, 12, 30, tzinfo=UTC)
    assert estilo_jarvis("todo en orden.", "brief", ahora).startswith("Buenos días, señor.")
    # 00:30 UTC = 19:30 del día anterior en Bogotá → buenas noches
    ahora = datetime(2026, 10, 28, 0, 30, tzinfo=UTC)
    assert estilo_jarvis("todo en orden.", "resumen", ahora).startswith("Buenas noches, señor.")


def test_alerta_y_avisos():
    assert estilo_jarvis("El MNQ tocó el límite diario.", "alerta") == "Señor, un aviso. El MNQ tocó el límite diario."
    assert estilo_jarvis("El gestor relanzó dos bots.", "aviso") == "Señor, el gestor relanzó dos bots."
    assert estilo_jarvis("Orden enviada en MES.", "orden") == "Señor, orden enviada en MES."
    # nombres propios y siglas conservan la mayúscula
    assert estilo_jarvis("Hermes relanzó el gestor.", "aviso") == "Señor, Hermes relanzó el gestor."
    assert estilo_jarvis("MNQ abrió en largo.", "orden") == "Señor, MNQ abrió en largo."


def test_respuestas_sin_prefijo_y_sin_duplicar():
    assert estilo_jarvis("Le cuento: todo en orden.", "") == "Le cuento: todo en orden."
    assert estilo_jarvis("Le cuento: todo en orden.", None) == "Le cuento: todo en orden."
    # si ya trae el prefijo exacto que toca, sale igual (no se repite)
    assert estilo_jarvis("Señor, ya está.", "aviso") == "Señor, ya está."
    assert estilo_jarvis("Señor, un aviso. Ojo.", "alerta") == "Señor, un aviso. Ojo."
    ocho = datetime(2026, 10, 27, 8, 0)
    assert estilo_jarvis("Buenos días, señor. Listo.", "brief", ocho) == "Buenos días, señor. Listo."
    assert estilo_jarvis("   ", "alerta") == ""


def test_alerta_con_vocativo_suelto_lleva_un_aviso():
    # "Señor, …" sin "un aviso." → se quita el vocativo y se antepone el prefijo completo
    assert (estilo_jarvis("Señor, el MNQ tocó el límite diario.", "alerta")
            == "Señor, un aviso. El MNQ tocó el límite diario.")
    assert estilo_jarvis("señor, un aviso: ojo.", "alerta") == "Señor, un aviso. Ojo."
    # "Señora …" no es el vocativo: lleva el prefijo como cualquier texto
    assert estilo_jarvis("Señora Ana llamó.", "alerta") == "Señor, un aviso. Señora Ana llamó."
    assert estilo_jarvis("Señora Ana llamó.", "aviso") == "Señor, señora Ana llamó."


def test_resumen_corrige_el_saludo_segun_la_franja():
    ocho, dos, veinte = datetime(2026, 10, 27, 8, 0), datetime(2026, 10, 27, 14, 0), datetime(2026, 10, 27, 20, 0)
    # saludo de otra franja o sin ", señor." → se quita y se pone el de la hora de Bogotá
    assert estilo_jarvis("Buenas noches. Todo en orden.", "resumen", ocho) == "Buenos días, señor. Todo en orden."
    assert estilo_jarvis("Buenos días, todo en orden.", "brief", veinte) == "Buenas noches, señor. Todo en orden."
    assert estilo_jarvis("Buenos días, señor. Listo.", "brief", dos) == "Buenas tardes, señor. Listo."
    assert estilo_jarvis("Buenas tardes señor, el día cerró plano.", "resumen", ocho) == "Buenos días, señor. El día cerró plano."
    # el saludo correcto pero sin ", señor." también se completa
    assert estilo_jarvis("Buenos días. Todo en orden.", "brief", ocho) == "Buenos días, señor. Todo en orden."
    # un "Señor," suelto al principio no se duplica
    assert estilo_jarvis("Señor, el día cerró plano.", "brief", ocho) == "Buenos días, señor. El día cerró plano."
    # solo el saludo → solo el prefijo
    assert estilo_jarvis("Buenas noches, señor.", "brief", ocho) == "Buenos días, señor."


def test_tipo_sin_distinguir_mayusculas():
    ahora = datetime(2026, 10, 27, 8, 0)
    assert estilo_jarvis("todo bien.", "BRIEF", ahora) == "Buenos días, señor. Todo bien."
    assert estilo_jarvis("ojo.", "Alerta") == "Señor, un aviso. Ojo."
