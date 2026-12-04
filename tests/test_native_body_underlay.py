import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from modern_datcom.native_preview import read_cases
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.gui.projection_images import load_settings, save_settings
from modern_datcom.gui.shape_3d import surface_faces


def body_model(fields, unit="M"):
    return read_cases(f"DIM {unit}\n $BODY NX=3,X=0,2,5,{fields}$\nNEXT CASE\n")[0].preview()


def ring(model,index=1):
    return [p.points for p in model.paths if p.role=="station_ring"][index]


class BodySections(unittest.TestCase):
    def test_asymmetric_dimensions_in_all_four_units(self):
        for unit,scale in [('M',1),('FT',.3048),('CM',.01),('IN',.0254)]:
            with self.subTest(unit=unit):
                model = body_model('R=0,1,.2,ZU=.4,1.7,1.5,ZL=.4,-.3,.9',unit)
                points = ring(model)
                self.assertAlmostEqual(points[0][0],2*scale)
                self.assertAlmostEqual(max(y for x,y,z in points),scale)
                self.assertAlmostEqual(min(z for x,y,z in points),-.3*scale)
                self.assertAlmostEqual(max(z for x,y,z in points),1.7*scale)
                mesh = {pt for part,face in surface_faces(model) for pt in face}
                self.assertTrue(set(points)<=mesh)

    def test_ellipse_area_or_half_width(self):
        for spec in ('R=0,2,0', f'S=0,{2*math.pi},0'):
            points = ring(body_model(spec+',METHOD=2,ELLIP=.5'))
            self.assertAlmostEqual(max(y for _,y,_ in points),2)
            self.assertAlmostEqual(min(z for _,_,z in points),-1)
        offset = ring(body_model(f'S=0,{2*math.pi},0,ZL=1,2,3,ZU=1,4,3'))
        self.assertAlmostEqual(max(y for _,y,_ in offset),2)
        self.assertAlmostEqual(offset[0][2],3)

    def test_independent_area_perimeter_do_not_change_entered_width(self):
        points=ring(body_model('R=0,3,.2,S=0,7,.1,P=0,14,1,ZL=0,1,.3,ZU=0,3,.5'))
        self.assertEqual(points[0],(2,3,2))

    def test_malformed_section_never_substitutes_a_circle(self):
        for spec in ('R=0,1,0,ZU=0,2,0','R=0,1,0,ZU=0,2,0,ZL=0,3,0',
                     'R=0,1,0,ZL=0,0,ZU=0,2,0','R=0,1,0,ELLIP=-1',
                     'R=0,1,0,ELLIP=oops','R=0,NaN,0'):
            with self.subTest(spec=spec):
                model=body_model(spec)
                self.assertNotEqual(model.components[0].status,'DRAWN')
                self.assertFalse(any(p.component=='body' for p in model.paths))

    def test_original_saved_body_and_independent_next_case(self):
        cases=read_cases((ROOT/'references/validation/windows/ex1.inp').read_text('ascii'))
        points=ring(cases[1].preview())
        self.assertAlmostEqual(max(p[2] for p in points),-.476*.3048)
        self.assertAlmostEqual(min(p[2] for p in points),-.715*.3048)
        for second in ('DIM M\n', ''):
            saved='SAVE\n' if second else ''
            deck=f' $BODY NX=2,X=0,1,R=0,.2$\n{saved}NEXT CASE\n{second} $BODY ZU=0,.5,ZL=0,-.5$\nNEXT CASE'
            self.assertFalse(read_cases(deck)[1].saved_body)


class UnderlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_edit_save_load_register_and_render(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp=Path(temp)
            window=OriginalWorkbench(ROOT,archive_root=tmp)
            self.addCleanup(window.close)
            deck=b'DIM M\n $BODY NX=3,X=0,2,4,R=0,1,0,ELLIP=.5$\nNEXT CASE\n'
            window.load_bytes(deck)
            inspector=window.inspector
            inspector.shape.show()
            inspector.shape_mode.setCurrentIndex(1)
            self.app.processEvents()
            canvas=inspector.canvas
            inspector.image_button.click()
            dialog=inspector.image_settings
            self.assertTrue(dialog.isVisible())
            dialog.view.setCurrentIndex(dialog.view.findData("left"))
            img=QImage(120,60,QImage.Format.Format_RGB32)
            img.fill(QColor("red"))
            path=tmp/'test.png'
            self.assertTrue(img.save(str(path)))
            with patch("modern_datcom.gui.projection_images.QFileDialog.getOpenFileName",return_value=(str(path),"")):
                dialog.choose()
            layer=canvas.images['left']
            dialog.controls['width'].setValue(2)
            dialog.controls['horizontal'].setValue(2)
            dialog.controls['vertical'].setValue(0)
            dialog.controls['opacity'].setValue(100)
            frames=canvas.plot_frames()
            rect,datum,scale=frames['left']
            # Sample above the nose-side taper, inside the image but outside the body.
            layer.vertical=.75
            probe=(datum+QPointF(2,-.9)*scale).toPoint()
            self.assertTrue(rect.contains(probe))
            self.assertEqual(canvas.grab().toImage().pixelColor(probe),QColor("red"))
            image_center=rect.center().toPoint()
            pan=QPointF(canvas.pan)
            QTest.mousePress(canvas,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ShiftModifier,image_center)
            QTest.mouseMove(canvas,image_center+QPoint(12,5))
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ShiftModifier,image_center+QPoint(12,5))
            self.assertAlmostEqual(layer.horizontal,2+12/scale)
            self.assertAlmostEqual(layer.vertical,.75-5/scale)
            self.assertEqual(canvas.pan,pan)
            def wheel(mod):
                QApplication.sendEvent(canvas,QWheelEvent(QPointF(image_center),QPointF(canvas.mapToGlobal(image_center)),
                    QPoint(),QPoint(0,120),Qt.MouseButton.NoButton,mod,Qt.ScrollPhase.NoScrollPhase,False))
            wheel(Qt.KeyboardModifier.ShiftModifier)
            self.assertAlmostEqual(layer.width,2*1.18)
            fixed=(layer.horizontal,layer.vertical,layer.width)
            wheel(Qt.KeyboardModifier.NoModifier)
            self.assertAlmostEqual(canvas.zoom,1.18)
            canvas.fit()
            self.assertEqual(fixed,(layer.horizontal,layer.vertical,layer.width))
            self.assertEqual(window.input_bytes(),deck)
            settings=tmp/'views.json'
            save_settings(settings,canvas.images)
            self.assertEqual(json.loads(settings.read_text('utf8'))['views']['left']['file'],'test.png')
            restored=load_settings(settings)
            self.assertEqual(set(restored),{'left'})
            self.assertAlmostEqual(restored['left'].width,layer.width)
            self.assertEqual(restored['left'].image,layer.image)
            path.unlink()
            with self.assertRaises(ValueError): load_settings(settings)
            window.load_bytes(b'')
            self.assertFalse(canvas.images)

    def test_load_before_geometry_and_independent_views(self):
        window=OriginalWorkbench(ROOT)
        self.addCleanup(window.close)
        canvas=window.inspector.canvas
        image=QImage(40,20,QImage.Format.Format_RGB32)
        image.fill(QColor('blue'))
        for view in ('top','front','left'):
            canvas.set_image(view,image,'scale.png')
        canvas.images['top'].width=4
        self.assertNotEqual(canvas.images['left'].width,4)
        canvas.remove_image('front')
        self.assertEqual(set(canvas.images),{'top','left'})
        self.assertFalse(canvas.grab().isNull())

    def test_overlay_rotation_scale_and_order_in_rendered_view(self):
        with tempfile.TemporaryDirectory() as temp:
            window = OriginalWorkbench(ROOT, archive_root=Path(temp))
            self.addCleanup(window.close)
            deck = b'DIM M\n $BODY NX=3,X=0,2,4,R=0,1,0,ELLIP=.5$\nNEXT CASE\n'
            window.load_bytes(deck)
            inspector = window.inspector
            inspector.shape.show()
            inspector.shape_mode.setCurrentIndex(1)
            self.app.processEvents()
            canvas, dialog = inspector.canvas, inspector.image_settings
            dialog.view.setCurrentIndex(dialog.view.findData("left"))
            self.assertFalse(dialog.enlarge.isEnabled())
            image = QImage(120, 30, QImage.Format.Format_RGB32)
            image.fill(QColor("red"))
            painter = QPainter(image)
            painter.fillRect(60, 0, 60, 30, QColor("blue"))
            painter.end()
            path = Path(temp)/"drawing.png"
            self.assertTrue(image.save(str(path)))
            for view in ("top", "left"):
                canvas.set_image(view, image, str(path))
            top_width = canvas.images["top"].width
            for key, val in dict(horizontal=2, vertical=0, width=2, opacity=100).items():
                dialog.controls[key].setValue(val)
            layer = canvas.images["left"]
            initial_center = (layer.horizontal,layer.vertical)
            rect, datum, scale = canvas.plot_frames()["left"]
            center = datum + QPointF(2, 0)*scale
            original_view = (canvas.zoom, QPointF(canvas.pan))
            def pixel(dx,dy):
                point = (center + QPointF(dx,dy)*scale).toPoint()
                self.assertTrue(rect.contains(point))
                return canvas.grab().toImage().pixelColor(point)
            self.assertNotEqual(pixel(.3,0), QColor("blue"))
            dialog.order.setCurrentIndex(dialog.order.findData(True))
            self.assertEqual(pixel(.3,0), QColor("blue"))
            self.assertNotEqual(pixel(1.12,0), QColor("blue"))
            dialog.enlarge.click()
            self.assertEqual(pixel(1.12,0), QColor("blue"))
            dialog.shrink.click()
            self.assertEqual(layer.width, 2)
            for angle in (37.125, -37.125):
                dialog.controls["angle_deg"].setValue(angle)
                rad = math.radians(angle)
                self.assertEqual(pixel(.8*math.cos(rad),.8*math.sin(rad)), QColor("blue"))
                self.assertEqual(pixel(-.8*math.cos(rad),-.8*math.sin(rad)), QColor("red"))
                self.assertNotEqual(pixel(.8,0), QColor("blue"))
            self.assertEqual((layer.horizontal,layer.vertical), initial_center)
            self.assertEqual(original_view, (canvas.zoom,canvas.pan))
            self.assertEqual((canvas.images["top"].in_front,canvas.images["top"].angle_deg,
                              canvas.images["top"].width),(False,0,top_width))
            settings = Path(temp)/"views.json"
            save_settings(settings, canvas.images)
            restored = load_settings(settings)
            self.assertEqual((restored["left"].in_front,restored["left"].angle_deg,
                              restored["left"].width), (True,-37.125,2))
            dialog.view.setCurrentIndex(dialog.view.findData("top"))
            self.assertFalse(dialog.order.currentData())
            self.assertEqual(dialog.controls["angle_deg"].value(),0)
            self.assertEqual(window.input_bytes(),deck)

    def test_legacy_and_invalid_layer_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            img = QImage(2,2,QImage.Format.Format_RGB32)
            img.fill(QColor("red"))
            self.assertTrue(img.save(str(folder/"ref.png")))
            data = dict(file="ref.png",horizontal=1,vertical=-2,width=3,opacity=.6)
            path = folder/"views.json"
            def write(version, **extra):
                path.write_text(json.dumps({"format":"datcom-underlay/"+version,
                    "views":{"top":{**data,**extra}}}),encoding="utf8")
            write("1")
            layer = load_settings(path)["top"]
            self.assertEqual((layer.in_front,layer.angle_deg,layer.width),(False,0,3))
            for front,angle in ((1,0),("false",0),(True,float("nan")),(True,361),(False,True)):
                with self.subTest(front=front,angle=angle):
                    write("2",in_front=front,angle_deg=angle)
                    with self.assertRaises(ValueError):
                        load_settings(path)
