"""Read isolated linear longitudinal aerodynamic centers from Original CMALPH dumps."""
from bisect import bisect_right
from math import isfinite

from .native_backend import NativeRunRequest, SOURCE_SHA256, run_native, write_json
from .native_fields import METRES
from .native_level_flight import CASE_HEADER
from .native_preview import read_cases
from .native_result_labels import heading_parts
from .stick_free_cg import finite, planform_inputs


def _eligible(case):
    geometry = planform_inputs(case)
    return (not case.inherited and "lemac" in geometry and "mac" in geometry
            and case.scalar("SYNTHS", "SCALE") in (None, 1)
            and not any(f.group.startswith(("EXPR","EXPER")) for f in case.fields))


def diagnostic_deck(deck):
    """Add output requests only to the isolated run. Retain SAVE and flight schedules."""
    cases = read_cases(deck)
    positions = [c.insert_at for c in cases if _eligible(c)]
    if not positions:
        return None
    for at in reversed(positions):
        deck = deck[:at] + "\nBUILD\nDUMP A,AHT,C,CHT\n" + deck[at:]
    return deck


def _surface(case, part, cells, geometry):
    wing = part == "WING"
    group, x, incidence, a, c = (("WGPLNF","XW","ALIW","A","C") if wing else
                                 ("HTPLNF","XH","ALIH","AHT","CHT"))
    if (case.scalar(group, "TYPE") != 1 or case.scalar("SYNTHS", incidence) != 0
            or any(case.scalar(group,k) not in (None,0) for k in ("TWISTA","SSPNOP","SSPNDD"))):
        return None
    span, exposed, origin = (case.scalar(group, "SSPN"), case.scalar(group, "SSPNE"),
                             case.scalar("SYNTHS", x))
    if not all(map(finite, (span, exposed, origin))) or not 0 < exposed <= span:
        return None
    names = ((c,6), (a,10), (a,62))
    sample = [cells.get(k) for k in names]
    if any(v is None or v["cell"]["status"] != "value" or not finite(v["cell"]["value"])
           or v["cell"]["value"] == 1.e-30 for v in sample):
        return None
    fraction, chord_ft, tangent = (v["cell"]["value"] for v in sample)
    if chord_ft <= 0:
        return None
    # SYNDIM 38215–38221. For zero incidence the root offset is along body X.
    unit_m = METRES[case.unit]
    root_m = (origin + (span-exposed)*tangent)*unit_m
    sta = root_m + fraction*chord_ft*METRES["ft"]
    distance = sta-geometry["lemac"]
    value = 100*distance/geometry["mac"] if wing else distance
    if not all(map(isfinite, (root_m, sta, value))):
        return None
    return dict(value=value, unit="% wing MAC" if wing else "m aft of wing MAC LE",
                station_m=sta, exposed_le_station_m=root_m, exposed_chord_m=chord_ft*METRES["ft"],
                root_station_input=origin, semispan_input=span, exposed_semispan_input=exposed,
                input_length_unit=case.unit, wing_lemac_m=geometry["lemac"], wing_mac_m=geometry["mac"],
                cells={f"{row['array']}({row['index']})":row for row in sample})


def _reviewed_mach(case, flight):
    field = flight.get("MACH", {})
    printed = field.get("value")
    if not finite(printed) or printed < 0 or printed > .6:
        return False
    if printed < .6:
        return True
    # At the rounded boundary require an unambiguous, in-range input.
    digits = len(field["raw"].strip().partition(".")[2])
    matches = {m for m in case.vector("FLTCON","MACH")
               if finite(m) and float(format(m,f".{digits}f")) == printed}
    return len(matches) == 1 and max(matches) <= .6


def read_centers(deck, diagnostic):
    cases = read_cases(deck)
    starts = [i for i,s in enumerate(diagnostic.raw_lines,1) if CASE_HEADER in s]
    starts += [len(diagnostic.raw_lines)+1]
    blocks = [v["line"] for v in diagnostic.dumps if v["array"]=="A" and v["index"]==1]
    cells = [{} for _ in blocks]
    for row in diagnostic.dumps:
        key = row["array"],row["index"]
        if key in {("C",6),("CHT",6),("A",10),("A",62),("AHT",10),("AHT",62)}:
            n = bisect_right(blocks,row["line"])-1
            if n >= 0:
                cells[n][key] = row if key not in cells[n] else None
    result = []
    for n,start in enumerate(blocks):
        i = bisect_right(starts,start)-1
        if not 0 <= i < len(cases) or i+1 >= len(starts):
            continue
        case = cases[i]
        if not _eligible(case):
            continue
        stop = min(starts[i+1],blocks[n+1] if n+1 < len(blocks) else starts[-1])
        tables = [t for t in diagnostic.tables if start < t.header_line < stop and t.kind=="static"]
        if not tables or any(t.context.get("case_id") != case.title for t in tables):
            continue
        flight = tables[0].context["flight"]
        if not _reviewed_mach(case,flight) or any(t.context["flight"] != flight for t in tables):
            continue
        geometry = planform_inputs(case)
        surfaces = {}
        for part,key in (("WING","ac"),("HORIZONTAL TAIL","arm")):
            matches = [t for t in tables if heading_parts(t.context.get("configuration")) == {part}]
            if (len(matches) == 1 and matches[0].rows
                    and matches[0].rows[0]["values"].get("CMA",{}).get("status") == "value"):
                value = _surface(case,part,cells[n],geometry)
                if value is not None:
                    surfaces[key] = dict(value, component_table_line=matches[0].header_line)
        if surfaces:
            result.append(dict(case_index=i, case_id=case.title, flight=flight, surfaces=surfaces,
                               output_sha256=diagnostic.source_sha256,
                               controlled=any(f.group in ("SYMFLP","ASYFLP") for f in case.fields)))
    return result


def collect_centers(request, baseline, cancel):
    """Separate execution keeps primary input, output tables, and their hashes intact."""
    if not baseline.successful or request.engine.source_sha256 != SOURCE_SHA256:
        return
    text = request.input_bytes.decode("ascii")
    probe = diagnostic_deck(text)
    if probe is None or (cancel is not None and cancel.is_set()):
        return
    req = NativeRunRequest(probe.encode("ascii"),request.engine,request.timeout_seconds,"surface-centers.inp")
    run = run_native(req, baseline.archive/"surface-centers",cancel=cancel)
    report = dict(status=run.status, reason=run.reason, archive=str(run.archive),
                  input_sha256=baseline.metadata["input_sha256"], probe_sha256=run.metadata["input_sha256"],
                  primary_output_sha256=baseline.output.source_sha256,
                  engine_sha256=request.engine.sha256, records=[])
    if run.successful:
        report["records"] = read_centers(text,run.output)
    baseline.metadata["surface_centers"] = report
    write_json(baseline.archive/"run.json",baseline.metadata)
