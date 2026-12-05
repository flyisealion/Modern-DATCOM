"""Additional held-control loads, expressed on the DATCOM aircraft references."""
import math
import re

# Report keys distinguish lift from roll, and normal force from yaw.
FIELDS = (
    ("CL", "fixed_cl", "全機揚力係数"),
    ("CD", "fixed_cd", "全機抗力係数"),
    ("CA", "fixed_ca", "全機軸力係数（後方正）"),
    ("BASE_Y", "fixed_cy", "全機横力係数（右正）"),
    ("BASE_ℓ", "fixed_roll", "全機ロール係数（右主翼下げ正・機体軸）"),
    ("BASE_n", "fixed_yaw", "全機ヨー係数（機首右向き正・機体軸）"),
)


def symmetric_reference(case):
    """Symmetry at beta=0, wings paired and fin centred with symmetric section."""
    fins = case.airfoil_cards("V")
    if len(fins) != 1 or not re.fullmatch(r"NACA-V-4-00\d\d", fins[0].value.strip(), re.I):
        return False
    if any(f.group in {"VTSCHR", "VFPLNF", "TVTPAN"} for f in case.fields):
        return False
    for group, names in (("SYNTHS", ("YV", "PHIV")), ("VTPLNF", ("TWISTA", "DHDADI", "DHDADO"))):
        for name in names:
            if any(f.group == group and f.name.split("(")[0] == name for f in case.fields):
                if case.scalar(group, name) != 0:
                    return False
    return True


def attach_loads(tables, anchors, output):
    from .native_fixed_stick import matches_print
    bound = {ref["table"]: (case, force) for case, force, _, ref in anchors}
    for table in tables:
        case, force = bound[table["table"]]
        symmetric = symmetric_reference(case)
        static = output.tables[table["table"] - 1]
        table["blref"] = force.lateral_reference
        for point, native, row in zip(table["points"], force.lift_drag_axial, static.rows, strict=True):
            base = {}
            for key, val in zip(("cl","cd","ca"), native):
                cell = row["values"][key.upper()]
                base[key] = val if matches_print(val, cell) else None
            terms = point.get("control_terms", {})
            trace = dict(native_baseline=base, lateral_symmetric=symmetric,
                         lateral_axis="body X forward, Y right, Z down; DATCOM BLREF",
                         baseline_table=table["table"], availability={})
            point["load_trace"] = trace
            inc = dict(cl=0.,cd=0.,ca=0.,cy=0.,roll=0.,yaw=0.)
            if "avl_held" in terms:
                held, clean = terms["avl_held"], terms["avl_clean"]
                inc = {key: held[key] - clean[key] for key in inc}
                if force.lateral_reference and force.lateral_reference > 0:
                    ratio = held["bref"] / force.lateral_reference
                    trace["avl_bref_over_blref"] = ratio
                    inc["roll"] *= ratio
                    inc["yaw"] *= ratio
                else:
                    inc.update(roll=None,yaw=None)
                trace["method"] = "DATCOM neutral + AVL deflected minus AVL neutral"
            elif table.get("delta_deg", 0.) != 0. and point.get("fixed_cm") is not None:
                inc["cl"] = terms["delta_cl"]
                inc["cd"] = terms["delta_cdmin"] + terms["delta_cdi"]
                a = math.radians(point["alpha"])
                inc["ca"] = inc["cd"] * math.cos(a) - inc["cl"] * math.sin(a)
                trace["method"] = "HEADR + OUTPT2 plain elevator increments, flight-alpha rotation"
            else:
                trace["method"] = "HEADR neutral"
            trace["increments"] = inc
            trace["baselines"] = {**base, **dict.fromkeys(("cy","roll","yaw"), 0. if symmetric else None)}
            for key in inc:
                baseline = trace["baselines"][key]
                value = None
                if point.get("fixed_cm") is None:
                    why = "該当する迎角・舵角の全機荷重が欠損または適用範囲外"
                elif baseline is None:
                    why = "原版の基準係数を確認できない" if key in base else "横滑りゼロの左右対称基準を確認できない"
                elif inc[key] is None:
                    why = "横・方向モーメントの基準長が不明"
                else:
                    value = baseline + inc[key]
                    why = ("左右対称・横滑りゼロの基準値 ＋ 操舵増分" if key not in base
                           else trace["method"])
                point["fixed_" + key] = value
                trace["availability"][key] = why
