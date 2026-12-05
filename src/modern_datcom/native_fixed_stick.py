"""Optional local fixed-stick analysis of an authenticated whole-aircraft static table."""
from dataclasses import dataclass, replace
import csv
import json
import math
from pathlib import Path

from .native_backend import NativeEngine, SOURCE_SHA256, digest, run_native, write_json
from .native_preview import read_cases
from .native_study import BW, BWH, BWHV, full_heading
from .native_fixed_elevator import fixed_columns, read_grids

METHOD = "modern_datcom.fixed_stick_neutral_point/3"
HEADINGS = {8: BWH, 10: BWHV}
UNITS = {1: "ft", 2: "in", 3: "m", 4: "cm"}
SOURCES = ["NASA/TM-2006-214536 §2.3.1 Eq.5, §4.1 Eq.17, §4.3",
           "Digital DATCOM Vol.I Fig.5; HEADR F11632–11665; INTERM F15444–15478; WTGEOM F49388–49393"]
ASSUMPTIONS = "操舵中立・舵固定、自由大気、推力効果なし。指定迎角での局所空力推定。トリムと実機精度は未検証。"


@dataclass(frozen=True)
class ForceTable:
    heading: str
    case_id: str
    unit: str
    eligible: bool
    mach: float
    xcg: float
    zcg: float
    cbarr: float
    gross_mac: float
    sref: float
    points: tuple
    elevator: bool = False
    flight_slots: tuple = ()
    aileron: bool = False
    lateral_reference: float | None = None
    lift_drag_axial: tuple = ()


def read_force_tables(path):
    lines = iter(path.read_text(encoding="ascii").splitlines())
    for header in lines:
        tag, conf, dim, count, mode, mach_slot, alt_slot, *refs = header.split()
        if tag != "T" or not 1 <= int(count) <= 20 or len(refs) != 7:
            raise ValueError("高精度表のヘッダーが不正です。")
        case_id = next(lines, "").strip()
        points = tuple(tuple(map(float, next(lines, "").split())) for _ in range(int(count)))
        if any(len(p) != 6 for p in points):
            raise ValueError("高精度表に欠損行があります。")
        yield ForceTable(HEADINGS[int(conf)], case_id, UNITS[int(dim)], mode in ("1","2","3"),
                         *map(float, refs[:6]), tuple(p[:3] for p in points), mode=="2",
                         (int(mach_slot),int(alt_slot)),mode=="3",float(refs[6]),tuple(p[3:] for p in points))


def stiffness(points, alpha):
    """Derivative of the quadratic interpolant in Newton form, degrees as stored."""
    (a, m, n), (b, u, v), (c, w, z) = points
    if not a < b < c:
        raise ValueError("迎角は重複のない昇順で指定してください。")

    def slope(y0, y1, y2):
        s01 = (y1-y0)/(b-a)
        s12 = (y2-y1)/(c-b)
        return s01 + ((alpha-a)+(alpha-b)) * ((s12-s01)/(c-a))
    return slope(m,u,w), slope(n,v,z)


def estimate(force, index, samples):
    alpha = force.points[index][0]
    info = dict(alpha=alpha, x_np=None, sm_percent=None, status="対象外")
    angles = [p[0] for p in force.points]
    if not all(map(math.isfinite, angles)) or any(b <= a for a,b in zip(angles,angles[1:])):
        return dict(info, reason="迎角が非有限・重複・非昇順です。")
    if alpha < 0:
        return dict(info, reason="本解析の対象は非負迎角です。")
    first = next(i for i,a in enumerate(angles) if a >= 0)
    if len(angles)-first < 3:
        return dict(info, reason="非負迎角を3点以上指定してください。")
    start = min(max(index-1, first), len(angles)-3)
    indices = list(range(start, start+3))
    if not all(samples[i] for i in indices):
        return dict(info, reason="微分に使う全機 CM または CN が欠損しています。", stencil_indices=indices)
    nodes = force.points[start:start+3]
    moment, normal = stiffness(nodes, alpha)
    info.update(stencil_indices=indices, stencil_alpha_cm_cn=nodes, cm_per_degree=moment,
                cn_per_degree=normal, derivative="local quadratic in flight alpha [deg]")
    if normal == 0 or not all(map(math.isfinite,(moment,normal))):
        return dict(info, reason="法線力の迎角勾配がゼロまたは勾配が非有限のため、一意に求まりません。")
    offset = -force.cbarr * moment / normal
    x_np = force.xcg + offset
    sm = 100 * offset / force.gross_mac
    if not all(map(math.isfinite,(x_np,sm))):
        return dict(info, reason="結果が有限範囲を超えています。")
    return dict(info, x_np=x_np, sm_percent=sm, delta_x=offset,
                cm_slope_at_root=moment+(x_np-force.xcg)/force.cbarr*normal,
                status="追加解析（局所推定）", reason=ASSUMPTIONS)


def matches_print(value, cell):
    if cell["status"] != "value" or not math.isfinite(value):
        return False
    precision = len(cell["raw"].strip().partition(".")[2])
    return float(f"{value:.{precision}f}") == cell["value"]


def evaluate(deck, output, records, grids=(), *, anchors=None):
    cases = read_cases(deck)
    selected = [(i,t) for i,t in enumerate(output.tables,1)
                if t.kind == "static" and t.context.get("configuration") in HEADINGS.values()]
    if len(selected) != len(records):
        raise ValueError("原版の全機候補表と高精度表の件数が一致しません。")
    tables = []
    skipped = []
    for (number, table), force in zip(selected,records):
        context = table.context
        ident = context.get("case_id")
        flight = context["flight"]
        if (force.heading != context["configuration"] or (ident or "").strip() != force.case_id
                or len(force.points) != len(table.rows)
                or not matches_print(force.mach, flight["MACH"])):
            raise ValueError("原版と高精度表の構成・飛行条件・迎角行を対応付けられません。")
        same_case = [c for c in cases if c.title == ident]
        if anchors is not None and force.heading==BWH and full_heading(deck,ident)==BWHV:
            continue  # BUILD also prints the configuration without the vertical tail.
        if force.heading != BWHV or full_heading(deck, ident) != force.heading:
            skipped.append(dict(table=number, reason="機体全体を一意に特定できない構成です。"))
            continue
        case, = same_case
        xw, xh = (case.scalar("SYNTHS", name) for name in ("XW","XH"))
        if (not force.eligible or xw is None or xh is None or xh <= xw
                or case.scalar("SYNTHS","SCALE") not in (None,1)
                or any(f.group.startswith("EXPR") for f in case.fields)
                or case.scalar("SYNTHS","XCG") is None or not 0 <= force.mach < 1):
            reason = ("非対称舵の原版出力からは全機の縦のCM・CNを特定できません。" if
                      any(f.group=="ASYFLP" for f in case.fields) else
                      "通常尾翼・亜音速自由大気・操舵中立または単純昇降舵・明示重心・実寸の条件外です。")
            skipped.append(dict(table=number, case_id=ident, reason=reason))
            continue
        if (force.unit != case.unit or not all(math.isfinite(x) for x in
                (force.xcg, force.zcg, force.cbarr, force.gross_mac, force.sref))
                or min(force.cbarr,force.gross_mac,force.sref) <= 0
                or any(not matches_print(v,flight[k]) for k,v in (
                     ("CBARR",force.cbarr),("XCG",force.xcg),("ZCG",force.zcg),("SREF",force.sref)))):
            raise ValueError("重心または原版の基準寸法を照合できません。")
        samples = []
        for (alpha,cm,cn), row in zip(force.points,table.rows):
            cells = row["values"]
            if not matches_print(alpha,cells["ALPHA"]):
                raise ValueError("高精度迎角が原版の印字と一致しません。")
            valid = all(cells[k]["status"]=="value" for k in ("CM","CN"))
            if valid and not (matches_print(cm,cells["CM"]) and matches_print(cn,cells["CN"])):
                raise ValueError("内部 CM/CN と原版の印字が一致しません。")
            samples.append(valid)
        reference=dict(table=number, case_id=ident, heading=force.heading, mach=force.mach,
                    xcg=force.xcg, zcg=force.zcg, unit=force.unit, cbarr=force.cbarr,
                    gross_mac=force.gross_mac, sref=force.sref,
                    axis="input datum; X aft positive; Z = actual ZCG; CM nose-up")
        if anchors is not None:
            anchors.append((case,force,samples,reference))
        if force.aileron:
            skipped.append(dict(table=number,case_id=ident,reason="エルロンは「舵角別の全機解析」で計算できます。"))
            continue
        if not force.elevator:
            tables.append(dict(reference,control="操舵中立", source="Original HEADR",
                               points=[estimate(force,i,samples) for i in range(len(samples))]))
            if anchors is not None:
                for i,pt in enumerate(tables[-1]["points"]):
                    pt.update(fixed_cm=force.points[i][1] if samples[i] else None,
                              fixed_cn=force.points[i][2] if samples[i] else None)
            continue
        dim = next(k for k,v in UNITS.items() if v==force.unit)
        identity = (ident,*force.flight_slots,dim,force.mach,force.xcg,force.zcg,force.cbarr,force.sref)
        matched = [g for g in grids if g.identity==identity]
        if len(matched)!=1:
            skipped.append(dict(table=number,case_id=ident,reason="同じ原版ケース・飛行条件の昇降舵増分表を一意に確認できません。"))
            continue
        try:
            columns = list(fixed_columns(force,case,matched[0],samples))
        except ValueError as exc:
            skipped.append(dict(table=number,case_id=ident,reason=str(exc)))
            continue
        for delta, internal_delta, curve, valid, terms in columns:
            fixed = replace(force,points=curve)
            points = []
            for i in range(len(curve)):
                pt = estimate(fixed,i,valid)
                if anchors is not None:
                    pt.update(fixed_cm=curve[i][1] if valid[i] else None,fixed_cn=curve[i][2] if valid[i] else None,
                              control_terms=terms[i])
                if pt["x_np"] is not None:
                    pt["reason"]="同一昇降舵角の3迎角による局所推定。舵固定、自由大気、線形揚力域で使用。"
                pt["control_stencil"]=[terms[k] for k in pt.get("stencil_indices",[])]
                if pt["x_np"] is None:
                    detail = next((t["unavailable"] for t in pt["control_stencil"] if "unavailable" in t),None)
                    if detail:
                        pt["reason"] = detail
                points.append(pt)
            tables.append(dict(reference,control=f"昇降舵 {delta:+g}° 固定",delta_deg=delta,
                        source_delta_deg=internal_delta,source="Original OUTPT2 + HEADR" if delta else "Original HEADR",
                        points=points))
    wing_flaps = {c.title for c in cases if any(f.group=="SYMFLP" for f in c.fields)
                  and full_heading(deck,c.title)==BW}
    for number, table in enumerate(output.tables,1):
        ident=table.context.get("case_id")
        if table.kind=="static" and table.context.get("configuration")==BW and ident in wing_flaps:
            skipped.append(dict(table=number,case_id=ident,
                reason="主翼フラップの翼胴ケースです。同じ入力に尾翼付き全機を含めて「舵角別の全機解析」を実行してください。"))
    return tables, skipped


def analyze(request, result, cancel):
    """Keep the baseline result and its raw output intact on observer failure."""
    report = dict(method=METHOD, status="対象外", tables=[], sources=[*SOURCES,
                  "DATCOM §6.1.5.1 Method 2; Digital DATCOM Vol.II §§4.9–4.10; OUTPT2 F23428–23462; TRIMRT F43878–43920; FLTCL F10145–10152; WBTAIL F38047–38057"],
                  assumptions="通常尾翼全機、操舵中立または指定舵角固定。非負迎角での局所推定。トリム・実機精度は未検証。",
                  input_sha256=result.metadata["input_sha256"], output_sha256=result.metadata["output_sha256"])
    try:
        directory = request.engine.executable.parent
        if request.engine.source_sha256 != SOURCE_SHA256:
            raise ValueError("この追加解析は同梱の原版エンジンで使用できます。")
        manifest = json.loads((directory/"fixed-stick.json").read_text(encoding="utf8"))
        if manifest["source_sha256"] != SOURCE_SHA256 or manifest["baseline_executable_sha256"] != request.engine.sha256:
            raise ValueError("観測用エンジンが原版のビルドと一致しません。")
        observer = NativeEngine(directory/"fixed-stick.exe", manifest["executable_sha256"],
                                "Original DATCOM with HEADR output observer", SOURCE_SHA256,
                                request.engine.runtime_files)
        other = run_native(replace(request,engine=observer,fixed_stick=False,fixed_control_csv=None,automatic_controls=False),
                           result.archive/"observer",cancel=cancel)
        report.update(observer_sha256=observer.sha256, observer_output_sha256=other.metadata.get("output_sha256"))
        if not other.successful or other.metadata.get("output_sha256") != report["output_sha256"]:
            raise ValueError("同じ入力による原版出力のバイト一致を確認できません。")
        file = other.archive/"fixed-stick.dat"
        records = list(read_force_tables(file)) if file.is_file() else []
        if file.is_file():
            report["force_sha256"] = digest(file.read_bytes())
        control_file = other.archive/"fixed-elevator.dat"
        if control_file.is_file():
            report["control_sha256"]=digest(control_file.read_bytes())
        deck=request.input_bytes.decode("ascii")
        anchors=[] if request.automatic_controls else None
        report["tables"], report["skipped"] = evaluate(deck,result.output,records,read_grids(control_file),anchors=anchors)
        if request.automatic_controls:
            from .native_wing_control_analysis import additional_tables
            extra,skipped,handled=additional_tables(deck,read_cases(deck),anchors,result.output,
                    result.archive/"wing-controls",directory.parents[2],request.timeout_seconds,cancel)
            report["tables"].extend(extra)
            from .native_control_loads import attach_loads
            from .native_control_cg import cg_ranges
            attach_loads(report["tables"], anchors, result.output)
            report["cg_ranges"] = cg_ranges(report["tables"], request.min_margin_percent, request.published_cg_m)
            report["sources"].append("NASA/TM-2006-214536 §2.3.1 and §4; FAA Weight & Balance Handbook, CG limits; conditional aerodynamic pitch balance and minimum margin")
            report["skipped"]=[s for s in report["skipped"] if s.get("case_id") not in handled]+skipped
            report["sources"].append("AVL 3.52, Drela & Youngren, User Primer: SURFACE/SECTION/CONTROL, OPER and FT machine-readable total forces; paired lifting-surface increments")
            report["automatic_controls"]=True
        if request.fixed_control_csv is not None:
            from .native_control_polar import supplied_tables
            report["polar_sha256"] = digest(request.fixed_control_csv)
            (result.archive/"fixed-control-polar.csv").write_bytes(request.fixed_control_csv)
            try:
                extra = supplied_tables(report,request.fixed_control_csv)
                report["tables"].extend(extra)
                report["polar_status"] = f"外部全機ポーラ {len(extra)} 条件を受理"
            except (ValueError, csv.Error) as exc:
                report["polar_status"] = f"外部全機ポーラを拒否しました。{exc}"
        available = sum(p["x_np"] is not None for t in report["tables"] for p in t["points"])
        report.update(status="計算済み" if available else "対象外", available_points=available,
                      reason=f"対象 {available} 点（条件・舵角・迎角別）" if available else "計算可能な全機・固定舵角の迎角がありません。")
        if "polar_status" in report:
            report["reason"] += " ｜ " + report["polar_status"]
        if request.automatic_controls and report["skipped"]:
            report["reason"] += " ｜ 対象外の条件はExcel「舵固定解析」と実行ログに理由を記載"
        if request.automatic_controls:
            computed = [r for r in report["cg_ranges"] if r["alpha"] is not None and r["forward"] is not None]
            report["reason"] += f" ｜ 条件付き重心範囲 {len(computed)} 点（制約は「重心範囲」で確認）"
    except (OSError, ValueError, KeyError, OverflowError) as exc:
        report.update(status="追加解析不可", reason=str(exc))
    write_json(result.archive/"fixed-stick.json", report)
    return report
