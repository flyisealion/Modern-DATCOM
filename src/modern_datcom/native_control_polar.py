"""Evaluate independently supplied whole-aircraft fixed-control CM/CN curves."""
import csv
from collections import defaultdict
import io
import math

from .native_fixed_stick import ForceTable, estimate

COLUMNS = ("input_sha256","table","case_id","mach","length_unit","xcg","zcg","cbarr","sref",
           "gross_mac","surface","delta_left_deg","delta_right_deg","source","alpha_deg","cm","cn")
SURFACES = {"flap":"主翼フラップ","aileron":"エルロン","elevator":"昇降舵"}


def template(report):
    anchors = [t for t in report["tables"] if t["source"]=="Original HEADR" and t["control"]=="操舵中立"]
    if not anchors:
        raise ValueError("雛形には操舵中立・全機の参照ケースが必要です。")
    stream=io.StringIO(newline="")
    writer=csv.writer(stream)
    writer.writerow(COLUMNS)
    for t in anchors:
        for pt in t["points"]:
            if pt["alpha"]>=0:
                writer.writerow([report["input_sha256"],t["table"],t["case_id"],t["mach"],t["unit"],
                    t["xcg"],t["zcg"],t["cbarr"],t["sref"],t["gross_mac"],"","","","",pt["alpha"],"",""])
    return stream.getvalue().encode("utf-8-sig")


def number(value):
    x=float(value)
    if not math.isfinite(x):
        raise ValueError("CSVには有限の数値を指定してください。")
    return x


def supplied_tables(report, data):
    reader=csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if tuple(reader.fieldnames or ())!=COLUMNS:
        raise ValueError("固定舵角ポーラCSVの列が雛形と一致しません。")
    anchors = {t["table"]:t for t in report["tables"] if t["control"]=="操舵中立" and t["source"]=="Original HEADR"}
    groups=defaultdict(dict)
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError(f"CSV {reader.line_num}行の列数を確認してください。")
        if not any(row[k].strip() for k in ("surface","delta_left_deg","delta_right_deg","source","cm","cn")):
            continue
        t=anchors.get(int(row["table"]))
        if (not t or row["input_sha256"]!=report["input_sha256"] or row["case_id"]!=t["case_id"]
                or row["length_unit"]!=t["unit"] or any(number(row[k])!=t[k] for k in
                    ("mach","xcg","zcg","cbarr","sref","gross_mac"))):
            raise ValueError(f"CSV {reader.line_num}行の入力ファイル・全機構成・飛行条件・基準量が一致しません。")
        kind=row["surface"].strip().lower()
        left,right=number(row["delta_left_deg"]),number(row["delta_right_deg"])
        source=row["source"].strip()
        if kind not in SURFACES or not source:
            raise ValueError("surface と全機データの出典 source を指定してください。")
        if kind=="aileron":
            if not (left==right==0 or left<0<right or right<0<left):
                raise ValueError("エルロンは左右逆方向の舵角を指定してください。")
        elif left!=right:
            raise ValueError("フラップ・昇降舵は左右同じ舵角を指定してください。")
        alpha=number(row["alpha_deg"])
        cells=groups[t["table"],kind,left,right,source]
        if alpha in cells or alpha<0 or not any(p["alpha"]==alpha for p in t["points"]):
            raise ValueError(f"CSV {reader.line_num}行の迎角が重複または参照スケジュール外です。")
        if bool(row["cm"].strip())!=bool(row["cn"].strip()):
            raise ValueError("全機 CM と CN は同じ迎角でそろえてください。")
        cells[alpha]=(number(row["cm"]),number(row["cn"])) if row["cm"].strip() else (None,None)
    if not groups:
        raise ValueError("CSVに出典と全機CM・CNを入力してください。")
    results=[]
    for (n,kind,left,right,source),cells in groups.items():
        t=anchors[n]
        curve=tuple((pt["alpha"],*cells.get(pt["alpha"],(None,None))) for pt in t["points"] if pt["alpha"]>=0)
        valid=[cm is not None for _,cm,_ in curve]
        force=ForceTable(t["heading"],t["case_id"],t["unit"],True,t["mach"],t["xcg"],t["zcg"],t["cbarr"],
                         t["gross_mac"],t["sref"],curve)
        points=[]
        for i in range(len(curve)):
            p=estimate(force,i,valid)
            if p["x_np"] is not None:
                p["reason"]="利用者提供の舵角固定・全機CM/CNから局所推定。精度は入力ポーラに依存。"
            points.append(p)
        results.append(dict(t, control=f"{SURFACES[kind]} 左{left:+g}° 右{right:+g}° 固定",
                            source=source,origin="外部全機ポーラ",left_deg=left,right_deg=right,points=points))
    return results
