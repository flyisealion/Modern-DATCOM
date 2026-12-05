"""Edit, pick and move original DATCOM propulsion cards in the aircraft shape window."""
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QLineEdit
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_geometry_edit import translation_edits
from modern_datcom.native_preview import read_cases
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native

ROOT = Path(__file__).resolve().parents[1]
PROP = " $PROPWR NENGSP=2., PHALOC=-1., PHVLOC=1., PRPRAD=.5, YP=3., NOPBPE=3.$"
JET = " $JETPWR NENGSJ=2., JELLOC=3., JIALOC=2., JEALOC=4., JEVLOC=1.,\n  JERAD=.5, JINLTA=.8, THSTCJ=.1$"


class PropulsionEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w = OriginalWorkbench(ROOT, archive_root=Path(temp.name))
        self.addCleanup(self.w.close)
        self.host = self.w.inspector
        self.b = self.host.geometry_browser
        self.w.show()
        self.app.processEvents()

    def load(self,text):
        self.w.load_bytes(text.encode("ascii"),"engine.inp")

    def edit(self,key,value):
        self.b.table.item(self.b.keys.index((self.b.power_group,key)),1).setText(value)

    def dialog(self,entries,accept=True):
        errors=[]
        def submit():
            dlg=QApplication.activeModalWidget()
            try:
                for key,value in entries.items():
                    dlg.findChild(QLineEdit,key).setText(value)
                if accept:
                    dlg.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
                    self.assertEqual(dlg.result(),QDialog.DialogCode.Accepted)
                else:
                    dlg.reject()
            except BaseException as exc:
                errors.append(exc)
                dlg.reject()
        QTimer.singleShot(0,submit)
        self.b.action.click()
        if errors:
            raise errors[0]

    def test_add_switch_edit_reopen_and_undo(self):
        self.load("DIM M\nCASEID geometry\nNEXT CASE\n")
        self.b.select_part("propeller")
        original=self.w.input_bytes()
        self.dialog({"PHALOC":".4","PRPRAD":"1.2"},False)
        self.assertEqual(original,self.w.input_bytes())
        self.dialog({"PHALOC":".4","PRPRAD":"1.2","NOPBPE":"3"})
        self.assertTrue(self.b.present)
        self.assertEqual(self.b.power_group,"PROPWR")
        self.assertTrue(self.host.propulsion.geometry)
        self.edit("PHVLOC",".24")
        self.assertEqual(self.b.case.scalar("PROPWR","PHVLOC"),.24)
        prop_deck=self.w.input_bytes()
        self.b.select_part("jet")
        self.assertIn("切替",self.b.action.text())
        self.dialog({"JEALOC":"3","JIALOC":"1","JINLTA":"1.25","JERAD":".6"})
        jet_deck=self.w.input_bytes()
        self.assertEqual(self.b.power_group,"JETPWR")
        self.assertIn("jet", {p for p,_ in self.host.model_canvas.faces})
        self.w.editor.undo()
        self.assertEqual(self.w.input_bytes(),prop_deck)
        self.w.load_bytes(jet_deck,"reopen.inp")
        self.assertEqual(self.b.power_group,"JETPWR")
        self.assertEqual(self.b.case.scalar("JETPWR","JINLTA"),1.25)
        self.b.select_part("propeller")
        self.dialog({})
        self.assertEqual(self.b.power_group,"PROPWR")
        self.assertEqual(self.b.case.scalar("PROPWR","PRPRAD"),1.2)

    def test_geometry_table_units_advanced_fields_and_validation(self):
        self.load("DIM FT\n"+JET+"\nNEXT CASE\n")
        self.b.select_part("jet")
        next(a for a in self.host.length_units.options.actions() if a.data()=="m").trigger()
        self.edit("JINLTA","1")
        self.assertAlmostEqual(self.b.case.scalar("JETPWR","JINLTA"),1/.3048**2,places=5)
        before=self.w.input_bytes()
        self.edit("JERAD","-1")
        self.assertEqual(before,self.w.input_bytes())
        self.assertIn("JERAD",self.b.note.text())
        self.b.airfoil.click()
        cards=self.host.cards_dialog
        self.assertEqual(cards.group_name(),"JETPWR")
        self.assertEqual(cards.case.scalar("JETPWR","THSTCJ"),.1)
        cards.close()

    def test_inherited_overrides_only_update_selected_case(self):
        self.load("DIM M\n"+JET+"\nSAVE\nNEXT CASE\nCASEID successor\nNEXT CASE\n")
        original=self.w.input_bytes()
        self.host.picker.setCurrentIndex(1)
        self.b.select_part("jet")
        self.assertTrue(self.b.present)
        self.assertIn("継承",self.b.note.text())
        self.b.translate("jet",2.,-.4)
        cases=self.host.cases
        self.assertEqual(cases[0].scalar("JETPWR","JIALOC"),2)
        self.assertEqual(cases[1].scalar("JETPWR","JIALOC"),4)
        self.assertEqual(cases[1].scalar("JETPWR","JEALOC"),6)
        self.assertEqual(cases[1].scalar("JETPWR","JEVLOC"),.6)
        self.assertIsNone(cases[1].scalar("JETPWR","JERAD"))
        self.assertEqual(self.b.effective_case.scalar("JETPWR","JERAD"),.5)
        self.w.editor.undo()
        self.assertEqual(original,self.w.input_bytes())

    def test_drag_both_sides_and_line_only_propeller(self):
        for prop,text in (("propeller",PROP),("jet",JET)):
            self.load("DIM M\n"+text+"\nNEXT CASE\n")
            host=self.host
            canvas=host.model_canvas
            host.show_shape()
            host.open_projection("front")
            host.drag_mode.setCurrentIndex(host.drag_mode.findData("y"))
            for side in (-1,1):
                with self.subTest(part=prop,side=side):
                    self.app.processEvents()
                    canvas.repaint()
                    pos=next(pos for name,polygon in reversed(canvas.picked_faces)
                        if name==prop and canvas.hit_sides.get(id(polygon))==side
                        for pos in [polygon.boundingRect().center().toPoint()]
                        if canvas.pick_part(pos)==prop and canvas.hit_sides[id(canvas.hit_at(pos)[1])]==side)
                    key="YP" if prop=="propeller" else "JELLOC"
                    group=self.b.power_group
                    orig=self.w.input_bytes()
                    end=pos+QPoint(12*side,0)
                    QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
                    self.assertEqual(self.b.part,prop)
                    QTest.mouseMove(canvas,end)
                    dy=canvas.move_lateral
                    self.assertGreater(abs(dy),0.)
                    self.assertEqual(self.w.input_bytes(),orig)
                    QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
                    self.assertAlmostEqual(self.b.case.scalar(group,key),3.+dy,places=6)
                    self.w.editor.undo()
                    self.assertEqual(self.w.input_bytes(),orig)

    def test_jet_rigid_translation_and_crossing_gate(self):
        case=read_cases("DIM CM\n"+JET+"\nNEXT CASE\n")[0]
        updates=translation_edits(case,"jet",.03,.02)
        self.assertEqual({k[1]:float(v[0]) for k,v in updates.items()},
                         {"JIALOC":5.,"JEALOC":7.,"JEVLOC":3.})
        with self.assertRaises(ValueError):
            translation_edits(case,"jet",0.,0.,-.04)
        single=read_cases("DIM M\n $PROPWR NENGSP=1., PHALOC=0., PHVLOC=0., PRPRAD=1.$\nNEXT CASE")[0]
        self.assertEqual(float(translation_edits(single,"propeller",0.,0.,-.2)["PROPWR","YP"][0]),-.2)

    def test_original_engine_accepts_edited_powered_case(self):
        self.w.load_path(ROOT/"references/validation/windows/ex3.inp")
        self.host.picker.setCurrentIndex(3)
        self.b.select_part("propeller")
        self.edit("PHALOC","0.09")
        self.assertEqual(self.b.case.scalar("PROPWR","PHALOC"),.09)
        engine=NativeEngine.bundled(ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            result=run_native(NativeRunRequest(self.w.input_bytes(),engine,input_name="edited.inp"),Path(tmp))
            self.assertEqual(result.status,"COMPLETED")
            self.assertTrue(result.output.tables)
