"""Configuration labels must describe the input for this case and the selected original table."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from modern_datcom.native_backend import parse_native_output
from modern_datcom.native_result_labels import (
    WHOLE, SINGLE, COMBINATION, UNCONFIRMED, case_label, flight_label, result_labels,
)


class ResultLabelsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = ROOT/"references/validation/windows"
        cls.output = parse_native_output(folder/"ex3.out")
        cls.deck = (folder/"ex3.inp").read_text(encoding="ascii")

    def test_build_table_membership_and_kinds(self):
        labels = result_labels(self.output, self.deck)
        self.assertEqual(Counter(label.scope for label in labels[:12]), {SINGLE:4, COMBINATION:6, WHOLE:2})
        self.assertEqual(labels[7].scope, COMBINATION)
        self.assertEqual(labels[10].configuration, "主翼＋胴体＋水平尾翼＋垂直尾翼")
        self.assertEqual(labels[11].scope, WHOLE)
        self.assertIn("吹き下ろし", labels[11].kind)
        self.assertIn("双垂直尾翼", next(l.configuration for l in labels if "双垂直尾翼" in l.configuration and l.scope==WHOLE))

    def test_missing_duplicate_and_different_geometry(self):
        title = self.output.tables[0].context["case_id"]
        block = f"CASEID {title}\n $BODY NX=3$\n $WGPLNF SSPN=1$\nNEXT CASE\n"
        self.assertEqual(result_labels(self.output, block)[4].scope, WHOLE)
        self.assertEqual(result_labels(self.output, block)[10].scope, UNCONFIRMED)
        for deck in ("",block+block):
            self.assertNotIn(WHOLE,[t.scope for t in result_labels(self.output, deck)])
        original = self.output.tables[10].context["configuration"]
        self.assertEqual(original, "WING-BODY-VERTICAL TAIL-HORIZONTAL TAIL CONFIGURATION")

    def test_translates_bundled_titles_and_printed_flight_units(self):
        table = self.output.tables[0]
        self.assertEqual(case_label(table.context["case_id"]), "例題3・ケース1　部品を順に組み合わせた機体")
        self.assertEqual(case_label("DESIGN A"), "DESIGN A")
        self.assertIn("単位長さあたりのレイノルズ数 4.2600E+06 [1/ft]",flight_label(table))
        metric = deepcopy(table)
        metric.context["flight_units_raw"] = "CM    M/SEC     N/CM**2   DEG K   1/ M  CM**2 CM CM CM CM"
        self.assertIn("[1/m]",flight_label(metric))
