"""Optional landing pull-up equilibrium, booklet A-② pp.57–61 and A-③ pp.69–71."""
from dataclasses import asdict, dataclass, field
from math import isfinite

METHOD = "booklet-a2-landing-flare"
GIVEN = "landing_angles"
HEIGHTS = "ground_effect"
MANUAL = "documented_limit"

# Example aircraft only. The original reports wing CLmax as the value used in its calculation.
PAPER_LANDING = dict(arm=3.328, ac=25., clmax=1.98, cmac=-.18, qratio=.85, ah=.057,
    tau=.85, ih=0., up_stop=-35., min_cg=15., max_cg=30., alpha=26., epsilon=4.6,
    aw=.064, alpha0=-4.8, deps_dcl=6.67, wing_height=1.58, tail_height=.700, wake_width=5.45)


@dataclass(frozen=True)
class LandingCondition:
    mode: str
    source: str
    confirmed: bool
    values: dict


@dataclass
class FlareResult:
    method: str = METHOD
    pages: str = "別紙A-② pp.57–61、A-③ pp.69–71"
    convention: str = "後縁上げは負、角度 deg、後方正、位置 % MAC、距離 m"
    forward: float | None = None
    reason: str = ""
    trace: dict = field(default_factory=dict)
    curve: list = field(default_factory=list)

    def record(self):
        return asdict(self)


def landing_forward(geometry, landing):
    """Solve the signed elevator limit on the supplied CG interval, with positive tail arm."""
    v = landing.values
    r = FlareResult()
    r.trace.update(mode=landing.mode, source=landing.source, confirmed=landing.confirmed,
                   geometry={k:geometry.get(k) for k in ("mac","sw","sh")}, landing_inputs=dict(v))
    def reject(message):
        r.reason=message
        return r
    if landing.mode not in (GIVEN,HEIGHTS):
        return reject("着陸条件の指定方法を選択してください。")
    if not landing.source.strip() or not landing.confirmed:
        return reject("着陸形態と出典を記入し、使用する舵角・尾翼特性の有効性を確認してください。")
    keys=("arm","ac","clmax","cmac","qratio","ah","tau","ih","up_stop","min_cg","max_cg")
    keys+=("alpha","epsilon") if landing.mode==GIVEN else (
        "aw","alpha0","deps_dcl","wing_height","tail_height","wake_width")
    missing=[k for mapping,names in ((geometry,("mac","sw","sh")),(v,keys)) for k in names
             if not isinstance(mapping.get(k),(int,float)) or isinstance(mapping[k],bool) or not isfinite(mapping[k])]
    if missing:
        r.trace["missing_inputs"]=missing
        return reject("着陸計算の寸法または選択した方式の入力値が不足しています。")
    mac,sw,sh=(geometry[k] for k in ("mac","sw","sh"))
    if min(mac,sw,sh,v["arm"],v["clmax"],v["qratio"],v["ah"])<=0 or not 0<v["tau"]<=1:
        return reject("寸法、最大揚力係数、動圧比、尾翼傾斜は正値、舵効きは 0 超 1 以下が必要です。")
    if v["up_stop"]>=0:
        return reject("有効上げ舵限界には、昇降舵後縁上げを負の角度で入力してください。")
    L=v["arm"]/mac
    start,end=v["min_cg"]/100,v["max_cg"]/100
    if not start<end<L or not isfinite(L):
        return reject("検討区間を前方から後方へ指定し、尾翼空力中心より前に収めてください。")
    if landing.mode==HEIGHTS:
        w,hh,hw=v["wake_width"],v["tail_height"],v["wing_height"]
        if min(hw,hh,w,v["aw"])<=0 or v["deps_dcl"]<0:
            return reject("地上高・有効後流幅・主翼傾斜には正値、自由大気の吹き下ろし勾配には非負値が必要です。")
        # p.57: remaining fraction 1 - Δε/ε. Scale lengths before squaring.
        scale=max(w,hh,hw)
        w,hh,hw=w/scale,hh/scale,hw/scale
        retained=16*hw*hh/(w*w+4*(hw+hh)**2)
        alpha=v["clmax"]/v["aw"]+v["alpha0"]
        free_downwash=v["deps_dcl"]*v["clmax"]
        if not isfinite(free_downwash):
            return reject("自由大気の吹き下ろし角が有限範囲を超えています。")
        eps=retained*free_downwash
        r.trace.update(ground_downwash_fraction=retained, free_downwash_deg=free_downwash)
    else:
        alpha,eps=v["alpha"],v["epsilon"]
    factor=v["qratio"]*(sh/sw)*v["ah"]
    effective=alpha-eps-v["ih"]
    k=factor*(effective+v["tau"]*v["up_stop"])
    cl,ac=v["clmax"],v["ac"]/100
    slope=cl+k
    if not all(map(isfinite,(alpha,eps,effective,factor,k,slope))) or factor<=0:
        return reject("無次元化した尾翼寄与を有限の正しい尺度で評価できません。")
    r.trace.update(alpha_stall_deg=alpha, ground_downwash_deg=eps, tail_angle_before_control_deg=effective,
                   arm_over_mac=L, tail_factor_per_deg=factor, lift_at_stop_on_wing_area=k,
                   moment_slope_per_mac_fraction=slope)
    if slope<=0:
        return reject("有効上げ舵端のモーメント勾配から前方限界を特定できません。")
    # Zero moment at the effective up-stop; K includes the signed elevator term.
    root=(k*L+ac*cl-v["cmac"])/slope
    if not isfinite(root):
        return reject("重心位置の解が有限値になりません。")

    def required(h):
        denominator=factor*(L-h)
        if denominator<=0 or not isfinite(denominator):
            raise ValueError
        angle=((v["cmac"]+(h-ac)*cl)/denominator-effective)/v["tau"]
        if not isfinite(angle):
            raise ValueError
        return angle

    try:
        samples=[start+(end-start)*j/10 for j in range(11)]
        samples[0],samples[-1]=start,end
        if start<=root<=end:
            samples.append(root)
        r.curve=[dict(cg_percent=100*h,elevator_deg=required(h)) for h in sorted(set(samples))]
    except (ValueError,OverflowError):
        return reject("検討区間の釣合い舵角を有限値で求められません。")
    # A root exactly at an entered endpoint may round to its neighbouring float.
    # An endpoint is accepted only if direct substitution actually reaches the stop.
    if root<start and required(start)==v["up_stop"]:
        root=start
    if root>end and required(end)==v["up_stop"]:
        root=end
    if not start<=root<=end:
        return reject("指定した重心区間に有効上げ舵限界との交点がありません。")
    r.forward=100*root
    r.trace.update(required_deg_at_limit=required(root),
                   moment_residual_at_limit=v["cmac"]+(root-ac)*cl-k*(L-root),
                   source_reference="p.60 η(h)・p.71 M=0")
    return r
