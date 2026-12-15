"""Lanzador de NexoOffice (se ejecuta desde iniciar.bat)."""

from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from nexo.arranque import main  # noqa: E402  (después de ajustar sys.path)

if __name__ == "__main__":
    sys.exit(main())
