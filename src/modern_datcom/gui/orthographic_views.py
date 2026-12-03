"""Three fixed projections of the workbench's live aircraft mesh."""
from math import floor, isfinite, log10

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .shape_3d import VIEW_BASIS, VIEW_NAMES


class AircraftThreeView(QWidget):
    open_view = Signal(str)

    def __init__(self, scene):
        super().__init__()
        self.scene = scene
        self.setMinimumSize(320, 230)
        self.setAccessibleName("機体3Dモデルの三面図")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        scene.scene_changed.connect(self.update)
        self.fit()

    @property
    def model(self):
        return self.scene.model

    def fit(self):
        self.zoom = 1.
        self.pan = QPointF()
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def panels(self):
        area = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        gap = 6
        w = (area.width()-gap)/2
        h = (area.height()-gap)/2
        return {
            "top": QRectF(area.left(), area.top(), w, area.height()),
            "front": QRectF(area.left()+w+gap, area.top(), w, h),
            "left": QRectF(area.left()+w+gap, area.top()+h+gap, w, h),
        }

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#f5f8fb"))
            if not self.scene.faces:
                painter.setPen(QColor("#40576a"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "表示できる機体寸法がありません")
                return
            panels = self.panels()
            header = painter.fontMetrics().height() + 9
            plots = {key: rect.adjusted(7, header, -7, -7) for key, rect in panels.items()}
            spans = [hi-lo for lo,hi in self.scene.bounds]
            mid = [lo/2+hi/2-c for (lo,hi),c in zip(self.scene.bounds,self.scene.center)]
            scales = []
            for view, rect in plots.items():
                for axis, length in zip(VIEW_BASIS[view], (rect.width(), rect.height())):
                    extent = sum(abs(a)*s for a,s in zip(axis,spans))
                    if extent > 0:
                        scales.append(length/extent)
            scale = min(scales, default=1.)*.92*self.zoom
            for view, rect in panels.items():
                painter.setPen(QPen(QColor("#c6d2dc"), 1))
                painter.setBrush(QColor("#ffffff"))
                painter.drawRoundedRect(rect, 4, 4)
                painter.setPen(QColor("#193c55"))
                painter.drawText(rect.adjusted(9,3,-6,0), Qt.AlignmentFlag.AlignTop, VIEW_NAMES[view])
                basis = VIEW_BASIS[view]
                cx, cy = (sum(a*b for a,b in zip(axis,mid)) for axis in basis[:2])
                origin = plots[view].center()+self.pan+QPointF(-cx*scale,cy*scale)
                painter.save()
                painter.setClipRect(plots[view])
                self.scene.draw_projection(painter, basis, origin, scale)
                painter.restore()
            # One metric scale applies to all three projections.
            length = min(60.,panels["top"].width()/4)/scale if scale > 0 else 0.
            if length > 0 and isfinite(length):
                decade = 10.**floor(log10(length))
                bar = max(v*decade for v in (1,2,5) if v*decade <= length)
                pos = panels["top"].bottomLeft()+QPointF(10,-8)
                painter.setPen(QPen(QColor("#40576a"),1.5))
                end = pos+QPointF(bar*scale,0)
                painter.drawLine(pos,end)
                painter.drawText(end+QPointF(5,0),f"{bar:g} m")
        finally:
            painter.end()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            for view, rect in self.panels().items():
                if rect.contains(event.position()):
                    self.drag = None
                    self.open_view.emit(view)
                    return

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += event.position()-self.drag
            self.drag = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def hideEvent(self, event):
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hideEvent(event)

    def wheelEvent(self, event):
        self.zoom = max(.25, min(8., self.zoom * 1.18**(event.angleDelta().y()/120)))
        self.update()
        event.accept()
