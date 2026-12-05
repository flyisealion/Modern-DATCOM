from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_fixed_stick import ForceTable, BWHV, estimate
from modern_datcom.native_quantity_report import quantity_report

ROOT = Path(__file__).resolve().parents[1]


class FixedStickMechanics(unittest.TestCase):
    def setUp(self):
        # Nonuniform, Nm-like dimensionless moments about an aft-positive reference.
        self.nodes = tuple((a, .1-.25*(.02*a + .003*a*a), .02*a+.003*a*a)
                           for a in (-2.,0.,2.,5.,8.))
        self.force = ForceTable(BWHV,"case","m",True,.15,2.,.3,2.,1.25,10.,self.nodes)
        self.valid = [True]*5

    def test_reference_units_and_nonuniform_stencils(self):
        for i in (1,2,3,4):
            p=estimate(self.force,i,self.valid)
            self.assertAlmostEqual(p["x_np"],2.5)
            self.assertAlmostEqual(p["sm_percent"],40.)
            self.assertAlmostEqual(p["cn_per_degree"],.02+.006*p["alpha"])
            self.assertAlmostEqual(p["cm_slope_at_root"],0.)
        self.assertEqual(estimate(self.force,1,self.valid)["stencil_indices"],[1,2,3])
        self.assertEqual(estimate(self.force,4,self.valid)["stencil_indices"],[2,3,4])
        metric=replace(self.force,unit="cm",xcg=200.,cbarr=200.,gross_mac=125.)
        self.assertAlmostEqual(estimate(metric,2,self.valid)["x_np"],250.)
        self.assertAlmostEqual(estimate(metric,2,self.valid)["sm_percent"],40.)

    def test_missing_singular_and_negative(self):
        self.assertIsNone(estimate(self.force,0,self.valid)["x_np"])
        valid=list(self.valid); valid[2]=False
        self.assertIsNone(estimate(self.force,3,valid)["x_np"])
        for nodes in (self.nodes[:3],(self.nodes[1],)*4,tuple((a,m,1.) for a,m,n in self.nodes)):
            self.assertIsNone(estimate(replace(self.force,points=nodes),1,self.valid)["x_np"])

    def test_reference_translation(self):
        shifted=replace(self.force,xcg=2.4,points=tuple((a,m+.4*n/2,n) for a,m,n in self.nodes))
        self.assertAlmostEqual(estimate(shifted,2,self.valid)["x_np"],2.5)
        self.assertAlmostEqual(estimate(shifted,2,self.valid)["sm_percent"],8.)


@unittest.skipUnless((ROOT/"data/native_backend/runtime/fixed-stick.exe").is_file(),"native Windows observer")
class FixedStickIntegration(unittest.TestCase):
    def test_full_aircraft_native_and_default(self):
        deck=CLEAN_DECK.encode("ascii")
        engine=NativeEngine.bundled(ROOT)
        with tempfile.TemporaryDirectory() as d:
            req=NativeRunRequest(deck,engine)
            base=run_native(req,Path(d))
            self.assertNotIn("fixed_stick",base.metadata)
            result=run_native(replace(req,fixed_stick=True),Path(d))
            info=result.metadata["fixed_stick"]
            self.assertEqual(info["output_sha256"],base.metadata["output_sha256"])
            self.assertEqual(info["output_sha256"],info["observer_output_sha256"])
            self.assertEqual(len(info["tables"]),1)
            self.assertEqual(info["tables"][0]["heading"],BWHV)
            self.assertGreater(info["available_points"],0)
            rows=quantity_report(result.output,info)
            for key in ("X_NP","SM"):
                computed=[r for r in rows if r.key==key and r.coefficient.value is not None]
                self.assertEqual(len(computed),info["available_points"])
                self.assertTrue(all(r.analysis_trace and not r.coefficient.raw for r in computed))
            self.assertTrue(all(r.coefficient.value is None for r in rows if r.key=="CG_RANGE"))
            # External, even byte-identical, has no authenticated source/companion binding.
            other=run_native(replace(req,engine=NativeEngine.external(engine.executable),fixed_stick=True),Path(d))
            self.assertTrue(other.successful)
            self.assertEqual(other.metadata["fixed_stick"]["tables"],[])
