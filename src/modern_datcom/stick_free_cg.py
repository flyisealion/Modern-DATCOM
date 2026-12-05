"""Optional longitudinal design estimate, booklet A-② pp.54–61 / A-③ pp.65–68."""
from dataclasses import asdict, dataclass, field
from math import isfinite, radians

METHOD = "booklet-a2-stick-free-cg"
SOURCE = "『超軽量動力機の型式証明申請に基づく空力強度算定の実例』別紙A-② pp.54–61、A-③ pp.65–68"
# Booklet regression fixture.
PAPER = dict(mac=.940, lemac=.290, arm=3.444-.116, ac=25., sw=10.8, sh=1.66,
             aw=.064, ah=.057, eta=.85, deps=.427, tau=.85, cha=-.0104,
             chd=-.0139, reserve=1., forward=23.8, tolerance=7.)

@dataclass
class Assessment:
    condition: str
    inputs: dict
    evidence: dict
    method: str = METHOD
    source: str = SOURCE
    convention: str = "主翼MAC前縁基準・後方正 [% MAC]、STA [m]、昇降舵後縁下げ正、局所勾配 [1/deg]"
    verification: str = "資料例で検算。個別機の実測・飛行試験との照合は未実施。"
    status: str = "未評価"
    reasons: list = field(default_factory=list)
    intermediates: dict = field(default_factory=dict)
    positions: dict = field(default_factory=dict)
    stations_m: dict = field(default_factory=dict)

    def record(self):
        return asdict(self)


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)


def assess(values, *, reversible, condition, evidence, landing=None):
    """Evaluate independent limits. Absent/invalid criteria never produce usable limits."""
    r = Assessment(condition, dict(values), dict(evidence))
    r.evidence["linear_reversible_assumptions_confirmed"] = bool(reversible)
    p = r.positions
    d = r.intermediates

    def valid(key):
        return finite(values.get(key))

    def has(keys):
        return all(valid(k) for k in keys.split())

    v = values
    if landing is not None:
        from .landing_flare import landing_forward
        flare = landing_forward(v, landing)
        d["landing_flare"] = flare.record()
        if flare.forward is not None:
            p["forward"] = flare.forward
        else:
            r.reasons.append(flare.reason)
    elif valid("forward") and str(evidence.get("forward_source", "")).strip():
        p["forward"] = v["forward"]
    else:
        r.reasons.append("前限は、出典のある既知の値を入力するか、着陸引き起こしから計算してください。")

    if not condition.strip():
        r.reasons.append("評価する機体と飛行条件を指定してください。")
    elif not reversible:
        r.reasons.append("通常尾翼の線形領域・昇降舵自由の成立条件を確認してください。")
    elif not has("mac arm ac sw sh aw ah eta deps tau cha chd"):
        r.reasons.append("中立点の計算に必要な寸法・空力データが不足しています。")
    elif min(v[k] for k in ("mac", "arm", "sw", "sh", "aw", "ah", "eta")) <= 0:
        r.reasons.append("MAC、尾翼までの距離、面積、揚力傾斜、動圧比には正値が必要です。")
    elif not (0 <= v["deps"] < 1 and 0 < v["tau"] <= 1 and v["chd"] < 0):
        r.reasons.append("対象は吹き下ろし勾配 0以上1未満、舵効き 0超1以下、復元性のある Chδ<0 の通常尾翼です。")
    else:
        # Slopes are based on each surface's own area, both per degree.
        R = v["eta"] * (v["ah"] / v["aw"]) * (v["sh"] / v["sw"]) * (1 - v["deps"])
        F = 1 - v["tau"] * (v["cha"] / v["chd"])
        L = v["arm"] / v["mac"]
        if not all(map(finite, (R, F, L))) or not 0 <= F <= 1 or L <= v["ac"]/100:
            r.reasons.append("この実装の適用範囲は 0 ≤ F ≤ 1 かつ水平尾翼空力中心が主翼空力中心より後方です。")
        else:
            fixed = (v["ac"] + 100 * R * L) / (1 + R)
            free = (v["ac"] + 100 * R * F * L) / (1 + R * F)
            if all(map(finite, (fixed, free))):
                d.update(R=R, F=F, tail_arm_over_mac=L, fixed_np_percent=fixed)
                p["free_np"] = free
            else:
                r.reasons.append("中立点を有限値で計算できません。単位と入力を確認してください。")

    if "free_np" in p:
        if valid("reserve") and v["reserve"] >= 0 and finite(p["free_np"] - v["reserve"]):
            p["aft"] = p["free_np"] - v["reserve"]
        else:
            r.reasons.append("後限には、舵自由中立点から確保する余裕 [% MAC] を入力してください。")
    if "forward" in p and "aft" in p:
        width = p["aft"] - p["forward"]
        if not finite(width) or width <= 0:
            r.reasons.append("前限が後限以上です。正の幅をもつ重心範囲はありません。")
        elif not valid("tolerance") or v["tolerance"] < 0:
            r.reasons.append("公差を適用するには、最終範囲幅に対する片側の割合 [%] を入力してください。")
        else:
            t = v["tolerance"] / 100
            inner = width / (1 + 2*t)
            end = inner*t
            low, high = p["forward"] + end, p["aft"] - end
            if finite(inner) and finite(end) and low < high:
                p.update(inner_forward=low, inner_aft=high)
                d.update(raw_width_percent=width, usable_width_percent=inner, each_tolerance_percent=end)
                if finite(end*v["mac"]*10):
                    d["each_tolerance_mm"] = end*v["mac"]*10
            else:
                r.reasons.append("公差適用後の両端を有限精度で区別できません。")
    if has("lemac mac") and v["mac"] > 0:
        for name, percent in p.items():
            station = v["lemac"] + percent/100*v["mac"]
            if finite(station):
                r.stations_m[name] = station
    r.status = "範囲算出" if "inner_aft" in p else "一部算出" if p else "未評価"
    return r


def downwash_points(output, labels):
    """Use just two printed cells from one whole-configuration row, never cross-copy cases."""
    from .native_result_labels import WHOLE
    for i, (table, label) in enumerate(zip(output.tables, labels, strict=True), 1):
        if table.kind != "downwash" or label.scope != WHOLE:
            continue
        ctx = table.context
        mach = ctx.get("flight", {}).get("MACH", {}).get("value")
        if not finite(mach) or not 0 <= mach < 1:
            continue
        for row in table.rows:
            cells = row["values"]
            alpha = cells["ALPHA"]["value"]
            if not finite(alpha):
                continue
            data = {k: cells[c]["value"] for k, c in (("eta","Q/QINF"), ("deps","D(EPSLON)/D(ALPHA)"))
                    if finite(cells[c]["value"])}
            name = f"表{i} ｜ {ctx.get('case_id') or label.configuration} ｜ M {mach:g} ｜ α {alpha:g}°"
            yield name, data, dict(table=i, line=row["line"], case_id=ctx.get("case_id"),
                                   configuration=ctx.get("configuration"), flight=ctx.get("flight"),
                                   alpha_deg=alpha, output_sha256=output.source_sha256,
                                   printed_cells={c:cells[c] for c in ("Q/QINF","D(EPSLON)/D(ALPHA)")})


def landing_incidence(case):
    """Root chord datum, positive nose-down relative to the wing (DATCOM Fig. 5)."""
    if case.inherited or not {"WGPLNF", "HTPLNF"}.issubset(f.group for f in case.fields):
        return {}
    wing = case.scalar("SYNTHS", "ALIW")
    tail = case.scalar("SYNTHS", "ALIH")
    if not all(finite(v) for v in (wing, tail)) or not finite(wing-tail):
        return {}
    return {"ih": wing-tail}


def component_reference_slopes(output, target_table, areas):
    """Isolated-surface 0-degree CLA as a reference for the confirmed linear model.

    DATCOM Vol. I §6.1.3. The output is based on SREF. One observed zero-angle
    cell per surface and condition is required. Its value is never inferred
    from the whole-aircraft slope or from section data.
    """
    from .native_fields import METRES
    from .native_result_labels import heading_parts
    from bisect import bisect_left
    target = target_table.context
    starts = [i for i,line in enumerate(output.raw_lines,1)
              if "THE FOLLOWING IS A LIST OF ALL INPUT CARDS FOR THIS CASE" in line]
    segment = bisect_left(starts, target_table.header_line)
    flight = target.get("flight", {})
    units = (target.get("flight_units_raw") or "").split()
    length = METRES.get(units[0].lower()) if units else None
    area = flight.get("SREF", {}).get("value")
    if not target.get("case_id") or not length or not finite(area) or area <= 0:
        return {}, {}
    values, sources = {}, {}
    for part, field, area_key in (("WING","aw","sw"), ("HORIZONTAL TAIL","ah","sh")):
        surface_area = areas.get(area_key)
        if not finite(surface_area) or surface_area <= 0:
            continue
        matching = [(n,t) for n,t in enumerate(output.tables, 1) if t.kind == "static"
                    and bisect_left(starts, t.header_line) == segment
                    and heading_parts(t.context.get("configuration")) == {part}
                    and all(t.context.get(k) == target.get(k) for k in ("case_id","flight","flight_units_raw"))
                    and set(t.context.get("power_effect_lines", {})) == set(target.get("power_effect_lines", {}))]
        if len(matching) != 1:
            continue
        number, table = matching[0]
        unit = table.context.get("derivative_units")
        zero = [row for row in table.rows if row["values"]["ALPHA"]["value"] == 0]
        if len(zero) != 1 or unit not in ("per_degree", "per_radian"):
            continue
        cell = zero[0]["values"]["CLA"]
        slope = cell.get("value")
        if cell.get("status") != "value" or not finite(slope) or slope <= 0:
            continue
        ref_area = area*length**2
        value = slope * (radians(1.) if unit == "per_radian" else 1.) * ref_area / surface_area
        if finite(value):
            values[field] = value
            sources[field] = dict(table=number, line=zero[0]["line"], surface=part, alpha_deg=0.,
                                  native_cla=cell, derivative_unit=unit, sref_m2=ref_area,
                                  surface_area_m2=surface_area, unit="1/degree")
    return values, sources


def planform_inputs(case):
    """Unbroken trapezoid: geometric full-planform MAC, in the raw SYNTHS datum."""
    from math import radians, tan
    from .native_fields import METRES
    scale = METRES.get(case.unit)
    data = {}
    if not scale or case.inherited:
        return data
    for group, key in (("WGPLNF","sw"), ("HTPLNF","sh")):
        if case.scalar(group,"TYPE") != 1 or any(case.scalar(group,k) not in (None,0)
                for k in ("SSPNOP","SSPNDD")):
            continue
        cr, ct, span = (case.scalar(group,k) for k in ("CHRDR","CHRDTP","SSPN"))
        if not all(finite(v) and v>0 for v in (cr,ct,span)):
            continue
        data[key] = (cr+ct)*span*scale**2
        if key != "sw" or case.scalar("SYNTHS","ALIW") != 0 or case.scalar(group,"TWISTA") not in (None,0):
            continue
        taper = ct/cr
        data["mac"] = scale*(2*cr/3)*(1+taper+taper*taper)/(1+taper)
        x, sweep, fraction = case.scalar("SYNTHS","XW"), case.scalar(group,"SAVSI"), case.scalar(group,"CHSTAT")
        if all(map(finite,(x,sweep,fraction))) and abs(sweep)<90 and 0<=fraction<=1:
            tan_le = tan(radians(sweep)) + fraction*(cr-ct)/span
            y_mac = span*(1+2*taper)/(3*(1+taper))
            data["lemac"] = scale*(x+y_mac*tan_le)
    return {k:v for k,v in data.items() if finite(v)}
