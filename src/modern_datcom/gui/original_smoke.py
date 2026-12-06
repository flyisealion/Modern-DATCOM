"""Actual bundled-engine / GUI / export smoke, usable from source and frozen exe."""
from pathlib import Path
import json
import math
import time
from PySide6.QtTest import QTest
from modern_datcom.native_backend import digest, write_json
from modern_datcom.validation.parser import semantic_digest
from modern_datcom.native_input import common_aircraft_deck
from .native_coefficient_table import SYMBOL, MEANING, VALUE
from modern_datcom.native_quantity_report import quantity_report
from modern_datcom.native_aircraft_examples import AIRCRAFT_DIR, AIRCRAFT_EXAMPLES
from modern_datcom.native_study import BWHV
from modern_datcom.validation.workbench_fixture import CLEAN_DECK


def smoke_aircraft(app, window, path):
    """Load each public example through the Open menu and run the bundled engine."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    window.archive_root = path.parent / "runs"
    window.show()
    app.processEvents()
    snapshot = {}
    try:
        assert not window.editor.toPlainText()
        assert window.tabs.currentWidget() is window.input_page
        submenu = next(a.menu() for a in window.open_menu.actions() if a.menu() is window.samples_menu)
        for model in AIRCRAFT_EXAMPLES:
            assert window.sample_actions[model.filename] in submenu.actions()
            window.sample_actions[model.filename].trigger()
            deck = (window.root / AIRCRAFT_DIR / model.filename).read_bytes()
            assert window.original_bytes == deck and window.lifecycle.result is None
            inspector = window.inspector
            engine_input = window.input_bytes()
            cases = len(inspector.cases)
            assert cases == {"CH650.mdair": 4, "Me262A1a.mdair": 12}[model.filename]
            schedule = list(inspector.cases[0].vector("FLTCON", "ALSCHD"))
            inspector.shape_mode.setCurrentIndex(1)
            app.processEvents()
            deadline = time.monotonic() + 45
            while inspector.profile_jobs:
                if time.monotonic() > deadline:
                    raise TimeoutError("Airfoil preview: "+model.title)
                QTest.qWait(20)
            assert inspector.canvas.isVisible() and inspector.canvas.scene.faces
            assert inspector.profile_codes and all(inspector.profiles.get(c) for c in inspector.profile_codes.values())
            assert inspector.shape.grab().save(str(path.parent / (Path(model.filename).stem+"-three-view.png")))
            inspector.open_projection("front")
            assert inspector.view_picker.currentData() == "front"
            assert window.input_bytes() == engine_input
            window.run_button.trigger()
            deadline = time.monotonic() + 90
            while window.worker is not None and window.worker.isRunning():
                if time.monotonic() > deadline:
                    window.cancel_run()
                    raise TimeoutError(model.title)
                QTest.qWait(20)
            app.processEvents()
            if window.lifecycle.state != "RESULT_CURRENT":
                raise ValueError(window.status.text())
            table = window.current_table
            assert table.kind == "static" and table.context["configuration"] == BWHV
            assert window.result_table.rowCount() == len(schedule) and window.excel_button.isEnabled()
            rows = [{k: row["values"][k]["value"] for k in ("ALPHA", "CL", "CD", "CM", "CN", "CA")}
                    for row in table.rows]
            assert [r["ALPHA"] for r in rows] == schedule
            assert all(isinstance(v, (int, float)) and math.isfinite(v) for r in rows for v in r.values())
            snapshot[model.filename] = dict(input_sha256=digest(deck), engine_input_sha256=digest(engine_input), cases=cases, rows=rows,
                output_sha256=semantic_digest(window.lifecycle.result.output))
        report = dict(passed=True, snapshot=snapshot)
    except Exception as exc:
        import traceback
        report = dict(passed=False, snapshot=snapshot, error=traceback.format_exc())
    write_json(path, report)
    window.close()
    app.processEvents()
    return 0 if report["passed"] else 1


def wait_for_result(app, window):
    end = time.monotonic() + 90
    while window.worker is not None and window.worker.isRunning():
        if time.monotonic() > end:
            window.cancel_run()
            raise TimeoutError('GUI worker smoke timeout')
        app.processEvents()
        QTest.qWait(10)
    app.processEvents()
    if window.lifecycle.state != 'RESULT_CURRENT':
        raise AssertionError(window.status.text())


def smoke_input(app, window, path):
    """Verify the loaded user deck through the same GUI run action as an interactive run."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    window.archive_root = path.parent / 'runs'
    try:
        if not window.editor.toPlainText().strip():
            raise ValueError('入力ファイルを開けませんでした。')
        if getattr(window,"smoke_all_controls",False):
            window.all_controls_button.trigger()
        else:
            window.start_run()
        wait_for_result(app, window)
        result = window.lifecycle.result
        report = dict(passed=True, input_name=window.input_name, archive=str(result.archive),
                      input_sha256=result.metadata['input_sha256'], input_errors=result.metadata['input_errors'],
                      output_sha256=semantic_digest(result.output), tables=len(result.output.tables))
        power_views = {}
        for index, table in enumerate(result.output.tables):
            label = window.table_labels[index].power
            if not label or label in power_views or table.kind != "static":
                continue
            node = window.result_tree.leaves[index]
            window.result_tree.setCurrentItem(node)
            window.quantity_picker.setCurrentText("CM")
            window.result_table.selectRow(0)
            app.processEvents()
            assert label in node.text(0) and label in window.table_picker.currentText()
            assert label in window.context_label.text() and label in window.plot.caption
            assert window.current_table is table and window.plot.source_table is table
            raw = table.rows[0]["values"]["CM"]["raw"].strip()
            assert window.result_table.item(0, table.columns.index("CM")).text() == (raw or "— (blank)")
            assert json.loads(window.details.toPlainText())["source_line"] == table.rows[0]["line"]
            power_views[label] = dict(table=index+1, cm_printed=raw, lines=table.context.get("power_effect_lines", {}))
        report["power_views"] = power_views
        inspector=window.inspector
        authored=window.input_bytes()
        window.free_cg_button.trigger()
        envelope=window.free_cg_window
        rows=[i for i,(_,_,info) in enumerate(envelope.options) if "table" in info and "case_index" in info]
        if rows:
            index=next((i for i in rows if envelope.options[i][2]["alpha_deg"]==0),rows[0])
            envelope.context.setCurrentIndex(index)
            app.processEvents()
            assert envelope.side.frame() is not None or not inspector.model_canvas.faces
            assert envelope.options[index][2]["output_sha256"]==result.output.source_sha256
            assert "free_np" not in envelope.result.positions
            report["stick_free_current"] = dict(inputs=envelope.result.inputs,evidence=envelope.result.evidence,
                actual_side_mesh=envelope.side.frame() is not None)
        assert all("資料例" not in name and not info.get("example") for name,_,info in envelope.options)
        manual=next(i for i,(_,_,info) in enumerate(envelope.options) if not info)
        envelope.context.setCurrentIndex(manual)
        assert envelope.side.frame() is None
        assert not envelope.result.positions and not envelope.confirm.isChecked()
        report["stick_free_conditions"] = dict(count=envelope.context.count(), manual_empty=True)
        envelope.close()
        rendered=[]
        for index,case in enumerate(inspector.cases):
            if not any(f.group in ('SYMFLP','ASYFLP') for f in case.fields):
                continue
            inspector.control_bar.case_picker.setCurrentIndex(index)
            bar=inspector.control_bar
            if not bar.device or not inspector.model_canvas.hinges:
                continue
            inspector.shape.resize(1420,900)
            inspector.shape.show()
            deadline=time.monotonic()+8
            while inspector.profile_jobs and time.monotonic()<deadline:
                QTest.qWait(40)
            row=max(range(len(bar.device.angles)),key=lambda i:max(map(abs,bar.device.angles[i])))
            bar.angles.setCurrentIndex(row)
            assert len(inspector.model_canvas.hinges)==2
            assert any(part==bar.device.kind for part,_ in inspector.model_canvas.faces)
            for mode,key in enumerate(('3d','three-view')):
                inspector.shape_mode.setCurrentIndex(mode)
                app.processEvents()
                assert inspector.shape.grab().save(str(path.parent/f'case-{index+1}-{bar.device.kind}-{key}.png'))
            rendered.append(dict(case=index+1,device=bar.device.kind,angles=bar.device.angles[row]))
        assert authored==window.input_bytes()
        if window.fixed_stick.isChecked():
            info = result.metadata['fixed_stick']
            assert info['available_points'] > 0, info['reason']
            entries = [r for r in window.all_quantities.model.rows if r.analysis_trace and r.coefficient.value is not None]
            derivatives=[r for r in entries if r.key in ("X_NP","SM")]
            assert len(derivatives) == 2 * info['available_points']
            if getattr(window,"smoke_all_controls",False):
                assert {"X_NP","SM","CM","CN","CL","CD","CA"} <= {r.key for r in entries}
            for group in info['tables']:
                if any(pt['x_np'] is not None for pt in group['points']):
                    assert any(r.analysis_trace.get('reference',{}).get('control')==group['control']
                               and group['control'] in r.condition for r in entries)
            window.select_report_quantity(derivatives[0])
            assert 'stencil_alpha_cm_cn' in window.details.toPlainText()
            workbook = path.parent/'fixed-stick-results.xlsx'
            window.export_excel_to(workbook)
            import zipfile
            with zipfile.ZipFile(workbook) as xlsx:
                assert '舵固定解析' in xlsx.read('xl/workbook.xml').decode('utf8')
                if info.get("automatic_controls"):
                    assert '重心範囲' in xlsx.read('xl/workbook.xml').decode('utf8')
            report['fixed_stick'] = dict(tables=info['tables'],skipped=info['skipped'],
                        input_sha256=info['input_sha256'], raw_output_sha256=info['output_sha256'],
                        observer_output_sha256=info['observer_output_sha256'], workbook=str(workbook))
        if result.metadata.get("level_flight"):
            import csv
            import zipfile
            flights = result.metadata["level_flight"]
            lift_rows = [row for row in window.all_quantities.model.rows if row.key == "CL_REQUIRED"]
            assert [row.coefficient.value for row in lift_rows] == [f["cl_required"] for f in flights]
            window.select_report_quantity(lift_rows[0])
            assert "weight_n" in window.details.toPlainText()
            with (result.archive/"level-flight.csv").open(encoding="utf-8-sig", newline="") as stream:
                assert len(list(csv.DictReader(stream))) == len(lift_rows)
            book = window.export_excel_to(path.parent/"level-flight.xlsx")
            with zipfile.ZipFile(path.parent/"level-flight.xlsx") as archive:
                assert "水平飛行" in archive.read("xl/workbook.xml").decode("utf8")
            report["level_flight"] = flights
        if rendered:
            report['control_previews']=rendered
    except Exception as exc:
        report = dict(passed=False, error=str(exc))
    write_json(path, report)
    window.close()
    app.processEvents()
    return 0 if report['passed'] else 1


def smoke_native(app, window, path, fixture_root):
    path=Path(path).resolve();path.parent.mkdir(parents=True,exist_ok=True)
    window.archive_root=path.parent/'runs';window.show();app.processEvents()
    snapshots=[];checks={}
    def wait():
        wait_for_result(app, window)
    try:
        if window.engine is None:raise AssertionError(window.engine_label.text())
        engine=window.engine
        for sample in ('ex3','ex5'):
            window.load_path(fixture_root/'references/validation/windows'/(sample.upper()+'.INP'))
            original=window.input_bytes()
            if sample=='ex3':
                inspector=window.inspector
                checks['case_shape']=all(c.status=='DRAWN' for c in inspector.canvas.model.components)
                checks['3d_default']=inspector.model_canvas.isVisible() and bool(inspector.model_canvas.faces)
                inspector.shape.resize(1100,850)
                app.processEvents()
                checks['compact_shape_header']=(inspector.shape_case.height() <=
                    inspector.shape_case.heightForWidth(inspector.shape_case.width()) + 2 and
                    inspector.model_canvas.height() > .7 * inspector.shape.height())
                inspector.shape_mode.setCurrentIndex(1)
                checks['three_view_switch']=inspector.canvas.isVisible()
                inspector.shape_mode.setCurrentIndex(0)
                inspector.explain('wing.root_chord',navigate=True)
                checks['dimension_to_input']=window.editor.textCursor().selectedText()=='1.16'
                row=next(i for i,f in enumerate(inspector.cases[0].fields)
                    if f.group=='WGPLNF' and f.name=='CHRDR')
                checks['root_chord_definition']='翼根弦長' in inspector.fields.item(row,3).text()
                cg=next(i for i,f in enumerate(inspector.cases[0].fields) if (f.group,f.name)==('SYNTHS','XCG'))
                wing_cell=inspector.fields.item(row,2)
                cg_cell=inspector.fields.item(cg,2)
                checks['input_value_categories']=(wing_cell.background()!=cg_cell.background() and
                    '部品設定と連動' in wing_cell.toolTip() and '個別入力' in cg_cell.toolTip())
                inspector.fields.scrollToItem(cg_cell,inspector.fields.ScrollHint.PositionAtTop)
                window.editor.centerCursor()
                window.grab().save(str(path.with_name('input-colours.png')))
                next(a for a in inspector.length_units.options.actions() if a.data()=='m').trigger()
                checks['metric_edit_display']=inspector.fields.item(row,2).text()=='0.353568 m'
                inspector.angle_units.options.actions()[1].trigger()
                angle_row=next(i for i,f in enumerate(inspector.cases[0].fields) if f.name=='SAVSI')
                checks['radian_display']=inspector.fields.item(angle_row,2).text().endswith(' rad')
                checks['unit_switch_preserves_input']=window.input_bytes()==original
                window.tabs.setCurrentWidget(window.results_page)
                checks['shape_visible_in_results']=inspector.shape.isVisible()
                inspector.shape.close()
                window.open_shape.trigger()
                checks['shape_reopened']=inspector.shape.isVisible()
                inspector.length_units.options.actions()[0].trigger()
                inspector.angle_units.options.actions()[0].trigger()
                inspector.replace_assignment(row,'1.20')
                checks['field_edit']=b'CHRDR=1.20' in window.input_bytes() and '1.20' in inspector.measure.text()
                inspector.picker.setCurrentIndex(1)
                checks['inherited_case_label']=inspector.canvas.model is None and 'SAVE' in inspector.conditions.text()
                checks['inherited_case_clears_3d']=not inspector.model_canvas.faces
                inspector.picker.setCurrentIndex(3)
                prop_parts = [part for part, _ in inspector.model_canvas.faces]
                checks['saved_propeller_and_airframe'] = ('wing' in prop_parts and 'body' in prop_parts
                    and prop_parts.count('prop_outline') == 44 and 'jet' not in prop_parts)
                inspector.open_projection('iso')
                app.processEvents()
                inspector.shape.grab().save(str(path.with_name('propeller-3d.png')))
                inspector.picker.setCurrentIndex(4)
                jet_parts = {part for part, _ in inspector.model_canvas.faces}
                checks['jet_replaces_propeller'] = {'jet','jet_rim','jet_guide','wing','body'} <= jet_parts and 'prop_outline' not in jet_parts
                inspector.shape_mode.setCurrentIndex(1)
                app.processEvents()
                checks['jet_orthographic_scene'] = inspector.canvas.scene is inspector.model_canvas and inspector.canvas.isVisible()
                inspector.shape.grab().save(str(path.with_name('jet-three-view.png')))
                inspector.open_projection('iso')
                app.processEvents()
                inspector.shape.grab().save(str(path.with_name('jet-3d.png')))
                browser = inspector.geometry_browser
                browser.select_part('jet')
                original_jet = window.input_bytes()
                row = browser.keys.index(('JETPWR','JEALOC'))
                browser.table.item(row,1).setText('0.75')
                checks['engine_component_edit'] = (browser.present and browser.effective_case.scalar('JETPWR','JEALOC')==.75
                    and ('jet_guide' in {part for part,_ in inspector.model_canvas.faces}))
                browser.translate('jet',.3048,0.)
                checks['jet_inlet_outlet_move_together'] = (browser.effective_case.scalar('JETPWR','JIALOC')==1.
                    and browser.effective_case.scalar('JETPWR','JEALOC')==1.75)
                window.editor.undo()
                window.editor.undo()
                checks['engine_component_undo'] = window.input_bytes()==original_jet
                browser.select_part('wing')
                window.load_bytes(original,'ex3.inp')
                inspector.picker.setCurrentIndex(0)
                app.processEvents()
                window.grab().save(str(path.with_name('aircraft-input.png')))
                inspector.shape.grab().save(str(path.with_name('aircraft-shape.png')))
            window.start_run();wait();result=window.lifecycle.result
            snapshots.append(dict(sample=sample,input_sha256=digest(original),
                semantic_sha256=semantic_digest(result.output),tables=len(result.output.tables),
                table_kinds=sorted({t.kind for t in result.output.tables}),
                cells=sum(len(r['values']) for t in result.output.tables for r in t.rows)))
            si=next(i for i,t in enumerate(result.output.tables) if t.kind=='static')
            if sample=='ex3':
                tree = window.result_tree
                checks['whole_selected_at_first_flight'] = (window.table_picker.currentIndex()==10 and
                    window.current_table is result.output.tables[10] and "機体全体" in window.context_label.text())
                checks['japanese_result_groups'] = ([tree.leaves[i].parent().text(0) for i in (0,7,10,11)] ==
                    ["部品単体","部品の組合せ","機体全体","機体全体"] and
                    "吹き下ろし" in tree.leaves[11].text(0) and "例題3・ケース1" in tree.topLevelItem(0).text(0))
                checks['japanese_flight_and_original_heading'] = ("1/ft" in tree.leaves[10].parent().parent().text(0)
                    and result.output.tables[10].context["configuration"] in tree.leaves[10].toolTip(0))
                app.processEvents()
                window.grab().save(str(path.with_name('whole-aircraft-results.png')))
                tree.setCurrentItem(tree.leaves[0])
                checks['part_selects_its_table'] = (window.current_table is result.output.tables[0]
                    and window.table_picker.currentText().startswith("部品単体") and "胴体" in window.context_label.text())
                window.table_picker.setCurrentIndex(7)
                checks['combined_table_selection'] = (tree.currentItem() is tree.leaves[7]
                    and window.context_label.text().startswith("部品の組合せ"))
                si=next(i for i,t in enumerate(result.output.tables) if t.kind=='static' and
                    t.context['configuration']=='WING-BODY-HORIZONTAL TAIL-VERTICAL TAIL-TWIN VERTICAL PANEL CONFIGURATION')
            window.result_tree.setCurrentItem(window.result_tree.leaves[si])
            checks[sample+'_tree_selection']=window.table_picker.currentIndex()==si
            window.quantity_picker.setCurrentText('CM')
            window.result_table.selectRow(0);app.processEvents()
            checks[sample+'_table']=window.result_table.rowCount()>0
            checks[sample+'_plot']=any(p is not None for p in window.plot.points)
            checks[sample+'_details']='original_output_line' in window.details.toPlainText()
            checks[sample+'_raw']='END OF JOB' in window.raw_output.toPlainText()
            checks[sample+'_logs']='returncode' in window.logs.toPlainText()
            destination=window.export_to(path.parent/'exports')
            checks[sample+'_export']=(destination/'parsed.json').is_file() and bool(list(destination.glob('*.csv')))
            excel=window.export_excel_to(path.parent/(sample+'-results.xlsx'))
            from zipfile import ZipFile
            from xml.etree import ElementTree as ET
            from dataclasses import asdict
            with ZipFile(excel) as archive:
                xml=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
                ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                checks[sample+'_excel_complete']=len(xml.findall('s:sheetData/s:row',ns))==len(quantity_report(result.output))+4
                checks[sample+'_excel_numeric_cells']=bool(xml.findall('.//s:c[@t="n"]',ns) or
                    [c for c in xml.findall('.//s:c',ns) if c.get('t') is None and c.find('s:v',ns) is not None])
            snapshots[-1]['quantity_report_sha256']=digest(json.dumps(
                [asdict(r) for r in quantity_report(result.output)],ensure_ascii=False,sort_keys=True).encode('utf8'))
            window.table_views.setCurrentWidget(window.all_quantities)
            window.all_quantities.search.setText('ヒンジ' if sample=='ex5' else '静的余裕')
            checks[sample+'_all_quantities_search']=window.all_quantities.proxy.rowCount()>0
            window.all_quantities.table.setCurrentIndex(window.all_quantities.proxy.index(0,0))
            checks[sample+'_all_quantities_details']='quantity' in window.details.toPlainText()
            app.processEvents()
            window.grab().save(str(path.with_name(sample+'-all-quantities.png')))
            window.table_views.setCurrentWidget(window.coefficient_list)
            checks[sample+'_input_bytes']=(result.archive/'input.inp').read_bytes()==original
            if sample=='ex3':
                window.tabs.setCurrentWidget(window.results_page)
                window.table_picker.setCurrentIndex(0)
                view=window.coefficient_list
                observed=window.current_table.rows
                view.angle.setCurrentIndex(1)
                checks['coefficient_symbols_and_values']=(view.isVisible() and
                    view.grid.item(0,VALUE).text()==observed[1]['values']['CD']['raw'].strip()
                    and view.grid.cellWidget(0,SYMBOL).text()=='<i>C</i><sub><i>D</i></sub>'
                    and '抗力' in view.grid.item(0,MEANING).text())
                view.grid.setCurrentCell(window.current_table.columns.index('CMA')-1,0)
                checks['coefficient_graph_and_angle_binding']=(window.plot.quantity=='CMA' and
                    window.result_table.currentRow()==1)
                app.processEvents()
                window.grab().save(str(path.with_name('coefficient-symbols.png')))
                window.table_views.setCurrentWidget(window.result_table)
                app.processEvents()
                table=window.result_table
                label=window.context_label
                checks['case_label_fits_text']=(label.height() <= label.fontMetrics().height()+2 and
                                                 label.text() in label.toolTip())
                checks['multiple_complete_rows_with_graph']=table.viewport().height()>=6*table.rowHeight(0)
                window.grab().save(str(path.with_suffix('.png')))
                with_graph=table.viewport().height()
                quantity=window.quantity_picker.currentText()
                points=window.plot.points
                window.show_plot.click()
                app.processEvents()
                checks['table_fills_graph_space']=(table.viewport().height()>with_graph and
                    window.plot.isHidden() and not window.quantity_picker.isEnabled())
                window.grab().save(str(path.with_name('table-only.png')))
                window.show_plot.click()
                app.processEvents()
                checks['restore_graph_and_selection']=(window.plot.isVisible() and window.quantity_picker.isEnabled()
                    and window.plot.points==points and window.quantity_picker.currentText()==quantity)
        examples=fixture_root/'data/aircraft_configurations'
        for name in ('ex3_clean','ex3_tail_lift'):
            generated=common_aircraft_deck(json.loads((examples/(name+'.json')).read_text(encoding='utf8')),damp=True)
            window.load_bytes(generated.data,name+'_generated.inp');window.start_run();wait()
            result=window.lifecycle.result
            checks[name+'_json_deck_runs']=result.successful
            snapshots.append(dict(sample=name+'_json_generated',input_sha256=digest(generated.data),
                semantic_sha256=semantic_digest(result.output),tables=len(result.output.tables),
                table_kinds=sorted({t.kind for t in result.output.tables}),
                cells=sum(len(r['values']) for t in result.output.tables for r in t.rows)))
        ex4 = fixture_root/'references/validation/windows/EX4.INP'
        first_case = ex4.read_bytes().split(b'NEXT CASE',1)[0]
        window.load_bytes(b'PART\n' + first_case + b'NEXT CASE\n','airfoil-test.inp')
        inspector = window.inspector
        inspector.airfoil_surface.setCurrentIndex(0)
        checks['read_naca_6_series'] = inspector.airfoil_number.text() == '65A004'
        window.load_bytes(b'PART\n' + generated.data, 'airfoil-test.inp')
        inspector.airfoil_number.setText('NACA 2412')
        inspector.airfoil_apply.click()
        inspector.airfoil_surface.setCurrentIndex(1)
        inspector.airfoil_number.setText('0012')
        inspector.airfoil_apply.click()
        window.start_run()
        wait()
        output = window.raw_output.toPlainText()
        checks['wing_and_tail_naca_processed'] = all(s in output for s in
            ('NACA 2412','NACA 0012','UPPER ABSCISSA','WING SECTION DEFINITION','HORIZONTAL TAIL SECTION DEFINITION'))
        deadline = time.monotonic()+15
        while inspector.profile_jobs and time.monotonic()<deadline:
            QTest.qWait(30)
        # Compare every loft input to the actual aircraft run (the independent
        # preview query must return the same AIRFOL section in normalized units).
        lines = output.splitlines()
        for code in ('2412','0012'):
            header = next(i for i,line in enumerate(lines) if line.strip()=='NACA '+code)
            rows = inspector.profiles.get(code) or ()
            checks['shape_coordinates_'+code] = bool(rows) and all(
                tuple(map(float, lines[header+2+j].split()[:4])) == row for j,row in enumerate(rows))
        inspector.shape.grab().save(str(path.with_name('aircraft-sections.png')))
        # Display-only edit to the current test deck. Exercise both independent
        # NACA bindings and TWISTA through the same editor as a manual edit.
        fins = (b" $SYNTHS XV=3.34, XVF=3.85, ZVF=0.0$\n"
                b" $VTPLNF TYPE=1., CHRDR=1.02, CHRDTP=.42, SSPN=.849,\n"
                b"  SSPNE=.63, SAVSI=28.1, CHSTAT=.25$\n"
                b" $VFPLNF TYPE=1., CHRDR=.63, CHRDTP=.22, SSPN=.48,\n"
                b"  SSPNE=.36, SAVSI=24., CHSTAT=.25$\n"
                b"NACA-V-4-0012\nNACA-F-4-2412\n $WGPLNF TWISTA=-6.$\n")
        window.load_bytes(window.input_bytes().replace(b'NEXT CASE',fins+b'NEXT CASE',1),'shape-demo.inp')
        deadline = time.monotonic()+10
        while inspector.profile_jobs and time.monotonic()<deadline:
            QTest.qWait(25)
        parts = {part for part,face in inspector.model_canvas.faces}
        checks['opposing_vertical_panels'] = {'vertical','ventral'} <= parts
        checks['separate_V_F_profiles'] = (inspector.profile_codes.get('vertical')=='0012' and
            inspector.profile_codes.get('ventral')=='2412' and bool(inspector.profiles.get('0012'))
            and bool(inspector.profiles.get('2412')))
        checks['edited_wing_twist'] = any(p.part=='wing' and p.twist==-6 for p in inspector.shape_panels)
        inspector.shape.grab().save(str(path.with_name('vertical-fin-twist.png')))
        inspector.geometry_browser.select_part('wing')
        inspector.shape.grab().save(str(path.with_name('geometry-editor.png')))
        canvas=inspector.model_canvas
        solid=canvas.grab().toImage()
        mesh_input=window.input_bytes()
        inspector.surface_style.setCurrentIndex(inspector.surface_style.findData('mesh'))
        mesh=canvas.grab().toImage()
        checks['surface_mesh_all_parts']=(mesh!=solid and
            {part for part,_ in canvas.picked_faces}=={'body','wing','tail','vertical','ventral'})
        inspector.shape.grab().save(str(path.with_name('surface-mesh.png')))
        inspector.surface_style.setCurrentIndex(inspector.surface_style.findData('wire'))
        wire=canvas.grab().toImage()
        checks['wireframe_render']=(wire!=solid and wire!=mesh and window.input_bytes()==mesh_input)
        inspector.shape.grab().save(str(path.with_name('wireframe.png')))
        inspector.surface_style.setCurrentIndex(inspector.surface_style.findData('mesh'))
        window.load_bytes(generated.data,'shape-editor-run.inp')
        browser=inspector.geometry_browser
        row=browser.keys.index(('WGPLNF','CHRDR'))
        browser.table.item(row,1).setText('1.20')
        checks['component_editor_root_chord']=browser.case.scalar('WGPLNF','CHRDR')==1.20
        from PySide6.QtCore import Qt, QPoint
        inspector.drag_mode.setCurrentIndex(inspector.drag_mode.findData('x'))
        canvas=inspector.model_canvas
        for part in ('wing','body'):
            canvas.repaint()
            pos=next(p for name,poly in reversed(canvas.picked_faces) if name==part
                     for p in [poly.boundingRect().center().toPoint()] if canvas.pick_part(p)==part)
            end=pos+QPoint(8,0)
            before=browser.case
            QTest.mousePress(canvas,Qt.MouseButton.LeftButton,pos=pos)
            QTest.mouseMove(canvas,end)
            QTest.mouseRelease(canvas,Qt.MouseButton.LeftButton,pos=end)
            new=browser.case
            checks['drag_'+part]=(new.scalar('SYNTHS','XW')>before.scalar('SYNTHS','XW') if part=='wing'
                                  else new.vector('BODY','X')[0]>before.vector('BODY','X')[0])
        inspector.shape.grab().save(str(path.with_name('move-components.png')))
        window.start_run()
        wait()
        edited_run=window.lifecycle.result
        checks['component_editor_engine_run']=(edited_run.successful and
            (edited_run.archive/'input.inp').read_bytes()==window.input_bytes())
        window.editor.appendPlainText('')
        checks['edit_invalidates_every_view']=(window.lifecycle.result is None and window.result_table.rowCount()==0
            and not window.plot.points and not window.details.toPlainText() and not window.export_button.isEnabled()
            and not window.excel_button.isEnabled() and window.all_quantities.model.rowCount()==0
            and window.result_tree.topLevelItemCount()==0)
        try:window.export_to(path.parent/'must-not-export');checks['stale_export_rejected']=False
        except ValueError:checks['stale_export_rejected']=True
        # Exercise the same lesson, graph export and design-copy actions students use.
        window.load_bytes(b'',"empty.inp")
        window.tabs.setCurrentWidget(window.input_page)
        app.processEvents()
        window.grab().save(str(path.with_name('start.png')))
        window.sample_actions['CH650.mdair'].trigger()
        checks['sample_menu_opened']=(len(window.inspector.cases)==4 and window.input_name=='CH650.mdair')
        window.load_bytes(CLEAN_DECK.encode("ascii"), "study-fixture.inp")
        window.study.mode.setCurrentIndex(1)
        window.study.quantity.setCurrentText('CM')
        window.study_on_finish=True
        window.start_run();wait()
        study=window.study
        checks['lesson_tail_pair']=(window.tabs.currentWidget() is study and len(study.curves)==2
                                   and study.curves[0].points!=study.curves[1].points)
        study.plot.repaint()
        pos=next(pos for pos,series,row in study.plot.hits if (series,row)==(1,4))
        QTest.mouseClick(study.plot,Qt.MouseButton.LeftButton,pos=pos.toPoint())
        checks['lesson_point_context']=('Cmα' in study.point.text() and '1/degree' in study.point.text()
                                       and '8°' in study.point.text())
        app.processEvents()
        window.grab().save(str(path.with_name('tail-comparison.png')))
        lesson_excel=window.export_excel_to(path.parent/'lesson.xlsx')
        with ZipFile(lesson_excel) as book:
            chart=ET.fromstring(book.read('xl/charts/chart1.xml'))
            checks['lesson_excel_chart']=len(chart.findall('.//{http://schemas.openxmlformats.org/drawingml/2006/chart}ser'))==2
        snapshots.append(dict(study='lesson',series=[c.points for c in study.curves]))
        study.pin_current()
        from modern_datcom.native_study import read_baseline
        restored,deck=read_baseline(study.base_result.archive/'run.json')
        checks['reopen_saved_baseline']=restored.output.source_sha256==study.result.output.source_sha256
        study.duplicate()
        window.inspector.geometry_browser.commit({('SYNTHS','XCG'):['8.10']})
        checks['modified_design_requires_run']=not study.curves and not study.save.isEnabled()
        window.start_run();wait()
        checks['baseline_comparison']=len(study.curves)==2 and '8.000' in study.curves[0].name and '8.100' in study.curves[1].name
        snapshots.append(dict(study='cg_change',series=[c.points for c in study.curves]))
        window.inspector.dimension.setCurrentIndex(window.inspector.dimension.findData('wing.exposed_semispan'))
        app.processEvents()
        window.inspector.shape.grab().save(str(path.with_name('span-dimension.png')))
        window.load_bytes(b'CASEID INVALID BODY\n $BODY NX=3, X=0,1,2, R=0,.1$\nNEXT CASE\n')
        window.start_run()
        checks['precheck_blocks_and_routes']=window.lifecycle.state=='INPUT_INVALID' and window.precheck.findings[0].target=='body'
        window.precheck.close()
        # Exercise the displayed model and image loader in the installed Qt runtime.
        from PySide6.QtGui import QImage, QColor
        from .projection_images import read_image
        deck = b'DIM M\n $BODY NX=3,X=0,2,4,R=0,1,.2,ZU=.4,1.6,.9,ZL=.4,-.4,.5$\nNEXT CASE\n'
        window.load_bytes(deck)
        inspector.shape_mode.setCurrentIndex(1)
        canvas = inspector.canvas
        rings = [p.points for p in canvas.model.paths if p.role=='station_ring']
        checks['asymmetric_body_envelope'] = (len(rings)==3 and abs(min(p[2] for p in rings[1])+.4)<1e-12
                                               and max(p[2] for p in rings[1])==1.6)
        image = QImage(160,80,QImage.Format.Format_RGB32)
        image.fill(QColor('#a1cce0'))
        image_path = path.with_name('underlay-source.png')
        assert image.save(str(image_path))
        before = canvas.grab().toImage()
        canvas.set_image('left',read_image(image_path),str(image_path))
        checks['three_view_underlay'] = canvas.grab().toImage()!=before and window.input_bytes()==deck
        controls = inspector.image_settings
        controls.view.setCurrentIndex(controls.view.findData("left"))
        layer = canvas.images["left"]
        starting_width = layer.width
        controls.enlarge.click()
        controls.controls["angle_deg"].setValue(32.75)
        controls.order.setCurrentIndex(1)
        checks['three_view_image_transform'] = (layer.width == starting_width*1.25
              and layer.angle_deg == 32.75 and layer.in_front and window.input_bytes()==deck)
        canvas.grab().save(str(path.with_name('asymmetric-body-underlay.png')))
        window.load_bytes(CLEAN_DECK.encode("ascii"), "study-fixture.inp")
        inspector.geometry_browser.select_part('body')
        stations = inspector.geometry_browser.stations
        stations.select(3)
        original = window.input_bytes()
        stations.add.click()
        checks['body_station_insert'] = (stations.row==4 and len(stations.data.rings)==15
                                         and stations.data.columns['X'][4]==5.)
        inserted = window.input_bytes()
        stations.delete.click()
        checks['body_station_delete'] = len(stations.data.rings)==14
        window.editor.undo()
        checks['body_station_undo'] = window.input_bytes()==inserted
        window.editor.undo()
        assert window.input_bytes()==original
        stations.select(3)
        stations.add.click()
        stations.apply_value('R',1.6)
        from ..body_profiles import rounded_floor, active_profiles
        custom=rounded_floor(1.6,1.5,-1.2)
        assert inspector.geometry_browser.commit({},authored={stations.row:custom})
        checks['flat_floor_geometry']=(5. in active_profiles(inspector.geometry_browser.case)
                                      and bool(stations.data.columns['S']) and bool(stations.data.columns['P']))
        project=path.with_name('edited-body.mdair')
        window.write_input_file(project)
        window.load_path(project)
        inspector.geometry_browser.select_part('body')
        stations.select(4)
        checks['flat_floor_reopen']=5. in active_profiles(inspector.geometry_browser.case)
        from .body_profile_editor import ProfileDialog
        profile_view=ProfileDialog(stations,custom,'ft',5)
        profile_view.show()
        app.processEvents()
        assert profile_view.grab().save(str(path.with_name('body-profile-points.png')))
        profile_view.close()
        inspector.shape_mode.setCurrentIndex(0)
        inspector.drag_mode.setCurrentIndex(inspector.drag_mode.findData('rotate'))
        inspector.surface_style.setCurrentIndex(inspector.surface_style.findData('solid'))
        inspector.canvas.images.clear()
        inspector.shape.show()
        app.processEvents()
        assert inspector.shape.grab().save(str(path.with_name('body-stations-3d.png')))
        inspector.shape_mode.setCurrentIndex(1)
        app.processEvents()
        assert inspector.shape.grab().save(str(path.with_name('body-stations-three-view.png')))
        edited = window.input_bytes()
        window.start_run()
        wait()
        edited_run = window.lifecycle.result
        checks['body_station_native_run'] = (edited != original and b'!MD-BODY' not in edited and bool(window.current_table.rows)
            and (edited_run.archive/'input.inp').read_bytes()==edited)
        snapshots.append(dict(study='fuselage_station', input_sha256=digest(edited),
                              output_sha256=semantic_digest(edited_run.output)))
        result=dict(passed=all(checks.values()),checks=checks,snapshot=dict(backend='original-digital-datcom',
            engine_sha256=engine.sha256,source_sha256=engine.source_sha256,runtime_files=dict(engine.runtime_files),cases=snapshots),
            build=window.build_info,subagents_used=False)
    except Exception as exc:
        result=dict(passed=False,error=f'{type(exc).__name__}: {exc}',checks=checks)
    write_json(path,result);window.close();app.processEvents()
    return 0 if result['passed'] else 1
