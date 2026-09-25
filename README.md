# PRECIFY By Allan Gustavo

Sistema local para controle de precificações a partir do Relatório 218.

## Recursos

- Importação de relatórios PDF.
- Conferência e cancelamento de notas fiscais.
- Reimportação de NF cancelada quando houver novo lançamento.
- Conferência automática quando todos os itens da NF já foram conferidos.
- Grade com filtros por coluna, seleção e cores de status.
- Banco SQLite local, mantido fora do instalador durante atualizações.

## Executar em modo debug

No Windows, execute `DEBUG - Controle de Precificação.bat`.

## Gerar instalador

Execute `COMPILAR - Controle de Precificação.bat`. O instalador será criado em `instalador/`.

## Dados locais

O banco e o log não fazem parte deste repositório. Na instalação, eles ficam em:

`%LOCALAPPDATA%\PRECIFY\dados`
