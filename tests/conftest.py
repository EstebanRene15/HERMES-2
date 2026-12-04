"""Fixtures comunes: ninguna prueba escribe en el registro real de gasto, lanza la CLI real de Claude Code, escribe
pronósticos o calibración en el repo real (state/pronosticos*.jsonl, output/conocimiento/) ni lee el MT5 real."""
from pathlib import Path

import pytest


def _redirigir(real: Path, destino: Path):
    """conocimiento._raiz_escritura de prueba: la raíz real del repo se cambia por `destino`; las demás quedan igual."""
    def raiz_escritura(raiz):
        p = Path(raiz)
        try:
            return destino if p.resolve() == real else p
        except OSError:
            return destino
    return raiz_escritura


def _sin_mt5(instrumento):
    raise RuntimeError("pruebas: el MT5 real no se lee (inyecte barras_fn)")


@pytest.fixture(autouse=True, scope="session")
def _aislamiento_de_sesion(tmp_path_factory):
    """Lo mismo que los de abajo, pero para toda la sesión: los fixtures de módulo (p. ej. replay_tuberia de
    test_ejecucion) se instancian ANTES que los autouse de función y, sin esto, el cerebro encontraba la CLI real,
    pedía vetos y auditorías a Claude Code y escribía en state/propuestas/ (visto el 2026-10-27)."""
    from hermes import conocimiento
    from hermes.ejecucion import cerebro, cerebro_cli
    mp = pytest.MonkeyPatch()
    mp.setattr(cerebro_cli, "ejecutable", lambda configurado=None: None)
    mp.setattr(cerebro, "GASTO_PATH", tmp_path_factory.mktemp("gasto") / "cerebro_gasto.json")
    mp.setattr(conocimiento, "_raiz_escritura", _redirigir(conocimiento.RAIZ.resolve(), tmp_path_factory.mktemp("conocimiento")))
    mp.setattr(conocimiento, "_barras_defecto", _sin_mt5)
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def _gasto_aislado(tmp_path, monkeypatch):
    from hermes.ejecucion import cerebro
    monkeypatch.setattr(cerebro, "GASTO_PATH", tmp_path / "cerebro_gasto.json")


@pytest.fixture(autouse=True)
def _sin_cli_real(monkeypatch):
    """Ninguna prueba lanza la CLI real de Claude Code (las que la necesitan inyectan un ejecutor o un Popen falso)."""
    from hermes.ejecucion import cerebro_cli
    monkeypatch.setattr(cerebro_cli, "ejecutable", lambda configurado=None: None)


@pytest.fixture(autouse=True)
def _conocimiento_aislado(tmp_path, monkeypatch):
    """Pronósticos, observaciones y calibración de la raíz real van a una carpeta de la prueba; las barras del broker
    nunca salen del MT5 real (las pruebas inyectan barras_fn)."""
    from hermes import conocimiento
    monkeypatch.setattr(conocimiento, "_raiz_escritura", _redirigir(conocimiento.RAIZ.resolve(), tmp_path / "_raiz_real"))
    monkeypatch.setattr(conocimiento, "_barras_defecto", _sin_mt5)
