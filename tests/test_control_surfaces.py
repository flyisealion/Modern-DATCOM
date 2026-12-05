import os
from tempfile import TemporaryDirectory
from dataclasses import replace
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication, QPushButton
from modern_datcom.validation.workbench_fixture import CLEAN_DECK
from modern_datcom.control_surface import linked_angles, read_surface, suggested_surface, trailing_tangents, write_surface
from modern_datcom.native_study import check_deck
from modern_datcom.gui.control_surface_editor import SurfaceEditor
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.gui.shape_3d import surface_faces
from modern_datcom.native_fields import METRES
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_section_preview import section_coordinates
from modern_datcom.native_preview import read_cases
from modern_datcom.native_shape_panels import display_panels

ROOT=Path(__file__).resolve().parents[1]
TEXT=CLEAN_DECK
TE=dict(PHETE=.14,PHETEP=.15)


class Devices(unittest.TestCase):
    def test_new_cases_execute_on_their_intended_native_surfaces(self):
        case=read_cases(TEXT)[0]
        text=TEXT
        for kind,code in (("flap","2412"),("aileron","2412"),("elevator","0012")):
            section=trailing_tangents(section_coordinates(ROOT,code))
            text,_=write_surface(text,0,suggested_surface(case,kind),section)
        request=NativeRunRequest(text.encode("ascii"),NativeEngine.bundled(ROOT),15.,"surfaces.inp")
        with TemporaryDirectory() as folder:
            result=run_native(request,Path(folder))
            self.assertTrue(result.successful,result.reason)
            raw="\n".join(result.output.raw_lines)
            self.assertIn("WING PLAIN TRAILING-EDGE FLAP CONFIGURATION",raw)
            self.assertIn("TAIL PLAIN TRAILING-EDGE FLAP CONFIGURATION",raw)
            self.assertIn("(CL)ROLL",raw)
            self.assertNotIn("0ERROR **",raw)
            self.assertFalse(result.metadata["input_errors"])

    def test_three_independent_native_cases_and_preserved_inputs(self):
        text=TEXT
        for index,kind in enumerate(("aileron","elevator","flap"),1):
            src=read_cases(text)[0]
            surface=suggested_surface(src,kind)
            before=text
            text,i=write_surface(text,0,surface,TE)
            self.assertEqual(i,index)
            self.assertTrue(text.startswith(before.rstrip()))
            case=read_cases(text)[i]
            self.assertEqual(read_surface(case).kind,kind)
            self.assertEqual(any(f.group=='HTPLNF' for f in case.fields),kind!='flap')
            self.assertEqual(case.vector('FLTCON','ALSCHD'),src.vector('FLTCON','ALSCHD'))
            self.assertEqual(case.vector('BODY','X'),src.vector('BODY','X'))
            self.assertTrue(all(len(line)<=80 for line in text.splitlines()))
        case=read_cases(text)[2]
        edit=replace(read_surface(case),angles=((-12.,-12.),(0.,0.),(6.,6.)))
        after,i=write_surface(text,2,edit,TE)
        cases=read_cases(after)
        self.assertEqual((len(cases),i),(4,2))
        self.assertEqual(read_surface(cases[2]).angles,edit.angles)
        self.assertEqual(cases[2].scalar("SYMFLP","CB"),0.)
        self.assertEqual(read_surface(cases[1]),read_surface(read_cases(text)[1]))

    def test_bad_geometry_and_unsuitable_native_modes(self):
        case=read_cases(TEXT)[0]
        device=suggested_surface(case,'flap')
        for change in (dict(inner=-2),dict(chord_in=20),dict(angles=()),dict(angles=((1,2),))):
            with self.assertRaises(ValueError):
                write_surface(TEXT,0,replace(device,**change),TE)
        with self.assertRaisesRegex(ValueError,"PHETE"):
            write_surface(TEXT,0,device,{})
        with self.assertRaisesRegex(ValueError,"SAVE"):
            write_surface(TEXT.replace("NEXT CASE","SAVE\nNEXT CASE"),0,device,TE)
        text=TEXT.replace("NEXT CASE"," $ASYFLP STYPE=1.$\nNEXT CASE")
        with self.assertRaises(ValueError):
            write_surface(text,0,device,TE)
        # Untouched first case may end without a NEXT CASE card.
        text,i=write_surface(TEXT.rsplit("NEXT CASE",1)[0],0,device,TE)
        self.assertEqual(len(read_cases(text)),2)

    def test_profile_half_thickness_formula(self):
        coords=[(x,(1-x)*.2,x,-(1-x)*.1) for x in (.89,.91,.95,.99,1)]
        for v in trailing_tangents(coords).values():
            self.assertAlmostEqual(v,.15)

    def test_direction_rules_and_card_round_trip(self):
        src=read_cases(TEXT)[0]
        for kind,expected in (("aileron",((-12.,12.),(0.,0.),(8.,-8.))),
                              ("flap",((-12.,-12.),(0.,0.),(8.,8.)))):
            pairs=linked_angles(kind,(-12.,0.,8.))
            self.assertEqual(pairs,expected)
            device=replace(suggested_surface(src,kind),angles=pairs)
            deck,index=write_surface(TEXT,0,device,TE)
            case=read_cases(deck)[index]
            self.assertEqual(read_surface(case).angles,expected)
            panels,_=display_panels(case,case.preview())
            for row,pair in enumerate(expected):
                hinges=[]
                list(surface_faces(case.preview(),{},panels,(device,METRES[case.unit],row),hinges))
                self.assertEqual({h[4]:h[5] for h in hinges},{True:pair[0],False:pair[1]})
        for pair in ((1.,1.),(-4.,-2.),(0.,1.),(1.,0.)):
            with self.subTest(pair=pair), self.assertRaisesRegex(ValueError,"逆方向"):
                write_surface(TEXT,0,replace(suggested_surface(src,"aileron"),angles=(pair,)),TE)
        for left,right in (((10.,),(-1.,)),((0.,),(5.,)),((2.,),(0.,)),((2.,3.),(1.,))):
            with self.assertRaises(ValueError):
                linked_angles("aileron",left,right)

    def test_native_card_precheck_and_differential_example(self):
        sample=(ROOT/'references/validation/windows/ex6.inp').read_text(encoding="ascii")
        self.assertFalse(any(f.blocking for f in check_deck(sample)))
        pairs=read_surface(read_cases(sample)[0]).angles
        self.assertEqual(pairs[0],(5.,-2.))
        self.assertEqual(linked_angles("aileron",[l for l,_ in pairs],[abs(r) for _,r in pairs]),pairs)
        base=" $ASYFLP STYPE=4.,NDELTA=2.,DELTAL=2*5.,DELTAR=2*-4.$\nSAVE\nNEXT CASE\n"
        bad=base+" $ASYFLP DELTAR(2)=2.$\nNEXT CASE\n"
        self.assertEqual([(f.case,f.target) for f in check_deck(bad) if f.blocking],[(1,"wing")])
        self.assertFalse(any(f.blocking for f in check_deck(base+" $ASYFLP STYPE=3.,DELTAR(2)=2.$\nNEXT CASE\n")))

    def test_port_starboard_sign_and_no_stationary_trailing_edge(self):
        case=read_cases(TEXT)[0]
        d=suggested_surface(case,"aileron")
        model=case.preview()
        panels,_=display_panels(case,model)
        factor=METRES[case.unit]
        def mesh(row):
            hinges=[]
            faces=list(surface_faces(model,{},panels,(d,factor,row),hinges))
            self.assertEqual(len(hinges),2)
            return faces
        neutral,moved=mesh(0),mesh(1)
        for side,sign in ((-1,-1),(1,1)):
            def tip(faces):
                return max((p for kind,face in faces if kind=='aileron' for p in face
                            if abs(p[1]-side*d.outer*factor)<.03),key=lambda p:p[0])
            old,new=tip(neutral),tip(moved)
            self.assertGreater(sign*(new[2]-old[2]),0.)
            self.assertNotIn(old,{p for kind,face in moved if kind=="wing" for p in face})


class SurfaceInteraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_add_edit_preview_selected_case_and_undo(self):
        w=OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        w.load_bytes(TEXT.encode("ascii"),"test.inp")
        v=w.inspector
        bar=v.control_bar
        for i,kind in enumerate(("flap","aileron","elevator"),1):
            bar.case_picker.setCurrentIndex(0)
            dialog=SurfaceEditor(v)
            dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
            dialog.fields['PHETE'].setText(".14")
            dialog.fields['PHETEP'].setText(".15")
            self.assertTrue(dialog.percent)
            dialog.mode.setCurrentIndex(1)
            self.assertFalse(dialog.percent)
            dialog.apply()
            self.assertEqual(dialog.result(),dialog.DialogCode.Accepted,dialog.note.text())
            self.assertEqual(v.picker.currentIndex(),i)
            self.assertEqual(bar.device.kind,kind)
            raw=w.input_bytes()
            bar.angles.setCurrentIndex(1)
            self.assertEqual(w.input_bytes(),raw)
            self.assertEqual(len(v.model_canvas.hinges),2)
            self.assertIn(kind,[k for k,_ in v.model_canvas.faces])
        bar.case_picker.setCurrentIndex(0)
        self.assertEqual(v.model_canvas.hinges,[])
        self.assertEqual([b for b in bar.findChildren(QPushButton) if "重ね" in b.text()],[])
        bar.case_picker.setCurrentIndex(2)
        for mode in [0,1]:
            v.shape_mode.setCurrentIndex(mode)
            self.assertEqual({h[3] for h in v.model_canvas.hinges},{"aileron"})
            self.assertFalse(v.shape_views.currentWidget().grab().isNull())
        dialog=SurfaceEditor(v)
        dialog.fields["left"].setText("-8,8")
        self.assertTrue(dialog.fields["right"].isReadOnly())
        self.assertEqual(dialog.fields["right"].text(),"8.0, -8.0")
        dialog.apply()
        self.assertEqual(read_surface(v.cases[2]).angles,((-8.,8.),(8.,-8.)))
        w.editor.undo()
        self.assertEqual(read_surface(v.cases[2]).angles,((0.,0.),(10.,-10.)))

    def test_repair_loaded_same_direction_and_preserve_differential(self):
        src=read_cases(TEXT)[0]
        device=replace(suggested_surface(src,"aileron"),angles=((5.,-2.),))
        deck,index=write_surface(TEXT,0,device,TE)
        bad=deck.replace("DELTAR(1)=-2.0","DELTAR(1)=2.0")
        self.assertNotEqual(bad,deck)
        w=OriginalWorkbench(ROOT)
        self.addCleanup(w.close)
        w.load_bytes(bad.encode("ascii"),"import.inp")
        v=w.inspector
        v.picker.setCurrentIndex(index)
        self.assertEqual(w.input_bytes(),bad.encode("ascii"))
        self.assertTrue(v.control_bar.edit.isEnabled())
        self.assertFalse(v.model_canvas.hinges)
        self.assertTrue(any(f.blocking for f in check_deck(bad)))
        dialog=SurfaceEditor(v)
        self.assertIn("不整合",dialog.note.text())
        dialog.differential.setChecked(True)
        self.assertEqual(dialog.fields["right"].text(),"-2.0")
        dialog.apply()
        self.assertEqual(dialog.result(),dialog.DialogCode.Accepted,dialog.note.text())
        self.assertEqual(read_surface(v.cases[index]).angles,device.angles)
        self.assertFalse(any(f.blocking for f in check_deck(w.editor.toPlainText())))
        again=SurfaceEditor(v)
        self.assertTrue(again.differential.isChecked())
        again.fields["left"].setText("-5")
        self.assertEqual(again.fields["right"].text(),"2.0")
        again.reject()
