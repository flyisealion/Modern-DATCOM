import math
import os
from pathlib import Path
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from modern_datcom.native_flight_input import plan_flight_input
from modern_datcom.native_preview import read_cases

ROOT=Path(__file__).resolve().parents[1]
DECK='''DIM M
 $FLTCON NMACH=2.,MACH(1)=0.2,0.4,NALPHA=3.,ALSCHD(1)=0.,2.,4.$
 $OPTINS CBARR=0.5$
 $BODY NX=3., X(1)=10.,11.,12.$
 $WGPLNF CHRDR=0.5,CHRDTP=0.2$
NEXT CASE
'''


class NativeFlightTests(unittest.TestCase):
    def test_velocity_lengths_and_position_independence(self):
        p=plan_flight_input(DECK,0,0,[120,240])
        self.assertEqual(len(p.conditions),2)
        self.assertEqual(p.conditions[1].unit_reynolds_per_m,2*p.conditions[0].unit_reynolds_per_m)
        lengths={name:value for name,value,_ in p.lengths}
        self.assertEqual(lengths['胴体長'],2)
        self.assertEqual(lengths['主翼翼根弦長'],.5)
        self.assertEqual(p.display_rows()[0][-1],p.conditions[0].unit_reynolds_per_m*.5)
        moved=DECK.replace('10.,11.,12.','15.,16.,17.')
        self.assertEqual(plan_flight_input(moved,0,0,[120,240]).display_rows(),p.display_rows())

    def test_scale_applies_to_geometry_not_unit_re(self):
        p=plan_flight_input(DECK,0,0,[120])
        q=plan_flight_input(DECK.replace('NEXT CASE',' $SYNTHS SCALE=2.$\nNEXT CASE'),0,0,[120])
        self.assertEqual(p.conditions,q.conditions)
        for a,b in zip(p.lengths,q.lengths):self.assertEqual(b[1],2*a[1])

    def test_units_and_explicit_single_altitude_overrides(self):
        for unit,factor,reunit in [('M',1,'1/m'),('CM',.01,'1/m'),('FT',.3048,'1/ft'),('IN',.0254,'1/ft')]:
            p=plan_flight_input(DECK.replace('DIM M','DIM '+unit),0,1000,[120,180])
            case=read_cases(p.applied_text(p.original))[0]
            self.assertEqual(p.reynolds_unit,reunit)
            self.assertEqual(case.scalar('FLTCON','NMACH'),2)
            self.assertEqual(case.scalar('FLTCON','NALT'),1)
            self.assertEqual(case.scalar('FLTCON','LOOP'),2)
            self.assertAlmostEqual(case.vector('FLTCON','ALT')[0]*factor/1000,1,7)
            self.assertEqual(case.vector('FLTCON','ALSCHD'),[0,2,4])
            self.assertAlmostEqual(p.lengths[0][1],.5*factor)
            re=p.conditions[0].unit_reynolds_per_m if reunit=='1/m' else p.conditions[0].unit_reynolds_per_ft
            self.assertAlmostEqual(case.vector('FLTCON','RNNUB')[0]/re,1,7)
            self.assertTrue(all(len(s)<=80 for s in p.insertion.splitlines()))
            self.assertIn('NMACH=2.0000000,',p.insertion)
            self.assertIn('NALT=1.0000000,',p.insertion)
            self.assertNotIn('E+00',p.insertion)

    def test_missing_geometry_does_not_invent_length(self):
        p=plan_flight_input('DIM M\nNEXT CASE\n',0,0,[100])
        self.assertFalse(p.lengths)
        self.assertIsNone(p.display_rows()[0][-1])

    def test_invalid_and_inherited(self):
        for alt,speeds in [(0,[]),(0,[0]),(0,[-1]),(0,[math.nan]),(-1,[120]),(30001,[120]),(0,[120]*21)]:
            with self.assertRaises(ValueError):plan_flight_input(DECK,0,alt,speeds)
        with self.assertRaises(ValueError):
            plan_flight_input(DECK.replace('NEXT CASE','SAVE\nNEXT CASE')+' $FLTCON MACH=.1$\nNEXT CASE',1,0,[100])

    def test_mach_and_stale_plan(self):
        p=plan_flight_input(DECK,0,1000,[.2],'mach')
        self.assertEqual(p.conditions[0].mach,.2)
        with self.assertRaises(ValueError):p.applied_text(DECK+'\n')

    def test_gui_preview_apply_undo_and_invalidation(self):
        from PySide6.QtWidgets import QApplication
        from modern_datcom.gui.original_app import OriginalWorkbench
        app=QApplication.instance() or QApplication([])
        w=OriginalWorkbench();w.load_bytes(DECK.encode(),'flight-test')
        w.inspector.show_flight();d=w.inspector.flight_dialog
        d.altitude.setText('1000');d.speed.setText('120, 180');d.preview()
        self.assertTrue(d.apply_button.isEnabled());self.assertEqual(d.values.rowCount(),8)
        self.assertIn('RNNUB',d.cards.toPlainText());self.assertIn('ATMOS',d.details.toPlainText())
        d.apply()
        self.assertEqual(w.lifecycle.state,'RESULT_STALE')
        self.assertFalse(d.apply_button.isEnabled())
        self.assertEqual(read_cases(w.editor.toPlainText())[0].scalar('FLTCON','LOOP'),2)
        w.editor.undo();self.assertEqual(w.editor.toPlainText(),DECK)
        d.preview();d.speed.setText('200');self.assertEqual(d.values.rowCount(),0)
        d.preview();w.editor.appendPlainText('');self.assertFalse(d.apply_button.isEnabled())
        d.close();w.close();app.processEvents()
