"""Field-level edits for the native deck geometry browser (editor offsets are Unicode)."""
from collections import defaultdict
from math import isfinite
import re
from .native_fields import METRES
from .native_numeric import decimal_literal, real_literal

PARTS = {"body":"胴体", "wing":"主翼", "tail":"水平尾翼", "vertical":"垂直尾翼", "ventral":"腹びれ",
         "propeller":"プロペラ", "jet":"ジェットエンジン"}
GROUPS = {"body":"BODY","wing":"WGPLNF","tail":"HTPLNF","vertical":"VTPLNF","ventral":"VFPLNF",
          "propeller":"PROPWR","jet":"JETPWR"}
ENGINE_FIELDS = {
    "propeller": ("PHALOC", "YP", "PHVLOC", "AIETLP", "PRPRAD", "NENGSP", "NOPBPE",
                  "BWAPR3", "BWAPR6", "BWAPR9", "BAPR75"),
    "jet": ("JIALOC", "JEALOC", "JELLOC", "JEVLOC", "AIETLJ", "JINLTA", "JERAD", "NENGSJ", "JEANGL"),
}
LOCATIONS = {"wing":("XW","ZW","ALIW"), "tail":("XH","ZH","ALIH"),
             "vertical":("XV","ZV"), "ventral":("XVF","ZVF")}
STATIONS = ("X","R","S","P","ZU","ZL")


def surface_fields(part):
    plan = ["CHRDR","CHRDTP","SSPN","SSPNE","SAVSI","CHSTAT","TWISTA"]
    if part in ("wing","tail"):
        plan.append("DHDADI")
    return [(GROUPS[part],key) for key in plan] + [("SYNTHS",key) for key in LOCATIONS[part]]


def validate_engine_geometry(part, values, *, adding=False):
    """Validate specified geometry for the renderer; performance inputs are independent."""
    group = GROUPS[part]
    def fail(key, reason):
        raise ValueError(f"{group}.{key}：{reason}")
    count, lateral = ("NENGSP", "YP") if part == "propeller" else ("NENGSJ", "JELLOC")
    if adding:
        required = (count, "PRPRAD", "PHALOC", "PHVLOC") if part == "propeller" else (count, "JEALOC", "JEVLOC")
        for key in required:
            if values.get(key) is None:
                fail(key, "位置・寸法を表示するために入力してください。")
        if part == "jet" and values.get("JIALOC") is None and values.get("JERAD") is None:
            fail("JERAD", "噴出口半径または吸入口位置 JIALOC を入力してください。")
    for key, value in values.items():
        if value is not None and not isfinite(value):
            fail(key, "有限の数値を指定してください。")
    n = values.get(count)
    if n is not None and n not in (1, 2):
        fail(count, "形状表示は単発（1）または双発（2）です。")
    if n == 2 and not values.get(lateral):
        fail(lateral, "双発の中心線からの距離を指定してください。")
    for key in ("PRPRAD", "BWAPR3", "BWAPR6", "BWAPR9", "JINLTA", "JERAD"):
        if values.get(key) is not None and values[key] <= 0:
            fail(key, "正の値を入力してください。")
    blades = values.get("NOPBPE")
    if blades is not None and (int(blades) != blades or not 1 <= blades <= 64):
        fail("NOPBPE", "羽根の描画には1～64の整数を指定してください。")
    if values.get("JIALOC") is not None and values.get("JEALOC") is not None:
        if values["JIALOC"] >= values["JEALOC"]:
            fail("JIALOC", "吸入口は噴出口より前方に置いてください。")
        if values.get("AIETLJ") is not None and not -90 < values["AIETLJ"] < 90:
            fail("AIETLJ", "吸入口を結ぶには前向きの取付角を指定してください。")
    if values.get("JEANGL") is not None and not 0 <= values["JEANGL"] < 90:
        fail("JEANGL", "噴流の方向表示には0度以上90度未満を指定してください。")


def literal(value):
    value = value.strip().upper()
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[DE][+-]?[0-9]+)?",value):
        raise ValueError("半角の数値を入力してください。")
    if not isfinite(float(value.replace("D","E"))) or len(value)>40:
        raise ValueError("有限の数値を40文字以内で入力してください。")
    return decimal_literal(value)


def translation_edits(case, part, dx_m, dz_m, dy_m=0.):
    """Translate the drawn part in the common datum. The viewport uses metres."""
    if not case or (case.inherited and part not in ENGINE_FIELDS) or case.unit not in METRES:
        raise ValueError("明示入力されたケースと長さ単位を確認してください。")
    if part not in GROUPS or not any(f.group == GROUPS[part] for f in case.fields):
        raise ValueError("このケースに部品の明示入力がありません。")
    dx, dz = dx_m / METRES[case.unit], dz_m / METRES[case.unit]
    dy = dy_m / METRES[case.unit]
    if not all(map(isfinite, (dx, dz, dy))):
        raise ValueError("移動量が有限の範囲を超えています。")
    if part in ENGINE_FIELDS:
        # The caller supplies the effective, common-datum case for reading only.
        group = GROUPS[part]
        axes = (("PHALOC",dx), ("PHVLOC",dz)) if part == "propeller" else (
            ("JIALOC",dx), ("JEALOC",dx), ("JEVLOC",dz))
        changes = {}
        if dy:
            count, lateral = ("NENGSP","YP") if part == "propeller" else ("NENGSJ","JELLOC")
            current = case.scalar(group,lateral)
            if case.scalar(group,count) == 2:
                if not current or abs(current)+dy <= 0:
                    raise ValueError("双発の左右位置は中心線を越えて移動できません。")
                value = (abs(current)+dy) * (1 if current > 0 else -1)
            else:
                value = (current or 0.)+dy
            changes[group,lateral] = [drag_literal(value)]
        for key, delta in axes:
            value = case.scalar(group,key)
            if delta and value is not None:
                changes[group,key] = [drag_literal(value + delta)]
        return changes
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
        if group in ("PROPWR","JETPWR"):
            values = [real_literal(v.replace("D","E")) for v in values]
        name = key+"(1)" if key in STATIONS and group=="BODY" else key
        matching = [f for f in fields if f.group==group and f.name.split("(")[0]==key]
        field = matching[-1] if matching else None
        value = ",".join(values)
        if field and field.name in (key, key+"(1)"):
            left = projected.rfind("\n",0,field.start)+1
            right = projected.find("\n",field.end)
            prefix = projected[left:field.start]
            suffix = projected[field.end:right if right>=0 else None]
            if len(prefix+value+suffix)>80 and group in ("PROPWR", "JETPWR"):
                pending[group].append((name, values))
                continue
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
