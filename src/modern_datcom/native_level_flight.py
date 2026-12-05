"""Level-flight lift balance per native case and flight condition, in SI."""
from bisect import bisect_right
import math
import re

from .native_preview import read_cases
from .native_fields import METRES
from .native_weight import NEWTONS, deck_force_unit

METHOD = "level_flight_required_cl"
SOURCE = "Digital DATCOM OUTPUT, datcom.f:24161–24167; CONV:5645–5679"
CASE_HEADER = "THE FOLLOWING IS A LIST OF ALL INPUT CARDS FOR THIS CASE"
NATIVE_CL = "0*** LEVEL FLIGHT LIFT COEFFICIENT ="
CSV_FIELDS = ("case_number", "case_id", "mach", "altitude_printed", "output_length_unit",
              "weight_n", "pressure_pa", "q_pa", "sref_m2", "cl_required", "status",
              "mach_source", "pressure_source", "area_source", "original_cl_printed")


def _flight_value(cell, candidates):
    """Prefer a unique input consistent with that output field's printed precision."""
    if cell.get("status") != "value":
        return None, "未印字"
    printed = cell["value"]
    literal = cell["raw"].strip().upper().replace("D", "E")
    mantissa = literal.partition("E")[0]
    digits = len(mantissa.partition(".")[2])
    fmt = f".{digits}" + ("E" if "E" in literal else "f")
    matching = {v for v in candidates if v is not None and math.isfinite(v)
                and float(format(v, fmt)) == printed}
    if len(matching) == 1:
        return matching.pop(), "入力値（原版印字と照合）"
    if len(matching) > 1:
        return None, "同じ印字に複数の入力値が対応"
    return printed, "原版の印字精度"


def _calculate(case_index, case, context, weight_n, scale):
    flight = context["flight"]
    units = context.get("flight_units_raw") or ""
    length = (units.split() or [""])[0].lower()
    result = dict(case_number=case_index + 1, case_id=case.title, method=METHOD, source=SOURCE,
                  equation="CL_required = W_N / (q_Pa * SREF_m2); q_Pa = 0.7 * p_Pa * Mach^2",
                  applicability="定常・水平・直線の1 g飛行（揚力が全重量を支持）",
                  altitude_printed=flight.get("ALTITUDE", {}).get("value"), output_length_unit=length,
                  weight_n=weight_n, geometry_scale=scale, q_pa=None, sref_m2=None, pressure_pa=None, cl_required=None,
                  original_cl_printed=None, original_output_line=None,
                  original_note=("原版OUTPUTはSI重量をNに戻してから内部の英単位のq・SREFで除算する。"
                                 if length in ("m","cm") else "原版OUTPUTの印字値は丸めを含む。"), tables=[])
    # CONV & native flight header specify N/m², N/cm², lbf/ft² or lbf/in².
    comparable = length == case.unit
    inputs = (("mach", "MACH", "FLTCON", "MACH"), ("pressure", "PRESSURE", "FLTCON", "PINF"),
              ("area", "SREF", "OPTINS", "SREF"))
    for key, column, group, field in inputs:
        candidates = case.vector(group, field) if comparable else ()
        # HEADR:11623,11634 uses the metres pressure conversion for BOTH
        # metric modes. DIM CM's pressure field is thus in Pa despite its caption.
        cm_pressure = key == "pressure" and length == "cm"
        if cm_pressure:
            candidates = [x * 1e4 for x in candidates if x is not None]
        value, origin = _flight_value(flight.get(column, {}), candidates)
        result[key + "_source"] = origin
        if key == "mach":
            result["mach"] = value
        elif value is not None and length in ("ft", "in", "m", "cm"):
            area_scale = METRES[length] ** 2
            if key == "area":
                if scale is not None and math.isfinite(scale) and scale > 0:
                    result["sref_m2"] = value * area_scale * scale * scale
            else:
                result["pressure_pa"] = value if cm_pressure else value * NEWTONS[deck_force_unit(length)] / area_scale
    for key, label in (("weight_n", "機体重量 WT"), ("pressure_pa", "静圧"), ("mach", "Mach"),
                       ("sref_m2", "基準面積 SREF")):
        value = result[key]
        if value is None or not math.isfinite(value) or value <= 0:
            result["status"] = "算出不可 ｜ " + label + "に正の値が必要です"
            return result
    q = 0.7 * result["pressure_pa"] * result["mach"] ** 2
    lift_scale = q * result["sref_m2"]
    if lift_scale > 0 and math.isfinite(lift_scale) and math.isfinite(weight_n / lift_scale):
        result.update(q_pa=q, cl_required=weight_n / lift_scale, status="計算済み（1 g水平飛行）")
    else:
        result["status"] = "算出不可 ｜ 動圧・面積の積が有効範囲外です"
    return result


def level_flight_report(deck, output):
    """Use the input WT, never OUTPUT's mutable, rounded weight common block."""
    if not re.search(r"\bWT\s*=", deck, re.I):
        return []
    cases = read_cases(deck)
    weights = []
    scales = []
    scale = 1.0
    weight = None
    for case in cases:
        if not case.inherited:
            weight = None
            scale = 1.0
        if any(f.group == "SYNTHS" and f.name == "SCALE" for f in case.fields):
            scale = case.scalar("SYNTHS", "SCALE")
        scales.append(scale)
        if any(f.group == "FLTCON" and f.name.split("(")[0] == "WT" for f in case.fields):
            value = case.scalar("FLTCON", "WT")
            weight = (value * NEWTONS[deck_force_unit(case.unit)] if value is not None
                      and math.isfinite(value) and case.unit in ("ft","in","m","cm") else None)
        weights.append(weight)
    case_starts = [i for i, line in enumerate(output.raw_lines, 1) if CASE_HEADER in line]
    tables = output.tables
    records = {}
    by_table = {}
    for number, table in enumerate(tables, 1):
        c = table.context
        if len(case_starts) == len(cases):
            index = bisect_right(case_starts, table.header_line) - 1
        elif len(cases) == 1:
            index = 0
        else:
            matches = [i for i, case in enumerate(cases) if case.title == c.get("case_id")]
            if len(matches) != 1:
                continue
            index = matches[0]
        if index < 0 or weights[index] is None or not c.get("flight"):
            continue
        key = (index, c.get("flight_units_raw"),
               tuple((k,v["raw"]) for k,v in c["flight"].items()))
        if key not in records:
            records[key] = _calculate(index, cases[index], c, weights[index], scales[index])
        records[key]["tables"].append(number)
        by_table[number] = records[key]
    # OUTPUT writes this pair after the last configuration for this flight.
    # FLTCL:10215–10218 repeats the pair after its out-of-trim-range warning.
    headers = [t.header_line for t in tables]
    for i, line in enumerate(output.raw_lines):
        if i >= 2 and "REQUIRED LIFT COEFFICIENT EXCEEDS" in output.raw_lines[i-2]:
            continue
        if i and line.startswith(NATIVE_CL) and output.raw_lines[i-1].startswith("0*** VEHICLE WEIGHT ="):
            n = bisect_right(headers, i + 1)
            record = by_table.get(n)
            if record and (not case_starts or bisect_right(case_starts, i+1) == bisect_right(case_starts, headers[n-1])):
                record["original_cl_printed"] = line.partition("=")[2].strip()
                record["original_output_line"] = i + 1
    return list(records.values())
