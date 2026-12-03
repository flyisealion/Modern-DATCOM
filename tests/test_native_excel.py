"""Export/UI contract: observed values, missing states, and all comparison quantities."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from modern_datcom.native_backend import NativeRunResult, parse_native_output
from modern_datcom.native_result_catalog import comparison_quantities, coefficient_records, HEADERS
from modern_datcom.native_result_excel import export_result_excel, RESULT_HEADERS
from modern_datcom.native_quantity_report import quantity_report, control_rows
from modern_datcom.validation.parser import semantic_digest


class ExcelReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def result(self, sample='ex5', variant='windows'):
        output = parse_native_output(ROOT / f'references/validation/{variant}/{sample}.out')
        return NativeRunResult('COMPLETED', 'printed fixture', self.path,
                               {'input_sha256': 'fixture', 'output_sha256': output.source_sha256}, output)

    def read(self, result):
        from openpyxl import load_workbook  # Test reader only; not a runtime dependency.
        path = export_result_excel(result, self.path / 'results.xlsx')
        book = load_workbook(path)
        self.addCleanup(book.close)
        return book

    def test_full_catalog_is_unique_and_contains_every_comparison_family(self):
        catalog = comparison_quantities()
        self.assertEqual(len(catalog), len({q.key for q in catalog}))
        keys = {q.key for q in catalog}
        self.assertTrue({'CD', 'CL', 'CM', 'CN', 'CA', 'XCP', 'CLA', 'CLAD', 'CMAD', 'Q/QINF',
                         'D(EPSLON)/D(ALPHA)', 'C_Y_r', 'C_n_δr', 'C_m_u', 'C_D_β̇',
                         'CHA', 'CHD', 'DCLMAX', 'DCDI', 'X_NP', 'SM', 'CG_RANGE'} <= keys)

    def test_numeric_excel_and_gui_records_match_every_cell_without_mutation(self):
        result = self.result()
        before = semantic_digest(result.output)
        report = quantity_report(result.output)
        book = self.read(result)
        sheet = book['係数一覧']
        self.assertEqual(tuple(c.value for c in sheet[4]), RESULT_HEADERS)
        self.assertEqual(sheet.max_row, len(report) + 4)
        for index, entry in enumerate(report, 5):
            rec = entry.coefficient
            self.assertEqual(sheet.cell(index, 2).value, rec.meaning)
            self.assertEqual(sheet.cell(index, 3).value, rec.datcom_symbol)
            self.assertEqual(sheet.cell(index, 4).value, rec.value if rec.value is not None else rec.display_value)
            if rec.value is not None:
                self.assertEqual(sheet.cell(index, 4).data_type, 'n')
            self.assertEqual(sheet.cell(index, 5).value, rec.unit)
            self.assertEqual(sheet.cell(index, 6).value, rec.display_status)
        self.assertEqual(semantic_digest(result.output), before)
        self.assertEqual(sheet.freeze_panes, 'D5')
        self.assertTrue(sheet.auto_filter.ref)
        self.assertEqual(book['原文出力'].max_row, len(result.output.raw_lines) + 1)

    def test_control_fields_windows_and_linux_and_hinge_blank_not_forward_filled(self):
        for variant in ('windows', 'linux'):
            with self.subTest(variant=variant):
                rows = list(control_rows(self.result(variant=variant).output))
                self.assertEqual(len(rows), 6*7 + 9*6)
                first = {r.key: r.coefficient for r in rows[:7]}
                self.assertEqual(first['CHA'].value, -3.847e-3)
                self.assertEqual(first['CHD'].value, -9.630e-3)
                self.assertEqual(first['CLAD_DEFLECTED'].status, 'no_datcom_method')
                second_cha = [r for r in rows if r.key == 'CHA'][1]
                self.assertEqual(second_cha.coefficient.status, 'blank')
                self.assertIsNone(second_cha.coefficient.value)
                self.assertEqual(len([r for r in rows if r.key == 'DCDI']), 54)
                self.assertTrue(all(r.condition for r in rows))

    def test_asymmetric_yaw_is_not_normal_force_and_roll_keeps_left_right_deflections(self):
        rows = list(control_rows(self.result('ex6').output))
        yaw = [r for r in rows if r.key == 'CN_ASY']
        roll = [r for r in rows if r.key == 'CLROLL']
        self.assertEqual(len(yaw), 45)
        self.assertEqual(len(roll), 5)
        self.assertEqual(yaw[0].coefficient.value, 6.236e-5)
        self.assertEqual(roll[0].coefficient.value, 2.8633e-3)
        self.assertIn('δL=5.0, δR=-2.0', roll[0].condition)
        self.assertNotEqual(yaw[0].coefficient.datcom_symbol, 'CN')

    def test_unavailable_quantities_are_not_synthesized(self):
        rows = quantity_report(self.result('ex3').output)
        for key in ('X_NP', 'SM', 'CG_RANGE', 'C_n_δr', 'C_Y_r'):
            entry = next(r for r in rows if r.key == key)
            self.assertIsNone(entry.coefficient.value)
            self.assertEqual(entry.coefficient.source_line, 0)
            self.assertEqual(entry.kind, 'availability')

    def test_formula_injection_and_url_conversion_disabled(self):
        result = self.result('ex3')
        result.output.tables[0].context['case_id'] = '=1+1'
        result.output.tables[0].context['configuration'] = 'https://example.com'
        book = self.read(result)
        sheet = book['係数一覧']
        self.assertEqual(sheet['J5'].value, '=1+1')
        self.assertEqual(sheet['J5'].data_type, 's')
        self.assertIsNone(sheet['I5'].hyperlink)

    def test_ndm_na_blank_overflow_nonfinite_signed_zero_units(self):
        from modern_datcom.validation.parser import parse_cell
        from dataclasses import asdict
        result = self.result('ex3')
        table = result.output.tables[0]
        fields = ['CD', 'CL', 'CM', 'CN', 'CA', 'XCP']
        for key, token in zip(fields, ['NDM', 'NA', '', '*******', 'NaN', '-0.000']):
            table.rows[0]['values'][key] = asdict(parse_cell(token))
        table.context['derivative_units'] = 'per_radian'
        book = self.read(result)
        sheet = book['係数一覧']
        self.assertEqual([sheet.cell(i, 4).value for i in range(5, 11)], ['NDM', 'NA', '— (blank)', '*******', 'NaN', 0])
        self.assertEqual(sheet.cell(10, 13).value, '-0.000')
        self.assertEqual(sheet.cell(11, 5).value, '1/rad')

    def test_failure_never_overwrites_previous_workbook(self):
        path = self.path / 'results.xlsx'
        path.write_bytes(b'previous file')
        with patch('modern_datcom.native_result_excel.os.replace', side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):
                export_result_excel(self.result(), path)
        self.assertEqual(path.read_bytes(), b'previous file')
        self.assertEqual(list(self.path.glob('*.xlsx')), [path])

    def test_failed_run_rejected(self):
        with self.assertRaises(ValueError):
            export_result_excel(NativeRunResult('CRASH', 'failed', self.path, {}), self.path/'bad.xlsx')
        self.assertFalse((self.path/'bad.xlsx').exists())

    def test_all_22_reference_reports_leave_original_parser_unchanged(self):
        count = 0
        for variant in ('windows', 'linux'):
            for n in range(1, 12):
                result = self.result(f'ex{n}', variant)
                before = semantic_digest(result.output)
                report = quantity_report(result.output)
                observed = [r for r in report if r.kind in ('static', 'dynamic', 'downwash')]
                self.assertEqual(len(observed), sum(len(t.rows)*(len(t.columns)-1) for t in result.output.tables))
                self.assertEqual(semantic_digest(result.output), before)
                count += 1
        self.assertEqual(count, 22)


class ExcelGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from modern_datcom.gui.original_app import OriginalWorkbench
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.w = OriginalWorkbench(ROOT, archive_root=self.path)
        self.addCleanup(self.w.close)
        for name in ('stdout.log', 'stderr.log', 'datcom.out'):
            (self.path/name).write_text('')
        output = parse_native_output(ROOT/'references/validation/windows/ex5.out')
        result = NativeRunResult('COMPLETED', 'test', self.path, {'engine': {}, 'input_sha256': 'fixture',
                                 'output_sha256': output.source_sha256}, output)
        self.w.accept_result(self.w.lifecycle.begin(), result)

    def test_ordered_columns_and_all_quantity_selection_details(self):
        from PySide6.QtCore import Qt
        view = self.w.coefficient_list
        self.assertEqual(tuple(view.grid.horizontalHeaderItem(i).text() for i in range(6)), HEADERS)
        report = self.w.all_quantities
        report.search.setText('静的余裕')
        self.assertEqual(report.proxy.rowCount(), 1)
        report.table.setCurrentIndex(report.proxy.index(0, 0))
        self.assertIn('additional_analysis', self.w.details.toPlainText())
        report.search.setText('ヒンジモーメント')
        self.assertGreater(report.proxy.rowCount(), 1)
        self.assertTrue(self.w.excel_button.isEnabled())
        target = self.w.export_excel_to(self.path/'gui.xlsx')
        self.assertTrue(ZipFile(target).testzip() is None)

    def test_invalidation_clears_every_view_and_blocks_both_exports(self):
        self.w.editor.appendPlainText('input changed')
        self.assertEqual(self.w.all_quantities.model.rowCount(), 0)
        self.assertFalse(self.w.excel_button.isEnabled())
        self.assertFalse(self.w.export_button.isEnabled())
        self.assertEqual(self.w.coefficient_list.grid.rowCount(), 0)
        self.assertEqual(self.w.details.toPlainText(), '')
        with self.assertRaises(ValueError):
            self.w.export_excel_to(self.path/'stale.xlsx')
        self.assertFalse((self.path/'stale.xlsx').exists())


if __name__ == '__main__':
    unittest.main()
