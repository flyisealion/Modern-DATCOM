"""Interactive orthographic rendering of the input preview, in its common datum."""
from ..ui_language import tr
from math import cos, radians, sin, hypot, dist, sqrt

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF, QQuaternion, QVector3D
from PySide6.QtWidgets import QWidget

from .three_view import COLORS as PLAN_COLORS
from ..native_shape_panels import ShapePanel
from ..native_study import measurement
from ..control_surface import COLORS as DEVICE_COLORS, host
from ..native_propulsion_preview import COLORS as PROPULSION_COLORS

COLORS = {**PLAN_COLORS, "vertical":"#8265af", "ventral":"#bf813c", **DEVICE_COLORS, **PROPULSION_COLORS}

# Each basis is (screen right, screen up, towards observer), in model axes
# +X aft, +Y starboard, +Z up. The two pole views both keep the nose up.
VIEW_NAMES = {"iso":tr("等角"), "front":tr("正面（機首から）"), "rear":tr("後方"),
              "top":tr("上面"), "bottom":tr("下面"), "left":tr("左側面"), "right":tr("右側面")}
VIEW_BASIS = {
    "front": ((0,-1,0), (0,0,1), (-1,0,0)),
    "rear": ((0,1,0), (0,0,1), (1,0,0)),
    "top": ((0,1,0), (-1,0,0), (0,0,1)),
    "bottom": ((0,-1,0), (-1,0,0), (0,0,-1)),
    "left": ((1,0,0), (0,0,1), (0,-1,0)),
    "right": ((-1,0,0), (0,0,1), (0,1,0)),
    "iso": ((1/sqrt(2),-1/sqrt(2),0), (1/sqrt(6),1/sqrt(6),2/sqrt(6)),
            (-1/sqrt(3),-1/sqrt(3),1/sqrt(3))),
}


def section_frame(panel, t, twist):
    root_le, tip_le, tip_te, root_te = panel
    le = tuple((1-t)*a+t*b for a,b in zip(root_le,tip_le))
    te = tuple((1-t)*a+t*b for a,b in zip(root_te,tip_te))
    dx,dz=te[0]-le[0], te[2]-le[2]
    angle=radians(twist)*le[1]/tip_le[1]
    tx,tz=cos(angle)*dx+sin(angle)*dz, -sin(angle)*dx+cos(angle)*dz
    return (le[0]+.25*(dx-tx),le[1],le[2]+.25*(dz-tz)),tx,tz


def chord_point(frame,x,z):
    (lx,y,lz),dx,dz=frame
    return lx+dx*x-dz*z, y, lz+dz*x+dx*z


def section_contour(coordinates):
    upper = [(xu, zu) for xu, zu, _, _ in coordinates] if coordinates else [(j/6,0.) for j in range(7)]
    lower = [(xl, zl) for _, _, xl, zl in reversed(coordinates)] if coordinates else []
    contour = upper[:]
    for point in lower:
        if point != contour[-1] and point != contour[0]:
            contour.append(point)
    return contour


def section_faces(panel, coordinates, twist=0.):
    root_le, tip_le, _, _ = panel
    contour = section_contour(coordinates)
    previous = None
    for strip in range(9):
        frame = section_frame(panel,strip/8,twist)
        ring = tuple(chord_point(frame,x,z) for x,z in contour)
        if previous is not None:
            for i in range(0 if coordinates else 1, len(ring)):
                face = (previous[i-1], previous[i], ring[i], ring[i-1])
                yield face if tip_le[1] > root_le[1] else face[::-1]
        if coordinates and strip in (0, 8):
            yield ring if (strip == 8) == (tip_le[1] > root_le[1]) else ring[::-1]
        previous = ring


def _clip(face, aft):
    """Split a skin face at the hinge using signed chord distances."""
    result=[]
    for (p,d),(q,e) in zip(face[-1:]+face[:-1],face):
        if d*e<0:
            t=d/(d-e)
            result.append(tuple(a+t*(b-a) for a,b in zip(p,q)))
        if (e>=0 if aft else e<=0):
            result.append(q)
    return tuple(result)


def _hinge_edge(ring):
    hits=[]
    for (p,d),(q,e) in zip(ring[-1:]+ring[:-1],ring):
        if not d:
            hits.append(p)
        elif d*e<0:
            hits.append(tuple(v+d/(d-e)*(w-v) for v,w in zip(p,q)))
    return hits


def _hinged_panel(panel, coordinates, device, metres, row, hinges):
    points=panel.points
    gap,tip=abs(points[0][1]),abs(points[1][1])
    def station(y):
        return max(0., min(1.,(y*metres-gap)/(tip-gap)))
    inner,outer=station(device.inner),station(device.outer)
    if outer<=inner:
        return
    def section(t):
        frame=section_frame(points,t,panel.twist)
        u=max(0.,min(1.,(t-inner)/(outer-inner)))
        chord=(device.chord_in+u*(device.chord_out-device.chord_in))*metres
        fraction=1-chord/hypot(*frame[1:])
        return frame,fraction
    def hinge(t):
        frame,fraction=section(t)
        return chord_point(frame,fraction,0.)
    a,b=hinge(inner),hinge(outer)
    # Both hinge axes point to starboard. Positive trailing-edge deflection is down.
    left=points[1][1]<0
    degrees=device.angles[row][0 if left else 1]
    hinges.append((panel.part,a,b,device.kind,left,degrees))
    origin,end=(b,a) if left else (a,b)
    axis=tuple((v-w)/dist(origin,end) for w,v in zip(origin,end))
    angle=radians(degrees)
    def rotated(p):
        if not angle:
            return p
        x,y,z=[v-w for v,w in zip(p,origin)]
        i,j,k=axis
        cross=(j*z-k*y,k*x-i*z,i*y-j*x)
        dot=i*x+j*y+k*z
        return tuple(o+v*cos(angle)+c*sin(angle)+n*dot*(1-cos(angle))
                     for o,v,c,n in zip(origin,(x,y,z),cross,axis))
    contour=section_contour(coordinates)
    stations=sorted({inner,outer,*(i/8 for i in range(9))})
    rings=[]
    for t in stations:
        frame,fraction=section(t)
        rings.append([(chord_point(frame,x,z),(x-fraction)*hypot(*frame[1:])) for x,z in contour])
    def split(face):
        fixed,moving=_clip(face,False),_clip(face,True)
        if len(fixed)>=3:
            yield panel.part,fixed
        if len(moving)>=3:
            yield device.kind,tuple(rotated(v) for v in moving)
    for s,(first,last) in enumerate(zip(rings,rings[1:])):
        active=inner<=stations[s] and stations[s+1]<=outer
        for i in range(0 if coordinates else 1,len(contour)):
            face=[first[i-1],first[i],last[i],last[i-1]]
            if left:
                face.reverse()
            if active:
                yield from split(face)
            else:
                yield panel.part,tuple(p for p,_ in face)
        if active and coordinates and angle:
            front,back=_hinge_edge(first),_hinge_edge(last)
            if len(front)==len(back)==2:
                seam=(front[0],front[1],back[1],back[0])
                yield panel.part,seam
                yield device.kind,tuple(rotated(v) for v in reversed(seam))
    if coordinates:
        for t,ring in zip(stations,rings):
            if t in (inner,outer):
                if t in (0.,1.):
                    yield from split(ring)
                else:
                    endcap=_clip(ring,True)
                    if len(endcap)>=3:
                        yield panel.part,endcap
                        yield device.kind,tuple(rotated(v) for v in endcap)
            elif t in (0.,1.):
                yield panel.part,tuple(p for p,_ in ring)


def surface_faces(model, profiles=None, panels=None, control=None, hinges=None):
    """Loft sections in their local panel frames and place them in aircraft axes."""
    if panels is None:
        panels = [ShapePanel(p.component,p.points) for p in model.paths if p.role=="exposed_panel"]
    for panel in panels:
        section = profiles.get(panel.part) if profiles else None
        if control and panel.part==host(control[0].kind):
            yield from _hinged_panel(panel,section,*control,hinges if hinges is not None else [])
            continue
        for face in section_faces(panel.points, section, panel.twist):
            yield panel.part, tuple(panel.world(v) for v in face) if panel.vertical_direction else face
    rings = [p.points for p in model.paths if p.role == "station_ring"]
    for front, aft in zip(rings, rings[1:]):
        # A long station interval can cross an entire wing root in projection.
        # Subdivide its straight generators before depth sorting the skins.
        span = rings[-1][0][0] - rings[0][0][0]
        count = max(1, round(48*(aft[0][0]-front[0][0])/span)) if span > 0 else 1
        last = front
        for k in range(1,count+1):
            t = k/count
            next_ring = aft if k == count else [
                tuple((1-t)*a + t*b for a,b in zip(p,q)) for p,q in zip(front,aft)]
            for i in range(len(front)):
                j = (i + 1) % len(front)
                yield "body", (last[i], last[j], next_ring[j], next_ring[i])
            last = next_ring
    if len(rings) >= 2:
        yield "body", rings[0]
        yield "body", rings[-1]


class AircraftModelCanvas(QWidget):
    part_selected = Signal(str)
    translated = Signal(str, float, float)
    lateral_translated = Signal(str, float)
    move_notice = Signal(str)
    view_changed = Signal(str)
    scene_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(280, 190)
        self.model = None
        self.dimension = ""
        self.faces = []
        self.drag = None
        self.press_pos = None
        self.picked_faces = []
        self.hit_sides = {}
        self.face_sides = {}
        self.selected_part = None
        self.station_editor = None
        self.surface_style = "solid"
        self.move_mode = "rotate"
        self.moving_part = None
        self.move_delta = (0.,0.)
        self.move_lateral = 0.
        self.grabbed_side = 1
        self.committing_move = False
        self.points = set()
        self.bounds = ()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.reset_view()
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setAccessibleName(tr("機体の3Dモデル"))

    def set_model(self, model, profiles=None, panels=None, control=None, propulsion=None):
        preserve_frame = bool(self.points) and (self.committing_move or model is self.model)
        if model is not self.model:
            self.cancel_move()
        self.model = model
        self.picked_faces.clear()
        self.hit_sides.clear()
        self.hinges = []
        self.faces = list(surface_faces(model, profiles, panels, control,self.hinges)) if model else []
        self.face_sides = {}
        if propulsion is not None and model is not None:
            self.faces.extend(propulsion.geometry)
            self.face_sides = dict(zip(propulsion.geometry, propulsion.lateral_signs))
        points = {v for _, face in self.faces for v in face}
        points.update(v for h in self.hinges for v in h[1:3])
        if model and model.cg is not None:
            points.add(model.cg)
        self.points = points
        self.bounds = tuple((min(axis), max(axis)) for axis in zip(*points))
        if points and not preserve_frame:
            self.center = tuple(lo/2 + hi/2 for lo,hi in self.bounds)
            self.radius = max(dist(p, self.center) for p in points)
        self.offsets = {p: tuple(x-c for x,c in zip(p,self.center)) for p in points}
        self.colors = {}
        for component, face in self.faces:
            color = QColor(COLORS[component])
            if component == "body":
                _, y, z = max((face[0], face[-1]), key=lambda p: hypot(p[1],p[2]))
                light = (z-.25*y)/hypot(y,z) if y or z else 0.
                color = color.lighter(round(112+28*light))
            elif component in ("propeller", "jet") or (profiles and component in profiles):
                a,b,c = (QVector3D(*p) for p in face[:3])
                normal = QVector3D.crossProduct(b-a,c-a).normalized()
                light = -.48*normal.x()-.22*normal.y()+.72*normal.z()
                color = color.lighter(round(101+32*light))
            self.colors[component, face] = color
        self.update()
        self.scene_changed.emit()

    def reset_view(self):
        self.set_view("iso")
        self.fit()

    def set_view(self, name):
        if name not in VIEW_BASIS:
            raise ValueError(f"Unknown aircraft view: {name}")
        self.cancel_move()
        self.base_view = name
        self.rotation = QQuaternion()
        self.view_changed.emit(name)
        self.update()

    def fit(self):
        self.cancel_move()
        self.zoom = 1.
        if self.points:
            self.center = tuple(lo/2 + hi/2 for lo,hi in self.bounds)
            self.radius = max(dist(p,self.center) for p in self.points)
            self.offsets = {p:tuple(x-c for x,c in zip(p,self.center)) for p in self.points}
        self.update()

    def set_move_mode(self, mode):
        self.move_mode = mode
        self.cancel_move()

    def set_surface_style(self, style):
        self.surface_style = style
        self.update()
        self.scene_changed.emit()

    def cancel_move(self):
        self.moving_part = None
        self.move_delta = (0.,0.)
        self.move_lateral = 0.
        self.grabbed_side = 1
        self.drag = self.press_pos = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.move_mode=="rotate" else Qt.CursorShape.SizeAllCursor)
        self.update()

    def hideEvent(self,event):
        self.cancel_move()
        super().hideEvent(event)

    def camera_axes(self):
        axes = tuple(zip(*VIEW_BASIS[self.base_view]))
        if self.rotation.isIdentity():
            return axes
        return tuple(self.rotation.rotatedVector(QVector3D(*axis)).toTuple() for axis in axes)

    def view_scale(self):
        return ((min(self.width(),self.height())-48)/2 / self.radius if self.radius else 1.) * self.zoom

    def hit_at(self, pos):
        return next(((part, polygon) for part,polygon in reversed(self.picked_faces)
                     if polygon.containsPoint(pos,Qt.FillRule.OddEvenFill)), (None,None))

    def pick_part(self, pos):
        return self.hit_at(pos)[0]

    def lateral_translation(self, pos):
        motion = pos-self.press_pos
        if motion.manhattanLength() < 4:
            return 0.
        x,y,_ = self.camera_axes()[1]
        if hypot(x,y) < .1:
            return None
        return self.grabbed_side * (x*motion.x()-y*motion.y()) / ((x*x+y*y)*self.view_scale())

    def translation(self, pos):
        motion = pos-self.press_pos
        if motion.manhattanLength()<4:
            return (0.,0.)
        x_axis, _, z_axis = self.camera_axes()
        sx, sy = x_axis[0], -x_axis[1]
        tx, ty = z_axis[0], -z_axis[1]
        u, v = motion.x()/self.view_scale(), motion.y()/self.view_scale()
        axis = "x" if self.moving_part=="body" else self.move_mode
        if axis in ("x","z"):
            a,b = (sx,sy) if axis=="x" else (tx,ty)
            if hypot(a,b)<.1:
                return None
            delta=(a*u+b*v)/(a*a+b*b)
            return (delta,0.) if axis=="x" else (0.,delta)
        det=sx*ty-sy*tx
        if abs(det)<.1:
            return None
        return ((u*ty-v*tx)/det,(v*sx-u*sy)/det)

    def rotate(self, dx, dy):
        distance = hypot(dx, dy)
        if distance:
            # Screen-relative grab: near-side points follow the pointer even at the poles.
            turn = QQuaternion.fromAxisAndAngle(QVector3D(dy/distance, dx/distance, 0), distance*.5)
            self.rotation = (turn * self.rotation).normalized()
            self.view_changed.emit(self.base_view if self.rotation.isIdentity() else "free")
            self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self.move_mode!="rotate":
                part, hit = self.hit_at(event.position())
                if not part:
                    return
                if self.move_mode == "y" and part not in ("jet", "propeller"):
                    self.move_notice.emit(tr("左右移動はプロペラまたはジェットを選択してください。"))
                    return
                self.grabbed_side = self.hit_sides.get(id(hit),1)
                self.part_selected.emit(part)
                if part=="body" and self.move_mode=="z":
                    self.move_notice.emit(tr("対称胴体は「前後」方向に移動できます。"))
                    return
                self.moving_part = part
            self.drag = event.position()
            self.press_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            if self.moving_part:
                lateral = self.move_mode == "y"
                delta = self.lateral_translation(event.position()) if lateral else self.translation(event.position())
                if delta is None:
                    self.move_notice.emit(tr("移動方向が奥行きと重なっています。視点を回転してください。"))
                else:
                    if lateral:
                        self.move_lateral=delta
                    else:
                        self.move_delta=delta
                    self.update()
                return
            delta = event.position() - self.drag
            if self.press_pos is not None and (event.position()-self.press_pos).manhattanLength() < 4:
                return
            self.press_pos = None
            self.drag = event.position()
            self.rotate(delta.x(), delta.y())

    def mouseReleaseEvent(self, event):
        if event.button()!=Qt.MouseButton.LeftButton:
            return
        if self.moving_part:
            part=self.moving_part
            lateral = self.move_mode == "y"
            delta = self.lateral_translation(event.position()) if lateral else self.translation(event.position())
            self.cancel_move()
            if delta and (lateral or any(delta)):
                self.committing_move=True
                try:
                    if lateral:
                        self.lateral_translated.emit(part,delta)
                    else:
                        self.translated.emit(part,*delta)
                finally:
                    self.committing_move=False
        elif self.press_pos is not None:
            part=self.pick_part(event.position())
            if part:
                self.part_selected.emit(part)
        self.press_pos = None
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if self.move_mode=="rotate" else Qt.CursorShape.SizeAllCursor)

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape and self.moving_part:
            self.set_move_mode(self.move_mode)
            event.accept()
        else:
            super().keyPressEvent(event)

    def select_part(self, part):
        self.selected_part=part
        self.update()
        self.scene_changed.emit()

    def wheelEvent(self, event):
        if self.moving_part:
            event.accept()
            return
        self.zoom = max(.25, min(8., self.zoom * 1.18 ** (event.angleDelta().y() / 120)))
        self.update()
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            self.paint_model(painter)
        finally:
            painter.end()

    def paint_model(self, painter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f5f8fb"))
        if not self.faces:
            painter.setPen(QColor("#40576a"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("表示できる機体寸法がありません"))
            return
        origin = QPointF(self.width()/2, self.height()/2)
        self.picked_faces.clear()
        self.hit_sides.clear()
        self.draw_projection(painter, tuple(zip(*self.camera_axes())), origin,
                             self.view_scale(), interactive=True)
        if self.station_editor:
            self.station_editor.paint(painter,self)

    def draw_projection(self, painter, basis, origin, scale, *, interactive=False, angle_labels=False):
        """Paint the current loft and CG with an orthographic camera."""
        right, up, near = basis
        def project(vertex):
            x, y, z = vertex
            return tuple(x*a+y*b+z*c for a,b,c in (right, up, near))

        vertices = {vertex: project(offset) for vertex,offset in self.offsets.items()}
        cg = self.model.cg
        screen = {v: QPointF(origin.x() + h*scale, origin.y() - k*scale)
                  for v, (h, k, _) in vertices.items()}

        dx,dz=self.move_delta
        h,k,d=project((dx,0.,dz))
        def owner(part):
            if part in ("propeller", "prop_outline"):
                return "propeller"
            if part in ("jet", "jet_rim", "jet_guide"):
                return "jet"
            return host(part) if part in DEVICE_COLORS else part
        yh,yk,yd = project((0., self.move_lateral, 0.))
        def depth(item):
            shift = d + yd*self.face_sides.get(item,0) if owner(item[0]) == self.moving_part else 0.
            return sum(vertices[v][2] / len(item[1]) for v in item[1]) + shift

        mesh_pens = {}
        if self.surface_style != "solid":
            for part, base in COLORS.items():
                selected = owner(part) == self.selected_part
                edge = QColor(base).darker(220 if selected else 175)
                if self.surface_style == "wire":
                    edge.setAlpha(180 if selected else 125)
                mesh_pens[part] = QPen(edge, .85 if selected else .65)
        line_hit = QPainterPathStroker()
        line_hit.setWidth(8)  # Screen pixels: even a radius-only propeller can be picked.
        for component, face in sorted(self.faces, key=depth):
            part = owner(component)
            selected = part == self.selected_part
            side = self.face_sides.get((component,face),0)
            offset = QPointF((h+yh*side)*scale,-(k+yk*side)*scale) if part==self.moving_part else QPointF()
            color = self.colors[component,face]
            if len(face) == 2:
                style = Qt.PenStyle.DashLine if component == "jet_guide" else Qt.PenStyle.SolidLine
                a, b = screen[face[0]] + offset, screen[face[1]] + offset
                painter.setPen(QPen(color.darker(130) if selected else color, 2.1 if selected else 1.4, style))
                painter.drawLine(a, b)
                if interactive:
                    path = QPainterPath(a)
                    path.lineTo(b)
                    polygon = line_hit.createStroke(path).toFillPolygon()
                    self.picked_faces.append((part,polygon))
                    self.hit_sides[id(polygon)] = side
                continue
            if selected:
                color = color.lighter(118)
            if self.surface_style == "solid":
                painter.setBrush(color)
                painter.setPen(QPen(color, .8))
            else:
                painter.setBrush(Qt.BrushStyle.NoBrush if self.surface_style == "wire" else color)
                painter.setPen(mesh_pens[component])
            polygon = QPolygonF([screen[v] for v in face])
            if part==self.moving_part:
                polygon.translate(offset)
            painter.drawPolygon(polygon)
            if interactive:
                self.picked_faces.append((part,polygon))
                if side:
                    self.hit_sides[id(polygon)] = side
        if self.hinges:
            boxes=[]
            for part,a,b,kind,left,degrees in self.hinges:
                painter.setPen(QPen(QColor("#432b24"),1.6,Qt.PenStyle.DashLine))
                offset=QPointF(h*scale,-k*scale) if part==self.moving_part else QPointF()
                painter.drawLine(screen[a]+offset,screen[b]+offset)
                if not (interactive or angle_labels) or (left and kind!="aileron"):
                    continue
                anchor=(screen[a]+screen[b])/2+offset
                label={"flap":tr("フラップ"),"aileron":tr("左補助翼") if left else tr("右補助翼"),"elevator":tr("昇降舵")}[kind]+f" {degrees:+g}°"
                box=QRectF(painter.fontMetrics().boundingRect(label)).adjusted(-4,-2,4,2)
                box.moveCenter(anchor-QPointF(0,box.height()))
                bounds=painter.clipBoundingRect() if painter.hasClipping() else QRectF(self.rect())
                box.moveLeft(max(bounds.left(),min(box.left(),bounds.right()-box.width())))
                while any(box.intersects(rect) for rect in boxes):
                    box.translate(0,-box.height()-2)
                if box.top()<bounds.top():
                    box.moveTop(min(bounds.bottom()-box.height(),anchor.y()+5))
                    while any(box.intersects(rect) for rect in boxes):
                        box.translate(0,box.height()+2)
                boxes.append(box)
                painter.setPen(QPen(QColor(DEVICE_COLORS[kind]).darker(170),1))
                painter.drawLine(anchor,box.center())
                painter.setBrush(QColor(255,255,255,235))
                painter.drawRoundedRect(box,3,3)
                painter.setPen(QColor("#252e3a"))
                painter.drawText(box,Qt.AlignmentFlag.AlignCenter,label)
        if cg is not None:
            pt = screen[cg]
            painter.setPen(QPen(QColor(COLORS["cg"]), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(pt, 4, 4)
            painter.drawText(pt + QPointF(7, -5), "CG")
        if not interactive:
            return
        measure=measurement(self.model,self.dimension)
        if measure:
            start,end,label=measure
            def to_screen(vertex):
                h,k,_=project(tuple(v-c for v,c in zip(vertex,self.center)))
                return QPointF(origin.x()+h*scale,origin.y()-k*scale)
            a,b=to_screen(start),to_screen(end)
            painter.setPen(QPen(QColor("#952d0b"),3))
            painter.setBrush(QColor("white"))
            painter.drawLine(a,b)
            for pt in (a,b):
                painter.drawEllipse(pt,4,4)
            length=end[0] if self.dimension=="reference.xcg" else dist(start,end)
            label=f"{label}   {length:.4g} m"
            box=painter.fontMetrics().boundingRect(label).adjusted(-5,-2,5,2)
            box.moveTopLeft(((a+b)/2+QPointF(5,5)).toPoint())
            box.moveLeft(max(0,min(box.left(),self.width()-box.width())))
            box.moveTop(max(0,min(box.top(),self.height()-box.height())))
            painter.fillRect(box,QColor("#fff4d9"))
            painter.drawText(box,Qt.AlignmentFlag.AlignCenter,label)
