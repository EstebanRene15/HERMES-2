#!/usr/bin/env python3
"""Compatibilidad: `python senal.py ...` ≡ `hermes senal ...`. Ver hermes/senal.py."""
import sys

from hermes.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["senal", *sys.argv[1:]]))
