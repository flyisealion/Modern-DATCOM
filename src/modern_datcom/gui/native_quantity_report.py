"""Searchable all-quantity view backed by the same records as Excel export."""
from ..ui_language import tr
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Signal
from PySide6.QtGui import QTextDocument, QAbstractTextDocumentLayout, QPalette, QColor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLineEdit, QLabel, QTableView,
                               QHeaderView, QStyledItemDelegate, QStyleOptionViewItem, QStyle)

from ..native_quantity_report import quantity_report
from ..native_result_catalog import HEADERS, symbol_parts
from ..native_result_labels import KINDS, case_label, configuration_label

REPORT_HEADERS = (*HEADERS, tr("迎角 α [deg]"), tr("マッハ数"), tr("対象・機体構成"), tr("ケース名"), tr("出力種別"), tr("操舵・動力等の条件"), tr("原文行"))


class QuantityReportModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows = ()
        self.configurations = {}

    def bind(self, output, labels=(), fixed_stick=None, level_flight=()):
        self.beginResetModel()
        self.rows = quantity_report(output, fixed_stick, level_flight) if output is not None else ()
        self.configurations = {str(i): f"{label.scope} ｜ {label.configuration}" for i,label in enumerate(labels,1)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(REPORT_HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return REPORT_HEADERS[section] if orientation == Qt.Orientation.Horizontal else str(section + 1)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry = self.rows[index.row()]
        record = entry.coefficient
        if role == Qt.ItemDataRole.UserRole and index.column() == 0:
            return record.symbol_html
        if role == Qt.ItemDataRole.ToolTipRole:
            if index.column() in (8,9,10):
                return (entry.context.get("configuration"), entry.context.get("case_id"), entry.kind)[index.column()-8]
            return tr('{0}\n{1}\n原文行: {2}').format(record.meaning, record.display_status, record.source_line or tr('なし'))
        if role == Qt.ItemDataRole.DisplayRole:
            heading = entry.context.get("configuration")
            title = entry.context.get("case_id")
            values = ("".join(p for p, _ in symbol_parts(record.symbol_html)), record.meaning,
                      record.datcom_symbol, record.display_value, record.unit, record.display_status,
                      record.alpha, entry.context.get("flight", {}).get("MACH", {}).get("value"),
                      self.configurations.get(entry.table_number) or (configuration_label(heading) if heading else None),
                      case_label(title) if title else None, KINDS.get(entry.kind, entry.kind),
                      entry.condition, record.source_line or None)
            value = values[index.column()]
            return "—" if value is None else str(value)


class MathSymbolDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        document = QTextDocument()
        document.setDefaultFont(opt.font)
        document.setHtml(index.data(Qt.ItemDataRole.UserRole) or "—")
        painter.save()
        painter.translate(opt.rect.left() + 4, opt.rect.top() + (opt.rect.height()-document.size().height())/2)
        context = QAbstractTextDocumentLayout.PaintContext()
        if opt.state & QStyle.StateFlag.State_Selected:
            # Match the explicit selection style below. Windows' native inactive
            # selection background does not always match HighlightedText.
            context.palette.setColor(QPalette.ColorRole.Text, QColor("#102f50"))
        document.documentLayout().draw(painter, context)
        painter.restore()


class QuantityReportView(QWidget):
    row_selected = Signal(object)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(tr("全ケース・全迎角。「動力込み」「フラップ」「ロール」「静的余裕」「重心範囲」などで検索できます。")))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("量・意味・DATCOM記号・構成などで検索"))
        layout.addWidget(self.search)
        self.model = QuantityReportModel()
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.table = QTableView()
        self.table.setStyleSheet("QTableView::item:selected { background-color: #dcecff; color: #102f50; }")
        self.table.setModel(self.proxy)
        self.table.setItemDelegateForColumn(0, MathSymbolDelegate(self.table))
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for col, width in enumerate((130, 350, 200, 130, 175, 220, 120, 90, 330, 330, 160, 230, 100)):
            self.table.setColumnWidth(col, width)
        layout.addWidget(self.table, 1)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.table.selectionModel().currentChanged.connect(self.selected)

    def bind(self, output, labels=(), fixed_stick=None, level_flight=()):
        self.search.clear()
        self.model.bind(output, labels, fixed_stick, level_flight)

    def selected(self, current, previous):
        if current.isValid():
            row = self.proxy.mapToSource(current).row()
            self.row_selected.emit(self.model.rows[row])
