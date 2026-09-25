# Estrutura do projeto

O ponto de entrada é o pacote `controle_precificacao`, executado pelo arquivo
`DEBUG - Controle de Precificação.bat` com `python -m controle_precificacao`.

| Módulo | Responsabilidade |
| --- | --- |
| `controle_precificacao/config.py` | Caminhos do banco e do log, inclusive no executável. |
| `controle_precificacao/__main__.py` | Inicialização da aplicação modular. |
| `controle_precificacao/database.py` | Esquema SQLite, migrações e recálculo de status. |
| `controle_precificacao/importacao.py` | Leitura do relatório PDF e gravação das transações. |
| `controle_precificacao/servicos.py` | Consultas, filtros, status, log e exportação CSV. |
| `controle_precificacao/interface.py` | Tela moderna em PySide6/Qt e interações do usuário. |

Para mudanças futuras, altere o módulo correspondente à responsabilidade. A
interface não deve receber consultas SQL ou regras de leitura de PDF novas.

## Interface visual

A aplicação usa PySide6/Qt, uma interface nativa para Windows. A tela mantém
as regras atuais, mas oferece grade visual, filtros por cabeçalho, seleção por
caixa, detalhes de itens, cores de auditoria e ações separadas por risco.
As DLLs do Qt são incluídas automaticamente pelo BAT de compilação.

## Regra para NF cancelada e relançada

Uma NF ativa é identificada pelo seu número de nota fiscal e não pode gerar
outro lançamento. Quando a NF anterior estiver como `NF Cancelada`, o sistema
aceita a mesma NF em uma nova importação, desde que ela venha com outro número
de transação. A transação cancelada é mantida para auditoria.
