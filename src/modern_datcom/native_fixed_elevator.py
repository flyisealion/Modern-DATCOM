"""Fixed-deflection extension using nodal plain-tail increments from native OUTPT2."""
from dataclasses import dataclass
from ctypes import c_float
import math


@dataclass(frozen=True)
class ElevatorGrid:
    identity: tuple
    alpha_epsilon: tuple
    stall: float
    unused: float
    columns: tuple

    def usable(self, *values):
        return all(math.isfinite(v) and v not in (self.unused,-self.unused,2*self.unused) for v in values)


def read_grids(path):
    """M and K distinguish native Mach and altitude slots, even on a repeated Mach."""
    if not path.is_file():
        return ()
    lines = iter(path.read_text(encoding="ascii").splitlines())

    def numbers(n):
        row = tuple(float(s) for s in next(lines,"").split())
        if len(row) != n:
            raise ValueError("昇降舵の観測データの列数が不正です。")
        return row

    grids = []
    for header in lines:
        tag,*ints = header.split()
        im,ialt,dim,na,nd = map(int,ints)
        if tag!="E" or not 1<=na<=20 or not 1<=nd<=9:
            raise ValueError("昇降舵の観測データの条件数が不正です。")
        case = next(lines,"").strip()
        mach,unused,stall = numbers(3)
        xcg,zcg,cbarr,sref = numbers(4)
        alpha_epsilon = tuple(numbers(2) for _ in range(na))
        columns = []
        for _ in range(nd):
            delta,dcl,dcm,dcdmin = numbers(4)
            cdi = tuple(numbers(1)[0] for _ in range(na))
            columns.append((delta,dcl,dcm,dcdmin,cdi))
        identity = (case, im, ialt, dim, mach, xcg, zcg, cbarr, sref)
        grids.append(ElevatorGrid(identity,alpha_epsilon,stall,unused,tuple(columns)))
    return grids


def fixed_columns(force, case, grid, samples):
    schedule = case.vector("SYMFLP","DELTA")
    count = case.scalar("SYMFLP","NDELTA")
    if count != len(grid.columns) or len(schedule) < count:
        raise ValueError("入力舵角列と原版の昇降舵表を対応付けられません。")
    requested = schedule[:int(count)]
    if any(d is None or not math.isfinite(d) for d in requested) or len(set(requested))!=len(requested):
        raise ValueError("入力舵角列に欠損または重複があります。")
    angles = [p[0] for p in force.points]
    if len(grid.alpha_epsilon)<len(angles) or [p[0] for p in grid.alpha_epsilon[:len(angles)]]!=angles:
        raise ValueError("昇降舵データと全機静特性の迎角が一致しません。")
    for requested_delta, (delta, dcl, dcm, dcdmin, cdi) in zip(requested, grid.columns):
        if delta!=c_float(requested_delta).value and not (requested_delta==0 and delta==c_float(.01).value):
            raise ValueError("入力舵角と原版の内部舵角が一致しません。")
        points, valid, terms = [],[],[]
        prefix = True
        for i,(alpha, cm, cn) in enumerate(force.points):
            evidence = dict(alpha=alpha, clean_cm=cm if samples[i] else None,
                            clean_final_cn=cn if samples[i] else None)
            if requested_delta==0:
                # MAIN05 appends neutral and uses a small internal angle for a requested 0.
                # HEADR already supplies the actual undeflected whole-aircraft forces.
                points.append((alpha,cm,cn))
                valid.append(samples[i])
                evidence["source"]="HEADR undeflected whole-aircraft static table"
            else:
                eps = grid.alpha_epsilon[i][1]
                prefix = prefix and grid.usable(eps,grid.stall) and alpha-eps<=grid.stall
                ok = samples[i] and prefix and grid.usable(dcm,dcl,dcdmin,cdi[i])
                if not prefix:
                    evidence["unavailable"]="原版の有効尾翼迎角または最大揚力時の尾翼迎角が欠損、もしくは上限を超えました。"
                elif not ok:
                    evidence["unavailable"]="この迎角で全機 CM・CN または原版の操舵増分が欠損しています。"
                evidence.update(delta_cm=dcm if grid.usable(dcm) else None,
                    delta_cl=dcl if grid.usable(dcl) else None, delta_cdmin=dcdmin if grid.usable(dcdmin) else None,
                    delta_cdi=cdi[i] if grid.usable(cdi[i]) else None, effective_alpha=alpha-eps if grid.usable(eps) else None,
                    tail_alpha_clmax=grid.stall if grid.usable(grid.stall) else None)
                if ok:
                    radians=math.radians(alpha)
                    delta_cn=dcl*math.cos(radians)+(dcdmin+cdi[i])*math.sin(radians)
                    points.append((alpha,cm+dcm,cn+delta_cn))
                    evidence["delta_cn"]=delta_cn
                else:
                    points.append((alpha,None,None))
                valid.append(ok)
            terms.append(evidence)
        yield requested_delta, delta, tuple(points), valid, terms
