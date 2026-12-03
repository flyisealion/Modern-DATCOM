"""Standard-atmosphere input assistance for the Original DATCOM workbench.

Reuse audited ATMOS/main-flight arithmetic; never derive RNNUB from a chord.
CONV uses 1/m for DIM M/CM and 1/ft for DIM FT/IN (XR, datcom.f:5641-5672).
"""
from dataclasses import dataclass
import math
from .atmosphere import resolve_flight_condition, FT, LBF
from .native_fields import METRES
from .native_preview import read_cases


@dataclass(frozen=True)
class NativeFlightPlan:
    original: str
    case_index: int
    insertion: str
    position: int
    conditions: tuple
    lengths: tuple
    reynolds_unit: str

    def applied_text(self, current):
        if current != self.original:
            raise ValueError('入力が変更されました。再度プレビューしてください。')
        return current[:self.position] + self.insertion + current[self.position:]

    def display_rows(self):
        rows = []
        for c in self.conditions:
            unit_re = c.unit_reynolds_per_m if self.reynolds_unit=='1/m' else c.unit_reynolds_per_ft
            for label,length,source in self.lengths or (('寸法未入力',None,''),):
                rows.append((c.true_airspeed_kmh,c.mach,unit_re,label,length,
                             c.unit_reynolds_per_m*length if length is not None else None))
        return rows


def geometry_lengths(case):
    """Explicit chord/body lengths only; no inferred MAC or missing geometry."""
    scale = case.scalar('SYNTHS', 'SCALE')
    if scale is None and any(f.group=='SYNTHS' and f.name=='SCALE' for f in case.fields):
        raise ValueError('SCALE の数値を確認してください。')
    scale = 1. if scale is None else scale
    if not math.isfinite(scale) or scale <= 0:
        raise ValueError('SCALE は正の有限値が必要です。')
    rows = []
    def add(label, value, source):
        if value is not None and math.isfinite(value) and value > 0:
            rows.append((label, value * METRES[case.unit] * scale, source))
    add('基準翼弦長 CBARR', case.scalar('OPTINS','CBARR'), 'OPTINS.CBARR')
    for group, label in [('WGPLNF','主翼'),('HTPLNF','水平尾翼'),('VTPLNF','垂直尾翼'),('VFPLNF','腹びれ')]:
        for key, name in [('CHRDR','翼根弦長'),('CHRDTP','翼端弦長')]:
            add(label+name, case.scalar(group,key), group+'.'+key)
    x = case.vector('BODY','X'); nx = case.scalar('BODY','NX')
    if nx in range(2,21) and len(x) >= nx:
        x = x[:int(nx)]
        if all(v is not None and math.isfinite(v) for v in x) and all(b>a for a,b in zip(x,x[1:])):
            add('胴体長', x[-1]-x[0], 'BODY.X(NX)-BODY.X(1)')
    return tuple(rows)


def plan_flight_input(text, case_index, altitude_m, speeds, mode='tas', *, angles=None):
    cases = read_cases(text)
    if not 0 <= case_index < len(cases):
        raise ValueError('反映先のケースを選択してください。')
    case = cases[case_index]
    if case.inherited or case.unit not in METRES:
        raise ValueError('SAVE継承ケースではなく、形状・単位を明示したケースを選択してください。')
    if mode not in ('tas','mach') or not 1 <= len(speeds) <= 20:
        raise ValueError('速度の方式と1〜20個の値を指定してください。')
    conditions = tuple(resolve_flight_condition(altitude_m, **{
        'true_airspeed_kmh' if mode=='tas' else 'mach': v}) for v in speeds)
    if any(c.unit_reynolds_per_m <= 0 for c in conditions):
        raise ValueError('入力への反映には正の速度が必要です。')
    metric = case.unit in ('m','cm')
    a = conditions[0].atmosphere
    fields = [('NMACH',len(conditions)),('NALT',1),('LOOP',2),
              ('ALT(1)',altitude_m/METRES[case.unit]),
              ('TINF(1)',a.temperature_k if metric else a.temperature_k*1.8),
              ('PINF(1)',a.pressure_pa/(10000 if case.unit=='cm' else 1) if metric else a.pressure_pa*FT**2/LBF)]
    for i,c in enumerate(conditions,1):
        fields.extend([(f'MACH({i})',c.mach),
                       (f'RNNUB({i})',c.unit_reynolds_per_m if metric else c.unit_reynolds_per_ft),
                       (f'VINF({i})',c.true_airspeed_m_s if metric else c.true_airspeed_m_s/FT)])
    if angles is not None:
        if not 1<=len(angles)<=20 or not all(math.isfinite(a) for a in angles):
            raise ValueError("迎角は1〜20個の有限の度数で指定してください。")
        fields.append(("NALPHA",len(angles)))
        fields.extend((f"ALSCHD({i})",a) for i,a in enumerate(angles,1))
    # Explicit indexed overrides avoid array-continuation ambiguity. Original
    # namelists remain reviewable; NMACH/NALT bound any retained trailing values.
    def real_literal(value):
        if not math.isfinite(value) or abs(value)>float.fromhex('0x1.fffffep+127') or (value and abs(value)<float.fromhex('0x1p-149')):
            raise ValueError('Original DATCOMのREAL入力で表現できる範囲を超えています。')
        # TOREAL (datcom.f:41322-41498) accumulates decimal digits in INTEGER
        # LVALUE/RVALUE. Long decimal strings overflow silently. Eight significant
        # digits in scientific notation fit the TOREAL accumulators. RVALUE
        # (25615-25701) also rejects E+00 and accumulates exponent digits in MULT;
        # omit exponent leading zeroes to keep this integer bounded as well.
        mantissa, exponent = format(value,'.7E').split('E')
        exponent = int(exponent)
        if abs(exponent)>9:
            mantissa = format(value,'.6E').split('E')[0]
        return mantissa if exponent==0 else f'{mantissa}E{exponent:+d}'
    lines = [' $FLTCON'] + [f'  {key}={real_literal(value)},' for key,value in fields]
    lines[-1] = lines[-1][:-1]+'$'
    insertion = ('\n' if case.insert_at and text[case.insert_at-1]!='\n' else '')+'\n'.join(lines)+'\n'
    return NativeFlightPlan(text,case_index,insertion,case.insert_at,conditions,
                            geometry_lengths(case),'1/m' if metric else '1/ft')
