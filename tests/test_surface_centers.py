import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtWidgets import QApplication
from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_backend import NativeEngine, NativeRunRequest, run_native
from modern_datcom.native_preview import read_cases
from modern_datcom.native_result_labels import result_labels
from modern_datcom.native_surface_centers import _surface, collect_centers, diagnostic_deck

ROOT=Path(__file__).resolve().parents[1]


class IsolatedSurfaceCenters(unittest.TestCase):
    def test_datum_units_sweep_and_missing_cells(self):
        for dim, metres in (("FT",.3048),("M",1.)):
            case=read_cases(f"DIM {dim}\nCASEID S\n $SYNTHS XW=2.,ALIW=0.$\n"
                            " $WGPLNF TYPE=1.,SSPN=5.,SSPNE=4.$\nNEXT CASE\n")[0]
            cells={}
            for arr,i,val in (("A",10,2.),("A",62,.5),("C",6,.35)):
                cells[arr,i]=dict(array=arr,index=i,line=12,cell=dict(value=val,status="value"))
            geom=dict(mac=3.,lemac=metres*2)
            result=_surface(case,"WING",cells,geom)
            self.assertAlmostEqual(result["station_m"],2.5*metres+.35*2*.3048)
            self.assertAlmostEqual(result["value"],100*(.5*metres+.35*2*.3048)/3)
            self.assertIsNone(_surface(case,"HORIZONTAL TAIL",cells,geom))
            cells["C",6]["cell"]["value"]=1.e-30
            self.assertIsNone(_surface(case,"WING",cells,geom))
        self.assertIsNone(diagnostic_deck("CASEID EMPTY\nNEXT CASE\n"))

    def test_actual_swept_component_run_and_dialog_invalidation(self):
        case=(ROOT/"references/validation/linux/ex3.inp").read_text("ascii").split("NEXT CASE")[0]+"NEXT CASE\n"
        request=NativeRunRequest(case.encode("ascii"),NativeEngine.bundled(ROOT))
        with tempfile.TemporaryDirectory() as tmp:
            base=run_native(request,Path(tmp))
            self.assertTrue(base.successful,base.reason)
            before=(base.archive/"datcom.out").read_bytes()
            collect_centers(request,base,None)
            report=base.metadata["surface_centers"]
            self.assertEqual((base.archive/"datcom.out").read_bytes(),before)
            self.assertEqual((base.archive/"input.inp").read_bytes(),case.encode("ascii"))
            self.assertEqual([r["flight"]["MACH"]["value"] for r in report["records"]],[.6])
            surfaces=report["records"][0]["surfaces"]
            self.assertEqual(set(surfaces),{"ac","arm"})
            # Independent coordinate check using the signed moment arm in C(7)/CHT(7).
            from modern_datcom.native_backend import parse_native_output
            obs=parse_native_output(Path(report["archive"])/"datcom.out")
            for field,arr in (("ac","C"),("arm","CHT")):
                item=next(d for d in obs.dumps if d["array"]==arr and d["index"]==7)
                implied=(2.60-item["cell"]["value"]*.822)*.3048
                self.assertAlmostEqual(surfaces[field]["station_m"],implied,places=5)
            app=QApplication.instance() or QApplication([])
            w=OriginalWorkbench()
            try:
                w.load_bytes(case.encode("ascii"),"swept.inp")
                w.show_free_cg()
                dialog=w.free_cg_window
                labels=result_labels(base.output,case)
                dialog.bind(base.output,labels,report)
                for key in surfaces:
                    self.assertTrue(dialog.edits[key].isReadOnly())
                    self.assertAlmostEqual(float(dialog.edits[key].text()),surfaces[key]["value"])
                self.assertIn("CHT(6)",dialog.trace.toPlainText())
                self.assertIn("主翼",dialog.notice.text())
                dialog.bind(base.output,labels,{**report,"primary_output_sha256":"stale"})
                self.assertEqual(dialog.edits["ac"].text(),"")
                dialog.bind(None,[])
                self.assertFalse(dialog.edits["arm"].isReadOnly())
                self.assertFalse(any("資料例" in title for title,_,_ in dialog.options))
            finally:
                w.close()
