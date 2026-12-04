"""
Hermes — bots/graficos.py
Lo que cada bot muestra en su gráfico del MT5 (indicador `mt5/Indicators/Hermes/HermesBots.mq5`):

  MQL5/Files/Hermes/<bot>_niveles.csv   niveles de la estrategia: rango 09:30 y ventana de entrada (H18), señal,
                                        entrada, stop, objetivo y salida por tiempo (13:45 los días de FOMC)
  MQL5/Files/Hermes/<bot>_panel.txt     panel: modo, gestor, evidencia del backtest, Fase 4 y la lectura de los
                                        indicadores en la última barra cerrada

Los niveles salen del MISMO código de señales y del mismo simulador del bot (estrategias.py, backtest.py): el
gráfico no reimplementa la estrategia. Horas en hora del servidor (NY + 7 h), que es como las lee el MT5.
`instalar()` copia los fuentes MQL5 del repo al terminal y los compila con MetaEditor.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd

from ..config import RAIZ
from ..log import get
from ..multiactivo import datos as MD
from ..multiactivo import indicadores as I
from ..multiactivo.backtest import simular
from ..multiactivo.estrategias import senales

log = get("bots.graficos")
ET = MD.ET
COL = "America/Bogota"
FUENTES = RAIZ / "mt5"
FASE4 = RAIZ / "output" / "multiactivo" / "indicadores" / "mt5.json"
NOMBRES = {"F1": "EMA50", "F2": "EMA200", "F3": "SMA20d", "F4": "RSI>50", "F5": "RSI<70", "F6": "ADX>20", "F7": "MACD",
           "F8": "rango estrecho", "F9": "rango amplio", "F10": "VWAP"}


def srv(t) -> str:
    """Hora ET → texto de hora del servidor que entiende StringToTime del MT5."""
    t = pd.Timestamp(t).tz_convert(ET).tz_localize(None) + pd.Timedelta(hours=MD.DESFASE_SERVIDOR_H)
    return f"{t:%Y.%m.%d %H:%M}"


def _num(x, dec: int = 2) -> str:
    return "—" if x is None else f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------- niveles --
def niveles(df: pd.DataFrame, hipotesis: str, params: dict, dias: int = 10) -> list[tuple]:
    """Filas (tipo, t1, t2, p1, p2, texto) de los últimos `dias` días de barras cerradas."""
    if not len(df):
        return []
    filas: list[tuple] = []
    idx = df.index
    corte = pd.Timestamp(idx[-1].date(), tz=ET) - pd.Timedelta(days=dias)
    if hipotesis == "H18":
        orb = df[(idx.hour == 9) & (idx.minute == 30) & (idx >= corte)]
        for t, b in orb.iterrows():
            filas.append(("RANGO", srv(t), srv(t.normalize() + pd.Timedelta(hours=11, minutes=45)), b["high"], b["low"],
                          "rango 09:30 ET · ventana de ruptura hasta 11:45 ET"))
    ents = [e for e in senales(hipotesis, df, params) if idx[e.i] >= corte]
    ops = {o.entrada_t: o for o in simular(df, ents)}
    for e in ents:
        fin_plan = pd.Timestamp(e.salida) + pd.Timedelta(minutes=15)
        dtxt = "largo" if e.direccion > 0 else "corto"
        if e.i + 1 < len(df):
            t_ent, precio = idx[e.i + 1], float(df["open"].iloc[e.i + 1])
        else:                                                  # señal en la última barra: entra a la apertura siguiente
            t_ent, precio = idx[e.i] + pd.Timedelta(minutes=15), float(df["close"].iloc[e.i])
        riesgo = (precio - e.stop) * e.direccion
        obj = precio + e.direccion * e.rr * riesgo if e.rr and riesgo > 0 else None
        o = ops.get(str(t_ent))
        cerrada = o is not None and (o.motivo != "tiempo" or fin_plan <= idx[-1] + pd.Timedelta(minutes=15))
        t_fin = pd.Timestamp(o.salida_t) + pd.Timedelta(minutes=15) if cerrada else fin_plan
        res = (f" · simulado en barras: {o.motivo} {(o.salida - o.entrada) * o.direccion / o.riesgo_pts:+.2f} R sin costos"
               if cerrada else " · en curso")
        filas.append(("SENAL", srv(t_ent), srv(t_fin), precio, e.direccion, f"señal {dtxt} {e.hipotesis}{res}"))
        filas.append(("STOP", srv(t_ent), srv(t_fin), e.stop, 0, f"stop {dtxt}"))
        if obj is not None:
            filas.append(("OBJETIVO", srv(t_ent), srv(t_fin), obj, 0, f"objetivo {e.rr:g} R"))
        filas.append(("SALIDA", srv(fin_plan), srv(fin_plan), 0, 0, f"salida por tiempo {fin_plan:%H:%M} ET"))
    return filas


# ----------------------------------------------------------------- panel --
def _fase4(bot: str) -> dict:
    try:
        return json.loads(FASE4.read_text(encoding="utf-8"))["bots"].get(bot, {})
    except (OSError, ValueError, KeyError):
        return {}


def _marcas(ind: dict, filtros: list[str]) -> str:
    partes = []
    for k in filtros:
        largo, corto = ind.get("largo", {}).get(k), ind.get("corto", {}).get(k)
        if largo is None:
            continue
        partes.append(f"{NOMBRES[k]} L:{'sí' if largo else 'no'}" + ("" if corto is None else f" C:{'sí' if corto else 'no'}"))
    return " · ".join(partes)


def envolver(lineas: list[str], ancho: int = 60) -> list[str]:
    """El MT5 corta el texto de una etiqueta en 63 caracteres: parte por " · " y sangra la continuación."""
    out = []
    for linea in lineas:
        actual = ""
        for parte in linea.split(" · "):
            prueba = parte if not actual else f"{actual} · {parte}"
            if actual and len(prueba) > ancho:
                out.append(actual)
                actual = "  " + parte
            else:
                actual = prueba
        while len(actual) > ancho:                         # una sola parte más larga que el ancho
            out.append(actual[:ancho])
            actual = "  " + actual[ancho:]
        out.append(actual)
    return out


def panel(cfg, ind: dict | None, ctl: dict, abiertas: dict, filas: list[tuple], ahora: pd.Timestamp) -> list[str]:
    f4 = _fase4(cfg.id)
    esp = cfg.expectativa or {}
    nombre = MD.INSTRUMENTOS[cfg.instrumento].nombre
    L = [f"HERMES · {cfg.id} · {nombre} ({cfg.simbolo}) · {cfg.hipotesis} · modo {cfg.modo.upper()}"
         + (" (no es evidencia de ventaja)" if cfg.modo != "senal" else "")]
    estado = "PAUSADO" if ctl.get("pausado") or ctl.get("kill") or ctl.get("pausa_global") else "activo"
    pos = "; ".join(f"{'largo' if int(m['direccion']) > 0 else 'corto'} #{t} stop {m['stop']}" for t, m in abiertas.items()) or "ninguna"
    L.append(f"Gestor: {estado} · riesgo ×{ctl.get('multiplicador', 1.0):g} · posición: {pos}")
    if esp:
        L.append(f"Backtest {esp.get('desde', '')[:4]}–{esp.get('hasta', '')[:4]}: n {esp.get('n')} · R {_num(esp.get('exp_base'), 3)} base"
                 f" / {_num(esp.get('exp_estres'), 3)} estrés · p {_num(esp.get('p'), 2)}")
    if f4:
        mejor = f4.get("mejor")
        fm = f4.get("filtros", {}).get(mejor, {})
        veredicto = {"PASA": "PASA la puerta", "NO PASA": "no pasa el holdout"}.get(fm.get("holdout"),
                                                                                       "piloto sí, sin holdout" if fm.get("piloto") else "no pasa el piloto")
        L.append(f"Fase 4 (39 filtros): aplicado {f4.get('aplicado') or 'ninguno'} · mejor en exploración: "
                 f"{NOMBRES.get(mejor, mejor)} · R estrés {_num(fm.get('exp_estres'), 3)} · {veredicto}")
    if ind:
        t = pd.Timestamp(ind["barra_et"])
        L.append(f"Barra {t:%H:%M} ET ({t.tz_convert(COL):%H:%M} COL): RSI {_num(ind.get('rsi'), 1)} · ADX {_num(ind.get('adx'), 1)}"
                 f" · MACD {_num(ind.get('macd'), 4 if cfg.instrumento == 'EUR' else 2)} / señal {_num(ind.get('macd_senal'), 4 if cfg.instrumento == 'EUR' else 2)}")
        filtros = I.filtros_de(cfg.hipotesis)
        L.append("Filtros (L = largo, C = corto) · " + _marcas(ind, filtros))
    hoy = [f for f in filas if f[0] == "SENAL" and f[1][:10] == srv(ahora)[:10]]
    if hoy:
        s = hoy[-1]
        L.append(f"Hoy: {s[5]} · entrada {s[3]:.{5 if cfg.instrumento == 'EUR' else 2}f}")
    return L


# ---------------------------------------------------------- exportación --
class Exportador:
    """Escribe los archivos del gráfico solo si cambian. Nunca tumba al bot: los errores quedan en el log."""

    def __init__(self, mt5=None, carpeta: Path | None = None):
        self.carpeta = Path(carpeta) if carpeta else None
        self.mt5 = mt5
        self._ultimo: dict[str, str] = {}
        self._avisado = False

    def _dir(self) -> Path | None:
        if self.carpeta is None and self.mt5 is not None:
            info = self.mt5.terminal_info()
            if info is not None:
                self.carpeta = Path(info.data_path) / "MQL5" / "Files" / "Hermes"
        return self.carpeta

    def _escribir(self, nombre: str, texto: str, codificacion: str) -> None:
        if self._ultimo.get(nombre) == texto:
            return
        d = self._dir()
        if d is None:
            return
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (nombre + ".tmp")
        tmp.write_bytes(texto.encode(codificacion))
        tmp.replace(d / nombre)
        self._ultimo[nombre] = texto

    def exportar(self, cfg, df: pd.DataFrame, params: dict, ind: dict | None, ctl: dict, abiertas: dict,
                 ahora: pd.Timestamp) -> list[tuple]:
        try:
            filas = niveles(df, cfg.hipotesis, params)
            dec = 5 if cfg.instrumento == "EUR" else 2
            csv = "".join(f"{a};{b};{c};{p1:.{dec}f};{p2:.{dec}f};{txt}\r\n" for a, b, c, p1, p2, txt in filas)
            self._escribir(f"{cfg.id}_niveles.csv", csv, "cp1252")
            lineas = envolver(panel(cfg, ind, ctl, abiertas, filas, ahora))
            self._escribir(f"{cfg.id}_panel.txt", "\r\n".join(lineas) + "\r\n", "utf-16-le")
            return filas
        except Exception as e:  # noqa: BLE001 — el gráfico es secundario: el bot sigue operando
            if not self._avisado:
                log.warning(f"[{cfg.id}] no se pudo exportar al gráfico del MT5: {type(e).__name__}: {e}")
                self._avisado = True
            return []


# ------------------------------------------------------------ instalación --
def instalar(mt5) -> dict:
    """Copia mt5/ (Indicators, Scripts) al MQL5 del terminal y compila con MetaEditor. Devuelve el log por archivo."""
    info = mt5.terminal_info()
    destino = Path(info.data_path) / "MQL5"
    editor = Path(info.path) / "MetaEditor64.exe"
    out = {}
    for src in sorted(FUENTES.rglob("*.mq5")):
        rel = src.relative_to(FUENTES)
        dst = destino / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        logf = dst.with_suffix(".log")
        logf.unlink(missing_ok=True)
        # MetaEditor quiere las comillas después de los dos puntos (/compile:"ruta con espacios")
        subprocess.run(f'"{editor}" /compile:"{dst}" /log:"{logf}"', timeout=120, check=False)
        texto = logf.read_bytes().decode("utf-16", errors="replace") if logf.exists() else "sin log"
        out[str(rel)] = {"ex5": dst.with_suffix(".ex5").exists(), "resultado": [x for x in texto.splitlines() if "result" in x.lower()
                                                                                 or "error" in x.lower()][-3:]}
    return out
