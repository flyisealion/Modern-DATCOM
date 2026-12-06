"""Edit native trailing-edge devices from the input-shape window."""
from ..ui_language import tr
from math import isfinite
import re

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from ..control_surface import (COLORS, NAMES, ControlPairError, ControlSurface, host, linked_angles,
                               planform, read_surface, suggested_surface, trailing_tangents,
                               validate_pairs, write_surface)


def numbers(text):
    try:
        values=tuple(float(s) for s in re.split(r"[,、，\s]+",text.strip().replace("−","-")))
        if all(isfinite(v) for v in values):
            return values
    except ValueError:
        pass
    raise ValueError(tr("数値を入力してください。複数の舵角はカンマまたは空白で区切ります。"))


class SurfaceEditor(QDialog):
    def __init__(self, inspector):
        super().__init__(inspector.shape)
        self.inspector=inspector
        self.index=inspector.picker.currentIndex()
        self.case=inspector.cases[self.index]
        self.original=inspector.editor.toPlainText()
        self.existing=read_surface(self.case, for_edit=True)
        self.setWindowTitle(tr("操舵面の追加・編集"))
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        self.kind=QComboBox()
        for key,title in NAMES.items():
            self.kind.addItem(tr(title),key)
        form.addRow(tr("操舵面"),self.kind)
        self.description=QLabel()
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        form=QFormLayout()
        layout.addLayout(form)
        self.fields={}
        unit=self.case.unit
        for key,label in (("inner",tr('中心線から内端まで [{0}]').format(unit)),("outer",tr('中心線から外端まで [{0}]').format(unit)),
                          ("chord_in",tr('内端の舵面弦長 [{0}]').format(unit)),("chord_out",tr('外端の舵面弦長 [{0}]').format(unit)),
                          ("left",tr("舵角 [°]")),("magnitude",tr("右の舵角の大きさ [°]")),("right",tr("右の舵角（自動）[°]")),
                          ("PHETE",tr("翼型後縁の正接 PHETE")),("PHETEP",tr("翼型後縁の正接 PHETEP"))):
            field=QLineEdit()
            self.fields[key]=field
            form.addRow(label,field)
        self.form=form
        self.differential=QCheckBox(tr("差動エルロン（左右の舵角の大きさを個別に指定）"))
        form.insertRow(form.getWidgetPosition(self.fields["left"])[0], self.differential)
        self.fields["right"].setReadOnly(True)
        self.differential.toggled.connect(self.refresh_link)
        for key in ("left", "magnitude"):
            self.fields[key].textChanged.connect(self.refresh_link)
        self.mode=QComboBox()
        self.mode.addItem(tr("翼幅・翼弦の割合 [%]"),True)
        self.mode.addItem(tr('中心線からの実寸 [{0}]').format(unit),False)
        self.mode.setCurrentIndex(1 if self.existing else 0)
        self.percent=self.mode.currentData()
        form.insertRow(0,tr("寸法の入力方法"),self.mode)
        self.mode.currentIndexChanged.connect(self.switch_units)
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(self.buttons)
        self.buttons.accepted.connect(self.apply)
        self.buttons.rejected.connect(self.reject)
        self.kind.setCurrentIndex(self.kind.findData(self.existing.kind if self.existing else
                                       ("elevator" if inspector.geometry_browser.part=="tail" else "flap")))
        self.kind.currentIndexChanged.connect(self.load_kind)
        inspector.profile_timer.timeout.connect(self.fill_section_when_ready)
        self.load_kind()

    def load_kind(self):
        kind=self.kind.currentData()
        editing=self.existing and self.existing.kind==kind
        new_wing=kind=="flap" and any(f.group=="HTPLNF" for f in self.case.fields)
        self.description.setText((tr("選択中のケースの舵面を更新します。") if editing else
            tr("選択中の形状・飛行条件を複製し、独立した操舵ケースを追加します。寸法・舵角の初期値は編集例です。"))
            +(tr(" 主翼フラップ用の複製から水平尾翼を外します（原版の舵面割当）。") if new_wing else "")
            +tr(" 舵面弦長はヒンジから後縁まで。正の舵角は後縁下げです。"))
        self.form.setRowVisible(self.fields["right"],kind=="aileron")
        self.form.setRowVisible(self.differential,kind=="aileron")
        self.form.setRowVisible(self.fields["PHETEP"],kind!="aileron")
        self.form.labelForField(self.fields["left"]).setText(tr("左の舵角 [°]") if kind=="aileron" else tr("左右共通の舵角 [°]"))
        ok=self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText(tr("ケースの舵面を更新") if editing else tr("操舵ケースを追加"))
        try:
            device=self.existing if editing else suggested_surface(self.case,kind)
        except ValueError as e:
            for w in self.fields.values():
                w.clear()
            self.note.setText(str(e))
            ok.setEnabled(False)
            return
        ok.setEnabled(True)
        self.show_dimensions([device.inner,device.outer,device.chord_in,device.chord_out])
        self.fields["left"].setText(", ".join(str(left) for left,_ in device.angles))
        self.fields["magnitude"].setText(", ".join(str(abs(right)) for _,right in device.angles))
        pairing_warning=""
        try:
            validate_pairs(kind, device.angles)
        except ControlPairError as exc:
            pairing_warning=tr('元の入力に不整合があります。{0} 更新すると左の舵角に連動します。 ').format(exc)
        self.differential.setChecked(kind=="aileron" and not pairing_warning and
                                     any(abs(l)!=abs(r) for l,r in device.angles))
        self.refresh_link()
        section=self.inspector.profiles.get(self.inspector.profile_codes.get(host(kind)))
        try:
            values=trailing_tangents(section) if section else {}
        except ValueError:
            values={}
        for k in ("PHETE","PHETEP"):
            old=self.case.scalar("ASYFLP" if kind=="aileron" else "SYMFLP",k) if editing else None
            v=old if old is not None else values.get(k)
            self.fields[k].setText("" if v is None else f"{v:.10g}")
            self.fields[k].setModified(False)
            self.fields[k].setPlaceholderText(tr("翼型を指定するか、資料の値を入力"))
        self.note.setText(pairing_warning+tr("舵角は1～9条件。")
                          +(tr(" 左の舵角を入力すると右は逆方向になります。") if kind=="aileron"
                            else tr(" 入力した各舵角を左右に共通で使用します。"))
                          +tr(" 後縁の正接は既存入力または取得済み翼型座標から表示します。")
                          +(tr(" 新規の対称舵面はバランス長 CB=0 の単純後縁舵です。") if not editing and kind!="aileron" else ""))

    def paired_angles(self):
        kind=self.kind.currentData()
        magnitudes=(numbers(self.fields["magnitude"].text())
                    if kind=="aileron" and self.differential.isChecked() else None)
        return linked_angles(kind,numbers(self.fields["left"].text()),magnitudes)

    def refresh_link(self):
        aileron=self.kind.currentData()=="aileron"
        self.form.setRowVisible(self.fields["magnitude"],aileron and self.differential.isChecked())
        if aileron:
            try:
                pairs=self.paired_angles()
            except ValueError:
                self.fields["right"].clear()
            else:
                self.fields["right"].setText(", ".join(str(right) for _,right in pairs))

    def fill_section_when_ready(self):
        section=self.inspector.profiles.get(self.inspector.profile_codes.get(host(self.kind.currentData())))
        if not section:
            return
        try:
            values=trailing_tangents(section)
        except ValueError:
            return
        for k,v in values.items():
            field=self.fields[k]
            if not field.isModified() and not field.text():
                field.setText(f"{v:.10g}")

    def dimensions(self):
        vals=[]
        for k in ("inner","outer","chord_in","chord_out"):
            field=numbers(self.fields[k].text())
            if len(field)!=1:
                raise ValueError(tr("各寸法には1つの値を入力してください。"))
            vals.append(field[0])
        if self.percent:
            span,exposed,root,tip=planform(self.case,self.kind.currentData())
            for i in range(2):
                vals[i]=span-exposed+vals[i]*exposed/100
                vals[i+2]*=(root+(tip-root)*vals[i]/span)/100
        return vals

    def show_dimensions(self, dims):
        span,exposed,root,tip=planform(self.case,self.kind.currentData())
        yi,yo,ci,co=dims
        unit=self.case.unit
        if self.percent:
            dims=[(y-span+exposed)*100/exposed for y in (yi,yo)]+[
                chord*100/(root+(tip-root)*y/span) for chord,y in ((ci,yi),(co,yo))]
        labels=((tr("露出翼根から内端 [%]"),tr("露出翼根から外端 [%]"),tr("内端の局所翼弦に対する舵面 [%]"),tr("外端の局所翼弦に対する舵面 [%]"))
                if self.percent else tuple(f"{s} [{unit}]" for s in (tr("中心線から内端まで"),tr("中心線から外端まで"),tr("内端の舵面弦長"),tr("外端の舵面弦長"))))
        for k,value,label in zip(("inner","outer","chord_in","chord_out"),dims,labels):
            self.fields[k].setText(f"{value:.12g}")
            self.form.labelForField(self.fields[k]).setText(label)

    def switch_units(self):
        try:
            dims=self.dimensions()
            self.percent=self.mode.currentData()
            self.show_dimensions(dims)
        except (ValueError,ZeroDivisionError) as exc:
            with QSignalBlocker(self.mode):
                self.percent=not self.mode.currentData()
                self.mode.setCurrentIndex(self.mode.findData(self.percent))
            self.note.setText(tr(str(exc)))

    def apply(self):
        try:
            if self.original!=self.inspector.editor.toPlainText() or self.inspector.picker.currentIndex()!=self.index:
                raise ValueError(tr("編集中にケースが変わりました。閉じて開き直してください。"))
            kind=self.kind.currentData()
            angles=self.paired_angles()
            def single(key):
                vs=numbers(self.fields[key].text())
                if len(vs)!=1:
                    raise ValueError(tr("寸法と後縁の正接は1欄に1値です。"))
                return vs[0]
            device=ControlSurface(kind,*self.dimensions(),angles)
            section={k:single(k) for k in (("PHETE",) if kind=="aileron" else ("PHETE","PHETEP"))
                     if self.fields[k].text().strip()}
            text,index=write_surface(self.original,self.index,device,section)
            cursor=self.inspector.editor.textCursor()
            cursor.beginEditBlock()
            cursor.select(QTextCursor.SelectionType.Document)
            cursor.insertText(text)
            cursor.endEditBlock()
            self.inspector.picker.setCurrentIndex(index)
            self.accept()
        except ValueError as exc:
            self.note.setText(tr(str(exc)))


class ControlsBar(QWidget):
    def __init__(self, inspector):
        super().__init__()
        self.inspector=inspector
        self.device=None
        self.bound_index=-1
        row=QHBoxLayout(self)
        row.setContentsMargins(0,0,0,0)
        row.addWidget(QLabel(tr("ケース")))
        self.case_picker=QComboBox()
        self.case_picker.setMinimumContentsLength(10)
        self.case_picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.case_picker,1)
        self.case_picker.currentIndexChanged.connect(inspector.picker.setCurrentIndex)
        self.edit=QPushButton(tr("操舵面を追加・編集…"))
        self.edit.clicked.connect(self.open_editor)
        row.addWidget(self.edit)
        self.legend=QLabel()
        row.addWidget(self.legend)
        self.angles=QComboBox()
        self.angles.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.angles.setAccessibleName(tr("表示する操舵角（後縁下げが正）"))
        self.angles.currentIndexChanged.connect(lambda:inspector.collect_profiles())
        row.addWidget(self.angles)

    def bind(self, case, index):
        old=self.angles.currentData() if self.bound_index==index else None
        self.bound_index=index
        picker=self.inspector.picker
        with QSignalBlocker(self.case_picker):
            titles=[picker.itemText(i) for i in range(picker.count())]
            if titles!=[self.case_picker.itemText(i) for i in range(self.case_picker.count())]:
                self.case_picker.clear()
                self.case_picker.addItems(titles)
            self.case_picker.setCurrentIndex(index)
        reason=""
        can_repair=False
        self.device=None
        try:
            self.device=read_surface(case)
        except ControlPairError as exc:
            reason=tr(str(exc))
            can_repair=True
        except ValueError as exc:
            reason=tr(str(exc))
        self.edit.setEnabled(bool(case and not case.inherited and (not reason or can_repair)))
        self.edit.setToolTip(reason or tr("フラップ・補助翼・昇降舵の寸法と舵角条件を入力"))
        with QSignalBlocker(self.angles):
            self.angles.clear()
            if self.device:
                d=self.device
                for i,pair in enumerate(d.angles):
                    self.angles.addItem(d.angle_label(i),pair)
                self.angles.setCurrentIndex(next((i for i,p in enumerate(d.angles) if tuple(old or (0.,0.))==p),0))
                self.legend.setText(tr('<b style="color:{0}">■</b> {1}\u3000舵角').format(COLORS[d.kind], tr(NAMES[d.kind])))
            else:
                self.legend.setText(tr("舵角の修正が必要") if can_repair else
                                    (tr("操舵面未指定") if not reason else tr("操舵面の表示対象外")))
            self.legend.setToolTip(reason or tr("破線はヒンジ線。後縁下げが正。"))
        self.angles.setVisible(bool(self.device))

    def open_editor(self):
        SurfaceEditor(self.inspector).exec()
