import math
from pathlib import Path
import tempfile
import unittest
from dataclasses import replace

from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.control_surface import write_surface, suggested_surface
from modern_datcom.native_preview import read_cases
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_quantity_report import quantity_report
from modern_datcom.native_wing_control_analysis import matches

ROOT=Path(__file__).resolve().parents[1]
CLEAN=CLEAN_DECK
AIRFOIL={"PHETE":.14,"PHETEP":.15}


def wing_cases():
    case=read_cases(CLEAN)[0]
    flap=replace(suggested_surface(case,"flap"),angles=((0.,0.),(10.,10.)))
    deck,_=write_surface(CLEAN,0,flap,AIRFOIL)
    aileron=replace(suggested_surface(case,"aileron"),angles=((-10.,5.),(5.,-10.),(0.,0.)))
    return write_surface(deck,0,aileron,AIRFOIL)[0]


class AutomaticControls(unittest.TestCase):
    def test_complete_configuration_binding(self):
        deck=wing_cases()
        clean,flap,ail=read_cases(deck)
        self.assertTrue(matches(flap,clean))
        self.assertTrue(matches(ail,clean))
        other=read_cases(CLEAN.replace("XCG=8.,","XCG=8.5,"))[0]
        self.assertFalse(matches(flap,other))
        for replacement in ("MACH(1)=0.1900000","MACH(1)=0.0000000"):
            other=read_cases(CLEAN.replace("MACH(1)=0.16",replacement))[0]
            self.assertFalse(matches(flap,other))

    def test_one_press_native_controls_without_csv(self):
        deck=wing_cases().encode("ascii")
        engine=NativeEngine.bundled(ROOT)
        with tempfile.TemporaryDirectory() as d:
            result=run_native(NativeRunRequest(deck,engine,fixed_stick=True,automatic_controls=True),Path(d))
            self.assertTrue(result.successful,result.reason)
            r=result.metadata["fixed_stick"]
            self.assertEqual(r["skipped"],[])
            self.assertEqual(r["observer_output_sha256"],r["output_sha256"])
            self.assertNotIn("polar_sha256",r)
            groups=r["tables"]
            clean=groups[0]
            flap=[t for t in groups if t.get("control_kind")=="flap"]
            ail=[t for t in groups if t.get("control_kind")=="aileron"]
            self.assertEqual([t["left_deg"] for t in flap],[0.,10.])
            self.assertEqual([(t["left_deg"],t["right_deg"]) for t in ail],[(-10.,5.),(5.,-10.),(0.,0.)])
            for neu in (flap[0],ail[-1]):
                self.assertEqual([(p["fixed_cm"],p["fixed_cn"]) for p in neu["points"]],
                                 [(p["fixed_cm"],p["fixed_cn"]) for p in clean["points"]])
            rows=quantity_report(result.output,r)
            self.assertEqual({row.key for row in rows if row.analysis_trace},
                             {"X_NP","SM","CN","CM","CL","CD","CA","BASE_Y","BASE_ℓ","BASE_n"})
            for t in (flap[1],ail[0],ail[1]):
                for p in t["points"]:
                    tr=p["control_terms"]
                    self.assertEqual(p["fixed_cm"],tr["datcom_cm"]+(tr["avl_held"]["cm"]-tr["avl_clean"]["cm"]))
                    self.assertTrue(math.isfinite(p["x_np"]))
                    self.assertTrue((result.archive/t["archive"]/tr["avl_held"]["file"]).is_file())
            self.assertGreater(flap[1]["points"][0]["fixed_cn"],flap[0]["points"][0]["fixed_cn"])
            for a,b in zip(ail[0]["points"],ail[1]["points"]):
                # Swapping left/right on a symmetric aircraft at zero sideslip preserves longitudinal loads.
                self.assertAlmostEqual(a["fixed_cn"],b["fixed_cn"],places=9)
                self.assertAlmostEqual(a["fixed_cm"],b["fixed_cm"],places=9)
                for field in ("fixed_cy","fixed_roll","fixed_yaw"):
                    self.assertAlmostEqual(a[field],-b[field],places=9)
            p = ail[0]["points"][0]
            self.assertNotEqual(p["fixed_roll"],0.)
            self.assertEqual(clean["points"][0]["fixed_yaw"],0.)
            for held,baseline in zip(flap[1]["points"],clean["points"]):
                trace = held["control_terms"]
                for key in ("cl","cd","ca"):
                    self.assertAlmostEqual(held["fixed_"+key],baseline["fixed_"+key]+
                        (trace["avl_held"][key]-trace["avl_clean"][key]))

    def test_missing_tail_fails_without_borrowing_another_aircraft(self):
        full,flap,_=wing_cases().split("NEXT CASE")[:3]
        incompatible=(full.replace("XCG=8.,","XCG=8.5,")+"NEXT CASE"+flap+"NEXT CASE\n").encode("ascii")
        with tempfile.TemporaryDirectory() as d:
            result=run_native(NativeRunRequest(incompatible,NativeEngine.bundled(ROOT),
                                                fixed_stick=True,automatic_controls=True),Path(d))
            r=result.metadata["fixed_stick"]
            self.assertEqual(len(r["tables"]),1)
            self.assertIn("全機基準",r["skipped"][-1]["reason"])
