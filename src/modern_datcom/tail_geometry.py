"""INFTGM tail-location adapter; geometry only, no isolated tail aerodynamics."""
from dataclasses import dataclass, asdict
import math
from .aircraft_configuration import AircraftConfiguration
from .models import HorizontalTail
from .geometry import straight_tapered_geometry


@dataclass(frozen=True)
class TailLocationGeometry:
    configuration_id: str
    tail: HorizontalTail
    XH: float
    ZH: float
    ALIH: float
    XW: float
    A161: float
    AHT161: float
    AHT16: float
    AHT30: float
    XBRSTH: float
    DXSTAR: float
    DXBH: float
    A193: float
    A194: float
    ZPH: float
    DLH: float
    A24: float
    A12: float
    A11: float
    A3: float
    A7: float
    A16: float

    def to_dict(self):
        return dict(**asdict(self), source='INFTGM F13622-13644; WTGEOM F49303-49425',
                    units='lengths m; A3 m^2; A7 dimensionless; A11 radians; ALIH degrees',
                    distinction='AHT161 theoretical MAC quarter station; AHT30 exposed MAC midpoint')


def resolve_tail_location(config):
    if not isinstance(config, AircraftConfiguration):
        raise TypeError('AircraftConfiguration required')
    raw=config.raw.horizontal_tail
    if raw is None: raise ValueError('Explicit common horizontal-tail location/planform required')
    scale=.3048 if config.raw.length_unit=='ft' else 1.
    p=raw.planform; w=config.wing
    tail=HorizontalTail(name='common aircraft horizontal tail',root_chord_m=p.root_chord*scale,
        tip_chord_m=p.tip_chord*scale,semispan_m=p.semispan*scale,exposed_semispan_m=p.exposed_semispan*scale,
        x_station_m=raw.xh*scale-config.nose_original_m,z_station_m=raw.zh*scale,
        incidence_rad=math.radians(raw.alih_deg),sweep_rad=math.radians(p.sweep_deg),
        sweep_chord_fraction=p.sweep_chord_fraction,twist_rad=math.radians(p.twist_deg),
        dihedral_rad=math.radians(p.dihedral_deg))
    return _resolve_tail_location(config,tail,raw.alih_deg)


def _resolve_tail_location(config,tail,alih_deg):
    """Same INFTGM algebra on an explicit placement; old public path unchanged."""
    w=config.wing
    tg=straight_tapered_geometry(tail);wg=straight_tapered_geometry(w)
    if any(r.value is None for r in (*tg.values(),*wg.values())):raise ValueError('Unavailable Wing/HT geometry')
    tv={v.name:v.value for v in tg['exposed_area'].trace.intermediate_values}
    tanle=math.tan(tail.sweep_rad)+tail.sweep_chord_fraction*(tail.root_chord_m-tail.tip_chord_m)/tail.semispan_m
    taper=tv['lambda_exposed']; aht16=tg['exposed_mac'].value
    exposed_y=tail.exposed_semispan_m*(1+2*taper)/(3*(1+taper))
    aht30=aht16/2+exposed_y*tanle
    gross_taper=tg['taper_ratio'].value
    aht161=tail.semispan_m*(1+2*gross_taper)/(3*(1+gross_taper))*tanle+tg['theoretical_mac'].value/4
    xbrsth=aht30-aht16/4; dxstar=(tail.semispan_m-tail.exposed_semispan_m)*tanle; dxbh=xbrsth+dxstar
    ci=math.cos(w.incidence_rad);si=math.sin(w.incidence_rad)
    if abs(w.incidence_rad)>=math.pi/2 or ci==0:raise ValueError('Undefined INFTGM Wing incidence geometry')
    ch=math.cos(tail.incidence_rad);sh=math.sin(tail.incidence_rad)
    a193=tail.x_station_m-w.x_station_m-w.root_chord_m*ci
    a194=a193+dxbh*ch
    zph=tail.z_station_m-dxbh*sh-w.z_station_m+w.root_chord_m*si
    dlh=zph*si/ci;a24=(a194-dlh)*ci;a12=zph/ci+(a194-dlh)*si
    if a24==0:raise ValueError('Undefined INFTGM A12/A24: A24=0')
    a11=math.atan(a12/a24)
    result=TailLocationGeometry(config.configuration_id,tail,tail.x_station_m,tail.z_station_m,alih_deg,
        w.x_station_m,config.gross_mac_quarter_x_m-w.x_station_m,aht161,aht16,aht30,xbrsth,dxstar,dxbh,
        a193,a194,zph,dlh,a24,a12,a11,wg['exposed_area'].value,wg['exposed_aspect_ratio'].value,wg['exposed_mac'].value)
    if any(not math.isfinite(v) for v in asdict(result).values() if isinstance(v,(float,int))):
        raise ValueError('Nonfinite INFTGM geometry')
    return result
