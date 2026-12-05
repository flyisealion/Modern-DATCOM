"""Geometry and native case editing for plain trailing-edge control surfaces."""
from dataclasses import dataclass
from ctypes import c_float
from math import isfinite
import re

from .native_cards import namelist_card
from .native_fields import METRES
from .native_preview import CASE_END, FIELD, GROUP, read_cases

NAMES = {"flap": "フラップ", "aileron": "エルロン（補助翼）", "elevator": "エレベーター（昇降舵）"}
COLORS = {"flap": "#ef9b23", "aileron": "#a455ce", "elevator": "#de6254"}
GROUPS = ("SYMFLP", "ASYFLP")


def host(kind):
    return "tail" if kind == "elevator" else "wing"


class ControlPairError(ValueError):
    """The requested pair is incompatible with this mechanical linkage."""


def validate_pairs(kind, angles):
    for index, (left, right) in enumerate(angles, 1):
        if kind == "aileron":
            if not (left == right == 0 or left < 0 < right or right < 0 < left):
                raise ControlPairError(f"補助翼の条件 {index}：左右を逆方向にするか、両方を0°にしてください。")
        elif left != right:
            raise ControlPairError(f"対称舵面の条件 {index}：左右同じ舵角を指定してください。")


def linked_angles(kind, left_angles, right_magnitudes=None):
    if kind != "aileron":
        return tuple((left, left) for left in left_angles)
    magnitudes = tuple(abs(left) for left in left_angles) if right_magnitudes is None else right_magnitudes
    if len(magnitudes) != len(left_angles):
        raise ValueError("左右の舵角の条件数をそろえてください。")
    if any(not isfinite(value) or value < 0 for value in magnitudes):
        raise ValueError("右の舵角の大きさは0以上の数値で入力してください。")
    pairs = tuple((left, -value if left > 0 and value else value)
                  for left, value in zip(left_angles, magnitudes))
    validate_pairs(kind, pairs)
    return pairs


def planform(case, kind):
    group = "HTPLNF" if kind == "elevator" else "WGPLNF"
    values = [case.scalar(group, k) for k in ("SSPN", "SSPNE", "CHRDR", "CHRDTP")]
    if (case.scalar(group, "TYPE") != 1 or any(v is None or not isfinite(v) or v <= 0 for v in values)
            or values[1] > values[0] or case.unit not in METRES
            or any(case.scalar(group,k) not in (None,0.) for k in ("SSPNDD","DHDADO"))):
        raise ValueError("対象翼の単一テーパー平面形・長さ単位・露出半幅を確認してください。")
    return values


@dataclass(frozen=True)
class ControlSurface:
    kind: str
    inner: float
    outer: float
    chord_in: float
    chord_out: float
    angles: tuple  # ordered (port, starboard) pairs in degrees, down positive

    def validate(self, case, *, for_edit=False):
        span, exposed, root, tip = planform(case, self.kind)
        # Decimal card lengths and native REAL can differ at a shared boundary.
        if (not all(isfinite(v) for v in (self.inner,self.outer,self.chord_in,self.chord_out))
                or self.inner < 0 or self.inner < span-exposed-1e-7*span
                or not self.inner < self.outer <= span*(1+1e-7)):
            raise ValueError(f"内端・外端を露出翼の範囲 {span-exposed:g}～{span:g} {case.unit} に順番に指定してください。")
        for y, chord in ((self.inner,self.chord_in),(self.outer,self.chord_out)):
            if not 0 < chord < root+(tip-root)*y/span:
                raise ValueError("舵面弦長は正で、その位置の翼弦長より小さい値にしてください。")
        if not 1 <= len(self.angles) <= 9 or not all(isfinite(a) and abs(a)<90 for pair in self.angles for a in pair):
            raise ValueError("舵角は−90°と90°の間で、1～9条件を入力してください。")
        if not for_edit:
            validate_pairs(self.kind, self.angles)

    def angle_label(self, index):
        l, r = self.angles[index]
        return f"左 {l:+g}°　右 {r:+g}°" if self.kind=="aileron" else f"左右 {l:+g}°"


def read_surface(case, *, for_edit=False):
    if not case:
        return None
    groups = {f.group for f in case.fields} & set(GROUPS)
    if not groups:
        return None
    if case.inherited or len(groups)!=1:
        raise ValueError("SAVE継承または複数の操舵カードがあります。原文入力を確認してください。")
    group = groups.pop()
    asym = group=="ASYFLP"
    if case.scalar(group,"STYPE" if asym else "FTYPE") != (4 if asym else 1):
        raise ValueError("この操舵形式は形状表示の対象外です。原文入力で確認できます。")
    kind = "aileron" if asym else ("elevator" if any(f.group=="HTPLNF" for f in case.fields) else "flap")
    dims = [case.scalar(group,k) for k in ("SPANFI","SPANFO","CHRDFI","CHRDFO")]
    n = case.scalar(group,"NDELTA")
    if None in dims or n not in range(1,10):
        raise ValueError("操舵カードの寸法・条件数が未入力です。")
    left = case.vector(group,"DELTAL" if asym else "DELTA")[:int(n)]
    right = case.vector(group,"DELTAR")[:int(n)] if asym else left
    if any(len(a)!=n or None in a for a in (left,right)):
        raise ValueError("条件数に対応する舵角がすべて必要です。")
    device = ControlSurface(kind,*dims,tuple(zip(left,right)))
    device.validate(case, for_edit=for_edit)
    return device


def suggested_surface(case, kind):
    span, exposed, root, tip = planform(case,kind)
    a,b = {"flap":(0.,.55),"aileron":(.55,1.),"elevator":(0.,1.)}[kind]
    yi,yo = (span-exposed+t*exposed for t in (a,b))
    c = .25 if kind=="elevator" else .20
    angles = linked_angles(kind, (0., 10.))
    return ControlSurface(kind,yi,yo,c*(root+(tip-root)*yi/span),c*(root+(tip-root)*yo/span),angles)


def trailing_tangents(coords):
    """Vol I Fig 17: half-thickness change at 90/99 and 95/99 percent chord."""
    def ordinate(x, ix, iz):
        points = sorted((r[ix],r[iz]) for r in coords if r[ix]>.70)
        for (xa,za),(xb,zb) in zip(points,points[1:]):
            if xa<=x<=xb and xb>xa:
                return za+(zb-za)*(x-xa)/(xb-xa)
        raise ValueError("翼型座標が翼弦99%位置をカバーしていません。")
    def thickness(x):
        return ordinate(x,0,1)-ordinate(x,2,3)
    return {key:(thickness(x)-thickness(.99))/(2*(.99-x))
            for key,x in (("PHETE",.90),("PHETEP",.95))}


def write_surface(text, index, device, section):
    cases = read_cases(text)
    case = cases[index]
    if case.inherited:
        raise ValueError("独立した形状入力を持つケースを選んでください（SAVE継承中）。")
    device.validate(case)
    ends=list(CASE_END.finditer(text))
    start = cases[index-1].insert_at if index else 0
    if index:
        start=next(m.end() for m in ends if m.start()==start)
    block=text[start:case.insert_at]
    cards=[m for m in GROUP.finditer(block) if m[1].upper() in GROUPS]
    if len(cards)>1:
        raise ValueError("複数の操舵カードがあります。詳細入力で対象ケースを整理してください。")
    old = read_surface(case, for_edit=True) if cards else None
    editing = bool(old and old.kind==device.kind)
    last_start=0 if len(cases)==1 else next(m.end() for m in ends if m.start()==cases[-2].insert_at)
    if not editing and (re.search(r"(?im)^ *SAVE\b",text[last_start:])
            or re.search(r"(?im)^ *(?:TRIM|SAVE)\b|^ *\$(?:CONTAB|EXPR|HYPEFF)\b",block)):
        raise ValueError("SAVE・TRIM・タブ・実験値などを含まない独立ケースから追加してください。")
    g = "ASYFLP" if device.kind=="aileron" else "SYMFLP"
    values = dict(SPANFI=str(device.inner),SPANFO=str(device.outer),
                  CHRDFI=str(device.chord_in),CHRDFO=str(device.chord_out),NDELTA=str(len(device.angles)))
    span,exposed,_,_=planform(case,device.kind)
    native_edge=c_float(c_float(span).value-c_float(exposed).value).value
    if device.inner < native_edge:
        values["SPANFI"]=str(native_edge)
    for k in (("PHETE",) if g=="ASYFLP" else ("PHETE","PHETEP")):
        if k in section:
            if not isfinite(section[k]) or section[k]<0:
                raise ValueError(f"{k} の値を確認してください。")
            values[k]=str(section[k])
        elif not editing or case.scalar(g,k) is None:
            raise ValueError(f"翼型座標から取得できないため {k} を入力してください。")
    def schedule(i):
        return ",".join(str(pair[i]) for pair in device.angles)
    if g=="ASYFLP":
        values.update(STYPE="4",DELTAL=schedule(0),DELTAR=schedule(1))
    else:
        values.update(FTYPE="1",DELTA=schedule(0))
        if not editing:
            values["CB"]="0"
    card=namelist_card(g,values).rstrip("\n")
    if editing:
        match=cards[0]
        fields=list(FIELD.finditer(match[2]))
        retained=[]
        for i,f in enumerate(fields):
            if f[1].split("(")[0].upper() not in values:
                end=fields[i+1].start() if i+1<len(fields) else len(match[2])
                retained.append(match[2][f.start():end].strip().rstrip(","))
        if retained:
            card=card[:-1]+",\n  "+",\n  ".join(retained)+"$"
        return text[:start+match.start()]+card+text[start+match.end():],index
    if cards:
        match=cards[0]
        block=block[:match.start()]+block[match.end():]
    if device.kind=="flap":
        block=GROUP.sub(lambda m:"" if m[1].upper() in ("HTPLNF","HTSCHR") else m[0],block)
        block=re.sub(r"(?im)^NACA.H[^\r\n]*(?:\r?\n|$)","",block)
    block=re.sub(r"(?im)^ *CASEID[^\r\n]*(?:\r?\n|$)","",block).strip("\r\n")
    title=(case.title.encode("ascii","replace").decode()[:48]+" / "+
           ("WING FLAP - NO HT" if device.kind=="flap" else device.kind.upper()))
    if not re.search(r"(?im)^ *DIM[ \t]",block):
        block="DIM "+case.unit.upper()+"\n"+block
    block="CASEID "+title+"\n"+block+"\n"+card+"\nNEXT CASE\n"
    prefix=text.rstrip("\r\n")+"\n"
    if len(ends)<len(cases):
        prefix+="NEXT CASE\n"
    return prefix+block,len(cases)
