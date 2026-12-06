"""Read-only live geometry drawings; all geometry comes from the preview model."""
from ..ui_language import tr
import math
from PySide6.QtCore import Qt,QRectF,QPointF,QSize,QObject,Signal
from PySide6.QtGui import QPainter,QPen,QColor,QPolygonF,QImage
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QCheckBox,QLabel,
    QTableWidget,QTableWidgetItem,QHeaderView,QFileDialog,QDialog)
from modern_datcom.geometry_preview import build_aircraft_preview,projected_paths,project_point

COLORS={'body':'#748796','wing':'#1979ac','tail':'#23866c','cg':'#bf433d'}
STATE={'DRAWN':tr('描画済み'),'INCOMPLETE':tr('未入力'),'INVALID':tr('入力不正'),'UNSUPPORTED':tr('範囲外'),'NOT_ENABLED':tr('未使用')}


class PreviewController(QObject):
    changed=Signal(object)
    def __init__(self,draft):
        super().__init__();self.draft=draft;self.model=None
        draft.listeners.append(self.refresh);self.refresh()
    def refresh(self,*_):
        d=self.draft
        self.model=build_aircraft_preview(d.raw,errors=d.errors,body_mode=d.body_mode,draft_id=d.draft_id,revision=d.revision)
        self.changed.emit(self.model)


class ThreeViewCanvas(QWidget):
    def __init__(self):
        super().__init__();self.model=None;self.zoom=1.;self.pan=QPointF();self.drag=None
        self.stations=True;self.labels=True;self.setMinimumSize(460,430)
        self.setToolTip(tr('ホイール: 拡大縮小 / 左ドラッグ: 表示移動 / 全体表示で戻す。3図は同じm尺度です。'))
    def set_model(self,model):self.model=model;self.update()
    def fit(self):self.zoom=1.;self.pan=QPointF();self.update()
    def zoom_by(self,factor):self.zoom=max(.2,min(8.,self.zoom*factor));self.update()
    def wheelEvent(self,event):self.zoom_by(1.15 if event.angleDelta().y()>0 else 1/1.15);event.accept()
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:self.drag=event.position()
    def mouseMoveEvent(self,event):
        if self.drag is not None:
            self.pan+=event.position()-self.drag;self.drag=event.position();self.update()
    def mouseReleaseEvent(self,event):self.drag=None
    def paintEvent(self,event):
        painter=QPainter(self);self.render_diagram(painter,QRectF(self.rect()));painter.end()

    def render_diagram(self,painter,rect):
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.fillRect(rect,QColor('#f5f8fb'))
        w,h=rect.width(),rect.height();painter.setPen(QColor('#193c55'))
        painter.drawText(QRectF(14,8,w-28,24),Qt.AlignmentFlag.AlignLeft,tr('入力連動 簡易3面図 — 長さ m / 空力計算結果ではありません'))
        if self.model is None:painter.restore();return
        m=self.model
        painter.drawText(QRectF(14,30,w-28,22),Qt.AlignmentFlag.AlignLeft,tr('{0} / 入力 revision {1} / 共通原点: {2}').format(m.state, m.revision, m.datum[:55]))
        split=w*.60;mid=h*.60
        panels={'top':QRectF(12,62,split-18,mid-68),'side':QRectF(12,mid+6,split-18,h-mid-46),
                'front':QRectF(split+6,mid+6,w-split-18,h-mid-46)}
        titles={'top':tr('上面（機首が上）  −X ↑ / Y ↔'),'side':tr('側面（機首が左）  +X → / +Z ↑'),'front':tr('正面（機首から）  +Z ↑ / Y ↔')}
        data={};scales=[]
        for view,panel in panels.items():
            items=list(projected_paths(m,view));points=[p for _,pp in items for p in pp]
            if m.cg is not None:points.append(project_point(m.cg,view))
            if not points:data[view]=(items,None,None);continue
            lo=[min(p[i] for p in points) for i in (0,1)];hi=[max(p[i] for p in points) for i in (0,1)]
            extent=[hi[i]-lo[i] for i in (0,1)]
            if any(not math.isfinite(v) for v in extent):data[view]=(items,None,None);continue
            center=[lo[i]+extent[i]/2 for i in (0,1)]
            candidates=[usable/span for usable,span in zip((panel.width()-38,panel.height()-62),extent) if span>0]
            if candidates:
                scale=min(candidates)
                if math.isfinite(scale) and scale>0:scales.append(scale)
            data[view]=(items,center,extent)
        common=min(scales)*.86*self.zoom if scales else 1.
        for view,panel in panels.items():
            painter.setPen(QPen(QColor('#c6d2dc'),1));painter.setBrush(QColor('white'));painter.drawRoundedRect(panel,5,5)
            painter.setPen(QColor('#193c55'));painter.drawText(panel.adjusted(8,6,-5,-5),Qt.AlignmentFlag.AlignTop,titles[view])
            items,center,extent=data[view]
            if center is None:
                painter.setPen(QColor('#7c5050'));painter.drawText(panel,Qt.AlignmentFlag.AlignCenter,tr('描画できる寸法がありません'));continue
            plot=panel.adjusted(10,32,-10,-14);painter.save();painter.setClipRect(plot)
            def mapped(pt):return QPointF(plot.center().x()+(pt[0]-center[0])*common+self.pan.x(),plot.center().y()-(pt[1]-center[1])*common+self.pan.y())
            # Draw projection centreline (not a guessed body/reference origin).
            painter.setPen(QPen(QColor('#e5ebef'),1,Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(plot.left(),plot.center().y()),QPointF(plot.right(),plot.center().y()))
            painter.drawLine(QPointF(plot.center().x(),plot.top()),QPointF(plot.center().x(),plot.bottom()))
            for path,points in items:
                if path.role.startswith('station') and not self.stations:continue
                color=QColor(COLORS[path.component]);color.setAlpha(150 if path.role.startswith('station') else 255)
                painter.setPen(QPen(color,1 if path.dashed or path.role.startswith('station') else 1.7,
                    Qt.PenStyle.DashLine if path.dashed else Qt.PenStyle.SolidLine))
                fill=QColor(COLORS[path.component]);fill.setAlpha(35 if path.component!='body' else 20)
                painter.setBrush(fill if path.closed and not path.dashed and not path.role.startswith('station') else Qt.BrushStyle.NoBrush)
                polygon=QPolygonF([mapped(p) for p in points])
                if path.closed:painter.drawPolygon(polygon)
                else:painter.drawPolyline(polygon)
            if m.cg is not None:
                q=mapped(project_point(m.cg,view));painter.setPen(QPen(QColor(COLORS['cg']),2));painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(q,5,5);painter.drawLine(q+QPointF(-8,0),q+QPointF(8,0));painter.drawLine(q+QPointF(0,-8),q+QPointF(0,8))
                if self.labels:painter.drawText(q+QPointF(10,-7),'CG')
            painter.restore()
            # A labelled metric scale bar; visual tick choice has no engineering effect.
            if common>0 and math.isfinite(common):
                target=min(80.,panel.width()/3)/common
                if target>0 and math.isfinite(target):
                    decade=10**math.floor(math.log10(target));bar=max(v*decade for v in (1,2,5) if v*decade<=target)
                    xx=panel.left()+12;yy=panel.bottom()-10
                    painter.setPen(QPen(QColor('#546977'),1.5));painter.drawLine(QPointF(xx,yy),QPointF(xx+bar*common,yy))
                    painter.drawText(QPointF(xx+bar*common+5,yy),f'{bar:g} m')
        legend=QRectF(split+18,64,w-split-34,mid-76)
        painter.setPen(QColor('#193c55'))
        lines=[tr('表示状態 / 入力寸法')]
        for c in m.components:
            lines.append(f'{c.label}: {STATE[c.status]}')
            if c.reasons:lines.append('  '+c.reasons[0][:32]+('…' if len(c.reasons[0])>32 else ''))
            if c.key in ('body','wing','tail') and c.metrics:
                lines.append('  '+' / '.join(f'{name}: {v:.4g} {unit}' for name,v,unit in c.metrics[:2]))
        lines+=['',tr('実線: 露出した平面 / 輪郭'),tr('破線: 理論延長・1/4弦線・断面'),tr('翼厚・ねじり形状・垂直尾翼等は未描画')]
        painter.save();painter.setClipRect(legend)
        painter.drawText(legend,Qt.AlignmentFlag.AlignTop|Qt.TextFlag.TextWordWrap,'\n'.join(lines));painter.restore()
        painter.setPen(QColor('#526674'));painter.drawText(QRectF(14,h-27,w-28,23),Qt.AlignmentFlag.AlignLeft,
            tr('簡易幾何プレビュー。図の成立は空力methodの適用・計算成功を意味しません。'))
        painter.restore()

    def save_png(self,path):
        image=QImage(1400,1000,QImage.Format.Format_ARGB32);image.fill(QColor('white'))
        p=QPainter(image);self.render_diagram(p,QRectF(0,0,1400,1000));p.end()
        if not image.save(str(path)):raise OSError(tr('PNGを保存できません'))


class ThreeViewPanel(QWidget):
    def __init__(self,controller):
        super().__init__();self.controller=controller
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        note=QLabel(tr('寸法の入力に連動します。空力・翼型データが未入力でも、形状を特定できる部品から表示します。'
                    '未入力・不正になった部品の旧図形は残しません。'))
        note.setWordWrap(True);layout.addWidget(note)
        buttons=QHBoxLayout()
        self.canvas=ThreeViewCanvas()
        for text,action in ((tr('＋ 拡大'),lambda:self.canvas.zoom_by(1.25)),(tr('－ 縮小'),lambda:self.canvas.zoom_by(.8)),(tr('全体表示'),self.canvas.fit)):
            b=QPushButton(text);b.clicked.connect(action);buttons.addWidget(b)
        self.station_check=QCheckBox(tr('胴体断面線'));self.station_check.setChecked(True)
        self.station_check.toggled.connect(self.set_stations);buttons.addWidget(self.station_check)
        self.export=QPushButton(tr('PNGに保存'));self.export.clicked.connect(self.export_png);buttons.addWidget(self.export)
        layout.addLayout(buttons);layout.addWidget(self.canvas,1)
        self.details=QTableWidget(0,3);self.details.setHorizontalHeaderLabels([tr('部品'),tr('状態'),tr('不足項目・表示の前提')])
        self.details.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        self.details.setMaximumHeight(155);self.details.setMinimumHeight(120);layout.addWidget(self.details)
        self.message=QLabel();self.message.setWordWrap(True);layout.addWidget(self.message)
        controller.changed.connect(self.update_model);self.update_model(controller.model)
    def set_stations(self,enabled):self.canvas.stations=enabled;self.canvas.update()
    def update_model(self,model):
        self.canvas.set_model(model);self.export.setEnabled(bool(model.paths))
        self.details.setRowCount(len(model.components))
        for row,c in enumerate(model.components):
            for col,text in enumerate((c.label,STATE[c.status],' / '.join((*c.reasons,*c.notes)))):
                item=QTableWidgetItem(text);item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                item.setToolTip(text+'\n'+', '.join(c.input_fields));self.details.setItem(row,col,item)
        self.details.resizeRowsToContents()
        self.message.setText(' / '.join(model.notes[1:]))
    def export_png(self):
        path,_=QFileDialog.getSaveFileName(self,tr('現在の簡易3面図を保存'),'aircraft-three-view.png','PNG (*.png)')
        if path:
            try:self.canvas.save_png(path);self.message.setText(tr('保存しました: ')+path)
            except OSError as exc:self.message.setText(tr(str(exc)))


class ThreeViewDialog(QDialog):
    def __init__(self,parent,controller):
        super().__init__(parent);self.setWindowTitle(tr('Modern DATCOM — 入力連動 簡易3面図'));self.setModal(False)
        self.resize(1150,900);layout=QVBoxLayout(self);self.panel=ThreeViewPanel(controller);layout.addWidget(self.panel)
        close=QPushButton(tr('閉じる'));close.clicked.connect(self.hide);layout.addWidget(close)
