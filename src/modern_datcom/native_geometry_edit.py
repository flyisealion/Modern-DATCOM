"""Field-level edits for the native deck geometry browser (editor offsets are Unicode)."""
from collections import defaultdict
from math import isfinite
import re
from .native_fields import METRES
from .native_numeric import decimal_literal

PARTS = {"body":"胴体", "wing":"主翼", "tail":"水平尾翼", "vertical":"垂直尾翼", "ventral":"腹びれ"}
GROUPS = {"body":"BODY","wing":"WGPLNF","tail":"HTPLNF","vertical":"VTPLNF","ventral":"VFPLNF"}
LOCATIONS = {"wing":("XW","ZW","ALIW"), "tail":("XH","ZH","ALIH"),
             "vertical":("XV","ZV"), "ventral":("XVF","ZVF")}
STATIONS = ("X","R","S","P","ZU","ZL")


def surface_fields(part):
    plan = ["CHRDR","CHRDTP","SSPN","SSPNE","SAVSI","CHSTAT","TWISTA"]
    if part in ("wing","tail"):
        plan.append("DHDADI")
    return [(GROUPS[part],key) for key in plan] + [("SYNTHS",key) for key in LOCATIONS[part]]


def literal(value):
    value = value.strip().upper()
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[DE][+-]?[0-9]+)?",value):
        raise ValueError("半角の数値を入力してください。")
    if not isfinite(float(value.replace("D","E"))) or len(value)>40:
        raise ValueError("有限の数値を40文字以内で入力してください。")
    return decimal_literal(value)


def translation_edits(case, part, dx_m, dz_m):
    """Translate the drawn part in the common datum. The viewport uses metres."""
    if not case or case.inherited or case.unit not in METRES:
        raise ValueError("明示入力されたケースと長さ単位を確認してください。")
    if part not in GROUPS or not any(f.group == GROUPS[part] for f in case.fields):
        raise ValueError("このケースに部品の明示入力がありません。")
    dx, dz = dx_m / METRES[case.unit], dz_m / METRES[case.unit]
    if not all(map(isfinite, (dx, dz))):
        raise ValueError("移動量が有限の範囲を超えています。")
    if part == "body":
        if dz:
            raise ValueError("対称胴体は全断面の前後位置 X を移動できます。")
        count = case.scalar("BODY", "NX")
        stations = case.vector("BODY", "X")
        if count not in range(2,21) or len(stations)<count or None in stations[:int(count)]:
            raise ValueError("胴体断面の前後位置を確認してください。")
        return {("BODY","X"): [drag_literal(x+dx) for x in stations[:int(count)]]} if dx else {}
    changes = {}
    for key, delta in zip(LOCATIONS[part], (dx, dz)):
        if delta:
            original = case.scalar("SYNTHS", key)
            if original is None:
                # The drawn vertical panels use ZV=0 / ZVF=0 when omitted.
                if key not in ("ZV","ZVF") or any(f.group=="SYNTHS" and f.name==key for f in case.fields):
                    raise ValueError(f"{key} の位置を確認してください。")
                original = 0.
            changes["SYNTHS",key] = [drag_literal(original+delta)]
    return changes


def drag_literal(value):
    from .native_numeric import real_literal
    mantissa, separator, exponent=real_literal(value).partition("E")
    short=mantissa.rstrip("0").rstrip(".")
    if value.is_integer() and abs(value)<100000000:
        return str(int(value))
    return short+separator+exponent


def deck_edits(text,case,changes):
    """Replace effective assignments; append overrides for indexed segments or packed lines."""
    pending = defaultdict(list)
    edits = []
    projected = text
    fields = case.fields if case else []
    # Start on the right so offsets and 80-column checks account for adjacent edits.
    for (group,key),values in sorted(changes.items(),key=lambda item: max(
            (f.start for f in fields if (f.group,f.name.split("(")[0])==item[0]),default=-1),reverse=True):
        values = [literal(v) for v in values]
        name = key+"(1)" if key in STATIONS and group=="BODY" else key
        matching = [f for f in fields if f.group==group and f.name.split("(")[0]==key]
        field = matching[-1] if matching else None
        value = ",".join(values)
        if field and field.name in (key, key+"(1)"):
            left = projected.rfind("\n",0,field.start)+1
            right = projected.find("\n",field.end)
            prefix = projected[left:field.start]
            suffix = projected[field.end:right if right>=0 else None]
            if len(prefix+value+suffix)>80:
                # Keep long station arrays in their existing namelist; repeated
                # mouse edits must not accumulate superseded BODY cards.
                lines=[prefix]
                for i,number in enumerate(values):
                    token=number+("," if i<len(values)-1 else "")
                    reserve=len(suffix) if i==len(values)-1 else 0
                    if len(lines[-1])+len(token)+reserve>80:
                        lines.append(f"  {key}({i+1})=")
                    lines[-1]+=token
                value="\n".join(lines)[len(prefix):]
            if all(len(line)<=80 for line in (prefix+value+suffix).splitlines()):
                edits.append((field.start,field.end,value))
                projected = projected[:field.start]+value+projected[field.end:]
                continue
        pending[group].append((name,values))
    if pending:
        pos = case.insert_at if case else 0
        lines = []
        for group, items in pending.items():
            lines.append(" $"+group)
            for name,vs in items:
                line = "  "+name+"="
                for i,v in enumerate(vs):
                    if len(line)+len(v)+2 > 78:
                        lines.append(line)
                        line = f"  {name.split('(')[0]}({i+1})="
                    line += v+","
                lines.append(line)
            lines[-1] = lines[-1][:-1]+"$"
        if not text.strip():
            lines.append("NEXT CASE")
        prefix = "\n" if pos and text[pos-1]!="\n" else ""
        edits.append((pos,pos,prefix+"\n".join(lines)+"\n"))
    return sorted(edits,reverse=True)
