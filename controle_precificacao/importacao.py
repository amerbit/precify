"""Leitura de relatórios PDF e gravação das transações importadas."""

import re
from datetime import datetime

try:
    from pypdf import PdfReader
except ImportError:
    raise SystemExit(
        "A biblioteca pypdf não está instalada.\n"
        "Execute o arquivo DEBUG ou COMPILAR - Controle de Precificação.bat para instalar as dependências."
    )

from .database import conectar, recalcular_status_transacoes


def moeda_para_float(valor):
    if not valor:
        return None
    valor = valor.strip().replace(".", "").replace(",", ".")
    try:
        return float(valor)
    except ValueError:
        return None


def limpar_fornecedor(texto):
    return re.sub(r"\s+", " ", texto).strip()


def extrair_itens_bloco(bloco, filial=None):
    """Extrai as linhas de produtos da área detalhada de cada transação."""
    padrao_item = re.compile(
        r"^\s*(?P<codigo>\d{4,})\s+"
        r"(?P<descricao>.+?)\s+"
        r"(?P<embalagem>(?:(?:CX|UN|DP|FD|PT|PCT|KG|LT|SC|BD|CT|TP)(?:/\d+|\d+UN?)?"
        r"|\d+\s+KG)(?=\s|\d|/|$)(?:\s+(?!(?:UN|KG)\s+[\d.,]+)\S+)*)\s+"
        r"(?P<unidade>UN|KG)\s+"
        r"(?P<quantidade>[\d.,]+)\s+"
        r"(?P<preco_unitario>[\d.,]+)\s+"
        r"(?P<codigo_fiscal>\d+)\s+"
        r"(?P<codigo_operacao>[A-Z]+)\s*"
        r"(?P<custo_anterior>[\d.,]+)\s+"
        r"(?P<custo_atual>[\d.,]+)\s*$",
        re.MULTILINE,
    )
    itens = []
    for match in padrao_item.finditer(bloco):
        itens.append(_montar_item(match, filial, match.group("embalagem"), match.group("unidade")))

    # Alguns fornecedores usam outro formato de embalagem. Para não perder a
    # importação, identifica-se a linha pelos campos estáveis do relatório.
    codigos_lidos = {item["codigo_produto"] for item in itens}
    padrao_generico = re.compile(
        r"^\s*(?P<codigo>\d{4,})\s+"
        r"(?P<descricao>.+?)\s+"
        r"(?P<quantidade>[\d.,]+)\s+"
        r"(?P<preco_unitario>[\d.,]+)\s+"
        r"(?P<codigo_fiscal>\d+)\s+"
        r"(?P<codigo_operacao>[A-Z]+)\s*"
        r"(?P<custo_anterior>[\d.,]+)\s+"
        r"(?P<custo_atual>[\d.,]+)\s*$",
        re.MULTILINE,
    )
    for match in padrao_generico.finditer(bloco):
        if match.group("codigo") not in codigos_lidos:
            itens.append(_montar_item(match, filial, None, None))
    return itens


def _montar_item(match, filial, embalagem, unidade):
    return {
        "codigo_produto": match.group("codigo"),
        "descricao": limpar_fornecedor(match.group("descricao")),
        "filial": filial,
        "embalagem": limpar_fornecedor(embalagem) if embalagem else None,
        "unidade": unidade,
        "quantidade": moeda_para_float(match.group("quantidade")),
        "preco_unitario": moeda_para_float(match.group("preco_unitario")),
        "custo_final_anterior": moeda_para_float(match.group("custo_anterior")),
        "custo_final_atual": moeda_para_float(match.group("custo_atual")),
        "codigo_fiscal": match.group("codigo_fiscal"),
        "codigo_operacao": match.group("codigo_operacao"),
    }


def extrair_transacoes(pdf_path):
    """Converte o texto do relatório 218 em transações e itens."""
    reader = PdfReader(str(pdf_path))
    texto = "\n".join((pagina.extract_text() or "") for pagina in reader.pages)
    padrao = re.compile(
        r"(?P<data>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<transacao>\d{5,})\s+"
        r"\*?(?P<nota>\d+)\s+"
        r"(?P<serie>\d+)\s+"
        r"(?P<emissao>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<prazo>\d+)\s+dias?\s+"
        r"(?P<cod_fornecedor>\d+)\s+"
        r"(?P<fornecedor>.+?)\s+"
        r"(?P<uf>[A-Z]{2})\s+"
        r"(?P<valor>[\d.]+,\d{2})"
        r"(?P<cnpj>\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{14})\s+"
        r"(?P<ipi>[\d.]+,\d{2})"
        r"(?P<tipo>\d+)",
        re.MULTILINE,
    )
    ocorrencias = list(padrao.finditer(texto))
    resultados = []
    for indice, match in enumerate(ocorrencias):
        inicio_bloco = match.end()
        fim_bloco = ocorrencias[indice + 1].start() if indice + 1 < len(ocorrencias) else len(texto)
        bloco = texto[inicio_bloco:fim_bloco]
        filial_match = re.search(r"\bFilial\s*(?:\r?\n|\s)+(?P<filial>\d+)\b", bloco, re.IGNORECASE)
        filial = int(filial_match.group("filial")) if filial_match else None
        resultados.append({
            "numero_transacao": int(match.group("transacao")),
            "data_entrada": datetime.strptime(match.group("data"), "%d/%m/%Y").strftime("%Y-%m-%d"),
            "nota_fiscal": match.group("nota"),
            "filial": filial,
            "fornecedor": limpar_fornecedor(match.group("fornecedor")),
            "valor_total": moeda_para_float(match.group("valor")),
            "arquivo_origem": pdf_path.name,
            "itens": extrair_itens_bloco(bloco, filial),
        })
    return resultados or _extrair_transacoes_basicas(texto, pdf_path)


def _extrair_transacoes_basicas(texto, pdf_path):
    """Plano B para relatórios cujo layout tenha mudado muito."""
    padrao = re.compile(r"\d{2}/\d{2}/\d{4}\s+(?P<transacao>\d{5,})\s+\*?(?P<nota>\d+)")
    vistos = set()
    resultados = []
    for match in padrao.finditer(texto):
        numero = int(match.group("transacao"))
        if numero not in vistos:
            vistos.add(numero)
            resultados.append({
                "numero_transacao": numero, "data_entrada": None,
                "nota_fiscal": match.group("nota"), "filial": None,
                "fornecedor": "", "valor_total": None,
                "arquivo_origem": pdf_path.name, "itens": [],
            })
    return resultados


def salvar_itens_transacao(conn, transacao_id, itens):
    """Inclui ou atualiza os itens vinculados à NF."""
    for item in itens:
        conn.execute("""
            INSERT INTO itens_transacao (
                transacao_id, codigo_produto, descricao, filial, embalagem,
                unidade, quantidade, preco_unitario, custo_final_anterior,
                custo_final_atual, codigo_fiscal, codigo_operacao, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(transacao_id, codigo_produto) DO UPDATE SET
                descricao=excluded.descricao, filial=excluded.filial,
                embalagem=excluded.embalagem, unidade=excluded.unidade,
                quantidade=excluded.quantidade, preco_unitario=excluded.preco_unitario,
                custo_final_anterior=excluded.custo_final_anterior,
                custo_final_atual=excluded.custo_final_atual,
                codigo_fiscal=excluded.codigo_fiscal,
                codigo_operacao=excluded.codigo_operacao
        """, (
            transacao_id, item["codigo_produto"], item["descricao"], item["filial"],
            item["embalagem"], item["unidade"], item["quantidade"],
            item["preco_unitario"], item["custo_final_anterior"],
            item["custo_final_atual"], item["codigo_fiscal"],
            item["codigo_operacao"], "Pendente",
        ))


def importar_pdf(pdf_path):
    """Importa um relatório e devolve novas, repetidas, ignoradas, relançadas e total."""
    itens = extrair_transacoes(pdf_path)
    novas, repetidas, ignoradas, relancadas, transacoes_com_itens = [], [], [], [], []
    with conectar() as conn:
        for item in itens:
            if "NUTRIAMA LTDA" in (item.get("fornecedor") or "").upper():
                ignoradas.append(item["numero_transacao"])
                continue
            existente = conn.execute("SELECT id FROM transacoes WHERE numero_transacao = ?", (item["numero_transacao"],)).fetchone()
            no_log = conn.execute("SELECT id FROM transacoes_log WHERE numero_transacao = ?", (item["numero_transacao"],)).fetchone()
            if no_log:
                repetidas.append(item["numero_transacao"])
                continue
            if existente:
                _atualizar_transacao_existente(conn, item)
                salvar_itens_transacao(conn, existente["id"], item.get("itens", []))
                if item.get("itens"):
                    transacoes_com_itens.append(existente["id"])
                repetidas.append(item["numero_transacao"])
                continue
            if _nf_ativa_ja_importada(conn, item):
                # Uma NF ativa só pode ter um lançamento no controle. A
                # exceção é a NF cancelada: ela pode retornar com uma nova
                # transação, pois representa um relançamento legítimo.
                repetidas.append(item["numero_transacao"])
                continue
            relancada_apos_cancelamento = _nf_cancelada_anterior(conn, item)
            if relancada_apos_cancelamento:
                relancadas.append(item["numero_transacao"])
            cursor = conn.execute("""
                INSERT INTO transacoes (
                    numero_transacao, data_entrada, nota_fiscal, filial,
                    fornecedor, valor_total, status, relancada_apos_cancelamento,
                    arquivo_origem, criado_em
                ) VALUES (?, ?, ?, ?, ?, ?, 'Pendente', ?, ?, ?)
            """, (
                item["numero_transacao"], item["data_entrada"], item["nota_fiscal"],
                item["filial"], item["fornecedor"], item["valor_total"],
                int(relancada_apos_cancelamento), item["arquivo_origem"],
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ))
            salvar_itens_transacao(conn, cursor.lastrowid, item.get("itens", []))
            if item.get("itens"):
                transacoes_com_itens.append(cursor.lastrowid)
            novas.append(item["numero_transacao"])
        recalcular_status_transacoes(conn, transacoes_com_itens)
    return novas, repetidas, ignoradas, relancadas, len(itens)


def _nf_ativa_ja_importada(conn, item):
    """Indica se outra transação ativa já representa a mesma NF."""
    nota_fiscal = (item.get("nota_fiscal") or "").strip()
    if not nota_fiscal:
        return False
    return conn.execute(
        """
        SELECT 1 FROM transacoes
        WHERE nota_fiscal = ?
          AND numero_transacao <> ?
          AND status <> 'NF Cancelada'
        LIMIT 1
        """,
        (nota_fiscal, item["numero_transacao"]),
    ).fetchone() is not None


def _nf_cancelada_anterior(conn, item):
    """Indica se a NF já existiu no controle, mas foi cancelada."""
    nota_fiscal = (item.get("nota_fiscal") or "").strip()
    if not nota_fiscal:
        return False
    return conn.execute(
        """
        SELECT 1 FROM transacoes
        WHERE nota_fiscal = ?
          AND numero_transacao <> ?
          AND status = 'NF Cancelada'
        LIMIT 1
        """,
        (nota_fiscal, item["numero_transacao"]),
    ).fetchone() is not None


def _atualizar_transacao_existente(conn, item):
    conn.execute("""
        UPDATE transacoes
        SET data_entrada = COALESCE(?, data_entrada),
            nota_fiscal = CASE WHEN ? <> '' THEN ? ELSE nota_fiscal END,
            filial = COALESCE(?, filial),
            fornecedor = CASE WHEN ? <> '' THEN ? ELSE fornecedor END,
            valor_total = COALESCE(?, valor_total), arquivo_origem = ?
        WHERE numero_transacao = ?
    """, (
        item["data_entrada"], item["nota_fiscal"], item["nota_fiscal"],
        item["filial"], item["fornecedor"], item["fornecedor"],
        item["valor_total"], item["arquivo_origem"], item["numero_transacao"],
    ))
