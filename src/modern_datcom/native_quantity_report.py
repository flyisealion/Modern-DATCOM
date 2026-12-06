"""Read-only quantity report over native output, including OUTPT2 control fields.

Does not change the pinned validation parser or synthesize unprinted derivatives.
Unreviewed layouts stay in the raw-output sheet instead of receiving guessed units.
"""
from .ui_language import tr
from dataclasses import dataclass, replace
from copy import deepcopy

from .native_result_catalog import CoefficientRecord, coefficient_records, comparison_quantities
from .native_control_loads import FIELDS as HELD_LOADS
from .native_result_labels import power_label
from .validation.parser import parse_cell, ParseError, NUMBER_RE


@dataclass(frozen=True)
class QuantityRow:
    key: str
    coefficient: CoefficientRecord
    table_number: str
    kind: str
    context: dict
    condition: str = ""
    analysis_trace: dict | None = None


def quantity_report(output, fixed_stick=None, level_flight=()):
    rows = []
    for n, table in enumerate(output.tables, 1):
        power = power_label(table.context)
        for index in range(len(table.rows)):
            rows.extend(QuantityRow(record.datcom_symbol, record, str(n), table.kind, table.context, power)
                        for record in coefficient_records(table, index))
    rows.extend(control_rows(output))
    for flight in level_flight:
        context = dict(output.tables[flight["tables"][0]-1].context,
                       configuration=tr("機体全体（飛行条件ごとの要求値）"), case_id=flight["case_id"])
        record = CoefficientRecord("<i>C</i><sub>L,req</sub>", tr("定常水平飛行で機体の全重量を支えるために必要な揚力係数"),
                                   "CL_required", flight["cl_required"], "dimensionless",
                                   flight["status"], "", None, 0)
        condition = tr('ケース{0} ｜ W/(q Sref) ｜ 重量 {1:.7g} N').format(flight['case_number'], flight['weight_n'])
        rows.append(QuantityRow("CL_REQUIRED", record, "—", tr("水平飛行"), context, condition, flight))
    if fixed_stick:
        symbols = {q.key: q for q in comparison_quantities()}
        for table in fixed_stick["tables"]:
            context = output.tables[table["table"]-1].context
            reference = {k:v for k,v in table.items() if k != "points"}
            for point in table["points"]:
                trace = dict(method=fixed_stick["method"], sources=fixed_stick["sources"],
                             reference=reference, **point)
                columns=[
                    ("X_NP","x_np",table["unit"],tr("舵固定の全機中立点（入力原点から後方を正）")),
                    ("SM","sm_percent","% MAC",tr("舵固定の静的余裕（主翼全体の平均空力翼弦比）"))]
                if "fixed_cm" in point:
                    columns.extend([("CM","fixed_cm","dimensionless",tr("全機ピッチングモーメント係数")),
                                    ("CN","fixed_cn","dimensionless",tr("全機法線力係数"))])
                columns.extend((key,field,"dimensionless",meaning) for key,field,meaning in HELD_LOADS if field in point)
                for key, field, unit, meaning in columns:
                    is_force = field.startswith("fixed_")
                    status = tr("舵固定全機係数") if is_force and point[field] is not None else point["status"]
                    origin = table.get("origin","Original DATCOM")
                    record = CoefficientRecord(symbols[key].symbol, f"{table['control']} ｜ {meaning}", symbols[key].native,
                        point[field], unit, status, "", point["alpha"], 0)
                    description = (table.get("limits",tr("指定舵角の全機 CM・CN")) if is_force and point[field] is not None
                                   else point["reason"])
                    load_reason = point.get("load_trace",{}).get("availability",{}).get(field.removeprefix("fixed_"))
                    if load_reason:
                        description = load_reason
                        if point[field] is None:
                            status = tr("対象外")
                            record = replace(record, status=status)
                    condition = f"{table['control']} ｜ {origin} ｜ {description}"
                    kind = tr("舵固定追加解析") + (f"（{origin}）" if table.get("origin") else "")
                    rows.append(QuantityRow(key,record,str(table["table"]),kind,context,condition,trace))
        for item in fixed_stick.get("cg_ranges", ()):
            number = item["table"]
            context = output.tables[number-1].context
            schedule = tr("全非負迎角共通") if item["alpha"] is None else tr("指定迎角")
            for field,label,sub in (("forward",tr("前限"),"min"),("aft",tr("後限"),"max")):
                record = CoefficientRecord(f"<i>x</i><sub>CG,{sub}</sub>", tr('{0}の重心{1}（条件付き推算）').format(schedule, label),
                    tr("—（追加解析）"), item[field], item["unit"], item["status"], "", item["alpha"], 0)
                rows.append(QuantityRow("CG_RANGE",record,str(number),tr("舵固定追加解析・重心範囲"),context,
                    schedule+" ｜ "+item["reason"],item))
    present = {row.key for row in rows}
    for item in comparison_quantities():
        if item.key in present:
            continue
        if item.key == "CG_RANGE" and fixed_stick and fixed_stick.get("automatic_controls"):
            rows.append(QuantityRow(item.key,CoefficientRecord(item.symbol,item.meaning,item.native,None,
                item.unit,tr("対象外"),"",None,0),"—",tr("舵固定追加解析・重心範囲"),{},
                tr("全機の昇降舵ケースに異なる舵角を2点以上と非負迎角を3点以上指定してください。")))
            continue
        rows.append(QuantityRow(item.key, CoefficientRecord(item.symbol, item.meaning, item.native, None,
            item.unit, item.missing_status, "", None, 0), "—", "availability", {}, tr("今回の実行全体")))
    return tuple(rows)


def control_rows(output):
    """Review-bounded OUTPT2 tables, with blanks/NDM and source line preserved.

    Original FOR, 23355–23365: DELTA,DCL,DCM,DCLMAX,DCDMIN,DCLAD,CHA,CHD.
    FORMAT1490/1510: delta columns and alpha/DCDI matrix.
    FORMAT1540/1560: differential deflection and alpha/CNAD or CLAD matrix.
    FORMAT1620: left/right deflection and rolling moment.
    """
    definitions = {q.key: q for q in comparison_quantities()}
    mode = None
    deltas = []
    contexts = {r["line"]: r["context"] for r in output.uninterpreted_numeric_records}
    page_start = 0
    for line_index, line in enumerate(output.raw_lines):
        if "AUTOMATED STABILITY AND CONTROL METHODS" in line or "THE FOLLOWING IS A LIST" in line:
            mode = None
            deltas = []
            page_start = line_index
        if "DELTA" in line and "D(CL)" in line and "(CH)A" in line:
            mode = "symmetric_control"
            continue
        if "INDUCED DRAG COEFFICIENT INCREMENT" in line:
            mode = "induced_drag_increment"
            deltas = []
            continue
        if "YAWING MOMENT COEFFICIENT,CN,DUE TO CONTROL" in line:
            mode = "asymmetric_yaw"
            deltas = []
            continue
        if "ROLLING-MOMENT COEFFICIENT DUE TO DEFLECTION" in line:
            mode = "differential_tail_roll"
            deltas = []
            continue
        if "DELTAL" in line and "DELTAR" in line and "(CL)ROLL" in line:
            mode = "asymmetric_roll"
            continue
        if mode in ("induced_drag_increment", "asymmetric_yaw", "differential_tail_roll") and "=" in line:
            # Deflection headings are fixed-width output, no blank values allowed.
            deltas = [parse_cell(token) for token in line.split("=", 1)[1].split()]
            continue
        if mode is None or line_index + 1 not in contexts:
            continue
        context = deepcopy(contexts[line_index + 1])
        # The older parser can confuse CASEID and configuration. Use this page's actual heading.
        heading = next((x.strip() for x in output.raw_lines[page_start + 1:page_start + 5]
                        if "CONFIGURATION" in x and "EXAMPLE" not in x), None)
        if heading:
            context["configuration"] = heading
        fields = []
        alpha = None
        condition = ""
        try:
            if mode == "symmetric_control":
                # Include left padding where SWRITE places NDM/NA strings.
                bounds = [5, 12, 22, 32, 42, 70, 82, 94, 104]
                cells = [parse_cell(line[a:b]) for a, b in zip(bounds, bounds[1:])]
                if cells[0].status != "value" or line[104:].strip():
                    continue
                condition = "δ=" + cells[0].raw.strip() + " deg"
                fields = list(zip(("DCL", "DCM", "DCLMAX", "DCDMIN", "CLAD_DEFLECTED", "CHA", "CHD"), cells[1:]))
                context["derivative_units"] = "per_degree"  # OUTPT2 FORMAT1470 explicitly prints this.
            elif mode == "asymmetric_roll":
                if not NUMBER_RE.fullmatch(line[45:50].strip()):
                    continue
                left, right, value = (parse_cell(line[a:b]) for a, b in ((45, 50), (61, 66), (77, 88)))
                condition = f"δL={left.raw.strip()}, δR={right.raw.strip()} deg"
                fields = [("CLROLL", value)]
            elif deltas:
                first_end, value_start, width = (8, 15, 10) if mode == "induced_drag_increment" else (6, 14, 12)
                alpha_cell = parse_cell(line[:first_end])
                if alpha_cell.status != "value":
                    continue
                alpha = alpha_cell.value
                key = {"induced_drag_increment": "DCDI", "asymmetric_yaw": "CN_ASY", "differential_tail_roll": "CLROLL"}[mode]
                for i, delta in enumerate(deltas):
                    cell = parse_cell(line[value_start + width*i:value_start + width*(i+1)])
                    angle_name = "δ" if mode == "induced_drag_increment" else "δL−δR"
                    fields.append((key, cell, f"{angle_name}={delta.raw.strip()} deg"))
        except ParseError:
            # Unknown/new format: never guess based on whitespace or fabricate a value.
            continue
        for field in fields:
            key, cell = field[:2]
            q = definitions[key]
            record = CoefficientRecord(q.symbol, q.meaning, q.native, cell.value, q.unit,
                                       cell.status, cell.raw, alpha, line_index + 1)
            yield QuantityRow(key, record, "OUTPT2", mode, context, field[2] if len(field) == 3 else condition)
