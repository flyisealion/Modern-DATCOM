"""Source/frozen smoke for the native atmosphere input adapter and actual engine."""
import time
from pathlib import Path
from PySide6.QtTest import QTest
from ..native_aircraft_examples import AIRCRAFT_DIR
from ..native_preview import read_cases
from ..native_backend import write_json, digest
from ..validation.parser import semantic_digest


def smoke_flight(app,window,path):
    path=Path(path).resolve();path.parent.mkdir(parents=True,exist_ok=True)
    window.archive_root=path.parent/'runs';window.show();app.processEvents()
    checks={};snapshot={}
    try:
        original=(window.root / AIRCRAFT_DIR / 'cessna-172s.inp').read_bytes()
        window.load_bytes(original,'flight-input-smoke.inp')
        window.inspector.show_flight();dialog=window.inspector.flight_dialog
        dialog.altitude.setText('1000');dialog.speed.setText('120, 150');dialog.preview()
        checks['preview']=dialog.apply_button.isEnabled() and dialog.values.rowCount()>0
        conditions=dialog.plan.conditions
        snapshot['conditions']=[dict(mach=c.mach,re_per_m=c.unit_reynolds_per_m) for c in conditions]
        snapshot['rows']=dialog.plan.display_rows()
        app.processEvents();dialog.grab().save(str(path.with_name('flight-input.png')))
        dialog.apply();dialog.close();app.processEvents()
        data=window.input_bytes();case=read_cases(data.decode('ascii'))[0]
        checks['paired_conditions']=case.scalar('FLTCON','NMACH')==2 and len(case.vector('FLTCON','RNNUB'))==2
        checks['shape_and_alpha_unchanged']=(case.vector('BODY','X')==read_cases(original.decode('ascii'))[0].vector('BODY','X') and
            case.vector('FLTCON','ALSCHD')==read_cases(original.decode('ascii'))[0].vector('FLTCON','ALSCHD'))
        window.start_run();deadline=time.monotonic()+90
        while window.worker is not None and window.worker.isRunning():
            if time.monotonic()>deadline:raise TimeoutError('engine timeout')
            app.processEvents();QTest.qWait(20)
        app.processEvents()
        checks['engine_completed']=window.lifecycle.state=='RESULT_CURRENT'
        if not checks['engine_completed']:raise AssertionError(window.status.text())
        r=window.lifecycle.result
        flights={t.context['flight']['MACH']['raw'].strip():t.context['flight'] for t in r.output.tables
                 if 'flight' in t.context and 'MACH' in t.context['flight']}
        checks['engine_received_speeds_and_re']=all(
            format(c.mach,'.3f') in flights and
            flights[format(c.mach,'.3f')]['REYNOLDS_PER_LENGTH']['raw'].strip()==format(c.unit_reynolds_per_ft,'.4E') and
            flights[format(c.mach,'.3f')]['VELOCITY']['raw'].strip()==format(c.true_airspeed_m_s/.3048,'.2f')
            for c in conditions)
        checks['results_visible']=window.result_table.rowCount()>0 and window.result_tree.topLevelItemCount()>0
        snapshot.update(input_sha256=digest(data),output_sha256=semantic_digest(r.output),tables=len(r.output.tables))
        window.inspector.show_flight();dialog.preview()
        window.editor.appendPlainText('')
        checks['edits_invalidate_preview_and_results']=(not dialog.apply_button.isEnabled() and
            dialog.values.rowCount()==0 and window.result_table.rowCount()==0 and not window.export_button.isEnabled())
        dialog.close()
        result=dict(passed=all(checks.values()),checks=checks,snapshot=snapshot,build=window.build_info)
    except Exception as exc:
        result=dict(passed=False,checks=checks,error=str(exc),snapshot=snapshot)
    window.close();app.processEvents();write_json(path,result)
    return 0 if result['passed'] else 1
