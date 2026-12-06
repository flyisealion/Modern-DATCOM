"""Export observed Original DATCOM fields. No aerodynamic calculations or COM.

XlsxWriter is an application runtime dependency of the GUI extra. All numbers
come from the existing lossless parser, at the precision printed by DATCOM.
"""
from __future__ import annotations

from .ui_language import tr
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile

from .native_result_catalog import HEADERS, coefficient_records, symbol_parts
from .native_quantity_report import quantity_report
from .native_control_loads import FIELDS as HELD_LOADS
from .native_result_labels import KINDS, configuration_label, power_label, result_labels
from .validation.parser import FLIGHT_COLUMNS


RESULT_HEADERS = (*HEADERS, tr("迎角 α [deg]"), "Mach", tr("構成"), "CASEID", tr("表番号"),
                  tr("出力種別"), tr("原文印字"), tr("原文行"), tr("原文状態コード"), tr("操舵・動力等の条件"),
                  tr("機体区分"), tr("機体構成（日本語）"), tr("出力種別（日本語）"))


def printed_number_format(raw):
    """Use printed precision only; retain the original token in a separate cell."""
    token = raw.strip().upper().replace("D", "E")
    mantissa = token.split("E")[0]
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    return "0" + ("." + "0" * decimals if decimals else "") + ("E+00" if "E" in token else "")


def export_result_excel(result, path, *, build_info=None, curves=(), deck=""):
    """Atomically publish a workbook for a successful run (lifecycle checked by GUI)."""
    if not result.successful or result.output is None or not result.output.complete:
        raise ValueError(tr("完了した計算結果がありません。再計算してください。"))
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError(tr("Excel出力には .xlsx を指定してください。"))
    analysis = result.metadata.get("fixed_stick")
    flights = result.metadata.get('level_flight', ())
    report = quantity_report(result.output, analysis, flights)
    descriptions = {str(i): label for i,label in enumerate(result_labels(result.output,deck),1)}
    count = len(report)
    if count > 1_048_570:
        raise ValueError(tr("Excelの行数上限を超えます。入力ケースを分割してください。"))
    import xlsxwriter

    # Write beside the destination and replace only after a complete ZIP exists.
    # Failed/locked-file exports cannot leave a partially written destination.
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as file:
        temporary = Path(file.name)
    try:
        with xlsxwriter.Workbook(temporary, {"strings_to_formulas": False,
                                            "strings_to_urls": False}) as book:
            book.set_properties({"title": tr("Modern DATCOM 計算結果"), "author": "Modern DATCOM",
                                 "comments": "Original Digital DATCOM printed output and labelled additional calculations"})
            base = {"font_name": "Yu Gothic", "font_size": 11, "valign": "vcenter"}
            text = book.add_format(base)
            wrap = book.add_format({**base, "text_wrap": True})
            title = book.add_format({**base, "bold": True, "font_size": 15, "font_color": "#153C60"})
            head = book.add_format({**base, "bold": True, "text_wrap": True,
                                    "font_color": "#FFFFFF", "bg_color": "#244C70"})
            missing = book.add_format({**base, "font_color": "#845009", "bg_color": "#FFF2CC"})
            sub = book.add_format({"font_script": 2, "italic": True, "font_name": "Cambria"})
            normal = book.add_format({"italic": True, "font_name": "Cambria"})
            numeric_formats = {}

            def write_value(sheet, row, col, value, raw=""):
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    if not math.isfinite(value):
                        raise ValueError(tr("非有限値は数値セルに保存できません。原文状態を確認してください。"))
                    fmt = printed_number_format(raw) if raw.strip() else "0.###############"
                    if fmt not in numeric_formats:
                        numeric_formats[fmt] = book.add_format({**base, "num_format": fmt})
                    sheet.write_number(row, col, value, numeric_formats[fmt])
                elif value is not None:
                    sheet.write_string(row, col, str(value), text)

            sheet = book.add_worksheet(tr("係数一覧"))
            if flights:
                levels = book.add_worksheet(tr('水平飛行'))
                columns = ((tr('ケース'), 'case_id'), (tr('ケース番号'), 'case_number'), ('Mach', 'mach'),
                           (tr('機体重量 [N]'), 'weight_n'), (tr('静圧 [Pa]'), 'pressure_pa'), (tr('動圧 [Pa]'), 'q_pa'),
                           (tr('基準面積 [m²]'), 'sref_m2'), (tr('水平飛行の必要CL [無次元]'), 'cl_required'),
                           (tr('状態'), 'status'), (tr('Machの出典'), 'mach_source'), (tr('静圧の出典'), 'pressure_source'),
                           (tr('面積の出典'), 'area_source'), (tr('原版CL印字（照合用）'), 'original_cl_printed'),
                           (tr('原版印字の解釈'), 'original_note'))
                levels.write_row(0, 0, [label for label, key in columns], head)
                levels.freeze_panes(1, 2)
                levels.set_column(0, 0, 55)
                levels.set_column(1, len(columns)-1, 27)
                for row, flight in enumerate(flights, 1):
                    for col, (_, key) in enumerate(columns):
                        write_value(levels, row, col, flight[key])
            sheet.hide_gridlines(2)
            sheet.write(0, 0, tr("Original Digital DATCOM — 係数・微係数一覧"), title)
            sheet.write(1, 0, tr("全ケース・構成・飛行条件・迎角。フィルターで対象を絞り込めます。"), text)
            sheet.write(2, 0, tr("原版の係数は印字精度。追加解析の中立点・静的余裕には「舵固定解析」の根拠を参照してください。")
                        if analysis else tr("原版の係数は印字精度。NDM / NA / 空欄は原文の状態を保持します。"), text)
            sheet.set_row(0, 28)
            sheet.set_row(3, 32)
            for col, label in enumerate(RESULT_HEADERS):
                sheet.write(3, col, label, head)
            widths = [18, 62, 25, 17, 25, 32, 17, 12, 50, 52, 10, 24, 18, 12, 23, 28, 33, 49, 33]
            for col, width in enumerate(widths):
                sheet.set_column(col, col, width, text)
            sheet.freeze_panes(4, 3)
            sheet.set_zoom(85)
            row_number = 4
            for entry in report:
                record = entry.coefficient
                mach = entry.context.get("flight", {}).get("MACH", {}).get("value")
                runs = symbol_parts(record.symbol_html)
                if len(runs) > 1:
                    args = [item for string, is_sub in runs for item in (sub if is_sub else normal, string)]
                    sheet.write_rich_string(row_number, 0, *args, text)
                else:
                    sheet.write_string(row_number, 0, runs[0][0] if runs else "—", text)
                sheet.write_string(row_number, 1, record.meaning, wrap)
                sheet.write_string(row_number, 2, record.datcom_symbol, text)
                if record.value is None:
                    sheet.write_string(row_number, 3, record.display_value, missing)
                else:
                    write_value(sheet, row_number, 3, record.value, record.raw)
                sheet.write_string(row_number, 4, record.unit, wrap)
                sheet.write_string(row_number, 5, record.display_status, text if record.value is not None else missing)
                description = descriptions.get(entry.table_number)
                heading = entry.context.get("configuration")
                values = [record.alpha, mach, heading, entry.context.get("case_id"),
                          entry.table_number, entry.kind, record.raw, record.source_line or None, record.status, entry.condition,
                          description.scope if description else None, configuration_label(heading) if heading else None,
                          KINDS.get(entry.kind,entry.kind)]
                for col, value in enumerate(values, 6):
                    write_value(sheet, row_number, col, value)
                sheet.set_row(row_number, 46 if record.datcom_symbol == "XCP" else 32)
                row_number += 1
            sheet.autofilter(3, 0, row_number - 1, len(RESULT_HEADERS) - 1)

            conditions = book.add_worksheet(tr("計算条件"))
            if analysis:
                audit = book.add_worksheet(tr("舵固定解析"))
                audit.set_column(0, 1, 38)
                audit.set_column(2, 10, 18)
                audit.set_column(11, 12, 60)
                audit.set_column(13, 16, 34)
                audit.set_column(17, 18, 20)
                audit.set_column(19, 19, 48)
                audit.write_string(0,0,analysis["assumptions"])
                audit.write_string(1,0,analysis["reason"])
                audit.write_string(2,0," / ".join(analysis["sources"]))
                audit.write_row(4,0,[tr("ケース"),tr("表番号"),"Mach",tr("迎角 [deg]"),tr("長さ単位"),"XCG","CBARR",
                                     tr("主翼 MAC"),tr("中立点 X"),tr("静的余裕 [% MAC]"),tr("状態"),tr("根拠・条件"),tr("微分過程 (JSON)"),
                                     tr("固定した舵面・舵角"),tr("データ区分"),tr("出典"),tr("原版内部舵角 [deg]"),
                                     tr("固定舵角 全機 Cm"),tr("固定舵角 全機 CN"),tr("操舵元ケース"),
                                     tr("全機 CL"),tr("全機 CD"),tr("全機 CA"),tr("全機 CY"),tr("全機 Cl（ロール）"),tr("全機 Cn（ヨー）")],head)
                audit.set_column(20,25,22)
                n = 5
                for t in analysis["tables"]:
                    for pt in t["points"]:
                        audit.write_row(n,0,[t["case_id"],t["table"],t["mach"],pt["alpha"],t["unit"],t["xcg"],
                            t["cbarr"],t["gross_mac"],pt["x_np"],pt["sm_percent"],pt["status"],pt["reason"],
                            json.dumps(pt, ensure_ascii=False),t["control"],t.get("origin","Original DATCOM"),
                            t["source"],t.get("source_delta_deg"),pt.get("fixed_cm"),pt.get("fixed_cn"),
                            t.get("control_case",t["case_id"]),*(pt.get(field) for _,field,_ in HELD_LOADS)],text)
                        n += 1
                for skipped in analysis.get("skipped", []):
                    audit.write(n,0,skipped.get("case_id",""))
                    audit.write(n,1,skipped["table"])
                    audit.write_string(n,11,skipped["reason"]); n += 1
                audit.freeze_panes(5,2)
                if "cg_ranges" in analysis:
                    from .native_control_cg import LIMITS
                    cg = book.add_worksheet(tr("重心範囲"))
                    cg.write_string(0,0,LIMITS)
                    cg.write_row(2,0,[tr("ケース"),"Mach",tr("迎角 [deg]"),tr("長さ単位"),tr("重心前限"),tr("重心後限"),tr("要求SM [% MAC]"),
                                     tr("状態"),tr("制約"),tr("根拠・入力 (JSON)")],head)
                    cg.set_column(0,0,50)
                    cg.set_column(1,7,18)
                    cg.set_column(8,9,70)
                    cg.freeze_panes(3,1)
                    for i,item in enumerate(analysis["cg_ranges"],3):
                        cg.write_row(i,0,[item["case_id"],item["mach"],item["alpha"] if item["alpha"] is not None else tr("全非負迎角共通"),
                                item["unit"],item["forward"],item["aft"],item["min_margin_percent"],item["status"],
                                item["reason"],json.dumps(item,ensure_ascii=False)],text)
                    if not analysis["cg_ranges"]:
                        cg.write_string(3,0,tr("対象となる全機昇降舵ケースがありません。"))
            conditions.hide_gridlines(2)
            conditions.write(0, 0, tr("各出力表の条件・基準量（原文の単位を保持）"), title)
            conditions.write(1, 0, tr("同じCASEID・Machでも表番号で区別します。flight値の単位は「原文単位行」を参照してください。"), text)
            labels = (tr("表番号"), "CASEID", tr("構成"), tr("出力種別"), tr("微係数の単位規約"), tr("原文ヘッダー行"),
                      tr("原文単位行"), *FLIGHT_COLUMNS, tr("動力条件"))
            conditions.write_row(3, 0, labels, head)
            conditions.set_row(3, 32)
            conditions.set_column(0, 0, 10)
            conditions.set_column(1, 2, 60)
            conditions.set_column(3, 5, 24)
            conditions.set_column(6, 6, 70)
            conditions.set_column(7, len(labels) - 1, 22)
            for n, table in enumerate(result.output.tables, 1):
                context = table.context
                vals = [n, context.get("case_id"), context.get("configuration"), table.kind,
                        context.get("derivative_units") or "UNKNOWN", table.header_line, context.get("flight_units_raw")]
                for col, value in enumerate(vals):
                    write_value(conditions, n + 3, col, value)
                for col, key in enumerate(FLIGHT_COLUMNS, 7):
                    cell = context.get("flight", {}).get(key, {})
                    value = cell.get("value") if cell.get("status") == "value" else cell.get("raw", "")
                    write_value(conditions, n + 3, col, value, cell.get("raw", ""))
                write_value(conditions, n + 3, len(labels) - 1, power_label(context) or None)
            conditions.freeze_panes(4, 1)
            conditions.autofilter(3, 0, len(result.output.tables) + 3, len(labels) - 1)

            info = book.add_worksheet(tr("出力情報"))
            info.hide_gridlines(2)
            info.set_column(0, 0, 30)
            info.set_column(1, 1, 110, wrap)
            info.write_row(0, 0, [tr("項目"), tr("内容")], head)
            entries = {
                tr("作成時刻 UTC"): datetime.now(timezone.utc).isoformat(),
                tr("実行状態"): result.status, tr("実行メッセージ"): result.reason,
                tr("結果archive"): str(result.archive), tr("一覧行数"): count,
                tr("数値の精度"): tr("原版の係数は印字値。舵固定追加解析を選んだ場合、中立点と静的余裕は内部のCM・CNから求めた局所推定値です。"),
                tr("対象"): tr("static / dynamic / downwashと対応OUTPT2操舵表。比較一覧の未出力量も状態付きで掲載。未解析のTRIM・PART/DUMP等は原文出力シートを参照。"),
                tr("状態"): tr("NDM=方法なし、NA=非該当、blank=未出力、overflow=桁あふれ、nonfinite=非有限値。ゼロへ補完しません。"),
                tr("符号・単位"): tr("原版の符号とPER DEGREE / PER RADIANを保持。CN=法線力、CNB=ヨー、CL=揚力、CLB=ロール。"),
                tr("記号・意味の資料"): "Digital DATCOM Volume I §6.1.3 pp.94–95 / §6.1.4 p.96; INTERM / SWRITE",
                tr("原文出力SHA256"): result.output.source_sha256,
                tr("実行metadata"): json.dumps({k:v for k,v in result.metadata.items() if k!="fixed_stick"}, ensure_ascii=False, default=str),
                tr("アプリbuild"): json.dumps(build_info or {}, ensure_ascii=False, default=str),
            }
            for row, (key, value) in enumerate(entries.items(), 1):
                info.write(row, 0, key, text)
                # Build manifests can be large. Do not put the full file-hash inventory in a cell.
                if key == tr("アプリbuild"):
                    value = json.dumps({k: v for k, v in (build_info or {}).items()
                                        if k not in ("source_files", "runtime_resources")}, ensure_ascii=False, default=str)
                if len(str(value)) > 32767:
                    raise ValueError(tr("実行metadataがExcelセルの上限を超えます。JSON archiveを利用してください。"))
                info.write(row, 1, value, wrap)
                info.set_row(row, 60 if key in (tr("実行metadata"), tr("アプリbuild")) else 34)
            info.freeze_panes(1, 1)
            raw_sheet = book.add_worksheet(tr("原文出力"))
            raw_sheet.write_row(0, 0, [tr("原文行"), tr("DATCOM原文（未解析の出力も保持）")], head)
            raw_sheet.set_column(0, 0, 12)
            raw_sheet.set_column(1, 1, 145)
            mono = book.add_format({"font_name": "Consolas", "font_size": 10})
            for i, line in enumerate(result.output.raw_lines, 1):
                raw_sheet.write_number(i, 0, i)
                raw_sheet.write_string(i, 1, line, mono)
            raw_sheet.freeze_panes(1, 1)
            if curves:
                _write_study_chart(book, curves, head)
        os.replace(temporary, path)
    except xlsxwriter.exceptions.XlsxWriterException as exc:
        raise OSError(tr('Excelファイルを保存できません: {0}').format(exc)) from exc
    finally:
        temporary.unlink(missing_ok=True)
    return path


def _write_study_chart(book, curves, header_format):
    sheet=book.add_worksheet(tr("縦安定・設計比較"))
    sheet.activate()
    chart=book.add_chart({"type":"scatter","subtype":"straight_with_markers"})
    chart.set_title({"name":curves[0].quantity+tr(" – 迎角")})
    chart.set_x_axis({"name":tr("迎角 α [deg]")})
    chart.set_y_axis({"name":f"{curves[0].quantity} [{curves[0].unit}]"})
    chart.set_legend({"position":"bottom"})
    for index,c in enumerate(curves):
        col=3*index
        sheet.set_column(col,col+2,23)
        sheet.write_string(0,col,c.name)
        sheet.write_string(1,col,c.context)
        sheet.write_string(2,col,c.run)
        sheet.write(3,col,tr('原文見出し {0} 行').format(c.line))
        sheet.write_row(4,col,[tr("迎角 [deg]"),c.quantity+" ["+c.unit+"]",tr("原文状態")],header_format)
        for row,(alpha,value,raw,status) in enumerate(c.samples,5):
            sheet.write(row,col,alpha)
            sheet.write(row,col+1,value)
            sheet.write_string(row,col+2,status if status=="value" else status+" "+raw)
        if c.samples:
            color=("#1769b0","#af4711")[index]
            chart.add_series({"name":c.name,"categories":[sheet.name,5,col,4+len(c.samples),col],
                              "values":[sheet.name,5,col+1,4+len(c.samples),col+1],
                              "line":{"color":color,"dash_type":"dash" if index else "solid"},
                              "marker":{"type":"square" if index else "circle","size":4}})
    chart.show_blanks_as("gap")
    sheet.insert_chart(5,len(curves)*3+1,chart,{"x_scale":1.45,"y_scale":1.45})
