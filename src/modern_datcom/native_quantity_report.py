"""Read-only quantity report over native output, including OUTPT2 control fields.

Does not change the pinned validation parser or synthesize unprinted derivatives.
Unreviewed layouts stay in the raw-output sheet instead of receiving guessed units.
"""
from dataclasses import dataclass, replace
from copy import deepcopy

from .native_result_catalog import CoefficientRecord, coefficient_records, comparison_quantities
from .validation.parser import parse_cell, ParseError, NUMBER_RE


@dataclass(frozen=True)
class QuantityRow:
    key: str
    coefficient: CoefficientRecord
    table_number: str
    kind: str
    context: dict
    condition: str = ""


def quantity_report(output):
    rows = []
    for n, table in enumerate(output.tables, 1):
        for index in range(len(table.rows)):
            rows.extend(QuantityRow(record.datcom_symbol, record, str(n), table.kind, table.context)
                        for record in coefficient_records(table, index))
    rows.extend(control_rows(output))
    present = {row.key for row in rows}
    for item in comparison_quantities():
        if item.key in present:
            continue
        rows.append(QuantityRow(item.key, CoefficientRecord(item.symbol, item.meaning, item.native, None,
            item.unit, item.missing_status, "", None, 0), "—", "availability", {}, "今回の実行全体"))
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
