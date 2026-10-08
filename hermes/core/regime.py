"""
Hermes — core/regime.py
Clasificador de régimen intradía.

La hipótesis central de todo el proyecto no es "esta estrategia funciona", es
"esta estrategia funciona en el régimen R y en la ventana horaria W". Sin esta
capa, un backtest promedia regímenes incompatibles y el resultado es un número
que no describe ninguna condición real de mercado.

Dos implementaciones:

  regimen_reglas()  Umbrales explícitos. Transparente, auditable, sin ajuste.
                    Es el default: menos grados de libertad, menos sobreajuste.

  RegimeGMM         Mixtura de gaussianas sobre features de volatilidad y
                    direccionalidad. Reutiliza el enfoque de la tesis. Más
                    expresivo y con más riesgo de sobreajuste, por lo que se
                    ajusta SOLO con datos in-sample y se aplica congelado
                    out-of-sample.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

REGIMENES = ["rango", "tendencia", "expansion"]
# Subir cuando cambien features(), regimen_reglas() o los hiperparámetros del GMM:
# invalida los cachés de régimen por pliegue (la clave incluye también la versión de sklearn).
REGIME_VERSION = 1


def features(bars: pd.DataFrame, ventana: int = 30) -> pd.DataFrame:
    """
    Features de régimen, todas causales (solo información pasada).

      atr_rel      ATR normalizado por precio → nivel de volatilidad
      eficiencia   |desplazamiento| / recorrido → direccionalidad
                   Alta = tendencia, baja = rango. Es el índice de Kaufman.
      vol_rel      volumen relativo a su media móvil
      dist_vwap    distancia al VWAP en desviaciones estándar
    """
    b = bars
    f = pd.DataFrame(index=b.index)

    f["atr_rel"] = b["atr"] / b["close"]

    desplaz = (b["close"] - b["close"].shift(ventana)).abs()
    recorrido = b["close"].diff().abs().rolling(ventana, min_periods=ventana // 2).sum()
    f["eficiencia"] = (desplaz / recorrido.replace(0, np.nan)).fillna(0)

    f["vol_rel"] = b["vol_rel"]
    f["dist_vwap"] = ((b["close"] - b["vwap"]) / b["vwap_sd"].replace(0, np.nan)).fillna(0)

    return f.replace([np.inf, -np.inf], np.nan)


def regimen_reglas(bars: pd.DataFrame, ventana: int = 30) -> pd.Series:
    """
    Clasificación por umbrales sobre percentiles expansivos (sin lookahead:
    cada punto se compara solo contra su propio historial).
    """
    f = features(bars, ventana)

    atr_pct = f["atr_rel"].expanding(min_periods=200).rank(pct=True)
    efi = f["eficiencia"]

    reg = pd.Series("rango", index=bars.index, dtype=object)
    reg[(efi >= 0.35) & (atr_pct <= 0.80)] = "tendencia"
    reg[atr_pct > 0.80] = "expansion"
    reg[f["atr_rel"].isna()] = "indefinido"
    return reg


class RegimeGMM:
    """
    Mixtura de gaussianas sobre los features de régimen.

    Se ajusta con `fit` en el tramo in-sample y se aplica con `predict` en el
    out-of-sample sin reajustar. Reajustar en OOS es la forma más común de
    contaminar un walk-forward sin darse cuenta.
    """

    def __init__(self, n_regimenes: int = 3, seed: int = 0):
        self.n = n_regimenes
        self.seed = seed
        self.scaler = StandardScaler()
        self.gmm = GaussianMixture(n_components=n_regimenes, covariance_type="full",
                                   random_state=seed, n_init=5)
        self.mapa: dict[int, str] = {}

    def fit(self, bars: pd.DataFrame, ventana: int = 30) -> RegimeGMM:
        f = features(bars, ventana).dropna()
        X = self.scaler.fit_transform(f.to_numpy())
        self.gmm.fit(X)

        # Etiquetar los clusters por sus centroides, no por su índice arbitrario
        etq = self.gmm.predict(X)
        df = f.copy()
        df["k"] = etq
        perfil = df.groupby("k")[["atr_rel", "eficiencia"]].mean()

        expansion = perfil["atr_rel"].idxmax()
        resto = perfil.drop(index=expansion)
        tendencia = resto["eficiencia"].idxmax()
        rango = resto.drop(index=tendencia).index[0] if len(resto) > 1 else tendencia

        self.mapa = {int(expansion): "expansion", int(tendencia): "tendencia",
                     int(rango): "rango"}
        for k in range(self.n):
            self.mapa.setdefault(k, "rango")
        return self

    def predict(self, bars: pd.DataFrame, ventana: int = 30) -> pd.Series:
        f = features(bars, ventana)
        ok = f.dropna()
        out = pd.Series("indefinido", index=bars.index, dtype=object)
        if len(ok) == 0:
            return out
        X = self.scaler.transform(ok.to_numpy())
        out.loc[ok.index] = [self.mapa[int(k)] for k in self.gmm.predict(X)]
        return out


def desempeño_por_regimen(trades: pd.DataFrame) -> pd.DataFrame:
    """
    Expectancy por régimen. Si una estrategia solo funciona en un régimen, la
    conclusión no es descartarla: es condicionarla a ese régimen y volver a
    medirla con muestra suficiente dentro de él.
    """
    if trades is None or len(trades) == 0:
        return pd.DataFrame()
    g = trades.groupby("regimen")["r_multiplo"]
    out = pd.DataFrame({
        "n": g.size(),
        "expectancy_R": g.mean(),
        "win_rate": trades.groupby("regimen")["r_multiplo"].apply(lambda s: (s > 0).mean()),
        "pnl_usd": trades.groupby("regimen")["pnl"].sum(),
    })
    return out.sort_values("expectancy_R", ascending=False)
