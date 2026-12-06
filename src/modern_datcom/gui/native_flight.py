"""Native deck flight-condition dialog; calculation belongs to atmosphere/kernel."""
from ..ui_language import tr
import json
import re
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QLabel,QLineEdit,QComboBox,
    QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QPlainTextEdit,QTabWidget)
from ..native_flight_input import plan_flight_input
from .native_input_colors import color_editor, InputKind


class NativeFlightDialog(QDialog):
    def __init__(self, inspector):
        super().__init__(inspector)
        self.inspector=inspector; self.plan=None
        self.setWindowTitle(tr('飛行速度・高度からMach / Reynolds数を設定'))
        self.resize(940,690)
        layout=QVBoxLayout(self)
        note=QLabel(tr('DATCOM標準大気（1962）を使用します。海面基準の高度と真対気速度 TASを入力してください。\n'
            '対地速度・指示対気速度 IASではありません。実際の気温・気圧による計算は今回の補助では扱いません。\n'
            '部品別Reは、RNNUBと長さの単位を揃えて掛けた確認値です。RNNUB欄には部品別Reを入れません。'))
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout();layout.addLayout(form)
        self.altitude=QLineEdit();self.altitude.setPlaceholderText(tr('例：0（海面基準、0〜30000 m）'))
        self.mode=QComboBox();self.mode.addItem(tr('真対気速度 TAS [km/h]'),'tas');self.mode.addItem('Mach','mach')
        self.speed=QLineEdit();self.speed.setPlaceholderText(tr('例：100, 150, 200（1〜20条件、コンマ区切り）'))
        self.angles=QLineEdit()
        self.angles.setPlaceholderText(tr('例：0, 2, 4, 8　空欄で現在の迎角一覧を保持'))
        for label,w in [(tr('高度 [m]'),self.altitude),(tr('速度の入力方式'),self.mode),(tr('速度一覧'),self.speed),(tr('各速度で計算する迎角 [°]'),self.angles)]:form.addRow(label,w)
        for edit in (self.altitude,self.speed,self.angles):
            color_editor(edit,InputKind.SEPARATE);edit.textChanged.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.invalidate)
        self.generate=QPushButton(tr('Mach・Reynolds数と反映内容をプレビュー'))
        self.generate.clicked.connect(self.preview);layout.addWidget(self.generate)
        tabs=QTabWidget();layout.addWidget(tabs,1)
        self.schedule=QTableWidget(0,4)
        self.schedule.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.schedule.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self.schedule,tr('飛行条件（1行＝1条件）'))
        self.values=QTableWidget(0,6);self.values.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.values.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tabs.addTab(self.values,tr('速度・部品寸法とRe'))
        self.cards=QPlainTextEdit();self.cards.setReadOnly(True);tabs.addTab(self.cards,tr('追加するFLTCONカード'))
        self.details=QPlainTextEdit();self.details.setReadOnly(True);tabs.addTab(self.details,tr('計算根拠・出典'))
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.apply_button=QPushButton(tr('選択ケースの飛行条件を上記内容へ置換'))
        self.apply_button.clicked.connect(self.apply);layout.addWidget(self.apply_button)
        close=QPushButton(tr('閉じる'));close.clicked.connect(self.close);layout.addWidget(close)
        inspector.editor.textChanged.connect(self.invalidate)
        inspector.picker.currentIndexChanged.connect(self.invalidate)
        self.invalidate()

    def invalidate(self,*_):
        self.plan=None;self.values.setRowCount(0);self.cards.clear();self.details.clear()
        self.schedule.setRowCount(0)
        self.apply_button.setEnabled(False)
        self.status.setText(tr('プレビュー後に明示的に反映します。入力・部品寸法を変更した場合は再プレビューしてください。'))

    def preview(self):
        self.invalidate()
        try:
            speeds=[float(v) for v in re.split(r'[,、\s]+',self.speed.text().strip())]
            angles=[float(v) for v in re.split(r'[,、\s]+',self.angles.text().strip())] if self.angles.text().strip() else None
            self.plan=plan_flight_input(self.inspector.editor.toPlainText(),self.inspector.picker.currentIndex(),
                                       float(self.altitude.text()),speeds,self.mode.currentData(),angles=angles)
        except (ValueError,OverflowError) as exc:
            self.status.setText(tr('反映できません: ')+tr(str(exc)));return
        p=self.plan
        tas=self.mode.currentData()=='tas'
        self.schedule.setHorizontalHeaderLabels([tr('高度 [m]（入力）'),'TAS [km/h]'+(tr('（入力）') if tas else tr('（換算）')),
            'Mach'+(tr('（換算）') if tas else tr('（入力）')),tr('単位長さRe [{0}]（換算）').format(p.reynolds_unit)])
        self.schedule.setRowCount(len(p.conditions))
        for i,c in enumerate(p.conditions):
            re_value=c.unit_reynolds_per_m if p.reynolds_unit=='1/m' else c.unit_reynolds_per_ft
            for j,v in enumerate((float(self.altitude.text()),c.true_airspeed_kmh,c.mach,re_value)):
                self.schedule.setItem(i,j,QTableWidgetItem(format(v,'.8g')))
        self.values.setHorizontalHeaderLabels(['TAS [km/h]','Mach',f'RNNUB [{p.reynolds_unit}]',tr('確認用基準長'),tr('長さ [m]'),tr('Re（無次元）')])
        rows=p.display_rows();self.values.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,v in enumerate(row):
                self.values.setItem(i,j,QTableWidgetItem(tr('未入力') if v is None else format(v,'.8g') if isinstance(v,float) else str(v)))
        self.cards.setPlainText(tr('原版のREAL入力に合わせて最大有効8桁で反映します（E+00は省略）。\n')+p.insertion)
        self.details.setPlainText(json.dumps(dict(geometry_lengths=p.lengths,
            relation='Re_L = unit_Re_per_m * length_m; diagnostic only',
            conditions=[c.to_dict() for c in p.conditions]),ensure_ascii=False,indent=2))
        affected=[self.inspector.cases[p.case_index].title]
        for case in self.inspector.cases[p.case_index+1:]:
            if not case.inherited:break
            affected.append(case.title)
        self.status.setText(tr('反映先（SAVE継承先は上書きに注意）: ')+' ／ '.join(affected)+'\n'+
                            (tr('迎角: ')+self.angles.text()+'°' if angles else tr('迎角は現在の一覧を保持'))+tr('　反映後に再計算してください。'))
        self.apply_button.setEnabled(True)

    def apply(self):
        if self.plan is None:return
        p=self.plan;editor=self.inspector.editor
        try:p.applied_text(editor.toPlainText())
        except ValueError as exc:
            self.invalidate();self.status.setText(tr(str(exc)));return
        cursor=editor.textCursor();cursor.beginEditBlock()
        cursor.setPosition(len(p.original[:p.position].encode('utf-16-le'))//2)
        cursor.insertText(p.insertion);cursor.endEditBlock()
        self.status.setText(tr('飛行条件を反映しました。空力結果は再計算してください。Ctrl+Zで反映を取り消せます。'))
