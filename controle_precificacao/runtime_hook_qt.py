"""Prepara a busca de DLLs do Qt antes de carregar o PySide6 empacotado.

O Windows não procura automaticamente DLLs na pasta ``_internal\\PySide6``
de um aplicativo gerado pelo PyInstaller. Em alguns computadores ele acaba
encontrando uma Qt6Core.dll de outro programa, causando o erro de procedimento
não encontrado ao importar QtCore. Este hook é executado antes do app.
"""

import os
import sys
from pathlib import Path


if getattr(sys, "frozen", False):
    pasta_interna = Path(sys._MEIPASS)
    pasta_qt = pasta_interna / "PySide6"

    # PATH atende bibliotecas carregadas indiretamente; add_dll_directory e
    # SetDllDirectory tornam a prioridade explícita no carregador do Windows.
    os.environ["PATH"] = os.pathsep.join(
        (str(pasta_qt), str(pasta_interna), os.environ.get("PATH", ""))
    )
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(str(pasta_interna))
        os.add_dll_directory(str(pasta_qt))

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetDllDirectoryW(str(pasta_qt))
