"""Three fixed projections of the workbench's live aircraft mesh."""
from ..ui_language import tr
from math import floor, isfinite, log10

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .shape_3d import VIEW_BASIS, VIEW_NAMES
from .projection_images import MAX_WIDTH, MIN_WIDTH, ProjectionImage


class AircraftThreeView(QWidget):
    open_view = Signal(str)
    images_changed = Signal()

    def __init__(self, scene):
        super().__init__()
        self.scene = scene
        self.station_editor = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.images = {}
        self.image_drag = None
        self.setMinimumSize(320, 230)
        self.setAccessibleName(tr("機体3Dモデルの三面図"))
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
        self.image_drag = None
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

    def plot_frames(self):
        """Shared metre scale and screen location of the aircraft datum for each view."""
        header = self.fontMetrics().height() + 9
        plots = {k:r.adjusted(7,header,-7,-7) for k,r in self.panels().items()}
        bounds = self.scene.bounds if self.scene.faces else ((-5.,5.),)*3
        spans = [hi-lo for lo,hi in bounds]
        mid = [lo/2+hi/2 for lo,hi in bounds]
        scales = []
        for view, rect in plots.items():
            for axis, length in zip(VIEW_BASIS[view], (rect.width(),rect.height())):
                extent = sum(abs(a)*s for a,s in zip(axis,spans))
                if extent > 0:
                    scales.append(length/extent)
        scale = min(scales, default=1.)*.92*self.zoom
        frames = {}
        for view, rect in plots.items():
            cx,cy = (sum(a*b for a,b in zip(axis,mid)) for axis in VIEW_BASIS[view][:2])
            datum = rect.center()+self.pan+QPointF(-cx*scale,cy*scale)
            frames[view] = rect, datum, scale
        return frames

    def set_image(self, view, image, name):
        rect, datum, scale = self.plot_frames()[view]
        center = (rect.center()-datum)/scale
        width = .9*min(rect.width(), rect.height()*image.width()/image.height())/scale
        self.images[view] = ProjectionImage(image,name,center.x(),-center.y(),width)
        self.images_changed.emit()
        self.update()

    def remove_image(self, view):
        self.images.pop(view,None)
        self.image_drag = None
        self.images_changed.emit()
        self.update()

    def scale_image(self, view, factor):
        layer = self.images.get(view)
        if layer is not None:
            layer.width = max(MIN_WIDTH, min(MAX_WIDTH, layer.width * factor))
            self.images_changed.emit()
            self.update()

    def image_at(self, pos):
        return next((v for v,(rect,_,_) in self.plot_frames().items()
                     if rect.contains(pos) and v in self.images), None)

    @staticmethod
    def draw_image(painter, layer, datum, scale):
        center = datum + QPointF(layer.horizontal,-layer.vertical)*scale
        w = layer.width*scale
        h = w*layer.image.height()/layer.image.width()
        painter.save()
        painter.setOpacity(layer.opacity)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.translate(center)
        painter.rotate(layer.angle_deg)
        painter.drawImage(QRectF(-w/2,-h/2,w,h), layer.image)
        painter.restore()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.fillRect(self.rect(), QColor("#f5f8fb"))
            if not self.scene.faces and not self.images:
                painter.setPen(QColor("#40576a"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("表示できる機体寸法がありません"))
                return
            panels = self.panels()
            frames = self.plot_frames()
            for view, rect in panels.items():
                painter.setPen(QPen(QColor("#c6d2dc"), 1))
                painter.setBrush(QColor("#ffffff"))
                painter.drawRoundedRect(rect, 4, 4)
                painter.setPen(QColor("#193c55"))
                painter.drawText(rect.adjusted(9,3,-6,0), Qt.AlignmentFlag.AlignTop, VIEW_NAMES[view])
                basis = VIEW_BASIS[view]
                plot, datum, scale = frames[view]
                painter.save()
                painter.setClipRect(plot)
                layer = self.images.get(view)
                if layer and not layer.in_front:
                    self.draw_image(painter, layer, datum, scale)
                if self.scene.faces:
                    cx,cy = (sum(a*b for a,b in zip(axis,self.scene.center)) for axis in basis[:2])
                    self.scene.draw_projection(painter,basis,datum+QPointF(cx,-cy)*scale,scale,angle_labels=view=="top")
                if layer and layer.in_front:
                    self.draw_image(painter, layer, datum, scale)
                painter.restore()
            if self.station_editor:
                self.station_editor.paint(painter,self)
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
        if event.button() == Qt.MouseButton.LeftButton and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            for view, rect in self.panels().items():
                if rect.contains(event.position()):
                    self.drag = None
                    self.open_view.emit(view)
                    return

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.image_drag = self.image_at(event.position())
                if self.image_drag is None:
                    return
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position()-self.drag
            if self.image_drag in self.images:
                layer = self.images[self.image_drag]
                scale = self.plot_frames()[self.image_drag][2]
                layer.horizontal += delta.x()/scale
                layer.vertical -= delta.y()/scale
                self.images_changed.emit()
            else:
                self.pan += delta
            self.drag = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        self.image_drag = None
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def hideEvent(self, event):
        self.image_drag = None
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().hideEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            view = self.image_at(event.position())
            if view:
                delta = event.angleDelta().y() or event.pixelDelta().y()
                if delta:
                    self.scale_image(view, 1.18**(delta/120))
            event.accept()
            return
        self.zoom = max(.25, min(8., self.zoom * 1.18**(event.angleDelta().y()/120)))
        self.update()
        event.accept()
