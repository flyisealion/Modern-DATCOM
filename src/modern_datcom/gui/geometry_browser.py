"""Component and cross-section editing beside the native 3D viewport."""
from ..ui_language import tr
from dataclasses import replace
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget)

from ..native_fields import CATALOG, converted, units
from ..body_station_edit import station_patches
from ..body_profiles import RECORD, recording
from ..native_preview import CASE_END
from ..native_geometry_edit import (ENGINE_FIELDS, GROUPS, PARTS, STATIONS, deck_edits, literal,
                                    surface_fields, translation_edits, validate_engine_geometry)
from ..native_propulsion_preview import powered_case
from .native_input_colors import InputKind, color_editor, color_item, edit_text
from .body_station_editor import StationEditor


def fixed_item(text):
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def caption(group,key,unit,length=None,angle=None):
    kind, meaning = CATALOG[group][key]
    _,suffix=units(kind,unit,length,angle)
    return tr(meaning) + (f" [{suffix}]" if suffix else "")


class BodyStations(QDialog):
    def __init__(self, parent, case, length=None):
        super().__init__(parent)
        self.setWindowTitle(tr("胴体断面の編集"))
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
        self.unit = case.unit if case else "ft"
        self.length = length
        self.update_headers()
        self.grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for c,k in enumerate(self.keys):
            for r in range(n):
                value = vectors[k][r] if r<len(vectors[k]) else None
                self.set_value(r,c,converted(str(value),self.scales[k][0]) if value is not None else "")
        layout.addWidget(self.grid)
        row = QHBoxLayout()
        layout.addLayout(row)
        before,after,remove = QPushButton(tr("手前に挿入")),QPushButton(tr("後ろに挿入")),QPushButton(tr("選択断面を削除"))
        for button in (before,after,remove):
            row.addWidget(button)
        before.clicked.connect(lambda:self.insert_row(before=True))
        after.clicked.connect(lambda:self.insert_row())
        remove.clicked.connect(self.delete_row)
        extra=QHBoxLayout()
        layout.addLayout(extra)
        for label,keys in ((tr("上下端 ZU/ZL を入力"),("ZU","ZL")),(tr("半幅・面積・周長を入力"),("R","S","P"))):
            button=QPushButton(label)
            button.setEnabled(any(k not in self.keys for k in keys))
            button.clicked.connect(lambda checked=False,ks=keys,b=button:self.add_columns(ks,b))
            extra.addWidget(button)
        self.note = QLabel(tr("水色の欄は部品設定と連動します。前後位置を機首側から順に入力してください。"))
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)

    def update_headers(self):
        names = {"X":tr("前後位置"),"R":tr("半幅（円は半径）"),"S":tr("面積"),"P":tr("周長"),"ZU":tr("上面高さ"),"ZL":tr("下面高さ")}
        self.scales={k:units(CATALOG["BODY"][k][0],self.unit,self.length,None) for k in self.keys}
        self.grid.setHorizontalHeaderLabels([f"{names[k]} {k} [{self.scales[k][1]}]" for k in self.keys])

    def add_columns(self, keys, button):
        for key in keys:
            if key not in self.keys:
                col=len(self.keys)
                self.keys.append(key)
                self.original[key]=[]
                self.grid.insertColumn(col)
                for r in range(self.grid.rowCount()):
                    self.set_value(r,col,"")
        self.update_headers()
        button.setEnabled(False)
        self.note.setText(tr("追加した列に、全断面の値を入力してください。"))

    def delete_row(self):
        if self.grid.rowCount()<=2:
            self.note.setText(tr("胴体には少なくとも2断面が必要です。"))
        elif self.grid.currentRow()>=0:
            self.grid.removeRow(self.grid.currentRow())

    def insert_row(self,before=False):
        if self.grid.rowCount()>=20:
            self.note.setText(tr("断面数の上限は20です。"))
            return
        count=self.grid.rowCount()
        row=self.grid.currentRow() if self.grid.currentRow()>=0 else (0 if before else count-1)
        row+=0 if before else 1
        self.grid.insertRow(row)
        for column in range(self.grid.columnCount()):
            value=""
            if 0<row<count:
                try:
                    neighbours=[float(literal(self.grid.item(i,column).text()).replace("D","E"))
                                for i in (row-1,row+1)]
                    value=format(neighbours[0]/2+neighbours[1]/2,".12g")
                except (AttributeError,ValueError):
                    pass
            self.set_value(row,column,value)
        self.grid.setCurrentCell(row,0)

    def set_value(self,row,column,value):
        item=QTableWidgetItem(value)
        color_item(item,InputKind.COMPONENT)
        self.grid.setItem(row,column,item)

    def validate(self):
        try:
            n=self.grid.rowCount()
            if not 2<=n<=20:
                raise ValueError(tr("2～20の断面を入力してください。"))
            changes = {} if self.original_count==n else {("BODY","NX"):[str(n)]}
            heights={}
            for c,key in enumerate(self.keys):
                values=[literal(self.grid.item(r,c).text() if self.grid.item(r,c) else "") for r in range(n)]
                scale=self.scales[key][0]
                values=[str(self.original[key][r]) if r<len(self.original[key]) and self.original[key][r] is not None
                        and v==converted(str(self.original[key][r]),scale) else converted(v,1/scale)
                        for r,v in enumerate(values)]
                numbers=[float(v.replace("D","E")) for v in values]
                if key=="X" and any(a>=b for a,b in zip(numbers,numbers[1:])):
                    raise ValueError(tr("前後位置は昇順にしてください。"))
                if key in ("R","S","P") and min(numbers)<0:
                    raise ValueError(tr("半径・面積・周長には0以上を入力してください。"))
                if key in ("ZU","ZL"):
                    heights[key]=numbers
                if numbers != self.original[key][:n] or self.original_count!=n:
                    changes["BODY",key]=values
            if "ZU" in heights and "ZL" in heights and any(
                    u<l for u,l in zip(heights["ZU"],heights["ZL"])):
                raise ValueError(tr("各断面で上面 ZU は下面 ZL 以上にしてください。"))
            self.changes=changes
            self.accept()
        except ValueError as exc:
            self.note.setText(tr(str(exc)))


class GeometryBrowser(QWidget):
    def __init__(self, inspector):
        super().__init__()
        self.inspector=inspector
        self.case=None
        self.effective_case=None
        self.power_group=None
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(QLabel(tr("編集する部品")))
        self.parts=QListWidget()
        for part,name in PARTS.items():
            name = tr(name)
            item=QListWidgetItem(name,self.parts)
            item.setData(Qt.ItemDataRole.UserRole,part)
        self.parts.setFixedHeight(self.parts.sizeHintForRow(0)*len(PARTS)+2*self.parts.frameWidth()+4)
        self.parts.setCurrentRow(1)
        layout.addWidget(self.parts)
        self.action=QPushButton()
        layout.addWidget(self.action)
        self.airfoil=QPushButton()
        self.airfoil.clicked.connect(self.secondary_action)
        layout.addWidget(self.airfoil)
        self.table=QTableWidget(0,2)
        color_editor(self.table,InputKind.COMPONENT)
        self.table.setHorizontalHeaderLabels([tr("形状パラメータ"),tr("部品設定値")])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1,78)
        layout.addWidget(self.table,1)
        self.stations=StationEditor(self)
        layout.addWidget(self.stations,1)
        steps=QHBoxLayout()
        self.nudge_bar=QWidget()
        self.nudge_bar.setLayout(steps)
        steps.setContentsMargins(0,0,0,0)
        layout.addWidget(self.nudge_bar)
        steps.addWidget(QLabel(tr("変更幅")))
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
        undo=QPushButton(tr("元に戻す"))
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
        self.effective_case, self.power_group = powered_case(self.inspector.cases, self.inspector.picker.currentIndex())
        groups={f.group for f in case.fields} if case else set()
        for row,(part,name) in enumerate(PARTS.items()):
            name = tr(name)
            if part in ENGINE_FIELDS:
                group = GROUPS[part]
                suffix = (tr("　（使用中）") if group in groups else tr("　（継承・使用中）")) if group == self.power_group else tr("　（未選択）")
                self.parts.item(row).setText(name+suffix)
            else:
                self.parts.item(row).setText(name if GROUPS[part] in groups else name+tr("　（明示入力なし）"))
        self.refresh()

    def refresh(self,*_):
        part=self.part
        self.stations.bind(self.case,getattr(self.inspector,"preview_model",None),part=="body")
        self.table.setVisible(part!="body")
        self.nudge_bar.setVisible(part!="body")
        self.inspector.model_canvas.select_part(part)
        group=GROUPS[part]
        self.present=bool(self.case and any(f.group==group for f in self.case.fields))
        engine = part in ENGINE_FIELDS
        if engine:
            self.present = group == self.power_group
        bad_unit = engine and self.case is not None and self.case.unit not in ("m","cm","ft","in")
        locked = bad_unit or bool(self.case and self.case.inherited and not engine)
        self.action.setVisible(engine or part=="body" or not self.present)
        self.action.setEnabled(not locked)
        self.action.setText(tr("胴体断面を編集…") if part=="body" else tr(PARTS[part])+tr("を追加…"))
        if engine:
            action = tr("寸法・配置をまとめて編集…") if self.present else (tr(PARTS[part])+tr("に切替…") if self.power_group else tr(PARTS[part])+tr("を追加…"))
            self.action.setText(action)
        self.airfoil.setVisible(part!="body" and self.present)
        self.airfoil.setEnabled(not locked)
        if engine:
            self.airfoil.setText(tr("推力などの詳細入力…"))
        elif part!="body":
            surface=group[0] if part!="ventral" else "F"
            cards=self.case.airfoil_cards(surface) if self.case else []
            self.airfoil.setText(tr("翼型　")+(cards[-1].value[9:].strip() if cards else tr("NACAを指定…")))
            self.airfoil.setEnabled(not locked and len(cards)<=1)
        if engine:
            self.keys = [(group,k) for k in ENGINE_FIELDS[part]] if self.present else []
        else:
            self.keys=surface_fields(part) if part!="body" and self.present else []
        read_case = self.effective_case if engine else self.case
        self.table.setEnabled(not locked)
        unit=self.case.unit if self.case else "ft"
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.keys))
            for i,(g,k) in enumerate(self.keys):
                field=next((f for f in reversed(read_case.fields) if f.group==g and f.name in (k,k+"(1)")),None)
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
        self.note.setText(tr("SAVE継承ケースの形状は継承元で編集してください。") if locked else
                          tr("間に追加すると、入力済みの各列を隣接断面から線形補間します。") if self.stations.data else
                          tr("値をダブルクリックしてEnterで反映。変更幅と＋／−で微調整できます。") if self.keys else
                          tr("寸法を入力して「OK」で機体に反映します。"))
        if bad_unit:
            self.note.setText(tr("推進系の編集には DIM M、CM、FT、IN のいずれかを指定してください。"))
        elif engine and self.present:
            self.note.setText(tr("前後・上下・左右を表または3Dの移動モードで調整できます。双発の左右移動は対称です。")
                              + (tr(" SAVE継承値の変更は選択ケースに書き込みます。") if self.case.inherited else ""))

    def scale(self,g,k):
        return units(CATALOG[g][k][0],self.case.unit if self.case else "ft",
                     self.inspector.length_units.value,self.inspector.angle_units.value)

    def commit(self,changes,authored=None,*,activate_engine=False):
        editor=self.inspector.editor
        text=editor.toPlainText()
        if authored or (changes and all(group=="BODY" for group,_ in changes)):
            annotations=[]
            try:
                if self.stations.data and (authored or self.case.body_profiles):
                    changes,profiles=self.stations.data.with_profiles(self.case,changes,authored)
                    start=max((m.end() for m in CASE_END.finditer(text,0,self.case.insert_at)),default=0)
                    old=RECORD.search(text,start,self.case.insert_at)
                    new=recording(profiles)
                    if old:
                        annotations.append((old.start(),old.end(),new))
                    elif new:
                        pos=self.case.insert_at
                        annotations.append((pos,pos,("\n" if pos and text[pos-1]!="\n" else "")+new))
                patches=sorted(station_patches(text,self.case,changes)+annotations,reverse=True)
            except ValueError as exc:
                self.note.setText(tr(str(exc)))
                return False
        else:
            # A type switch must follow the previous power namelist. SAVE edits always
            # belong to the selected case; never patch offsets in an inherited view.
            target = replace(self.case, fields=[]) if activate_engine and self.case else self.case
            patches=deck_edits(text,target,changes)
        cursor=editor.textCursor()
        cursor.beginEditBlock()
        for start,end,value in patches:
            cursor.setPosition(len(text[:start].encode("utf-16-le"))//2)
            cursor.setPosition(len(text[:end].encode("utf-16-le"))//2,QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(value)
        cursor.endEditBlock()
        return True

    def translate(self,part,dx,dz,dy=0.):
        try:
            if part in ENGINE_FIELDS and GROUPS[part] != self.power_group:
                raise ValueError(tr("選択ケースで使用中の推進系を選んでください。"))
            source = self.effective_case if part in ENGINE_FIELDS else self.case
            changes=translation_edits(source,part,dx,dz,dy)
            if changes:
                self.commit(changes)
        except ValueError as exc:
            self.note.setText(tr(str(exc)))

    def edit(self,item):
        if item.column()!=1 or not self.table.isEnabled():
            return
        key=self.keys[item.row()]
        try:
            value=converted(literal(item.text()),1/self.scale(*key)[0])
            group, parameter=key
            number=float(value.replace("D","E"))
            if self.part in ENGINE_FIELDS:
                values = {k:self.effective_case.scalar(group,k) for k in ENGINE_FIELDS[self.part]}
                values[parameter] = number
                validate_engine_geometry(self.part, values)
            if parameter in ("CHRDR","SSPN","SSPNE") and number<=0:
                raise ValueError(tr("翼根弦長・半幅・露出半幅には正の値を入力してください。"))
            if parameter=="CHRDTP" and number<0:
                raise ValueError(tr("翼端弦長には0以上を入力してください。"))
            if parameter in ("SSPN","SSPNE"):
                span=number if parameter=="SSPN" else self.case.scalar(group,"SSPN")
                exposed=number if parameter=="SSPNE" else self.case.scalar(group,"SSPNE")
                if span is not None and exposed is not None and exposed>span:
                    raise ValueError(tr("露出半幅は半幅以下にしてください。"))
            self.commit({key:[value]})
        except ValueError as exc:
            self.refresh()
            self.note.setText(tr(str(exc)))

    def nudge(self,sign):
        row=self.table.currentRow()
        if row<0 or row>=len(self.keys) or not self.table.isEnabled():
            return
        item=self.table.item(row,1)
        try:
            base=float(literal(item.text()).replace("D","E"))
            item.setText(format(base+sign*self.step.value(),".15g"))
        except ValueError as exc:
            self.note.setText(tr(str(exc)))

    def component_action(self):
        part=self.part
        if part=="body":
            dialog=BodyStations(self,self.case,self.inspector.length_units.value)
            if dialog.exec()==QDialog.DialogCode.Accepted:
                self.commit(dialog.changes)
            return
        dialog=QDialog(self)
        engine = part in ENGINE_FIELDS
        dialog.setWindowTitle(tr(PARTS[part])+tr("の寸法・配置") if engine else tr(PARTS[part])+tr("を追加（直線テーパー）"))
        form=QFormLayout(dialog)
        unit=self.case.unit if self.case else "ft"
        inputs={}
        engine_group = GROUPS[part]
        if engine:
            message = tr("位置は機体の共通原点から測ります。Xは後方、Zは上方が正です。双発は横位置の絶対値を左右に配置します。")
            if self.power_group and not self.present:
                message += tr("　確定すると、このケースの推進方式が")+tr(PARTS[part])+tr("に切り替わります。")
            message += tr("　空欄の任意項目は従来の指定を保持します。")
            hint = QLabel(message); hint.setWordWrap(True); form.addRow(hint)
        keys = [(engine_group,k) for k in ENGINE_FIELDS[part]] if engine else surface_fields(part)
        initial = {}
        read_case = self.effective_case if engine else self.case
        for group,key in keys:
            field=QLineEdit()
            color_editor(field,InputKind.COMPONENT)
            field.setObjectName(key)
            existing=read_case.scalar(group,key) if read_case else None
            if existing is not None:
                field.setText(converted(str(existing),self.scale(group,key)[0]))
            elif engine:
                if key in ("NENGSP","NENGSJ"):
                    field.setText("1")
                elif key in ("YP","PHVLOC","JELLOC","JEVLOC"):
                    field.setText("0")
            elif key not in ("CHRDR","CHRDTP","SSPN","SSPNE"):
                field.setText("0")
            initial[group,key] = field.text() if existing is not None else ""
            inputs[group,key]=field
            form.addRow(caption(group,key,unit,self.inspector.length_units.value,self.inspector.angle_units.value),field)
        note=QLabel()
        form.addRow(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        def accept():
            try:
                if engine:
                    values = {}
                    changes = {}
                    for (g,k), field in inputs.items():
                        entered = field.text().strip()
                        key = (g,k)
                        original = read_case.scalar(g,k) if read_case else None
                        if not entered or entered == initial[key]:
                            values[k] = original
                            if not self.present and original is not None:
                                changes[key] = [literal(str(original))]
                        else:
                            native = converted(literal(entered), 1/self.scale(g,k)[0])
                            values[k] = float(native.replace("D","E"))
                            changes[key] = [native]
                    validate_engine_geometry(part, values, adding=True)
                    if changes:
                        self.commit(changes, activate_engine=not self.present)
                    dialog.accept()
                    return
                changes={k:[converted(literal(field.text()),1/self.scale(*k)[0])] for k,field in inputs.items()}
                g=GROUPS[part]
                cr,ct,s,e=(float(changes[g,k][0].replace("D","E")) for k in ("CHRDR","CHRDTP","SSPN","SSPNE"))
                if not (cr>0 and ct>=0 and 0<e<=s):
                    raise ValueError(tr("翼弦長と半幅を確認してください（0 < 露出半幅 ≤ 半幅）。"))
                changes[g,"TYPE"]=["1"]
                self.commit(changes)
                dialog.accept()
            except ValueError as exc:
                note.setText(tr(str(exc)))
        buttons.accepted.connect(accept)
        buttons.rejected.connect(dialog.reject)
        dialog.exec()

    def secondary_action(self):
        if self.part in ENGINE_FIELDS:
            self.inspector.show_cards()
            dialog = self.inspector.cards_dialog
            dialog.tabs.setCurrentIndex(0)
            dialog.search.clear()
            dialog.group.setCurrentIndex(dialog.group.findData(GROUPS[self.part]))
        else:
            self.edit_airfoil()

    def edit_airfoil(self):
        surface={"wing":"W","tail":"H","vertical":"V","ventral":"F"}[self.part]
        host=self.inspector
        host.airfoil_surface.setCurrentIndex(host.airfoil_surface.findData(surface))
        code=edit_text(self,tr("NACA翼型"),tr(PARTS[self.part])+tr("の翼型番号"),host.airfoil_number.text(),InputKind.COMPONENT)
        if code is not None:
            host.airfoil_number.setText(code)
            host.apply_airfoil()
            self.note.setText(host.airfoil_note.text())
