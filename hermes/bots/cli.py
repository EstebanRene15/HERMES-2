"""
Hermes — bots/cli.py
  hermes multiactivo --datos | --mapas | --backtest | --diario    investigación Fase 2 (4 instrumentos)
  hermes multiactivo --noticias                                   Fase 3: noticias alto/medio (estudio, mapas, H23–H27)
  hermes multiactivo --indicadores                                Fase 4: filtros de indicadores sobre los 4 bots (H28–H37)
  hermes bots                                                     lista de bots configurados y su evidencia
  hermes graficos [--sin-compilar]                                indicador Hermes en los 4 gráficos del MT5 (niveles y Fase 4)
  hermes bot --id nq_orb                                          un bot (proceso conectado al MT5)
  hermes gestor                                                   Hermes gestiona los bots (los lanza y los vigila)
  hermes bitacora --verificar | --informe [FECHA] | --ultimas N   bitácora auditable
  hermes bitacora --operaciones [--rehacer]                       bitácora de operaciones (output/bitacora/operaciones/)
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
    p.add_argument("--noticias", action="store_true",
                   help="Fase 3: estudio de eventos alto/medio, mapas y pruebas pre-registradas H23–H27")
    p.add_argument("--indicadores", action="store_true",
                   help="Fase 4: filtros de indicadores pre-registrados H28–H37 sobre las señales de los 4 bots")
    sub.add_parser("bots", help="Lista los bots configurados ([bots] en hermes.toml) con su evidencia de backtest")
    p = sub.add_parser("graficos", help="Instala y compila el indicador y el script de Hermes en el MT5 y escribe los niveles "
                                        "y paneles de los 4 bots (después: doble clic en Scripts > Hermes > HermesGraficos)")
    p.add_argument("--sin-compilar", action="store_true", help="solo escribe niveles y paneles")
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
    p.add_argument("--operaciones", action="store_true",
                   help="bitácora de operaciones: una fila por posición (deals del MT5 + señal + réplica del backtest + M1)")
    p.add_argument("--rehacer", action="store_true", help="con --operaciones: recalcula todas las filas, no solo las nuevas")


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
        if a.noticias:
            from ..multiactivo import noticias
            r = noticias.correr()
            print(f"fase 3: estudio en {r['estudio']} · candidatas {len(r['pruebas']['candidatas'])} · "
                  "output/multiactivo/noticias/resumen.md")
        if a.indicadores:
            from ..multiactivo import indicadores
            r = indicadores.correr()
            print(f"fase 4: {r['variantes']} variantes · candidatas {len(r['candidatas'])} · aplicar {r['aplicar'] or 'nada'} · "
                  "output/multiactivo/indicadores/resumen.md")
        return 0
    if a.cmd == "bots":
        for b in _bots(c):
            e = b.expectativa or {}
            print(f"  {b.id:<10} magic {b.magic} · {b.nombre} · modo {b.modo} · riesgo {b.riesgo_usd:g} USD · "
                  f"backtest n={e.get('n')} exp={e.get('exp_base')} estrés={e.get('exp_estres')} p={e.get('p')}")
        return 0
    if a.cmd == "graficos":
        import types

        import MetaTrader5 as mt5
        import pandas as pd

        from ..multiactivo import indicadores as IND
        from .bot import Bot
        from .graficos import instalar
        if not mt5.initialize():
            print(f"  ✗ MT5 no inicializa: {mt5.last_error()}", file=sys.stderr)
            return 2
        if not a.sin_compilar:
            for f, r in instalar(mt5).items():
                print(f"  {'✓' if r['ex5'] else '✗'} {f}: {' '.join(r['resultado'])}")
        for cfg in _bots(c):
            b = Bot(cfg, types.SimpleNamespace(mt5=mt5))
            ahora = pd.Timestamp.now(tz="America/New_York")
            df = b._barras_cerradas(ahora)
            b.indicadores = IND.estado_vivo(df, cfg.hipotesis)
            filas = b.grafico.exportar(cfg, df, b.params(), b.indicadores, b.control(), b.abiertas, ahora)
            print(f"  {cfg.id}: {len(filas)} niveles y panel en MQL5/Files/Hermes/")
        print("  En el MT5: Navegador > Scripts > Hermes > HermesGraficos (doble clic) prepara los 4 gráficos.")
        return 0
    if a.cmd == "bot":
        from ..ejecucion.broker import BrokerMT5
        from .bot import Bot
        b = next((x for x in _bots(c) if x.id == a.id), None)
        if b is None:
            print(f"  ✗ bot desconocido: {a.id}", file=sys.stderr)
            return 2
        from ..multiactivo.datos import DESFASE_SERVIDOR_H
        # reloj del servidor conocido (NY + 7 h), el mismo que usan la bitácora y el gestor: medirlo con el último tick
        # fallaba con el mercado cerrado (Etc/GMT+36, 2026-11-08) y no sigue el cambio de hora con el bot corriendo
        br = BrokerMT5(tz_broker=f"NY+{DESFASE_SERVIDOR_H}", magic=b.magic, desviacion_ticks=int(c.agente["desviacion_ticks"]))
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
        Gestor(bots, reglas, cerebro=cb if cb.activo else None, lanzar_bots=not a.sin_lanzar,
               bitacora_operaciones=True).correr(max_ciclos=a.ciclos)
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
        if a.operaciones:
            from .operaciones import sincronizar
            r = sincronizar(bit=bit, bots=_bots(c), rehacer=a.rehacer)
            print(f"  bitácora de operaciones: {r['total']} cerradas ({r['nuevas']} nuevas), {r['abiertas']} abiertas, "
                  f"{r['senales']} señales · {r['carpeta']}")
        return 0
    return None


