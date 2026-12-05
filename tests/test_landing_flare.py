import os
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import math
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication
from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.landing_flare import GIVEN, HEIGHTS, MANUAL, PAPER_LANDING, LandingCondition, landing_forward
from modern_datcom.stick_free_cg import PAPER, assess

ROOT=Path(__file__).resolve().parents[1]


def landing(mode=HEIGHTS, **values):
    return LandingCondition(mode,"booklet pp.57–60",True,{**PAPER_LANDING,**values})


class FlareTests(unittest.TestCase):
    def test_equilibrium_p71_in_dimensional_length_and_area(self):
        for mode,root in ((HEIGHTS,23.85720927601602),(GIVEN,23.71702139895517)):
            with self.subTest(mode=mode):
                result=landing_forward(PAPER,landing(mode))
                self.assertAlmostEqual(result.forward,root,10)
                h=result.forward/100
                a=result.trace["alpha_stall_deg"]
                eps=result.trace["ground_downwash_deg"]
                wing=10.8*.94*(-.18+(h-.25)*1.98)
                tail=.85*1.66*.057*(a-eps+.85*(-35))*(3.444-.116-h*.94)
                self.assertAlmostEqual(wing,tail,13)
                self.assertAlmostEqual(result.trace["required_deg_at_limit"],-35.,12)
                self.assertAlmostEqual(result.trace["moment_residual_at_limit"],0.,14)
                self.assertTrue(any(row["cg_percent"]==result.forward for row in result.curve))

    def test_ground_effect_and_tolerance_on_final_width(self):
        assessment=assess(PAPER,landing=landing(),condition="paper",evidence={},reversible=True)
        tr=assessment.intermediates["landing_flare"]["trace"]
        self.assertAlmostEqual(tr["ground_downwash_fraction"],.3504429054917112)
        self.assertAlmostEqual(tr["ground_downwash_deg"],4.628159275666834)
        self.assertAlmostEqual(tr["alpha_stall_deg"],26.1375)
        p=assessment.positions
        self.assertAlmostEqual(p["inner_forward"],24.3447382071)
        self.assertAlmostEqual(p["inner_aft"],31.3094372226)
        inner=p["inner_aft"]-p["inner_forward"]
        self.assertAlmostEqual((p["inner_forward"]-p["forward"])/inner,.07)
        self.assertAlmostEqual((p["aft"]-p["inner_aft"])/inner,.07)
        self.assertAlmostEqual(assessment.stations_m["inner_forward"],.51884053915)
        self.assertAlmostEqual(assessment.stations_m["inner_aft"],.58430870989)

    def test_page_60_table_sign_and_crossing(self):
        result=landing_forward(PAPER,landing(min_cg=23.8,max_cg=30.))
        self.assertAlmostEqual(result.curve[0]["elevator_deg"],-35.05250832,7)
        self.assertLess(result.curve[0]["elevator_deg"],-35)
        self.assertGreater(result.curve[-1]["elevator_deg"],-35)
        for left,right in zip(result.curve,result.curve[1:]):
            self.assertLess(left["cg_percent"],right["cg_percent"])
            self.assertLess(left["elevator_deg"],right["elevator_deg"])

    def test_endpoints_and_no_crossing(self):
        # Exactly representable geometry with a known h=0.25 endpoint.
        v=dict(arm=2,ac=25,clmax=1,cmac=0,qratio=1,ah=1,tau=1,ih=0,
               up_stop=-10,min_cg=25,max_cg=50,alpha=10,epsilon=0)
        for lo,hi in ((25,50),(0,25)):
            r=landing_forward(dict(mac=1,sw=1,sh=1),landing(GIVEN,**{**v,"min_cg":lo,"max_cg":hi}))
            self.assertEqual(r.forward,25)
        for changes in (dict(min_cg=25),dict(max_cg=21)):
            r=landing_forward(PAPER,landing(**changes))
            self.assertIsNone(r.forward)
            self.assertIn("交点",r.reason)
            self.assertTrue(r.curve)

    def test_invalid_and_independent_inputs(self):
        for changes in (dict(up_stop=35),dict(wake_width=0),dict(wing_height=-2),
                        dict(qratio=0),dict(ah=0),dict(min_cg=30,max_cg=15),
                        dict(max_cg=400),dict(aw=None),dict(tau=0),dict(clmax=math.nan)):
            self.assertIsNone(landing_forward(PAPER,landing(**changes)).forward)
        for conf in (LandingCondition(HEIGHTS,"",True,PAPER_LANDING),LandingCondition(HEIGHTS,"test",False,PAPER_LANDING)):
            self.assertIsNone(landing_forward(PAPER,conf).forward)
        self.assertIsNone(landing_forward(PAPER,landing(GIVEN,epsilon=None)).forward)
        self.assertIsNotNone(landing_forward(PAPER,landing(GIVEN,wake_width=None)).forward)
        bad=assess(PAPER,condition="test",reversible=True,evidence={"forward_source":"old"},landing=landing(qratio=0))
        self.assertNotIn("forward",bad.positions)
        self.assertNotIn("inner_forward",bad.positions)
        self.assertIn("aft",bad.positions)
        fwd=assess({k:PAPER[k] for k in ("mac","sw","sh")},condition="",reversible=False,evidence={},landing=landing())
        self.assertEqual(set(fwd.positions),{"forward"})

    def test_confirmed_domain_and_consistent_length_scaling(self):
        a=landing_forward(PAPER,landing())
        g={**PAPER,"mac":PAPER["mac"]*2,"sw":PAPER["sw"]*4,"sh":PAPER["sh"]*4}
        b=landing_forward(g,landing(**{k:PAPER_LANDING[k]*2 for k in ("arm","wake_width","tail_height","wing_height")}))
        self.assertEqual(a.forward,b.forward)
        # Flight-condition q and landing q are independent.
        self.assertEqual(a.forward,landing_forward({**PAPER,"eta":.1,"deps":.9},landing()).forward)


class LandingGUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_switch_modes_clear_old_limit_and_draw_side_band(self):
        w=OriginalWorkbench()
        try:
            w.load_bytes(CLEAN_DECK.encode("ascii"))
            w.show_free_cg()
            d=w.free_cg_window
            for k,val in PAPER.items():
                if not d.edits[k].isReadOnly():d.edits[k].setText(str(val))
            d.source.setText("test only")
            d.condition_note.setText("synthetic")
            d.confirm.setChecked(True)
            self.assertEqual(d.result.positions["forward"],23.8)
            form=d.landing
            form.mode.setCurrentIndex(form.mode.findData(HEIGHTS))
            self.assertNotIn("forward",d.result.positions)
            for k,val in PAPER_LANDING.items():
                form.edits[k].setText(str(val))
            form.source.setText("landing fixture")
            form.confirm.setChecked(True)
            self.assertIn("inner_forward",d.side.marker_pixels(d.side.frame()))
            self.assertTrue(d.flare_curve.report["curve"])
            self.assertIn("required_deg_at_limit",d.trace.toPlainText())
            self.assertFalse(d.flare_curve.grab().isNull())
            form.edits["up_stop"].clear()
            self.assertNotIn("forward",d.result.positions)
            self.assertFalse(d.flare_curve.report["curve"])
            index=d.context.currentIndex()
            manual=next(i for i,(_,_,info) in enumerate(d.options) if not info)
            d.context.setCurrentIndex(manual)
            self.assertFalse(d.result.positions)
            self.assertEqual(form.edits["ih"].text(),"")
            d.context.setCurrentIndex(index)
            self.assertEqual(form.mode.currentData(),HEIGHTS)
            self.assertEqual(form.edits["up_stop"].text(),"")
            form.mode.setCurrentIndex(form.mode.findData(MANUAL))
            self.assertEqual(d.result.positions["forward"],23.8)
            self.assertFalse(d.flare_curve.report)
        finally:
            w.close()
