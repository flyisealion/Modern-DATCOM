"""Direct manipulation of station contour vertices in a rear-facing section view."""
from ..ui_language import tr
from math import isfinite

from PySide6.QtCore import QPointF, Qt, QSignalBlocker, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QHBoxLayout,QHeaderView,QLabel,
    QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)

from ..body_profiles import ellipse, measures, rounded_floor


class ProfileCanvas(QWidget):
    moved=Signal(int,float,float)
    picked=Signal(int)
    insert_edge=Signal(int,float,float)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(290,230)
        self.points=[]
        self.selected=0
        self.drag_frame=None

    def frame(self):
        if self.drag_frame:
            return self.drag_frame
        w=max((abs(y) for y,z in self.points),default=0.)
        hi=max((z for y,z in self.points),default=0.)
        lo=min((z for y,z in self.points),default=0.)
        size=max(2*w,hi-lo,.000001)
        scale=min((self.width()-68)/max(2*w,size*.05),(self.height()-75)/max(hi-lo,size*.05))
        return QPointF(self.width()/2,self.height()/2+scale*(hi+lo)/2+8),scale

    def pixels(self):
        origin,scale=self.frame()
        return [origin+QPointF(y*scale,-z*scale) for y,z in self.points]

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(),QColor("#f3f7f9"))
        painter.setPen(QColor("#203c50"))
        painter.drawText(10,20,tr("断面（後方から）　　+Z ↑　 +Y →"))
        mid=self.width()/2
        painter.setPen(QPen(QColor("#8a9ea7"),1,Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(mid,27),QPointF(mid,self.height()-8))
        right=self.pixels()
        poly=right+[QPointF(2*mid-p.x(),p.y()) for p in reversed(right[1:-1])]
        painter.setPen(QPen(QColor("#1d6382"),2))
        painter.setBrush(QColor("#d3e6ed"))
        painter.drawPolygon(QPolygonF(poly))
        for i,p in enumerate(right):
            painter.setBrush(QColor("#b3470a" if i==self.selected else "#ffffff"))
            painter.drawEllipse(p,5 if i==self.selected else 3.5,5 if i==self.selected else 3.5)
        painter.end()

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton and self.points:
            d,i=min(((p-event.position()).manhattanLength(),i) for i,p in enumerate(self.pixels()))
            if d<=12:
                self.drag_frame=self.frame()
                self.picked.emit(i)

    def coords(self,pos):
        origin,scale=self.frame()
        return max(0.,(pos.x()-origin.x())/scale),(origin.y()-pos.y())/scale

    def mouseMoveEvent(self,event):
        if self.drag_frame:
            y,z=self.coords(event.position())
            self.moved.emit(self.selected,0. if self.selected in (0,len(self.points)-1) else y,z)

    def mouseReleaseEvent(self,event):
        self.drag_frame=None
        self.update()

    def mouseDoubleClickEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton or event.position().x()<self.width()/2:
            return
        pos=event.position()
        pixels=self.pixels()
        candidates=[]
        for i,(a,b) in enumerate(zip(pixels,pixels[1:])):
            vec=b-a
            norm=QPointF.dotProduct(vec,vec)
            if norm:
                t=min(1.,max(0.,QPointF.dotProduct(pos-a,vec)/norm))
                delta=pos-(a+t*vec)
                candidates.append((QPointF.dotProduct(delta,delta),i,t))
        if candidates:
            distance,i,t=min(candidates)
            if distance<=144 and 0<t<1:
                a,b=self.points[i:i+2]
                self.insert_edge.emit(i,*[(1-t)*v+t*w for v,w in zip(a,b)])


class ProfileDialog(QDialog):
    def __init__(self,parent,points,unit,station):
        super().__init__(parent)
        self.setWindowTitle(tr('胴体断面 {0} の輪郭点').format(station))
        self.resize(795,505)
        self.points=list(map(tuple,points))
        self.unit=unit
        layout=QVBoxLayout(self)
        note=QLabel(tr("右半分の点を上から下へ配置します。左半分は自動で鏡映します。同じ高さの点を並べると水平な床や天井になります。"))
        note.setWordWrap(True)
        layout.addWidget(note)
        row=QHBoxLayout()
        layout.addLayout(row,1)
        self.canvas=ProfileCanvas()
        row.addWidget(self.canvas,3)
        self.table=QTableWidget(0,2)
        self.table.setHorizontalHeaderLabels([tr('横 Y [{0}]').format(unit),tr('高さ Z [{0}]').format(unit)])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        row.addWidget(self.table,2)
        buttons=QHBoxLayout()
        layout.addLayout(buttons)
        for label,slot in ((tr("辺に点を追加"),self.insert_midpoint),(tr("点を削除"),self.remove),
                           (tr("平床・角丸から編集"),lambda:self.template(True)),
                           (tr("楕円から編集"),lambda:self.template(False))):
            button=QPushButton(label)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        self.status=QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        tip=QLabel(tr("点をドラッグするか表に座標を入力します。辺をダブルクリックして点を追加できます。"
                   "確定すると各断面の半幅・面積・周長・上下端が DATCOM の入力になります。"))
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        layout.addWidget(self.buttons)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.canvas.picked.connect(self.select)
        self.canvas.moved.connect(self.move_point)
        self.canvas.insert_edge.connect(self.insert_edge)
        self.table.currentCellChanged.connect(lambda row,*_:self.select(row))
        self.table.itemChanged.connect(self.change_cell)
        self.refresh()

    def select(self,index):
        if 0<=index<len(self.points):
            self.canvas.selected=index
            with QSignalBlocker(self.table):
                self.table.setCurrentCell(index,1)
            self.canvas.update()

    def refresh(self):
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.points))
            for i,point in enumerate(self.points):
                for j,v in enumerate(point):
                    item=QTableWidgetItem(format(v,".12g"))
                    if j==0 and i in (0,len(self.points)-1):
                        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    self.table.setItem(i,j,item)
        self.canvas.points=self.points
        self.select(min(self.canvas.selected,len(self.points)-1))
        try:
            m=measures(self.points)
            self.status.setText(tr('半幅 {0:.6g} {1}\u3000 面積 {2:.6g} {3}²\u3000 周長 {4:.6g} {5}').format(m['R'], self.unit, m['S'], self.unit, m['P'], self.unit))
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(True)
        except ValueError as exc:
            self.status.setText(tr(str(exc)))
            self.buttons.button(QDialogButtonBox.Ok).setEnabled(False)

    def move_point(self,i,y,z):
        self.points[i]=(y,z)
        self.refresh()

    def change_cell(self,item):
        try:
            v=float(item.text())
            if not isfinite(v):
                raise ValueError
        except ValueError:
            self.refresh()
            self.status.setText(tr("有限の数値を入力してください。"))
            return
        i=item.row()
        y,z=self.points[i]
        self.move_point(i,v if item.column()==0 else y,v if item.column()==1 else z)

    def insert_edge(self,i,y,z):
        if len(self.points)>=64:
            self.status.setText(tr("輪郭点は片側64点までです。"))
            return
        self.points.insert(i+1,(y,z))
        self.canvas.selected=i+1
        self.refresh()

    def insert_midpoint(self):
        i=min(self.canvas.selected,len(self.points)-2)
        self.insert_edge(i,*[(a+b)/2 for a,b in zip(*self.points[i:i+2])])

    def remove(self):
        i=self.canvas.selected
        if 0<i<len(self.points)-1 and len(self.points)>3:
            del self.points[i]
            self.refresh()
        else:
            self.status.setText(tr("途中の輪郭点を選択してください。上端・下端と最低3点を保持します。"))

    def template(self,flat):
        hi=max(z for y,z in self.points)
        lo=min(z for y,z in self.points)
        w=max(y for y,z in self.points)
        self.points=(rounded_floor if flat else ellipse)(w,hi,lo)
        self.refresh()
