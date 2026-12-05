from copy import deepcopy
import unittest

from modern_datcom.native_control_cg import cg_ranges
from modern_datcom.native_control_loads import symmetric_reference
from modern_datcom.native_preview import read_cases


class EnvelopeTest(unittest.TestCase):
    def setUp(self):
        self.tables = [dict(table=1,case_id="TEST",mach=.2,unit="ft",xcg=2.,zcg=0.,
                      cbarr=2.,gross_mac=1.,delta_deg=d,
                      points=[dict(alpha=a,fixed_cm=m,fixed_cn=.5,x_np=2.5,cn_per_degree=.1)
                              for a in (0,2,4)]) for d,m in ((-10,.1),(10,-.2))]

    def test_trim_stability_and_source_reference_translation(self):
        before=deepcopy(self.tables)
        rows=cg_ranges(self.tables,10.)
        self.assertEqual(before,self.tables)
        for row in rows:
            self.assertAlmostEqual(row["forward"],1.6)
            self.assertAlmostEqual(row["aft"],2.4)
        self.assertEqual(rows[-1]["angles"],[0,2,4])
        for table in self.tables:
            table["xcg"] += .4
            for point in table["points"]:
                point["fixed_cm"] += .4*point["fixed_cn"]/table["cbarr"]
        self.assertAlmostEqual(cg_ranges(self.tables,10.)[0]["forward"],1.6)

    def test_flight_manual_units_and_no_overlap(self):
        for row in cg_ranges(self.tables,10.,(.57,.68)):
            self.assertAlmostEqual(row["forward"],.57/.3048)
            self.assertAlmostEqual(row["aft"],.68/.3048)
        self.assertEqual(cg_ranges(self.tables,10.,(1.,2.))[-1]["status"],"共通範囲なし")

    def test_incomplete_and_mixed_flight_data(self):
        self.tables[0]["points"][1]["fixed_cn"]=None
        rows=cg_ranges(self.tables,0)
        self.assertIsNone(rows[1]["forward"])
        self.assertIsNone(rows[-1]["aft"])
        self.tables[0]["table"]=2
        self.assertTrue(all(r["status"]=="対象外" for r in cg_ranges(self.tables,0)))

    def test_no_extrapolation_when_normal_force_changes_sign(self):
        self.tables[0]["points"][0]["fixed_cn"]=-.1
        rows=cg_ranges(self.tables,0.)
        self.assertIsNone(rows[0]["forward"])
        self.assertIsNone(rows[-1]["forward"])

    def test_no_common_range_even_when_each_angle_has_a_range(self):
        for table in self.tables:
            table["points"][2]["fixed_cm"] += 1.
        rows=cg_ranges(self.tables,0.)
        self.assertTrue(all(r["forward"] is not None for r in rows[:-1]))
        self.assertEqual(rows[-1]["status"],"共通範囲なし")

    def test_lateral_symmetry_gate(self):
        deck="CASEID T\nNACA-V-4-0012\n $SYNTHS XV=2.,YV=0.$\nNEXT CASE\n"
        self.assertTrue(symmetric_reference(read_cases(deck)[0]))
        for other in (deck.replace("0012","2412"),deck.replace("YV=0.","YV=.2")):
            self.assertFalse(symmetric_reference(read_cases(other)[0]))
