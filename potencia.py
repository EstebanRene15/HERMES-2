#!/usr/bin/env python3
"""Compatibilidad: `python potencia.py` ≡ `hermes calibrar potencia`."""
from hermes.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["calibrar", "potencia"]))
