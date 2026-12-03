import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QTableWidgetItem
from modern_datcom.gui.geometry_browser import BodyStations
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_preview import read_cases
from modern_datcom.native_geometry_edit import translation_edits

ROOT=Path(__file__).resolve().parents[1]


class GeometryBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.w=OriginalWorkbench(ROOT)
        self.addCleanup(self.w.close)
        self.p=self.w.inspector.geometry_browser

    def test_create_component_from_blank_and_undo(self):
        def fill():
            dialog=QApplication.activeModalWidget()
            for key,value in dict(CHRDR="2",CHRDTP=".5",SSPN="4",SSPNE="3.5").items():
                dialog.findChild(QLineEdit,key).setText(value)
            dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        QTimer.singleShot(0,fill)
        self.p.action.click()
        case=read_cases(self.w.editor.toPlainText())[0]
        self.assertEqual(case.scalar("WGPLNF","CHRDR"),2.)
        self.assertTrue(any(k=="wing" for k,_ in self.w.inspector.model_canvas.faces))
        self.assertTrue(self.w.input_bytes().endswith(b"NEXT CASE\n"))
        self.w.editor.undo()
        self.assertFalse(self.w.input_bytes())

    def test_case_boundary_raw_preservation_and_live_nudge(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        original=self.w.editor.toPlainText()
        self.p.table.selectRow(self.p.keys.index(("WGPLNF","CHRDR")))
        self.p.nudge(1)
        self.assertEqual(self.w.editor.toPlainText(),original.replace("CHRDR=1.16","CHRDR=1.26",1))
        self.assertNotEqual(self.w.lifecycle.state,"RESULT_CURRENT")
        self.w.inspector.picker.setCurrentIndex(1)
        self.assertFalse(self.p.table.isEnabled())
        self.w.editor.undo()
        self.assertEqual(self.w.editor.toPlainText(),original)

    def test_editing_units_and_invalid_dimension(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        inspector=self.w.inspector
        next(a for a in inspector.length_units.options.actions() if a.data()=="m").trigger()
        next(a for a in inspector.angle_units.options.actions() if a.data()=="rad").trigger()
        def edit(key,value):
            self.p.table.item(self.p.keys.index(("WGPLNF",key)),1).setText(value)
        edit("CHRDR","0.6096")
        self.assertAlmostEqual(self.p.case.scalar("WGPLNF","CHRDR"),2)
        edit("SAVSI","0.523598775598299")
        self.assertAlmostEqual(self.p.case.scalar("WGPLNF","SAVSI"),30)
        original=self.w.input_bytes()
        edit("SSPNE","999")
        self.assertEqual(self.w.input_bytes(),original)
        self.assertIn("露出半幅",self.p.note.text())

    def test_body_station_transaction_and_invalid_x(self):
        self.w.load_bytes(b" $BODY NX=4,X(1)=0,1,2,3,R(1)=0,.3,.2,0$\nCASEID FIRST\nNEXT CASE\n")
        self.p.select_part("body")
        dialog=BodyStations(self.p,self.p.case)
        dialog.grid.removeRow(2)
        dialog.grid.setItem(1,0,QTableWidgetItem("4"))
        dialog.validate()
        self.assertIn("昇順",dialog.note.text())
        dialog.grid.item(1,0).setText("2")
        dialog.validate()
        original=self.w.editor.toPlainText()
        self.p.commit(dialog.changes)
        case=self.p.case
        self.assertEqual(case.scalar("BODY","NX"),3)
        self.assertEqual(case.vector("BODY","X"),[0,2,3])
        self.assertEqual(case.vector("BODY","R"),[0,.3,0])
        self.assertTrue(any(k=="body" for k,_ in self.w.inspector.model_canvas.faces))
        self.w.editor.undo()
        self.assertEqual(self.w.editor.toPlainText(),original)

    def test_model_click_selects_visible_component(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        self.w.show()
        self.app.processEvents()
        canvas=self.w.inspector.model_canvas
        pos=next(poly.boundingRect().center().toPoint() for part,poly in reversed(canvas.picked_faces)
                 if part=="body" and poly.boundingRect().width()>4 and poly.boundingRect().height()>4
                 and poly.containsPoint(poly.boundingRect().center().toPoint(),Qt.FillRule.OddEvenFill))
        QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=pos)
        self.assertEqual(self.p.part,"body")

    def test_mesh_styles_render_and_preserve_picking_camera_and_input(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        self.w.show()
        self.app.processEvents()
        host=self.w.inspector
        canvas=host.model_canvas
        canvas.rotate(12,-8)
        canvas.zoom=1.3
        camera=canvas.rotation,canvas.zoom
        deck=self.w.input_bytes()
        revision=self.w.lifecycle.revision
        solid=canvas.grab().toImage()
        faces=canvas.faces
        point=next(pos for part,poly in reversed(canvas.picked_faces) if part=="wing"
                   for pos in [poly.boundingRect().center().toPoint()] if canvas.pick_part(pos)==part)
        images=[solid]
        for style in ("mesh","wire"):
            host.surface_style.setCurrentIndex(host.surface_style.findData(style))
            img=canvas.grab().toImage()
            self.assertTrue(all(img!=previous for previous in images))
            images.append(img)
            self.assertIs(canvas.faces,faces)
            self.assertEqual(canvas.pick_part(point),"wing")
        host.shape_mode.setCurrentIndex(1)
        self.assertFalse(host.surface_style.isHidden())
        host.shape_mode.setCurrentIndex(0)
        self.assertEqual(canvas.surface_style,"wire")
        host.surface_style.setCurrentIndex(0)
        self.assertEqual(canvas.grab().toImage(),solid)
        self.assertEqual((canvas.rotation,canvas.zoom),camera)
        self.assertEqual(self.w.input_bytes(),deck)
        self.assertEqual(self.w.lifecycle.revision,revision)

    def test_cad_views_follow_aircraft_axes_and_resume_free_rotation(self):
        panel=self.w.inspector
        canvas=panel.model_canvas
        self.w.load_path(ROOT/"data/native_backend/aircraft/cessna-172s.inp")
        original=self.w.input_bytes()
        revision=self.w.lifecycle.revision
        canvas.zoom=1.35
        # World directions seen to the right and upwards; near points paint last.
        expected={
            'front': ((0,-1,0),(0,0,1),(-1,0,0)),
            'rear': ((0,1,0),(0,0,1),(1,0,0)),
            'top': ((0,1,0),(-1,0,0),(0,0,1)),
            'bottom': ((0,-1,0),(-1,0,0),(0,0,-1)),
            'left': ((1,0,0),(0,0,1),(0,-1,0)),
            'right': ((-1,0,0),(0,0,1),(0,1,0)),
        }
        for key,frame in expected.items():
            with self.subTest(key=key):
                panel.view_picker.setCurrentIndex(panel.view_picker.findData(key))
                self.assertEqual(tuple(zip(*canvas.camera_axes())),frame)
                self.assertEqual(canvas.zoom,1.35)
                canvas.rotate(12,-4)
                self.assertEqual(panel.view_picker.currentIndex(),-1)
        panel.view_picker.setCurrentIndex(panel.view_picker.findData('right'))
        canvas.fit()
        self.assertEqual(canvas.zoom,1.)
        self.assertEqual(tuple(zip(*canvas.camera_axes())),expected['right'])
        self.assertEqual(self.w.input_bytes(),original)
        self.assertEqual(self.w.lifecycle.revision,revision)

    def test_sheet_renders_live_mesh_at_one_scale_and_opens_clicked_view(self):
        from unittest.mock import patch
        from modern_datcom.gui.shape_3d import VIEW_BASIS
        self.w.load_path(ROOT/"data/native_backend/aircraft/boeing-747-100.inp")
        self.w.show()
        self.app.processEvents()
        panel=self.w.inspector
        scene=panel.model_canvas
        sheet=panel.canvas
        panel.shape_mode.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual({part for part,_ in scene.faces},{'body','wing','tail','vertical'})
        self.assertIs(scene.model,sheet.model)
        with patch.object(scene,'draw_projection',wraps=scene.draw_projection) as draw:
            solid=sheet.grab().toImage()
        self.assertEqual([c.args[1] for c in draw.call_args_list],
                         [VIEW_BASIS[k] for k in ('top','front','left')])
        self.assertEqual(len({c.args[3] for c in draw.call_args_list}),1)
        panel.surface_style.setCurrentIndex(panel.surface_style.findData('mesh'))
        self.assertNotEqual(sheet.grab().toImage(),solid)
        QTest.mouseDClick(sheet,Qt.MouseButton.LeftButton,pos=sheet.panels()['left'].center().toPoint())
        self.assertEqual(panel.shape_views.currentWidget(),scene)
        self.assertEqual(panel.view_picker.currentData(),'left')
        panel.shape_mode.setCurrentIndex(1)
        self.w.editor.clear()
        self.assertFalse(sheet.scene.faces)
        with patch.object(scene,'draw_projection') as draw:
            sheet.grab()
            draw.assert_not_called()

    def test_drag_converts_metres_to_deck_units_and_keeps_unmoved_axes(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        case=self.p.case
        for part,key in (("wing","XW"),("tail","XH"),("vertical","XV")):
            changes=translation_edits(case,part,.3048,0)
            self.assertEqual(list(changes),[("SYNTHS",key)])
            self.assertAlmostEqual(float(changes["SYNTHS",key][0]),case.scalar("SYNTHS",key)+1)
        case=read_cases("DIM CM\n $VFPLNF TYPE=1.$\n $SYNTHS XVF=10.$\nNEXT CASE")[0]
        self.assertEqual(translation_edits(case,"ventral",.02,-.03),
                         {("SYNTHS","XVF"):["12"],("SYNTHS","ZVF"):["-3"]})
        case.inherited=True
        with self.assertRaises(ValueError):
            translation_edits(case,"ventral",.01,0)

    def test_drag_preview_commit_undo_and_escape(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        self.w.show()
        self.app.processEvents()
        host=self.w.inspector
        canvas=host.model_canvas
        original=self.w.input_bytes()
        for part,mode in (("wing","xz"),("body","x")):
            host.drag_mode.setCurrentIndex(host.drag_mode.findData(mode))
            canvas.repaint()
            pos=next(p for name,poly in reversed(canvas.picked_faces) if name==part
                     for p in [poly.boundingRect().center().toPoint()] if canvas.pick_part(p)==part)
            end=pos+QPoint(26,-8)
            QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
            QTest.mouseMove(canvas,end)
            dx,dz=canvas.translation(QPointF(end))
            self.assertEqual(canvas.move_delta,(dx,dz))
            self.assertEqual(original,self.w.input_bytes())
            before=self.p.case
            center=canvas.center
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
            self.assertEqual(canvas.center,center)
            if part=="wing":
                self.assertNotEqual(dz,0)
                for key,delta in (("XW",dx),("ZW",dz)):
                    self.assertAlmostEqual(self.p.case.scalar("SYNTHS",key),before.scalar("SYNTHS",key)+delta/.3048)
            else:
                self.assertEqual(dz,0.)
                for old,new in zip(before.vector("BODY","X"),self.p.case.vector("BODY","X")):
                    self.assertAlmostEqual(new-old,dx/.3048)
                self.assertEqual(before.vector("BODY","R"),self.p.case.vector("BODY","R"))
                self.assertEqual(self.w.input_bytes().count(b" $BODY"),original.count(b" $BODY"))
            self.assertEqual(self.w.lifecycle.state,"RESULT_STALE")
            self.w.editor.undo()
            self.assertEqual(self.w.input_bytes(),original)
            canvas.repaint()
            QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
            QTest.mouseMove(canvas,end)
            QTest.keyClick(canvas,Qt.Key.Key_Escape)
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
            self.assertEqual(self.w.input_bytes(),original)

    def test_projected_motion_follows_pointer_after_rotation_and_zoom(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        canvas=self.w.inspector.model_canvas
        canvas.set_move_mode("xz")
        canvas.rotate(31,-18)
        canvas.zoom=1.8
        canvas.moving_part="wing"
        canvas.press_pos=QPointF(70,100)
        a,_,b=canvas.camera_axes()
        scale=canvas.view_scale()
        # A known physical move projected through this view must invert to
        # that same physical move, including the sign of vertical motion.
        offset=QPointF((a[0]*.13+b[0]*.08)*scale,-(a[1]*.13+b[1]*.08)*scale)
        dx,dz=canvas.translation(canvas.press_pos+offset)
        self.assertAlmostEqual(dx,.13)
        self.assertAlmostEqual(dz,.08)
