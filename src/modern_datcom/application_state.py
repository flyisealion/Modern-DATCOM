"""Application publication lifecycle. No aerodynamic equations or result retagging."""
from dataclasses import asdict, dataclass
from enum import Enum
import json
from pathlib import Path

POLICY_FILES = ('data/audits/longitudinal_v1/dependency_graph.json',
                'data/audits/gui_input/invalidation_map.json')


class InputState(str, Enum):
    INCOMPLETE = 'INPUT_INCOMPLETE'
    INVALID = 'INPUT_INVALID'
    VALID = 'INPUT_VALID'
    READY = 'CALCULATION_READY'


class ResultState(str, Enum):
    NONE = 'NO_RESULT'
    CURRENT = 'RESULT_CURRENT'
    STALE = 'RESULT_STALE'
    UNAVAILABLE = 'RESULT_NOT_AVAILABLE'
    FAILED = 'CALCULATION_FAILED'


@dataclass
class Publication:
    state: ResultState = ResultState.NONE
    payload: object = None
    origin_configuration_id: str | None = None
    current_view_configuration_id: str | None = None
    reason: str = 'Not calculated'


def changed_groups(old, new):
    """Raw field -> audited change group, not a second aerodynamic dependency graph."""
    if old is None or new is None:
        return {'general_reference'}
    a,b=asdict(old.raw),asdict(new.raw)
    groups=set()
    for key in a.keys() | b.keys():
        if a.get(key)==b.get(key):continue
        if key=='provenance':continue  # identity changes, not a numerical dependency
        if key=='horizontal_tail' and a[key] is not None and b[key] is not None:
            groups.add('ht_position' if all(a[key][k]==b[key][k] for k in ('planform','alih_deg')) else 'ht_planform')
        else:
            groups.add({'wing':'wing_geometry','body':'body_geometry','section':'wing_section',
                'horizontal_tail':'ht_planform','horizontal_tail_section':'ht_section',
                'case_initialization':'flight_mach_case','mach':'flight_mach_case',
                'alpha_deg':'flight_schedule','unit_reynolds':'reynolds_roughness',
                'reynolds_unit':'reynolds_roughness','roughness':'reynolds_roughness',
                'roughness_mode':'reynolds_roughness','roughness_unit':'reynolds_roughness'}.get(key,'general_reference'))
    return groups


def result_values(payload):
    """Walk public result containers only, never the potentially large trace graph."""
    seen=set()
    def walk(obj):
        if obj is None or id(obj) in seen:return
        seen.add(id(obj))
        if hasattr(obj,'value') and hasattr(obj,'trace'):
            yield obj
            return
        if isinstance(obj,(list,tuple)):
            for item in obj:yield from walk(item)
        else:
            for name in ('results','result','points','cl','local_cla','epsilon','gradient',
                         'gradient_results','cm0_result','ac_result','cn_results','ca_results'):
                yield from walk(getattr(obj,name,None))
    return tuple(walk(payload))


class ResultLifecycle:
    def __init__(self, root):
        graph,policy=[json.loads((Path(root)/p).read_text(encoding='utf8')) for p in POLICY_FILES]
        self.nodes={n['id'] for n in graph['nodes']}
        self.edges=tuple((e['producer'],e['consumer']) for e in graph['edges'])
        # New methods extend the audited graph in their own runtime registry;
        # historical audit artifacts and GUI dependency code remain unchanged.
        additions=[]
        for path in sorted((Path(root)/'data/method_registry').glob('*.json')):
            extension=json.loads(path.read_text(encoding='utf8')).get('lifecycle')
            if extension:
                node=extension['node']
                if node in self.nodes:raise ValueError('Duplicate lifecycle node: '+node)
                self.nodes.add(node)
                additions.extend((parent,node) for parent in extension['dependencies'])
        if any(parent not in self.nodes for parent,_ in additions):
            raise ValueError('Unknown lifecycle dependency')
        self.edges+=tuple(additions)
        self.groups={r['change_group']:set(r['directly_affected']) for r in policy['rules']}
        self.publications={n:Publication() for n in self.nodes}
        self.configuration=None
        self.generation=0
        self.input_state=InputState.INCOMPLETE
        self.busy=False
        self.message='No common configuration'

    def affected(self,groups):
        found=set().union(*(self.groups[g] for g in groups)) if groups else set()
        while True:
            following=found|{c for p,c in self.edges if p in found}
            if following==found:return found
            found=following

    def invalidate(self, nodes, reason):
        for node in nodes:
            p=self.publications[node]
            p.state=ResultState.STALE if p.payload is not None else ResultState.NONE
            p.current_view_configuration_id=None
            p.reason=reason

    def stage(self,configuration):
        groups=changed_groups(self.configuration,configuration)
        affected=self.affected(groups)
        self.generation+=1
        self.invalidate(affected,'Input changed; explicit recalculation required')
        self.configuration=configuration
        self.input_state=InputState.VALID
        self.busy=False
        self.message='INPUT_VALID — staged; Calculate required for stale results'
        for node,p in self.publications.items():
            if node not in affected and p.state in (ResultState.CURRENT,ResultState.UNAVAILABLE):
                # Display equivalence only. Payload origin/hash/trace stay untouched;
                # it cannot be supplied to a new-identity synthesis validator.
                p.current_view_configuration_id=configuration.configuration_id
        return affected

    def edit_draft(self, groups, input_state):
        """Invalidate on editing, before a partial draft can be resolved.

        Keep the last immutable identity solely for dependency comparison at the
        next publication. The panel removes its executable configuration.
        """
        affected=self.affected(groups)
        self.generation+=1
        self.invalidate(affected,'Draft changed; validate and explicitly recalculate')
        self.input_state=input_state
        self.busy=False
        self.message=input_state.value+' — draft edited; explicit publication required'
        return affected

    def reject(self,reason,incomplete=False):
        self.generation+=1
        self.invalidate(self.nodes,reason)
        self.configuration=None
        self.busy=False
        self.input_state=InputState.INCOMPLETE if incomplete else InputState.INVALID
        self.message=self.input_state.value+' — '+reason
        return self.nodes

    def begin(self,nodes=None):
        if self.configuration is None:raise ValueError('No accepted configuration')
        self.generation+=1
        self.invalidate(self.nodes if nodes is None else nodes,'Calculation pending; previous results are not current')
        self.busy=True
        self.input_state=InputState.READY
        self.message='CALCULATION_READY — calculation pending'
        return self.generation,self.configuration.configuration_id

    def publish(self,token,payloads):
        if not self.busy or self.configuration is None or token!=(self.generation,self.configuration.configuration_id):
            return False
        for node,payload in payloads.items():
            values=result_values(payload)
            available=any(v.value is not None for v in values)
            p=self.publications[node]
            p.payload=payload
            p.state=ResultState.CURRENT if available else ResultState.UNAVAILABLE
            p.origin_configuration_id=p.current_view_configuration_id=self.configuration.configuration_id
            p.reason='Current publication; inspect per-point applicability' if available else 'NotAvailable: missing dependency / outside method scope'
        self.busy=False
        self.message='CALCULATION_READY — current / NotAvailable per method and point'
        return True

    def failed(self,reason,nodes=None):
        self.busy=False
        for node in self.nodes if nodes is None else nodes:
            p=self.publications[node]
            p.state=ResultState.FAILED
            p.current_view_configuration_id=None
            p.reason=reason
        self.input_state=InputState.VALID
        self.message='CALCULATION_FAILED — '+reason

    def exportable(self,result):
        if self.busy or result is None:return False
        return any(p.state in (ResultState.CURRENT,ResultState.UNAVAILABLE) and
                   p.current_view_configuration_id is not None and
                   any(result is v for v in result_values(p.payload)) for p in self.publications.values())

    def snapshot(self):
        return dict(input_state=self.input_state.value,busy=self.busy,message=self.message,
            configuration_id=None if self.configuration is None else self.configuration.configuration_id,
            generation=self.generation,results={n:dict(state=p.state.value,reason=p.reason,
                origin_configuration_id=p.origin_configuration_id,current_view_configuration_id=p.current_view_configuration_id)
                for n,p in sorted(self.publications.items())})
