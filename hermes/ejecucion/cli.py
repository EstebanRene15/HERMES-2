"""
Hermes — ejecucion/cli.py
`hermes ejecutar`: arma el broker (MT5 o simulado), elige la cartera y corre el agente.

  hermes ejecutar --broker mt5 --modo observar                     (cartera auto, hasta Ctrl+C)
  hermes ejecutar --broker mt5 --modo tuberia --ciclos 390          (una sesión)
  hermes ejecutar --broker mt5 --cartera "vwap_pullback:MNQ,opening_range:MES"
  hermes ejecutar --broker simulado --sintetico --modo tuberia --dias 2
  hermes ejecutar --broker simulado --replay datos/mes_1m.parquet --dias 3 --modo observar
  hermes ejecutar --ranking                                         (solo imprime la selección)

Al conectar se imprime si la cuenta es DEMO o REAL y si el Algo Trading del terminal
está activo. En cuál cuenta se opera lo decide Esteban.
"""

from __future__ import annotations

import sys
from pathlib import Path

from ..config import RAIZ, Config
from ..core import data as D
from ..log import get
from .agente import Agente, Cartera, construir
from .broker import BrokerError, BrokerMT5, BrokerSimulado
from .guardia import Guardia, Limites
from .journal import Journal
from .seleccion import leer_celdas, seleccionar, tabla

log = get("ejecutar")


def sesiones_activas(c: Config) -> list[str]:
    return [str(s) for s in (c.agente.get("sesiones") or {}).get("activas", ["ny"])]


def celdas_de_cartera(c: Config, spec_cartera: str | None, contratos=("MES", "MNQ"),
                      sesiones: list[str] | None = None) -> tuple[list[tuple], str]:
    """[(estrategia, contrato, clasif, params|None, corrida|None, sesion)], texto del ranking (si fue auto).

    v1.8: una selección por sesión activa (asia / londres / ny) con el mismo criterio de evidencia.
    """
    spec = spec_cartera or str(c.agente["cartera"]["estrategias"])
    sesiones = sesiones or sesiones_activas(c)
    if spec.strip().lower() == "auto":
        out, txts = [], []
        celdas = leer_celdas()
        for ses in sesiones:
            elegidas, ranking = seleccionar(celdas, tuple(contratos), sesion=ses)
            txts.append(tabla(ranking, elegidas, ses))
            if not elegidas:
                txts.append(f"  sesión {ses}: ninguna candidata → el agente no opera esa sesión (resultado válido)")
            for e in elegidas.values():
                corrida = Path(e.corrida)
                corrida = corrida if corrida.is_absolute() else RAIZ / corrida
                out.append((e.estrategia, e.contrato, e.clasif, e.params,
                            corrida if (corrida / "validaciones.json").exists() else None, ses))
        return out, "\n".join(txts)
    out = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        item, _, ses = item.partition("@")
        est, _, con = item.partition(":")
        out.append((est.strip(), (con or "MES").strip().upper(), "reglas", None, None, (ses or "ny").strip().lower()))
    return out, "cartera explícita: " + spec


def _broker_simulado(a, c: Config, contrato_spec, historia: int, contrato: str) -> BrokerSimulado:
    if a.sintetico:
        bars = D.añadir_indicadores(D.filtrar_rth(D.sintetico(n_dias=max(a.dias + 30, 40), seed=11)))
        bars = bars[["open", "high", "low", "close", "volume"]]
    else:
        path = Path(a.replay) if a.replay else c.ruta("carpeta") / f"{contrato.lower()}_1m.parquet"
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
    return BrokerSimulado(bars, tick_size=contrato_spec.tick_size, point_value=contrato_spec.point_value,
                          slippage_ticks=float(c.costos["slippage_base"]), comision_rt=contrato_spec.round_turn_cost,
                          balance_inicial=float(c.agente.get("balance_referencia", 100_000.0)),
                          cursor=cursor, simbolo=str(c.agente["simbolos"].get(contrato, contrato)))


def main_ejecutar(a, c: Config) -> int:
    from ..core.prop_sim import contratos_desde_config

    ag_cfg = c.agente
    modo = a.modo or str(ag_cfg.get("modo_default", "observar"))
    tipo = a.broker or str(ag_cfg["broker"])
    specs = contratos_desde_config(c.contratos)
    historia = int(a.historia or ag_cfg["barras_historia"])
    journal = Journal(Path(a.journal) if a.journal else None)
    guardia = Guardia(Limites.desde_config(ag_cfg))
    estado_path = Path(a.journal) / "estado.json" if a.journal else RAIZ / ag_cfg.get("estado", "output/agente/estado.json")

    corrida_cli = Path(a.corrida) if a.corrida else None
    if a.estrategia:   # celda única explícita (atajo)
        celdas, txt = [(a.estrategia, a.contrato, a.clasif, None, corrida_cli, "ny")], f"celda única: {a.estrategia}/{a.contrato}"
    else:
        celdas, txt = celdas_de_cartera(c, a.cartera, sesiones=(["ny"] if tipo == "simulado" else None))
        celdas = [(e, k, cl, p, corrida_cli or co, s) for e, k, cl, p, co, s in celdas]
    print(f"\n  HERMES ejecutar · modo {modo.upper()} · broker {tipo}")
    print("  " + txt.replace("\n", "\n  "))
    if not celdas:
        print("\n  ✗ No hay celdas candidatas: nada que operar (un resultado válido).", file=sys.stderr)
        return 2
    if a.ranking:
        return 0
    print("  Kill switch: state/KILL_SWITCH cierra todo y bloquea · Pausa: state/PAUSA no abre nuevas.\n")

    if tipo == "simulado":
        est, con, cla, params, corrida, _ses = celdas[0]
        if con not in specs:
            raise SystemExit(f"Contrato desconocido: {con}")
        broker = _broker_simulado(a, c, specs[con], historia, con)
        ag = construir(c, broker, est, con, modo, cla, a.firma, corrida,
                       barras_historia=historia, reloj=lambda: broker.ahora, guardia=guardia, journal=journal, params=params)
        cart = Cartera(broker, [ag], guardia, journal, estado_path, modo, reloj=lambda: broker.ahora)
        res = cart.replay()
    else:
        broker = BrokerMT5(tz_broker=str(ag_cfg["tz_broker"]), magic=int(ag_cfg["magic"]),
                           desviacion_ticks=int(ag_cfg["desviacion_ticks"]))
        try:
            info = broker.conectar()
        except BrokerError as e:
            print(f"\n  ✗ {e}", file=sys.stderr)
            return 6
        print(f"  Cuenta {info.login} @ {info.servidor} · {info.tipo} · balance {info.balance:,.2f} {info.moneda}"
              f" · Algo Trading {'ACTIVO' if info.algo_trading else 'APAGADO (las órdenes serán rechazadas)'}\n")
        try:
            agentes: list[Agente] = []
            for est, con, cla, params, corrida, ses in celdas:
                ag = construir(c, broker, est, con, modo, cla, a.firma, corrida,
                               barras_historia=historia, guardia=guardia, journal=journal, params=params, sesion=ses)
                sp = broker.especificacion(ag.ca.simbolo_broker)
                print(f"  {ag.nombre}: '{sp.descripcion}' · {sp.valor_punto_lote:g} USD/pt/lote · vol {sp.vol_min:g}..{sp.vol_max:g} paso {sp.vol_step:g}"
                      f" · {'OPERABLE' if sp.operable else 'NO OPERABLE en este broker'}")
                agentes.append(ag)
            cart = Cartera(broker, agentes, guardia, journal, estado_path, modo)
            res = cart.correr(intervalo_s=int(ag_cfg["intervalo_s"]), max_ciclos=a.ciclos)
        finally:
            broker.desconectar()

    for r in res:
        print(f"\n  {r['texto']}")
        print(f"  ciclos {r['ciclos']} · órdenes {r['ordenes']} · señales bloqueadas {r['bloqueadas']} · journal {r['carpeta']}")
    print()
    return 0
