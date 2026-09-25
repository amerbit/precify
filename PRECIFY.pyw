"""Inicializador instalado do PRECIFY.

Ele executa o mesmo ambiente Python/Qt que é usado e validado no modo DEBUG,
sem a camada de empacotamento do PyInstaller.
"""

import os
import sys
from pathlib import Path


PASTA_PROGRAMA = Path(__file__).resolve().parent
PASTA_DADOS = Path(os.environ.get("LOCALAPPDATA", PASTA_PROGRAMA)) / "PRECIFY" / "dados"

os.environ.setdefault("PRECIFY_DATA_DIR", str(PASTA_DADOS))
sys.path.insert(0, str(PASTA_PROGRAMA))

from controle_precificacao.__main__ import main


if __name__ == "__main__":
    raise SystemExit(main())
