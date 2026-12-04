"""Edits of explicit BODY station arrays in the deck's native units."""
from dataclasses import dataclass
from math import isfinite, pi, sqrt

from .native_fields import METRES
from .native_geometry_edit import STATIONS, drag_literal
from .native_cards import namelist_card
from .native_preview import GROUP, FIELD
from .body_profiles import active_profiles, measures, ellipse, sample, DIMENSIONS


def station_patches(text, case, changes):
    """Replace edited station columns within this case using native REAL cards."""
    if not changes:
        return []
    values = {key: ",".join(numbers) for (group,key),numbers in changes.items() if group=="BODY"}
    if len(values)!=len(changes):
        raise ValueError("胴体断面の入力を確認してください。")
    card = namelist_card("BODY",values).rstrip()
    offsets = {f.start for f in case.fields if f.group=="BODY"} if case else set()
    groups = [g for g in GROUP.finditer(text) if g[1].upper()=="BODY"
              and any(g.start(2)<=pos<g.end(2) for pos in offsets)]
    if not groups:
        pos = case.insert_at if case else 0
        lead = "\n" if pos and text[pos-1]!="\n" else ""
        return [(pos,pos,lead+card+"\n"+("NEXT CASE\n" if not text.strip() else ""))]
    patches = []
    for group in groups:
        body = group[2]
        assignments = list(FIELD.finditer(body))
        kept = []
        for i,field in enumerate(assignments):
            if field[1].upper().split("(")[0] not in values:
                end = assignments[i+1].start() if i+1<len(assignments) else len(body)
                kept.append(" "+body[field.start():end].strip().rstrip(",").rstrip())
        if group is groups[-1]:
            # Merge into the existing BODY card. Repeated drags cannot accumulate overrides.
            kept.extend(line.rstrip(",$") for line in card.splitlines()[1:])
        elif len(kept)==len(assignments):
            continue
        replacement = " $BODY\n"+",\n".join(kept)+"$" if kept else ""
        patches.append((group.start(),group.end(),replacement))
    return list(reversed(patches))


@dataclass
class BodyStationData:
    columns: dict
    rings: tuple
    metre: float

    @classmethod
    def from_model(cls, case, model):
        if not case or not model or case.inherited or case.unit not in METRES:
            return None
        rings = tuple(path.points for path in model.paths if path.role == "station_ring")
        if len(rings) < 2 or len(rings) != case.scalar("BODY", "NX"):
            return None
        assigned = {field.name.split("(")[0] for field in case.fields if field.group == "BODY"}
        columns = {key: case.vector("BODY", key)[:len(rings)] for key in STATIONS if key in assigned}
        return cls(columns, rings, METRES[case.unit])

    def values(self, key):
        if key in self.columns:
            return self.columns[key]
        reducer = {"ZU": max, "ZL": min}[key]
        return [reducer(p[2] for p in ring) / self.metre for ring in self.rings]

    def edit(self, row, key, value):
        """Only introduce explicit Z arrays when a displayed envelope is changed."""
        if not isfinite(value):
            raise ValueError("有限の数値を入力してください。")
        current = self.values(key)
        if value == current[row]:
            return {}
        number = drag_literal(value)
        value = float(number)
        if key == "X" and ((row and value <= current[row-1]) or
                            (row+1 < len(current) and value >= current[row+1])):
            raise ValueError("前後位置 X は隣の断面との順序を保ってください。")
        if key in ("R", "S", "P") and value < 0:
            raise ValueError("半幅・面積・周長には0以上を入力してください。")
        changes = {}
        if key in ("ZU", "ZL"):
            other = "ZL" if key == "ZU" else "ZU"
            opposite = self.values(other)
            height = value-opposite[row] if key == "ZU" else opposite[row]-value
            if height < 0:
                raise ValueError("上面 ZU は下面 ZL 以上にしてください。")
            if height == 0 and "R" not in self.columns and self.columns["S"][row] > 0:
                raise ValueError("面積が正の断面には高さが必要です。")
            if other not in self.columns:
                changes["BODY", other] = [drag_literal(x) for x in opposite]
        if (key == "S" and value > 0 and "R" not in self.columns and
                "ZU" in self.columns and self.columns["ZU"][row] == self.columns["ZL"][row]):
            raise ValueError("面積が正の断面には高さが必要です。")
        values = [drag_literal(x) for x in current]
        values[row] = number
        changes["BODY", key] = values
        return changes

    def insert(self, x):
        xs = self.columns["X"]
        if len(xs) >= 20:
            raise ValueError("断面数の上限は20です。")
        x = float(drag_literal(x))
        right = next((i for i in range(1,len(xs)) if xs[i-1] < x < xs[i]), None)
        if right is None:
            raise ValueError("隣り合う2つの断面の間に位置を指定してください。")
        fraction = (x-xs[right-1])/(xs[right]-xs[right-1])
        changes = {("BODY","NX"): [str(len(xs)+1)]}
        for key, values in self.columns.items():
            between = x if key == "X" else (1-fraction)*values[right-1] + fraction*values[right]
            changes["BODY",key] = [drag_literal(v) for v in (*values[:right],between,*values[right:])]
        return right, changes

    def remove(self, row):
        if len(self.rings) <= 2:
            raise ValueError("胴体には少なくとも2断面が必要です。")
        changes = {("BODY","NX"): [str(len(self.rings)-1)]}
        for key, values in self.columns.items():
            changes["BODY",key] = [drag_literal(v) for i,v in enumerate(values) if i != row]
        return changes

    def half_section(self,row):
        ring=self.rings[row]
        return ellipse(max(p[1] for p in ring)/self.metre, self.values("ZU")[row], self.values("ZL")[row])

    def with_profiles(self,case,changes,authored=None):
        """Keep point geometry and its six native arrays in the same undo transaction."""
        old_profiles=active_profiles(case)
        if not old_profiles and not authored:
            return changes,{}
        changes=dict(changes)
        old_x=self.columns["X"]
        ratio=case.scalar("BODY","ELLIP") or 1.
        n=int(float(changes.get(("BODY","NX"),[len(old_x)])[0]))
        def column(key,default):
            return [float(str(v).replace("D","E")) for v in changes.get(("BODY",key),default)][:n]
        xs=column("X",old_x)
        # For existing R-only or S-only neighbours preserve INPUTB's native area/perimeter
        # defaults (datcom.f 14770-14780) when expanding to explicit R/S/P.
        widths=[max(p[1] for p in ring)/self.metre for ring in self.rings]
        areas=self.columns.get("S",[pi*w*w*ratio for w in widths])
        p_default=[2*sqrt(pi*a*(ratio**2+1)/(2*ratio)) for a in areas]
        defaults=dict(R=widths,S=areas,P=self.columns.get("P",p_default),
                      ZU=self.values("ZU"),ZL=self.values("ZL"))
        values={k:column(k,self.columns.get(k,v)) for k,v in defaults.items()}
        result={}
        for j,x in enumerate(xs):
            old=j if len(xs)==len(old_x) else (old_x.index(x) if x in old_x else None)
            points=(authored or {}).get(j)
            if points is None and old is not None and old_x[old] in old_profiles:
                orig=old_profiles[old_x[old]]
                m=measures(orig)
                w,hi,lo=(values[k][j] for k in ("R","ZU","ZL"))
                if (w,hi,lo)==tuple(self.columns[k][old] for k in ("R","ZU","ZL")):
                    points=orig
                else:
                    if w<=0 or hi<=lo:
                        raise ValueError("輪郭点を持つ断面は正の半幅と高さが必要です。")
                    points=[(y*w/m["R"],lo+(z-m["ZL"])*(hi-lo)/(m["ZU"]-m["ZL"])) for y,z in orig]
                if any(("BODY",k) in changes and values[k][j]!=self.columns[k][old] for k in ("S","P")):
                    raise ValueError("輪郭点のある断面の面積・周長は「輪郭点を編集」で変更してください。")
            if points is None and old is None and len(xs)>len(old_x):
                right=next((i for i in range(1,len(old_x)) if old_x[i-1]<x<old_x[i]),None)
                if right and any(old_x[i] in old_profiles for i in (right-1,right)):
                    a,b=[old_profiles.get(old_x[i]) or self.half_section(i) for i in (right-1,right)]
                    t=(x-old_x[right-1])/(old_x[right]-old_x[right-1])
                    knots=sorted({i/(len(s)-1) for s in (a,b) for i in range(len(s))})
                    if len(knots)>64:
                        knots=[i/63 for i in range(64)]
                    points=[tuple((1-t)*u+t*v for u,v in zip(sample(a,k),sample(b,k))) for k in knots]
            if points is not None:
                metrics=measures(points)
                result[x]=points
                for key,v in metrics.items():
                    values[key][j]=v
        if result:
            for key,col in values.items():
                changes["BODY",key]=[drag_literal(v) for v in col]
        return changes,result
