"""Fixtures comunes: ninguna prueba escribe en el registro real de gasto de la API."""
import pytest


@pytest.fixture(autouse=True)
def _gasto_aislado(tmp_path, monkeypatch):
    from hermes.ejecucion import cerebro
    monkeypatch.setattr(cerebro, "GASTO_PATH", tmp_path / "cerebro_gasto.json")
    monkeypatch.setattr(cerebro, "refrescar_clave", lambda cada_s=60.0: False)


@pytest.fixture(autouse=True)
def _sin_cli_real(monkeypatch):
    """Ninguna prueba lanza la CLI real de Claude Code (las que la necesitan inyectan un Popen falso)."""
    from hermes.ejecucion import cerebro_cli
    monkeypatch.setattr(cerebro_cli, "ejecutable", lambda configurado=None: None)
