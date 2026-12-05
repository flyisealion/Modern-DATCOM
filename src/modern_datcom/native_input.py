"""Explicit common-aircraft JSON -> one original DATCOM case; no aerodynamic math."""
from __future__ import annotations
import math
from dataclasses import dataclass
from .native_numeric import decimal_literal


@dataclass(frozen=True)
class GeneratedDeck:
    data: bytes
    warnings: tuple[str, ...]


def _number(value):
    if type(value) is bool:
        return '.TRUE.' if value else '.FALSE.'
    if not isinstance(value, (int,float)) or not math.isfinite(value):
        raise ValueError('All numeric DATCOM inputs must be explicit finite numbers')
    return decimal_literal(format(value,'.15g').upper())


def namelist(name: str, fields: dict) -> str:
    """80-column cards, one assignment per line; source array order is retained."""
    rows=[' $'+name]
    for key,value in fields.items():
        if value is None: continue
        if isinstance(value,(tuple,list)):
            if not value: raise ValueError(f'Empty array {name}.{key}')
            prefix='  '+key+'(1)='
            for index,item in enumerate(value,1):
                token=_number(item)+','
                if len(prefix)+len(token)>77:
                    rows.append(prefix);prefix=f'  {key}({index})='
                prefix+=token
            rows.append(prefix)
        else: rows.append('  '+key+'='+_number(value)+',')
    if len(rows)==1:raise ValueError('An exported namelist requires at least one assignment')
    # A standalone bare "$" card is parsed as an unknown namelist by CONERR.
    # Match the distributed decks: terminate the last assignment with "$".
    rows[-1]=rows[-1].rstrip(',')+'$'
    return '\n'.join(rows)


def common_aircraft_deck(document: dict, *, damp=False, build=True) -> GeneratedDeck:
    """Export the selected Mach only. Missing values remain absent, never guessed.

    Advanced cards not represented by this common JSON must be edited in the deck.
    This is deliberately not an arbitrary original-deck round-trip serializer.
    """
    if not isinstance(document,dict) or not isinstance(document.get('raw'),dict):
        raise ValueError('Expected an aircraft/draft JSON containing raw input')
    raw=document['raw']
    if raw.get('override_state'): raise ValueError('Experimental/power overrides require the original input deck; JSON export cannot reconstruct them')
    unit=raw.get('length_unit')
    if unit not in ('ft','m'): raise ValueError('Explicit length_unit ft or m is required')
    if raw.get('reynolds_unit')!='1/'+unit: raise ValueError('Unit Reynolds must use the same length unit as this exported deck')
    required=('mach','unit_reynolds','alpha_deg','reference','wing','body')
    if any(raw.get(k) is None for k in required): raise ValueError('Missing required flight/reference/geometry input')
    ref=raw['reference']; wing=raw['wing']; body=raw['body']; section=raw.get('section') or {}
    alpha=raw['alpha_deg']
    if not alpha or len(alpha)>20: raise ValueError('Original ALSCHD requires 1..20 explicitly supplied angles')
    x=body.get('x')
    if not x or len(x)>20: raise ValueError('Original BODY X requires 1..20 explicitly supplied stations')
    for key in ('r','s','p'):
        values=body.get(key)
        if values is not None and len(values)!=len(x): raise ValueError(f'BODY {key} length differs from X')
    if body.get('r') is None and body.get('s') is None: raise ValueError('Body radius or area distribution is required')
    if any(ref.get(k) is None for k in ('sref','cbarr','xcg','zcg','xw','zw','aliw_deg')):
        raise ValueError('Explicit common reference/CG/Wing location inputs are required')
    init=raw.get('case_initialization') or {}
    sections={'TOVC':'tovc','XOVC':'xovc','DELTAY':'deltay','CLI':'cli','ALPHAI':'alphai_deg',
              'CMO':'cmo','LERI':'leri','ARCL':'arcl','CAMBER':'camber'}
    def planform(p):
        mapping={'CHRDR':'root_chord','CHRDTP':'tip_chord','SSPN':'semispan',
                 'SSPNE':'exposed_semispan','SAVSI':'sweep_deg','CHSTAT':'sweep_chord_fraction',
                 'TWISTA':'twist_deg','DHDADI':'dihedral_deg'}
        if any(p.get(k) is None for k in mapping.values()): raise ValueError('Incomplete explicit straight-taper planform')
        return {**{a:p[b] for a,b in mapping.items()},'TYPE':1.,'SSPNDD':0.,'DHDADO':0.}
    def section_fields(sec): return {a:sec.get(b) for a,b in sections.items()}
    wing_shape=planform(wing)
    wing_shape['SWAFP']=section.get('swafp_deg')
    wing_section=section_fields(section)
    wing_section['CLALPA']=[section['cla_per_degree']] if section.get('cla_per_degree') is not None else None
    wing_section['CLMAX']=[section['clmax']] if section.get('clmax') is not None else None
    wing_section['ALPHA0']=section.get('swafp_deg') if section.get('camber') else None
    wing_section['CLAMO']=init.get('clamo');wing_section['CLMAXL']=init.get('clmaxl')
    flt={'NMACH':1.,'MACH':[raw['mach']],'NALPHA':float(len(alpha)),'ALSCHD':alpha,'RNNUB':[raw['unit_reynolds']],
         'STMACH':init.get('stmach'),'TSMACH':init.get('tsmach')}
    opts={'SREF':ref['sref'],'CBARR':ref['cbarr'],'BLREF':ref.get('blref')}
    if raw.get('roughness_mode')=='explicit':
        expected='inch' if unit=='ft' else 'cm'
        if raw.get('roughness_unit')!=expected: raise ValueError(f'Original DIM {unit} ROUGFC requires {expected}; convert explicitly before export')
        if raw.get('roughness') is None: raise ValueError('Explicit roughness is missing')
        opts['ROUGFC']=raw['roughness']
    synth={k.upper():ref.get(k) for k in ('xcg','zcg','xw','zw')};synth['ALIW']=ref['aliw_deg']
    tail=raw.get('horizontal_tail'); tail_section=raw.get('horizontal_tail_section')
    if tail:
        for key in ('xh','zh','alih_deg'):
            if tail.get(key) is None: raise ValueError('Explicit HT location/incidence is required')
        synth.update(XH=tail['xh'],ZH=tail['zh'],ALIH=tail['alih_deg'])
    body_fields={'NX':float(len(x)),'X':x,'R':body.get('r'),'S':body.get('s'),'P':body.get('p'),
                 'ELLIP':body.get('ellip'),'METHOD':body.get('method')}
    cards=['DIM '+('FT' if unit=='ft' else 'M'),'DERIV DEG']
    if build:cards.append('BUILD')
    if damp:cards.append('DAMP')
    cards += [namelist('FLTCON',flt),namelist('OPTINS',opts),namelist('SYNTHS',synth),
              namelist('BODY',body_fields),namelist('WGPLNF',wing_shape),namelist('WGSCHR',wing_section)]
    if tail:
        shape=planform(tail['planform']);shape['SWAFP']=(tail_section or {}).get('swafp_deg')
        cards.append(namelist('HTPLNF',shape))
        if tail_section:
            ts=section_fields(tail_section)
            schedule=tail_section.get('mach') or []
            for output,key in [('CLALPA','clalpa'),('CLMAX','clmax')]:
                values=tail_section.get(key)
                if values is not None:
                    if raw['mach'] not in schedule:raise ValueError('No explicit HT section data at selected Mach')
                    ts[output]=[values[schedule.index(raw['mach'])]]
            ts['CLAMO']=tail_section.get('clamo');ts['CLMAXL']=tail_section.get('clmaxl')
            ts['ALPHA0']=tail_section.get('swafp_deg') if tail_section.get('camber') else None
            cards.append(namelist('HTSCHR',ts))
    cards+=['CASEID MODERN DATCOM COMMON INPUT - SELECTED MACH','NEXT CASE']
    warnings=('Exports the selected single Mach only; other case Mach entries are not exported.',
        'Only the current common Body/Wing/HT JSON fields are mapped. Own VT, BODY shape controls, controls/power and advanced cards require explicit deck editing.',
        'Missing optional cards retain Original DATCOM defaults; inspect the generated deck and native input diagnostics.')
    return GeneratedDeck(('\n'.join(cards)+'\n').encode('ascii'),warnings)
