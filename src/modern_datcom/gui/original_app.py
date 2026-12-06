"""Original DATCOM input/execution/results GUI. All coefficients come from the exe."""
from __future__ import annotations
from ..ui_language import tr
import argparse
import csv
import json
import os
from pathlib import Path
import shutil
import sys
import threading

from PySide6.QtCore import Qt, QPointF, QSignalBlocker, QStandardPaths, QThread, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPen, QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
    QFileDialog, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
    QDialog, QDialogButtonBox, QFormLayout, QLineEdit,
    QPushButton, QSizePolicy, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget)

from .workbench_commands import SingleLineLabel, install_commands
from .native_views import DeckInspector, ResultTree
from .native_coefficient_table import CoefficientList, FIELDS
from .native_quantity_report import QuantityReportView
from .native_study import PrecheckDialog, StudyView
from ..native_aircraft_examples import AIRCRAFT_DIR
from ..native_study import check_deck, condition, context_label
from ..native_result_labels import WHOLE, case_label, flight_label, result_labels
from modern_datcom.native_result_excel import export_result_excel
from modern_datcom.build_info import load_build_info
from modern_datcom.native_backend import (NativeEngine, NativeRunRequest, NativeResultLifecycle,
    NativeRunResult, digest, quantity_unit, run_native, table_series, write_json)
from modern_datcom.native_input import common_aircraft_deck
from modern_datcom.native_cards import decimal_deck
from modern_datcom.body_profiles import RECORD, MARKER


def resource_root():
    return Path(sys._MEIPASS) if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[3]


class NativeWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)
    def __init__(self, request, destination, parent=None):
        super().__init__(parent);self.request=request;self.destination=destination;self.cancel_event=threading.Event()
    def run(self):
        try:
            result=run_native(self.request,self.destination,cancel=self.cancel_event)
            from ..native_surface_centers import collect_centers
            try:
                collect_centers(self.request,result,self.cancel_event)
            except (OSError, ValueError) as exc:
                result.metadata["surface_centers"]=dict(status="UNAVAILABLE",reason=tr(str(exc)),records=[])
                write_json(result.archive/"run.json",result.metadata)
            if result.successful and self.cancel_event.is_set():
                self.failed.emit(tr("計算を中止しました。"))
                return
            self.completed.emit(result)
        except Exception as exc:self.failed.emit(f'{type(exc).__name__}: {exc}')


class NativePlot(QWidget):
    picked = Signal(int,int)
    def __init__(self):
        super().__init__();self.points=();self.quantity='';self.unit=''
        self.series=();self.hits=[];self.caption=''
        self.setMinimumHeight(85 + 5*self.fontMetrics().height())
        self.setAccessibleName('Original Digital DATCOM coefficient plot')
    def bind(self, table=None, quantity=''):
        self.source_table=table
        self.series=();self.hits=[];self.caption=context_label(table) if table else ''
        self.points=table_series(table,quantity) if table is not None and quantity else ()
        self.quantity=quantity;self.unit=quantity_unit(table,quantity) if table is not None and quantity else ''
        self.update()
    def show_curves(self,curves):
        self.series=curves
        self.points=curves[0].points
        self.quantity=curves[0].quantity
        self.unit=curves[0].unit
        self.caption=''
        self.hits=[]
        self.update()

    def mousePressEvent(self,event):
        if self.hits:
            delta,series,row=min(((event.position()-pos).manhattanLength(),s,r) for pos,s,r in self.hits)
            if delta<=14:
                self.picked.emit(series,row)

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(),QColor('white'));p.setPen(QColor('#253044'))
        p.drawText(12,22,f'{self.quantity} [{self.unit}]  {self.caption}' if self.quantity else tr('グラフ'))
        sets=[c.points for c in self.series] or [self.points]
        valid=[point for points in sets for point in points if point is not None]
        self.hits=[]
        if not valid:p.drawText(20,75,'No current numerical result. NDM / NA / blank are not zero.');return
        xmin=min(a for a,v in valid);xmax=max(a for a,v in valid)
        ymin=min(v for a,v in valid);ymax=max(v for a,v in valid)
        if xmin==xmax:xmin-=1;xmax+=1
        if ymin==ymax:ymin-=1;ymax+=1
        dy=(ymax-ymin)*.08;ymin-=dy;ymax+=dy
        top=40.+20*len(self.series)
        left,width,height=75.,max(1.,self.width()-100.),max(1.,self.height()-top-45.)
        def pos(a,v):return QPointF(left+(a-xmin)/(xmax-xmin)*width,top+(ymax-v)/(ymax-ymin)*height)
        p.setPen(QPen(QColor('#8b96a5'),1));p.drawRect(int(left),int(top),int(width),int(height))
        for i in range(5):
            a=xmin+(xmax-xmin)*i/4;v=ymin+(ymax-ymin)*i/4
            p.drawText(int(pos(a,ymin).x())-12,int(top+height)+18,f'{a:g}')
            p.drawText(3,int(pos(xmin,v).y())+4,f'{v:.4g}')
        p.drawText(int(left+width/2)-25,self.height()-5,'alpha [deg]')
        for s,points in enumerate(sets):
            color=QColor(('#1769b0','#af4711')[s])
            p.setPen(QPen(color,2,Qt.PenStyle.DashLine if s else Qt.PenStyle.SolidLine))
            if self.series:
                p.drawLine(14,37+s*20,42,37+s*20)
                p.drawText(48,42+s*20,self.series[s].name)
            previous=None
            for row,point in enumerate(points):
                if point is None:previous=None;continue
                current=pos(*point)
                if previous is not None:p.drawLine(previous,current)
                p.drawEllipse(current,3,3);previous=current
                self.hits.append((current,s,row))


class OriginalWorkbench(QMainWindow):
    def __init__(self, root=None, *, archive_root=None):
        super().__init__();self.root=Path(root or resource_root())
        self.archive_root=Path(archive_root) if archive_root else Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation))/'original-runs'
        self.lifecycle=NativeResultLifecycle();self.worker=None;self.run_token=None
        self.engine=None;self.original_bytes=None;self.loaded_text=None;self.input_name='manual.inp'
        self.current_table=None;self.last_run=None;self.pending_close=False
        self.study_on_finish=False
        self.fixed_polar_bytes=None
        self.min_margin_percent=0.
        self.published_cg_m=None
        self.free_cg_window=None
        self.setWindowTitle('Modern DATCOM — Original Digital DATCOM Workbench')
        self.resize(1220,820)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.setCentralWidget(self.tabs)
        self.editor=QPlainTextEdit();self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setFont(QFont('Consolas',10));self.editor.setAccessibleName('DATCOM input deck editor')
        self.editor.setPlaceholderText(tr('Original DATCOM input (.inp / .dat). ASCII, 原版カード形式。\n'
            '主翼・胴体・尾翼・NACA・DAMP・操舵・TRIM等のカードを編集できます。'))
        self.editor.textChanged.connect(self.invalidate_input)
        self.inspector = DeckInspector(self.root, self.editor, self)
        self.precheck=PrecheckDialog(self)
        self._first_show = True
        input_split = QSplitter(Qt.Orientation.Horizontal)
        input_split.addWidget(self.editor)
        input_split.addWidget(self.inspector)
        input_split.setSizes([520, 640])
        self.input_page = input_split
        page=QWidget();pl=QVBoxLayout(page);selectors=QHBoxLayout()
        self.table_picker=QComboBox();self.table_picker.currentIndexChanged.connect(self.select_table)
        self.table_picker.setMinimumContentsLength(28)
        self.table_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.quantity_picker=QComboBox();self.quantity_picker.currentTextChanged.connect(self.select_quantity)
        self.table_label = QLabel(tr('機体構成・出力表'))
        self.table_label.setBuddy(self.table_picker)
        self.context_label = SingleLineLabel()
        selectors.addWidget(self.table_label)
        selectors.addWidget(self.table_picker,1)
        selectors.addWidget(self.context_label,1)
        self.show_plot=QCheckBox(tr('グラフを表示'))
        self.show_plot.setChecked(True)
        selectors.addWidget(self.show_plot);selectors.addWidget(self.quantity_picker);pl.addLayout(selectors)
        self.result_table=QTableWidget();self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        rows=self.result_table.verticalHeader()
        row_height=self.result_table.fontMetrics().height()+5
        rows.setMinimumSectionSize(row_height)
        rows.setDefaultSectionSize(row_height)
        self.result_table.itemSelectionChanged.connect(self.select_row)
        self.coefficient_list=CoefficientList()
        self.coefficient_list.field_selected.connect(self.select_coefficient)
        self.all_quantities=QuantityReportView()
        self.all_quantities.row_selected.connect(self.select_report_quantity)
        self.table_views=QTabWidget()
        self.table_views.addTab(self.coefficient_list,tr('係数別（記号・意味）'))
        self.table_views.addTab(self.all_quantities,tr('全量一覧（全条件）'))
        self.table_views.addTab(self.result_table,tr('迎角別'))
        self.plot=NativePlot();split=QSplitter(Qt.Orientation.Vertical)
        self.table_views.currentChanged.connect(self.switch_result_view)
        self.plot.picked.connect(self.select_plot_point)
        split.addWidget(self.table_views);split.addWidget(self.plot)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(7)
        split.handle(1).setToolTip(tr('上下にドラッグして係数表とグラフの高さを変更'))
        split.setSizes([360,200])
        self.show_plot.toggled.connect(self.plot.setVisible)
        self.show_plot.toggled.connect(self.quantity_picker.setEnabled)
        self.result_tree=ResultTree(self.table_picker)
        browser=QSplitter(Qt.Orientation.Horizontal);browser.addWidget(self.result_tree);browser.addWidget(split)
        browser.setSizes([290,850]);pl.addWidget(browser,1)
        self.results_page = page
        self.raw_output=QPlainTextEdit();self.raw_output.setReadOnly(True)
        self.raw_output.setFont(QFont('Consolas',9));self.raw_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.logs = QPlainTextEdit()
        self.logs.setReadOnly(True)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.records = QTabWidget()
        self.records.addTab(self.logs, tr("ログ・警告"))
        self.records.addTab(self.details, tr("計算の根拠"))
        self.records.addTab(self.raw_output, tr("原文出力"))
        helptext=QPlainTextEdit();helptext.setReadOnly(True);helptext.setPlainText(
            tr('計算は同梱のOriginal Digital DATCOM（原本を変更せずgfortranでビルド）が実施します。\n\n'
            '1. 「開く」→「サンプルデータ」で CH650 または Me262A1a を選びます。自分の機体は「入力ファイルを開く…」で読み込みます。\n'
            '2. 入力デッキで必要なカードを編集し、「Original DATCOMで計算」。\n'
            '3. 結果タブで構成・Mach・static/dynamic/downwash表とグラフを選択。\n'
            '4. 行を選び、「計算記録」→「計算の根拠」で原文行・単位・状態・実行情報を確認。\n'
            '「係数別（記号・意味）」は量・意味・DATCOM記号・計算値・単位・状態の一覧です。\n'
            'ツールバーの「Excel出力」で現在の計算の全出力表・全迎角を.xlsxへ保存します（Excelの導入は不要）。\n'
            '「解析」→「舵固定の中立点・静的余裕を追加解析」にチェックして再計算すると、全量一覧に対象迎角の推定値が表示されます。\n'
            '5. 「計算記録」の「原文出力」には制御・トリム・PART/DUMP等の未構造化出力も全て残ります。\n'
            '6. 入力変更・失敗・中止では以前の結果をcurrent表示しません。再計算が必要です。\n\n'
            '既存の機体JSONは単一の選択Mach、Body/Wing/HTの既存フィールドを変換します。\n'
            'VT・操舵・推進・地面効果・複数Machや高度等は、今回の版では入力デッキを直接編集してください。\n'
            '「入力項目」のNACA翼型欄で翼面を選び、番号を入力して「翼型を反映」を押します。\n'
            'NDM=利用可能なDATCOM methodなし、NA=非該当、blank=空欄。いずれも0ではありません。\n'
            'Derivativeは原文のPER DEGREE / PER RADIANを保持します。数値は原版の表示精度です。\n'
            '返り値0・END OF JOBは原版出力の完了であり、実機精度や配布expectedとの一致を保証しません。\n'
            '推進装置や操舵面を含むサンプルでは、入力画面でケースごとの設定を確認できます。'))
        self.study = StudyView(self, NativePlot)
        for widget, caption in ((self.input_page, tr('機体入力・形状')),
                (self.results_page, tr('結果・グラフ')), (self.study, tr('縦安定・設計比較')),
                (self.records, tr('計算記録'))):
            self.tabs.addTab(widget, caption)
        self.build_info = load_build_info(self.root)
        install_commands(self, helptext)
        self.load_bundled_engine()
        if self.engine is not None:
            self.status.setText(tr('機体を選ぶか、入力ファイルを開いてください。'))

    def show_free_cg(self):
        from .stick_free_cg import StickFreeWindow
        if self.free_cg_window is None:
            self.free_cg_window=StickFreeWindow(self)
            if self.lifecycle.state=="RESULT_CURRENT":
                result=self.lifecycle.result
                self.free_cg_window.bind(result.output,self.table_labels,result.metadata.get("surface_centers"))
        self.free_cg_window.show()
        self.free_cg_window.raise_()
        self.free_cg_window.activateWindow()

    def show_result_tree(self, visible):
        self.result_tree.setVisible(visible)
        self.context_label.setVisible(visible)
        self.table_picker.setVisible(not visible)
        self.table_label.setVisible(not visible)

    def clear_views(self):
        if self.free_cg_window is not None:
            self.free_cg_window.bind(None, [])
        self.study.bind(None,"")
        self.table_labels = []
        self.result_tree.reset_tables();self.current_table=None;self.context_label.clear()
        self.context_label.setToolTip("")
        self.table_picker.setToolTip("")
        self.coefficient_list.bind(None)
        self.all_quantities.bind(None)
        self.table_picker.clear();self.quantity_picker.clear();self.result_table.clear();self.result_table.setRowCount(0)
        self.plot.bind();self.details.clear();self.raw_output.clear();self.logs.clear();self.export_button.setEnabled(False)
        self.excel_button.setEnabled(False)

    def invalidate_input(self):
        self.lifecycle.invalidate();self.clear_views()
        self.status.setText(tr('RESULT_STALE — 入力／エンジン変更後は再計算が必要です。'))

    def load_bundled_engine(self):
        try:self.engine=NativeEngine.bundled(self.root)
        except (OSError,ValueError,KeyError) as exc:
            self.engine=None;self.invalidate_input()
            self.engine_label.setText(tr('同梱エンジン未準備: ')+tr(str(exc)));self.run_button.setEnabled(False)
            self.all_controls_button.setEnabled(False)
            return
        self.engine_changed()

    def engine_changed(self):
        self.invalidate_input();self.engine_label.setText(self.engine.label+' | SHA256 '+self.engine.sha256[:16])
        self.run_button.setEnabled(True)
        self.all_controls_button.setEnabled(True)

    def choose_engine(self):
        path,_=QFileDialog.getOpenFileName(self,'Original DATCOM executable',str(self.root),'Executable (*.exe)')
        if path:
            try:self.engine=NativeEngine.external(Path(path));self.engine_changed()
            except (OSError,ValueError) as exc:self.report_error(tr(str(exc)))

    def load_bytes(self, data, name='manual.inp'):
        self.study_on_finish=False
        self.set_fixed_polar(None)
        self.inspector.canvas.images.clear()
        self.inspector.canvas.images_changed.emit()
        self.inspector.canvas.update()
        self.raw_toggle.setChecked(True)
        try:text=data.decode('ascii')
        except UnicodeDecodeError as exc:
            self.editor.clear();self.original_bytes=None;self.loaded_text=None
            self.report_error(tr('Original DATCOM入力はASCIIです: ')+tr(str(exc)));return False
        self.original_bytes=bytes(data);self.input_name=name
        self.setWindowTitle(f'Modern DATCOM — {name} — Original Digital DATCOM Workbench')
        self.editor.setPlainText(text);self.loaded_text=self.editor.toPlainText()
        self.tabs.setCurrentWidget(self.input_page)
        if self.isVisible():self.inspector.shape.show()
        return True

    def confirm_replace(self):
        if not self.editor.document().isModified():
            return True
        return QMessageBox.question(self,tr('機体入力の切り替え'),tr('編集中の変更を閉じて別の入力を開きますか？'))==QMessageBox.StandardButton.Yes

    def show_check(self):
        self.precheck.refresh()
        self.precheck.show()
        self.precheck.raise_()

    def input_bytes(self):
        text=self.editor.toPlainText()
        if MARKER in text:
            return RECORD.sub("",text).encode("ascii")
        return self.original_bytes if text==self.loaded_text and self.original_bytes is not None else text.encode('ascii')

    def prepare_input_cards(self):
        original = self.editor.toPlainText()
        prepared = decimal_deck(original)
        if prepared != original:
            cursor = QTextCursor(self.editor.document())
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(prepared)

    def load_path(self,path):
        path=Path(path)
        try:return self.load_bytes(path.read_bytes(),path.name)
        except OSError as exc:
            self.editor.clear();self.original_bytes=None;self.loaded_text=None
            self.report_error(tr(str(exc)));return False

    def open_deck(self):
        path,_=QFileDialog.getOpenFileName(self,tr('機体入力を開く'),str(self.root),tr('機体入力 (*.mdair *.inp *.INP *.dat *.dcm *.txt);;All files (*)'))
        if path and self.confirm_replace():self.load_path(path)

    def open_sample(self, model):
        if not self.confirm_replace():
            return
        try:
            data = (self.root / AIRCRAFT_DIR / model.filename).read_bytes()
        except OSError as exc:
            QMessageBox.warning(self, model.title, tr('サンプルを開けません。\n{0}').format(exc))
            return
        if self.load_bytes(data, model.filename):
            self.raw_toggle.setChecked(False)
            self.study.mode.setCurrentIndex(0)
            self.status.setText(tr('{0} を開きました。飛行条件を確認して「計算」を押してください。').format(model.filename))

    def new_design(self):
        if self.confirm_replace():
            self.load_bytes(b"DIM M\nCASEID STUDENT AIRCRAFT\nNEXT CASE\n","student-aircraft.inp")
            self.raw_toggle.setChecked(False)
            self.study_on_finish=True
            self.study.mode.setCurrentIndex(0)
            self.inspector.show_shape()
            self.status.setText(tr("新規機体（m）。部品を選んで寸法を入力し、飛行条件を設定してください。"))

    def save_deck(self):
        custom = MARKER in self.editor.toPlainText()
        native = tr('Original DATCOM 入力 (*.inp)')
        project = tr('Modern DATCOM 機体（輪郭点を保存） (*.mdair)')
        name = str(Path(self.input_name).with_suffix('.mdair' if custom else '.inp'))
        path,_=QFileDialog.getSaveFileName(self,tr('機体入力を保存'),name,
            ';;'.join((project,native) if custom else (native,project)))
        if path:
            try:
                store_points = Path(path).suffix.lower()=='.mdair'
                if custom and not store_points and QMessageBox.question(self,tr('DATCOM 入力を書き出す'),
                    tr('この形式には半幅・面積・周長・上下端が保存されます。輪郭点を再編集するには .mdair で保存してください。DATCOM 入力を書き出しますか？'))!=QMessageBox.StandardButton.Yes:
                    return
                self.write_input_file(Path(path))
                if store_points or not custom:
                    self.editor.document().setModified(False)
            except (OSError,ValueError) as exc:self.report_error(tr(str(exc)))

    def write_input_file(self,path):
        self.prepare_input_cards()
        data=(self.editor.toPlainText().encode('ascii') if path.suffix.lower()=='.mdair' else self.input_bytes())
        path.write_bytes(data)

    def open_aircraft_json(self):
        path,_=QFileDialog.getOpenFileName(self,'Explicit common aircraft JSON',str(self.root),'Aircraft JSON (*.json)')
        if path:
            try:
                generated=common_aircraft_deck(json.loads(Path(path).read_text(encoding='utf8')))
                self.load_bytes(generated.data,Path(path).stem+'.inp')
                self.status.setText(tr('入力を変換しました。計算前に確認: ')+' '.join(generated.warnings))
            except (OSError,ValueError,KeyError,TypeError) as exc:
                self.editor.clear();self.original_bytes=None;self.loaded_text=None;self.report_error(tr(str(exc)))

    def report_error(self, message):
        self.invalidate_input();self.lifecycle.state='INPUT_INVALID';self.status.setText('INPUT_INVALID — '+tr(message))

    def set_fixed_polar(self, path):
        if path is None:
            if self.fixed_polar_bytes is None:
                return
            self.fixed_polar_bytes=None
            self.polar_button.setTitle(tr("固定舵角ポーラ CSV"))
            self.polar_button.setToolTip("")
        else:
            self.fixed_polar_bytes=Path(path).read_bytes()
            self.fixed_stick.setChecked(True)
            self.polar_button.setTitle(tr("固定舵角ポーラ CSV（選択中）"))
            self.polar_button.setToolTip(str(path))
        self.invalidate_input()

    def choose_fixed_polar(self):
        path,_=QFileDialog.getOpenFileName(self,tr("固定舵角の全機 CM・CN"),filter="CSV (*.csv)")
        if path:
            try:
                self.set_fixed_polar(path)
            except OSError as exc:
                self.set_fixed_polar(None)
                QMessageBox.warning(self,tr("読み込み失敗"),tr(str(exc)))

    def save_polar_template(self):
        from ..native_control_polar import template
        result=self.lifecycle.result
        analysis=result.metadata.get("fixed_stick") if result else None
        try:
            if not analysis:
                raise ValueError(tr("操舵中立の全機ケースを含む入力で、舵固定追加解析を選んで計算してください。"))
            content=template(analysis)
            path,_=QFileDialog.getSaveFileName(self,tr("全機ポーラの雛形を保存"),"fixed-control-polar.csv","CSV (*.csv)")
            if path:
                Path(path).write_bytes(content)
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,tr("固定舵角ポーラ"),tr(str(exc)))

    def set_running(self, running):
        self.cg_button.setEnabled(not running)
        self.all_controls_button.setEnabled(not running and self.engine is not None)
        self.run_button.setEnabled(not running and self.engine is not None);self.cancel_button.setEnabled(running)
        for widget in (self.engine_button,self.bundled_button,self.open_tool,self.open_menu.menuAction(),self.open_button,
                       *self.sample_actions.values(),self.new_action,self.json_button,self.timeout,self.fixed_stick,self.polar_button):
            widget.setEnabled(not running)

    def run_all_controls(self):
        self.fixed_stick.setChecked(True)
        self.start_run(automatic_controls=True)

    def edit_cg_limits(self):
        dialog=QDialog(self)
        dialog.setWindowTitle(tr("舵角別の全機解析 ｜ 重心範囲の条件"))
        form=QFormLayout(dialog)
        margin=QDoubleSpinBox()
        margin.setRange(0,1000)
        margin.setDecimals(3)
        margin.setValue(self.min_margin_percent)
        form.addRow(tr("要求する最小静的余裕 [% MAC]"),margin)
        form.addRow(QLabel(tr("0%は中立の境界を含みます。昇降舵は入力した舵角の範囲で評価します。")))
        forward,aft=QLineEdit(),QLineEdit()
        for i,field in enumerate((forward,aft)):
            field.setPlaceholderText(tr("任意"))
            if self.published_cg_m is not None:
                field.setText(str(self.published_cg_m[i]))
        form.addRow(tr("飛行規程の前限 [m]"),forward)
        form.addRow(tr("飛行規程の後限 [m]"),aft)
        form.addRow(QLabel(tr("両方空欄なら空力制約のみ。入力する場合は、対象重量・形態で有効な値を\n"
                           "機体入力と同じ原点・後方正の m に換算してください。全ケースに適用します。")))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        while dialog.exec()==QDialog.DialogCode.Accepted:
            import math
            entries=[f.text().strip() for f in (forward,aft)]
            try:
                bounds=tuple(map(float,entries)) if any(entries) else None
                if bounds and (not all(map(math.isfinite,bounds)) or bounds[0]>bounds[1]):
                    raise ValueError
            except ValueError:
                QMessageBox.warning(self,tr("重心範囲"),tr("有限の前限・後限を順番に両方入力するか、両方を空欄にしてください。"))
                continue
            if (margin.value(), bounds) != (self.min_margin_percent,self.published_cg_m):
                self.min_margin_percent,self.published_cg_m=margin.value(),bounds
                self.invalidate_input()
            break

    def start_run(self, *, automatic_controls=False):
        if self.worker is not None and self.worker.isRunning():return
        self.clear_views()
        try:
            if self.engine is None:raise ValueError('No selected DATCOM engine')
            self.prepare_input_cards()
            request=NativeRunRequest(self.input_bytes(),self.engine,self.timeout.value(),self.input_name,
                                     fixed_stick=self.fixed_stick.isChecked(),
                                     fixed_control_csv=self.fixed_polar_bytes if self.fixed_stick.isChecked() and not automatic_controls else None,
                                     automatic_controls=automatic_controls,min_margin_percent=self.min_margin_percent,
                                     published_cg_m=self.published_cg_m)
            request.validate()
            if any(item.blocking for item in check_deck(self.editor.toPlainText())):
                self.report_error(tr('計算前チェックの「修正が必要」を確認してください。'))
                self.show_check()
                return
        except (OSError,UnicodeError,ValueError) as exc:self.report_error(tr(str(exc)));return
        self.run_token=self.lifecycle.begin();self.status.setText(tr('CALCULATION_PENDING — Original DATCOM実行中…'))
        self.worker=NativeWorker(request,self.archive_root,self)
        token=self.run_token
        self.worker.completed.connect(lambda result:self.accept_result(token,result))
        self.worker.failed.connect(self.worker_failed);self.worker.finished.connect(self.worker_stopped)
        self.set_running(True);self.worker.start()

    def cancel_run(self):
        if self.worker is not None:self.worker.cancel_event.set();self.cancel_button.setEnabled(False)

    def accept_result(self,token,result):
        self.last_run=result
        current=self.lifecycle.finish(token,result)
        if token!=self.lifecycle.revision:
            self.status.setText(tr('RESULT_STALE — 実行中に入力が変更されました。完了結果はarchiveにのみ保持。'));return
        self.logs.setPlainText(json.dumps(result.metadata,ensure_ascii=False,indent=2,default=str)+'\n\nSTDOUT\n'+
            (result.archive/'stdout.log').read_text(encoding='utf8',errors='replace')+'\nSTDERR\n'+
            (result.archive/'stderr.log').read_text(encoding='utf8',errors='replace'))
        raw=result.archive/'datcom.out'
        if raw.is_file():self.raw_output.setPlainText(raw.read_text(encoding='ascii',errors='replace'))
        if current:
            note = tr('原版の入力エラーがあります。ログ・警告を確認してください。') if result.metadata.get('input_errors') else tr('原版出力を読み込みました。')
            self.status.setText(tr('計算完了\u3000出力表 {0} 件\u3000{1}').format(len(result.output.tables), note))
        else:
            self.status.setText(self.lifecycle.state + ' — ' + result.reason + ' ｜ ' + str(result.archive))
        if not current:
            self.records.setCurrentWidget(self.logs)
            self.tabs.setCurrentWidget(self.records)
            return
        self.export_button.setEnabled(True)
        self.excel_button.setEnabled(True)
        deck = self.editor.toPlainText()
        tables = result.output.tables
        self.table_labels = result_labels(result.output, deck)
        input_groups = {field.group for case in self.inspector.cases for field in case.fields}
        for group, key, name in (("PROPWR", "propeller", tr("プロペラ")), ("JETPWR", "jet", tr("ジェット"))):
            count = sum(t.kind == "static" and key in t.context.get("power_effect_lines", {}) for t in tables)
            if count or group in input_groups:
                message = tr('静特性 {0} 表').format(count) if count else tr("原版に動力込みの静特性表なし")
                self.status.setText(f"{self.status.text()} ｜ {name}：{message}")
        if self.free_cg_window is not None:
            self.free_cg_window.bind(result.output,self.table_labels,result.metadata.get("surface_centers"))
        analysis = result.metadata.get("fixed_stick")
        self.all_quantities.bind(result.output, self.table_labels, analysis, result.metadata.get('level_flight', ()))
        if analysis:
            self.status.setText(self.status.text() + tr(" ｜ 舵固定解析 ") + analysis["reason"])
        self.status.setToolTip(self.status.text() + '\n' + result.reason + '\n' + str(result.archive))
        self.study.bind(result,deck)
        with QSignalBlocker(self.table_picker):
            for i, (table, label) in enumerate(zip(tables, self.table_labels)):
                self.table_picker.addItem(f'{label.scope} ｜ {label.caption(i+1)} ｜ {flight_label(table)}', i)
                original = f"{table.context.get('case_id') or ''}\n{table.context.get('configuration') or ''}　{table.kind}"
                for line in table.context.get("power_effect_lines", {}).values():
                    original += tr('\n原文 {0} 行\u3000{1}').format(line, result.output.raw_lines[line - 1].strip())
                self.table_picker.setItemData(i, original, Qt.ItemDataRole.ToolTipRole)
            if tables:
                first_flight = condition(tables[0])
                whole = [i for i,t in enumerate(tables) if self.table_labels[i].scope == WHOLE
                         and t.kind == "static" and condition(t) == first_flight]
                powered = [i for i in whole if tables[i].context.get("power_effect_lines")]
                preferred = powered if len(powered) == 1 else whole
                self.table_picker.setCurrentIndex(preferred[0] if len(preferred) == 1 else 0)
        self.result_tree.populate(tables, self.table_labels)
        self.select_table(self.table_picker.currentIndex())
        if analysis or not result.output.tables:
            self.table_views.setCurrentWidget(self.all_quantities)
            if analysis and analysis.get("available_points"):
                self.all_quantities.search.setText(tr("舵固定追加解析"))
        self.tabs.setCurrentWidget(self.results_page)
        if self.study_on_finish:self.tabs.setCurrentWidget(self.study)

    def worker_failed(self,message):
        self.lifecycle.invalidate();self.lifecycle.state='CALCULATION_FAILED';self.clear_views()
        self.status.setText('CALCULATION_FAILED — '+message)

    def worker_stopped(self):
        self.set_running(False)
        if self.pending_close:self.close()

    def select_table(self,index):
        result=self.lifecycle.result
        if result is None or index<0:return
        self.details.clear()
        table=result.output.tables[self.table_picker.itemData(index)];self.current_table=table
        if self.table_views.currentWidget() is self.all_quantities:
            self.table_views.setCurrentWidget(self.coefficient_list)
        self.show_selected_context()
        self.result_table.clear();self.result_table.setColumnCount(len(table.columns));self.result_table.setRowCount(len(table.rows))
        self.result_table.setHorizontalHeaderLabels([q+' ['+('native' if q=='XCP' else quantity_unit(table,q))+']' for q in table.columns])
        for j,q in enumerate(table.columns):
            if q in FIELDS:
                symbol,meaning=FIELDS[q]
                self.result_table.horizontalHeaderItem(j).setToolTip(f'<b>{q}</b>　{symbol}<br>{meaning}')
        for i,row in enumerate(table.rows):
            for j,q in enumerate(table.columns):
                cell=row['values'][q];text=cell['raw'].strip() or '— (blank)'
                item=QTableWidgetItem(text);item.setToolTip(f'{q}: {cell["status"]}; source output line {row["line"]}')
                self.result_table.setItem(i,j,item)
        self.result_table.resizeColumnsToContents();self.quantity_picker.clear();self.quantity_picker.addItems(table.columns[1:])
        if 'CL' in table.columns:self.quantity_picker.setCurrentText('CL')
        self.select_quantity(self.quantity_picker.currentText())
        self.coefficient_list.bind(table)

    def show_selected_context(self):
        index = self.table_picker.currentIndex()
        table = self.current_table
        if table is None or index < 0:
            return
        label = self.table_labels[index]
        units = {'per_degree': tr('微係数の単位：1/度'), 'per_radian': tr('微係数の単位：1/rad')}
        flight = next((f for f in self.lifecycle.result.metadata.get("level_flight", ())
                       if index + 1 in f["tables"]), None)
        required = (tr("水平飛行 必要CL ") + (format(flight["cl_required"], ".6g") if flight["cl_required"] is not None
                    else flight["status"])) if flight else ""
        self.context_label.setText(' ｜ '.join(filter(None, (required, label.scope, label.kind, context_label(table),
            case_label(table.context.get('case_id')), units.get(table.context.get('derivative_units'))))))
        description = self.context_label.text() + '\n' + self.table_picker.itemData(index, Qt.ItemDataRole.ToolTipRole)
        self.context_label.setToolTip(description)
        self.table_picker.setToolTip(description)

    def switch_result_view(self, index):
        if self.table_views.widget(index) is self.all_quantities:
            self.context_label.setText(tr("全ケース・全構成の結果　各行の「対象・機体構成」を確認してください。"))
            self.context_label.setToolTip("")
            self.plot.bind()
            self.details.clear()
            self.all_quantities.selected(self.all_quantities.table.currentIndex(), None)
        elif self.current_table is not None:
            self.show_selected_context()
            self.select_quantity(self.quantity_picker.currentText())
            self.select_row()

    def select_coefficient(self, quantity, angle_row):
        self.quantity_picker.setCurrentText(quantity)
        self.result_table.selectRow(angle_row)

    def select_quantity(self,quantity):
        self.plot.bind(self.current_table,quantity)

    def select_plot_point(self,series,row):
        if self.current_table is not None and self.plot.source_table is self.current_table:
            self.coefficient_list.angle.setCurrentIndex(row)
            self.result_table.selectRow(row)

    def select_row(self):
        row=self.result_table.currentRow();result=self.lifecycle.result
        if row<0 or result is None or self.current_table is None:return
        table=self.current_table;record=table.rows[row]
        self.details.setPlainText(json.dumps(dict(backend=result.metadata['engine'],input_sha256=result.metadata['input_sha256'],
            output_sha256=result.metadata['output_sha256'],context=table.context,kind=table.kind,
            source_line=record['line'],cells=record['values'],units={q:quantity_unit(table,q) for q in table.columns},
            original_output_line=result.output.raw_lines[record['line']-1],
            internal_values='NOT_OBSERVED unless explicitly printed by Original DATCOM',
            verification='Actual named-engine output; no hidden internal truth or expected-equivalence assertion'),
            ensure_ascii=False,indent=2,default=str))

    def select_report_quantity(self, entry):
        from dataclasses import asdict
        result=self.lifecycle.result
        if result is None:
            return
        line=entry.coefficient.source_line
        if entry.table_number.isdigit() and not entry.analysis_trace:
            self.plot.bind(result.output.tables[int(entry.table_number)-1], entry.key)
        else:
            self.plot.bind()
        self.details.setPlainText(json.dumps(dict(quantity=asdict(entry),
            original_output_line=result.output.raw_lines[line-1] if line else None,
            input_sha256=result.metadata.get('input_sha256'), output_sha256=result.output.source_sha256,
            verification=(tr('重量・静圧・基準面積をSI単位にそろえた1 g水平飛行の要求値。根拠と原版印字は詳細欄に記録。') if entry.key == 'CL_REQUIRED' else
                          tr('追加解析。原版の基準出力を照合。各操舵条件の出典・仮定は reference を参照。実機精度は未検証。') if entry.analysis_trace
                          else 'See native output status and original printed field.')),
            ensure_ascii=False,indent=2))

    def export_to(self,parent):
        result=self.lifecycle.result
        if result is None or self.lifecycle.state!='RESULT_CURRENT':raise ValueError('No current calculation to export')
        target=Path(parent)/result.archive.name
        if target.exists():raise ValueError('Export destination already exists; previous archive will not be overwritten')
        shutil.copytree(result.archive,target)
        for i,table in enumerate(result.output.tables):
            with (target/f'table-{i+1:03d}-{table.kind}.csv').open('w',encoding='utf-8-sig',newline='') as file:
                writer=csv.writer(file);writer.writerow([q+' ['+quantity_unit(table,q)+']' for q in table.columns])
                for row in table.rows:writer.writerow([row['values'][q]['raw'].strip() for q in table.columns])
        return target

    def export_current(self):
        path=QFileDialog.getExistingDirectory(self,tr('結果archiveの保存先（新規サブフォルダを作成）'))
        if path:
            try:target=self.export_to(path);self.status.setText(tr('RESULT_CURRENT — 保存しました: ')+str(target))
            except (OSError,ValueError) as exc:self.status.setText(tr('保存失敗: ')+tr(str(exc)))

    def export_excel_to(self, path):
        result=self.lifecycle.result
        if result is None or self.lifecycle.state!='RESULT_CURRENT':
            raise ValueError(tr('現在の入力に対応する計算結果がありません。再計算してください。'))
        curves=self.study.curves if self.tabs.currentWidget() is self.study else ()
        return export_result_excel(result,path,build_info=self.build_info,curves=curves,deck=self.editor.toPlainText())

    def export_excel_current(self):
        if self.lifecycle.state!='RESULT_CURRENT':
            return
        path,_=QFileDialog.getSaveFileName(self, tr('全ケース・全迎角の係数一覧をExcelに保存'),
            str(Path(self.input_name).stem)+'_results.xlsx', 'Excel workbook (*.xlsx)')
        if path:
            if not Path(path).suffix:
                path += '.xlsx'
            try:
                target=self.export_excel_to(path)
                self.status.setText(tr('RESULT_CURRENT — Excelに保存しました: ')+str(target))
            except (OSError,ValueError,ImportError) as exc:
                self.status.setText(tr('Excel保存失敗（計算結果は保持）: ')+tr(str(exc)))
                QMessageBox.warning(self, tr('Excel保存失敗'), tr(str(exc)))

    def showEvent(self,event):
        super().showEvent(event)
        if self._first_show:
            self._first_show = False
            if self.editor.toPlainText().strip():self.inspector.shape.show()

    def closeEvent(self,event):
        if self.worker is not None and self.worker.isRunning():
            self.pending_close=True;self.cancel_run();event.ignore();return
        self.inspector.shape.close()
        if self.free_cg_window is not None:self.free_cg_window.close()
        event.accept()


def main(argv=None):
    parser=argparse.ArgumentParser(description='Modern DATCOM — Original executable frontend')
    parser.add_argument('--input',type=Path,help='Open an explicit original DATCOM input deck')
    parser.add_argument('--engine',type=Path,help='Explicit external executable (not authenticated as bundled)')
    parser.add_argument('--archive-root',type=Path)
    parser.add_argument('--native-smoke-report',type=Path)
    parser.add_argument('--fixed-stick',action='store_true',help='Evaluate whole-aircraft NP/SM at each supported fixed control angle')
    parser.add_argument('--fixed-control-polar',type=Path,help='Supply whole-aircraft fixed-control CM/CN from a matching CSV template')
    parser.add_argument('--all-controls',action='store_true',help='Test the one-click automatic whole-aircraft control calculation')
    parser.add_argument('--regression-fixtures',type=Path,
                        help='Developer smoke only: repository containing the original regression inputs')
    parser.add_argument('--flight-smoke-report',type=Path)
    parser.add_argument('--cards-smoke-report',type=Path)
    args=parser.parse_args(argv)
    from ..ui_language import LANGUAGE
    from PySide6.QtCore import QLocale, QLibraryInfo, QTranslator
    if LANGUAGE == "en":
        QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    app=QApplication.instance() or QApplication(sys.argv[:1]);app.setApplicationName('ModernDATCOM')
    app.setOrganizationName('ModernDATCOM')
    QLocale.setDefault(QLocale("en_US" if LANGUAGE == "en" else "ja_JP"))
    standard_text = QTranslator(app)
    if LANGUAGE == "ja" and standard_text.load("qtbase_ja", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(standard_text)
    app.setFont(QFont("Segoe UI" if LANGUAGE == "en" else "Meiryo UI", 10))
    window=OriginalWorkbench(archive_root=args.archive_root)
    window.smoke_all_controls=args.all_controls
    if args.engine:window.engine=NativeEngine.external(args.engine);window.engine_changed()
    if args.input:window.load_path(args.input)
    if args.fixed_stick:window.fixed_stick.setChecked(True)
    if args.fixed_control_polar:
        try:
            window.set_fixed_polar(args.fixed_control_polar)
        except OSError as exc:
            parser.error(tr(str(exc)))
    if args.native_smoke_report:
        from .original_smoke import smoke_aircraft, smoke_input, smoke_native
        if args.regression_fixtures:
            return smoke_native(app,window,args.native_smoke_report,args.regression_fixtures)
        if args.input:
            return smoke_input(app,window,args.native_smoke_report)
        return smoke_aircraft(app,window,args.native_smoke_report)
    if args.flight_smoke_report:
        from .native_flight_smoke import smoke_flight
        return smoke_flight(app,window,args.flight_smoke_report)
    if args.cards_smoke_report:
        from .native_cards_smoke import smoke_cards
        return smoke_cards(app,window,args.cards_smoke_report)
    window.show();return app.exec()


if __name__=='__main__':raise SystemExit(main())
