from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from modern_datcom.native_backend import parse_native_output
from modern_datcom.native_quantity_report import quantity_report
from modern_datcom.native_result_labels import power_label
from modern_datcom.native_study import matching


class NativePowerResultTests(unittest.TestCase):
    def test_distributed_headers_scope_and_values(self):
        for platform in ("windows", "linux"):
            with self.subTest(platform=platform):
                output = parse_native_output(ROOT / "references/validation" / platform / "ex3.out")
                powered = [t for t in output.tables if t.context.get("power_effect_lines")]
                self.assertEqual([t.kind for t in powered], ["static", "downwash"] * 2)
                for table, key in zip(powered, ("propeller", "propeller", "jet", "jet")):
                    line, = table.context["power_effect_lines"].values()
                    self.assertIn(key.upper() + " POWER EFFECTS INCLUDED", output.raw_lines[line-1])
                for table, expected in zip(powered[::2], ("-0.0203", "0.5862")):
                    row = next(r for r in table.rows if r["values"]["ALPHA"]["value"] == 2)
                    self.assertEqual(row["values"]["CM"]["raw"].strip(), expected)
                self.assertFalse(power_label(output.tables[0].context))
                rows = quantity_report(output)
                for table in powered:
                    report_rows = [r for r in rows if r.context is table.context]
                    self.assertTrue(report_rows)
                    self.assertTrue(all(r.condition == power_label(table.context) for r in report_rows))

    def test_matching_unmarked_vs_powered_pages_and_case_title(self):
        # Same case, configuration and Mach, exactly as for a BUILD pair.
        source = ROOT / "references/validation/windows/ex3.out"
        original = parse_native_output(source)
        table = next(t for t in original.tables if "jet" in t.context.get("power_effect_lines", {}))
        h = table.context["power_effect_lines"]["jet"] - 1
        start = max(i for i in range(h) if "AUTOMATED STABILITY AND CONTROL METHODS" in original.raw_lines[i])
        end = table.rows[-1]["line"]
        header = original.raw_lines[h].strip()
        # PRCSID centers a free-form CASEID differently from FORMAT 1490.
        title = " " * (65 - len(header)//2) + header
        base = [*original.raw_lines[start:h], title, *original.raw_lines[h+2:end]]
        jet = [*original.raw_lines[start:h+1], title, *original.raw_lines[h+2:end]]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "same-condition.out"
            path.write_text("\n".join([" CASEID " + header, *base, *jet, " END OF JOB"]), encoding="ascii")
            output = parse_native_output(path)
        unmarked, powered = output.tables
        self.assertIn("基準表", power_label(unmarked.context))
        self.assertNotIn("power_effect_lines", unmarked.context)
        self.assertIn("ジェット動力込み", power_label(powered.context))
        for anchor in output.tables:
            self.assertIs(matching(SimpleNamespace(output=output), anchor, anchor.context["configuration"]), anchor)
