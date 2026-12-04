import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.gui.geometry_browser import BodyStations
from modern_datcom.native_preview import read_cases
from modern_datcom.body_profiles import MARKER, active_profiles, measures, rounded_floor
from modern_datcom.gui.body_profile_editor import ProfileDialog

ROOT=Path(__file__).resolve().parents[1]
DECK=b"DIM M\n $BODY NX=3.,X=0,2,5,R=.2,.5,.1,ELLIP=.8$\nNEXT CASE\n"


class StationEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.w=OriginalWorkbench(ROOT)
        self.addCleanup(self.w.close)
        self.w.load_bytes(DECK)
        self.host=self.w.inspector
        self.browser=self.host.geometry_browser
        self.browser.select_part("body")
        self.editor=self.browser.stations
        self.host.shape.show()
        self.app.processEvents()

    def case(self):
        return read_cases(self.w.editor.toPlainText())[0]

    def test_insert_delete_round_trip_all_columns_and_undo(self):
        deck=DECK.replace(b"ELLIP=.8",b"S=.1,.8,.1,P=1,3,1,ZU=.2,.6,.1,ZL=-.2,-.4,-.1")
        self.w.load_bytes(deck)
        self.editor.selector.setCurrentIndex(1)
        self.editor.add.click()
        self.assertEqual(self.editor.row,2)
        for key,value in dict(X=3.5,R=.3,S=.45,P=2,ZU=.35,ZL=-.25).items():
            self.assertAlmostEqual(self.case().vector("BODY",key)[2],value)
        self.assertEqual(self.case().scalar("BODY","NX"),4)
        self.assertEqual(len(self.editor.data.rings),4)
        self.editor.delete.click()
        self.assertEqual(self.case().scalar("BODY","NX"),3)
        self.assertEqual(self.case().vector("BODY","X")[:3],[0,2,5])
        self.w.editor.undo()
        self.assertEqual(len(self.editor.data.rings),4)
        self.w.editor.undo()
        self.assertEqual(self.w.input_bytes(),deck)

    def test_three_view_drags_explicit_envelope_select_and_insert_at_station(self):
        self.host.shape_mode.setCurrentIndex(1)
        self.app.processEvents()
        view=self.host.canvas
        side=next(f for f in self.editor.frames(view) if f[0]=="left")
        # Click the middle of the second station line, then its upper handle.
        ring=list(self.editor.projected(side))[1][1]
        QTest.mouseClick(view,Qt.LeftButton,pos=ring.boundingRect().center().toPoint())
        self.assertEqual(self.editor.row,1)
        handles=list(self.editor.projected(side))[1][2]
        _,pos,axis=next(h for h in handles if h[0]=="ZU")
        self.drag(view,pos,axis*.3)
        case=self.case()
        self.assertAlmostEqual(case.vector("BODY","ZU")[1],.7,delta=.025)
        self.assertEqual(case.vector("BODY","ZL"),[-.16,-.4,-.08])
        self.assertEqual(case.vector("BODY","R"),[.2,.5,.1])
        self.assertFalse(case.vector("BODY","S"))
        self.w.editor.undo()
        self.assertEqual(self.w.input_bytes(),DECK)
        side=next(f for f in self.editor.frames(view) if f[0]=="left")
        target=side[2]+QPointF(side[3]*3.25,0)
        QTest.mouseDClick(view,Qt.LeftButton,pos=target.toPoint())
        self.assertEqual(len(self.editor.data.rings),4)
        self.assertAlmostEqual(self.case().vector("BODY","X")[2],3.25,delta=.025)

    def drag(self,view,point,delta):
        QTest.mousePress(view,Qt.LeftButton,pos=point.toPoint())
        QTest.mouseMove(view,(point+delta).toPoint())
        QTest.mouseRelease(view,Qt.LeftButton,pos=(point+delta).toPoint())

    def test_rotated_3d_width_handle_native_units_and_escape(self):
        self.w.load_bytes(DECK.replace(b"DIM M",b"DIM FT"))
        self.editor.select(1)
        scene=self.host.model_canvas
        scene.rotate(11,8)
        def handle():
            frame=self.editor.frames(scene)[0]
            return next(h for h in list(self.editor.projected(frame))[1][2] if h[0]=="R")
        key,pos,axis=handle()
        rotation=scene.rotation
        self.drag(scene,pos,axis*.25)
        self.assertAlmostEqual(self.case().vector("BODY","R")[1],.75,delta=.03)
        self.assertEqual(rotation,scene.rotation)
        self.assertFalse(self.case().vector("BODY","ZU"))
        before=self.w.input_bytes()
        key,pos,axis=handle()
        QTest.mousePress(scene,Qt.LeftButton,pos=pos.toPoint())
        QTest.mouseMove(scene,(pos+axis*.15).toPoint())
        QTest.keyClick(scene,Qt.Key_Escape)
        QTest.mouseRelease(scene,Qt.LeftButton,pos=(pos+axis*.15).toPoint())
        self.assertEqual(before,self.w.input_bytes())

    def test_invalid_changes_limits_and_locked_case(self):
        self.editor.select(1)
        self.editor.table.item(0,1).setText("5")
        self.assertEqual(self.w.input_bytes(),DECK)
        self.assertIn("順序",self.browser.note.text())
        self.editor.table.item(2,1).setText("-2")
        self.assertEqual(self.w.input_bytes(),DECK)
        self.editor.delete.click()
        self.assertFalse(self.editor.delete.isEnabled())
        for _ in range(18):
            self.editor.add.click()
        self.assertEqual(self.case().scalar("BODY","NX"),20)
        self.assertFalse(self.editor.add.isEnabled())
        self.w.load_bytes(DECK.replace(b"NEXT CASE",b"SAVE\nNEXT CASE")+b"CASEID NEXT\nNEXT CASE\n")
        self.host.picker.setCurrentIndex(1)
        self.assertIsNone(self.editor.data)

    def test_modal_add_columns_interpolate_and_area_only(self):
        self.w.load_bytes(DECK.replace(b"R=.2,.5,.1",b"S=.2,.5,.1"))
        self.editor.select(1)
        keys=[self.editor.table.item(i,1).data(Qt.UserRole) for i in range(self.editor.table.rowCount())]
        self.assertIn("S",keys)
        self.assertNotIn("R",keys)
        self.editor.table.item(keys.index("S"),1).setText("0.75")
        self.assertEqual(self.case().vector("BODY","S")[1],.75)
        d=BodyStations(self.browser,self.browser.case)
        d.grid.setCurrentCell(1,0)
        d.insert_row()
        self.assertEqual(d.grid.item(2,0).text(),"3.5")
        button=next(b for b in d.findChildren(QPushButton) if "上下端" in b.text())
        button.click()
        self.assertEqual(d.keys,["X","S","ZU","ZL"])
        d.validate()
        self.assertEqual(d.result(),0)  # New columns require explicit entries.
        d.close()

    def test_flat_floor_geometry_projects_save_restore_and_exports_native_only(self):
        self.editor.select(1)
        points=[(0.,.6),(.4,.6),(.5,.5),(.5,-.3),(.4,-.4),(0.,-.4)]
        m=measures(points)
        self.assertAlmostEqual(m["S"],.98)
        self.assertTrue(self.browser.commit({},authored={1:points}))
        self.assertIn(2.,active_profiles(self.case()))
        for key,val in m.items():
            self.assertAlmostEqual(self.case().vector("BODY",key)[1],val,places=6)
        ring=self.editor.data.rings[1]
        self.assertIn((2.,.4,-.4),ring)
        self.assertIn((2.,-.4,-.4),ring)
        with TemporaryDirectory() as folder:
            project=Path(folder)/"model.mdair"
            native=Path(folder)/"model.inp"
            self.w.write_input_file(project)
            self.w.write_input_file(native)
            self.assertIn(MARKER.encode(),project.read_bytes())
            self.assertNotIn(MARKER.encode(),native.read_bytes())
            self.w.load_path(native)
            self.assertFalse(active_profiles(self.case()))
            self.w.load_path(project)
            self.assertEqual(self.editor.data.rings[1],ring)
            self.assertEqual(native.read_bytes(),self.w.input_bytes())

    def test_profile_resize_insert_delete_undo_no_duplicate_body(self):
        self.assertTrue(self.browser.commit({},authored={1:rounded_floor(.5,.4,-.4)}))
        self.editor.select(1)
        self.editor.apply_value("R",.8)
        self.assertAlmostEqual(measures(active_profiles(self.case())[2.])["R"],.8)
        self.editor.apply_value("X",2.25)
        self.assertIn(2.25,active_profiles(self.case()))
        self.editor.add.click()
        x=self.editor.data.columns["X"][self.editor.row]
        self.assertEqual(x,3.625)
        self.assertIn(x,active_profiles(self.case()))
        self.editor.delete.click()
        self.assertNotIn(x,active_profiles(self.case()))
        self.w.editor.undo()
        self.assertIn(x,active_profiles(self.case()))
        self.assertEqual(self.w.input_bytes().count(b"$BODY"),1)

    def test_contour_gui_point_drag_and_flat_floor_template(self):
        d=ProfileDialog(self.browser,[(0.,1.),(.5,0.),(0.,-1.)],"m",2)
        d.template(True)
        d.show()
        self.app.processEvents()
        self.assertEqual(d.points[-1][1],d.points[-2][1])
        old=list(d.points)
        p=d.canvas.pixels()[3]
        self.drag(d.canvas,p,QPointF(9,0))
        self.assertNotEqual(d.points,old)
        d.select(2)
        d.insert_midpoint()
        self.assertEqual(len(d.points),len(old)+1)
        d.remove()
        self.assertEqual(len(d.points),len(old))
        self.assertGreater(measures(d.points)["P"],0)
        d.reject()
