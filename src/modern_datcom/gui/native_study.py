"""Task-oriented navigation for the Original Digital DATCOM workbench."""
from ..ui_language import tr
from pathlib import Path
from ..native_result_labels import case_label, flight_label, power_label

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
        self.setWindowTitle(tr("計算前チェック"))
        self.resize(660,350)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        self.items = QListWidget()
        layout.addWidget(self.items)
        self.fix = button(layout, tr("選んだ項目を修正…"), self.navigate)
        self.items.itemDoubleClicked.connect(self.navigate)
        window.editor.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.findings = check_deck(self.window.editor.toPlainText())
        self.items.clear()
        count = sum(f.blocking for f in self.findings)
        self.summary.setText(tr('修正が必要 {0} 件\u3000確認 {1} 件').format(count, len(self.findings) - count) if self.findings else
                             tr("事前チェックを通過しました。原版の方法・適用条件は計算後の出力で確認できます。"))
        for f in self.findings:
            self.items.addItem(tr('ケース {0}\u3000{1}\u3000{2}').format(f.case + 1, tr('修正が必要') if f.blocking else tr('確認'), f.message))
        self.fix.setEnabled(bool(self.findings))
        self.items.setCurrentRow(0)

    def navigate(self,*_):
        i=self.items.currentRow()
        if i<0:
            return
        item=self.findings[i]
        self.close()
        w=self.window
        w.tabs.setCurrentWidget(w.input_page)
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
        form.addRow(tr("ケース・飛行条件"),self.anchor)
        self.mode=QComboBox()
        self.mode.addItems([tr("入力した全機構成"),tr("水平尾翼の効果（主翼＋胴体に水平尾翼を追加）"),tr("基準案と変更案の比較")])
        self.quantity=QComboBox()
        self.quantity.addItems(["CM","CMA","CL","CLA","CD"])
        controls=QHBoxLayout()
        controls.addWidget(self.mode,1)
        controls.addWidget(self.quantity)
        form.addRow(tr("表示する結果"),controls)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        self.pin=button(actions,tr("現在の計算を基準案に保存"),self.pin_current)
        button(actions,tr("保存済みの基準案を開く…"),self.open_baseline)
        self.copy=button(actions,tr("基準案を複製して編集"),self.duplicate)
        self.diff=button(actions,tr("基準案からの変更点"),self.show_changes)
        self.save=button(actions,tr("グラフ付きExcelに保存…"),window.export_excel_current)
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.plot=plot_class()
        layout.addWidget(self.plot,1)
        self.point=QLabel(tr("グラフの点をクリックすると迎角・値・単位を確認できます。"))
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
                signature=(condition(t), frozenset(t.context.get("power_effect_lines", {})))
                if t.kind!="static" or signature in seen:
                    continue
                seen.add(signature)
                caption = tr('{0} ｜ {1} ｜ 重心 XCG {2}').format(case_label(t.context.get('case_id')), flight_label(t), token(t, 'XCG') or '—')
                self.anchor.addItem(" ｜ ".join(filter(None, (power_label(t.context), caption))), i)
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
            self.note.setText(tr("現在の入力を計算してください。") if not self.result else tr("この実行に静的係数表はありません。"))
            return
        anchor=self.result.output.tables[self.anchor.currentData()]
        quantity=self.quantity.currentText()
        heading=full_heading(self.deck,anchor.context.get("case_id"))
        mode=self.mode.currentIndex()
        try:
            if mode==1:
                curves=tuple(curve(self.result,matching(self.result,anchor,h),quantity,label)
                             for h,label in ((BW,tr("尾翼なし")),(BWH,tr("水平尾翼あり"))))
            else:
                if not heading:
                    raise ValueError(tr("このケースの全機構成を入力と照合できません。「結果・グラフ」で原版の出力見出しを選択してください。"))
                table=matching(self.result,anchor,heading)
                curves=(curve(self.result,table,quantity,tr("変更案") if mode==2 else tr("全機")),)
                if mode==2:
                    if self.base_result is None:
                        raise ValueError(tr("比較元の計算を「基準案に保存」してください。"))
                    if self.base_result.metadata["engine"].get("sha256")!=self.result.metadata["engine"].get("sha256"):
                        raise ValueError(tr("基準案と計算エンジンが異なります。"))
                    if full_heading(self.base_deck,anchor.context.get("case_id"))!=heading:
                        raise ValueError(tr("基準案と変更案の全機構成またはケース名が異なります。"))
                    base=matching(self.base_result,anchor,heading,refs=False)
                    changed_scale = changed_reference_scale(base,table)
                    if changed_scale:
                        raise ValueError(tr("係数の基準寸法が異なります（")+changed_scale+tr("）。同じ基準寸法を指定して再計算すると比較できます。"))
                    curves=(curve(self.base_result,base,quantity,tr("基準案")),*curves)
            self.curves=curves
            self.plot.show_curves(curves)
            self.note.setText(tr("同じ飛行条件で水平尾翼の効果を比較（両系列とも垂直尾翼を含みません）。") if mode==1 else
                              tr("各曲線の重心・構成・単位を凡例で確認してください。"))
            self.point.setText(tr("点をクリックして迎角・値・単位を確認できます。CM の傾き Cmα が負の区間では、迎角が増えると機首下げ方向にモーメントが変化します。") if quantity=="CM" else
                               tr("グラフの点をクリックして迎角・値・単位を確認できます。"))
            self.save.setEnabled(True)
        except ValueError as exc:
            self.note.setText(tr(str(exc)))

    def select_point(self,series,index):
        c=self.curves[series]
        alpha,value,raw,status=c.samples[index]
        slope=f" ｜ Cmα = {c.cma[index] or '未印字'} [{c.cma_unit}]" if c.quantity=="CM" else ""
        self.point.setText(tr('{0} ｜ 迎角 {1:g}° ｜ {2} = {3} [{4}]').format(c.name, alpha, c.quantity, raw, c.unit)+slope)

    def pin_current(self):
        if self.result:
            self.base_result,self.base_deck=self.result,self.deck
            self.refresh()
            self.point.setText(tr("基準案の入力と出力を保持しました。保存先 ")+str(self.base_result.archive))

    def open_baseline(self):
        path,_=QFileDialog.getOpenFileName(self,tr("基準案の run.json を選択"),str(self.window.archive_root),tr("計算記録 (run.json)"))
        if path:
            try:
                self.base_result,self.base_deck=read_baseline(path)
            except (ValueError,OSError) as exc:
                self.point.setText(tr(str(exc)))
                return
            self.mode.setCurrentIndex(2)
            self.refresh()
            self.point.setText(tr("読み込んだ基準案　")+str(self.base_result.archive))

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
            self.window.status.setText(tr("変更案を編集中。寸法や重心を編集して再計算してください。"))

    def show_changes(self):
        dialog=QDialog(self)
        dialog.setWindowTitle(tr("基準案からの変更点"))
        layout=QVBoxLayout(dialog)
        text=QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(edit_summary(self.base_deck,self.window.editor.toPlainText()))
        layout.addWidget(text)
        dialog.resize(850,460)
        dialog.exec()
