import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from modern_datcom.body_profiles import MARKER, RECORD
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_aircraft_examples import AIRCRAFT_DIR
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_cards import decimal_deck, decimal_field
from modern_datcom.native_geometry_edit import literal
from modern_datcom.native_input import namelist
from modern_datcom.native_preview import read_cases


ROOT = Path(__file__).resolve().parents[1]


class DecimalInputTests(unittest.TestCase):
    def test_real_definition_and_array_tokens(self):
        self.assertEqual(decimal_field('fltcon', 'ALSCHD(2)', '-2, 3*0, 1e-3, 5D+00, +1.20'),
                         '-2.0, 3*0.0, 1.0E-3, 5.0, +1.20')
        self.assertEqual(decimal_field('EXPR01', 'CLB(1)', '1'), '1.0')
        for group, field, value in [('WGSCHR', 'CAMBER', '.TRUE.'), ('WGSCHR', 'CAMBER', '1'),
                                    ('SYNTHS', 'UNKNOWN', '7'), ('BODY', 'R', '1+2,,a3,2 3')]:
            self.assertEqual(decimal_field(group, field, value), value)
        self.assertEqual(literal('3D-2'), '3.0E-2')
        self.assertEqual(literal('123456789'), '123456789.0')
        self.assertEqual(float(literal('3000000000')), 3000000000)
        with self.assertRaises(ValueError):
            literal('3123456789')
        self.assertIn('MACH=1.0E-06', namelist('FLTCON', {'MACH': 1e-6}))

    def test_only_namelist_values_change(self):
        deck = ('CASEID YEAR 2026 CHSTAT=0\r\n $WGPLNF TYPE=1,CHSTAT=0$\r\n'
                'NACA-W-4-0012\r\nNEXT CASE\r\n $FLTCON ALSCHD(2)=-2,\r\n'
                '  0,5.,3*1,NALPHA=6$\r\n!MD-BODY-SECTIONS-V1 []\r\nNEXT CASE')
        expected = deck.replace('TYPE=1,CHSTAT=0$', 'TYPE=1.0,CHSTAT=0.0$').replace(
            '(2)=-2,', '(2)=-2.0,').replace('0,5.,3*1,NALPHA=6$', 'ALSCHD(3)=0.0,5.,3*1.0,NALPHA=6.0$')
        self.assertEqual(decimal_deck(deck), expected)
        self.assertEqual(decimal_deck(expected), expected)

    def test_expanding_arrays_in_fixed_width_cards(self):
        values = list(range(20))
        raw = ' $FLTCON NALPHA=20,ALSCHD(1)=' + ','.join(map(str, values)) + '$'
        self.assertLessEqual(len(raw), 80)
        numbered = raw.ljust(80) + '00001234'
        result = decimal_deck(numbered)
        lines = result.splitlines()
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(len(line) <= 80 for line in lines[:-1]))
        self.assertTrue(lines[1].lstrip().startswith('ALSCHD(12)='))
        self.assertEqual(lines[-1][80:], '00001234')
        deck = '\n'.join(line[:80] for line in lines) + '\nNEXT CASE'
        self.assertEqual(read_cases(deck)[0].vector('FLTCON', 'ALSCHD'), values)
        self.assertEqual(decimal_deck(result), result)

    @unittest.skipUnless((ROOT / 'data/native_backend/runtime/datcom.exe').is_file()
                         and os.name == 'nt', 'Bundled Windows engine required')
    def test_reflowed_schedule_matches_explicit_native_subscripts(self):
        template = (ROOT / AIRCRAFT_DIR / 'cessna-172s.inp').read_text('ascii')
        values = range(20)
        raw = ' $FLTCON NALPHA=20,ALSCHD(1)=' + ','.join(map(str, values)) + '$'
        indexed = ' $FLTCON NALPHA=20.,\n' + ',\n'.join(
            f'  ALSCHD({i+1})={a}.' for i,a in enumerate(values)) + '$'
        outputs = []
        with TemporaryDirectory() as tmp:
            engine = NativeEngine.bundled(ROOT)
            for form in (decimal_deck(raw), indexed):
                deck = template.replace('NEXT CASE', form + '\nNEXT CASE')
                result = run_native(NativeRunRequest(deck.encode('ascii'), engine), Path(tmp))
                self.assertEqual(result.status, 'COMPLETED', result.metadata.get('input_errors'))
                outputs.append([[{k: v['value'] for k, v in row['values'].items()} for row in table.rows]
                                for table in result.output.tables])
        self.assertEqual(outputs[0], outputs[1])

    def test_geometry_table_and_legacy_project_save(self):
        app = QApplication.instance() or QApplication([])
        window = OriginalWorkbench(ROOT)
        self.addCleanup(window.close)
        marker = MARKER + '[]'
        before = 'DIM M\n $WGPLNF TYPE=1,TWISTA=0$\n' + marker + '\nNEXT CASE\n'
        window.load_bytes(before.encode('ascii'), 'old.mdair')
        app.processEvents()
        view = window.inspector
        row = next(i for i, field in enumerate(view.cases[0].fields) if field.name == 'TWISTA')
        view.replace_assignment(row, '5')
        self.assertIn('TWISTA=5.0', window.editor.toPlainText())
        with TemporaryDirectory() as tmp:
            project = Path(tmp) / 'copy.mdair'
            native = project.with_suffix('.inp')
            window.write_input_file(project)
            window.load_path(project)
            self.assertEqual(project.read_text('ascii'), before.replace('TYPE=1', 'TYPE=1.0')
                             .replace('TWISTA=0', 'TWISTA=5.0'))
            window.write_input_file(native)
            self.assertEqual(native.read_text('ascii'), RECORD.sub('', project.read_text('ascii')))
