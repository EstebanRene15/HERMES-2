#!/usr/bin/env python3
"""Compatibilidad: `python calibracion.py --seeds ... --out ...` ≡ `hermes calibrar nulo ...`."""
import sys

from hermes.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["calibrar", "nulo", *sys.argv[1:]]))
