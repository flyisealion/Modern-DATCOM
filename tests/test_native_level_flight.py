import csv
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_cards import insert_card, namelist_card
from modern_datcom.native_level_flight import CASE_HEADER, level_flight_report
from modern_datcom.native_preview import read_cases
from modern_datcom.native_result_excel import export_result_excel
from modern_datcom.native_weight import G0, LBF_N, weight_value

ROOT = Path(__file__).resolve().parents[1]


def cell(value, fmt):
    return {"status":"value", "value":float(format(value, fmt)), "raw":format(value, fmt)}


def table(line, dim, pressure, area, mach=.2):
    context = {"case_id":"REPEAT", "flight_units_raw":dim.upper() + " ...",
               "flight":{"MACH":cell(mach, ".3f"), "PRESSURE":cell(pressure, ".4E"),
                         "SREF":cell(area, ".3f")}}
    return SimpleNamespace(header_line=line, context=context)


class RequiredLiftTests(unittest.TestCase):
    def test_weight_units_and_validation(self):
        self.assertEqual(float(weight_value("600", "kg", "N")), 5883.99)
        self.assertAlmostEqual(float(weight_value("2000", "lbf", "kg")), 907.18474)
        self.assertEqual(float(weight_value("12", "lbm", "lbf")), 12)
        self.assertEqual(weight_value("", "kg", "lbf"), "")
        for invalid in ("nan", "inf", "0", "-1", "1,2"):
            with self.assertRaises(ValueError):
                weight_value(invalid, "N", "kg")

    def test_four_native_unit_systems_and_scaled_effective_area(self):
        for dim, metres, force in (("ft", .3048, LBF_N), ("in", .0254, LBF_N),
                                   ("m", 1, 1), ("cm", .01, 1)):
            with self.subTest(dim=dim):
                pressure_input = 99000 * metres**2 / force
                pressure_print = 99000 if dim == "cm" else pressure_input
                area = 15 / metres**2
                weight = 600 * G0 / force
                deck = (f"DIM {dim.upper()}\n $FLTCON WT={weight}, PINF={pressure_input}, MACH=.2$\n"
                        f" $OPTINS SREF={area}$\n $SYNTHS SCALE=2.$\nNEXT CASE")
                output = SimpleNamespace(tables=[table(2,dim,pressure_print,area)],raw_lines=["",""])
                record, = level_flight_report(deck,output)
                self.assertAlmostEqual(record["sref_m2"], 60)
                self.assertAlmostEqual(record["q_pa"], 2772)
                self.assertAlmostEqual(record["cl_required"], 5883.99/(2772*60))
                self.assertEqual(record["original_cl_printed"], None)

    def test_trim_range_warning_is_not_the_output_routine_reference(self):
        deck = "DIM M\n $FLTCON WT=5000.$\nNEXT CASE"
        raw = [CASE_HEADER, "", "0*** VEHICLE WEIGHT = 5000.00 N.",
               "0*** LEVEL FLIGHT LIFT COEFFICIENT = 1.23450",
               "0*** REQUIRED LIFT COEFFICIENT EXCEEDS RANGE OF TRIM DATA",
               "0*** VEHICLE WEIGHT = 5000.00 N.",
               "0*** LEVEL FLIGHT LIFT COEFFICIENT = 0.27753"]
        output = SimpleNamespace(raw_lines=raw,tables=[table(2,"m",101325,10)])
        record, = level_flight_report(deck, output)
        self.assertEqual(record["original_cl_printed"], "1.23450")

    def test_saved_weight_repeated_title_and_omitted_or_unavailable_inputs(self):
        segment = "CASEID REPEAT\n"
        deck = ("DIM M\n"+segment+" $FLTCON WT=5000.$\nSAVE\nNEXT CASE\n"+segment+
                "NEXT CASE\n"+segment+"NEXT CASE\n"+segment+" $FLTCON WT=3000.$\nNEXT CASE")
        raw = [s for _ in range(4) for s in (CASE_HEADER, "")]
        output = SimpleNamespace(raw_lines=raw, tables=[table(i,"m",100000,10) for i in (2,4,6,8)])
        output.tables[-1].context["flight"]["PRESSURE"] = dict(raw="",value=None,status="blank")
        reports = level_flight_report(deck,output)
        self.assertEqual([f["case_number"] for f in reports], [1,2,4])
        self.assertEqual([f["weight_n"] for f in reports], [5000,5000,3000])
        self.assertIsNone(reports[-1]["cl_required"])
        self.assertIn("静圧", reports[-1]["status"])
        self.assertEqual(level_flight_report("NEXT CASE", output), [])

    def test_two_mach_native_us_prints_and_numeric_exports(self):
        with tempfile.TemporaryDirectory() as folder:
            base = CLEAN_DECK
            card = namelist_card("FLTCON", dict(WT="2000", NMACH="2", MACH=".15,.20", LOOP="2",
                                NALT="1", ALT="0", PINF="2116.22", TINF="518.67"))
            deck = insert_card(base, 0, card)
            run = run_native(NativeRunRequest(deck.encode("ascii"),NativeEngine.bundled(ROOT)),Path(folder))
            self.assertTrue(run.successful)
            records = run.metadata["level_flight"]
            self.assertEqual(len(records), 2)
            for r, mach in zip(records, (.15,.2)):
                expected = 2000 / (.7 * 2116.22 * mach**2 * 174)
                self.assertAlmostEqual(r["cl_required"], expected, places=14)
                self.assertEqual(format(expected, ".5f"), r["original_cl_printed"])
            with (run.archive/"level-flight.csv").open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual([float(r["cl_required"]) for r in csv.DictReader(stream)],
                                 [r["cl_required"] for r in records])
            book = Path(folder)/"result.xlsx"
            export_result_excel(run, book, deck=deck)
            with ZipFile(book) as archive:
                xml = ElementTree.fromstring(archive.read("xl/worksheets/sheet2.xml"))
                for i, r in enumerate(records, 2):
                    value = xml.find(f".//{{*}}c[@r='H{i}']/{{*}}v")
                    self.assertAlmostEqual(float(value.text), r["cl_required"])

    def test_metric_output_uses_input_weight_for_each_mach(self):
        base = CLEAN_DECK.replace("DIM FT", "DIM M").replace("SREF=174.", "SREF=511.")
        card = namelist_card("FLTCON", dict(WT="2500000", LOOP="2", NALT="1", ALT="0",
                             PINF="101325", TINF="288.15", NMACH="2", MACH=".35,.40"))
        with tempfile.TemporaryDirectory() as folder:
            deck = insert_card(base, 0, card)
            run = run_native(NativeRunRequest(deck.encode("ascii"), NativeEngine.bundled(ROOT)), Path(folder))
            records = run.metadata["level_flight"]
            self.assertEqual(len(records), 2)
            for rec, mach, printed in zip(records, (.35, .40), ("2.50470", "8.53018")):
                expected = 2500000 / (.7 * 101325 * mach**2 * 511)
                self.assertAlmostEqual(rec["cl_required"], expected)
                self.assertEqual(rec["weight_n"], 2500000)
                self.assertEqual(rec["original_cl_printed"], printed)
                self.assertIn(printed, run.output.raw_lines[rec["original_output_line"] - 1])

    def test_gui_weight_switch_keeps_load_and_writes_only_selected_case(self):
        app = QApplication.instance() or QApplication([])
        w = OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        text = "DIM M\nCASEID FIRST\n $FLTCON WT=980.665$\nNEXT CASE\nCASEID SECOND\nNEXT CASE\n"
        w.load_bytes(text.encode("ascii"))
        inspector = w.inspector
        inspector.show_cards()
        dialog = inspector.cards_dialog
        dialog.group.setCurrentIndex(dialog.group.findData("FLTCON"))
        item = dialog.table.item(dialog.weight_row, 2)
        self.assertEqual(float(item.text()), 100)
        dialog.weight_unit.setCurrentIndex(dialog.weight_unit.findData("lbf"))
        dialog.preview()
        self.assertIsNone(dialog.pending)
        self.assertEqual(text.strip(), w.editor.toPlainText().strip())
        inspector.picker.setCurrentIndex(1)
        item = dialog.table.item(dialog.weight_row, 2)
        self.assertEqual(item.text(), "")
        item.setText("600")
        dialog.weight_unit.setCurrentIndex(dialog.weight_unit.findData("N"))
        self.assertAlmostEqual(float(item.text()), 5883.99)
        dialog.preview()
        self.assertIsNotNone(dialog.pending)
        dialog.apply()
        first, second = read_cases(w.editor.toPlainText())
        self.assertEqual(first.scalar("FLTCON", "WT"), 980.665)
        self.assertEqual(second.scalar("FLTCON", "WT"), 5883.99)
        dialog.close()
