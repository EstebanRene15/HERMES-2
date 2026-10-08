"""
Hermes — hermes/config.py
Carga de la configuración única (config/hermes.toml).

Todo lo que era constante regada en scripts (puerta, costos, ventanas del
walk-forward, grillas, firmas) sale de acá. La configuración se carga una vez
y se expone como un objeto inmutable con acceso por atributo.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

RAIZ = Path(__file__).resolve().parent.parent
CONFIG_PATH = RAIZ / "config" / "hermes.toml"


def _congelar(obj: Any) -> Any:
    """Convierte dicts anidados en MappingProxyType y listas en tuplas."""
    if isinstance(obj, dict):
        return MappingProxyType({k: _congelar(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return tuple(_congelar(v) for v in obj)
    return obj


@dataclass(frozen=True)
class Config:
    """Vista inmutable de hermes.toml. `cfg.seccion["clave"]` o `cfg.raw`."""

    raw: Mapping[str, Any]
    origen: Path

    def __getattr__(self, nombre: str) -> Any:
        try:
            return self.raw[nombre]
        except KeyError as e:
            raise AttributeError(f"La configuración no tiene la sección '{nombre}'") from e

    # Atajos de uso frecuente --------------------------------------------
    @property
    def version(self) -> str:
        return self.raw["hermes"]["version"]

    @property
    def motor(self) -> str:
        return self.raw["hermes"]["motor"]

    def ruta(self, clave: str) -> Path:
        """Ruta absoluta de una entrada de [datos] relativa a la raíz del repo."""
        return RAIZ / self.raw["datos"][clave]

    def grilla(self, estrategia: str) -> dict[str, list]:
        g = self.raw["estrategias"][estrategia]["grilla"]
        return {k: list(v) for k, v in g.items()}

    def nombres_estrategias(self, familia: str | None = None) -> list[str]:
        """Nombres de estrategias configuradas (opcionalmente por familia). `cfg.estrategias` es la sección cruda."""
        est = self.raw["estrategias"]
        return [k for k, v in est.items() if familia is None or v.get("familia") == familia]

    def como_dict(self) -> dict:
        """Copia mutable (para el manifiesto)."""
        return _descongelar(self.raw)


def _descongelar(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {k: _descongelar(v) for k, v in obj.items()}
    if isinstance(obj, tuple):
        return [_descongelar(v) for v in obj]
    return obj


_CACHE: dict[Path, Config] = {}


def cargar(path: Path | str | None = None) -> Config:
    """Carga (y cachea) la configuración. Error claro si el archivo falta."""
    p = Path(path) if path else CONFIG_PATH
    if p in _CACHE:
        return _CACHE[p]
    if not p.exists():
        raise FileNotFoundError(f"Falta la configuración: {p}")
    with open(p, "rb") as f:
        raw = tomllib.load(f)
    cfg = Config(raw=_congelar(raw), origen=p)
    _CACHE[p] = cfg
    return cfg


def cfg() -> Config:
    """Configuración por defecto (config/hermes.toml)."""
    return cargar()
