"""Model-side station inspector and editing handles shared by the CAD views."""
from ..ui_language import tr
from math import cos, sin, tau, pi

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QSignalBlocker
from PySide6.QtGui import QColor, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..body_station_edit import BodyStationData
from ..body_profiles import active_profiles
from ..native_fields import CATALOG
from ..native_geometry_edit import literal
from .native_input_colors import InputKind, color_item
from .shape_3d import VIEW_BASIS
from .body_profile_editor import ProfileDialog


class StationEditor(QWidget):
    def __init__(self, browser):
        super().__init__(browser)
        self.browser = browser
        self.scene = browser.inspector.model_canvas
        self.three = browser.inspector.canvas
        self.data = None
        self.row = 0
        self.drag = None
        self.edit_mode = QCheckBox(tr("図上で断面を編集"))
        self.edit_mode.setToolTip(tr("3Dでは上部の操作を「視点を回転」にすると、断面のハンドルを使えます。"))
        self.edit_mode.setChecked(True)
        self.selector = QComboBox()
        self.selector.setAccessibleName(tr("編集する胴体断面"))
        self.add = QPushButton(tr("間に追加"))
        self.add.setToolTip(tr("次の断面との中間に挿入します。最後の断面では手前に挿入します。"))
        self.delete = QPushButton(tr("断面を削除"))
        self.delete.setToolTip(tr("選択断面を削除します。「元に戻す」で復元できます。"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.edit_mode)
        layout.addWidget(self.selector)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add)
        buttons.addWidget(self.delete)
        layout.addLayout(buttons)
        self.profile = QPushButton(tr("輪郭点を編集…"))
        self.profile.setToolTip(tr("断面を後方から見ながら点を動かし、平らな床や角の丸みを指定します。"))
        self.profile.clicked.connect(self.open_profile)
        layout.addWidget(self.profile)
        self.table = QTableWidget(0,2)
        self.table.setHorizontalHeaderLabels([tr("選択断面の寸法"),tr("値")])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        layout.addWidget(self.table,1)
        self.help = QLabel(tr("断面線をクリックして選択。●をドラッグして位置・半幅・上下端を変更。"
                           "上面・左側面の断面間をダブルクリックすると、その位置に断面を追加します。"))
        self.help.setWordWrap(True)
        layout.addWidget(self.help)
        self.edit_mode.toggled.connect(self.clear_drag)
        self.selector.currentIndexChanged.connect(self.select)
        self.table.itemChanged.connect(self.edit_cell)
        self.add.clicked.connect(self.insert_midpoint)
        self.delete.clicked.connect(self.delete_selected)
        for canvas in (self.scene, self.three):
            canvas.station_editor = self
            canvas.installEventFilter(self)

    def repaint_views(self):
        self.scene.update()
        self.three.update()

    def clear_drag(self):
        self.drag = None
        self.repaint_views()

    def bind(self, case, model, body_selected):
        self.clear_drag()
        self.data = BodyStationData.from_model(case,model) if body_selected else None
        self.setVisible(bool(self.data))
        if not self.data:
            self.row = 0
            return
        self.row = min(self.row,len(self.data.rings)-1)
        factor, unit = self.browser.scale("BODY","X")
        with QSignalBlocker(self.selector):
            self.selector.clear()
            for i,x in enumerate(self.data.columns["X"]):
                self.selector.addItem(tr('断面 {0}\u3000 X = {1:.7g} {2}').format(i + 1, x * factor, unit))
            self.selector.setCurrentIndex(self.row)
        self.add.setEnabled(len(self.data.rings)<20)
        self.delete.setEnabled(len(self.data.rings)>2)
        self.refresh_table()

    def select(self, row):
        if not self.data or not 0 <= row < len(self.data.rings):
            return
        self.clear_drag()
        self.row = row
        with QSignalBlocker(self.selector):
            self.selector.setCurrentIndex(row)
        self.refresh_table()
        self.repaint_views()

    def refresh_table(self):
        x=self.data.columns["X"][self.row]
        custom=x in active_profiles(self.browser.case)
        ring=self.data.rings[self.row]
        self.profile.setEnabled(max(p[1] for p in ring)>0 and max(p[2] for p in ring)>min(p[2] for p in ring))
        with QSignalBlocker(self.table):
            keys = [key for key in ("X","R","ZU","ZL","S","P")
                    if key in self.data.columns or key in ("ZU","ZL")]
            self.table.setRowCount(len(keys))
            names = dict(X=tr("前後位置"), R=tr("半幅"), ZU=tr("上端"), ZL=tr("下端"), S=tr("面積"), P=tr("周長"))
            for i,key in enumerate(keys):
                scale,unit = self.browser.scale("BODY",key)
                label = QTableWidgetItem(f"{names[key]} {key} [{unit}]")
                label.setFlags(label.flags() & ~Qt.ItemFlag.ItemIsEditable)
                value = QTableWidgetItem(format(self.data.values(key)[self.row]*scale,".12g"))
                color_item(value,InputKind.COMPONENT)
                value.setData(Qt.ItemDataRole.UserRole,key)
                if custom and key in ("S","P"):
                    value.setFlags(value.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    value.setToolTip(tr("輪郭点から算出した値です。「輪郭点を編集…」で変更します。"))
                else:
                    value.setToolTip(CATALOG["BODY"][key][1] if key in self.data.columns else
                                     tr("現在は表示用の上下端です。編集すると全断面の ZU/ZL を入力に追加します。"))
                self.table.setItem(i,0,label)
                self.table.setItem(i,1,value)
        self.table.resizeRowsToContents()

    def open_profile(self):
        x=self.data.columns["X"][self.row]
        points=active_profiles(self.browser.case).get(x) or self.data.half_section(self.row)
        factor,unit=self.browser.scale("BODY","X")
        initial=[(y*factor,z*factor) for y,z in points]
        dialog=ProfileDialog(self,initial,unit,self.row+1)
        if dialog.exec()==dialog.DialogCode.Accepted and dialog.points!=initial:
            self.browser.commit({},authored={self.row:[(y/factor,z/factor) for y,z in dialog.points]})

    def apply_value(self,key,value):
        changes = self.data.edit(self.row,key,value)
        if changes:
            self.browser.commit(changes)

    def edit_cell(self,item):
        if item.column()!=1 or not self.data:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        try:
            value = float(literal(item.text()).replace("D","E"))
            scale,_ = self.browser.scale("BODY",key)
            self.apply_value(key,value/scale)
        except ValueError as exc:
            self.browser.note.setText(tr(str(exc)))
        if self.data:
            self.refresh_table()

    def insert_at(self,x):
        try:
            row, changes = self.data.insert(x)
            self.browser.commit(changes)
            self.select(row)
        except ValueError as exc:
            self.browser.note.setText(tr(str(exc)))

    def insert_midpoint(self):
        xs = self.data.columns["X"]
        i = min(self.row,len(xs)-2)
        self.insert_at(xs[i]/2+xs[i+1]/2)

    def delete_selected(self):
        self.browser.commit(self.data.remove(self.row))

    def active(self,canvas):
        return self.data and self.edit_mode.isChecked() and (
            canvas is self.three or self.scene.move_mode=="rotate")

    def frames(self,canvas):
        if canvas is self.three:
            return [(k,rect,datum,scale,*VIEW_BASIS[k][:2])
                    for k,(rect,datum,scale) in canvas.plot_frames().items()]
        right,up,_ = zip(*canvas.camera_axes())
        scale = canvas.view_scale()
        center = self.project(canvas.center,right,up)
        datum = QPointF(canvas.width()/2,canvas.height()/2)-center*scale
        return [("3d",QRectF(canvas.rect()),datum,scale,right,up)]

    @staticmethod
    def project(point,right,up):
        return QPointF(sum(a*b for a,b in zip(point,right)), -sum(a*b for a,b in zip(point,up)))

    def projected(self,frame):
        _,_,datum,scale,right,up = frame
        def screen(p):
            return datum+self.project(p,right,up)*scale
        for i,ring in enumerate(self.data.rings):
            handles = []
            if i == self.row:
                x=ring[0][0]
                w=max(p[1] for p in ring)
                hi = max(p[2] for p in ring)
                lo = min(p[2] for p in ring)
                mid=(hi+lo)/2
                if self.drag and self.drag["moved"]:
                    key,v = self.drag["key"],self.drag["value"]*self.data.metre
                    if key=="X": x=v
                    if key=="R":
                        w=max(0.,v)
                        if "ZU" not in self.data.columns:
                            hi=w*(self.browser.case.scalar("BODY","ELLIP") or 1)
                            lo=-hi
                    if key=="ZU": hi=max(lo,v)
                    if key=="ZL": lo=min(hi,v)
                    if key in ("ZU","ZL") and "R" not in self.data.columns and hi>lo:
                        area = self.data.columns["S"][i]*self.data.metre**2
                        w = area/(pi*((hi-lo)/2))
                    mid=hi/2+lo/2
                    w0=max(p[1] for p in ring)
                    lo0,hi0=min(p[2] for p in ring),max(p[2] for p in ring)
                    if w0>0 and hi0>lo0:
                        ring=[(x,y*w/w0,lo+(z-lo0)*(hi-lo)/(hi0-lo0)) for _,y,z in ring]
                    else:
                        ring=[(x,w*cos(tau*j/64),mid+(hi-lo)/2*sin(tau*j/64)) for j in range(64)]
                for key,point,axis in (
                        ("X",(x,0.,mid),(1,0,0)), ("ZU",(x,0.,hi),(0,0,1)),
                        ("ZL",(x,0.,lo),(0,0,1)), ("R",(x,w,mid),(0,1,0)),
                        ("R",(x,-w,mid),(0,-1,0))):
                    direction=self.project(axis,right,up)
                    if QPointF.dotProduct(direction,direction)>.015 and (key!="R" or "R" in self.data.columns):
                        handles.append((key,screen(point),direction*scale*self.data.metre))
            yield i,QPolygonF([screen(p) for p in ring]),handles

    def paint(self,painter,canvas):
        if not self.active(canvas):
            return
        for frame in self.frames(canvas):
            painter.save()
            painter.setClipRect(frame[1])
            # Keep handles accessible even behind a wing or a foreground drawing.
            projected = sorted(self.projected(frame), key=lambda row: row[0]==self.row)
            for i,polygon,handles in projected:
                selected = i==self.row
                painter.setPen(QPen(QColor("#b54e10" if selected else "#4a7685"),2.2 if selected else 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolygon(polygon)
                if selected:
                    colors={"X":"#a84016","R":"#117695","ZU":"#166843","ZL":"#166843"}
                    for key,pos,_ in handles:
                        painter.setBrush(QColor(colors[key]))
                        painter.setPen(QPen(Qt.GlobalColor.white,1))
                        painter.drawEllipse(pos,4.5,4.5)
                        painter.setPen(QColor(colors[key]))
                        painter.drawText(pos+QPointF(6,-5),key)
            painter.restore()

    @staticmethod
    def edge_distance(pos,poly):
        best=float("inf")
        prev=poly[-1]
        for point in poly:
            delta=point-prev
            norm=QPointF.dotProduct(delta,delta)
            t=min(1.,max(0.,QPointF.dotProduct(pos-prev,delta)/norm)) if norm else 0.
            offset=pos-(prev+t*delta)
            best=min(best,QPointF.dotProduct(offset,offset))
            prev=point
        return best

    def eventFilter(self,canvas,event):
        kind = event.type()
        if self.drag and self.drag["canvas"] is canvas:
            if kind == QEvent.Type.Hide or (kind==QEvent.Type.KeyPress and event.key()==Qt.Key.Key_Escape):
                self.clear_drag()
                return kind==QEvent.Type.KeyPress
            if kind in (QEvent.Type.MouseMove,QEvent.Type.MouseButtonRelease):
                drag=self.drag
                offset=event.position()-drag["start"]
                axis=drag["axis"]
                drag["moved"] |= offset.manhattanLength()>=3
                drag["value"]=drag["initial"]+QPointF.dotProduct(offset,axis)/QPointF.dotProduct(axis,axis)
                if kind==QEvent.Type.MouseButtonRelease:
                    self.clear_drag()
                    if drag["moved"]:
                        try:
                            self.apply_value(drag["key"],drag["value"])
                        except ValueError as exc:
                            self.browser.note.setText(tr(str(exc)))
                self.repaint_views()
                return True
            if kind==QEvent.Type.Wheel:
                return True
        if (kind not in (QEvent.Type.MouseButtonPress,QEvent.Type.MouseButtonDblClick)
                or not self.active(canvas) or event.button()!=Qt.MouseButton.LeftButton
                or event.modifiers()!=Qt.KeyboardModifier.NoModifier):
            return False
        pos=event.position()
        for frame in self.frames(canvas):
            view,rect,datum,scale,_,_ = frame
            if not rect.contains(pos):
                continue
            if kind==QEvent.Type.MouseButtonDblClick:
                if view in ("top","left"):
                    x=(pos.y()-datum.y() if view=="top" else pos.x()-datum.x())/scale
                    self.insert_at(x/self.data.metre)
                    return True
                return False
            shapes=list(self.projected(frame))
            for key,point,axis in shapes[self.row][2]:
                if (pos-point).manhattanLength()<=9:
                    canvas.setFocus()
                    initial=self.data.values(key)[self.row]
                    self.drag=dict(canvas=canvas,key=key,start=pos,axis=axis,
                                   initial=initial,value=initial,moved=False)
                    return True
            distance,i=min((self.edge_distance(pos,poly),i) for i,poly,_ in shapes)
            if distance<=36:
                self.select(i)
                return True
        return False
