#!/usr/bin/env python3
"""
Compatibilidad: `python descargar_datos.py databento ...` ≡ `hermes datos ...`
                `python descargar_datos.py validar ...`   ≡ `hermes validar ...`
Ver hermes/datos.py.
"""
import sys

from hermes.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "databento":
        args[0] = "datos"
    raise SystemExit(main(args))
