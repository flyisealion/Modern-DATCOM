"""Regression cases for setup feedback and condition-safe design comparisons."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from modern_datcom.native_backend import parse_native_output
from modern_datcom.native_preview import read_cases
from modern_datcom.native_study import BW,BWH,BWHV,changed_reference_scale,check_deck,context_label,full_heading,matching,measurement,edit_summary
from modern_datcom.native_flight_input import plan_flight_input


class StudentStudies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=ROOT/"references/validation/windows/ex3.inp"
        cls.deck=source.read_text(encoding="ascii")
        cls.result=SimpleNamespace(output=parse_native_output(source.with_suffix(".out")))

    def test_exact_configuration_and_matching_conditions(self):
        anchor=self.result.output.tables[0]
        self.assertEqual(full_heading(self.deck,anchor.context["case_id"]),BWHV)
        table=matching(self.result,anchor,BWH)
        self.assertIn("水平尾翼",context_label(table))
        self.assertEqual(table.context["flight"]["XCG"]["value"],2.6)
        self.assertNotEqual(table.header_line,matching(self.result,anchor,BW).header_line)
        self.assertIsNone(full_heading(self.deck,"missing"))
        changed=deepcopy(anchor)
        changed.context["flight"]["REYNOLDS_PER_LENGTH"]["raw"]="1.0E+05"
        with self.assertRaises(ValueError):
            matching(self.result,changed,BWH)

    def test_ambiguous_missing_and_inherited_never_fall_back(self):
        a=self.result.output.tables[0]
        t=matching(self.result,a,BWHV)
        for tables in ([a],[t,t]):
            with self.assertRaises(ValueError):
                matching(SimpleNamespace(output=SimpleNamespace(tables=tables)),a,BWHV)
        title=read_cases(self.deck)[1].title
        self.assertIsNone(full_heading(self.deck,title))

    def test_changed_cg_compares_but_changed_reference_scale_is_identified(self):
        table = self.result.output.tables[0]
        other = deepcopy(table)
        other.context["flight"]["XCG"]["raw"] = "2.700"
        self.assertEqual(changed_reference_scale(table, other), "")
        other.context["flight"]["SREF"]["raw"] = "3.000"
        self.assertIn("SREF", changed_reference_scale(table, other))

    def test_body_station_repairs_and_legal_other_input_paths(self):
        d=" $BODY NX=3, X(1)=0,1,2, R(1)=0,.2$\nNEXT CASE\n"
        self.assertTrue(any(f.blocking and f.target=="body" for f in check_deck(d)))
        self.assertFalse(any(f.blocking for f in check_deck(d.replace(".2$",".2,.1$"))))
        for folder in ("windows","linux"):
            for path in (ROOT/"references/validation"/folder).glob("*"):
                if path.suffix.lower()==".inp":
                    with self.subTest(path=path):
                        self.assertFalse(any(f.blocking for f in check_deck(path.read_text("ascii"))))

    def test_dimension_endpoints_are_projections_in_model_metres(self):
        m=read_cases(self.deck)[0].preview()
        for key,length in (("wing.span",3.),("wing.semispan",1.5),("wing.exposed_semispan",1.29)):
            a,b,label=measurement(m,key)
            self.assertEqual((a[0],a[2]),(b[0],b[2]))
            self.assertAlmostEqual(b[1]-a[1],length*.3048)
        a,b,label=measurement(m,"reference.xcg")
        self.assertAlmostEqual(b[0]-a[0],2.6*.3048)
        self.assertIsNone(measurement(None,"wing.span"))

    def test_schedule_and_cg_diff(self):
        flight=plan_flight_input(self.deck,0,100,[150,180],"tas",angles=[0,3,6])
        case=read_cases(flight.applied_text(self.deck))[0]
        self.assertEqual(case.scalar("FLTCON","NALPHA"),3)
        self.assertEqual(case.vector("FLTCON","ALSCHD")[:3],[0,3,6])
        self.assertIn("後方へ 30.48 mm",edit_summary(self.deck,self.deck.replace("XCG=2.60","XCG=2.70",1)))

