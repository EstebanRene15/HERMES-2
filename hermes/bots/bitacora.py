"""
Hermes — bots/bitacora.py
Bitácora auditable de los bots y de Hermes como gestor.

  - Un solo archivo de solo-anexar: output/bitacora/bitacora.jsonl. Cada entrada lleva número de secuencia,
    hora ET y Colombia, tipo, actor (bot o hermes), datos, y el SHA-256 de la entrada anterior: editar o borrar
    una línea rompe la cadena y `verificar()` lo detecta (`hermes bitacora --verificar`).
  - Varios procesos (cada bot y el gestor) escriben a la vez: bloqueo de archivo entre procesos.
  - Informe diario por día operativo (18:00→18:00 ET): output/bitacora/<fecha>/informe.md y operaciones.csv,
    con métricas por bot frente a lo que el backtest esperaba.

Tipos de entrada: arranque, senal, senal_bloqueada, orden, orden_rechazada, cierre_pedido, trade_cerrado,
decision (de Hermes), leccion, control, alerta, error, estado_cuenta, informe.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from pathlib import Path

import pandas as pd

from ..config import RAIZ

ET = "America/New_York"
COL = "America/Bogota"
GENESIS = "0" * 64


def _canon(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


@contextlib.contextmanager
def _bloqueo(path: Path, espera_s: float = 15.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT)
    t0 = time.monotonic()
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() - t0 > espera_s:
                    raise TimeoutError(f"bitácora bloqueada más de {espera_s}s: {path}") from None
                time.sleep(0.05)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, 0)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        os.close(fd)


def _ultima_linea(p: Path) -> str | None:
    if not p.exists() or p.stat().st_size == 0:
        return None
    with open(p, "rb") as f:
        f.seek(0, 2)
        tam = f.tell()
        bloque = min(tam, 65536)
        f.seek(tam - bloque)
        lineas = f.read().splitlines()
    for ln in reversed(lineas):
        if ln.strip():
            return ln.decode("utf-8")
    return None


class Bitacora:
    def __init__(self, raiz: Path | None = None, reloj=None):
        self.raiz = Path(raiz) if raiz else RAIZ / "output" / "bitacora"
        self.archivo = self.raiz / "bitacora.jsonl"
        self.lock = self.raiz / ".bloqueo"
        self.reloj = reloj or (lambda: pd.Timestamp.now(tz=ET))

    # ------------------------------------------------------------ escribir --
    def registrar(self, tipo: str, actor: str, **datos) -> dict:
        ahora = pd.Timestamp(self.reloj())
        with _bloqueo(self.lock):
            ult = _ultima_linea(self.archivo)
            prev = json.loads(ult) if ult else None
            ent = {"seq": (prev["seq"] + 1) if prev else 1,
                   "ts_et": ahora.tz_convert(ET).isoformat(timespec="seconds"),
                   "ts_col": ahora.tz_convert(COL).isoformat(timespec="seconds"),
                   "tipo": tipo, "actor": actor, "datos": json.loads(_canon(datos)),
                   "prev": prev["hash"] if prev else GENESIS}
            ent["hash"] = hashlib.sha256(_canon(ent).encode("utf-8")).hexdigest()
            self.raiz.mkdir(parents=True, exist_ok=True)
            with open(self.archivo, "a", encoding="utf-8", newline="\n") as f:
                f.write(_canon(ent) + "\n")
        return ent

    # --------------------------------------------------------------- leer --
    def leer(self, desde_seq: int = 0, tipo: str | None = None, actor: str | None = None) -> list[dict]:
        if not self.archivo.exists():
            return []
        out = []
        with open(self.archivo, encoding="utf-8") as f:
            for ln in f:
                if not ln.strip():
                    continue
                e = json.loads(ln)
                if e["seq"] <= desde_seq or (tipo and e["tipo"] != tipo) or (actor and e["actor"] != actor):
                    continue
                out.append(e)
        return out

    def verificar(self) -> tuple[bool, int, str]:
        """(ok, entradas, mensaje). Recalcula toda la cadena de hashes."""
        if not self.archivo.exists():
            return True, 0, "bitácora vacía"
        prev, n = GENESIS, 0
        with open(self.archivo, encoding="utf-8") as f:
            for i, ln in enumerate(f, 1):
                if not ln.strip():
                    continue
                e = json.loads(ln)
                h = e.pop("hash", None)
                if e.get("prev") != prev:
                    return False, n, f"línea {i} (seq {e.get('seq')}): no encadena con la anterior"
                if hashlib.sha256(_canon(e).encode("utf-8")).hexdigest() != h:
                    return False, n, f"línea {i} (seq {e.get('seq')}): contenido alterado"
                if e.get("seq") != n + 1:
                    return False, n, f"línea {i}: secuencia {e.get('seq')} esperada {n + 1}"
                prev, n = h, n + 1
        return True, n, f"cadena íntegra: {n} entradas, último hash {prev[:16]}…"

    # ------------------------------------------------------------ informes --
    def trades(self, fecha: str | None = None) -> pd.DataFrame:
        filas = [e["datos"] | {"seq": e["seq"], "bot": e["actor"], "registrado_et": e["ts_et"]} for e in self.leer(tipo="trade_cerrado")]
        df = pd.DataFrame(filas)
        if fecha and not df.empty:
            df = df[df["dia_operativo"] == fecha]
        return df

    def informe_diario(self, fecha: str, expectativas: dict | None = None, cuenta: dict | None = None) -> Path:
        carpeta = self.raiz / fecha
        carpeta.mkdir(parents=True, exist_ok=True)
        tr = self.trades(fecha)
        ok, n, msg = self.verificar()
        lin = [f"# Bitácora Hermes · día operativo {fecha} (18:00 ET del día anterior → 18:00 ET)", "",
               f"Integridad: {'OK' if ok else 'ROTA'} · {msg}", ""]
        if cuenta:
            lin += ["## Cuenta", "", f"Login {cuenta.get('login')} @ {cuenta.get('servidor')} · {cuenta.get('tipo')} · "
                    f"balance {cuenta.get('balance', 0):,.2f} · equity {cuenta.get('equity', 0):,.2f} {cuenta.get('moneda', '')}", ""]
        lin += ["## Por bot", "", "| Bot | Ops | Ganadoras | PnL USD | R total | R medio | R esperado (backtest base) | Slippage medio (pts) |",
                "|---|---|---|---|---|---|---|---|"]
        if not tr.empty:
            tr.to_csv(carpeta / "operaciones.csv", index=False)
            for bot, g in tr.groupby("bot"):
                esp = (expectativas or {}).get(bot, {}).get("exp_base")
                lin.append(f"| {bot} | {len(g)} | {(g['pnl_usd'] > 0).sum()} | {g['pnl_usd'].sum():+.2f} | {g['r'].sum():+.2f} | "
                           f"{g['r'].mean():+.3f} | {'n/d' if esp is None else f'{esp:+.3f}'} | "
                           f"{g['slippage_pts'].dropna().mean() if g['slippage_pts'].notna().any() else float('nan'):.3f} |")
            lin += ["", f"Total del día: {len(tr)} operaciones · {tr['pnl_usd'].sum():+.2f} USD · {tr['r'].sum():+.2f} R", ""]
        else:
            lin += ["| (sin operaciones) | 0 | 0 | 0 | 0 | — | — | — |", ""]
        dec = [e for e in self.leer(tipo="decision") if _dia(e) == fecha]
        lec = [e for e in self.leer(tipo="leccion") if _dia(e) == fecha]
        lin += ["## Decisiones de Hermes", ""] + ([f"- {e['ts_et'][11:16]} ET · {e['datos'].get('bot', 'cuenta')}: "
                                                   f"{e['datos'].get('accion')} — {e['datos'].get('razon', '')}" for e in dec] or ["- ninguna"])
        lin += ["", "## Lecciones", ""] + ([f"- {e['ts_et'][11:16]} ET · {e['datos'].get('bot', '')}: {e['datos'].get('texto', '')}" for e in lec] or ["- ninguna"])
        lin += ["", "Modo tubería: estos resultados miden la ejecución y la gestión; no son evidencia de ventaja estadística (regla 9)."]
        p = carpeta / "informe.md"
        p.write_text("\n".join(lin) + "\n", encoding="utf-8")
        return p


def _dia(e: dict) -> str:
    return f"{pd.Timestamp(e['ts_et']) + pd.Timedelta(hours=6):%Y-%m-%d}"
