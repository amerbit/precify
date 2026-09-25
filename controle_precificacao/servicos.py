"""Casos de uso: consulta, status, log e exportação."""

import csv
from datetime import datetime

from .config import LOG_PATH
from .database import conectar, sincronizar_status_itens


def buscar_transacoes(status="Pendente", termo="", filtros=None):
    """Consulta transações respeitando busca, status e filtros de coluna."""
    sql = """
        SELECT id, numero_transacao, data_entrada, nota_fiscal, filial,
               fornecedor, valor_total, status, relancada_apos_cancelamento,
               data_precificacao, data_correcao
        FROM transacoes
        WHERE 1=1
    """
    params = []
    if status != "Todas":
        sql += " AND status = ?"
        params.append(status)
    termo = termo.strip()
    if termo:
        like = f"%{termo}%"
        sql += """ AND (
            CAST(numero_transacao AS TEXT) LIKE ?
            OR COALESCE(nota_fiscal, '') LIKE ?
            OR COALESCE(CAST(filial AS TEXT), '') LIKE ?
            OR COALESCE(fornecedor, '') LIKE ?
        )"""
        params.extend([like] * 4)
    sql = _aplicar_filtros(sql, params, filtros or {})
    sql += " ORDER BY id DESC"
    with conectar() as conn:
        return conn.execute(sql, params).fetchall()


def _aplicar_filtros(sql, params, filtros):
    campos_texto = {
        "transacao": "CAST(numero_transacao AS TEXT)",
        "nota": "COALESCE(nota_fiscal, '')",
        "filial": "COALESCE(CAST(filial AS TEXT), '')",
        "fornecedor": "COALESCE(fornecedor, '')",
        "valor": "CASE WHEN valor_total IS NULL THEN '' ELSE REPLACE(printf('%.2f', valor_total), '.', ',') END",
    }
    campos_selecao = {
        "transacao": "CAST(numero_transacao AS TEXT)",
        "data": "COALESCE(data_entrada, '')",
        "nota": "COALESCE(nota_fiscal, '')",
        "filial": "COALESCE(CAST(filial AS TEXT), '')",
        "fornecedor": "COALESCE(fornecedor, '')",
        "valor": "COALESCE(CAST(valor_total AS TEXT), '')",
        "status": "status",
        "data_prec": "COALESCE(substr(data_precificacao, 1, 10), '')",
    }
    for nome, campo in campos_selecao.items():
        valor = filtros.get(nome)
        if isinstance(valor, (set, list, tuple)):
            if not valor:
                sql += " AND 1=0"
            else:
                marcadores = ", ".join("?" for _ in valor)
                sql += f" AND {campo} IN ({marcadores})"
                params.extend(valor)
        elif valor and nome in campos_texto:
            sql += f" AND {campos_texto[nome]} LIKE ?"
            params.append(f"%{valor.strip()}%")
    for nome, campo, formato in (
        ("data", "data_entrada", "%d/%m/%Y"),
        ("data_prec", "data_precificacao", "%d/%m/%Y %H:%M"),
    ):
        valor = filtros.get(nome, "")
        if isinstance(valor, str) and valor.strip():
            sql += f" AND (COALESCE({campo}, '') LIKE ? OR strftime('{formato}', {campo}) LIKE ?)"
            params.extend([f"%{valor}%", f"%{valor}%"])
    return sql


def contadores():
    with conectar() as conn:
        total = conn.execute("SELECT COUNT(*) FROM transacoes").fetchone()[0]
        pendentes = conn.execute("SELECT COUNT(*) FROM transacoes WHERE status='Pendente'").fetchone()[0]
        conferidas = conn.execute("SELECT COUNT(*) FROM transacoes WHERE status='NF Conferida'").fetchone()[0]
        canceladas = conn.execute("SELECT COUNT(*) FROM transacoes WHERE status='NF Cancelada'").fetchone()[0]
    return total, pendentes, conferidas, canceladas


def atualizar_status(ids, status):
    """Atualiza o status de conferência das NFs selecionadas."""
    ids = [int(item_id) for item_id in ids]
    if not ids:
        return
    if status not in {"Pendente", "NF Conferida", "NF Cancelada"}:
        raise ValueError(f"Status inválido: {status}")
    with conectar() as conn:
        data_conferencia = (
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if status == "NF Conferida" else None
        )
        conn.executemany(
            "UPDATE transacoes SET status=?, data_precificacao=?, data_correcao=NULL WHERE id=?",
            [(status, data_conferencia, item_id) for item_id in ids],
        )
        codigos = [
            row["codigo_produto"]
            for row in conn.execute(
                f"SELECT DISTINCT codigo_produto FROM itens_transacao "
                f"WHERE transacao_id IN ({', '.join('?' for _ in ids)})",
                ids,
            )
        ]
        if not codigos:
            return
        if status == "NF Conferida":
            conn.execute(
                f"UPDATE itens_transacao SET status='Conferido' "
                f"WHERE transacao_id IN ({', '.join('?' for _ in ids)})",
                ids,
            )
            sincronizar_status_itens(conn, codigos)
        else:
            # Ao reabrir ou cancelar uma NF, os itens dela deixam de servir
            # como referência. Eles só voltam a verde se uma nova conferência
            # for feita a partir de outra NF.
            conn.execute(
                f"UPDATE itens_transacao SET status='Pendente' "
                f"WHERE transacao_id IN ({', '.join('?' for _ in ids)})",
                ids,
            )
            sincronizar_status_itens(conn, codigos, ignorar_transacoes=ids)


def mover_para_log(ids):
    """Move definitivamente as transações selecionadas para o log."""
    if not ids:
        return 0
    movido_em = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conectar() as conn:
        for item_id in ids:
            row = conn.execute("SELECT * FROM transacoes WHERE id = ?", (int(item_id),)).fetchone()
            if not row:
                continue
            conn.execute("""
                INSERT INTO transacoes_log (
                    transacao_origem_id, numero_transacao, data_entrada,
                    nota_fiscal, filial, fornecedor, valor_total,
                    status_anterior, data_precificacao, data_correcao,
                    observacao, arquivo_origem, criado_em, movido_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                row["id"], row["numero_transacao"], row["data_entrada"], row["nota_fiscal"],
                row["filial"], row["fornecedor"], row["valor_total"], row["status"],
                row["data_precificacao"], row["data_correcao"], row["observacao"],
                row["arquivo_origem"], row["criado_em"], movido_em,
            ))
            conn.execute("DELETE FROM itens_transacao WHERE transacao_id = ?", (row["id"],))
            conn.execute("DELETE FROM transacoes WHERE id = ?", (row["id"],))
    gerar_log_txt()
    return len(ids)


def gerar_log_txt():
    """Atualiza o arquivo legível contendo as transações movidas ao log."""
    with conectar() as conn:
        itens = conn.execute("""
            SELECT numero_transacao, data_entrada, nota_fiscal, filial,
                   fornecedor, valor_total, status_anterior,
                   data_precificacao, data_correcao, arquivo_origem, criado_em, movido_em
            FROM transacoes_log ORDER BY movido_em DESC, id DESC
        """).fetchall()
    with open(LOG_PATH, "w", encoding="utf-8") as arquivo:
        arquivo.write("LOG DE TRANSAÇÕES REMOVIDAS\n" + "=" * 70 + "\n\n")
        if not itens:
            arquivo.write("Nenhuma transação foi movida para o log.\n")
            return
        for item in itens:
            data_entrada = item["data_entrada"] or "-"
            if item["data_entrada"]:
                data_entrada = datetime.strptime(data_entrada, "%Y-%m-%d").strftime("%d/%m/%Y")
            valor = "-" if item["valor_total"] is None else _formatar_moeda(item["valor_total"])
            arquivo.write(
                f"Movido em: {item['movido_em']}\nNº Trans. Ent.: {item['numero_transacao']}\n"
                f"Data de entrada: {data_entrada}\nNota fiscal: {item['nota_fiscal'] or '-'}\n"
                f"Filial: {item['filial'] or '-'}\nFornecedor: {item['fornecedor'] or '-'}\n"
                f"Valor total: {valor}\nStatus anterior: {item['status_anterior']}\n"
                f"Data da conferência: {item['data_precificacao'] or '-'}\n"
                f"Arquivo de origem: {item['arquivo_origem'] or '-'}\nCriado em: {item['criado_em']}\n"
                + "-" * 70 + "\n\n"
            )


def exportar_csv(caminho, status="Todas", filtros=None):
    dados = buscar_transacoes(status=status, filtros=filtros)
    with open(caminho, "w", newline="", encoding="utf-8-sig") as arquivo:
        writer = csv.writer(arquivo, delimiter=";")
        writer.writerow(["Nº Trans. Ent.", "Data de Entrada", "Nota Fiscal", "Filial", "Fornecedor", "Valor Total", "Status", "Data da Conferência"])
        for row in dados:
            data_entrada = datetime.strptime(row["data_entrada"], "%Y-%m-%d").strftime("%d/%m/%Y") if row["data_entrada"] else ""
            data_status = row["data_precificacao"]
            data_prec = datetime.strptime(data_status, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M:%S") if data_status else ""
            valor = "" if row["valor_total"] is None else f"{row['valor_total']:.2f}".replace(".", ",")
            writer.writerow([row["numero_transacao"], data_entrada, row["nota_fiscal"], row["filial"], row["fornecedor"], valor, row["status"], data_prec])


def _formatar_moeda(valor):
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
