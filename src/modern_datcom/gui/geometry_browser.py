"""Component and cross-section editing beside the native 3D viewport."""
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

from ..native_fields import CATALOG, converted, units
from ..native_geometry_edit import GROUPS, PARTS, STATIONS, deck_edits, literal, surface_fields, translation_edits
from .native_input_colors import InputKind, color_editor, color_item, edit_text


def fixed_item(text):
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def caption(group,key,unit,length=None,angle=None):
    kind, meaning = CATALOG[group][key]
    _,suffix=units(kind,unit,length,angle)
    return meaning + (f" [{suffix}]" if suffix else "")


class BodyStations(QDialog):
    def __init__(self, parent, case, length=None):
        super().__init__(parent)
        self.setWindowTitle("胴体断面の編集")
        self.resize(620,460)
        layout = QVBoxLayout(self)
        columns = {f.name.split("(")[0] for f in case.fields if f.group=="BODY"} if case else set()
        self.keys = [k for k in STATIONS if k=="X" or k in columns]
        if len(self.keys)==1:
            self.keys.append("R")
        vectors = {k:case.vector("BODY",k) if case else [] for k in self.keys}
        self.original=vectors
        count = case.scalar("BODY","NX") if case else None
        self.original_count=count
        if count is not None and count in range(1,21):
            n = int(count)
        else:
            n = max(2, min(20,max(map(len,vectors.values()))))
        self.grid = QTableWidget(n,len(self.keys))
        color_editor(self.grid,InputKind.COMPONENT)
        names = {"X":"前後位置","R":"半幅（円は半径）","S":"面積","P":"周長","ZU":"上面高さ","ZL":"下面高さ"}
        unit = case.unit if case else "ft"
        self.scales={k:units(CATALOG["BODY"][k][0],unit,length,None) for k in self.keys}
        self.grid.setHorizontalHeaderLabels([f"{names[k]} {k} [{self.scales[k][1]}]" for k in self.keys])
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for c,k in enumerate(self.keys):
            for r in range(n):
                value = vectors[k][r] if r<len(vectors[k]) else None
                self.set_value(r,c,converted(str(value),self.scales[k][0]) if value is not None else "")
        layout.addWidget(self.grid)
        row = QHBoxLayout()
        layout.addLayout(row)
        insert,remove = QPushButton("断面を挿入"),QPushButton("選択断面を削除")
        row.addWidget(insert)
        row.addWidget(remove)
        insert.clicked.connect(self.insert_row)
        remove.clicked.connect(lambda:self.grid.removeRow(self.grid.currentRow()) if self.grid.currentRow()>=0 else None)
        self.note = QLabel("水色の欄は部品設定と連動します。前後位置を機首側から順に入力してください。")
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)

    def insert_row(self):
        if self.grid.rowCount()>=20:
            self.note.setText("断面数の上限は20です。")
            return
        row=self.grid.currentRow()+1 if self.grid.currentRow()>=0 else self.grid.rowCount()
        self.grid.insertRow(row)
        for column in range(self.grid.columnCount()):
            self.set_value(row,column,"")
        self.grid.setCurrentCell(row,0)

    def set_value(self,row,column,value):
        item=QTableWidgetItem(value)
        color_item(item,InputKind.COMPONENT)
        self.grid.setItem(row,column,item)

    def validate(self):
        try:
            n=self.grid.rowCount()
            if not 2<=n<=20:
                raise ValueError("2～20の断面を入力してください。")
            changes = {} if self.original_count==n else {("BODY","NX"):[str(n)]}
            for c,key in enumerate(self.keys):
                values=[literal(self.grid.item(r,c).text() if self.grid.item(r,c) else "") for r in range(n)]
                scale=self.scales[key][0]
                values=[str(self.original[key][r]) if r<len(self.original[key]) and self.original[key][r] is not None
                        and v==converted(str(self.original[key][r]),scale) else converted(v,1/scale)
                        for r,v in enumerate(values)]
                numbers=[float(v.replace("D","E")) for v in values]
                if key=="X" and any(a>=b for a,b in zip(numbers,numbers[1:])):
                    raise ValueError("前後位置は昇順にしてください。")
                if key in ("R","S","P") and min(numbers)<0:
                    raise ValueError("半径・面積・周長には0以上を入力してください。")
                if numbers != self.original[key][:n] or self.original_count!=n:
                    changes["BODY",key]=values
            self.changes=changes
            self.accept()
        except ValueError as exc:
            self.note.setText(str(exc))


class GeometryBrowser(QWidget):
    def __init__(self, inspector):
        super().__init__()
        self.inspector=inspector
        self.case=None
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(QLabel("編集する部品"))
        self.parts=QListWidget()
        for part,name in PARTS.items():
            item=QListWidgetItem(name,self.parts)
            item.setData(Qt.ItemDataRole.UserRole,part)
        self.parts.setFixedHeight(self.parts.sizeHintForRow(0)*len(PARTS)+2*self.parts.frameWidth()+4)
        self.parts.setCurrentRow(1)
        layout.addWidget(self.parts)
        self.action=QPushButton()
        layout.addWidget(self.action)
        self.airfoil=QPushButton()
        self.airfoil.clicked.connect(self.edit_airfoil)
        layout.addWidget(self.airfoil)
        self.table=QTableWidget(0,2)
        color_editor(self.table,InputKind.COMPONENT)
        self.table.setHorizontalHeaderLabels(["形状パラメータ","部品設定値"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1,78)
        layout.addWidget(self.table,1)
        steps=QHBoxLayout()
        layout.addLayout(steps)
        steps.addWidget(QLabel("変更幅"))
        self.step=QDoubleSpinBox()
        self.step.setDecimals(5)
        self.step.setRange(.00001,1e7)
        self.step.setValue(.1)
        steps.addWidget(self.step)
        for label,sign in (("−",-1),("＋",1)):
            b=QPushButton(label)
            steps.addWidget(b)
            b.clicked.connect(lambda _,s=sign:self.nudge(s))
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        undo=QPushButton("元に戻す")
        undo.clicked.connect(inspector.editor.undo)
        layout.addWidget(undo)
        self.action.clicked.connect(self.component_action)
        self.table.itemChanged.connect(self.edit)
        self.table.currentCellChanged.connect(self.select_dimension)
        self.parts.currentRowChanged.connect(self.refresh)

    @property
    def part(self):
        return self.parts.currentItem().data(Qt.ItemDataRole.UserRole)

    def select_part(self,part):
        if part in PARTS:
            self.parts.setCurrentRow(list(PARTS).index(part))

    def select_dimension(self,row,*_):
        if 0<=row<len(self.keys):
            self.inspector.measure_field(*self.keys[row])

    def bind(self,case):
        self.case=case
        groups={f.group for f in case.fields} if case else set()
        for row,(part,name) in enumerate(PARTS.items()):
            self.parts.item(row).setText(name if GROUPS[part] in groups else name+"　（明示入力なし）")
        self.refresh()

    def refresh(self,*_):
        part=self.part
        self.inspector.model_canvas.select_part(part)
        group=GROUPS[part]
        self.present=bool(self.case and any(f.group==group for f in self.case.fields))
        locked=bool(self.case and self.case.inherited)
        self.action.setVisible(part=="body" or not self.present)
        self.action.setEnabled(not locked)
        self.action.setText("胴体断面を編集…" if part=="body" else PARTS[part]+"を追加…")
        self.airfoil.setVisible(part!="body" and self.present)
        self.airfoil.setEnabled(not locked)
        if part!="body":
            surface=group[0] if part!="ventral" else "F"
            cards=self.case.airfoil_cards(surface) if self.case else []
            self.airfoil.setText("翼型　"+(cards[-1].value[9:].strip() if cards else "NACAを指定…"))
            self.airfoil.setEnabled(not locked and len(cards)<=1)
        self.keys=surface_fields(part) if part!="body" and self.present else []
        self.table.setEnabled(not locked)
        unit=self.case.unit if self.case else "ft"
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.keys))
            for i,(g,k) in enumerate(self.keys):
                field=next((f for f in reversed(self.case.fields) if f.group==g and f.name==k),None)
                factor,_=self.scale(g,k)
                label=fixed_item(caption(g,k,unit,self.inspector.length_units.value,self.inspector.angle_units.value))
                label.setToolTip(g+" / "+k)
                self.table.setItem(i,0,label)
                try:
                    shown=converted(field.value,factor) if field else ""
                except ValueError:
                    shown=field.value
                item=QTableWidgetItem(shown)
                color_item(item,InputKind.COMPONENT)
                self.table.setItem(i,1,item)
        self.note.setText("SAVE継承ケースの形状は継承元で編集してください。" if locked else
                          "値をダブルクリックしてEnterで反映。変更幅と＋／−で微調整できます。" if self.keys else
                          "寸法を入力して「OK」で機体に反映します。")

    def scale(self,g,k):
        return units(CATALOG[g][k][0],self.case.unit if self.case else "ft",
                     self.inspector.length_units.value,self.inspector.angle_units.value)

    def commit(self,changes):
        editor=self.inspector.editor
        text=editor.toPlainText()
        patches=deck_edits(text,self.case,changes)
        cursor=editor.textCursor()
        cursor.beginEditBlock()
        for start,end,value in patches:
            cursor.setPosition(len(text[:start].encode("utf-16-le"))//2)
            cursor.setPosition(len(text[:end].encode("utf-16-le"))//2,QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(value)
        cursor.endEditBlock()

    def translate(self,part,dx,dz):
        try:
            changes=translation_edits(self.case,part,dx,dz)
            if changes:
                self.commit(changes)
        except ValueError as exc:
            self.note.setText(str(exc))

    def edit(self,item):
        if item.column()!=1 or not self.table.isEnabled():
            return
        key=self.keys[item.row()]
        try:
            value=converted(literal(item.text()),1/self.scale(*key)[0])
            group, parameter=key
            number=float(value.replace("D","E"))
            if parameter in ("CHRDR","SSPN","SSPNE") and number<=0:
                raise ValueError("翼根弦長・半幅・露出半幅には正の値を入力してください。")
            if parameter=="CHRDTP" and number<0:
                raise ValueError("翼端弦長には0以上を入力してください。")
            if parameter in ("SSPN","SSPNE"):
                span=number if parameter=="SSPN" else self.case.scalar(group,"SSPN")
                exposed=number if parameter=="SSPNE" else self.case.scalar(group,"SSPNE")
                if span is not None and exposed is not None and exposed>span:
                    raise ValueError("露出半幅は半幅以下にしてください。")
            self.commit({key:[value]})
        except ValueError as exc:
            self.refresh()
            self.note.setText(str(exc))

    def nudge(self,sign):
        row=self.table.currentRow()
        if row<0 or row>=len(self.keys) or not self.table.isEnabled():
            return
        item=self.table.item(row,1)
        try:
            base=float(literal(item.text()).replace("D","E"))
            item.setText(format(base+sign*self.step.value(),".15g"))
        except ValueError as exc:
            self.note.setText(str(exc))

    def component_action(self):
        part=self.part
        if part=="body":
            dialog=BodyStations(self,self.case,self.inspector.length_units.value)
            if dialog.exec()==QDialog.DialogCode.Accepted:
                self.commit(dialog.changes)
            return
        dialog=QDialog(self)
        dialog.setWindowTitle(PARTS[part]+"を追加（直線テーパー）")
        form=QFormLayout(dialog)
        unit=self.case.unit if self.case else "ft"
        inputs={}
        for group,key in surface_fields(part):
            field=QLineEdit()
            color_editor(field,InputKind.COMPONENT)
            field.setObjectName(key)
            existing=self.case.scalar(group,key) if self.case else None
            if existing is not None:
                field.setText(converted(str(existing),self.scale(group,key)[0]))
            elif key not in ("CHRDR","CHRDTP","SSPN","SSPNE"):
                field.setText("0")
            inputs[group,key]=field
            form.addRow(caption(group,key,unit,self.inspector.length_units.value,self.inspector.angle_units.value),field)
        note=QLabel()
        form.addRow(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        def accept():
            try:
                changes={k:[converted(literal(field.text()),1/self.scale(*k)[0])] for k,field in inputs.items()}
                g=GROUPS[part]
                cr,ct,s,e=(float(changes[g,k][0].replace("D","E")) for k in ("CHRDR","CHRDTP","SSPN","SSPNE"))
                if not (cr>0 and ct>=0 and 0<e<=s):
                    raise ValueError("翼弦長と半幅を確認してください（0 < 露出半幅 ≤ 半幅）。")
                changes[g,"TYPE"]=["1"]
                self.commit(changes)
                dialog.accept()
            except ValueError as exc:
                note.setText(str(exc))
        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def edit_airfoil(self):
        surface={"wing":"W","tail":"H","vertical":"V","ventral":"F"}[self.part]
        host=self.inspector
        host.airfoil_surface.setCurrentIndex(host.airfoil_surface.findData(surface))
        code=edit_text(self,"NACA翼型",PARTS[self.part]+"の翼型番号",host.airfoil_number.text(),InputKind.COMPONENT)
        if code is not None:
            host.airfoil_number.setText(code)
            host.apply_airfoil()
            self.note.setText(host.airfoil_note.text())
