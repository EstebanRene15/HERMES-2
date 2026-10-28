"""Fixtures comunes: ninguna prueba escribe en el registro real de gasto ni lanza la CLI real de Claude Code."""
import pytest


@pytest.fixture(autouse=True, scope="session")
def _aislamiento_de_sesion(tmp_path_factory):
    """Lo mismo que los dos de abajo, pero para toda la sesión: los fixtures de módulo (p. ej. replay_tuberia de
    test_ejecucion) se instancian ANTES que los autouse de función y, sin esto, el cerebro encontraba la CLI real,
    pedía vetos y auditorías a Claude Code y escribía en state/propuestas/ (visto el 2026-10-27)."""
    from hermes.ejecucion import cerebro, cerebro_cli
    mp = pytest.MonkeyPatch()
    mp.setattr(cerebro_cli, "ejecutable", lambda configurado=None: None)
    mp.setattr(cerebro, "GASTO_PATH", tmp_path_factory.mktemp("gasto") / "cerebro_gasto.json")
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
