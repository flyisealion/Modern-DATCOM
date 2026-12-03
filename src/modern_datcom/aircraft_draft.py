"""Incomplete UI input, separate from immutable production and numerical methods."""
from copy import deepcopy
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
from .aircraft_configuration import raw_input_from_dict, resolve_aircraft
from .application_state import InputState

INVENTORY = 'data/audits/gui_input/input_inventory.json'


def get_path(data, path):
    for part in path.split('.'):
        if not isinstance(data, dict): return None
        data=data.get(part)
    return data


def put_path(data, path, value):
    parts=path.split('.')
    for key in parts[:-1]:
        if not isinstance(data.get(key),dict): data[key]={}
        data=data[key]
    data[parts[-1]]=deepcopy(value)


def change_group(path):
    if path in ('horizontal_tail.xh','horizontal_tail.zh'): return 'ht_position'
    key=path.split('.')[0]
    if key=='reference' and path.split('.')[-1] in ('xw','zw','aliw_deg'): return 'wing_geometry'
    return {'wing':'wing_geometry','body':'body_geometry','section':'wing_section',
        'horizontal_tail':'ht_planform','horizontal_tail_section':'ht_section',
        'case_initialization':'flight_mach_case','mach':'flight_mach_case','alpha_deg':'flight_schedule',
        'unit_reynolds':'reynolds_roughness','reynolds_unit':'reynolds_roughness',
        'roughness':'reynolds_roughness','roughness_mode':'reynolds_roughness','roughness_unit':'reynolds_roughness'}.get(key,'general_reference')


@dataclass(frozen=True)
class DraftValidation:
    state: InputState
    errors: dict
    scope: dict
    configuration: object = None


class AircraftConfigurationDraft:
    def __init__(self, root):
        self.metadata={f['id']:deepcopy(f) for f in json.loads((root/INVENTORY).read_text(encoding='utf8'))['fields']}
        for key,m in self.metadata.items():
            if key in ('body.r','body.s','body.p','roughness','case_initialization.clamo') or key.endswith(('.swafp_deg','.cli','.alphai_deg')):
                m['classification']='CONDITIONAL_REQUIRED'
        self.raw={}
        self.mode='Manual Aircraft'
        self.revision=0
        self.extensions={}  # Future visual/lateral inputs; never sent to the engine.
        self.body_mode=None
        self.listeners=[]
        self._batch_depth=0
        self._batch_groups=set()
        self.errors={}
        # User text is an editor concern, separate from parsed engineering values.
        # Retain partial decimal/exponent/array input across all bound views.
        self.input_text={}
        self.last_validation=DraftValidation(InputState.INCOMPLETE,{}, {})

    @property
    def draft_id(self):
        return 'draft:'+sha256(json.dumps(dict(raw=self.raw,revision=self.revision,mode=self.mode),sort_keys=True,default=str).encode()).hexdigest()

    def get(self,path): return get_path(self.raw,path)

    def display_text(self, path):
        if path in self.input_text:return self.input_text[path]
        value=self.get(path)
        return '' if value is None else value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)

    def reset(self):
        self.raw={};self.errors={};self.input_text={};self.extensions={};self.body_mode=None;self.mode='Manual Aircraft';self._notify({'general_reference'})

    def load(self, raw, *, preset=False):
        if not isinstance(raw,dict): raise ValueError('Raw aircraft must be an object')
        self.raw=deepcopy(raw);self.errors={};self.input_text={};self.extensions={}
        present=[self.get('body.'+k) is not None for k in ('r','s','p')]
        self.body_mode='R_S_P_EXPLICIT' if all(present) else 'R_ONLY' if present[0] else 'S_ONLY' if present[1] else None
        self.mode='Validation Preset' if preset else 'Manual Aircraft'
        self._notify({'general_reference'})

    def choose_body_mode(self, mode):
        columns={'R_ONLY':('r',),'S_ONLY':('s',),'R_S_P_EXPLICIT':('r','s','p')}
        if mode not in columns:return
        self.body_mode=mode
        for key in ('r','s','p'):
            if key not in columns[mode]:
                put_path(self.raw,'body.'+key,None)
                self.errors.pop('body.'+key,None)
                self.input_text.pop('body.'+key,None)
        if self.mode=='Validation Preset':self.mode='Modified from validation preset'
        self._notify({'body_geometry'})

    def set_tail_enabled(self, enabled):
        if enabled and self.raw.get('horizontal_tail') is None:
            self.raw['horizontal_tail']={}
            schedule=self.get('case_initialization.all_mach')
            if schedule is not None:
                put_path(self.raw,'horizontal_tail_section.mach',schedule)
                self.input_text.pop('horizontal_tail_section.mach',None)
        elif not enabled:
            self.raw['horizontal_tail']=None
            self.raw['horizontal_tail_section']=None
            self.errors={k:v for k,v in self.errors.items() if not k.startswith('horizontal_tail')}
            self.input_text={k:v for k,v in self.input_text.items() if not k.startswith('horizontal_tail')}
        if self.mode=='Validation Preset':self.mode='Modified from validation preset'
        self._notify({'ht_planform','ht_section'})

    def _notify(self,groups):
        if self._batch_depth:
            self._batch_groups.update(groups)
            return
        self.revision+=1
        self.last_validation=self.validate()
        for listener in tuple(self.listeners):listener(groups)

    def edit_many_text(self, texts):
        """One user table operation, one validation/invalidation notification.

        Use the same parser as the single-field editor. Invalid/blank cells stay
        invalid/blank; no result is published and no numerical values are filled.
        """
        for key in texts:
            if self.metadata[key]['classification']=='DERIVED_READ_ONLY':
                raise ValueError('Derived read-only field')
        self._batch_depth+=1
        try:
            for key,text in texts.items():self.edit_text(key,text)
        finally:
            self._batch_depth-=1
            if not self._batch_depth and self._batch_groups:
                groups=self._batch_groups;self._batch_groups=set();self._notify(groups)

    def edit(self,path,value,*,input_text=None):
        if self.metadata[path]['classification']=='DERIVED_READ_ONLY':raise ValueError('Derived read-only field')
        self.errors.pop(path,None)
        self.input_text.pop(path,None)
        if input_text is not None:self.input_text[path]=input_text
        put_path(self.raw,path,value)
        if self.mode=='Validation Preset':self.mode='Modified from validation preset'
        # Provenance changes once, not on every keystroke. Numerical data untouched.
        if self.mode=='Modified from validation preset':
            old=self.raw.get('provenance') or []
            marker='Modified from validation preset: user-edited common draft'
            if marker not in old:self.raw['provenance']=[*old,marker]
        if path in ('section.cla_per_degree','case_initialization.all_mach','mach'):
            schedule=self.get('case_initialization.all_mach')
            if schedule and self.get('mach')==schedule[0]:
                put_path(self.raw,'case_initialization.clalpa_first',self.get('section.cla_per_degree'))
                self.input_text.pop('case_initialization.clalpa_first',None)
        if path=='case_initialization.all_mach' and self.get('horizontal_tail') is not None:
            put_path(self.raw,'horizontal_tail_section.mach',value)
            self.input_text.pop('horizontal_tail_section.mach',None)
        self._notify({change_group(path)})

    def set_first_mach_section_slope(self, value):
        """Explicit section dataset input, not an assumed lift slope."""
        put_path(self.raw,'case_initialization.clalpa_first',value)
        if self.mode=='Validation Preset':
            self.mode='Modified from validation preset'
            self.raw['provenance']=[*(self.raw.get('provenance') or []),'Modified from validation preset: explicit first-Mach section data']
        self._notify({'wing_section','flight_mach_case'})

    def edit_first_mach_slope_text(self,text):
        key='case_initialization.clalpa_first'
        self.errors.pop(key,None)
        self.input_text[key]=text
        try:
            value=float(text) if text.strip() else None
            if value is not None and not math.isfinite(value):raise ValueError()
        except ValueError:
            value=None
            self.errors[key]='INVALID_NUMBER: explicit first-Mach section slope'
        self.set_first_mach_section_slope(value)

    def edit_text(self,path,text):
        m=self.metadata[path];kind=m.get('declared_type','');original_text=text;text=text.strip()
        try:
            if not text: value=None
            elif kind=='str':value=text
            elif kind=='bool':
                if text not in ('true','false'):raise ValueError('Select true or false explicitly')
                value=text=='true'
            elif 'tuple' in kind:
                value=json.loads(text) if text.startswith('[') else [s.strip() for s in text.split(',')]
                if not isinstance(value,list):raise ValueError('Array required')
                if 'str' in kind and any(not isinstance(v,str) or not v.strip() for v in value):
                    raise ValueError('Explicit nonempty source strings required')
                value=[str(v) if 'str' in kind else None if v is None else float(v) for v in value]
            elif kind=='int':
                value=int(text)
            else:value=float(text)
            nums=value if isinstance(value,list) else [value]
            if any(isinstance(n,(float,int)) and not math.isfinite(n) for n in nums):raise ValueError('Finite numbers required')
            self.edit(path,value,input_text=original_text)
        except (ValueError,TypeError) as exc:
            # Invalid text replaces, rather than silently retaining, the previous value.
            put_path(self.raw,path,None);self.errors[path]='INVALID_NUMBER: '+str(exc)
            self.input_text[path]=original_text
            if self.mode=='Validation Preset':self.mode='Modified from validation preset'
            self._notify({change_group(path)})

    def validate(self):
        errors=dict(self.errors);scope={};raw=deepcopy(self.raw)
        has_tail=raw.get('horizontal_tail') is not None
        schedule=get_path(raw,'case_initialization.all_mach')
        if has_tail and get_path(raw,'horizontal_tail_section.mach') is None and schedule:
            put_path(raw,'horizontal_tail_section.mach',schedule)
        if schedule and raw.get('mach')==schedule[0] and get_path(raw,'case_initialization.clalpa_first') is None:
            put_path(raw,'case_initialization.clalpa_first',get_path(raw,'section.cla_per_degree'))
        for key,m in self.metadata.items():
            if key.startswith('horizontal_tail') and not has_tail:continue
            if key.startswith('case_initialization') and not has_tail and raw.get('case_initialization') is None:continue
            if m['classification']=='REQUIRED_USER_INPUT' and get_path(raw,key) in (None,'',[]):
                errors.setdefault(key,'MISSING: '+m['label_ja'])
            if 'tuple[str' in m.get('declared_type',''):
                value=get_path(raw,key)
                if isinstance(value,(list,tuple)) and any(not isinstance(v,str) or not v.strip() for v in value):
                    errors.setdefault(key,'MISSING: explicit nonempty source strings required')
        if has_tail:
            machs=get_path(raw,'horizontal_tail_section.mach')
            slopes=get_path(raw,'horizontal_tail_section.clalpa')
            if isinstance(machs,(tuple,list)) and isinstance(slopes,(tuple,list)):
                selected=raw.get('mach')
                if selected not in machs:
                    errors.setdefault('horizontal_tail_section.clalpa','MISSING: section slope for selected Mach')
                else:
                    index=machs.index(selected)
                    if index>=len(slopes) or slopes[index] is None:
                        errors.setdefault('horizontal_tail_section.clalpa','MISSING: section slope for selected Mach')
        for prefix in ('section','horizontal_tail_section'):
            if prefix.startswith('horizontal') and not has_tail:continue
            if get_path(raw,prefix+'.swafp_deg') is None:
                for key in ('cli','alphai_deg'):
                    if get_path(raw,prefix+'.'+key) is None: errors.setdefault(prefix+'.'+key,'MISSING: zero-lift angle OR complete CLI / ALPHAI required')
        present=tuple(get_path(raw,'body.'+k) is not None for k in ('r','s','p'))
        if present not in ((True,False,False),(False,True,False),(True,True,True)):
            errors.setdefault('body.r','MISSING: choose R-only, S-only, or explicit R/S/P')
        expected={'R_ONLY':(True,False,False),'S_ONLY':(False,True,False),'R_S_P_EXPLICIT':(True,True,True)}.get(self.body_mode)
        if expected is None or present!=expected:
            errors.setdefault('body.r','MISSING: raw station columns must match the explicitly selected body input mode')
        if raw.get('roughness_mode')=='explicit' and raw.get('roughness') is None:errors.setdefault('roughness','MISSING: explicit roughness')
        for prefix in ('section','horizontal_tail_section') if has_tail else ('section',):
            if 'arcl' not in (raw.get(prefix) or {}):
                errors.setdefault(prefix+'.arcl','MISSING: explicit ARCL value or documented-default choice')
        for key in ('reference.sref','reference.cbarr','unit_reynolds'):
            value=get_path(raw,key)
            if isinstance(value,(float,int)) and value<=0:errors[key]='INVALID_INPUT: must be positive'
        for key,m in self.metadata.items():
            value=get_path(raw,key)
            for number in value if isinstance(value,(list,tuple)) else [value]:
                if isinstance(number,(int,float)) and not math.isfinite(number):
                    errors[key]='INVALID_NUMBER: finite value required'
        if has_tail and get_path(raw,'case_initialization.clalpa_first') is None:
            errors.setdefault('case_initialization.clalpa_first','MISSING: explicit section slope at first case Mach')
        # No implicit case defaults in a newly typed manual aircraft.
        if has_tail:
            for key in ('stmach','tsmach'):
                if get_path(raw,'case_initialization.'+key) is None:
                    errors.setdefault('case_initialization.'+key,'MISSING: enter case boundary or explicitly choose documented defaults')
        for key in ('alpha_deg','body.x'):
            vals=get_path(raw,key)
            if vals is not None:
                if key=='body.x' and isinstance(vals,(tuple,list)) and any(v is None for v in vals):
                    errors[key]='MISSING: complete station coordinates';continue
                try:
                    if not vals or any(not math.isfinite(float(v)) for v in vals) or any(a>=b for a,b in zip(vals,vals[1:])):
                        raise ValueError()
                except (TypeError,ValueError):
                    errors[key]='INVALID_INPUT: finite, distinct, strictly increasing stations/angles required'
        for key in ('body.r','body.s','body.p'):
            vals=get_path(raw,key)
            if isinstance(vals,(tuple,list)) and any(v is None for v in vals):
                errors[key]='MISSING: complete raw station column'
        for prefix in ('wing','horizontal_tail.planform'):
            if prefix.startswith('horizontal') and not has_tail:continue
            for field in ('root_chord','semispan','exposed_semispan'):
                n=get_path(raw,prefix+'.'+field)
                if isinstance(n,(int,float)) and n<=0:errors[prefix+'.'+field]='INVALID_GEOMETRY: must be positive'
            tip=get_path(raw,prefix+'.tip_chord')
            if isinstance(tip,(float,int)) and tip<0:errors[prefix+'.tip_chord']='INVALID_GEOMETRY: must be nonnegative'
            span=get_path(raw,prefix+'.semispan');exposed=get_path(raw,prefix+'.exposed_semispan')
            if isinstance(span,(int,float)) and isinstance(exposed,(int,float)) and exposed>span:errors[prefix+'.exposed_semispan']='INVALID_GEOMETRY: exceeds total semispan'
        if errors:
            invalid=any(not v.startswith('MISSING:') for v in errors.values())
            return DraftValidation(InputState.INVALID if invalid else InputState.INCOMPLETE,errors,scope)
        # Every optional nullable input remains None; no validation-preset lookup.
        for key,m in self.metadata.items():
            if key.startswith('derived.') or key.startswith('horizontal_tail') and not has_tail:continue
            if key.startswith('case_initialization') and raw.get('case_initialization') is None:continue
            if 'None' in m.get('declared_type','') and get_path(raw,key) is None:put_path(raw,key,None)
        for key in ('method','ellip'):
            if get_path(raw,'body.'+key)!=1:scope['body.'+key]='METHOD_OUTSIDE_VALIDATED_SCOPE: traditional METHOD1 / ELLIP1 required'
        for key in ('twist_deg','dihedral_deg'):
            if has_tail and get_path(raw,'horizontal_tail.planform.'+key)!=0:scope['horizontal_tail.planform.'+key]='METHOD_OUTSIDE_VALIDATED_SCOPE: current tail adapter requires zero'
        if raw.get('mach',0)>.6:scope['mach']='METHOD_OUTSIDE_VALIDATED_SCOPE: reviewed Mach 0..0.6'
        if scope:return DraftValidation(InputState.VALID,{},scope)
        try:
            config=resolve_aircraft(raw_input_from_dict(raw))
        except (ValueError,TypeError,KeyError) as exc:
            message=str(exc)
            # Production validation remains authoritative; map errors to input groups.
            key='alpha_deg' if 'alpha' in message.lower() else 'body.x' if 'station' in message.lower() else 'configuration'
            return DraftValidation(InputState.INVALID,{key:'INVALID_INPUT: '+message},scope)
        case=config.raw.case_initialization
        if has_tail and case is not None and case.transn and case.clamo is None:
            return DraftValidation(InputState.INCOMPLETE,
                {'case_initialization.clamo':'MISSING: complete case selects TRANSN; explicit low-speed section slope required'},scope)
        return DraftValidation(InputState.READY,{},scope,config)

    def publish(self):
        result=self.validate()
        if result.state!=InputState.READY:raise ValueError('Draft is not CALCULATION_READY')
        return result.configuration
