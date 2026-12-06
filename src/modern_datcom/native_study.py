"""Student study views over printed native results. No coefficient calculations."""
from .ui_language import tr
from dataclasses import dataclass, replace
from pathlib import Path
import json

from .native_backend import NativeRunResult, digest, parse_native_output, quantity_unit, table_series
from .native_preview import read_cases
from .body_profiles import active_profiles
from .control_surface import ControlPairError, validate_pairs
from .native_result_labels import configuration_label, power_label

BW = "WING-BODY CONFIGURATION"
BWH = "WING-BODY-HORIZONTAL TAIL CONFIGURATION"
BWHV = "WING-BODY-VERTICAL TAIL-HORIZONTAL TAIL CONFIGURATION"
CONDITIONS = ("MACH", "ALTITUDE", "VELOCITY", "PRESSURE", "TEMPERATURE", "REYNOLDS_PER_LENGTH")
REFERENCES = ("SREF", "CBARR", "BLREF", "XCG", "ZCG")


@dataclass(frozen=True)
class Finding:
    case: int
    target: str
    message: str
    blocking: bool = False


def check_deck(text):
    cases = read_cases(text)
    if not text.strip() or not text.isascii() or "\0" in text:
        return [Finding(0, "deck", tr("半角英数字の DATCOM 入力を開くか、教材機を選んでください。"), True)]
    issues = []
    aileron_fields = []
    for i, case in enumerate(cases):
        if not case.inherited:
            aileron_fields = []
        aileron_fields.extend(f for f in case.fields if f.group == "ASYFLP")
        controls = replace(case, fields=aileron_fields)
        if controls.scalar("ASYFLP", "STYPE") == 4:
            count = controls.scalar("ASYFLP", "NDELTA")
            left = controls.vector("ASYFLP", "DELTAL")
            right = controls.vector("ASYFLP", "DELTAR")
            if count not in range(1, 10) or any(len(side) < count or None in side[:int(count)]
                                                for side in (left, right)):
                issues.append(Finding(i, "wing", tr("補助翼の条件数と左右の舵角を確認してください。"), True))
            else:
                try:
                    validate_pairs("aileron", zip(left[:int(count)], right[:int(count)]))
                except ControlPairError as exc:
                    issues.append(Finding(i, "wing", str(exc), True))
        if case.profile_error:
            issues.append(Finding(i,"body",case.profile_error,True))
        elif case.body_profiles and not case.inherited and len(active_profiles(case))!=len(case.body_profiles):
            issues.append(Finding(i,"body",tr("一部の輪郭点と BODY 寸法が一致しません。図では該当断面を楕円で表示し、計算には現在の BODY 寸法を使用します。")))
        names = {(f.group, f.name.split("(")[0]) for f in case.fields}
        if case.inherited:
            issues.append(Finding(i, "deck", tr("SAVE で引き継ぐ項目は継承元のケースで確認してください。")))
            continue
        if not names:
            issues.append(Finding(i, "deck", tr("このケースには解析用の入力項目がありません。"), True))
            continue
        nx = case.scalar("BODY", "NX")
        if nx in range(2, 21):
            for key in ("X", "R", "S", "P", "ZU", "ZL"):
                if ("BODY", key) not in names and key != "X":
                    continue
                values = case.vector("BODY", key)[:int(nx)]
                if not values and ("BODY", key) in names:
                    # The preview reader does not decode all native numeric syntax.
                    issues.append(Finding(i, "body", tr('{0} の配列を原文で確認してください。').format(key)))
                elif len(values) < nx or None in values:
                    count = sum(v is not None for v in values)
                    radius_only = key=="R" and not any(("BODY",k) in names for k in ("S","ZU","ZL"))
                    issues.append(Finding(i, "body", tr('胴体は {0} 断面、{1} の入力は {2} 点です。').format(int(nx), key, count), key=="X" or radius_only))
                elif key == "X" and any(b <= a for a,b in zip(values,values[1:])):
                    issues.append(Finding(i, "body", tr("胴体断面 X を機首から昇順に入力してください。"), True))
        for g, part in (("WGPLNF","wing"), ("HTPLNF","tail")):
            span, exposed = (case.scalar(g,k) for k in ("SSPN","SSPNE"))
            if span is not None and exposed is not None and exposed > span:
                issues.append(Finding(i, part, tr("露出半幅 SSPNE が理論半幅 SSPN を超えています。"), True))
        if not any(g == "FLTCON" for g,k in names):
            issues.append(Finding(i, "flight", tr("飛行条件が未入力です。速度または Mach と迎角を確認してください。")))
    return issues


def token(t, key):
    return t.context.get("flight", {}).get(key, {}).get("raw", "").strip()


def condition(t, *, refs=True):
    fields = CONDITIONS + (REFERENCES if refs else ())
    return (t.context.get("case_id"), t.context.get("flight_units_raw"), t.context.get("derivative_units"),
            *(token(t,k) for k in fields))


def context_label(table):
    heading = table.context.get("configuration") or tr("構成未印字")
    units = (table.context.get("flight_units_raw") or "").split()
    unit = units[-1] if units else tr("原文単位不明")
    power = power_label(table.context)
    prefix = power + " ｜ " if power else ""
    return (tr('{0}{1} ｜ マッハ数 {2} ｜ 重心 X={3}, Z={4} {5}').format(prefix, configuration_label(heading), token(table, 'MACH') or '—', token(table, 'XCG') or '—', token(table, 'ZCG') or '—', unit))


def full_heading(deck, case_id):
    """Only explicitly described conventional configurations with a unique CASEID."""
    matches = [c for c in read_cases(deck) if c.title == case_id]
    if len(matches) != 1 or matches[0].inherited:
        return None
    groups = {f.group for f in matches[0].fields}
    if not {"BODY","WGPLNF"} <= groups or groups & {"VFPLNF","TVTPAN"}:
        return None
    has_ht, has_vt = "HTPLNF" in groups, "VTPLNF" in groups
    if has_vt:
        return BWHV if has_ht else "WING-BODY-VERTICAL TAIL CONFIGURATION"
    return BWH if has_ht else BW


@dataclass(frozen=True)
class Curve:
    name: str
    points: tuple
    samples: tuple
    context: str
    run: str
    line: int
    quantity: str
    unit: str
    cma: tuple
    cma_unit: str


def curve(result, table, quantity, prefix):
    rows = tuple((r["values"]["ALPHA"]["value"], r["values"][quantity]["value"],
                  r["values"][quantity]["raw"].strip(), r["values"][quantity]["status"]) for r in table.rows)
    return Curve(prefix+" "+context_label(table), table_series(table,quantity), rows,
                 table.context.get("case_id") or tr("CASEID未印字"), str(result.archive),
                 table.header_line, quantity, quantity_unit(table,quantity),
                 tuple(r["values"]["CMA"]["raw"].strip() for r in table.rows),quantity_unit(table,"CMA"))


def matching(result, anchor, heading, *, refs=True):
    candidates = [t for t in result.output.tables if t.kind == "static" and
                  t.context.get("configuration") == heading and condition(t,refs=refs) == condition(anchor,refs=refs)
                  and t.context.get("power_effect_lines", {}).keys() == anchor.context.get("power_effect_lines", {}).keys()]
    if len(candidates) != 1:
        raise ValueError(tr("この条件の ")+configuration_label(heading)+
                         (tr(" 出力なし") if not candidates else tr(" の表が複数あり、一意に選択できません。")))
    return candidates[0]


def changed_reference_scale(before, after):
    """Different reference dimensions change the magnitude of printed coefficients."""
    return "、".join(f"{key} {token(before,key)} → {token(after,key)}" for key in
                    ("SREF", "CBARR", "BLREF") if token(before,key) != token(after,key))


def edit_summary(before, after):
    """Show input-level changes including unstructured cards in a unified diff."""
    from difflib import unified_diff
    changes = list(unified_diff(before.splitlines(),after.splitlines(),fromfile=tr("基準案"),tofile=tr("変更案"),n=0))
    if not changes:
        return tr("基準案と同じ入力です。")
    from .native_fields import METRES
    summary=[]
    for a,b in zip(read_cases(before),read_cases(after)):
        if a.title!=b.title or a.unit!=b.unit or a.unit not in METRES:
            continue
        old,new=a.scalar("SYNTHS","XCG"),b.scalar("SYNTHS","XCG")
        if old is not None and new is not None and old!=new:
            mm=(new-old)*METRES[a.unit]*1000
            summary.append(tr('{0}\u3000重心 XCG {1:g} → {2:g} {3}（{4}へ {5:.5g} mm、入力寸法）').format(a.title, old, new, b.unit, tr('後方') if mm > 0 else tr('前方'), abs(mm)))
    return "\n".join([*summary,*changes])


def read_baseline(path):
    path=Path(path)
    meta=json.loads(path.read_text(encoding="utf8"))
    if not isinstance(meta,dict) or meta.get("schema")!="original-datcom-run/1" or meta.get("status")!="COMPLETED":
        raise ValueError(tr("完了した Original DATCOM 実行の run.json を選択してください。"))
    if not isinstance(meta.get("engine"),dict) or not meta["engine"].get("sha256"):
        raise ValueError(tr("計算エンジンを識別する情報が記録されていません。"))
    folder=path.parent
    deck=(folder/"input.inp").read_bytes()
    out=parse_native_output(folder/"datcom.out")
    if digest(deck)!=meta.get("input_sha256") or out.source_sha256!=meta.get("output_sha256"):
        raise ValueError(tr("保存時のハッシュと入力または出力が一致しません。"))
    return NativeRunResult("COMPLETED",meta.get("reason",""),folder,meta,out),deck.decode("ascii")


def measurement(model, key):
    """Projected span dimensions use common model metres, irrespective of sweep."""
    if not model:
        return None
    if key == "reference.xcg" and model.cg is not None:
        return ((0.,0.,0.), (model.cg[0],0.,0.), "XCG")
    prefix, _, field = key.rpartition(".")
    part = {"wing":"wing","horizontal_tail.planform":"tail"}.get(prefix)
    panel = next((p.points for p in model.paths if p.component == part and p.role=="exposed_panel"
                  and p.points[1][1] > 0), None)
    if panel is None:
        return None
    inner, tip, tip_te, _ = panel
    x,span,z = tip
    if field in ("span","semispan","exposed_semispan"):
        y = {"span":-span,"semispan":0.,"exposed_semispan":inner[1]}[field]
        return ((x,y,z),tip,{"span":tr("全幅 2 × SSPN"),"semispan":tr("理論半幅 SSPN"),"exposed_semispan":tr("露出半幅 SSPNE")}[field])
    if field == "tip_chord":
        return (tip,tip_te,tr("翼端弦長 CHRDTP"))
    if field == "root_chord":
        inboard = next((p.points for p in model.paths if p.component==part and p.role=="theoretical_inboard"), None)
        return ((inboard or panel)[0],(inboard or panel)[3],tr("理論翼根弦長 CHRDR"))
    return None
