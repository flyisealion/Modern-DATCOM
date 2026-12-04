"""Right-half polygon sections, in deck units, mirrored about the Y=0 plane."""
from dataclasses import replace
import json
from math import cos, hypot, isfinite, pi, sin
import re

from .native_numeric import real_literal

MARKER = "!MD-BODY-SECTIONS-V1 "
RECORD = re.compile("^"+re.escape(MARKER)+r"([^\r\n]*)(?:\r?\n|$)", re.MULTILINE)
DIMENSIONS = ("R","S","P","ZU","ZL")


def measures(points):
    if not 3 <= len(points) <= 64 or any(len(p)!=2 or not all(isfinite(v) for v in p) for p in points):
        raise ValueError("輪郭は有限の座標を持つ3～64点で指定してください。")
    if points[0][0]!=0 or points[-1][0]!=0 or any(y<=0 for y,z in points[1:-1]):
        raise ValueError("上端・下端は中心線上、途中の点は右半断面の内側（Y > 0）に置いてください。")
    area = perimeter = 0.
    for i, ((y,z),(v,h)) in enumerate(zip(points,points[1:])):
        if h>z or (y==v and z==h):
            raise ValueError("上から下へ点を並べ、隣り合う点の重なりを解消してください。")
        if i and points[i-1][1]==z==h and (y-points[i-1][0])*(v-y)<0:
            raise ValueError("水平な辺が折り返して重なっています。")
        area += (y+v)*(z-h)
        perimeter += 2*hypot(v-y,h-z)
    if not isfinite(area) or not isfinite(perimeter) or area<=0:
        raise ValueError("輪郭が囲む断面積には正の有限値が必要です。")
    return dict(R=max(y for y,z in points), S=area, P=perimeter, ZU=points[0][1], ZL=points[-1][1])


def ellipse(width, high, low, segments=16):
    mid, height = (high+low)/2,(high-low)/2
    return [(0.,high), *((width*sin(pi*i/segments),mid+height*cos(pi*i/segments))
                         for i in range(1,segments)), (0.,low)]


def rounded_floor(width, high, low):
    """Flat roof/floor with quarter-ellipse corners; every sampled vertex is editable."""
    rx,rz = width*.28,(high-low)*.16
    points = [(0.,high)]
    for center, start in ((high-rz,pi/2),(low+rz,0.)):
        for i in range(5):
            a = start-pi*i/8
            points.append((width-rx+rx*cos(a), center+rz*sin(a)))
    points.append((0.,low))
    return points


def parse_records(block):
    matches = list(RECORD.finditer(block))
    if not matches:
        return {}, ""
    try:
        if len(matches)!=1:
            raise ValueError
        entries = json.loads(matches[0][1])
        if not isinstance(entries,list) or len(entries)>20:
            raise ValueError
        profiles = {}
        for x,raw in entries:
            if not isinstance(raw,list) or len(raw)>64 or not isfinite(x) or x in profiles:
                raise ValueError
            points = tuple((float(y),float(z)) for y,z in raw)
            measures(points)
            profiles[x]=points
        return profiles, ""
    except (ValueError, TypeError, OverflowError, RecursionError):
        return {}, "保存された断面輪郭の座標を読み取れません。"


def active_profiles(case):
    columns = {k:case.vector("BODY",k) for k in ("X",*DIMENSIONS)}
    active = {}
    for x,points in case.body_profiles.items():
        try:
            i = columns["X"].index(x)
            if i>=case.scalar("BODY","NX"):
                continue
            if all(real_literal(columns[k][i])==real_literal(v) for k,v in measures(points).items()):
                active[x]=points
        except (ValueError,TypeError,IndexError,OverflowError):
            continue
    return active


def recording(profiles):
    return MARKER+json.dumps(sorted(profiles.items()),separators=(",",":"),allow_nan=False)+"\n" if profiles else ""


def sample(points,t):
    n=len(points)-1
    k=min(int(t*n),n-1)
    a,b=points[k:k+2]
    u=t*n-k
    return tuple((1-u)*x+u*y for x,y in zip(a,b))


def draw_profiles(model,case,factor):
    active=active_profiles(case)
    if not active:
        return model
    xs=case.vector("BODY","X")
    rings=[p for p in model.paths if p.role=="station_ring"]
    sections=[]
    for x,ring in zip(xs,rings):
        if x in active:
            sections.append([(y*factor,z*factor) for y,z in active[x]])
        else:
            ys,zs=zip(*[(p[1],p[2]) for p in ring.points])
            sections.append(ellipse(max(ys),max(zs),min(zs),32))
    # Shared vertex order preserves every authored corner when lofting neighbouring sections.
    knots=sorted({i/(len(s)-1) for s in sections for i in range(len(s))})
    paths=[]
    it=iter(sections)
    for path in model.paths:
        if path.role=="station_ring":
            section=next(it)
            half=[sample(section,t) for t in knots]
            x=path.points[0][0]
            ring=[(x,y,z) for y,z in half]+[(x,-y,z) for y,z in reversed(half[1:-1])]
            path=replace(path,points=tuple(ring))
        paths.append(path)
    components=tuple(replace(c,notes=("指定した断面は入力輪郭を左右対称に表示。他の断面は楕円表示です。",))
                     if c.key=="body" and c.status=="DRAWN" else c for c in model.components)
    return replace(model,paths=tuple(paths),components=components)
