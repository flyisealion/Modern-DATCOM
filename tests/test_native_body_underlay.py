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
from PySide6.QtGui import QColor, QImage, QWheelEvent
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
