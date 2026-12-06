"""Source-backed advanced input for every native namelist; no aero defaults."""
from ..ui_language import tr
import re
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QLineEdit,
    QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QPlainTextEdit,QTabWidget,QSpinBox,
    QDialogButtonBox,QListWidget)
from ..native_cards import SCHEMA,TITLES,CONTROLS,group_spec,field_meaning,namelist_card,control_card,insert_card
from ..native_preview import CASE_END
from ..native_weight import WEIGHT_CHOICES, deck_force_unit, weight_value
from .native_input_colors import color_item,input_kind


class NativeCardsDialog(QDialog):
    def __init__(self,inspector):
        super().__init__(inspector);self.inspector=inspector;self.pending=None;self.original_values={}
        self.setWindowTitle(tr('Original DATCOM — 全入力項目・制御カード'));self.resize(1100,780)
        layout=QVBoxLayout(self)
        note=QLabel(tr('原版の23 NAMELIST・436項目を追加・上書きできます。空欄は未指定（0ではありません）。\n'
            '入力可能と計算の適用可能範囲は別です。PROPWR・JETPWR の寸法は「選択ケースへ反映」後、入力形状の3D・三面図で確認できます。\n'
            '数値はデッキ指定単位、角度は原版のdegree入力です。DERIVは出力微係数の単位のみ変更します。'))
        note.setWordWrap(True);layout.addWidget(note)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        from PySide6.QtWidgets import QWidget
        fields=QWidget();fl=QVBoxLayout(fields);bar=QHBoxLayout();fl.addLayout(bar)
        self.group=QComboBox()
        for name in TITLES:self.group.addItem(name+' — '+tr(TITLES[name]),name)
        bar.addWidget(self.group,1);bar.addWidget(QLabel(tr('EXPR対象Mach番号')))
        self.expr=QSpinBox();self.expr.setRange(1,20);bar.addWidget(self.expr)
        self.search=QLineEdit();self.search.setPlaceholderText(tr('項目名・説明で絞り込み'));fl.addWidget(self.search)
        self.source=QLabel();fl.addWidget(self.source)
        self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels([tr('変数'),tr('型 / 最大要素数'),tr('入力値（空欄は保持）'),tr('意味 / 原典')])
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0,110);self.table.setColumnWidth(1,120);self.table.setColumnWidth(2,260)
        fl.addWidget(self.table,1)
        self.array_button=QPushButton(tr('選択した配列を一覧表で編集 / 貼り付け'))
        self.array_button.clicked.connect(self.array_edit);fl.addWidget(self.array_button)
        self.tabs.addTab(fields,tr('NAMELIST全項目'))
        controls=QWidget();cl=QVBoxLayout(controls)
        self.control=QComboBox()
        for name,meaning in CONTROLS.items():self.control.addItem(name+' — '+tr(meaning),name)
        cl.addWidget(self.control);self.argument=QLineEdit();self.argument.setPlaceholderText(tr('CASEID / DUMP / NACA の引数'));cl.addWidget(self.argument)
        self.control_help=QLabel();self.control_help.setWordWrap(True);cl.addWidget(self.control_help)
        cl.addWidget(QLabel(tr('このケースに明示された制御カード（NEXT CASEは境界のため削除対象外）')))
        self.existing=QListWidget();cl.addWidget(self.existing,1)
        remove=QPushButton(tr('選択した制御カードを削除するプレビュー'));remove.clicked.connect(self.remove_control);cl.addWidget(remove)
        new=QPushButton(tr('末尾に新規ケースを追加'));new.clicked.connect(self.new_case);cl.addWidget(new)
        self.tabs.addTab(controls,tr('出力要求・制御カード'))
        self.preview_button=QPushButton(tr('入力の変更内容をプレビュー'));self.preview_button.clicked.connect(self.preview);layout.addWidget(self.preview_button)
        self.preview_text=QPlainTextEdit();self.preview_text.setReadOnly(True);self.preview_text.setMaximumHeight(160);layout.addWidget(self.preview_text)
        self.message=QLabel();self.message.setWordWrap(True);layout.addWidget(self.message)
        self.apply_button=QPushButton(tr('選択ケースへ反映'));self.apply_button.clicked.connect(self.apply);layout.addWidget(self.apply_button)
        show_shape=QPushButton(tr('入力形状を表示（3D・三面図）'));show_shape.clicked.connect(inspector.show_shape);layout.addWidget(show_shape)
        close=QPushButton(tr('閉じる'));close.clicked.connect(self.close);layout.addWidget(close)
        self.group.currentIndexChanged.connect(self.reload);self.expr.valueChanged.connect(self.reload)
        self.table.itemChanged.connect(self.invalidate);self.search.textChanged.connect(self.filter)
        self.control.currentIndexChanged.connect(self.control_changed);self.argument.textChanged.connect(self.invalidate)
        self.tabs.currentChanged.connect(self.invalidate)
        inspector.editor.textChanged.connect(self.reload);inspector.picker.currentIndexChanged.connect(self.reload)
        self.control_changed();self.reload()

    def group_name(self):
        g=self.group.currentData();return f'EXPR{self.expr.value():02d}' if g=='EXPR' else g

    def invalidate(self,*_):
        self.pending=None;self.preview_text.clear();self.apply_button.setEnabled(False)
        self.message.setText(tr('変更した項目だけを原版カードにします。要素数のNX / NALPHA / NDELTA / NPTS等は別途明示してください。'))

    def reload(self,*_):
        self.invalidate();name=self.group_name();spec=group_spec(name)
        self.expr.setEnabled(self.group.currentData()=='EXPR')
        index=self.inspector.picker.currentIndex()
        self.case=self.inspector.cases[index] if 0<=index<len(self.inspector.cases) else None
        self.source.setText(tr('入力単位: {0} / 角度: degree\u3000{1} — datcom.f:{2} / 最大有効8桁').format(self.case.unit if self.case else tr('ft（原版既定）'), spec['routine'], spec['source_line']))
        self.original_values={}
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
            self.table.setRowCount(len(spec['fields']))
            self.weight_row = None
            for row,f in enumerate(spec['fields']):
                current=''
                if self.case:
                    matches=[v for v in self.case.fields if v.group==name and v.name.split('(')[0]==f['name']]
                    if matches:
                        numbers=self.case.vector(name,f['name']) if f['type']=='real' else []
                        current=', '.join(str(v) for v in numbers) if numbers and None not in numbers else matches[-1].value
                self.original_values[f['name']]=current
                meaning=tr(field_meaning(name,f['name'])[1])
                if name == 'FLTCON' and f['name'] == 'WT' and (not self.case or self.case.unit in ('m','cm','ft','in')):
                    self.weight_row = row
                    self.native_weight_unit = deck_force_unit(self.case.unit if self.case else 'ft')
                    self.weight_unit = QComboBox()
                    for label, unit in WEIGHT_CHOICES:
                        self.weight_unit.addItem(tr(label), unit)
                    self.edit_weight_unit = self.native_weight_unit
                    self.weight_unit.setCurrentIndex(self.weight_unit.findData(self.edit_weight_unit))
                    self.table.setCellWidget(row, 1, self.weight_unit)
                    self.weight_unit.currentIndexChanged.connect(self.change_weight_unit)
                for col,val in enumerate((f['name'],f"{f['type']} / {f['count']}",current,meaning)):
                    item=QTableWidgetItem(val)
                    if col!=2:item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    else:color_item(item,input_kind(name,f['name']))
                    self.table.setItem(row,col,item)
        if self.weight_row is not None:
            self.weight_unit.setCurrentIndex(self.weight_unit.findData(self.inspector.weight_units.value))
        self.filter();self.refresh_controls()

    def change_weight_unit(self):
        target = self.weight_unit.currentData()
        item = self.table.item(self.weight_row, 2)
        try:
            updated = weight_value(item.text(), self.edit_weight_unit, target)
            original = self.original_values['WT']
            try:
                original = weight_value(original, self.edit_weight_unit, target)
            except ValueError:
                pass  # A replacement for an invalid raw WT is still editable.
        except ValueError as exc:
            with QSignalBlocker(self.weight_unit):
                self.weight_unit.setCurrentIndex(self.weight_unit.findData(self.edit_weight_unit))
            self.invalidate()
            self.message.setText(tr(str(exc)))
            return
        self.original_values['WT'] = original
        self.edit_weight_unit = target
        item.setText(updated)
        self.invalidate()

    def filter(self,*_):
        query=self.search.text().casefold().strip()
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row,bool(query) and not any(query in self.table.item(row,c).text().casefold() for c in (0,3)))

    def control_changed(self,*_):
        kind=self.control.currentData();self.invalidate()
        self.argument.setEnabled(kind in ('CASEID','DUMP','NACA'))
        extra=tr('\n利用可能配列: ')+', '.join(SCHEMA['dump_identifiers']) if kind=='DUMP' else ''
        self.control_help.setText(tr(CONTROLS[kind])+extra)

    def refresh_controls(self):
        self.existing.clear();self.control_ranges=[]
        text=self.inspector.editor.toPlainText();idx=self.inspector.picker.currentIndex()
        if not self.case:return
        start=([0]+[m.end() for m in CASE_END.finditer(text)])[idx]
        for m in re.finditer(r'(?m)^\S[^\r\n]*(?:\r?\n|$)',text[start:self.case.insert_at]):
            line=m[0].strip()
            if any(line==k or line.startswith(k+' ') for k in CONTROLS) or line.startswith('NACA'):
                self.existing.addItem(line);self.control_ranges.append((start+m.start(),start+m.end()))

    def prepare(self,new_text,description):
        self.pending=(self.inspector.editor.toPlainText(),new_text)
        self.preview_text.setPlainText(description);self.apply_button.setEnabled(True)
        self.message.setText(tr('表示内容を確認して反映してください。空力結果は失効します。SAVE継承先にも影響します。Ctrl+Zで取り消せます。'))

    def preview(self):
        self.invalidate()
        try:
            if self.tabs.currentIndex()==0:
                values={self.table.item(r,0).text():self.table.item(r,2).text() for r in range(self.table.rowCount())
                    if self.table.item(r,2).text()!=self.original_values[self.table.item(r,0).text()]}
                if self.weight_row is not None and 'WT' in values:
                    values['WT'] = weight_value(values['WT'], self.edit_weight_unit, self.native_weight_unit)
                card=namelist_card(self.group_name(),values)
            else:card=control_card(self.control.currentData(),self.argument.text() if self.argument.isEnabled() else '')
            text=self.inspector.editor.toPlainText();self.prepare(insert_card(text,self.inspector.picker.currentIndex(),card),card)
        except ValueError as exc:self.message.setText(tr('反映不可: ')+tr(str(exc)))

    def remove_control(self):
        row=self.existing.currentRow()
        if row<0:return
        text=self.inspector.editor.toPlainText();start,end=self.control_ranges[row]
        self.prepare(text[:start]+text[end:],tr('削除: ')+text[start:end])

    def new_case(self):
        text=self.inspector.editor.toPlainText()
        suffix='' if re.search(r'NEXT CASE\s*$',text) else '\nNEXT CASE\n'
        suffix+='\nCASEID NEW CASE\nNEXT CASE\n'
        self.prepare(text+suffix,tr('末尾へ追加:\n')+suffix)

    def apply(self):
        if not self.pending:return
        before,after=self.pending;editor=self.inspector.editor
        if editor.toPlainText()!=before:self.reload();return
        cursor=editor.textCursor();cursor.beginEditBlock();cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(after);cursor.endEditBlock()
        self.message.setText(tr('反映しました。空力計算は再実行してください。'))

    def array_edit(self):
        row=self.table.currentRow()
        if row<0:return
        f=group_spec(self.group_name())['fields'][row]
        if f['count']==1:
            self.table.editItem(self.table.item(row,2));return
        dialog=QDialog(self);dialog.setWindowTitle(tr('{0}.{1} — 最大{2}点').format(self.group_name(), f['name'], f['count']))
        dialog.resize(430,540);layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel(tr('1行1要素。末尾の空欄は未指定。途中の空欄は不可。')))
        table=QTableWidget(f['count'],1);table.setHorizontalHeaderLabels([tr('値（デッキ指定単位）')]);layout.addWidget(table,1)
        values=re.split(r'[,\s]+',self.table.item(row,2).text().strip())
        for i in range(f['count']):
            item=QTableWidgetItem(values[i] if i<len(values) else '');color_item(item,input_kind(self.group_name(),f['name']));table.setItem(i,0,item)
        status=QLabel();layout.addWidget(status)
        paste=QPushButton(tr('クリップボードから貼り付け（1列）'));layout.addWidget(paste)
        def clipboard():
            from PySide6.QtWidgets import QApplication
            vs=re.split(r'[,、\s]+',QApplication.clipboard().text().strip())
            if len(vs)>f['count']:status.setText(tr('最大要素数を超えています。'));return
            for i in range(f['count']):table.item(i,0).setText(vs[i] if i<len(vs) else '')
        paste.clicked.connect(clipboard)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons)
        buttons.rejected.connect(dialog.reject)
        def accept():
            vs=[table.item(i,0).text().strip() for i in range(f['count'])]
            while vs and not vs[-1]:vs.pop()
            if '' in vs:status.setText(tr('途中に空欄があります。未指定値を0に置き換えることはしません。'));return
            self.table.item(row,2).setText(', '.join(vs));dialog.accept()
        buttons.accepted.connect(accept);dialog.exec();dialog.deleteLater()
