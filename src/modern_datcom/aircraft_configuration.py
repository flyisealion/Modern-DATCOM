"""Immutable common input contract. INPUTB/CONV/SYNDIM geometry only, no aerodynamics."""
from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
import math

from .models import Wing, _finite
from .geometry import straight_tapered_geometry


CONTRACT_VERSION = 'aircraft-configuration/1'


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def _numbers(owner, names):
    for name in names:
        value = getattr(owner, name)
        if value is not None:
            _finite(name, value)
            object.__setattr__(owner, name, float(value))


@dataclass(frozen=True, kw_only=True)
class RawReference:
    sref: float
    cbarr: float
    xcg: float
    zcg: float
    xw: float
    zw: float
    aliw_deg: float

    def __post_init__(self):
        _numbers(self, self.__dataclass_fields__)
        if self.sref <= 0 or self.cbarr <= 0:
            raise ValueError('Explicit positive SREF and CBARR required')


@dataclass(frozen=True, kw_only=True)
class RawWingGeometry:
    root_chord: float
    tip_chord: float
    semispan: float
    exposed_semispan: float
    sweep_deg: float
    sweep_chord_fraction: float
    twist_deg: float
    dihedral_deg: float

    def __post_init__(self):
        _numbers(self, self.__dataclass_fields__)
        if abs(self.sweep_deg) >= 90:
            raise ValueError('Finite straight-taper sweep with abs(sweep)<90 required')


@dataclass(frozen=True, kw_only=True)
class RawBodyGeometry:
    x: tuple[float, ...]
    r: tuple[float, ...] | None = None
    s: tuple[float, ...] | None = None
    p: tuple[float, ...] | None = None
    ellip: float = 1.
    method: int = 1

    def __post_init__(self):
        for name in ('x', 'r', 's', 'p'):
            values = getattr(self, name)
            if values is not None:
                for value in values:
                    _finite(name, value)
                object.__setattr__(self, name, tuple(float(v) for v in values))
        if not 2 <= len(self.x) <= 20 or any(b <= a for a, b in zip(self.x, self.x[1:])):
            raise ValueError('Require 2..20 distinct increasing Body stations')
        if isinstance(self.ellip,bool) or isinstance(self.method,bool) or self.ellip != 1 or self.method != 1:
            raise ValueError('Initial configuration adapter requires ELLIP=1 / METHOD=1')
        present = (self.r is not None, self.s is not None, self.p is not None)
        if present not in ((True, False, False), (False, True, False), (True, True, True)):
            raise ValueError('INPUTB permits R only, S only, or all R/S/P explicit')
        for name in ('r', 's', 'p'):
            values = getattr(self, name)
            if values is not None and (len(values) != len(self.x) or min(values) < 0 or max(values) <= 0):
                raise ValueError('Body arrays must match X, be nonnegative and nondegenerate')

    @property
    def mode(self):
        return 'R_S_P_EXPLICIT' if self.p is not None else 'R_ONLY' if self.r is not None else 'S_ONLY'


@dataclass(frozen=True, kw_only=True)
class RawHorizontalTail:
    planform: RawWingGeometry
    xh: float
    zh: float
    alih_deg: float

    def __post_init__(self):
        if not isinstance(self.planform, RawWingGeometry):
            raise TypeError('Explicit straight-taper tail planform required')
        _numbers(self, ('xh', 'zh', 'alih_deg'))
        if abs(self.alih_deg) >= 90 or self.planform.twist_deg or self.planform.dihedral_deg:
            raise ValueError('Tail location adapter requires zero twist/dihedral and abs(ALIH)<90')


@dataclass(frozen=True, kw_only=True)
class SectionInputs:
    cla_per_degree: float | None
    clmax: float | None
    deltay: float | None
    tovc: float | None
    xovc: float | None
    swafp_deg: float | None
    cli: float | None
    alphai_deg: float | None
    cmo: float | None
    leri: float | None
    arcl: float | None = None
    xac: float | None = None
    camber: bool = False
    source: str = ''

    def __post_init__(self):
        _numbers(self, [k for k in self.__dataclass_fields__ if k not in ('camber', 'source')])
        if not isinstance(self.camber, bool) or not isinstance(self.source, str) or not self.source:
            raise ValueError('Explicit section source and boolean camber state required')


@dataclass(frozen=True, kw_only=True)
class HorizontalTailSectionInputs:
    """Explicit HTSCHR identity; no Wing defaults or inferred section polar."""
    mach: tuple[float, ...]
    clalpa: tuple[float | None, ...]
    clmax: tuple[float | None, ...] | None = None
    clamo: float | None = None
    clmaxl: float | None = None
    swafp_deg: float | None = None
    cli: float | None = None
    alphai_deg: float | None = None
    tovc: float | None = None
    deltay: float | None = None
    xovc: float | None = None
    cmo: float | None = None
    leri: float | None = None
    camber: bool = False
    arcl: float | None = None
    provenance: tuple[str, ...]

    def __post_init__(self):
        for name in ('mach', 'clalpa', 'clmax'):
            values = getattr(self, name)
            if values is not None:
                for v in values:
                    if v is not None: _finite(name, v)
                object.__setattr__(self, name, tuple(None if v is None else float(v) for v in values))
        if not self.mach or any(v is None or v < 0 for v in self.mach) or len(set(self.mach)) != len(self.mach):
            raise ValueError('Distinct explicit tail Mach indices required')
        if len(self.clalpa) != len(self.mach) or (self.clmax is not None and len(self.clmax) != len(self.mach)):
            raise ValueError('Tail section arrays must match declared Mach indices; missing entries remain None')
        _numbers(self, ('clamo','clmaxl','swafp_deg','cli','alphai_deg','tovc','deltay','xovc','cmo','leri','arcl'))
        if not isinstance(self.camber, bool): raise TypeError('Boolean HT CAMBER required')
        if isinstance(self.provenance,str) or not self.provenance or any(not isinstance(v,str) for v in self.provenance):
            raise ValueError('Explicit HT section provenance required')
        object.__setattr__(self,'provenance',tuple(self.provenance))

    @property
    def arcl_resolved(self):
        return 3.5 if self.arcl is None else min(4., max(3., self.arcl))

    def slope_at(self, mach):
        return self.clalpa[self.mach.index(mach)] if mach in self.mach else None


@dataclass(frozen=True, kw_only=True)
class CaseInitialization:
    """INPUTF case-wide switches; selected Mach is deliberately not an input."""
    all_mach: tuple[float, ...]
    clalpa_first: float | None
    clamo: float | None
    clmax_first: float | None
    clmaxl: float | None
    stmach: float = .6
    tsmach: float = 1.4
    requested_dwash: float | None = None

    def __post_init__(self):
        for v in self.all_mach:_finite('declared Mach',v)
        object.__setattr__(self,'all_mach',tuple(float(v) for v in self.all_mach))
        if not self.all_mach or min(self.all_mach)<0:raise ValueError('Complete nonnegative case Mach schedule required')
        _numbers(self,('clalpa_first','clamo','clmax_first','clmaxl','stmach','tsmach','requested_dwash'))
        if not 0<=self.stmach<self.tsmach:raise ValueError('Invalid regime thresholds')

    @property
    def subson(self):return any(m<=self.stmach for m in self.all_mach)
    @property
    def transn(self):return any(self.stmach<m<self.tsmach for m in self.all_mach)
    @property
    def supers(self):return any(m>=self.tsmach for m in self.all_mach)
    @property
    def identity(self):return sha256(canonical_json(asdict(self)).encode('utf8')).hexdigest()


@dataclass(frozen=True, kw_only=True)
class RawAircraftInput:
    reference: RawReference
    wing: RawWingGeometry
    body: RawBodyGeometry
    section: SectionInputs
    length_unit: str
    mach: float
    unit_reynolds: float
    reynolds_unit: str
    alpha_deg: tuple[float, ...]
    provenance: tuple[str, ...]
    datum: str = 'shared longitudinal station; positive aft; vertical positive up'
    override_state: tuple[str, ...] = ()
    roughness_mode: str = 'datcom_default'
    roughness: float | None = None
    roughness_unit: str = 'inch'
    horizontal_tail: RawHorizontalTail | None = None
    case_initialization: CaseInitialization | None = None
    horizontal_tail_section: HorizontalTailSectionInputs | None = None

    def __post_init__(self):
        if self.horizontal_tail_section is not None:
            if not isinstance(self.horizontal_tail_section, HorizontalTailSectionInputs):
                raise TypeError('Typed HorizontalTailSectionInputs required')
            if self.horizontal_tail is None: raise ValueError('Tail section requires common tail geometry')
        if self.case_initialization is not None:
            if not isinstance(self.case_initialization,CaseInitialization):raise TypeError('Typed case initialization required')
            if self.mach not in self.case_initialization.all_mach:raise ValueError('Selected Mach absent from complete case')
        if self.horizontal_tail is not None and not isinstance(self.horizontal_tail, RawHorizontalTail):
            raise TypeError('horizontal_tail must be RawHorizontalTail')
        for key, cls in [('reference', RawReference), ('wing', RawWingGeometry),
                         ('body', RawBodyGeometry), ('section', SectionInputs)]:
            if not isinstance(getattr(self, key), cls):
                raise TypeError(f'{key} must be {cls.__name__}')
        if self.length_unit not in ('ft', 'm') or self.reynolds_unit not in ('1/ft', '1/m'):
            raise ValueError('Explicit ft/m and inverse-length Reynolds units required')
        _numbers(self, ('mach', 'unit_reynolds', 'roughness'))
        if self.mach < 0 or self.unit_reynolds <= 0:
            raise ValueError('Nonnegative Mach and explicit positive unit Reynolds required')
        for a in self.alpha_deg:
            _finite('flight alpha [deg]', a)
        alphas = tuple(float(a) for a in self.alpha_deg)
        if not 1 <= len(alphas) <= 20 or any(b <= a for a, b in zip(alphas, alphas[1:])):
            raise ValueError('Alpha schedule must be finite, distinct, increasing and contain 1..20 points')
        object.__setattr__(self, 'alpha_deg', alphas)
        for key in ('provenance', 'override_state'):
            values = getattr(self, key)
            if isinstance(values, str) or any(not isinstance(v, str) for v in values):
                raise TypeError(f'{key} must contain immutable text records')
            object.__setattr__(self, key, tuple(values))
        if not self.provenance or not isinstance(self.datum, str) or not self.datum:
            raise ValueError('Explicit provenance and datum required')
        if self.override_state:
            raise ValueError('Experimental/powered/unsupported geometry overrides are outside this adapter')
        if self.roughness_mode not in ('explicit', 'datcom_default'):
            raise ValueError('Choose explicit roughness or documented DATCOM default')
        if self.roughness_mode == 'explicit' and (self.roughness is None or self.roughness <= 0):
            raise ValueError('Explicit roughness must be positive')
        if self.roughness_mode == 'datcom_default' and self.roughness is not None:
            raise ValueError('Default roughness cannot also have an explicit value')
        if self.roughness_unit not in ('inch', 'm', 'ft', 'cm', 'mm'):
            raise ValueError('Unsupported roughness unit')


@dataclass(frozen=True)
class CommonReference:
    sref_m2: float
    cbarr_m: float
    xcg_m: float
    zcg_m: float


@dataclass(frozen=True)
class ResolvedBodyGeometry:
    x_m: tuple[float, ...]
    r_m: tuple[float, ...]
    s_m2: tuple[float, ...]
    p_m: tuple[float, ...]
    preparation: str
    maximum_area_equivalent_radius_m: float



def resolved_body_arrays(b):
    # INPUTB in raw length units; preserve separately supplied S/R/P exactly.
    if b.mode == 'R_ONLY':
        r, s, p = b.r, tuple(math.pi*v*v for v in b.r), tuple(2*math.pi*v for v in b.r)
    elif b.mode == 'S_ONLY':
        s = b.s
        r = tuple(math.sqrt(v/math.pi) for v in s)
        p = tuple(2*math.pi*math.sqrt(v*2/2/math.pi) for v in s)
    else:
        r, s, p = b.r, b.s, b.p
    return r,s,p


@dataclass(frozen=True)
class AircraftConfiguration:
    raw: RawAircraftInput
    reference: CommonReference = field(init=False)
    wing: Wing = field(init=False)
    body: ResolvedBodyGeometry = field(init=False)
    unit_reynolds_per_m: float = field(init=False)
    roughness_m: float | None = field(init=False)
    nose_original_m: float = field(init=False)
    panel_gap_radius_m: float = field(init=False)
    exposed_root_x_m: float = field(init=False)
    a173_m: float = field(init=False)
    gross_mac_quarter_x_m: float = field(init=False)
    exposed_mac_quarter_x_m: float = field(init=False)
    configuration_id: str = field(init=False)

    def __post_init__(self):
        if type(self.raw) is not RawAircraftInput:
            raise TypeError('Resolve raw inputs only; resolved configurations cannot be converted again')
        raw = self.raw
        scale = .3048 if raw.length_unit == 'ft' else 1.
        b, ref, w = raw.body, raw.reference, raw.wing
        r,s,p = resolved_body_arrays(b)
        nose = b.x[0]*scale
        # Convert to SI, then shift once, matching CONV order. Zero source datum
        # sentinel is not treated as a new physical coordinate tolerance.
        common = CommonReference(ref.sref*scale**2, ref.cbarr*scale, ref.xcg*scale-nose, ref.zcg*scale)
        wing = Wing(name='common aircraft wing', root_chord_m=w.root_chord*scale,
            tip_chord_m=w.tip_chord*scale, semispan_m=w.semispan*scale,
            exposed_semispan_m=w.exposed_semispan*scale, x_station_m=ref.xw*scale-nose,
            z_station_m=ref.zw*scale, incidence_rad=math.radians(ref.aliw_deg),
            sweep_rad=math.radians(w.sweep_deg), sweep_chord_fraction=w.sweep_chord_fraction,
            twist_rad=math.radians(w.twist_deg), dihedral_rad=math.radians(w.dihedral_deg))
        body = ResolvedBodyGeometry(tuple(v*scale-nose for v in b.x), tuple(v*scale for v in r),
            tuple(v*scale**2 for v in s), tuple(v*scale for v in p), b.mode,
            math.sqrt(max(s)*scale**2/math.pi))
        geom = straight_tapered_geometry(wing)
        if any(v.value is None for v in geom.values()):
            raise ValueError('Unsupported common straight-taper geometry')
        tan_le = math.tan(wing.sweep_rad)+wing.sweep_chord_fraction*(wing.root_chord_m-wing.tip_chord_m)/wing.semispan_m
        gap = wing.semispan_m-wing.exposed_semispan_m
        origin = wing.x_station_m+gap*tan_le*math.cos(wing.incidence_rad)
        gm = {v.name:v.value for v in geom['exposed_area'].trace.intermediate_values}
        def quarter_station(start, span, taper, mac):
            return start+span*(1+2*taper)/(3*(1+taper))*tan_le+mac/4
        values = dict(reference=common, wing=wing, body=body, nose_original_m=nose,
            unit_reynolds_per_m=raw.unit_reynolds/(.3048 if raw.reynolds_unit=='1/ft' else 1.),
            roughness_m=None if raw.roughness is None else raw.roughness*{'inch':.0254,'m':1.,'ft':.3048,'cm':.01,'mm':.001}[raw.roughness_unit],
            panel_gap_radius_m=gap, exposed_root_x_m=origin, a173_m=common.xcg_m-origin,
            gross_mac_quarter_x_m=quarter_station(wing.x_station_m,wing.semispan_m,geom['taper_ratio'].value,geom['theoretical_mac'].value),
            exposed_mac_quarter_x_m=quarter_station(origin,wing.exposed_semispan_m,gm['lambda_exposed'],geom['exposed_mac'].value))
        for key, value in values.items():
            object.__setattr__(self, key, value)
        content = dict(version=CONTRACT_VERSION, raw=asdict(raw), resolved=asdict(common),
            wing=asdict(wing), body=asdict(body), unit_reynolds_per_m=self.unit_reynolds_per_m)
        # Preserve historical Wing/Body identities; explicit HT inputs extend the identity.
        if raw.horizontal_tail is None:
            content['raw'].pop('horizontal_tail')
        if raw.case_initialization is None:
            content['raw'].pop('case_initialization')
        if raw.horizontal_tail_section is None:
            content['raw'].pop('horizontal_tail_section')
        object.__setattr__(self, 'configuration_id', sha256(canonical_json(content).encode('utf8')).hexdigest())

    @property
    def alpha_deg(self):
        return self.raw.alpha_deg

    @property
    def tail_location(self):
        """Optional INFTGM geometry, kept distinct from raw input and tail aerodynamics."""
        if self.raw.horizontal_tail is None:
            return None
        from .tail_geometry import resolve_tail_location
        return resolve_tail_location(self)

    @property
    def production_alpha_mask(self):
        """Input eligibility only; actual engine availability is stricter."""
        return tuple(0 <= a <= 12 and 0 <= self.raw.mach <= .6 for a in self.alpha_deg)

    @property
    def compatibility_alpha_mask(self):
        return tuple(abs(a) <= 12 and 0 <= self.raw.mach <= .6 for a in self.alpha_deg)

    def to_dict(self):
        result = dict(version=CONTRACT_VERSION, **asdict(self),
            production_alpha_mask=self.production_alpha_mask, compatibility_alpha_mask=self.compatibility_alpha_mask,
            mask_semantics='input eligibility only; inspect evaluated per-component masks',
            resolution_trace=dict(inputb='F14749-14788: ELLIP1; explicit S/R/P preserved',
                conv='F5805-5821: all X/XCG/XW shifted from the same original nose once',
                syndim='F38213-38219: XW+gap*tanLE*cos(ALIW); A173=XCG-exposed_root',
                xnam6='F50636-50640: SYNTHS XCG/XW/ZW/ALIW/ZCG',
                length_conversion=f'{self.raw.length_unit} -> m',area_conversion=f'{self.raw.length_unit}^2 -> m^2',
                reynolds_conversion=f'{self.raw.reynolds_unit} -> 1/m',alpha='native degree; Wing geometric angles converted to radians',
                roughness_conversion=f'{self.raw.roughness_unit} -> m; metric DATCOM deck ROUGFC is cm (CONV F5659/F5681)',
                internal_units='m, m^2, 1/m, alpha degree',datum_conversions=1,
                numeric_policy='existing binary64 mathematical pi; not legacy REAL bit equivalence',
                raw_coordinates=asdict(self.raw.reference),resolved_coordinates=asdict(self.reference)))
        if self.raw.case_initialization is None:result['raw'].pop('case_initialization')
        if self.raw.horizontal_tail_section is None:result['raw'].pop('horizontal_tail_section')
        return result


def resolve_aircraft(raw):
    if type(raw) is not RawAircraftInput:
        raise TypeError('Expected RawAircraftInput, never an already resolved configuration')
    return AircraftConfiguration(raw)


def raw_input_from_dict(data):
    """JSON boundary. Unknown/missing fields fail rather than being guessed."""
    value = dict(data)
    if value.get('horizontal_tail_section') is not None:
        value['horizontal_tail_section'] = HorizontalTailSectionInputs(**value['horizontal_tail_section'])
    if value.get('case_initialization') is not None:
        value['case_initialization']=CaseInitialization(**value['case_initialization'])
    if value.get('horizontal_tail') is not None:
        tail = dict(value['horizontal_tail'])
        tail['planform'] = RawWingGeometry(**tail['planform'])
        value['horizontal_tail'] = RawHorizontalTail(**tail)
    for key, cls in [('reference', RawReference), ('wing', RawWingGeometry),
                     ('body', RawBodyGeometry), ('section', SectionInputs)]:
        value[key] = cls(**value[key])
    return RawAircraftInput(**value)
