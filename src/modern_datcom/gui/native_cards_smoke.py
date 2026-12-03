"""Source/frozen full-input editor smoke adding a wing flap to the Cessna deck."""
import time
import re
from pathlib import Path
from PySide6.QtTest import QTest
from ..native_cards import SCHEMA
from ..native_aircraft_examples import AIRCRAFT_DIR
from ..native_preview import read_cases
from ..native_backend import write_json,digest
from ..validation.parser import semantic_digest


def smoke_cards(app,window,path):
    path=Path(path).resolve();path.parent.mkdir(parents=True,exist_ok=True)
    window.archive_root=path.parent/'runs';window.show();app.processEvents()
    checks={};snapshot={}
    try:
        original=(window.root / AIRCRAFT_DIR / 'cessna-172s.inp').read_bytes()
        # With an HT present, Original DATCOM assigns SYMFLP to the tail.
        original=re.sub(rb'(?is) \$HTPLNF\b[^$]*\$\s*NACA-H-[^\r\n]*',b'',original)
        # Synthetic editor test, dimensions in this deck's feet.
        flap=dict(FTYPE='1.', NTYPE='1.', CHRDFI='1.', CHRDFO='.9',
                  SPANFI='2.', SPANFO='8.', NDELTA='3.', DELTA='0.,10.,20.')
        window.load_bytes(original,'flap-fields-added-via-gui.inp')
        window.inspector.show_cards();dialog=window.inspector.cards_dialog
        count=0
        for group,g in SCHEMA['groups'].items():
            dialog.group.setCurrentIndex(dialog.group.findData(group))
            assert dialog.table.rowCount()==len(g['fields'])
            count+=dialog.table.rowCount()
        checks['all_436_fields_selectable']=count==436
        dialog.group.setCurrentIndex(dialog.group.findData('SYMFLP'))
        for row in range(dialog.table.rowCount()):
            name=dialog.table.item(row,0).text()
            if name in flap:dialog.table.item(row,2).setText(flap[name])
        dialog.preview();checks['preview']=dialog.apply_button.isEnabled()
        app.processEvents();dialog.grab().save(str(path.with_name('all-inputs.png')))
        dialog.apply();checks['no_automatic_run']=window.lifecycle.state=='RESULT_STALE'
        actual=read_cases(window.editor.toPlainText())[0]
        checks['flap_array']=list(actual.vector('SYMFLP','DELTA'))==[0.,10.,20.]
        dialog.tabs.setCurrentIndex(1);dialog.control.setCurrentIndex(dialog.control.findData('NAMELIST'))
        dialog.preview();dialog.apply();dialog.close()
        data=window.input_bytes();window.start_run();deadline=time.monotonic()+90
        while window.worker is not None and window.worker.isRunning():
            if time.monotonic()>deadline:raise TimeoutError('engine timeout')
            app.processEvents();QTest.qWait(20)
        app.processEvents();checks['engine_completed']=window.lifecycle.state=='RESULT_CURRENT'
        if not checks['engine_completed']:raise AssertionError(window.status.text())
        r=window.lifecycle.result
        checks['raw_contains_flap_case']='WING PLAIN TRAILING-EDGE FLAP CONFIGURATION' in window.raw_output.toPlainText()
        checks['results_available']=window.result_table.rowCount()>0
        snapshot=dict(input_sha256=digest(data),output_sha256=semantic_digest(r.output),tables=len(r.output.tables))
        window.editor.appendPlainText('')
        checks['invalidation']=window.result_table.rowCount()==0 and not window.export_button.isEnabled()
        result=dict(passed=all(checks.values()),checks=checks,snapshot=snapshot,build=window.build_info)
    except Exception as exc:result=dict(passed=False,checks=checks,snapshot=snapshot,error=str(exc))
    window.close();app.processEvents();write_json(path,result)
    return 0 if result['passed'] else 1
