"""Interface moderna em PySide6 para o Controle de Precificações.

A interface não contém regras de negócio: ela apenas apresenta os serviços já
existentes de importação, conferência e auditoria.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QPoint, QSettings, QSignalBlocker, QTimer
from PySide6.QtGui import QAction, QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QComboBox, QDialog, QFileDialog,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QStyle, QStyledItemDelegate, QTextEdit, QTreeWidget, QTreeWidgetItem,
    QToolBar, QVBoxLayout, QWidget,
)

from .config import DB_PATH, LOG_PATH
from .database import conectar, criar_banco
from .importacao import importar_pdf
from .servicos import (
    atualizar_status, buscar_transacoes, exportar_csv,
    gerar_log_txt, mover_para_log,
)


COLUNAS = (
    "marcado", "transacao", "data", "nota", "filial", "fornecedor",
    "valor", "status", "data_prec",
)
TITULOS = {
    "marcado": "Marcar", "transacao": "Nº Trans. Ent.",
    "data": "Data Entrada", "nota": "Nota Fiscal", "filial": "Filial",
    "fornecedor": "Fornecedor", "valor": "Valor Total", "status": "Status",
    "data_prec": "Data da Conferência",
}
LARGURAS_PADRAO = (72, 125, 112, 105, 65, 360, 115, 125, 160)
LOGO_PATH = Path(__file__).resolve().parent / "assets" / "logo_precify.png"
ICON_PATH = Path(__file__).resolve().parent / "assets" / "logo_precify.ico"
ROLE_TIPO = Qt.ItemDataRole.UserRole
ROLE_ID = Qt.ItemDataRole.UserRole + 1
ROLE_CARREGADO = Qt.ItemDataRole.UserRole + 2


def _moeda(valor):
    if valor is None:
        return ""
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _data(valor, formato_entrada, formato_saida):
    if not valor:
        return ""
    try:
        return datetime.strptime(valor, formato_entrada).strftime(formato_saida)
    except ValueError:
        return valor


class ColorRowDelegate(QStyledItemDelegate):
    """Desenha o fundo de status acima do estilo alternado padrão do Qt."""

    def paint(self, painter, option, index):
        fundo = index.data(Qt.ItemDataRole.BackgroundRole)
        if not fundo:
            super().paint(painter, option, index)
            return

        selecionado = bool(option.state & QStyle.StateFlag.State_Selected)
        cor_fundo = QColor("#707070") if selecionado else fundo.color()
        cor_texto = QColor("#FFFFFF") if selecionado else index.data(
            Qt.ItemDataRole.ForegroundRole
        ).color()
        texto = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        alinhamento = index.data(Qt.ItemDataRole.TextAlignmentRole)
        if alinhamento is None:
            alinhamento = int(Qt.AlignmentFlag.AlignCenter)

        painter.save()
        painter.fillRect(option.rect, cor_fundo)
        painter.setPen(cor_texto)
        area_texto = option.rect.adjusted(6, 0, -6, 0)
        texto = option.fontMetrics.elidedText(
            texto, Qt.TextElideMode.ElideRight, area_texto.width()
        )
        painter.drawText(
            area_texto,
            int(alinhamento) | int(Qt.AlignmentFlag.AlignVCenter),
            texto,
        )
        painter.setPen(QColor("#C9C9C9"))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        painter.restore()


class MarkDelegate(QStyledItemDelegate):
    """Desenha uma marcação clássica, forte e visível na primeira coluna."""

    def paint(self, painter, option, index):
        fundo_item = index.data(Qt.ItemDataRole.BackgroundRole)
        selecionado = bool(option.state & QStyle.StateFlag.State_Selected)
        cor_fundo = QColor("#707070") if selecionado else (
            fundo_item.color() if fundo_item else QColor("#FFFFFF")
        )

        painter.save()
        painter.fillRect(option.rect, cor_fundo)

        # Somente NFs possuem caixa de marcação; linhas-filhas ficam limpas.
        if index.data(ROLE_TIPO) == "transacao":
            estado = index.data(Qt.ItemDataRole.CheckStateRole)
            marcado = estado in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
            lado = 16
            caixa = option.rect
            caixa.setLeft(option.rect.left() + (option.rect.width() - lado) // 2)
            caixa.setTop(option.rect.top() + (option.rect.height() - lado) // 2)
            caixa.setWidth(lado)
            caixa.setHeight(lado)
            painter.setBrush(QColor("#555555") if marcado else QColor("#FFFFFF"))
            painter.setPen(QColor("#3D3D3D") if marcado else QColor("#777777"))
            painter.drawRect(caixa)
            if marcado:
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(caixa, int(Qt.AlignmentFlag.AlignCenter), "✓")

        painter.setPen(QColor("#C9C9C9"))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        painter.restore()

    def editorEvent(self, event, model, option, index):
        """Alterna a NF ao clicar na caixa, sem depender do indicador padrão."""
        if index.data(ROLE_TIPO) != "transacao":
            return False

        if event.type() == QEvent.Type.MouseButtonPress:
            return True
        if event.type() == QEvent.Type.MouseButtonRelease:
            estado = index.data(Qt.ItemDataRole.CheckStateRole)
            marcado = estado in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
            return model.setData(
                index,
                Qt.CheckState.Unchecked if marcado else Qt.CheckState.Checked,
                Qt.ItemDataRole.CheckStateRole,
            )
        if event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Space,
            Qt.Key.Key_Select,
        ):
            estado = index.data(Qt.ItemDataRole.CheckStateRole)
            marcado = estado in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
            return model.setData(
                index,
                Qt.CheckState.Unchecked if marcado else Qt.CheckState.Checked,
                Qt.ItemDataRole.CheckStateRole,
            )
        return super().editorEvent(event, model, option, index)


class ColumnFilterPopup(QFrame):
    """Menu de filtro de cabeçalho com busca e múltipla seleção."""

    def __init__(self, opcoes, selecionados, ao_aplicar, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.ao_aplicar = ao_aplicar
        self.checks = {}
        self.setObjectName("filterPopup")
        self.setMinimumWidth(320)
        self.setMaximumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        self.busca = QLineEdit(placeholderText="Pesquisar valores…")
        self.busca.textChanged.connect(self._filtrar)
        layout.addWidget(self.busca)

        scroll = QScrollArea(widgetResizable=True)
        scroll.setMaximumHeight(300)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        conteudo = QWidget()
        self.lista = QVBoxLayout(conteudo)
        self.lista.setContentsMargins(2, 2, 2, 2)
        self.lista.setSpacing(2)
        for valor, rotulo in opcoes:
            botao = QPushButton(rotulo)
            botao.setObjectName("filterOption")
            botao.setCheckable(True)
            botao.setChecked(valor in selecionados)
            botao.setProperty("valor", valor)
            botao.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.lista.addWidget(botao)
            self.checks[valor] = botao
        self.lista.addStretch()
        scroll.setWidget(conteudo)
        layout.addWidget(scroll)

        acoes = QHBoxLayout()
        todos = QPushButton("Todos")
        todos.clicked.connect(lambda: self._marcar_todos(True))
        nenhum = QPushButton("Nenhum")
        nenhum.clicked.connect(lambda: self._marcar_todos(False))
        aplicar = QPushButton("Aplicar")
        aplicar.setObjectName("primaryButton")
        aplicar.clicked.connect(self._aplicar)
        acoes.addWidget(todos)
        acoes.addWidget(nenhum)
        acoes.addStretch()
        acoes.addWidget(aplicar)
        layout.addLayout(acoes)

    def _filtrar(self, termo):
        termo = termo.casefold().strip()
        for botao in self.checks.values():
            botao.setVisible(termo in botao.text().casefold())

    def _marcar_todos(self, marcado):
        for botao in self.checks.values():
            botao.setChecked(marcado)

    def _aplicar(self):
        self.ao_aplicar({valor for valor, botao in self.checks.items() if botao.isChecked()})
        self.close()


class JanelaLog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Histórico de transações removidas")
        self.resize(860, 600)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Arquivo: {LOG_PATH}"))
        texto = QTextEdit(readOnly=True)
        try:
            texto.setPlainText(LOG_PATH.read_text(encoding="utf-8"))
        except OSError as exc:
            texto.setPlainText(f"Não foi possível abrir o log: {exc}")
        layout.addWidget(texto)
        fechar = QPushButton("Fechar")
        fechar.clicked.connect(self.accept)
        layout.addWidget(fechar, alignment=Qt.AlignmentFlag.AlignRight)


class App(QMainWindow):
    """Janela principal nativa Qt, mantendo o mesmo banco e fluxo existente."""

    def __init__(self):
        super().__init__()
        self.filtros_coluna = {}
        self._popup_filtro = None
        self.configuracoes = QSettings("ControlePrecificacoes", "Relatorio218")
        self._larguras_iniciais_aplicadas = False
        self._tem_larguras_salvas = False
        self.setWindowTitle("PRECIFY By Allan Gustavo — Controle de Precificações")
        self.resize(1280, 760)
        self.setMinimumSize(980, 620)
        criar_banco()
        gerar_log_txt()
        self._criar_interface()
        self.atualizar_tela()

    def _criar_interface(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(3, 3, 3, 2)
        layout.setSpacing(3)
        self._criar_menu_e_barra_classicos()

        filtros = QHBoxLayout()
        filtros.setSpacing(5)
        filtros.addWidget(QLabel("Buscar:"))
        self.busca = QLineEdit(placeholderText="Transação, nota fiscal, filial ou fornecedor…")
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(self.atualizar_tela)
        filtros.addWidget(self.busca, 1)
        filtros.addWidget(self._botao("Limpar", "classicButton", self.limpar_filtros))
        filtros.addSpacing(8)
        filtros.addWidget(QLabel("Status:"))
        self.status = QComboBox()
        self.status.addItems(["Pendente", "NF Conferida", "NF Cancelada", "Todas"])
        self.status.setCurrentText("Pendente")
        self.status.currentTextChanged.connect(self.atualizar_tela)
        filtros.addWidget(self.status)
        faixa_filtros = QFrame()
        faixa_filtros.setObjectName("filterBar")
        faixa_filtros.setLayout(filtros)
        layout.addWidget(faixa_filtros)

        tabela_frame = QFrame()
        tabela_frame.setObjectName("tableFrame")
        tabela_layout = QVBoxLayout(tabela_frame)
        tabela_layout.setContentsMargins(1, 1, 1, 1)
        self.tabela = QTreeWidget()
        self.tabela.setObjectName("transactionsTable")
        self.tabela.setColumnCount(len(COLUNAS))
        self.tabela.setHeaderLabels([TITULOS[coluna] for coluna in COLUNAS])
        # A seta de expansão fica visível depois que os itens são carregados.
        # Além dela, o clique normal na NF também abre os itens.
        self.tabela.setRootIsDecorated(True)
        self.tabela.setItemsExpandable(True)
        # O alternado automático sobrepunha o fundo verde/vermelho dos itens.
        # As linhas neutras alternadas são pintadas manualmente abaixo.
        self.tabela.setAlternatingRowColors(False)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setUniformRowHeights(True)
        self.tabela.setIndentation(22)
        # A coluna de marcação usa uma caixa clássica verde, de alto contraste.
        # As demais recebem o fundo de status forte e legível.
        self.tabela.setItemDelegateForColumn(0, MarkDelegate(self.tabela))
        for indice in range(1, len(COLUNAS)):
            self.tabela.setItemDelegateForColumn(indice, ColorRowDelegate(self.tabela))
        self.tabela.itemDoubleClicked.connect(self._duplo_clique_tabela)
        self.tabela.itemExpanded.connect(self._manter_apenas_uma_nf_aberta)
        header = self.tabela.header()
        # Cada coluna mantém seu próprio tamanho. Ao arrastar uma divisória,
        # as demais não são comprimidas nem reajustadas automaticamente.
        header.setSectionsMovable(False)
        header.setSectionsClickable(True)
        header.setCascadingSectionResizes(False)
        header.setMinimumSectionSize(52)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        for indice in range(1, len(COLUNAS)):
            header.setSectionResizeMode(indice, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(False)
        header.sectionClicked.connect(self._cabecalho_clicado)
        for indice, largura in enumerate(LARGURAS_PADRAO):
            self.tabela.setColumnWidth(indice, largura)
        # A versão 2 ignora larguras gravadas antes da distribuição responsiva
        # da grade, evitando manter o espaço vazio de versões anteriores.
        self._tem_larguras_salvas = (
            self.configuracoes.value("grade/versao_larguras", "") == "2"
            and self._restaurar_larguras_colunas()
        )
        header.sectionResized.connect(self._salvar_larguras_colunas)
        self.tabela.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        tabela_layout.addWidget(self.tabela)
        layout.addWidget(tabela_frame, 1)

        self.rodape = QLabel("Pronto")
        self.rodape.setObjectName("statusBar")
        self.rodape.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.rodape)
        self._aplicar_estilo()

    def _criar_menu_e_barra_classicos(self):
        """Monta menu e atalhos no padrão compacto de sistemas clássicos."""
        menu = self.menuBar()
        menu.setNativeMenuBar(False)
        arquivo = menu.addMenu("Arquivo")
        arquivo.addAction(self._acao("Importar PDF", self.importar, QStyle.StandardPixmap.SP_DialogOpenButton))
        arquivo.addAction(self._acao("Exportar CSV", self.exportar, QStyle.StandardPixmap.SP_DialogSaveButton))
        arquivo.addSeparator()
        arquivo.addAction(self._acao("Sair", self.close, QStyle.StandardPixmap.SP_DialogCloseButton))

        operacoes = menu.addMenu("Operações")
        operacoes.addAction(self._acao("NF conferida", lambda: self.mudar_status("NF Conferida"), QStyle.StandardPixmap.SP_DialogApplyButton))
        operacoes.addAction(self._acao("Voltar a pendente", lambda: self.mudar_status("Pendente"), QStyle.StandardPixmap.SP_BrowserReload))
        operacoes.addAction(self._acao("NF cancelada", lambda: self.mudar_status("NF Cancelada"), QStyle.StandardPixmap.SP_MessageBoxCritical))
        operacoes.addSeparator()
        operacoes.addAction(self._acao("Mover para log", self.mover_selecionadas_para_log, QStyle.StandardPixmap.SP_TrashIcon))

        relatorios = menu.addMenu("Relatórios")
        relatorios.addAction(self._acao("Ver log", self.visualizar_log, QStyle.StandardPixmap.SP_FileDialogDetailedView))
        relatorios.addAction(self._acao("Restaurar colunas", self.restaurar_larguras_colunas, QStyle.StandardPixmap.SP_BrowserReload))

        barra = QToolBar("Atalhos")
        barra.setObjectName("classicToolbar")
        barra.setMovable(False)
        barra.setFloatable(False)
        barra.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, barra)

        marca = QFrame()
        marca.setObjectName("brandBlock")
        marca_layout = QHBoxLayout(marca)
        marca_layout.setContentsMargins(2, 1, 8, 1)
        marca_layout.setSpacing(4)
        logo = QLabel()
        imagem = QPixmap(str(LOGO_PATH))
        if not imagem.isNull():
            logo.setPixmap(imagem.scaled(
                42, 42,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        logo.setFixedSize(44, 44)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nome_marca = QLabel("<b>PRECIFY</b><br>By Allan Gustavo")
        nome_marca.setObjectName("brandName")
        marca_layout.addWidget(logo)
        marca_layout.addWidget(nome_marca)
        barra.addWidget(marca)
        barra.addSeparator()

        for acao in (
            self._acao("Importar\nPDF", self.importar, QStyle.StandardPixmap.SP_DialogOpenButton),
            self._acao("NF\nconferida", lambda: self.mudar_status("NF Conferida"), QStyle.StandardPixmap.SP_DialogApplyButton),
            self._acao("Voltar a\npendente", lambda: self.mudar_status("Pendente"), QStyle.StandardPixmap.SP_BrowserReload),
            self._acao("Mover para\nlog", self.mover_selecionadas_para_log, QStyle.StandardPixmap.SP_TrashIcon),
            self._acao("Ver\nlog", self.visualizar_log, QStyle.StandardPixmap.SP_FileDialogDetailedView),
            self._acao("Exportar\nCSV", self.exportar, QStyle.StandardPixmap.SP_DialogSaveButton),
            self._acao("NF\ncancelada", lambda: self.mudar_status("NF Cancelada"), QStyle.StandardPixmap.SP_MessageBoxCritical),
        ):
            barra.addAction(acao)
        barra.addSeparator()
        barra.addAction(self._acao("Restaurar\ncolunas", self.restaurar_larguras_colunas, QStyle.StandardPixmap.SP_BrowserReload))

    def _acao(self, texto, comando, icone):
        acao = QAction(self.style().standardIcon(icone), texto, self)
        acao.triggered.connect(comando)
        return acao

    def _botao(self, texto, nome, acao):
        botao = QPushButton(texto)
        botao.setObjectName(nome)
        botao.setCursor(Qt.CursorShape.PointingHandCursor)
        botao.clicked.connect(acao)
        return botao

    def _aplicar_estilo(self):
        self.setStyleSheet("""
            QMainWindow, QWidget#central { background: #EEEEEE; color: #202020; font-family: Tahoma; font-size: 11px; }
            QMenuBar { background: #E2E2E2; border-bottom: 1px solid #A8A8A8; padding: 1px; }
            QMenuBar::item { background: transparent; padding: 3px 7px; }
            QMenuBar::item:selected { background: #707070; color: white; }
            QMenu { background: #F7F7F7; border: 1px solid #9E9E9E; padding: 2px; }
            QMenu::item { padding: 4px 28px 4px 22px; }
            QMenu::item:selected { background: #707070; color: white; }
            QToolBar#classicToolbar { background: #E2E2E2; border-top: 1px solid #FFFFFF; border-bottom: 1px solid #A8A8A8; spacing: 1px; padding: 2px; }
            QToolButton { background: transparent; border: 1px solid transparent; padding: 2px 7px; min-width: 48px; color: #000000; }
            QToolButton:hover { background: #D6D6D6; border: 1px solid #9A9A9A; }
            QToolButton:pressed { background: #BDBDBD; border: 1px solid #666666; }
            QFrame#brandBlock { background: transparent; border: 0; }
            QLabel#brandName { color: #333333; font-size: 11px; line-height: 11px; min-width: 104px; }
            QFrame#filterBar { background: #EEEEEE; border: 1px solid #A8A8A8; padding: 3px; }
            QPushButton#classicButton { background: #E2E2E2; color: #000000; border: 1px solid #9A9A9A; border-radius: 0; padding: 3px 8px; }
            QPushButton#classicButton:hover { background: #D6D6D6; }
            QLineEdit, QComboBox { background: #FFFFFF; border: 1px solid #9A9A9A; border-radius: 0; padding: 3px 5px; min-height: 17px; }
            QLineEdit:focus, QComboBox:focus { border: 1px solid #606060; }
            QFrame#tableFrame { background: white; border: 1px solid #9A9A9A; border-radius: 0; }
            QTreeWidget#transactionsTable { background: white; border: none; outline: 0; }
            QTreeWidget#transactionsTable::item { min-height: 27px; border-bottom: 1px solid #D0D0D0; border-right: 1px solid #D0D0D0; padding: 1px 4px; }
            QTreeWidget#transactionsTable::item:selected { background: #707070; color: white; }
            QHeaderView::section { background: #D8D8D8; color: #202020; border: 1px solid #A0A0A0; border-top-color: #FFFFFF; border-left-color: #FFFFFF; padding: 5px 4px; font-weight: 700; }
            QHeaderView::section:hover { background: #C8C8C8; }
            QLabel#statusBar { background: #E2E2E2; border: 1px solid #A8A8A8; padding: 2px 5px; min-height: 14px; }
            QFrame#filterPopup { background: #F7F7F7; border: 1px solid #9A9A9A; border-radius: 0; }
            QPushButton#filterOption { text-align: left; background: transparent; border: 0; padding: 4px 6px; font-weight: 400; }
            QPushButton#filterOption:hover { background: #707070; color: white; }
            QPushButton#filterOption:checked { background: #D6D6D6; color: #000000; }
        """)

    def limpar_filtros(self):
        self.busca.clear()
        self.filtros_coluna.clear()
        self.atualizar_tela()

    def showEvent(self, evento):
        super().showEvent(evento)
        if not self._larguras_iniciais_aplicadas:
            self._larguras_iniciais_aplicadas = True
            # Neste momento o Qt já conhece a largura real da janela, inclusive
            # quando ela abre maximizada. A distribuição é feita apenas uma vez.
            QTimer.singleShot(0, self._aplicar_larguras_recomendadas)

    def _restaurar_larguras_colunas(self):
        """Recupera preferências válidas sem permitir uma grade desordenada."""
        salvo = self.configuracoes.value("grade/larguras", "")
        try:
            larguras = [int(valor) for valor in str(salvo).split(",")]
        except ValueError:
            larguras = []
        if len(larguras) != len(COLUNAS):
            return False
        for indice, largura in enumerate(larguras):
            if indice and largura >= 52:
                self.tabela.setColumnWidth(indice, largura)
        return True

    def _larguras_recomendadas(self):
        """Preenche o espaço disponível sem usar coluna em modo Stretch."""
        larguras = list(LARGURAS_PADRAO)
        espaco_extra = max(0, self.tabela.viewport().width() - sum(larguras) - 4)
        # A maior parte do espaço vai para fornecedor; os demais campos também
        # ganham leitura, preservando uma grade equilibrada em telas grandes.
        proporcoes = (0, 10, 10, 10, 3, 38, 12, 8, 9)
        for indice, proporcao in enumerate(proporcoes):
            larguras[indice] += round(espaco_extra * proporcao / 100)
        # Ajusta qualquer arredondamento sem tornar uma coluna automática.
        larguras[5] += self.tabela.viewport().width() - sum(larguras) - 4
        return larguras

    def _aplicar_larguras_recomendadas(self):
        if self._tem_larguras_salvas:
            return
        with QSignalBlocker(self.tabela.header()):
            for indice, largura in enumerate(self._larguras_recomendadas()):
                self.tabela.setColumnWidth(indice, largura)

    def _salvar_larguras_colunas(self, *_):
        larguras = [self.tabela.columnWidth(indice) for indice in range(len(COLUNAS))]
        self.configuracoes.setValue("grade/larguras", ",".join(map(str, larguras)))
        self.configuracoes.setValue("grade/versao_larguras", "2")

    def restaurar_larguras_colunas(self):
        """Volta à distribuição inicial, útil depois de muitos ajustes."""
        with QSignalBlocker(self.tabela.header()):
            for indice, largura in enumerate(self._larguras_recomendadas()):
                self.tabela.setColumnWidth(indice, largura)
        self.configuracoes.remove("grade/larguras")
        self.configuracoes.remove("grade/versao_larguras")
        self._tem_larguras_salvas = False
        self.rodape.setText("Larguras das colunas restauradas ao padrão.")

    def importar(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Selecione o relatório 218", "", "Arquivos PDF (*.pdf)")
        if not caminho:
            return
        try:
            novas, repetidas, ignoradas, relancadas, total_lido = importar_pdf(Path(caminho))
            self.atualizar_tela()
            if total_lido == 0:
                QMessageBox.warning(self, "Nenhuma transação", "Não foi possível localizar o campo Nº Trans. Ent. no PDF.")
                return
            mensagem = (
                f"Transações lidas no PDF: {total_lido}\nTransações novas: {len(novas)}\n"
                f"Transações já existentes: {len(repetidas)}\nIgnoradas (Nutriama): {len(ignoradas)}\n"
                f"Relançadas após cancelamento: {len(relancadas)}"
            )
            if novas:
                mensagem += "\n\nNovas transações:\n" + ", ".join(map(str, novas))
            QMessageBox.information(self, "Importação concluída", mensagem)
        except Exception as exc:
            QMessageBox.critical(self, "Erro ao importar", str(exc))

    def _ids_selecionados(self):
        marcados, selecionados = [], []
        for indice in range(self.tabela.topLevelItemCount()):
            item = self.tabela.topLevelItem(indice)
            if item.checkState(0) == Qt.CheckState.Checked:
                marcados.append(str(item.data(0, ROLE_ID)))
        for item in self.tabela.selectedItems():
            if item.data(0, ROLE_TIPO) == "transacao":
                selecionados.append(str(item.data(0, ROLE_ID)))
        return marcados or list(dict.fromkeys(selecionados))

    def _cabecalho_clicado(self, indice):
        if indice == 0:
            self._alternar_todos()
            return
        self._abrir_filtro_coluna(COLUNAS[indice], indice)

    def _alternar_todos(self):
        itens = [self.tabela.topLevelItem(i) for i in range(self.tabela.topLevelItemCount())]
        if not itens:
            return
        marcar = not all(item.checkState(0) == Qt.CheckState.Checked for item in itens)
        with QSignalBlocker(self.tabela):
            for item in itens:
                item.setCheckState(0, Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked)

    def mudar_status(self, novo_status):
        ids = self._ids_selecionados()
        if not ids:
            QMessageBox.warning(self, "Seleção necessária", "Marque ou selecione ao menos uma transação.")
            return
        if novo_status == "NF Cancelada":
            resposta = QMessageBox.question(self, "Confirmar cancelamento", f"Marcar {len(ids)} NF(s) como cancelada(s)?\n\nVocê poderá voltar uma NF cancelada para Pendente depois.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if resposta != QMessageBox.StandardButton.Yes:
                return
        try:
            atualizar_status(ids, novo_status)
            self.atualizar_tela()
        except Exception as exc:
            QMessageBox.critical(self, "Erro ao atualizar status", str(exc))

    def mover_selecionadas_para_log(self):
        ids = self._ids_selecionados()
        if not ids:
            QMessageBox.warning(self, "Seleção necessária", "Marque ou selecione ao menos uma transação.")
            return
        resposta = QMessageBox.question(self, "Confirmar movimentação para log", f"Deseja mover {len(ids)} transação(ões) para o log?\n\nEssa ação é definitiva: elas não poderão ser recuperadas nem por uma nova importação de PDF.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if resposta != QMessageBox.StandardButton.Yes:
            return
        try:
            mover_para_log(ids)
            self.atualizar_tela()
            self.rodape.setText(f"{len(ids)} transação(ões) movida(s) definitivamente para o log.")
        except sqlite3.IntegrityError:
            QMessageBox.critical(self, "Erro ao mover para o log", "Uma ou mais transações já estão registradas no log.")

    def visualizar_log(self):
        gerar_log_txt()
        JanelaLog(self).exec()

    def exportar(self):
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar relatório", "", "Arquivo CSV (*.csv)")
        if not caminho:
            return
        if not caminho.lower().endswith(".csv"):
            caminho += ".csv"
        try:
            exportar_csv(caminho, self.status.currentText(), self.filtros_coluna)
            QMessageBox.information(self, "Exportação concluída", f"Arquivo salvo em:\n{caminho}")
        except Exception as exc:
            QMessageBox.critical(self, "Erro ao exportar", str(exc))

    def _duplo_clique_tabela(self, item, _coluna):
        """Copia a transação e abre os itens da NF selecionada."""
        if item.data(0, ROLE_TIPO) != "transacao":
            return
        QApplication.clipboard().setText(str(item.text(1)))
        self._abrir_itens(item)
        if item.childCount():
            self.rodape.setText(f"Nº Trans. Ent. {item.text(1)} copiado para a área de transferência.")

    def _abrir_itens(self, item):
        """Carrega detalhes uma vez e deixa a NF aberta para leitura."""
        self._manter_apenas_uma_nf_aberta(item)
        if item.data(0, ROLE_CARREGADO):
            if item.childCount():
                item.setExpanded(True)
        else:
            self._carregar_itens(item)

    def _manter_apenas_uma_nf_aberta(self, nf_atual):
        """Recolhe outras NFs, evitando que a grade fique poluída."""
        if nf_atual.data(0, ROLE_TIPO) != "transacao":
            return
        for indice in range(self.tabela.topLevelItemCount()):
            outra_nf = self.tabela.topLevelItem(indice)
            if outra_nf is not nf_atual and outra_nf.isExpanded():
                outra_nf.setExpanded(False)

    def _carregar_itens(self, pai):
        transacao_id = int(pai.data(0, ROLE_ID))
        with conectar() as conn:
            itens = conn.execute("""
                SELECT codigo_produto, descricao, embalagem, unidade, quantidade,
                       preco_unitario, custo_final_anterior, custo_final_atual, status
                FROM itens_transacao WHERE transacao_id=? ORDER BY descricao
            """, (transacao_id,)).fetchall()
        pai.setData(0, ROLE_CARREGADO, True)
        if not itens:
            self.rodape.setText("Esta transação não possui itens vinculados.")
            return False
        cab = QTreeWidgetItem(pai, ["", "Código", "Produto", "Qtd.", "P. Unit.", "Custo Atual", "Custo Ant.", "", ""])
        cab.setData(0, ROLE_TIPO, "cabecalho_item")
        self._pintar_linha(cab, "#CBD5E1", "#334155")
        for registro in itens:
            filho = QTreeWidgetItem(pai, ["", registro["codigo_produto"], registro["descricao"], str(registro["quantidade"] or ""), _moeda(registro["preco_unitario"]), _moeda(registro["custo_final_atual"]), _moeda(registro["custo_final_anterior"]), "", ""])
            filho.setData(0, ROLE_TIPO, "item")
            self._pintar_linha(
                filho,
                "#4ADE80" if registro["status"] == "Conferido" else "#F87171",
                "#052E16" if registro["status"] == "Conferido" else "#450A0A",
            )
        pai.setExpanded(True)
        return True

    @staticmethod
    def _pintar_linha(item, fundo, texto):
        for coluna in range(len(COLUNAS)):
            item.setBackground(coluna, QColor(fundo))
            item.setForeground(coluna, QColor(texto))
            item.setTextAlignment(coluna, int(Qt.AlignmentFlag.AlignCenter))

    def atualizar_tela(self):
        if not hasattr(self, "tabela"):
            return
        self._atualizar_cabecalhos()
        with QSignalBlocker(self.tabela):
            self.tabela.clear()
            dados = buscar_transacoes(status=self.status.currentText(), termo=self.busca.text(), filtros=self.filtros_coluna)
            for indice, row in enumerate(dados):
                item = QTreeWidgetItem(self.tabela, ["", str(row["numero_transacao"]), _data(row["data_entrada"], "%Y-%m-%d", "%d/%m/%Y"), row["nota_fiscal"] or "", str(row["filial"] or ""), row["fornecedor"] or "", _moeda(row["valor_total"]), row["status"], _data(row["data_precificacao"], "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M")])
                item.setData(0, ROLE_TIPO, "transacao")
                item.setData(0, ROLE_ID, row["id"])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                item.setCheckState(0, Qt.CheckState.Unchecked)
                for coluna in range(len(COLUNAS)):
                    item.setTextAlignment(coluna, int(Qt.AlignmentFlag.AlignCenter))
                if row["status"] == "NF Cancelada":
                    self._pintar_linha(item, "#EF4444", "#FFFFFF")
                elif row["relancada_apos_cancelamento"]:
                    self._pintar_linha(item, "#FACC15", "#422006")
                elif indice % 2:
                    self._pintar_linha(item, "#E8E8E8", "#202020")
        filtros_ativos = len(self.filtros_coluna) + bool(self.busca.text().strip())
        sufixo = f"  •  {filtros_ativos} filtro(s) ativo(s)" if filtros_ativos else ""
        self.rodape.setText(f"{len(dados)} transação(ões) exibida(s). Banco de dados: {DB_PATH.name}{sufixo}")

    def _atualizar_cabecalhos(self):
        titulos = dict(TITULOS)
        titulos["data_prec"] = "Data de Status" if self.status.currentText() == "Todas" else "Data da Conferência"
        for indice, coluna in enumerate(COLUNAS):
            marcador = "" if coluna == "marcado" else ("  ▼*" if coluna in self.filtros_coluna else "  ▼")
            self.tabela.headerItem().setText(indice, titulos[coluna] + marcador)

    def _valor_e_rotulo_filtro(self, row, coluna):
        if coluna == "transacao":
            return str(row["numero_transacao"]), str(row["numero_transacao"])
        if coluna == "data":
            valor = row["data_entrada"] or ""
            return valor, _data(valor, "%Y-%m-%d", "%d/%m/%Y") or "(vazio)"
        if coluna == "nota":
            valor = row["nota_fiscal"] or ""
        elif coluna == "filial":
            valor = "" if row["filial"] is None else str(row["filial"])
        elif coluna == "fornecedor":
            valor = row["fornecedor"] or ""
        elif coluna == "valor":
            valor = "" if row["valor_total"] is None else str(row["valor_total"])
            return valor, _moeda(row["valor_total"]) or "(vazio)"
        elif coluna == "status":
            valor = row["status"] or ""
        else:
            valor = (row["data_precificacao"] or "")[:10]
            return valor, _data(valor, "%Y-%m-%d", "%d/%m/%Y") or "(vazio)"
        return valor, valor or "(vazio)"

    def _opcoes_filtro(self, coluna):
        outros = {nome: valores for nome, valores in self.filtros_coluna.items() if nome != coluna}
        opcoes = {}
        for row in buscar_transacoes(status=self.status.currentText(), termo=self.busca.text(), filtros=outros):
            valor, rotulo = self._valor_e_rotulo_filtro(row, coluna)
            opcoes[valor] = rotulo
        return sorted(opcoes.items(), key=lambda item: item[1].casefold())

    def _abrir_filtro_coluna(self, coluna, indice):
        if self._popup_filtro:
            self._popup_filtro.close()
        opcoes = self._opcoes_filtro(coluna)
        disponiveis = {valor for valor, _ in opcoes}
        selecionados = set(self.filtros_coluna.get(coluna, disponiveis)) & disponiveis

        def aplicar(valores):
            if valores == disponiveis:
                self.filtros_coluna.pop(coluna, None)
            else:
                self.filtros_coluna[coluna] = valores
            self.atualizar_tela()

        self._popup_filtro = ColumnFilterPopup(opcoes, selecionados, aplicar, self)
        header = self.tabela.header()
        posicao = header.mapToGlobal(QPoint(header.sectionPosition(indice), header.height()))
        tela = QApplication.primaryScreen().availableGeometry()
        self._popup_filtro.adjustSize()
        x = min(posicao.x(), tela.right() - self._popup_filtro.width() - 8)
        y = min(posicao.y(), tela.bottom() - self._popup_filtro.height() - 8)
        self._popup_filtro.move(max(tela.left() + 8, x), max(tela.top() + 8, y))
        self._popup_filtro.show()
        self._popup_filtro.busca.setFocus()
