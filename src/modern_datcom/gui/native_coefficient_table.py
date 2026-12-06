"""Annotated view of the printed Digital DATCOM result fields, Volume I §6.1."""
from ..ui_language import tr
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (QComboBox, QHeaderView, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..native_result_catalog import FIELDS, HEADERS, coefficient_records

SYMBOL, MEANING, DATCOM, VALUE, UNIT, STATUS = range(6)


class CoefficientList(QWidget):
    field_selected = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.output = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        controls.addWidget(QLabel(tr("迎角 α [°]")))
        self.angle = QComboBox()
        self.angle.setAccessibleName(tr("係数一覧の迎角"))
        controls.addWidget(self.angle)
        self.source = QLabel()
        controls.addWidget(self.source)
        controls.addStretch()
        layout.addLayout(controls)
        self.grid = QTableWidget(0, len(HEADERS))
        self.grid.setHorizontalHeaderLabels(HEADERS)
        self.grid.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.grid.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.grid.verticalHeader().hide()
        header = self.grid.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(MEANING, QHeaderView.ResizeMode.Stretch)
        self.grid.setMinimumWidth(500)
        self.grid.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.grid, 1)
        self.angle.currentIndexChanged.connect(self.update_values)
        self.grid.currentCellChanged.connect(self.notify_selection)

    def bind(self, table):
        self.output = table
        with QSignalBlocker(self.angle), QSignalBlocker(self.grid):
            self.angle.clear()
            self.grid.setRowCount(0)
            self.source.clear()
            if table is None:
                return
            page = "§6.1.4 p.96" if table.kind == "dynamic" else "§6.1.3 pp.94–95"
            self.source.setText("Digital DATCOM Vol. I  " + page)
            self.source.setToolTip(tr("無次元ピッチ角速度 q c̄/(2V∞)、迎角変化率 α̇ c̄/(2V∞)、"
                "ロール角速度 p b/(2V∞)、ヨー角速度 r b/(2V∞)。c̄ は基準縦長、b は基準横長。")
                if table.kind == "dynamic" else tr("原典の出力名と数学記号の対応"))
            self.angle.addItems([r["values"]["ALPHA"]["raw"].strip() for r in table.rows])
            fields = table.columns[1:]
            self.grid.setRowCount(len(fields))
            for row, key in enumerate(fields):
                symbol, meaning = FIELDS.get(key, ("—", tr("定義未登録")))
                for col in (MEANING, DATCOM, VALUE, UNIT, STATUS):
                    self.grid.setItem(row, col, QTableWidgetItem())
                label = QLabel(symbol)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setAccessibleName(key + " " + meaning)
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                self.grid.setCellWidget(row, SYMBOL, label)
        self.update_values()

    def update_values(self):
        index = self.angle.currentIndex()
        if self.output is None or index < 0:
            return
        for row, record in enumerate(coefficient_records(self.output, index)):
            for col, value in ((MEANING, record.meaning), (DATCOM, record.datcom_symbol),
                               (VALUE, record.display_value), (UNIT, record.unit),
                               (STATUS, record.display_status)):
                item = self.grid.item(row, col)
                item.setText(value)
                item.setToolTip(record.meaning if col == MEANING else
                                tr('{0} · 原文 {1} 行').format(record.status, record.source_line))
        self.notify_selection()

    def notify_selection(self):
        row = self.grid.currentRow()
        if self.output is not None and row >= 0 and self.angle.currentIndex() >= 0:
            self.field_selected.emit(self.output.columns[row + 1], self.angle.currentIndex())
