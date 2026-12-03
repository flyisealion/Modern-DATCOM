import os
from pathlib import Path
import unittest
from unittest.mock import patch
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QPoint, QTimer
from PySide6.QtGui import QVector3D
from PySide6.QtTest import QTest
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_fields import definition
from modern_datcom.native_preview import naca_card, read_cases
from modern_datcom.native_section_preview import section_coordinates
from modern_datcom.gui.shape_3d import section_faces

ROOT=Path(__file__).resolve().parents[1]


class NativeFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_sample_dictionary(self):
        decks=[p for p in (ROOT/"references/validation").rglob("*") if p.suffix.lower()==".inp"]
        self.assertGreaterEqual(len(decks),22)
        for deck in decks:
            for case in read_cases(deck.read_text(encoding="ascii")):
                for f in case.fields:
                    self.assertNotIn("未登録",definition(f)[1],(deck.name,f.group,f.name))

    def test_naca_designations(self):
        for code, series in (("0012",4),("NACA 2412",4),("23012",5),("16-212",1),("65a004",6),("63-215",6)):
            with self.subTest(code=code):
                self.assertEqual(naca_card("V",code), f"NACA-V-{series}-{code.upper().removeprefix('NACA ')}")
        for bad in ("", "241", "2000", "2012", "00\n12", "2412\nSAVE", "Clark Y"):
            with self.assertRaises(ValueError):
                naca_card("W",bad)

    def test_loft_scales_normalized_coordinates_at_both_ends(self):
        panel = ((0,0,0),(2,5,1),(3,5,1),(2,0,0))
        for code in ("2412","0012","23012","16-212","65A004","63-215"):
            with self.subTest(code=code):
                rows = section_coordinates(ROOT,code)
                vertices = {v for face in section_faces(panel,rows) for v in face}
                xu,zu,xl,zl = max(rows,key=lambda row:row[1]-row[3])
                self.assertIn((2*xu,0,2*zu),vertices)
                self.assertIn((2+xl,5,1+zl),vertices)
                self.assertGreater(zu-zl,0)
                if code=="0012":
                    self.assertAlmostEqual(zu, -zl)
                if code=="2412":
                    self.assertGreater(zu, -zl)

    def test_pending_sections_cannot_restore_old_geometry(self):
        from concurrent.futures import Future
        w = OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        deck = (ROOT/"references/validation/windows/ex3.inp").read_text(encoding="ascii")
        deck = deck.replace("NEXT CASE","NACA-W-4-2412\nNEXT CASE",1)
        pending = Future()
        pending.set_running_or_notify_cancel()
        with patch("modern_datcom.gui.native_views._section_reader.submit",return_value=pending):
            w.load_bytes(deck.encode())
            self.assertIn("2412",w.inspector.profile_jobs)
            w.editor.clear()
            pending.set_result(section_coordinates(ROOT,"2412"))
            w.inspector.poll_profiles()
            self.assertFalse(w.inspector.model_canvas.faces)
            self.assertFalse(w.inspector.profiles)

    def test_airfoil_edits_only_selected_case_and_surface(self):
        w = OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        original = "NACA-W-6-65A004\nNACA-H-4-0010\nSAVE\nNEXT CASE\nCASEID SECOND\nNEXT CASE\n"
        w.load_bytes(original.encode())
        panel = w.inspector
        self.assertEqual(panel.airfoil_number.text(), "65A004")
        panel.airfoil_number.setText("2412")
        panel.airfoil_apply.click()
        edited = original.replace("NACA-W-6-65A004","NACA-W-4-2412")
        self.assertEqual(w.editor.toPlainText(), edited)
        panel.picker.setCurrentIndex(1)
        self.assertEqual(panel.airfoil_number.text(), "")
        self.assertIn("SAVE",panel.airfoil_note.text())
        panel.airfoil_surface.setCurrentIndex(1)
        panel.airfoil_number.setText("0012")
        panel.airfoil_apply.click()
        self.assertEqual(w.editor.toPlainText(), edited.replace("CASEID SECOND\n","CASEID SECOND\nNACA-H-4-0012\n"))
        w.editor.undo()
        self.assertEqual(w.editor.toPlainText(), edited)
        panel.airfoil_number.setText("bad")
        panel.airfoil_apply.click()
        self.assertEqual(w.editor.toPlainText(), edited)
        w.load_bytes(b"NACA-H-4-0012\nNACA-H-4-0015\nNEXT CASE\n")
        self.assertFalse(panel.airfoil_apply.isEnabled())

    def test_edit_in_selected_units(self):
        w=OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        w.load_path(ROOT/"references/validation/windows/ex3.inp")
        inspector=w.inspector
        def edit(group,name,entry):
            row=next(i for i,f in enumerate(inspector.cases[0].fields) if f.group==group and f.name==name)
            def confirm():
                dialog=QApplication.activeModalWidget()
                dialog.setTextValue(entry)
                dialog.accept()
            QTimer.singleShot(0,confirm)
            inspector.edit_assignment(row,2)
        next(a for a in inspector.length_units.options.actions() if a.data()=="m").trigger()
        edit("WGPLNF","CHRDR","0.6096")
        self.assertEqual(inspector.cases[0].scalar("WGPLNF","CHRDR"),2)
        edit("OPTINS","SREF","0.09290304")
        self.assertAlmostEqual(inspector.cases[0].scalar("OPTINS","SREF"),1)
        inspector.angle_units.options.actions()[1].trigger()
        edit("FLTCON","ALSCHD(1)","0,0.17453292519943295")
        self.assertAlmostEqual(inspector.cases[0].vector("FLTCON","ALSCHD")[1],10)

    def test_input_colours_match_actual_geometry_controls_and_survive_edits(self):
        from modern_datcom.gui.native_input_colors import InputKind, input_kind
        from modern_datcom.gui.geometry_browser import BodyStations
        w=OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        w.load_path(ROOT/"references/validation/windows/ex3.inp")
        panel=w.inspector
        original=w.input_bytes()
        def check(group,name,kind):
            row=next(i for i,f in enumerate(panel.cases[0].fields) if (f.group,f.name)==(group,name))
            item=panel.fields.item(row,2)
            self.assertEqual(item.background().color().name(),kind.background)
            self.assertIn(kind.label,item.toolTip())
            return row
        for group,name in [('SYNTHS','XW'),('WGPLNF','TYPE'),('BODY','X(1)')]:
            check(group,name,InputKind.COMPONENT)
        for group,name in [('SYNTHS','XCG'),('OPTINS','SREF'),('FLTCON','MACH(1)'),('WGSCHR','CLALPA(1)')]:
            check(group,name,InputKind.SEPARATE)
        self.assertIs(input_kind('UNLISTED','XW'),InputKind.SEPARATE)
        body=BodyStations(panel,panel.cases[0])
        body.insert_row()
        self.assertEqual(body.grid.item(body.grid.currentRow(),0).background().color().name(),InputKind.COMPONENT.background)
        self.assertEqual(original,w.input_bytes())
        panel.replace_assignment(check('SYNTHS','XW',InputKind.COMPONENT),'2.1')
        self.assertEqual(panel.fields.item(check('SYNTHS','XW',InputKind.COMPONENT),2).text(),'2.1 ft')
        w.editor.undo()
        self.assertEqual(original,w.input_bytes())

    def test_raw_deck_value_colours_follow_utf16_positions_without_editing_text(self):
        from modern_datcom.gui.native_input_colors import InputKind
        w=OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        text="CASEID ✈🚁\n $SYNTHS XW=2.5,XCG=1.2$\nNACA-W-4-2412\nNEXT CASE"
        w.editor.setPlainText(text)
        selections={s.cursor.selectedText():s.format.background().color().name() for s in w.editor.extraSelections()}
        self.assertEqual(selections,{'2.5':InputKind.COMPONENT.background,'1.2':InputKind.SEPARATE.background,
                                     '2412':InputKind.COMPONENT.background})
        self.assertEqual(w.editor.toPlainText(),text)

    def test_shape_tracks_edited_deck_and_camera(self):
        w = OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        w.load_path(ROOT/"references/validation/windows/ex3.inp")
        w.show()
        panel = w.inspector
        canvas = panel.model_canvas
        self.assertIs(canvas.model, panel.canvas.model)
        self.assertEqual({part for part, face in canvas.faces}, {"body", "wing", "tail", "vertical"})
        original = w.input_bytes()
        camera = canvas.rotation
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=QPoint(90, 100))
        QTest.mouseMove(canvas, QPoint(140, 130))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=QPoint(140, 130))
        front = canvas.rotation.rotatedVector(QVector3D(0,0,1))
        self.assertGreater(front.x(),0)
        self.assertLess(front.y(),0)  # screen down
        canvas.reset_view()
        self.assertEqual(camera, canvas.rotation)
        self.assertEqual(w.input_bytes(), original)
        row = next(i for i, f in enumerate(panel.cases[0].fields) if f.group=="WGPLNF" and f.name=="CHRDR")
        wing = [face for part, face in canvas.faces if part=="wing"]
        panel.replace_assignment(row, "1.20")
        self.assertNotEqual(wing, [face for part, face in canvas.faces if part=="wing"])
        w.editor.clear()
        self.assertFalse(canvas.faces)
