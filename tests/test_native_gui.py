from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.gui.native_coefficient_table import SYMBOL, MEANING, DATCOM, VALUE, UNIT
from modern_datcom.native_backend import NativeRunResult
from modern_datcom.native_input import common_aircraft_deck, namelist
from modern_datcom.validation.parser import parse_output


class NativeInputTests(unittest.TestCase):
    def document(self):return json.loads((ROOT/'data/aircraft_configurations/ex3_clean.json').read_text(encoding='utf8'))

    def test_explicit_json_export_has_source_cards_and_no_assumed_slope(self):
        doc=self.document();doc['raw']['section']['cla_per_degree']=None
        generated=common_aircraft_deck(doc,damp=True)
        text=generated.data.decode('ascii')
        self.assertIn('DIM FT',text);self.assertIn('DAMP',text)
        self.assertIn('NMACH=1.0',text);self.assertNotIn('CLALPA',text)
        self.assertTrue(all(len(line)<=80 for line in text.splitlines()))
        self.assertIn('NEXT CASE',text)

    def test_export_preserves_camber_twist_incidence(self):
        doc=self.document();doc['raw']['section']['camber']=True
        doc['raw']['section']['swafp_deg']=-2;doc['raw']['wing']['twist_deg']=-3
        doc['raw']['reference']['aliw_deg']=2
        text=common_aircraft_deck(doc).data.decode()
        for value in ('CAMBER=.TRUE.','ALPHA0=-2.0','TWISTA=-3.0','ALIW=2.0'):self.assertIn(value,text)

    def test_export_does_not_mutate_raw_input(self):
        doc=self.document();before=json.dumps(doc,sort_keys=True)
        common_aircraft_deck(doc);self.assertEqual(json.dumps(doc,sort_keys=True),before)

    def test_override_cannot_silently_disappear(self):
        doc=self.document();doc['raw']['override_state']=['EXPR01']
        with self.assertRaises(ValueError):common_aircraft_deck(doc)

    def test_incomplete_geometry_is_not_filled(self):
        doc=self.document();doc['raw']['wing']['root_chord']=None
        with self.assertRaises(ValueError):common_aircraft_deck(doc)

    def test_reynolds_unit_mismatch_rejected(self):
        doc=self.document();doc['raw']['reynolds_unit']='1/m'
        with self.assertRaises(ValueError):common_aircraft_deck(doc)

    def test_native_arrays_wrap_at_card_boundary(self):
        text=namelist('FLTCON',{'ALSCHD':[i*.111111111 for i in range(20)]})
        self.assertTrue(all(len(line)<=80 for line in text.splitlines()))
        self.assertEqual(text.count('ALSCHD(1)'),1)
        self.assertTrue(text.splitlines()[-1].endswith('$'))
        self.assertNotIn('\n $',text)

    @unittest.skipUnless((ROOT/'data/native_backend/runtime/manifest.json').is_file(),'Bundled native engine not built')
    def test_generated_decks_are_accepted_by_actual_original_program(self):
        from modern_datcom.native_backend import NativeEngine,NativeRunRequest,run_native
        engine=NativeEngine.bundled(ROOT)
        with tempfile.TemporaryDirectory() as temp:
            for name in ('ex3_clean','ex3_tail_lift'):
                with self.subTest(name=name):
                    doc=json.loads((ROOT/f'data/aircraft_configurations/{name}.json').read_text(encoding='utf8'))
                    deck=common_aircraft_deck(doc,damp=True)
                    result=run_native(NativeRunRequest(deck.data,engine),Path(temp))
                    self.assertTrue(result.successful,result.reason)
                    self.assertTrue(any(t.kind=='dynamic' for t in result.output.tables))


class NativeGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.w=OriginalWorkbench(ROOT,archive_root=Path(self.temp.name));self.addCleanup(self.w.close)

    def result(self):
        from modern_datcom.native_backend import digest
        output=parse_output(ROOT/'references/validation/windows/ex3.out')
        return NativeRunResult('COMPLETED','test',Path(self.temp.name),dict(engine={'backend':'original-digital-datcom'},
            input_sha256='test',output_sha256=output.source_sha256),output)

    def publish(self):
        result=self.result()
        for name,text in [('stdout.log','test stdout'),('stderr.log',''),('datcom.out','END OF JOB')]:
            (result.archive/name).write_text(text)
        token=self.w.lifecycle.begin();self.w.accept_result(token,result)

    def test_no_automatic_sample_or_preset_fallback(self):
        self.assertEqual(self.w.editor.toPlainText(),'')
        self.assertIs(self.w.tabs.currentWidget(), self.w.input_page)
        self.assertNotIn('はじめに', [self.w.tabs.tabText(i) for i in range(self.w.tabs.count())])
        submenu = next(a.menu() for a in self.w.open_menu.actions() if a.text()=='サンプルデータ')
        self.assertEqual(submenu.actions(), list(self.w.sample_actions.values()))
        self.assertEqual(set(self.w.sample_actions), {'CH650.mdair','Me262A1a.mdair'})
        self.assertEqual(sorted(p.name for p in (ROOT/'data/native_backend/aircraft').glob('*') if p.is_file()),
                         sorted(self.w.sample_actions))
        self.assertFalse(hasattr(self.w, 'load_selected_sample'))
        self.assertIsNone(self.w.lifecycle.result)

    def test_aircraft_switch_cancels_edits_or_invalidates_previous_result(self):
        from unittest.mock import patch
        buttons = self.w.sample_actions
        buttons['CH650.mdair'].trigger()
        self.assertEqual(self.w.original_bytes, (ROOT/'data/native_backend/aircraft/CH650.mdair').read_bytes())
        self.w.editor.appendPlainText('PART')
        self.publish()
        before = self.w.input_bytes()
        with patch.object(self.w, 'confirm_replace', return_value=False):
            buttons['Me262A1a.mdair'].trigger()
        self.assertEqual(self.w.input_bytes(), before)
        self.assertIsNotNone(self.w.lifecycle.result)
        with patch.object(self.w, 'confirm_replace', return_value=True):
            buttons['Me262A1a.mdair'].trigger()
        self.assertEqual(self.w.original_bytes, (ROOT/'data/native_backend/aircraft/Me262A1a.mdair').read_bytes())
        self.assertIsNone(self.w.lifecycle.result)
        self.assertFalse(self.w.excel_button.isEnabled())

    def test_crlf_input_bytes_preserved_until_edit(self):
        data=b'CASEID MANUAL\r\nNEXT CASE\r\n'
        self.w.load_bytes(data);self.assertEqual(self.w.input_bytes(),data)
        self.w.editor.appendPlainText('DAMP')
        self.assertNotEqual(self.w.input_bytes(),data)

    def test_input_edit_clears_table_plot_details_and_export(self):
        self.w.load_bytes(b'input');self.publish()
        self.w.result_table.selectRow(0);self.app.processEvents()
        self.assertGreater(self.w.result_table.rowCount(),0);self.assertTrue(self.w.plot.points)
        self.assertIn('original_output_line',self.w.details.toPlainText())
        self.w.editor.appendPlainText('change')
        self.assertEqual(self.w.result_table.rowCount(),0);self.assertFalse(self.w.plot.points)
        self.assertEqual(self.w.details.toPlainText(),'');self.assertFalse(self.w.export_button.isEnabled())
        with self.assertRaises(ValueError):self.w.export_to(Path(self.temp.name)/'export')

    def test_late_run_does_not_publish(self):
        token=self.w.lifecycle.begin();self.w.editor.setPlainText('new input')
        self.w.accept_result(token,self.result())
        self.assertIsNone(self.w.lifecycle.result);self.assertEqual(self.w.result_table.rowCount(),0)

    def test_coefficient_symbols_cover_all_parsed_outputs(self):
        from modern_datcom.gui.native_coefficient_table import FIELDS
        from modern_datcom.validation.parser import LAYOUTS
        self.assertEqual(set(FIELDS),{key for keys,_ in LAYOUTS.values() for key in keys})
        for key,sub in [('CL','L'),('CLP','ℓp'),('CN','N'),('CNP','np'),('CMAD','mα̇')]:
            self.assertIn(f'<sub><i>{sub}</i></sub>',FIELDS[key][0])

    def test_coefficient_list_tracks_table_angle_units_and_stale_state(self):
        from modern_datcom.native_backend import quantity_unit
        self.publish()
        view=self.w.coefficient_list
        for kind in ('static','downwash'):
            index=next(i for i,t in enumerate(self.w.lifecycle.result.output.tables) if t.kind==kind)
            self.w.table_picker.setCurrentIndex(index)
            table=self.w.current_table
            self.assertEqual(view.angle.count(),len(table.rows))
            self.assertEqual(view.grid.rowCount(),len(table.columns)-1)
            for angle in (0,1):
                view.angle.setCurrentIndex(angle)
                for row,key in enumerate(table.columns[1:]):
                    self.assertEqual(view.grid.item(row,DATCOM).text(),key)
                    expected=table.rows[angle]['values'][key]['raw'].strip() or '— (blank)'
                    self.assertEqual(view.grid.item(row,VALUE).text(),expected)
                    unit='dimensionless' if key=='XCP' else quantity_unit(table,key)
                    self.assertEqual(view.grid.item(row,UNIT).text(),unit)
            view.grid.setCurrentCell(0,0)
            self.assertEqual(self.w.plot.quantity,table.columns[1])
            self.assertEqual(self.w.result_table.currentRow(),1)
        self.w.editor.appendPlainText('change')
        self.assertEqual(view.grid.rowCount(),0)
        self.assertEqual(view.angle.count(),0)

    def test_dynamic_coefficients_preserve_original_angle_convention(self):
        parsed=parse_output(ROOT/'references/validation/windows/ex5.out')
        table=next(t for t in parsed.tables if t.kind=='dynamic')
        view=self.w.coefficient_list
        for convention,unit in [('per_degree','1/degree'),('per_radian','1/rad')]:
            table.context['derivative_units']=convention
            view.bind(table)
            for row,key in enumerate(table.columns[1:]):
                self.assertEqual(view.grid.item(row,UNIT).text(),unit)
                expected=table.rows[0]['values'][key]['raw'].strip() or '— (blank)'
                self.assertEqual(view.grid.item(row,VALUE).text(),expected)
        self.assertIn('迎角変化率',view.grid.item(table.columns.index('CLAD')-1,MEANING).text())

    def test_output_tables_include_original_dynamic_and_static_names(self):
        self.publish()
        self.assertGreater(self.w.table_picker.count(),0)
        self.assertIn('CD',self.w.current_table.columns)
        self.assertIn('CM',self.w.current_table.columns)
        self.assertEqual(self.w.plot.quantity,'CL')

    def test_failed_result_clears_previous_numerics(self):
        self.publish();token=self.w.lifecycle.begin();self.w.clear_views()
        failed=NativeRunResult('CRASH','return code 7',Path(self.temp.name),{'returncode':7})
        self.w.accept_result(token,failed)
        self.assertIsNone(self.w.lifecycle.result)
        self.assertEqual(self.w.result_table.rowCount(),0);self.assertFalse(self.w.export_button.isEnabled())
        self.assertIn('CALCULATION_FAILED',self.w.status.text())


if __name__=='__main__':unittest.main()
