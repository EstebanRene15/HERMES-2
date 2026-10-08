#!/usr/bin/env python3
"""
Hermes — potencia.py
¿Qué edge puede detectar la puerta de Fase 1? Potencia vs. tamaño de muestra y
conteo de multiplicidad. Estrategia binaria 2:1 (gana +2R o pierde −1R, neta).

  python potencia.py
"""
import numpy as np
from scipy import stats

def potencia(exp, n, V, sims=2000, seed=0):
    rng = np.random.default_rng(seed)
    p = (exp + 1) / 3
    preq = 1 - (1 - 0.05) ** (1 / V)
    ok = 0
    for _ in range(sims):
        r = np.where(rng.random(n) < p, 2.0, -1.0)
        t, pp = stats.ttest_1samp(r, 0)
        p1 = pp / 2 if r.mean() > 0 else 1 - pp / 2
        ok += p1 < preq
    return ok / sims

if __name__ == "__main__":
    print("V = variantes en la corrección Šidák (motor ≈ 180–370 con 5 años; 12 = celdas)")
    for V in (12, 72, 276):
        z = stats.norm.isf(1 - (1 - 0.05) ** (1 / V))
        print(f"V={V:4d}: t requerido ≈ {z:.2f}")
    print("\nexp_neta   " + "  ".join(f"n={n},V={V}" for n in (200, 400, 700, 1500) for V in (12, 276)))
    for e in (0.05, 0.10, 0.15, 0.20, 0.30):
        print(f"{e:+.2f}R    " + "  ".join(f"{potencia(e,n,V):>10.0%}" for n in (200, 400, 700, 1500) for V in (12, 276)))
