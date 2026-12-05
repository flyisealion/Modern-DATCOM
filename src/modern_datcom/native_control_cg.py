"""Fixed-alpha pitch balance at actual ZCG. NASA/TM-2006-214536 §2.3.1.

Between consecutive elevator samples, linear interpolation of Cm and CN gives
a continuous monotone ratio when CN stays positive. Require the specified
static margin at all sampled elevator settings, a conservative criterion.
"""
import math

METRES_PER_UNIT = {"m": 1., "cm": .01, "ft": .3048, "in": .0254}
LIMITS = ("指定迎角・自由大気・無推力の空力ピッチ釣合い。昇降舵以外は中立。"
          "重量との揚力釣合い、操舵力、離着陸・失速・動的安定は別途評価。運用限界の認定値ではありません。")


def intersect(row, lowers, uppers):
    low = max(lowers, key=lowers.get)
    high = min(uppers, key=uppers.get)
    row.update(lower_constraints=lowers, upper_constraints=uppers, forward_driver=low, aft_driver=high)
    if lowers[low] > uppers[high]:
        row.update(status="共通範囲なし", reason=f"前限（{low}）が後限（{high}）を超えます。")
    else:
        row.update(status="条件付き推算", forward=lowers[low], aft=uppers[high],
                   reason=f"前限：{low} ／ 後限：{high}")


def cg_ranges(tables, min_margin_percent, published_m=None):
    groups = {}
    for table in tables:
        if "delta_deg" in table:
            groups.setdefault(table["table"], []).append(table)
    result = []
    for number, group in groups.items():
        group.sort(key=lambda t: t["delta_deg"])
        base = group[0]
        deltas = [t["delta_deg"] for t in group]
        unit = base["unit"]
        context = dict(table=number, case_id=base["case_id"], mach=base["mach"], unit=unit,
                       xcg=base["xcg"], zcg=base["zcg"], cbarr=base["cbarr"], gross_mac=base["gross_mac"],
                       deltas=deltas, min_margin_percent=min_margin_percent, published_m=published_m,
                       method="fixed-alpha pitch trim and all-elevator stick-fixed stability", limits=LIMITS)
        by_angle = []
        for i, p in enumerate(base["points"]):
            if p["alpha"] < 0:
                continue
            row = dict(context, alpha=p["alpha"], forward=None, aft=None, status="対象外")
            by_angle.append(row)
            if len(set(deltas)) != len(deltas) or len(deltas) < 2:
                row["reason"] = "同じ飛行条件に異なる昇降舵角が2点以上必要です。"
                continue
            nodes = [t["points"][i] for t in group]
            if any(n["alpha"] != p["alpha"] or any(n.get(k) is None or not math.isfinite(n[k])
                   for k in ("fixed_cm","fixed_cn","cn_per_degree","x_np")) for n in nodes):
                row["reason"] = "指定した昇降舵角のいずれかで全機係数または中立点が欠損しています。"
                continue
            if any(n["fixed_cn"] <= 0 or n["cn_per_degree"] <= 0 for n in nodes):
                row["reason"] = "補間区間に正の法線力・正の法線力傾斜を確認できません。"
                continue
            roots = [base["xcg"] - base["cbarr"] * n["fixed_cm"] / n["fixed_cn"] for n in nodes]
            stability = [n["x_np"] - base["gross_mac"] * min_margin_percent / 100 for n in nodes]
            row["nodes"] = [dict(elevator_deg=d, cm=n["fixed_cm"], cn=n["fixed_cn"], x_np=n["x_np"],
                                 trim_x=root, stability_aft=cap)
                            for d,n,root,cap in zip(deltas,nodes,roots,stability)]
            lowers = {"昇降舵のピッチ釣合い": min(roots)}
            uppers = {"昇降舵のピッチ釣合い": max(roots), "全舵角の要求静的余裕": min(stability)}
            if published_m is not None:
                scale = METRES_PER_UNIT[unit]
                lowers["入力した飛行規程の前限"] = published_m[0] / scale
                uppers["入力した飛行規程の後限"] = published_m[1] / scale
            intersect(row, lowers, uppers)
        result.extend(by_angle)
        summary = dict(context, alpha=None, angles=[r["alpha"] for r in by_angle], forward=None, aft=None)
        empty = next((r for r in by_angle if r["status"] == "共通範囲なし"), None)
        if empty is not None:
            summary.update(status="共通範囲なし", reason=f"迎角 {empty['alpha']:g}° で範囲が空です。")
        elif not by_angle or any(r["forward"] is None for r in by_angle):
            summary.update(status="対象外", reason="全非負迎角での制約を確認できません。")
        else:
            intersect(summary, {f"迎角 {r['alpha']:g}°": r["forward"] for r in by_angle},
                      {f"迎角 {r['alpha']:g}°": r["aft"] for r in by_angle})
        result.append(summary)
    return result
