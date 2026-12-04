"""Pure, partial-draft geometric display model. Never a calculation input.

Coordinates are metres in the *raw common datum*: +X aft, +Z up. No CONV
nose shift is applied. Wing span is the planform projection; surfaces are
zero-thickness straight-taper reference planes, not inferred airfoil solids.
"""
from dataclasses import dataclass
import math
from .aircraft_configuration import RawBodyGeometry, resolved_body_arrays
from .aircraft_draft import get_path
from .geometry import straight_tapered_geometry
from .models import Wing,HorizontalTail
from .units import length_to_m

Point=tuple[float,float,float]
SOURCES=(
    'Digital DATCOM Volume I Fig5: physical PDF41 / printed33 (SYNTHS +X aft, +Z up, theoretical apex, incidence)',
    'Digital DATCOM Volume I Fig7: physical PDF44 / printed37 (span, exposed span, chord, sweep reference, dihedral, twist)',
    'Existing straight_tapered_geometry / WTGEOM; existing resolved_body_arrays / INPUTB',
    'docs/COORDINATE_CONVENTIONS.md; docs/AIRCRAFT_CONFIGURATION.md',
)


@dataclass(frozen=True)
class PreviewPath:
    component: str
    role: str
    points: tuple[Point,...]
    closed: bool=False
    dashed: bool=False


@dataclass(frozen=True)
class PreviewComponent:
    key: str
    label: str
    status: str
    reasons: tuple[str,...]
    notes: tuple[str,...]=()
    metrics: tuple[tuple[str,float,str],...]=()
    input_fields: tuple[str,...]=()


@dataclass(frozen=True)
class AircraftPreview:
    draft_id: str
    revision: int
    datum: str
    paths: tuple[PreviewPath,...]
    components: tuple[PreviewComponent,...]
    cg: Point|None
    notes: tuple[str,...]
    sources: tuple[str,...]=SOURCES
    units: str='m'
    purpose: str='GEOMETRY_PREVIEW_ONLY_NOT_AERODYNAMIC_RESULT'

    @property
    def state(self):
        ready=sum(c.status=='DRAWN' for c in self.components if c.key!='cg')
        failed=any(c.status in ('INCOMPLETE','INVALID','UNSUPPORTED') for c in self.components if c.key!='cg')
        return 'NO_GEOMETRY' if not ready else 'PARTIAL' if failed else 'GEOMETRY_DRAWN'


class MissingGeometry(ValueError):pass
class UnsupportedGeometry(ValueError):pass


def body_contours(body, mode):
    """Return station X, physical half-width and lower/upper Z in input units."""
    if 'nx' not in body:
        legacy = RawBodyGeometry(**{k:body.get(k) for k in ('x','r','s','p','method','ellip')})
        if legacy.mode != mode:
            raise ValueError('胴体の入力方式とraw列が一致しません')
        widths, _, _ = resolved_body_arrays(legacy)
        return legacy.x, widths, [-w for w in widths], widths

    count = body['nx']
    ratio = body['ellip']
    if count not in range(2, 21) or not math.isfinite(ratio) or ratio <= 0:
        raise ValueError('NX は2～20、ELLIP は正の有限値を指定してください')
    for key in ('x','r','s','p','zu','zl'):
        vals = body.get(key)
        if vals is None:
            continue
        if len(vals) != count or any(v is None or not math.isfinite(v) for v in vals):
            raise MissingGeometry(f'{key.upper()} は NX 個の有限な値が必要です')
        if key in ('r','s','p') and min(vals) < 0:
            raise ValueError(key.upper()+' は0以上を指定してください')
    xs = body['x']
    if any(x1 >= x2 for x1,x2 in zip(xs, xs[1:])):
        raise ValueError('胴体の X は昇順に入力してください')
    lo, hi = body.get('zl'), body.get('zu')
    if (lo is None) != (hi is None):
        raise MissingGeometry('上面 ZU と下面 ZL を両方入力してください')
    if lo is not None and any(a > b for a,b in zip(lo,hi)):
        raise ValueError('各断面で上面 ZU ≧ 下面 ZL が必要です')
    widths = body.get('r')
    if widths is None:
        if lo is None:
            widths = [math.sqrt(area / math.pi / ratio) for area in body['s']]
        else:
            widths = []
            for area, bottom, top in zip(body['s'], lo, hi):
                half_height = (top - bottom) / 2
                if half_height == 0 and area > 0:
                    raise ValueError('高さ0の断面に正の面積 S は指定できません')
                widths.append(area / math.pi / half_height if half_height else 0.)
    if hi is None:
        hi = [w * ratio for w in widths]
        lo = [-h for h in hi]
    return xs, widths, lo, hi


def build_aircraft_preview(raw, *, errors=None, body_mode=None, draft_id='', revision=0):
    """Draw each independently complete component, even with missing air data.

    No fallback preset, no cached old coordinates, no guessed placement or units.
    errors is the draft parser's errors dict, not method-applicability errors.
    """
    errors=errors or {};paths=[];components=[];cg=None
    def value(key):
        if key in errors:raise ValueError(f'{key}: 入力が数値として確定していません')
        v=get_path(raw,key)
        if v is None:raise MissingGeometry(key+' が未入力')
        if isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v):
            raise ValueError(key+' は有限の数値が必要です')
        return float(v)
    def scale():
        unit=raw.get('length_unit')
        if unit not in ('m','ft'):raise MissingGeometry('length_unit: m または ft を選択してください')
        return length_to_m(1,unit)
    def failed(key,label,exc,fields):
        state='INCOMPLETE' if isinstance(exc,MissingGeometry) else 'UNSUPPORTED' if isinstance(exc,UnsupportedGeometry) else 'INVALID'
        components.append(PreviewComponent(key,label,state,(str(exc),),input_fields=tuple(fields)))

    fields=('body.x','body.r','body.s','body.p','body.zu','body.zl','body.method','body.ellip','length_unit')
    try:
        factor=scale();braw=raw.get('body') or {}
        for key in fields:
            if key in errors:raise ValueError(key+': 入力が確定していません')
        for key in ('x','method','ellip'):
            if braw.get(key) is None:raise MissingGeometry('body.'+key+' が未入力')
        if body_mode not in ('R_ONLY','S_ONLY','R_S_P_EXPLICIT'):raise MissingGeometry('胴体の入力方式を選択してください')
        selected={'R_ONLY':('r',),'S_ONLY':('s',),'R_S_P_EXPLICIT':('r','s','p')}[body_mode]
        for key in ('x',*selected):
            if braw.get(key) is None or any(v is None for v in braw[key]):raise MissingGeometry('body.'+key+' の全断面を入力してください')
        x,r,lower,upper = [tuple(v*factor for v in col) for col in body_contours(braw,body_mode)]
        if not all(math.isfinite(v) for v in (*x,*r,*lower,*upper,x[-1]-x[0],2*max(r),max(upper)-min(lower))):
            raise ValueError('胴体描画寸法が有限範囲を超えています')
        # Straight station-to-station outlines, no aerodynamic resampling/spline.
        centers = [low/2+high/2 for low, high in zip(lower,upper)]
        edge = tuple(zip(x,r,centers))
        paths.append(PreviewPath('body','top_outline',edge+tuple((a,-w,c) for a,w,c in reversed(edge)),True))
        paths.append(PreviewPath('body','side_outline',tuple((a,0.,z) for a,z in zip(x,upper))+tuple((a,0.,z) for a,z in zip(reversed(x),reversed(lower))),True))
        for a,w,low,high,c in zip(x,r,lower,upper,centers):
            h = (high-low)/2
            ring=tuple((a,w*math.cos(2*math.pi*j/64),c+h*math.sin(2*math.pi*j/64)) for j in range(64))
            paths.append(PreviewPath('body','station_ring',ring,True))
            paths.append(PreviewPath('body','station_top',((a,-w,c),(a,w,c)),dashed=True))
            paths.append(PreviewPath('body','station_side',((a,0.,low),(a,0.,high)),dashed=True))
        notes=['各断面を楕円で近似し、断面間を直線で接続します。']
        if braw.get('zu') is not None: notes.append('上端・下端は ZU/ZL の入力座標です。')
        if body_mode=='R_S_P_EXPLICIT': notes.append('輪郭幅には R を使用します。面積・周長だけでは断面輪郭は一意に決まりません。')
        components.append(PreviewComponent('body','胴体','DRAWN',(),tuple(notes),
            (('胴体長',x[-1]-x[0],'m'),('最大幅（輪郭）',2*max(r),'m'),('最大断面高さ',max(b-a for a,b in zip(lower,upper)),'m'),('断面数',len(x),'stations')),fields))
    except (ValueError,TypeError,OverflowError,ZeroDivisionError) as exc:failed('body','胴体',exc,fields)

    for key,label,prefix,xkey,zkey,ikey,kind in (
        ('wing','主翼','wing','reference.xw','reference.zw','reference.aliw_deg',Wing),
        ('tail','水平尾翼','horizontal_tail.planform','horizontal_tail.xh','horizontal_tail.zh','horizontal_tail.alih_deg',HorizontalTail)):
        fields=tuple(prefix+'.'+k for k in ('root_chord','tip_chord','semispan','exposed_semispan','sweep_deg','sweep_chord_fraction','twist_deg','dihedral_deg'))+(xkey,zkey,ikey,'length_unit')
        if key=='tail' and raw.get('horizontal_tail') is None:
            components.append(PreviewComponent(key,label,'NOT_ENABLED',('水平尾翼を有効にしていません',),input_fields=fields));continue
        try:
            f=scale();p={k:value(prefix+'.'+k) for k in ('root_chord','tip_chord','semispan','exposed_semispan','sweep_deg','sweep_chord_fraction','twist_deg','dihedral_deg')}
            incidence=value(ikey);xx=value(xkey)*f;zz=value(zkey)*f
            for name,angle in (('後退角',p['sweep_deg']),('取付角',incidence),('上反角',p['dihedral_deg'])):
                if abs(angle)>=90:raise UnsupportedGeometry(name+' の絶対値90度以上は簡易図の範囲外です')
            surface=kind(name=label,root_chord_m=p['root_chord']*f,tip_chord_m=p['tip_chord']*f,
                semispan_m=p['semispan']*f,exposed_semispan_m=p['exposed_semispan']*f,
                sweep_rad=math.radians(p['sweep_deg']),sweep_chord_fraction=p['sweep_chord_fraction'],
                incidence_rad=math.radians(incidence),twist_rad=math.radians(p['twist_deg']),
                dihedral_rad=math.radians(p['dihedral_deg']),x_station_m=xx,z_station_m=zz)
            geom=straight_tapered_geometry(surface)
            if any(r.value is None for r in geom.values()):raise UnsupportedGeometry(geom['theoretical_area'].reason)
            cr,ct,s,se=surface.root_chord_m,surface.tip_chord_m,surface.semispan_m,surface.exposed_semispan_m
            tanle=math.tan(surface.sweep_rad)+surface.sweep_chord_fraction*(cr-ct)/s
            gap=s-se;ci=math.cos(surface.incidence_rad);si=math.sin(surface.incidence_rad)
            # Display reference plane: straight projected leading edge, incidence
            # about theoretical apex, constant dihedral continued to centreline.
            # Twist pivot/distribution and actual airfoil are not inferred.
            def point(y,chord_fraction):
                chord=cr+(ct-cr)*abs(y)/s
                distance=abs(y)*tanle+chord_fraction*chord
                return (xx+distance*ci,y,zz+abs(y)*math.tan(surface.dihedral_rad)-distance*si)
            newpaths=[]
            for side in (-1,1):
                newpaths.append(PreviewPath(key,'exposed_panel',tuple(point(y,c) for y,c in ((side*gap,0),(side*s,0),(side*s,1),(side*gap,1))),True))
                if gap>0:newpaths.append(PreviewPath(key,'theoretical_inboard',tuple(point(y,c) for y,c in ((0,0),(side*gap,0),(side*gap,1),(0,1))),True,True))
                newpaths.append(PreviewPath(key,'quarter_chord',(point(0,.25),point(side*s,.25)),dashed=True))
            if not all(math.isfinite(v) for path in newpaths for pt in path.points for v in pt):raise ValueError('描画座標が有限範囲を超えています')
            paths.extend(newpaths)
            notes=['厚さゼロの基準面。上反角は理論中心線から一定、胴体内の理論延長は破線です。',
                   f'取付角 {incidence:g}° / 上反角 {p["dihedral_deg"]:g}° / ねじり {p["twist_deg"]:g}°（ねじり形状は未描画）。']
            metrics=(('全幅',2*s,'m'),('翼根弦長',cr,'m'),('翼端弦長',ct,'m'),
                ('平面形面積',geom['theoretical_area'].value,'m²'),('MAC',geom['theoretical_mac'].value,'m'),('X（理論翼根前縁）',xx,'m'),('Z',zz,'m'))
            components.append(PreviewComponent(key,label,'DRAWN',(),tuple(notes),metrics,fields))
        except (ValueError,TypeError,OverflowError,ZeroDivisionError) as exc:failed(key,label,exc,fields)

    fields=('reference.xcg','reference.zcg','length_unit')
    try:
        f=scale();cg=(value(fields[0])*f,0.,value(fields[1])*f)
        components.append(PreviewComponent('cg','CG / モーメント基準点','DRAWN',(),
            ('横位置は現行の対称機体モデルの中心線です。',),input_fields=fields))
    except (ValueError,TypeError,OverflowError) as exc:failed('cg','CG / モーメント基準点',exc,fields)
    # Catch nonfinite coordinates before they can reach a graphics backend.
    bad={path.component for path in paths if any(not math.isfinite(v) for pt in path.points for v in pt)}
    if bad:
        paths=[p for p in paths if p.component not in bad]
        components=[PreviewComponent(c.key,c.label,'INVALID',('描画座標が有限範囲を超えています',),input_fields=c.input_fields) if c.key in bad else c for c in components]
    return AircraftPreview(draft_id,revision,str(raw.get('datum') or '共通原点の名称は未入力'),tuple(paths),tuple(components),cg,
        ('図が描けることと空力計算が可能なことは別です。現在の入力から毎回描き直します。',
         '原入力の共通原点を使用：Xは後方正、Zは上方正。長さはm表示。',
         '翼厚・翼型キャンバー・ねじり形状・垂直尾翼・脚・プロペラ等は未描画。飛行迎角で機体を回転しません。'))


def project_point(point,view):
    x,y,z=point
    return {'top':(y,-x),'side':(x,z),'front':(-y,z)}[view]


def projected_paths(model,view):
    """Orthographic projections; vertical display coordinates increase upward."""
    for path in model.paths:
        if path.component=='body':
            allowed={'top':('top_outline','station_top'),'side':('side_outline','station_side'),'front':('station_ring',)}[view]
            if path.role not in allowed:continue
        yield path,tuple(project_point(point,view) for point in path.points)
