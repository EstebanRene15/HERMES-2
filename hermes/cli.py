"""
Hermes — hermes/cli.py
CLI única:  hermes datos | validar | fase1 | explorar | analizar | calibrar | senal | reporte | ejecutar | interfaz | orbe

Hermes investiga y, desde v1.4, ejecuta vía MT5 (`hermes ejecutar`). En qué cuenta
(demo o real) lo decide Esteban (rules-changed 2026-10-26). Gastar créditos de
Databento cuenta como compra y requiere --confirmar con un --tope autorizado (regla 2).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .config import RAIZ, cfg
from .log import configurar


def _p_datos(sub):
    p = sub.add_parser("datos", help="Vista previa de costo (gratis) o descarga de Databento (--confirmar)")
    p.add_argument("--simbolos", nargs="+", default=["MES", "MNQ"])
    p.add_argument("--desde", default="2010-06-07")
    p.add_argument("--hasta", default=None)
    p.add_argument("--confirmar", action="store_true", help="Descarga real. Gasta créditos. Requiere autorización.")
    p.add_argument("--tope", type=float, default=None, help="Tope de gasto autorizado (USD). Aborta si se supera.")


def _p_validar(sub):
    p = sub.add_parser("validar", help="Valida archivos de barras y escribe datos/VALIDACION.md + exclusiones.json")
    p.add_argument("archivos", nargs="+")
    p.add_argument("--sin-escribir", action="store_true")
    p.add_argument("--sin-databento", action="store_true", help="No consultar días degradados (no requiere key)")


def _p_fase1(sub):
    p = sub.add_parser("fase1", help="Matriz completa de Fase 1 (contratos × clasificadores × escenarios × estrategias)")
    p.add_argument("--mes", required=True, help="Archivo valorado con specs de MES (mes_1m o es_1m)")
    p.add_argument("--mnq", required=True, help="Archivo valorado con specs de MNQ (mnq_1m o nq_1m)")
    p.add_argument("--out", default=str(RAIZ / "output" / "fase1"))
    p.add_argument("--estrategias", nargs="+", default=None, help="Subconjunto (default: todas las de la config)")
    p.add_argument("--contratos", type=int, default=None)
    p.add_argument("--dias-is", type=int, default=None)
    p.add_argument("--dias-oos", type=int, default=None)
    p.add_argument("--paths", type=int, default=None)
    p.add_argument("--horizonte", type=int, default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--desde", default=None, help="Primer día OOS (las dias_is sesiones previas son IS de calentamiento)")
    p.add_argument("--hasta", default=None, help="Última sesión incluida")
    p.add_argument("--sesion", default=None, choices=["ny", "londres", "asia"],
                   help="Fase 1d: sesión de Globex con el reloj desplazado a 09:30 (default: ny = RTH)")
    p.add_argument("--rapido", action="store_true", help="Omite GMM (para pruebas)")
    p.add_argument("--no-vigente", action="store_true", help="No apuntar output/vigente.json a esta corrida")
    p.add_argument("--sin-cache", action="store_true")


def _p_explorar(sub):
    p = sub.add_parser("explorar", help="Fase 1b: mapa de anomalías sobre el tramo de exploración (sin veredictos)")
    p.add_argument("--mes", required=True)
    p.add_argument("--mnq", required=True)
    from .exploracion import HASTA_EXPLORACION
    p.add_argument("--hasta", default=HASTA_EXPLORACION, help="Último día del tramo de exploración (pre-registrado)")
    p.add_argument("--forzar-holdout", action="store_true",
                   help="Permite --hasta posterior a 2022-12-30 (invade la confirmación; registrar en edge-log)")
    p.add_argument("--out", default=str(RAIZ / "output" / "exploracion"))
    p.add_argument("--hf", action="store_true",
                   help="Fase 1c: continuación/reversión a 1-5 min condicionada, neta de costos (72 pruebas; salida output/exploracion_hf)")


def _p_analizar(sub):
    p = sub.add_parser("analizar", help="Gráficos PNG desde output/ (exploración y fase1); ningún número nace acá")
    p.add_argument("--exploracion", default=str(RAIZ / "output" / "exploracion"))
    p.add_argument("--fase1", default=None, help="Carpeta de corrida fase1 (default: la vigente)")
    p.add_argument("--out", default=str(RAIZ / "output" / "graficos"))


def _p_calibrar(sub):
    p = sub.add_parser("calibrar", help="Pruebas del pipeline: nulo, control positivo, potencia")
    p.add_argument("modo", choices=["nulo", "positivo", "potencia"])
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.add_argument("--dias", type=int, default=1300)
    p.add_argument("--sin-costos", action="store_true")
    p.add_argument("--drift", default="0.08,0.15", help="positivo: drift_mult separados por coma")
    p.add_argument("--out", default=None)


def _p_senal(sub):
    p = sub.add_parser("senal", help="Señales operativas con sizing y estado de la puerta (NO ejecuta nada)")
    p.add_argument("--csv", help="Archivo de barras (default: datos/<contrato>_1m.parquet)")
    p.add_argument("--sintetico", action="store_true")
    p.add_argument("--dias", type=int, default=60)
    p.add_argument("--estrategia", default="opening_range")
    p.add_argument("--contrato", default="MES")
    p.add_argument("--clasif", default="reglas", choices=["reglas", "gmm", "ninguno"])
    p.add_argument("--firma", default="apex_50k_intraday")
    p.add_argument("--balance", type=float, default=50000)
    p.add_argument("--piso", type=float, default=None)
    p.add_argument("--pnl-dia", type=float, default=0.0)
    p.add_argument("--ops-dia", type=int, default=0)
    p.add_argument("--riesgo-max", type=float, default=150.0)
    p.add_argument("--ultimas", type=int, default=1)
    p.add_argument("--corrida", default=None, help="Carpeta de output con validaciones.json (default: la vigente)")
    p.add_argument("--json", action="store_true")


def _p_reporte(sub):
    p = sub.add_parser("reporte", help="Genera REPORTE_FASE1.md desde output/ (cada número sale de un archivo)")
    p.add_argument("--micro", default=None, help="Carpeta de la corrida micro (default: la vigente)")
    p.add_argument("--largo", default=None, help="Carpeta de la corrida de historia larga (opcional)")
    p.add_argument("--tramo", nargs="+", default=None, help="Carpetas de corridas con tramo (pilotos/confirmaciones de rondas ≥ 3, opcional)")
    p.add_argument("--out", default=str(RAIZ / "REPORTE_FASE1.md"))


def _p_ejecutar(sub):
    p = sub.add_parser("ejecutar", help="Agente de ejecución: ciclo por barra con guardia y vigilante (MT5 o simulado)")
    p.add_argument("--cartera", default=None,
                   help='"auto" (celdas con mejor evidencia archivada) o lista "estrategia:CONTRATO,..." (default: [agente.cartera] de la config)')
    p.add_argument("--ranking", action="store_true", help="Solo imprime la selección de celdas y termina")
    p.add_argument("--estrategia", default=None, help="Atajo: una sola celda explícita (ignora --cartera)")
    p.add_argument("--contrato", default="MES")
    p.add_argument("--clasif", default="reglas", choices=["reglas", "gmm", "ninguno"])
    p.add_argument("--modo", default=None, choices=["observar", "senal", "tuberia"],
                   help="observar: nunca envía · senal: solo celdas con PASA archivado · tuberia: tamaño fijo, 1 contrato (no es edge)")
    p.add_argument("--broker", default=None, choices=["mt5", "simulado"], help="default: [agente].broker de la config")
    p.add_argument("--replay", default=None, help="simulado: archivo de barras (parquet/csv) a reproducir")
    p.add_argument("--sintetico", action="store_true", help="simulado: barras sintéticas (solo para probar la tubería)")
    p.add_argument("--dias", type=int, default=3, help="simulado: sesiones a reproducir (las últimas del archivo)")
    p.add_argument("--ciclos", type=int, default=None, help="mt5: número de ciclos (default: hasta Ctrl+C)")
    p.add_argument("--historia", type=int, default=None, help="barras cerradas que se piden al broker por ciclo")
    p.add_argument("--firma", default="apex_50k_intraday")
    p.add_argument("--corrida", default=None, help="Carpeta de output con validaciones.json (default: la vigente)")
    p.add_argument("--journal", default=None, help="Carpeta raíz del journal (default: output/agente)")


def _p_orbe(sub):
    p = sub.add_parser("orbe", help="Lo mismo que `hermes app`: levanta la interfaz (si no responde) y abre el orbe (orbe/HermesOrbe.exe)")
    p.add_argument("--sin-orbe", action="store_true", help="solo la interfaz (el orbe ya está abierto)")
    p.add_argument("--modo", default=None, choices=["observar", "senal", "tuberia"], help="sin efecto desde v2.0 (compatibilidad)")
    p.add_argument("--cartera", default=None, help="sin efecto desde v2.0 (compatibilidad)")


def _p_interfaz(sub):
    p = sub.add_parser("interfaz", help="El agente del orbe: servidor local 127.0.0.1:8791 con conversación (Claude Code), voz, "
                                        "micrófono, avisos, menú, permisos e hibernación (log en output/agente/interfaz.log)")
    p.add_argument("--puerto", type=int, default=None, help="default: [interfaz].puerto de la config (8791)")
    p.add_argument("--sin-saludo", action="store_true", help="no saluda al arrancar")


def _p_sesiones(sub):
    p = sub.add_parser("sesiones", help="Fase 1d: mapa de calor del movimiento por sesión de Globex (descriptivo, exploración ≤ 2022-12-30)")
    p.add_argument("--mes", required=True)
    p.add_argument("--mnq", required=True)
    from .exploracion import HASTA_EXPLORACION
    p.add_argument("--hasta", default=HASTA_EXPLORACION)
    p.add_argument("--out", default=str(RAIZ / "output" / "sesiones"))


def _p_mejorar(sub):
    p = sub.add_parser("mejorar", help="Bucle de auto-mejora: auditoría de tubería, reselección, mutaciones pre-registradas (piloto ≤ 2022-12-30), informe")
    p.add_argument("--bucle", action="store_true", help="Repite cada día a --hora (ET); sin esto corre un ciclo y termina")
    p.add_argument("--hora", default="17:30")
    p.add_argument("--max-variantes", type=int, default=24, help="Tope de variantes nuevas por ciclo (acota la búsqueda múltiple)")
    p.add_argument("--sin-pilotos", action="store_true", help="Solo auditoría, reselección e informe; no corre backtests")
    p.add_argument("--out", default=None)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="hermes", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"hermes {__version__}")
    ap.add_argument("--log", default=None, help="Archivo de log adicional")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for f in (_p_datos, _p_validar, _p_fase1, _p_explorar, _p_analizar, _p_calibrar, _p_senal, _p_reporte, _p_ejecutar, _p_orbe,
              _p_interfaz, _p_sesiones, _p_mejorar):
        f(sub)
    from .bots.cli import registrar as _p_bots
    _p_bots(sub)
    a = ap.parse_args(argv)
    # Windows con stdout redirigido usa cp1252: los símbolos (→, ≥, ✗) romperían el comando al final
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            try:
                flujo.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    archivo_log = Path(a.log) if a.log else None
    if a.cmd == "interfaz" and archivo_log is None and os.environ.get("HERMES_INTERFAZ_LOG") != "stdout":
        archivo_log = RAIZ / "output" / "agente" / "interfaz.log"      # la app ya manda stdout a ese log (sin duplicar)
    configurar(archivo=archivo_log)
    c = cfg()

    try:
        from .bots.cli import despachar
        r = despachar(a, c)
        if r is not None:
            return r
        if a.cmd == "datos":
            from .datos import descargar
            return descargar(a.simbolos, a.desde, a.hasta, confirmar=a.confirmar, tope=a.tope)
        if a.cmd == "validar":
            from .datos import cmd_validar
            return cmd_validar(a.archivos, escribir=not a.sin_escribir, consultar_databento=not a.sin_databento)
        if a.cmd == "fase1":
            from .fase1 import correr
            correr({"MES": a.mes, "MNQ": a.mnq}, a.out, c, rapido=a.rapido, estrategias=a.estrategias,
                   contratos=a.contratos, dias_is=a.dias_is, dias_oos=a.dias_oos, paths=a.paths,
                   horizonte=a.horizonte, vigente=not a.no_vigente, usar_cache=not a.sin_cache,
                   comando="hermes " + " ".join(argv if argv is not None else sys.argv[1:]), seed=a.seed,
                   desde=a.desde, hasta=a.hasta, sesion=a.sesion)
            return 0
        if a.cmd == "explorar":
            from .exploracion import correr as explorar
            if a.hf:
                from .exploracion_hf import correr as explorar_hf
                out_hf = a.out if Path(a.out).resolve() != (RAIZ / "output" / "exploracion").resolve() else str(RAIZ / "output" / "exploracion_hf")
                try:
                    explorar_hf({"MES": a.mes, "MNQ": a.mnq}, out_hf, c, hasta=a.hasta,
                                comando="hermes " + " ".join(argv if argv is not None else sys.argv[1:]))
                except ValueError as e:
                    print(f"\n  ✗ {e}", file=sys.stderr)
                    return 4
                return 0
            out_x = a.out
            if a.forzar_holdout and Path(a.out).resolve() == (RAIZ / "output" / "exploracion").resolve():
                out_x = str(RAIZ / "output" / "exploracion_holdout")   # nunca pisar el mapa pre-registrado
            try:
                explorar({"MES": a.mes, "MNQ": a.mnq}, out_x, c, hasta=a.hasta,
                         comando="hermes " + " ".join(argv if argv is not None else sys.argv[1:]),
                         forzar_holdout=a.forzar_holdout)
            except ValueError as e:
                print(f"\n  ✗ {e}", file=sys.stderr)
                return 4
            return 0
        if a.cmd == "analizar":
            from .fase1 import corrida_vigente
            from .graficos import graficos_exploracion, graficos_fase1
            out = Path(a.out)
            hechos = []
            if Path(a.exploracion).exists():
                hechos += graficos_exploracion(Path(a.exploracion), out)
            f1 = Path(a.fase1) if a.fase1 else corrida_vigente()
            if f1 and (f1 / "veredictos.csv").exists():
                hechos += graficos_fase1(f1, out)
            for h in hechos:
                print(f"  → {h}")
            return 0
        if a.cmd == "calibrar":
            from .calibracion import main_calibrar
            return main_calibrar(a)
        if a.cmd == "senal":
            from .senal import main_senal
            return main_senal(a)
        if a.cmd == "reporte":
            from .reporte import generar
            generar(a.micro, a.largo, a.out, tramos=a.tramo)
            return 0
        if a.cmd == "ejecutar":
            from .ejecucion.cli import main_ejecutar
            return main_ejecutar(a, c)
        if a.cmd == "orbe":
            from .app import main as app
            return app(c, sin_orbe=a.sin_orbe)
        if a.cmd == "interfaz":
            from .interfaz.servidor import correr as interfaz
            return interfaz(c, puerto=a.puerto, saludo=False if a.sin_saludo else None)
        if a.cmd == "mejorar":
            from .autoinvestigacion import bucle, ciclo
            kw = dict(c=c, max_variantes=a.max_variantes, correr_pilotos=not a.sin_pilotos,
                      raiz_out=Path(a.out) if a.out else None)
            if a.bucle:
                bucle(a.hora, **kw)
            else:
                inf = ciclo(**kw)
                print(f"\n  informe: output/mejora/{inf['fecha']}/informe.md · trades {inf['tuberia']['n_trades']} · "
                      f"mutaciones {len(inf['mutaciones'])} · piloto {inf.get('piloto')}")
            return 0
        if a.cmd == "sesiones":
            from .sesiones import correr as sesiones
            try:
                sesiones({"MES": a.mes, "MNQ": a.mnq}, a.out, c, hasta=a.hasta,
                         comando="hermes " + " ".join(argv if argv is not None else sys.argv[1:]))
            except ValueError as e:
                print(f"\n  ✗ {e}", file=sys.stderr)
                return 4
            return 0
    except FileNotFoundError as e:
        print(f"\n  ✗ {e}", file=sys.stderr)
        return 3
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
