"""Geometry and workbench regressions for the PROPWR / JETPWR preview."""
import math
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from modern_datcom.gui.native_cards import NativeCardsDialog
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_preview import read_cases
from modern_datcom.native_propulsion_preview import powered_case, propulsion_preview

ROOT = Path(__file__).resolve().parents[1]
EX3 = ROOT / "references/validation/windows/ex3.inp"
PROP = "NENGSP=1.,PHALOC=1.,PHVLOC=.5,PRPRAD=2.,NOPBPE=3."
JET = "NENGSJ=2.,JELLOC=3.,JEALOC=4.,JEVLOC=1.,JIALOC=2.,JERAD=.5,JINLTA=3.14159265"


def preview(group, assignments, unit="M"):
    cases = read_cases(f"DIM {unit}\n ${group} {assignments}$\nNEXT CASE\n")
    return propulsion_preview(*powered_case(cases, 0))


def faces(result, component):
    return [face for name, face in result.geometry if name == component]


class PropulsionGeometryTests(unittest.TestCase):
    def test_propeller_location_width_pitch_and_axis(self):
        angle = math.radians(20)
        p = preview("PROPWR", PROP + ",YP=.3,AIETLP=20.,BWAPR3=.4,BWAPR6=.3,BWAPR9=.1,BAPR75=30.")
        hub = (1,.3,.5)
        rim = faces(p, "prop_outline")
        self.assertEqual(len(rim), 40)
        for (x,y,z), _ in rim:
            self.assertAlmostEqual(math.dist((x,y,z), hub), 2.)
            self.assertAlmostEqual(-(x-1)*math.cos(angle)+(z-.5)*math.sin(angle), 0.)
        # Positive thrust incidence inclines the top of the swept disk aft.
        self.assertAlmostEqual(rim[10][0][0], 1 + 2*math.sin(angle))
        blade = faces(p,"propeller")
        self.assertEqual(len(blade), 3*4)
        for section, width in zip(blade[:3], (.4,.3,.1)):
            a, b = section[-2:]
            self.assertAlmostEqual(math.dist(a,b), width)
            axial_width = -(a[0]-b[0])*math.cos(angle)+(a[2]-b[2])*math.sin(angle)
            self.assertAlmostEqual(abs(axial_width), width*math.sin(math.radians(30)))

    def test_blades_without_width_and_performance_edits(self):
        base = preview("PROPWR",PROP)
        self.assertEqual(len(faces(base,"prop_outline")), 43)
        self.assertFalse(faces(base,"propeller"))
        self.assertEqual(base.geometry, preview("PROPWR",PROP+",THSTCP=.17,ENGFCT=70.").geometry)
        self.assertEqual(len(faces(preview("PROPWR", PROP.split(",NOPBPE")[0]), "prop_outline")), 40)

    def test_jet_equal_area_tilt_and_guide(self):
        p = preview("JETPWR", JET + ",AIETLJ=10.,JEANGL=15.")
        self.assertEqual(len(faces(p,"jet")), 80)
        guides = faces(p,"jet_guide")
        self.assertEqual(len(guides), 6)
        for i, y in ((0,-3.),(3,3.)):
            inlet, outlet = guides[i]
            self.assertEqual(outlet, (4.,y,1.))
            self.assertAlmostEqual(inlet[2], 1+2*math.tan(math.radians(10)))
            ring = faces(p,"jet_rim")[0 if i == 0 else 80][0]
            self.assertAlmostEqual(math.dist(inlet,ring),1.)
            a,b = guides[i+1]
            self.assertAlmostEqual(math.dist(a,b), .5/math.cos(math.radians(15)))

    def test_unit_scaling_including_inlet_area(self):
        for unit,scale in (("M",1.),("FT",.3048),("IN",.0254),("CM",.01)):
            with self.subTest(unit=unit):
                p=preview("JETPWR",JET,unit)
                i,o = faces(p,"jet_guide")[0]
                self.assertAlmostEqual(i[0],2.*scale)
                self.assertAlmostEqual(o[1],-3.*scale)
                self.assertAlmostEqual(math.dist(i,faces(p,"jet_rim")[0][0]),scale)
                self.assertAlmostEqual(math.dist(o,faces(p,"jet_rim")[40][0]),.5*scale)

    def test_partial_invalid_and_twin_geometry(self):
        for assignments in (PROP.replace("PRPRAD=2.","PRPRAD=-2."), PROP.replace("NENGSP=1.","NENGSP=2."),
                            PROP.replace("PHALOC=1.","PHALOC=1E999")):
            result=preview("PROPWR",assignments)
            self.assertFalse(result.geometry)
            self.assertIn("未描画", result.notices[0])
        partial=preview("JETPWR", "NENGSJ=1.,JEALOC=1.,JEVLOC=0.,JERAD=.5")
        self.assertEqual(len(faces(partial,"jet_rim")),40)
        self.assertFalse(faces(partial,"jet"))
        twin=preview("PROPWR",PROP.replace("NENGSP=1.","NENGSP=2.")+",YP=4.")
        hubs = {face[0][1] for face in faces(twin,"prop_outline") if face[0][0]==1. and face[0][2]==.5
                and abs(face[0][1])==4.}
        self.assertEqual(hubs,{-4.,4.})

    def test_case_inheritance_and_power_selection(self):
        cases = read_cases(EX3.read_text())
        saved = [list(c.fields) for c in cases]
        self.assertIsNone(powered_case(cases,2)[1])
        for idx,group in ((3,"PROPWR"),(4,"JETPWR")):
            effective, selected = powered_case(cases,idx)
            self.assertEqual(selected,group)
            self.assertEqual(effective.scalar("BODY","NX"),cases[0].scalar("BODY","NX"))
            self.assertTrue(propulsion_preview(effective, selected).geometry)
        self.assertEqual(saved,[c.fields for c in cases])
        mixed = read_cases(f" $JETPWR {JET}$\n $PROPWR {PROP}$\nSAVE\nNEXT CASE\nCASEID powered\nNEXT CASE\nCASEID clear\nNEXT CASE\n")
        self.assertEqual([powered_case(mixed,i)[1] for i in range(3)], ["PROPWR","PROPWR",None])


class PropulsionWorkbenchTests(unittest.TestCase):
    def test_card_edit_updates_shared_scene_and_solid_mesh_wire(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as temp:
            w = OriginalWorkbench(ROOT,archive_root=Path(temp))
            try:
                w.load_path(EX3)
                gui = w.inspector
                gui.picker.setCurrentIndex(3)
                dlg = NativeCardsDialog(gui)
                dlg.group.setCurrentIndex(dlg.group.findData("PROPWR"))
                row = next(i for i in range(dlg.table.rowCount()) if dlg.table.item(i,0).text()=="PRPRAD")
                self.assertAlmostEqual(math.dist(*faces(gui.propulsion,"prop_outline")[-1]),.4*.3048)
                dlg.table.item(row,2).setText("0.8")
                dlg.preview()
                self.assertTrue(dlg.apply_button.isEnabled(),dlg.message.text())
                dlg.apply()
                app.processEvents()
                self.assertAlmostEqual(math.dist(*faces(gui.propulsion,"prop_outline")[-1]),.8*.3048)
                self.assertIs(gui.canvas.scene,gui.model_canvas)
                for style in ("solid","mesh","wire"):
                    gui.model_canvas.set_surface_style(style)
                    self.assertFalse(gui.model_canvas.grab().isNull())
                    self.assertFalse(gui.canvas.grab().isNull())
                gui.picker.setCurrentIndex(4)
                self.assertTrue(faces(gui.propulsion,"jet"))
                gui.picker.setCurrentIndex(0)
                self.assertFalse(gui.propulsion.geometry)
                self.assertNotIn("jet",[name for name,_ in gui.model_canvas.faces])
            finally:
                w.close()
                app.processEvents()
