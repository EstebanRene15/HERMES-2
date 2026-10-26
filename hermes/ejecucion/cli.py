"""
Hermes — ejecucion/cli.py
`hermes ejecutar`: arma el broker (MT5 o simulado) y corre el agente.

  hermes ejecutar --broker simulado --sintetico --modo tuberia --dias 2
  hermes ejecutar --broker simulado --replay datos/mes_1m.parquet --dias 3 --modo observar
  hermes ejecutar --broker mt5 --modo observar                 (en vivo, hasta Ctrl+C)
  hermes ejecutar --broker mt5 --modo tuberia --ciclos 390     (una sesión, 1 contrato en demo)

Si la cuenta MT5 no es demo, el adaptador se desconecta y el comando termina con
código 5. No hay flag para saltarse eso.
"""

from __future__ import annotations

import sys
from pathlib import Path

from ..config import Config
from ..core import data as D
from ..log import get
from .agente import construir
from .broker import BrokerError, BrokerMT5, BrokerSimulado, CuentaNoDemo

log = get("ejecutar")


def _broker_simulado(a, c: Config, contrato_spec, historia: int) -> BrokerSimulado:
    if a.sintetico:
        bars = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=max(a.dias + 30, 40), seed=11)))
        bars = bars[["open", "high", "low", "close", "volume"]]
    else:
        path = Path(a.replay) if a.replay else c.ruta("carpeta") / f"{a.contrato.lower()}_1m.parquet"
        if not path.exists() and path.suffix == ".parquet":
            path = path.with_suffix(".csv")
        exclus = D.leer_exclusiones(c.ruta("exclusiones"), path)
        bars = D.preparar(path, exclus, c.ruta("cache"), rth=(c.hermes["rth_inicio"], c.hermes["rth_fin"]))
        bars = bars[["open", "high", "low", "close", "volume"]]
    fechas = sorted(set(bars.index.date))
    if len(fechas) < a.dias + 1:
        raise SystemExit(f"El archivo tiene {len(fechas)} sesiones; se piden {a.dias} más historia")
    inicio = fechas[-a.dias]
    cursor = int((bars.index.date < inicio).sum()) - 1
    cursor = max(cursor, min(historia, len(bars) - 1) - 1)
    b = BrokerSimulado(bars, tick_size=contrato_spec.tick_size, point_value=contrato_spec.point_value,
                       slippage_ticks=float(c.costos["slippage_base"]), comision_rt=contrato_spec.round_turn_cost,
                       cursor=cursor, simbolo=a.contrato)
    return b


def main_ejecutar(a, c: Config) -> int:
    from ..core.prop_sim import contratos_desde_config

    demo = c.demo
    modo = a.modo or str(demo.get("modo_default", "observar"))
    tipo = a.broker or str(demo["broker"])
    specs = contratos_desde_config(c.contratos)
    if a.contrato not in specs:
        raise SystemExit(f"Contrato desconocido: {a.contrato}. Opciones: {list(specs)}")
    spec = specs[a.contrato]
    historia = int(a.historia or demo["barras_historia"])

    print(f"\n  HERMES ejecutar · modo {modo.upper()} · broker {tipo} · {a.estrategia}/{a.contrato}/{a.clasif}")
    print("  Solo cuentas demo. Nunca dinero real. Kill switch: crear state/KILL_SWITCH.\n")

    if tipo == "simulado":
        broker = _broker_simulado(a, c, spec, historia)
        ag = construir(c, broker, a.estrategia, a.contrato, modo, a.clasif, a.firma,
                       Path(a.corrida) if a.corrida else None, Path(a.journal) if a.journal else None,
                       barras_historia=historia, reloj=lambda: broker.ahora)
        r = ag.replay()
    else:
        broker = BrokerMT5(tz_broker=str(demo["tz_broker"]), magic=int(demo["magic"]),
                           desviacion_ticks=int(demo["desviacion_ticks"]), tick_size=spec.tick_size,
                           solo_demo=bool(demo["solo_demo"]))
        try:
            info = broker.conectar()
        except CuentaNoDemo as e:
            print(f"\n  ✗ {e}", file=sys.stderr)
            return 5
        except BrokerError as e:
            print(f"\n  ✗ {e}", file=sys.stderr)
            return 6
        print(f"  Cuenta {info.login} @ {info.servidor} · DEMO · balance {info.balance:,.2f} {info.moneda}\n")
        try:
            ag = construir(c, broker, a.estrategia, a.contrato, modo, a.clasif, a.firma,
                           Path(a.corrida) if a.corrida else None, Path(a.journal) if a.journal else None,
                           barras_historia=historia)
            r = ag.correr(intervalo_s=int(demo["intervalo_s"]), max_ciclos=a.ciclos)
        except CuentaNoDemo as e:
            print(f"\n  ✗ {e}", file=sys.stderr)
            return 5
        finally:
            broker.desconectar()

    print(f"\n  {r['texto']}")
    print(f"  ciclos {r['ciclos']} · órdenes {r['ordenes']} · señales bloqueadas {r['bloqueadas']} · journal {r['carpeta']}\n")
    return 0
