"""Permite ejecutar el asistente con `python -m nexo`."""

import sys

from .arranque import main

if __name__ == "__main__":
    sys.exit(main())
