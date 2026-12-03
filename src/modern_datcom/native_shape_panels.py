"""Display-only panel frames in metres, +X aft and +Z up."""
from dataclasses import dataclass
from math import isfinite, radians, tan

from .native_fields import METRES


@dataclass(frozen=True)
class ShapePanel:
    part: str
    points: tuple
    twist: float = 0.
    vertical_direction: int = 0
    y_origin: float = 0.
    z_origin: float = 0.

    def world(self, point):
        if not self.vertical_direction:
            return point
        x, span, ordinate = point
        return (x, self.y_origin - self.vertical_direction * ordinate,
                self.z_origin + self.vertical_direction * span)


def _vertical_panel(case, part):
    ventral = part == "ventral"
    group = "VFPLNF" if ventral else "VTPLNF"
    entries = {(f.group, f.name.split("(")[0]): f.value for f in case.fields}

    def number(card, key, default=None):
        if (card, key) not in entries:
            if default is not None:
                return default
            raise ValueError(f"{key} が未入力")
        v = case.scalar(card,key)
        if v is None or not isfinite(v):
            raise ValueError(f"{key} の値を確認してください")
        return v

    scale = METRES.get(case.unit)
    if scale is None:
        raise ValueError("長さ単位を確認してください")
    phi = "PHIF" if ventral else "PHIV"
    if ("SYNTHS",phi) in entries or any(f.group == "TVTPAN" for f in case.fields):
        raise ValueError("双垂直翼・傾斜配置は表示対象外")
    # ex3 has TYPE=0 and no outer panel (WTGEOM LOGSWT). Its outline is straight.
    if number(group,"TYPE",1) not in (0,1) or any(number(group,k,0) != 0 for k in
            ("SSPNOP","SSPNDD","DHDADI","DHDADO")):
        raise ValueError("単一の直線テーパー垂直翼のみ表示可能")
    vertup = entries.get(("SYNTHS","VERTUP"),".TRUE.").upper().strip(".")
    if vertup not in ("TRUE","FALSE","T","F"):
        raise ValueError("VERTUP の真偽値を確認してください")
    direction = 1 if vertup in ("TRUE","T") else -1
    if ventral:
        direction = -direction  # M56O70 calls VTAREA with FINUP = .NOT. VERTUP.
    x = number("SYNTHS","XVF" if ventral else "XV") * scale
    y = number("SYNTHS","YF" if ventral else "YV",0) * scale
    z = number("SYNTHS","ZVF" if ventral else "ZV",0) * scale
    cr, ct, span, exposed = (number(group,k)*scale for k in ("CHRDR","CHRDTP","SSPN","SSPNE"))
    sweep, station = number(group,"SAVSI"), number(group,"CHSTAT")
    if not (cr > 0 and ct >= 0 and 0 < exposed <= span and abs(sweep)<90 and 0 <= station <= 1):
        raise ValueError("翼弦長・翼幅・後退角の寸法を確認してください")
    gap = span - exposed
    slope = tan(radians(sweep)) + station*(cr-ct)/span
    xr, xt = x+gap*slope, x+span*slope
    root_chord = cr+(ct-cr)*gap/span
    points = ((xr,gap,0.),(xt,span,0.),(xt+ct,span,0.),(xr+root_chord,gap,0.))
    if not all(isfinite(v) for point in points for v in point):
        raise ValueError("描画寸法が有限範囲を超えています")
    return ShapePanel(part, points, number(group,"TWISTA",0), direction, y, z)


def display_panels(case, model):
    panels, notices = [], []
    if model is None:
        return panels, notices
    for path in model.paths:
        if path.role == "exposed_panel":
            group = "WGPLNF" if path.component == "wing" else "HTPLNF"
            panels.append(ShapePanel(path.component, path.points, case.scalar(group,"TWISTA") or 0.))
    for part, group, label in (("vertical","VTPLNF","垂直尾翼"),("ventral","VFPLNF","腹びれ")):
        if any(f.group == group for f in case.fields):
            try:
                panels.append(_vertical_panel(case, part))
            except ValueError as exc:
                notices.append(f"{label}未描画（{exc}）")
    return panels, notices
