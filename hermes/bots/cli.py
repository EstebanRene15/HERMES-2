"""
Hermes — bots/cli.py
  hermes multiactivo --datos | --mapas | --backtest | --diario    investigación Fase 2 (4 instrumentos)
  hermes bots                                                     lista de bots configurados y su evidencia
  hermes bot --id nq_orb                                          un bot (proceso conectado al MT5)
  hermes gestor                                                   Hermes gestiona los bots (los lanza y los vigila)
  hermes bitacora --verificar | --informe [FECHA] | --ultimas N   bitácora auditable
"""

from __future__ import annotations

import json
import sys


def registrar(sub) -> None:
    p = sub.add_parser("multiactivo", help="Fase 2: datos M15 del broker, mapas de calor por sesión y backtests pre-registrados (NQ, ES, XAU, EUR)")
    p.add_argument("--datos", action="store_true", help="descarga M15 y H1 del MT5 (gratis, solo lectura)")
    p.add_argument("--mapas", action="store_true", help="mapas de calor de movimientos grandes (solo exploración)")
    p.add_argument("--backtest", action="store_true", help="ronda 1: H16–H20 en 15 min")
    p.add_argument("--diario", action="store_true", help="ronda 2: H21–H22 en horizonte diario")
    sub.add_parser("bots", help="Lista los bots configurados ([bots] en hermes.toml) con su evidencia de backtest")
    p = sub.add_parser("bot", help="Corre un bot (proceso conectado al MT5); normalmente lo lanza `hermes gestor`")
    p.add_argument("--id", required=True)
    p.add_argument("--ciclos", type=int, default=None)
    p = sub.add_parser("gestor", help="Hermes como gestor: lanza y vigila los bots, aplica límites, razona con Claude, bitácora")
    p.add_argument("--sin-lanzar", action="store_true", help="no lanza bots (solo vigila los que ya corren)")
    p.add_argument("--ciclos", type=int, default=None)
    p = sub.add_parser("app", help="Abre Hermes como aplicación: levanta la interfaz (que arranca el gestor y los bots si no corren) y abre el orbe")
    p.add_argument("--sin-orbe", action="store_true", help="solo la interfaz (el orbe ya está abierto)")
    p = sub.add_parser("bitacora", help="Bitácora auditable: verificar la cadena de hashes, informe diario, últimas entradas")
    p.add_argument("--verificar", action="store_true")
    p.add_argument("--informe", nargs="?", const="hoy", default=None, help="día operativo YYYY-MM-DD (por defecto hoy)")
    p.add_argument("--ultimas", type=int, default=None)


def _bots(c):
    from .gestor import bots_desde_config, expectativas_backtest
    return bots_desde_config(c, expectativas_backtest(c))


def despachar(a, c) -> int | None:
    if a.cmd == "multiactivo":
        from ..multiactivo import backtest, datos, diario, mapas
        if a.datos:
            datos.actualizar_todo()
            print(diario.descargar_h1())
        if a.mapas:
            print(f"mapas: {mapas.correr()}")
        if a.backtest:
            r = backtest.correr()
            print(f"ronda 1: {r['variantes']} variantes · candidatas {len(r['candidatas'])} · output/multiactivo/fase2/")
        if a.diario:
            r = diario.correr()
            print(f"ronda 2: {r['variantes']} variantes · candidatas {len(r['candidatas'])} · output/multiactivo/fase2_diario/")
        return 0
    if a.cmd == "bots":
        for b in _bots(c):
            e = b.expectativa or {}
            print(f"  {b.id:<10} magic {b.magic} · {b.nombre} · modo {b.modo} · riesgo {b.riesgo_usd:g} USD · "
                  f"backtest n={e.get('n')} exp={e.get('exp_base')} estrés={e.get('exp_estres')} p={e.get('p')}")
        return 0
    if a.cmd == "bot":
        from ..ejecucion.broker import BrokerMT5
        from .bot import Bot
        b = next((x for x in _bots(c) if x.id == a.id), None)
        if b is None:
            print(f"  ✗ bot desconocido: {a.id}", file=sys.stderr)
            return 2
        br = BrokerMT5(tz_broker=str(c.agente["tz_broker"]), magic=b.magic, desviacion_ticks=int(c.agente["desviacion_ticks"]))
        info = br.conectar()
        print(f"  bot {b.id} · {b.nombre} · cuenta {info.login} {info.tipo} · Algo Trading {'ON' if info.algo_trading else 'OFF'}")
        Bot(b, br).correr(max_ciclos=a.ciclos)
        return 0
    if a.cmd == "gestor":
        from ..ejecucion.cerebro import cerebro_desde_config
        from .gestor import Gestor, ReglasGestor
        lim = c.agente["limites"]
        g = c.raw.get("gestor", {})
        reglas = ReglasGestor(max_perdida_diaria_usd=float(lim["max_perdida_diaria_usd"]),
                              piso_cuenta=float(c.agente["balance_referencia"]) - float(lim["max_perdida_total_usd"]),
                              **{k: g[k] for k in ("racha_pausa", "r_dia_pausa", "n_reducir", "n_pausar", "latido_max_s",
                                                   "revision_cada_min", "max_relanzamientos_hora") if k in g})
        cb = cerebro_desde_config(c)
        bots = _bots(c)
        print(f"  HERMES gestor · {len(bots)} bots: " + ", ".join(b.id for b in bots))
        Gestor(bots, reglas, cerebro=cb if cb.activo else None, lanzar_bots=not a.sin_lanzar).correr(max_ciclos=a.ciclos)
        return 0
    if a.cmd == "app":
        from ..app import main
        return main(c, sin_orbe=a.sin_orbe)
    if a.cmd == "bitacora":
        from .bitacora import Bitacora
        from .bot import dia_operativo
        bit = Bitacora()
        if a.verificar:
            ok, n, msg = bit.verificar()
            print(("  ✓ " if ok else "  ✗ ") + msg)
            if not ok:
                return 5
        if a.informe:
            import pandas as pd
            dia = dia_operativo(pd.Timestamp.now(tz="America/New_York")) if a.informe == "hoy" else a.informe
            esp = {b.id: b.expectativa for b in _bots(c)}
            print(f"  informe: {bit.informe_diario(dia, esp)}")
        if a.ultimas:
            for e in bit.leer()[-a.ultimas:]:
                print(f"  #{e['seq']} {e['ts_et'][:16]} {e['actor']:<10} {e['tipo']:<16} {json.dumps(e['datos'], ensure_ascii=False)[:160]}")
        return 0
    return None


