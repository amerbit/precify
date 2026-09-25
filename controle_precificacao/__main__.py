"""Ponto de entrada executável do pacote modular."""

import sys
from pathlib import Path

if __package__:
    from .database import criar_banco
    from .interface import App, ICON_PATH
else:
    # O PyInstaller executa este arquivo como script. Inclui a raiz do projeto
    # no caminho para que os imports absolutos do pacote continuem funcionando.
    raiz_projeto = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(raiz_projeto))
    from controle_precificacao.database import criar_banco
    from controle_precificacao.interface import App, ICON_PATH


def main():
    criar_banco()
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("Controle de Precificações")
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    janela = App()
    janela.show()
    return app.exec()


if __name__ == "__main__":
    main()
