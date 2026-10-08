#!/usr/bin/env python3
"""Compatibilidad: `python control_positivo.py 0.08,0.15 4 out.csv` ≡ `hermes calibrar positivo --drift 0.08,0.15 --seeds 0 1 2 3 --out out.csv`."""
import sys

from hermes.cli import main

if __name__ == "__main__":
    drift, n, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    raise SystemExit(main(["calibrar", "positivo", "--drift", drift, "--seeds", *map(str, range(n)), "--out", out]))
