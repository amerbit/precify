"""Criação e acesso ao banco SQLite."""

import sqlite3
from datetime import datetime

from .config import DB_PATH


def conectar():
    """Abre uma conexão configurada para devolver linhas nomeadas."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def criar_banco():
    """Cria o esquema e aplica migrações compatíveis com bancos antigos."""
    with conectar() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_transacao INTEGER NOT NULL UNIQUE,
                data_entrada TEXT,
                nota_fiscal TEXT,
                filial INTEGER,
                fornecedor TEXT,
                valor_total REAL,
                status TEXT NOT NULL DEFAULT 'Pendente',
                relancada_apos_cancelamento INTEGER NOT NULL DEFAULT 0,
                data_precificacao TEXT,
                data_correcao TEXT,
                observacao TEXT,
                arquivo_origem TEXT,
                criado_em TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_transacoes_status
            ON transacoes(status)
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS itens_transacao (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transacao_id INTEGER NOT NULL,
                codigo_produto TEXT NOT NULL,
                descricao TEXT NOT NULL,
                filial INTEGER,
                embalagem TEXT,
                unidade TEXT,
                quantidade REAL,
                preco_unitario REAL,
                custo_final_anterior REAL,
                custo_final_atual REAL,
                codigo_fiscal TEXT,
                codigo_operacao TEXT,
                status TEXT NOT NULL DEFAULT 'Pendente',
                UNIQUE(transacao_id, codigo_produto),
                FOREIGN KEY(transacao_id) REFERENCES transacoes(id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_itens_transacao_codigo
            ON itens_transacao(codigo_produto)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_itens_transacao_transacao
            ON itens_transacao(transacao_id)
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transacoes_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transacao_origem_id INTEGER NOT NULL,
                numero_transacao INTEGER NOT NULL UNIQUE,
                data_entrada TEXT,
                nota_fiscal TEXT,
                filial INTEGER,
                fornecedor TEXT,
                valor_total REAL,
                status_anterior TEXT NOT NULL,
                data_precificacao TEXT,
                data_correcao TEXT,
                observacao TEXT,
                arquivo_origem TEXT,
                criado_em TEXT NOT NULL,
                movido_em TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_transacoes_log_numero
            ON transacoes_log(numero_transacao)
        """)
        _adicionar_coluna_se_necessario(conn, "transacoes", "data_correcao")
        _adicionar_coluna_se_necessario(conn, "transacoes_log", "data_correcao")
        _adicionar_coluna_se_necessario(
            conn, "transacoes", "relancada_apos_cancelamento",
            "INTEGER NOT NULL DEFAULT 0"
        )
        # Migra o fluxo antigo de precificação/correção para o fluxo atual de
        # conferência. Quando houver data de correção, ela é preservada como a
        # data da conferência no campo já existente data_precificacao.
        conn.execute("""
            UPDATE transacoes
            SET status = 'NF Conferida',
                data_precificacao = COALESCE(data_correcao, data_precificacao),
                data_correcao = NULL
            WHERE status IN ('Concluída', 'Precificado', 'Correto')
        """)
        conn.execute("""
            UPDATE itens_transacao SET status = 'Pendente'
            WHERE status IN ('Precificado', 'Correto')
        """)
        conn.execute("""
            UPDATE transacoes_log
            SET status_anterior = 'NF Conferida',
                data_precificacao = COALESCE(data_correcao, data_precificacao),
                data_correcao = NULL
            WHERE status_anterior IN ('Concluída', 'Precificado', 'Correto')
        """)
        # Registra NFs que retornaram com outra transação depois de canceladas,
        # para que a interface possa destacá-las permanentemente.
        conn.execute("""
            UPDATE transacoes AS atual
            SET relancada_apos_cancelamento = 1
            WHERE atual.status <> 'NF Cancelada'
              AND COALESCE(atual.nota_fiscal, '') <> ''
              AND EXISTS (
                  SELECT 1 FROM transacoes AS cancelada
                  WHERE cancelada.nota_fiscal = atual.nota_fiscal
                    AND cancelada.numero_transacao <> atual.numero_transacao
                    AND cancelada.status = 'NF Cancelada'
              )
        """)
        sincronizar_status_itens(conn)


def _adicionar_coluna_se_necessario(conn, tabela, coluna, definicao="TEXT"):
    colunas = {item["name"] for item in conn.execute(f"PRAGMA table_info({tabela})")}
    if coluna not in colunas:
        conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao}")


def recalcular_status_transacoes(conn, ids):
    """Atualiza as cores dos itens das transações importadas.

    A NF continua com status manual; os produtos são sincronizados para indicar
    se já existe uma NF conferida com o mesmo produto na mesma data de entrada.
    """
    if not ids:
        return
    marcadores = ", ".join("?" for _ in ids)
    codigos = [
        row["codigo_produto"]
        for row in conn.execute(
            f"SELECT DISTINCT codigo_produto FROM itens_transacao "
            f"WHERE transacao_id IN ({marcadores})",
            [int(item_id) for item_id in ids],
        )
    ]
    sincronizar_status_itens(conn, codigos)


def sincronizar_status_itens(conn, codigos=None, ignorar_transacoes=None):
    """Marca itens como Conferido quando já há referência conferida no dia.

    Um item verde significa que o mesmo produto foi conferido em pelo menos
    uma NF com a mesma data de entrada. NFs canceladas nunca mantêm itens
    verdes, pois não podem servir de referência.
    """
    filtro = ""
    params = []
    if codigos:
        codigos = sorted(set(codigos))
        marcadores = ", ".join("?" for _ in codigos)
        filtro = f" WHERE destino.codigo_produto IN ({marcadores})"
        params = codigos
    if ignorar_transacoes:
        ignorar_transacoes = [int(item_id) for item_id in ignorar_transacoes]
        marcadores = ", ".join("?" for _ in ignorar_transacoes)
        filtro += " AND" if filtro else " WHERE"
        filtro += f" destino.transacao_id NOT IN ({marcadores})"
        params.extend(ignorar_transacoes)
    conn.execute(f"""
        UPDATE itens_transacao AS destino
        SET status = CASE
            WHEN (
                SELECT status FROM transacoes
                WHERE id = destino.transacao_id
            ) <> 'NF Cancelada'
            AND EXISTS (
                SELECT 1
                FROM itens_transacao AS origem
                JOIN transacoes AS nf_origem ON nf_origem.id = origem.transacao_id
                JOIN transacoes AS nf_destino ON nf_destino.id = destino.transacao_id
                WHERE origem.codigo_produto = destino.codigo_produto
                  AND nf_origem.data_entrada = nf_destino.data_entrada
                  AND nf_origem.status = 'NF Conferida'
            )
            THEN 'Conferido'
            ELSE 'Pendente'
        END
        {filtro}
    """, params)
    # Se todos os itens da NF já têm referência conferida, a própria NF não
    # precisa esperar uma ação manual. A regra preserva NFs canceladas e não
    # altera NFs sem itens (que exigem revisão da importação).
    filtro_notas = ""
    params_notas = [datetime.now().strftime("%Y-%m-%d %H:%M:%S")]
    if ignorar_transacoes:
        marcadores = ", ".join("?" for _ in ignorar_transacoes)
        filtro_notas = f" AND id NOT IN ({marcadores})"
        params_notas.extend(ignorar_transacoes)
    conn.execute(f"""
        UPDATE transacoes
        SET status = 'NF Conferida',
            data_precificacao = COALESCE(?, data_precificacao),
            data_correcao = NULL
        WHERE status = 'Pendente'
          AND EXISTS (
              SELECT 1 FROM itens_transacao
              WHERE transacao_id = transacoes.id
          )
          AND NOT EXISTS (
              SELECT 1 FROM itens_transacao
              WHERE transacao_id = transacoes.id
                AND status <> 'Conferido'
          )
          {filtro_notas}
    """, params_notas)
