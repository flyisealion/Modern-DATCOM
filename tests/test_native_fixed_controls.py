"""Hold one control angle fixed throughout each local force/moment derivative."""
import csv
from dataclasses import replace
from io import StringIO
import math
from pathlib import Path
import tempfile
import unittest

from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_fixed_elevator import ElevatorGrid, fixed_columns
from modern_datcom.native_fixed_stick import BWHV, ForceTable
from modern_datcom.native_control_polar import template, supplied_tables
from modern_datcom.native_preview import read_cases

ROOT = Path(__file__).resolve().parents[1]
CARD = """ $SYMFLP
  FTYPE=1.,NDELTA=3.,SPANFI=0.35,SPANFO=4.2,
  CHRDFI=0.7,CHRDFO=0.5,PHETE=0.14,PHETEP=0.15,CB=0.,
  DELTA(1)=-12.,0.,6.$
"""


class DeflectedElevator(unittest.TestCase):
    def setUp(self):
        self.case = read_cases("CASEID TEST\n"+CARD+"NEXT CASE\n")[0]
        self.force = ForceTable(BWHV,"TEST","ft",True,.15,2.,.2,1.8,1.3,12.,
                                tuple((a,-a*.015,a*.07) for a in (0.,2.,5.,8.)))
        self.grid = ElevatorGrid((),((0.,0.),(2.,.1),(5.,.2),(8.,.3)),15.,1.e-30,(
            (-12.,-.1,.05,.004,(.02,.03,.01,-.02)),
            (.009999999776482582,.91,.89,.86,(.11,)*4),
            (6.,.08,-.05,.009,(-.01,.01,.02,.04))))
        self.valid = [True]*4

    def test_signed_rotation_and_zero_deflection(self):
        cols = list(fixed_columns(self.force,self.case,self.grid,self.valid))
        self.assertEqual([c[0] for c in cols],[-12.,0.,6.])
        self.assertEqual(cols[1][2],self.force.points)
        self.assertEqual(cols[1][1],self.grid.columns[1][0])
        for delta,actual,curve,valid,terms in (cols[0],cols[2]):
            self.assertEqual(delta,actual)
            self.assertEqual(valid,self.valid)
            for (a,m,n),(alpha,cm,cn),t in zip(self.force.points,curve,terms):
                self.assertEqual(a,alpha)
                self.assertEqual(cm,m+t["delta_cm"])
                rad=math.radians(a)
                self.assertAlmostEqual(cn,n+t["delta_cl"]*math.cos(rad)+(t["delta_cdi"]+t["delta_cdmin"])*math.sin(rad))

    def test_stall_prefix_and_missing_increment(self):
        cut = replace(self.grid,stall=4.)
        cols = list(fixed_columns(self.force,self.case,cut,self.valid))
        self.assertEqual(cols[0][3],[True,True,False,False])
        self.assertEqual(cols[1][3],self.valid)
        a = self.grid.columns[0]
        missing = replace(self.grid,columns=((*a[:-1],(.01,-self.grid.unused,.05,.03)),*self.grid.columns[1:]))
        cols = list(fixed_columns(self.force,self.case,missing,self.valid))
        self.assertEqual(cols[0][3],[True,False,True,True])

    def test_schedule_and_angle_column_binding(self):
        for grid in (replace(self.grid,columns=self.grid.columns[::-1]),
                     replace(self.grid,alpha_epsilon=self.grid.alpha_epsilon[1:])):
            with self.assertRaises(ValueError):
                list(fixed_columns(self.force,self.case,grid,self.valid))


class ExternalPolar(unittest.TestCase):
    def setUp(self):
        self.report = dict(input_sha256="abc",tables=[dict(source="Original HEADR",control="操舵中立",
            table=3,case_id="AIRCRAFT",heading=BWHV,mach=.15,unit="m",xcg=1.,zcg=.5,cbarr=2.,
            sref=10.,gross_mac=1.5,points=[{"alpha":a} for a in (0.,2.,5.,8.)])])
        self.rows=list(csv.DictReader(StringIO(template(self.report).decode("utf-8-sig"))))
        for r in self.rows:
            a=float(r["alpha_deg"])
            r.update(surface="aileron",delta_left_deg="10",delta_right_deg="-10",source="analytic test",
                     cm=str(-.25*a),cn=str(a))

    def encode(self,rows):
        stream=StringIO(newline="")
        w=csv.DictWriter(stream,fieldnames=self.rows[0])
        w.writeheader()
        w.writerows(rows)
        return stream.getvalue().encode("utf-8-sig")

    def test_distinct_fixed_settings_and_source(self):
        second=[dict(r,surface="flap",delta_right_deg="10",cm=str(-.5*float(r["cn"]))) for r in self.rows]
        groups=supplied_tables(self.report,self.encode(self.rows+second))
        self.assertEqual(len(groups),2)
        self.assertEqual([g["points"][0]["x_np"] for g in groups],[1.5,2.])
        self.assertTrue(all(g["origin"]=="外部全機ポーラ" for g in groups))

    def test_reject_mismatch_missing_duplicate_and_sign(self):
        for changes in (dict(input_sha256="old"),dict(zcg="0"),dict(cm=""),dict(delta_right_deg="3"),
                        dict(alpha_deg="2"),dict(cm="nan"),dict(source="")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                supplied_tables(self.report,self.encode([dict(self.rows[0],**changes),*self.rows[1:]]))
        g,=supplied_tables(self.report,self.encode(self.rows[:2]+self.rows[3:]))
        self.assertTrue(all(p["x_np"] is None for p in g["points"]))


@unittest.skipUnless((ROOT/"data/native_backend/runtime/fixed-stick.exe").is_file(),"native runtime")
class NativeDeflections(unittest.TestCase):
    def test_bundled_airframe_at_three_requested_deflections(self):
        # Control geometry for the synthetic regression aircraft.
        base=CLEAN_DECK
        deck=base.replace("NEXT CASE",CARD+"NEXT CASE").encode("ascii")
        with tempfile.TemporaryDirectory() as d:
            result=run_native(NativeRunRequest(deck,NativeEngine.bundled(ROOT),fixed_stick=True),Path(d))
            a=result.metadata["fixed_stick"]
            self.assertEqual(a["output_sha256"],a["observer_output_sha256"])
            self.assertEqual([g["delta_deg"] for g in a["tables"]],[-12.,0.,6.],a["skipped"])
            sample=[g["points"][1] for g in a["tables"]]
            self.assertTrue(all(p["x_np"] is not None for p in sample))
            self.assertNotEqual(sample[0]["sm_percent"],sample[-1]["sm_percent"])
            self.assertEqual(sample[0]["control_stencil"][1]["alpha"],2.)
