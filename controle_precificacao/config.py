"""Caminhos compartilhados pela aplicação."""

import os
import sys
from pathlib import Path


def obter_diretorio_base():
    """Retorna a pasta que deve armazenar banco e log.

    No executável instalado, o banco fica na pasta de dados do usuário. Isso
    evita falhas de permissão e preserva os dados durante atualizações.
    Ao executar o fonte, ele fica na raiz do projeto, um nível acima do pacote.
    """
    pasta_configurada = os.environ.get("PRECIFY_DATA_DIR")
    if pasta_configurada:
        pasta_dados = Path(pasta_configurada)
        pasta_dados.mkdir(parents=True, exist_ok=True)
        return pasta_dados

    if getattr(sys, "frozen", False):
        pasta_dados = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PRECIFY" / "dados"
        pasta_dados.mkdir(parents=True, exist_ok=True)
        return pasta_dados
    return Path(__file__).resolve().parent.parent


BASE_DIR = obter_diretorio_base()
DB_PATH = BASE_DIR / "precificacoes.db"
LOG_PATH = BASE_DIR / "log.txt"
