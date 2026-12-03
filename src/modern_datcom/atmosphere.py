"""Original ATMOS low-atmosphere branch and Datcom flight-loop resolution.

Source arithmetic is FPS/Rankine in binary64; SI is a boundary conversion only.
The existing measured-temperature speed_input converter is deliberately separate.
"""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import sys

from .models import (Applicability, CalculationMode, CalculationTrace,
                     IntermediateValue, VerificationStatus, Warning)
from .provenance import load_method_definition

ROOT = Path(sys._MEIPASS) if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[2]
DATA = json.loads((ROOT/'data/datcom_tables/atmosphere-1962.json').read_text(encoding='utf8'))
DEFINITION = load_method_definition('atmosphere.json')
FT = .3048
LBF = 4.4482216152605


class AtmosphereUnavailable(ValueError):
    """Unsupported/invalid environment; never a default atmosphere fallback."""


def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise AtmosphereUnavailable(f'{name}: finite numeric value required')
    return float(value)


@dataclass(frozen=True)
class AtmosphereResult:
    altitude_m: float
    geopotential_m: float
    temperature_k: float
    pressure_pa: float
    density_kg_m3: float
    local_sound_speed_m_s: float
    flight_sound_speed_m_s: float
    trace: CalculationTrace

    def to_dict(self):
        return json.loads(json.dumps(asdict(self), allow_nan=False))


@dataclass(frozen=True)
class ResolvedFlightCondition:
    atmosphere: AtmosphereResult
    input_mode: str
    mach: float
    true_airspeed_m_s: float
    true_airspeed_kmh: float
    unit_reynolds_per_m: float
    unit_reynolds_per_ft: float
    trace: CalculationTrace

    def to_dict(self):
        return json.loads(json.dumps(asdict(self), allow_nan=False))


def calculate_atmosphere(altitude_m: float) -> AtmosphereResult:
    """Geometric altitude [m], standard 1962 atmosphere, reviewed 0..30 km."""
    altitude_m = _finite('geometric altitude [m]', altitude_m)
    if not 0 <= altitude_m <= 30000:
        raise AtmosphereUnavailable('Standard atmosphere reviewed altitude range is 0..30000 m')
    c = DATA['constants']; hg, tm, pm = (DATA['arrays'][n] for n in ('HG', 'TM', 'PM'))
    z = altitude_m/FT
    g = c['G0']*(c['R0']/(c['R0']+z))**2
    h = c['R0']*z/(c['R0']+z)
    j = next(i-1 for i in range(1, len(hg)) if hg[i] >= h)
    lapse = (tm[j+1]-tm[j])/(hg[j+1]-hg[j])
    tms = tm[j]+lapse*(h-hg[j])
    if lapse != 0:
        exponent = c['GMRS']/lapse
        pressure = pm[j]*(tm[j]/tms)**exponent
        branch = 'NONZERO_LAPSE_POWER'
    else:
        exponent = c['GMRS']*(hg[j]-h)/tms
        pressure = pm[j]*math.exp(exponent)
        branch = 'ISOTHERMAL_EXPONENTIAL'
    temperature = c['WM0']*tms/c['WM0']
    density = c['GMRS']*pressure/c['G0']/tms
    local_sound = c['ATMOS_SOUND']*math.sqrt(tms)
    flight_sound = c['FLIGHT_SOUND']*math.sqrt(temperature)
    rows = (
        ('Z', z, 'ft', 'geometric altitude A3'), ('H', h, 'ft', 'R0*Z/(R0+Z)'),
        ('G', g, 'ft/s^2', 'G0*(R0/(R0+Z))^2'),
        ('ELH', lapse, 'Rankine/ft', '(TM[j+1]-TM[j])/(HG[j+1]-HG[j])'),
        ('TMS', tms, 'Rankine', 'TM[j]+ELH*(H-HG[j])'),
        ('PINF', pressure, 'lbf/ft^2', branch),
        ('TINF', temperature, 'Rankine', 'WM0*TMS/WM0'),
        ('RHO', density, 'slug/ft^3', 'GMRS*P/G0/TMS'),
        ('ATMOS_A1', local_sound, 'ft/s', '49.022164*sqrt(TMS); local only'),
        ('flight_sound', flight_sound, 'ft/s', '49.01685*sqrt(TINF); main flight loop'),
    )
    trace = CalculationTrace(method_id=DEFINITION.method_id, algorithm_id='ATMOS_GEOPOTENTIAL_LAYERS',
        mode=CalculationMode.BASELINE, user_inputs={'geometric_altitude_m': altitude_m},
        derived_inputs=dict(native_convention='FPS/Rankine; geometric altitude, not pressure altitude or AGL',
            source_layer_j=j+1, layer=dict(HG=[hg[j], hg[j+1]], TM=[tm[j], tm[j+1]], PM=pm[j]),
            pressure_branch=branch, pressure_exponent=exponent,
            constants=c, precision='BINARY64_SOURCE_EQUATIONS',
            conversions=dict(foot_m=FT, lbf_N=LBF, Rankine_to_K=5/9),
            internal_observability='Density and ATMOS A1 NOT_OBSERVED in distributed flight headers'),
        intermediate_values=tuple(IntermediateValue(name=n, value=v, units=u, definition=e,
            expression=e, substitution=f'{n} = {v!r} {u}', source=DEFINITION.sources['atmos' if n!='flight_sound' else 'main']) for n,v,u,e in rows),
        component_contributions={}, sources=tuple(DEFINITION.sources.values()),
        applicability=Applicability(status='applicable', conditions=tuple(r.condition for r in DEFINITION.applicability_rules),
            evaluated_inputs={'altitude_m': altitude_m}),
        warnings=(Warning(code='STANDARD_NOT_WEATHER', message='U.S. Standard Atmosphere 1962; not actual site weather or low-Re accuracy evidence.'),
                  Warning(code='SOURCE_SOUND_CONSTANTS', message='ATMOS A1 and main flight-loop sound speed use distinct original constants.')),
        verification_status=VerificationStatus.UNIT_TESTED, method_definition=DEFINITION)
    return AtmosphereResult(altitude_m,h*FT,temperature*5/9,pressure*LBF/FT**2,
        density*LBF/FT**4,local_sound*FT,flight_sound*FT,trace)


def resolve_flight_condition(altitude_m: float, *, mach=None, true_airspeed_kmh=None) -> ResolvedFlightCondition:
    """Use exactly one explicit speed input; never infer missing input or Re."""
    if (mach is None) == (true_airspeed_kmh is None):
        raise AtmosphereUnavailable('Supply exactly one of Mach or true airspeed [km/h]')
    atmosphere = calculate_atmosphere(altitude_m)
    native = {i.name:i.value for i in atmosphere.trace.intermediate_values}
    a, t, p = (native[n] for n in ('flight_sound','TINF','PINF'))
    if mach is not None:
        mach = _finite('Mach', mach)
        mode, supplied = 'MACH', mach
        speed = mach*a
    else:
        tas = _finite('true airspeed [km/h]', true_airspeed_kmh)
        speed = tas/3.6/FT
        mach = speed/a
        mode, supplied = 'TRUE_AIRSPEED_KMH', tas
    if supplied < 0:
        raise AtmosphereUnavailable('Mach / true airspeed must be nonnegative')
    c = DATA['constants']
    try:
        re = c['RE_COEFFICIENT']*p*mach*(t+c['RE_TEMPERATURE'])/(t**2)
        if not all(math.isfinite(v) for v in (speed,re,re/FT,speed*FT*3.6)):
            raise AtmosphereUnavailable('Nonfinite flight-condition result')
    except OverflowError as exc:
        raise AtmosphereUnavailable('Flight-condition overflow') from exc
    warnings = list(atmosphere.trace.warnings)
    if mach > .6:
        warnings.append(Warning(code='AERO_SCOPE_INDEPENDENT', message='Mach exceeds 0.6; environment output does not extend the bounded aerodynamic methods.'))
    if re == 0:
        warnings.append(Warning(code='ZERO_REYNOLDS', message='Zero speed produces zero Re; not applicable to aerodynamic methods requiring positive Reynolds.'))
    trace = CalculationTrace(method_id=DEFINITION.method_id, algorithm_id='DATCOM_MAIN_FLIGHT_RESOLUTION',
        mode=CalculationMode.BASELINE, user_inputs=dict(altitude_m=altitude_m, speed_input_mode=mode, speed_input_value=supplied),
        derived_inputs=dict(atmosphere_dependency=atmosphere.to_dict(), pressure_native=p, temperature_native=t,
            native_unit='ft/s, Rankine, lbf/ft^2, 1/ft', formula='RNNUB=1.2527E6*PINF*MACH*(TINF+198.6)/(TINF**2)',
            unavailable_fallbacks='1000 ft/s and 5E6/ft legacy error fallbacks deliberately NOT used',
            source_discrepancy='A1=49.022164 sqrt(TMS) is not flight sound 49.01685 sqrt(TINF)'),
        intermediate_values=tuple(IntermediateValue(name=n,value=v,units=u,definition=e,expression=e,
            substitution=f'{n} = {v!r} {u}',source=DEFINITION.sources['main']) for n,v,u,e in (
                ('MACH',mach,'dimensionless','M=V/(49.01685*sqrt(T)) or explicit input'),
                ('VINF',speed,'ft/s','V=M*49.01685*sqrt(T) or explicit TAS input'),
                ('RNNUB',re,'1/ft','1.2527E6*P*M*(T+198.6)/(T**2)'))),
        component_contributions={},sources=tuple(DEFINITION.sources.values()),applicability=atmosphere.trace.applicability,
        warnings=tuple(warnings),verification_status=VerificationStatus.UNIT_TESTED,method_definition=DEFINITION)
    return ResolvedFlightCondition(atmosphere,mode,mach,speed*FT,speed*FT*3.6,re/FT,re,trace)
