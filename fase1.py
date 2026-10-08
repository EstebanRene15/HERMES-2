#!/usr/bin/env python3
"""Compatibilidad: `python fase1.py ...` ≡ `hermes fase1 ...`. Ver hermes/fase1.py."""
import sys

from hermes.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["fase1", *sys.argv[1:]]))
