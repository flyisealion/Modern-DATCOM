import importlib.util
import hashlib
import os
from pathlib import Path
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from modern_datcom.native_cards import SCHEMA,group_spec,namelist_card,control_card,insert_card,parse_values
from modern_datcom.native_preview import read_cases

ROOT=Path(__file__).resolve().parents[1]


class NativeCardsTests(unittest.TestCase):
    def test_schema_exact_original_declarations(self):
        spec=importlib.util.spec_from_file_location('extract',ROOT/'scripts/extract_native_input_catalog.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        extracted=module.extract((ROOT/'references/digital_datcom/datcom.f').read_text(encoding='utf8'))
        extracted['file_sha256']=hashlib.sha256((ROOT/'references/digital_datcom/datcom.f').read_bytes()).hexdigest()
        self.assertEqual(SCHEMA,extracted)
        self.assertEqual(len(SCHEMA['groups']),23)
        self.assertEqual(sum(len(g['fields']) for g in SCHEMA['groups'].values()),436)

    def test_every_field_can_be_written_and_parsed_without_defaults(self):
        for group,spec in SCHEMA['groups'].items():
            target='EXPR01' if group=='EXPR' else group
            for f in spec['fields']:
                value='TRUE' if f['type']=='logical' else '1.25'
                card=namelist_card(target,{f['name']:value})
                case=read_cases(card+'NEXT CASE\n')[0]
                self.assertEqual(len(case.fields),1,(group,f['name']))
                self.assertEqual(case.fields[0].name.split('(')[0],f['name'])
                self.assertTrue(all(len(l)<=80 for l in card.splitlines()))

    def test_array_dimensions_repeats_and_logicals(self):
        f=next(f for f in group_spec('SYMFLP')['fields'] if f['name']=='DELTA')
        self.assertEqual(len(parse_values('9*0',f)),9)
        with self.assertRaises(ValueError):parse_values('10*0',f)
        for bad in ('NaN','1/2','inf','1 $NEXT','0*2'):
            with self.assertRaises(ValueError):parse_values(bad,f)
        card=namelist_card('WGSCHR',{'CAMBER':'false','XCORD':','.join(str(i/49) for i in range(50))})
        self.assertIn('CAMBER=.FALSE.',card);self.assertIn('XCORD(50)',card)
        with self.assertRaises(ValueError):namelist_card('WGSCHR',{'CAMBER':'0'})

    def test_expr_scope_and_unknown_names(self):
        for group in ('EXPR','EXPR00','EXPR21','BOGUS'):
            with self.assertRaises(ValueError):group_spec(group)
        self.assertIn('$EXPR20',namelist_card('EXPR20',{'CLW':'0,1'}))
        with self.assertRaises(ValueError):namelist_card('BODY',{'FAKE':'1'})
        with self.assertRaises(ValueError):namelist_card('BODY',{'NX':''})

    def test_control_card_syntax(self):
        self.assertEqual(control_card('DAMP'),'DAMP\n')
        self.assertEqual(control_card('DUMP','FACT, WB'),'DUMP FACT,WB\n')
        self.assertEqual(control_card('NACA','NACA-W-4-2412'),'NACA-W-4-2412\n')
        for kind,arg in [('DUMP','BOGUS'),('CASEID','x\nNEXT CASE'),('DAMP','1'),('DIM XX','')]:
            with self.assertRaises(ValueError):control_card(kind,arg)

    def test_case_target_untouched_text_and_dimension_declaration(self):
        text='DIM FT\n $BODY NX=2.,X(1)=0.,1.$\nSAVE\nNEXT CASE\n $BODY NX=3.$\nNEXT CASE\n'
        result=insert_card(text,1,namelist_card('BODY',{'R':'0,1,0'}))
        self.assertEqual(result.split('NEXT CASE')[0],text.split('NEXT CASE')[0])
        self.assertEqual(read_cases(result)[1].vector('BODY','R'),[0,1,0])
        result=insert_card(text,0,control_card('DIM M'))
        self.assertNotIn('DIM FT',result);self.assertTrue(result.startswith('DIM M'))
        self.assertIn('X(1)=0.,1.',result)

    def test_gui_add_array_stale_and_undo(self):
        from PySide6.QtWidgets import QApplication
        from modern_datcom.gui.original_app import OriginalWorkbench
        app=QApplication.instance() or QApplication([]);w=OriginalWorkbench()
        text='DIM FT\n $FLTCON MACH=.6$\nNEXT CASE\n';w.load_bytes(text.encode(),'cards-test')
        w.inspector.show_cards();d=w.inspector.cards_dialog
        d.group.setCurrentIndex(d.group.findData('SYMFLP'))
        for name,value in [('NDELTA','3'),('DELTA','0,10,20'),('FTYPE','1')]:
            row=next(i for i in range(d.table.rowCount()) if d.table.item(i,0).text()==name)
            d.table.item(row,2).setText(value)
        d.preview();self.assertTrue(d.apply_button.isEnabled());self.assertIn('DELTA(3)',d.preview_text.toPlainText())
        d.apply();self.assertEqual(w.lifecycle.state,'RESULT_STALE')
        self.assertEqual(read_cases(w.editor.toPlainText())[0].vector('SYMFLP','DELTA'),[0,10,20])
        w.editor.undo();self.assertEqual(w.editor.toPlainText(),text)
        d.tabs.setCurrentIndex(1);d.control.setCurrentIndex(d.control.findData('DAMP'));d.preview()
        w.editor.appendPlainText('');self.assertFalse(d.apply_button.isEnabled())
        d.preview();d.apply();self.assertIn('DAMP',w.editor.toPlainText())
        d.refresh_controls();d.existing.setCurrentRow(next(i for i in range(d.existing.count()) if d.existing.item(i).text()=='DAMP'))
        d.remove_control();d.apply();self.assertNotIn('DAMP',w.editor.toPlainText())
        d.close();w.close();app.processEvents()

    def test_array_table_paste(self):
        from PySide6.QtWidgets import QApplication,QPushButton,QDialogButtonBox
        from PySide6.QtCore import QTimer
        from modern_datcom.gui.original_app import OriginalWorkbench
        app=QApplication.instance() or QApplication([]);w=OriginalWorkbench()
        w.load_bytes(b'DIM FT\nNEXT CASE\n','array-test');w.inspector.show_cards();d=w.inspector.cards_dialog
        d.group.setCurrentIndex(d.group.findData('SYMFLP'))
        row=next(i for i in range(d.table.rowCount()) if d.table.item(i,0).text()=='DELTA')
        d.table.setCurrentCell(row,2);app.clipboard().setText('0\n5\n10')
        def fill():
            modal=app.activeModalWidget()
            next(b for b in modal.findChildren(QPushButton) if b.text().startswith('クリップボード')).click()
            modal.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
        QTimer.singleShot(30,fill);d.array_edit()
        self.assertEqual(d.table.item(row,2).text(),'0, 5, 10')
        d.preview();self.assertIn('DELTA(3)=1.0000000E+1',d.preview_text.toPlainText())
        d.close();w.close();app.processEvents()
