import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.gui.shape_3d import VIEW_BASIS
from modern_datcom.native_result_labels import WHOLE
from modern_datcom.native_preview import read_cases
from modern_datcom.stick_free_cg import (PAPER, assess, component_reference_slopes,
                                        downwash_points, landing_incidence, planform_inputs)

ROOT=Path(__file__).resolve().parents[1]


def compute(**updates):
    return assess({**PAPER,**updates},reversible=True,condition="test",evidence={"forward_source":"p.60"})


class PaperTests(unittest.TestCase):
    def test_independent_reference_and_unrounded_work(self):
        r=compute()
        self.assertAlmostEqual(r.positions["free_np"],32.79696615,7)
        self.assertAlmostEqual(r.positions["aft"],31.79696615,7)
        self.assertAlmostEqual(r.intermediates["fixed_np_percent"],45.5671,3)
        self.assertAlmostEqual(r.intermediates["usable_width_percent"]*1.14,
                               r.positions["aft"]-r.positions["forward"])
        self.assertAlmostEqual(r.stations_m["inner_forward"],.290+.940*.2429104178136718)

    def test_printed_page_61_tolerances(self):
        # Isolate the diagram's two explicitly printed outer endpoints.
        r=compute(reserve=compute().positions["free_np"]-31.7)
        self.assertEqual([round(r.positions[k],1) for k in ("inner_forward","inner_aft")],[24.3,31.2])
        self.assertEqual([round(1000*r.stations_m[k]) for k in ("inner_forward","inner_aft")],[518,583])
        self.assertAlmostEqual(r.intermediates["each_tolerance_percent"]*.940*10,4.56,2)
        self.assertEqual(compute(tolerance=0).positions["inner_forward"],23.8)

    def test_free_elevator_limits_and_missing_assumptions(self):
        self.assertEqual(compute(cha=0).positions["free_np"],compute().intermediates["fixed_np_percent"])
        self.assertEqual(compute(cha=-1.,chd=-1.,tau=1.).positions["free_np"],25.)
        for changes in (dict(chd=0),dict(chd=.1),dict(mac=0),dict(deps=None),dict(cha=float("nan"))):
            self.assertNotIn("aft",compute(**changes).positions)
        r=assess(PAPER,reversible=False,condition="trial",evidence={"forward_source":"report"})
        self.assertEqual(r.positions,{"forward":23.8})

    def test_independent_bounds_and_partial_geometry(self):
        self.assertNotIn("aft",compute(reserve=None).positions)
        self.assertNotIn("inner_aft",compute(forward=65).positions)
        self.assertNotIn("inner_aft",compute(tolerance=-1).positions)
        r=assess(PAPER,reversible=True,condition="trial",evidence={})
        self.assertIn("aft",r.positions)
        self.assertNotIn("forward",r.positions)
        r=compute(lemac=None)
        self.assertIn("inner_forward",r.positions)
        self.assertFalse(r.stations_m)

    def test_same_row_finite_data_only(self):
        table=SimpleNamespace(kind="downwash",context={"case_id":"TEST","flight":{"MACH":{"value":.2}}},
              rows=[{"line":15,"values":{k:{"value":v} for k,v in
                    (("ALPHA",2),("Q/QINF",.8),("D(EPSLON)/D(ALPHA)",None))}}])
        out=SimpleNamespace(tables=[table],source_sha256="test-hash")
        rows=list(downwash_points(out,[SimpleNamespace(scope=WHOLE,configuration="全機")]))
        self.assertEqual(rows[0][1],{"eta":.8})
        self.assertEqual(rows[0][2]["line"],15)
        self.assertFalse(list(downwash_points(out,[SimpleNamespace(scope="部品")])))

    def test_geometry_in_model_datum_and_metres(self):
        card="DIM FT\nCASEID TEST\n $WGPLNF TYPE=1., CHRDR=2., CHRDTP=2., SSPN=5., SAVSI=0., CHSTAT=0.,$\n $SYNTHS XW=4., ALIW=0.,$\nNEXT CASE\n"
        geo=planform_inputs(read_cases(card)[0])
        self.assertAlmostEqual(geo["lemac"],4*.3048)
        self.assertAlmostEqual(geo["mac"],2*.3048)
        self.assertAlmostEqual(geo["sw"],20*.3048**2)
        self.assertNotIn("lemac",planform_inputs(read_cases(card.replace("ALIW=0.","ALIW=3."))[0]))


class SideViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_real_side_mesh_and_invalidation(self):
        w=OriginalWorkbench()
        try:
            w.load_bytes(CLEAN_DECK.encode("ascii"))
            w.show_free_cg()
            d=w.free_cg_window
            self.assertIsNotNone(d.side.frame())
            for k,v in PAPER.items():
                if not d.edits[k].isReadOnly():
                    d.edits[k].setText(str(v))
            d.source.setText("test fixture only")
            d.condition_note.setText("synthetic overlay test")
            d.confirm.setChecked(True)
            self.assertIn("inner_aft",d.result.positions)
            frame=d.side.frame()
            xs=d.side.marker_pixels(frame)
            scene,_,_,scale=frame
            self.assertLess(xs["forward"],xs["inner_forward"])
            self.assertLess(xs["inner_aft"],xs["aft"])
            self.assertAlmostEqual(xs["aft"]-xs["forward"],
               scale*(d.result.stations_m["aft"]-d.result.stations_m["forward"]))
            with patch.object(scene,"draw_projection",wraps=scene.draw_projection) as draw:
                d.side.grab()
                self.assertEqual(draw.call_args.args[1],VIEW_BASIS["left"])
            d.context.setCurrentIndex(d.context.count()-1)
            self.assertFalse(any("資料例" in d.context.itemText(i) for i in range(d.context.count())))
            self.assertIsNone(d.side.frame())
            self.assertFalse(d.result.positions)
            w.editor.clear()
            self.assertFalse(d.result.positions)
            self.assertIsNone(d.side.frame())
        finally:
            w.close()


class InputBindingTests(unittest.TestCase):
    def test_incidence_sign_missing_tail_and_inherited_case(self):
        deck="CASEID ONE\n $WGPLNF TYPE=1.$\n $HTPLNF TYPE=1.$\n $SYNTHS ALIW=2., ALIH=-1.$\nNEXT CASE\n"
        case=read_cases(deck)[0]
        self.assertEqual(landing_incidence(case), {"ih":3.})
        case.inherited=True
        self.assertEqual(landing_incidence(case), {})
        for missing in (" $HTPLNF TYPE=1.$\n", ", ALIH=-1."):
            self.assertEqual(landing_incidence(read_cases(deck.replace(missing,""))[0]), {})

    def test_only_matching_isolated_surfaces_and_units(self):
        from math import pi
        cell=lambda v: {"status":"value","value":v,"raw":str(v)}
        context=dict(case_id="X",flight={"MACH":cell(.2),"SREF":cell(20)},
                     flight_units_raw="FT FEET", derivative_units="per_radian")
        def table(part,slope,**fields):
            return SimpleNamespace(kind="static",header_line=7,context={**context,"configuration":part+" CONFIGURATION",**fields},
                rows=[{"line":11,"values":{"ALPHA":cell(0.), "CLA":cell(slope)}}])
        tail=table("HORIZONTAL TAIL",3.)
        all_tables=[table("WING ALONE",5.),tail,table("WING-BODY",2.),
                    table("HORIZONTAL TAIL",1.,case_id="other"),
                    table("HORIZONTAL TAIL",1.,power_effect_lines={"jet":18})]
        output=SimpleNamespace(tables=all_tables,raw_lines=[])
        target=SimpleNamespace(header_line=17,context=context)
        areas={"sw":20*.3048**2,"sh":5*.3048**2}
        vals, sources=component_reference_slopes(output,target,areas)
        self.assertAlmostEqual(vals["ah"],12*pi/180)
        self.assertAlmostEqual(vals["aw"],5*pi/180)
        self.assertEqual(sources["ah"]["table"],2)
        all_tables.append(tail)
        self.assertNotIn("ah",component_reference_slopes(output,target,areas)[0])
        all_tables.pop()
        tail.rows[0]["values"]["CLA"]=dict(raw="NDM",value=None,status="no_datcom_method")
        self.assertNotIn("ah",component_reference_slopes(output,target,areas)[0])
        output.raw_lines=[""]*10+["THE FOLLOWING IS A LIST OF ALL INPUT CARDS FOR THIS CASE"]
        self.assertFalse(component_reference_slopes(output,target,areas)[0])
