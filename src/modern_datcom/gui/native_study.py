"""Task-oriented navigation for the Original Digital DATCOM workbench."""
from pathlib import Path
from ..native_aircraft_examples import AIRCRAFT_DIR, AIRCRAFT_EXAMPLES
from ..native_result_labels import case_label, flight_label

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import (QWidget, QLabel, QPushButton, QComboBox, QVBoxLayout, QHBoxLayout,
    QFormLayout, QDialog, QPlainTextEdit, QListWidget, QFileDialog)

from ..native_study import (BW, BWH, changed_reference_scale, check_deck, condition, curve,
                            edit_summary, full_heading, matching, read_baseline, token)


def button(layout, text, callback):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    layout.addWidget(widget)
    return widget


class PrecheckDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("計算前チェック")
        self.resize(660,350)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.items = QListWidget()
        layout.addWidget(self.items)
        self.fix = button(layout, "選んだ項目を修正…", self.navigate)
        self.items.itemDoubleClicked.connect(self.navigate)
        window.editor.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.findings = check_deck(self.window.editor.toPlainText())
        self.items.clear()
        count = sum(f.blocking for f in self.findings)
        self.summary.setText(f"修正が必要 {count} 件　確認 {len(self.findings)-count} 件" if self.findings else
                             "事前チェックを通過しました。原版の方法・適用条件は計算後の出力で確認できます。")
        for f in self.findings:
            self.items.addItem(f"ケース {f.case+1}　{'修正が必要' if f.blocking else '確認'}　{f.message}")
        self.fix.setEnabled(bool(self.findings))
        self.items.setCurrentRow(0)

    def navigate(self,*_):
        i=self.items.currentRow()
        if i<0:
            return
        item=self.findings[i]
        self.close()
        w=self.window
        w.tabs.setCurrentIndex(0)
        w.inspector.picker.setCurrentIndex(item.case)
        if item.target=="flight":
            w.inspector.show_flight()
        elif item.target in ("body","wing","tail"):
            w.inspector.show_shape()
            browser=w.inspector.geometry_browser
            browser.select_part(item.target)
            if item.target=="body":
                browser.component_action()
        else:
            w.raw_toggle.setChecked(True)
            w.editor.setFocus()


class StudyView(QWidget):
    def __init__(self, window, plot_class):
        super().__init__()
        self.window = window
        self.result = self.base_result = None
        self.deck = self.base_deck = ""
        self.curves = ()
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.anchor=QComboBox()
        form.addRow("ケース・飛行条件",self.anchor)
        self.mode=QComboBox()
        self.mode.addItems(["入力した全機構成","水平尾翼の効果（主翼＋胴体に水平尾翼を追加）","基準案と変更案の比較"])
        self.quantity=QComboBox()
        self.quantity.addItems(["CM","CMA","CL","CLA","CD"])
        controls=QHBoxLayout()
        controls.addWidget(self.mode,1)
        controls.addWidget(self.quantity)
        form.addRow("表示する結果",controls)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        self.pin=button(actions,"現在の計算を基準案に保存",self.pin_current)
        button(actions,"保存済みの基準案を開く…",self.open_baseline)
        self.copy=button(actions,"基準案を複製して編集",self.duplicate)
        self.diff=button(actions,"基準案からの変更点",self.show_changes)
        self.save=button(actions,"グラフ付きExcelに保存…",window.export_excel_current)
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.plot=plot_class()
        layout.addWidget(self.plot,1)
        self.point=QLabel("グラフの点をクリックすると迎角・値・単位を確認できます。")
        self.point.setWordWrap(True)
        layout.addWidget(self.point)
        self.plot.picked.connect(self.select_point)
        self.anchor.currentIndexChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.refresh)
        self.quantity.currentIndexChanged.connect(self.refresh)
        self.bind(None,"")

    def bind(self,result,deck):
        self.result,self.deck=result,deck
        with QSignalBlocker(self.anchor):
            self.anchor.clear()
            seen=set()
            for i,t in enumerate(result.output.tables if result else ()):
                signature=condition(t)
                if t.kind!="static" or signature in seen:
                    continue
                seen.add(signature)
                self.anchor.addItem(f"{case_label(t.context.get('case_id'))} ｜ {flight_label(t)} ｜ 重心 XCG {token(t,'XCG') or '—'}",i)
                self.anchor.setItemData(self.anchor.count()-1,t.context.get('case_id'),Qt.ItemDataRole.ToolTipRole)
        self.refresh()

    def refresh(self,*_):
        self.curves=()
        self.plot.bind()
        self.point.setText("")
        self.pin.setEnabled(self.result is not None)
        self.copy.setEnabled(self.base_result is not None)
        self.diff.setEnabled(self.base_result is not None)
        self.save.setEnabled(False)
        if self.result is None or self.anchor.currentIndex()<0:
            self.note.setText("現在の入力を計算してください。" if not self.result else "この実行に静的係数表はありません。")
            return
        anchor=self.result.output.tables[self.anchor.currentData()]
        quantity=self.quantity.currentText()
        heading=full_heading(self.deck,anchor.context.get("case_id"))
        mode=self.mode.currentIndex()
        try:
            if mode==1:
                curves=tuple(curve(self.result,matching(self.result,anchor,h),quantity,label)
                             for h,label in ((BW,"尾翼なし"),(BWH,"水平尾翼あり")))
            else:
                if not heading:
                    raise ValueError("このケースの全機構成を入力と照合できません。「結果・グラフ」で原版の出力見出しを選択してください。")
                table=matching(self.result,anchor,heading)
                curves=(curve(self.result,table,quantity,"変更案" if mode==2 else "全機"),)
                if mode==2:
                    if self.base_result is None:
                        raise ValueError("比較元の計算を「基準案に保存」してください。")
                    if self.base_result.metadata["engine"].get("sha256")!=self.result.metadata["engine"].get("sha256"):
                        raise ValueError("基準案と計算エンジンが異なります。")
                    if full_heading(self.base_deck,anchor.context.get("case_id"))!=heading:
                        raise ValueError("基準案と変更案の全機構成またはケース名が異なります。")
                    base=matching(self.base_result,anchor,heading,refs=False)
                    changed_scale = changed_reference_scale(base,table)
                    if changed_scale:
                        raise ValueError("係数の基準寸法が異なります（"+changed_scale+"）。同じ基準寸法を指定して再計算すると比較できます。")
                    curves=(curve(self.base_result,base,quantity,"基準案"),*curves)
            self.curves=curves
            self.plot.show_curves(curves)
            self.note.setText("同じ飛行条件で水平尾翼の効果を比較（両系列とも垂直尾翼を含みません）。" if mode==1 else
                              "各曲線の重心・構成・単位を凡例で確認してください。")
            self.point.setText("点をクリックして迎角・値・単位を確認できます。CM の傾き Cmα が負の区間では、迎角が増えると機首下げ方向にモーメントが変化します。" if quantity=="CM" else
                               "グラフの点をクリックして迎角・値・単位を確認できます。")
            self.save.setEnabled(True)
        except ValueError as exc:
            self.note.setText(str(exc))

    def select_point(self,series,index):
        c=self.curves[series]
        alpha,value,raw,status=c.samples[index]
        slope=f" ｜ Cmα = {c.cma[index] or '未印字'} [{c.cma_unit}]" if c.quantity=="CM" else ""
        self.point.setText(f"{c.name} ｜ 迎角 {alpha:g}° ｜ {c.quantity} = {raw} [{c.unit}]"+slope)

    def pin_current(self):
        if self.result:
            self.base_result,self.base_deck=self.result,self.deck
            self.refresh()
            self.point.setText("基準案の入力と出力を保持しました。保存先 "+str(self.base_result.archive))

    def open_baseline(self):
        path,_=QFileDialog.getOpenFileName(self,"基準案の run.json を選択",str(self.window.archive_root),"計算記録 (run.json)")
        if path:
            try:
                self.base_result,self.base_deck=read_baseline(path)
            except (ValueError,OSError) as exc:
                self.point.setText(str(exc))
                return
            self.mode.setCurrentIndex(2)
            self.refresh()
            self.point.setText("読み込んだ基準案　"+str(self.base_result.archive))

    def duplicate(self):
        if self.base_result and self.window.confirm_replace():
            self.window.load_bytes(self.base_deck.encode("ascii"),"design-variant.inp")
            self.mode.setCurrentIndex(2)
            self.window.study_on_finish=True
            inspector=self.window.inspector
            cases=inspector.cases
            if cases:
                inspector.picker.setCurrentIndex(0)
                for i,f in enumerate(cases[0].fields):
                    if (f.group,f.name)==("SYNTHS","XCG"):
                        inspector.fields.setCurrentCell(i,2)
                        inspector.fields.scrollToItem(inspector.fields.item(i,2))
                        break
            self.window.status.setText("変更案を編集中。寸法や重心を編集して再計算してください。")

    def show_changes(self):
        dialog=QDialog(self)
        dialog.setWindowTitle("基準案からの変更点")
        layout=QVBoxLayout(dialog)
        text=QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(edit_summary(self.base_deck,self.window.editor.toPlainText()))
        layout.addWidget(text)
        dialog.resize(850,460)
        dialog.exec()


class StartPage(QWidget):
    def __init__(self,window):
        super().__init__()
        self.window=window
        layout=QVBoxLayout(self)
        layout.setSpacing(14)
        title=QLabel("どの機体を解析しますか？")
        f=title.font()
        f.setPointSize(f.pointSize()+5)
        title.setFont(f)
        layout.addWidget(title)
        layout.addWidget(QLabel("実機サンプルを開く"))
        self.aircraft_buttons = {}
        for model in AIRCRAFT_EXAMPLES:
            self.aircraft_buttons[model.filename] = button(
                layout, model.title, lambda checked=False, model=model: self.open_aircraft(model))
            description = QLabel(model.description)
            description.setWordWrap(True)
            layout.addWidget(description)
        button(layout, "サンプルの寸法・出典・近似箇所を見る", self.show_aircraft_notes)
        button(layout,"自分の機体を入力する　｜　新規の機体・飛行条件",self.new_design)
        button(layout,"既存の DATCOM 入力を開く…",window.open_deck)
        layout.addStretch()

    def open_aircraft(self, model):
        from PySide6.QtWidgets import QMessageBox
        w = self.window
        if not w.confirm_replace():
            return
        try:
            data = (w.root / AIRCRAFT_DIR / model.filename).read_bytes()
        except OSError as exc:
            QMessageBox.warning(self, model.title, f"機体の入力ファイルを開けません。\n{exc}")
            return
        if w.load_bytes(data, model.filename):
            w.raw_toggle.setChecked(False)
            w.study.mode.setCurrentIndex(0)
            w.status.setText(f"{model.title}　迎角 0～8°。「Original DATCOMで計算」を押してください。")

    def show_aircraft_notes(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("実機サンプルの寸法・出典・近似箇所")
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        try:
            notes = (self.window.root / AIRCRAFT_DIR / "sources_ja.txt").read_text(encoding="utf8")
        except OSError as exc:
            notes = f"資料を開けません。\n{exc}"
        text.setPlainText(notes)
        layout.addWidget(text)
        dialog.resize(780, 530)
        dialog.exec()

    def new_design(self):
        w=self.window
        if w.confirm_replace():
            w.load_bytes(b"DIM M\nCASEID STUDENT AIRCRAFT\nNEXT CASE\n","student-aircraft.inp")
            w.raw_toggle.setChecked(False)
            w.study_on_finish=True
            w.study.mode.setCurrentIndex(0)
            w.inspector.show_shape()
            w.status.setText("新規機体（m）。部品を選んで寸法を入力し、「飛行条件」と「全入力項目」で解析条件を設定してください。")
