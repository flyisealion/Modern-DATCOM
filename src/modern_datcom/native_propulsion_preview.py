"""Input geometry for PROPWR and JETPWR, Digital DATCOM Vol. I, Figs. 12–13.

All vertices use the aircraft preview datum in metres (+X aft, +Y right, +Z up).
Two-vertex primitives are dimension guides. No aerodynamic results are inferred.
"""
from .ui_language import tr
from dataclasses import dataclass, replace
from math import cos, isfinite, pi, radians, sin, sqrt, tan

from .native_fields import METRES

GROUPS = ("PROPWR", "JETPWR")
COLORS = {"propeller": "#da9146", "prop_outline": "#a36022",
          "jet": "#79a4ae", "jet_rim": "#355c69", "jet_guide": "#a36849"}
CIRCLE = tuple((cos(2*pi*i/40), sin(2*pi*i/40)) for i in range(40))


@dataclass(frozen=True)
class PropulsionPreview:
    geometry: tuple = ()
    notices: tuple = ()
    # Per primitive: motion of a single engine, or the mirror side of a twin pair.
    lateral_signs: tuple = ()


def powered_case(cases, index):
    """Read-only view of a powered case, including preceding same-unit SAVE data."""
    if not 0 <= index < len(cases):
        return None, None
    current = cases[index]
    start = index
    while start and cases[start].inherited and cases[start-1].unit == current.unit:
        start -= 1
    fields = [f for case in cases[start:index+1] for f in case.fields]
    # Input executive 14649–14657: the last power namelist selects the engine type.
    group = next((f.group for f in reversed(fields) if f.group in GROUPS), None)
    if not group or start == index:
        return current, group
    airfoils = {}
    for case in cases[start:index+1]:
        for surface in {a.value[5].upper() for a in case.airfoils}:
            airfoils[surface] = case.airfoil_cards(surface)
    return replace(current, fields=fields, saved_body=(),
                   airfoils=tuple(a for cards in airfoils.values() for a in cards)), group


def _at(center, axis, y, up, c, s):
    """Local positive axis is thrust (forward); the other axes span the disk."""
    return center[0]-axis*c+up*s, center[1]+y, center[2]+axis*s+up*c


def _rim(geometry, name, ring):
    geometry.extend((name, (a,b)) for a,b in zip(ring, ring[1:]+ring[:1]))


def _propeller(number, metre, centers, angle, notes):
    radius = number("PRPRAD", positive=True) * metre
    widths = [number(key, optional=True, positive=True) for key in ("BWAPR3","BWAPR6","BWAPR9")]
    count = number("NOPBPE", optional=True)
    pitch = number("BAPR75", optional=True)
    measured = [(station, width*metre) for station,width in zip((.3,.6,.9),widths) if width is not None]
    blades = count is not None and count.is_integer() and 1 <= count <= 64
    if not blades:
        notes.append(tr("回転円のみ。羽根を表示するには NOPBPE に1～64の整数を指定（描画上限）。"))
    elif not measured:
        notes.append(tr("ブレード幅未指定。羽根の枚数・半径を線で表示。"))
    else:
        notes.append(tr("羽根輪郭は指定幅を直線補間。根元・先端は模式。")
                     + (tr("75%半径の翼角を代表値として使用。") if pitch is not None else tr("翼角未指定のため回転面に投影。")))
    c, s = cos(angle), sin(angle)
    beta = radians(pitch or 0.)
    x, z = number("PHALOC")*metre, number("PHVLOC")*metre
    geometry = []
    for y in centers:
        hub = (x,y,z)
        ring = [_at(hub,0,radius*u,radius*v,c,s) for u,v in CIRCLE]
        _rim(geometry, "prop_outline", ring)
        if not blades:
            continue
        for i in range(int(count)):
            phase = pi/2 + 2*pi*i/count
            u,v = cos(phase),sin(phase)
            tip = _at(hub,0,radius*u,radius*v,c,s)
            if not measured:
                geometry.append(("prop_outline", (hub, tip)))
                continue
            last = (hub,)
            for station,width in measured:
                pair = tuple(_at(hub, side*sin(beta), radius*station*u-side*cos(beta)*v,
                                 radius*station*v+side*cos(beta)*u,c,s) for side in (-width/2,width/2))
                geometry.append(("propeller", last+pair[::-1]))
                last = pair
            geometry.append(("propeller", last+(tip,)))
    return geometry


def _jet(number, metre, centers, angle, notes):
    c,s = cos(angle),sin(angle)
    xe, ze = number("JEALOC")*metre, number("JEVLOC")*metre
    xi = number("JIALOC", optional=True)
    area = number("JINLTA", optional=True, positive=True)
    radius = number("JERAD", optional=True, positive=True)
    spread = number("JEANGL", optional=True)
    if xi is not None:
        xi *= metre
        if xi >= xe or not -pi/2 < angle < pi/2:
            raise ValueError(tr("吸入口は噴出口より前方、取付角は前向きに設定してください"))
    if area is not None and xi is not None:
        notes.append(tr("吸入口は JINLTA と等面積の円。"))
    if xi is not None and area is not None and radius is not None:
        notes.append(tr("外形は吸入口と噴出口を結ぶ模式形状。"))
    else:
        notes.append(tr("入力済みの断面・軸のみ。外形には JIALOC・JINLTA・JERAD が必要。"))
    if spread is not None and not 0 <= spread < 90:
        notes.append(tr("JEANGL のガイドを省略（0度以上90度未満で表示）。"))
        spread = None
    if spread is not None and radius is not None:
        notes.append(tr("破線は噴流角の方向。線の長さは模式。"))
    geometry = []
    for y in centers:
        exit_center = (xe,y,ze)
        def ring(center, r):
            return [_at(center,0,r*u,r*v,c,s) for u,v in CIRCLE]
        inlet = outlet = None
        if xi is not None:
            inlet_center = (xi,y,ze+(xe-xi)*tan(angle))
            geometry.append(("jet_guide",(inlet_center, exit_center)))
            if area is not None:
                inlet = ring(inlet_center,sqrt(area/pi)*metre)
        if radius is not None:
            r = radius*metre
            outlet = ring(exit_center,r)
            if spread is not None:
                # Vol. I Fig. 13 / JETFP TANJET: radius grows as dx*tan(JEANGL).
                # Only the direction of the guide has a physical input.
                for sign in (-1,1):
                    a = _at(exit_center,0,0,sign*r,c,s)
                    b = _at(exit_center,-r,0,sign*r*(1+tan(radians(spread))),c,s)
                    geometry.append(("jet_guide",(a,b)))
        if inlet and outlet:
            geometry.extend(("jet", (inlet[i-1],inlet[i],outlet[i],outlet[i-1])) for i in range(len(inlet)))
        for section in (inlet,outlet):
            if section:
                _rim(geometry,"jet_rim",section)
    return geometry


def propulsion_preview(case, group):
    if not group:
        return PropulsionPreview()
    prop = group == "PROPWR"
    name = tr("プロペラ") if prop else tr("ジェット")
    fields = {f.name.split("(")[0] for f in case.fields if f.group == group}
    def number(key, *, optional=False, positive=False):
        if key not in fields and optional:
            return None
        value = case.scalar(group,key)
        if value is None or not isfinite(value) or (positive and value <= 0):
            raise ValueError(tr('{0} に{1}数値を指定してください').format(key, tr('正の') if positive else ''))
        return value
    notes = []
    try:
        if case.unit not in ("ft","in","m","cm"):
            raise ValueError(tr("DIM の長さ単位を確認してください"))
        metre = METRES[case.unit]
        count_key, lateral, incidence = (("NENGSP","YP","AIETLP") if prop else ("NENGSJ","JELLOC","AIETLJ"))
        count = number(count_key)
        if count not in (1,2):
            raise ValueError(tr('{0} は1または2を指定してください').format(count_key))
        y = number(lateral,optional=count == 1)
        if y is None:
            notes.append(tr('{0} 未指定：中心線上に仮表示。').format(lateral))
            y = 0.
        if count == 2 and y == 0:
            raise ValueError(tr('双発の左右位置 {0} を指定してください').format(lateral))
        centers = (y*metre,) if count == 1 else (-abs(y)*metre,abs(y)*metre)
        angle = number(incidence, optional=True)
        if angle is None:
            notes.append(tr('{0} 未指定：0°で仮表示。').format(incidence))
        if prop:
            crot = next((f.value.strip().upper() for f in reversed(case.fields)
                         if f.group == group and f.name == "CROT"), "")
            if crot in (".TRUE.", "T"):
                notes.append(tr("反転プロペラ指定あり。回転方向と前後段の間隔は表示対象外。"))
        builder = _propeller if prop else _jet
        geometry, signs = [], []
        for i, center in enumerate(centers):
            instance = builder(number, metre, (center,), radians(angle or 0), notes if i == 0 else [])
            geometry.extend(instance)
            signs.extend([(-1 if count == 2 and i == 0 else 1)] * len(instance))
        if not geometry:
            raise ValueError(tr("描画できる寸法が不足しています"))
        if not all(isfinite(v) for _, primitive in geometry for point in primitive for v in point):
            raise ValueError(tr("形状座標が有限範囲を超えています"))
        return PropulsionPreview(tuple(geometry), (tr('{0} {1}基').format(name, int(count)), *notes), tuple(signs))
    except ValueError as error:
        return PropulsionPreview(notices=(tr('{0}未描画：{1}').format(name, error),))
