"""Generate and run paired low-speed AVL cases for the wing-control load increment.

DATCOM owns the full clean configuration including the body. AVL models the
change on the connected wing and empennage; the body's load increment is omitted.
Geometry coordinates use the native length unit, aft/right/up. Controls are in
degrees, trailing-edge down positive. Native sources and scope are in the registry.
"""
import math
import subprocess
import time

from .native_backend import digest
from .native_section_preview import section_coordinates

AVL_SHA256 = "443520d255408491222a8df9060bd000f78da95a68845a2f6efdbc67e203f07a"


def scalar(case, group, key, default=None):
    value = case.scalar(group, key)
    if value is None and not any(f.group==group and f.name.split("(")[0]==key for f in case.fields):
        value = default
    if value is None or not math.isfinite(value):
        raise ValueError(f"{group}.{key} の数値が必要です。")
    return value


def foil(case, letter, root, folder):
    cards = case.airfoil_cards(letter)
    if len(cards)!=1:
        raise ValueError(f"{letter} の翼型を一意に決められません。NACA翼型を指定してください。")
    code = cards[0].value[9:].strip()
    if len(code)==4 and code.isdigit():
        return ["NACA",code]
    coords=section_coordinates(root,code)
    name=f"section-{letter}.dat"
    contour=[(x,z) for x,z,_,_ in reversed(coords)]+[(x,z) for _,_,x,z in coords[1:]]
    (folder/name).write_text(code+"\n"+"".join(f"{x:.8f} {z:.8f}\n" for x,z in contour),encoding="ascii")
    return ["AFILE",name]


def geometry(case, surface, force, root, folder, mesh):
    if any(scalar(case,"SYNTHS",k,0)!=0 for k in ("PHIW","PHIH","YW","YH")):
        raise ValueError("主翼・水平尾翼の横ずれや横傾斜を含む配置は対象外です。")
    span=scalar(case,"WGPLNF","SSPN")
    lines=["Fixed controls",str(force.mach),"0 0 0",f"{force.sref} {force.cbarr} {2*span}",
           f"{force.xcg} 0 {force.zcg}"]
    for letter,tag in (("W","WG"),("H","HT"),("V","VT")):
        group=tag+"PLNF"
        if scalar(case,group,"TYPE",1)!=1 or any(scalar(case,group,k,0)!=0 for k in ("SSPNOP","SSPNDD","DHDADO")):
            raise ValueError("一段の直線テーパー翼に対応しています。")
        if any(f.group==tag+"SCHR" for f in case.fields):
            raise ValueError("NACA翼型と独立断面データの組合せは対象外です。")
        span=scalar(case,group,"SSPN")
        cr,ct=(scalar(case,group,k) for k in ("CHRDR","CHRDTP"))
        station=scalar(case,group,"CHSTAT",0)
        sweep=scalar(case,group,"SAVSI",0)
        dihedral=scalar(case,group,"DHDADI",0)
        if min(cr,ct,span)<=0 or not 0<=station<=1 or max(abs(sweep),abs(dihedral))>=90:
            raise ValueError("翼弦・半幅・後退角・上反角を確認してください。")
        x=scalar(case,"SYNTHS","X"+letter)
        z=scalar(case,"SYNTHS","Z"+letter,0)
        inc=scalar(case,"SYNTHS","ALI"+letter,0) if letter!="V" else 0.
        twist=scalar(case,group,"TWISTA",0)
        le_slope=math.tan(math.radians(sweep))+station*(cr-ct)/span
        sections=sorted({0.,span,surface.inner,surface.outer}) if letter=="W" else [0.,span]
        lines+=["SURFACE",letter,f"{mesh[0]} 1.0"]
        if letter!="V":
            lines+=["YDUPLICATE","0"]
        else:
            up=next((f.value.upper().strip(".") for f in case.fields if f.group=="SYNTHS" and f.name=="VERTUP"),"TRUE")
            if up not in ("TRUE","T") or dihedral or scalar(case,"SYNTHS","YV",0) or scalar(case,"SYNTHS","PHIV",0):
                raise ValueError("中央・直立の垂直尾翼に対応しています。")
        airfoil=foil(case,letter,root,folder)
        for i,y in enumerate(sections):
            chord=cr+(ct-cr)*y/span
            ys,zs=(0,z+y) if letter=="V" else (y,z+y*math.tan(math.radians(dihedral)))
            nspan=max(2,math.ceil(mesh[1]*(sections[i+1]-y)/span)) if i+1<len(sections) else 0
            lines+=["SECTION",f"{x+y*le_slope:.12g} {ys:.12g} {zs:.12g} {chord:.12g} {inc+twist*y/span:.12g} {nspan} 1",*airfoil]
            if letter=="W" and y in (surface.inner,surface.outer):
                cf=surface.chord_in if y==surface.inner else surface.chord_out
                hinge=1-cf/chord
                lines+=["CONTROL",f"collective 1 {hinge:.12g} 0 0 0 1",
                        "CONTROL",f"differential 1 {hinge:.12g} 0 0 0 -1"]
    return "\n".join(lines)+"\n"


def read_forces(file, alpha, force, bref, collective, differential):
    lines=file.read_text(encoding="ascii").splitlines()
    fields={label.strip():data.split() for line in lines if "|" in line
            for data,label in [line.split("|",1)]}
    def get(name,index=0):
        value=float(fields[name][index])
        if not math.isfinite(value):
            raise ValueError("AVLに非有限の出力があります。")
        return value
    def check(actual,expected):
        if not math.isclose(actual,expected,rel_tol=1e-6,abs_tol=1e-7):
            raise ValueError("AVLが実行した飛行条件・舵角が指定値と一致しません。")
    if lines[:2]!=["TOT","VERSION 1.0"] or get("# surfaces")!=5:
        raise ValueError("AVLの全機荷重表の種類・翼面数が一致しません。")
    for key,refs in (("Sref, Cref, Bref",(force.sref,force.cbarr,bref)),
                     ("Xref, Yref, Zref",(force.xcg,0.,force.zcg))):
        for i,v in enumerate(refs):
            check(get(key,i),v)
    check(get("Alpha, pb/2V, p'b/2V"),alpha)
    check(get("Mach, rb/2V, r'b/2V"),force.mach)
    check(get("Beta, qc/2V"),0.)
    start=lines.index("CONTROL")
    if int(lines[start+1])!=2:
        raise ValueError("AVLの舵角変数を確認できません。")
    controls={v.split()[1]:float(v.split()[0]) for v in lines[start+2:start+4]}
    check(controls["collective"],collective)
    check(controls["differential"],differential)
    if not any("Standard axis orientation,  X fwd, Z down" == line.strip() for line in lines):
        raise ValueError("AVLの機体軸・モーメント符号を確認できません。")
    a=math.radians(alpha)
    cn=get("CLtot")*math.cos(a)+get("CDtot")*math.sin(a)
    return dict(cm=get("CYtot, Cmtot",1),cn=cn,cl=get("CLtot"),cd=get("CDtot"),
                ca=-get("CXtot, Cltot, Cl'tot"),cy=get("CYtot, Cmtot"),
                roll=get("CXtot, Cltot, Cl'tot",1),yaw=get("CZtot, Cntot, Cn'tot",1),
                bref=bref,file=file.name)


def solve(root,folder,case,device,force,timeout,cancel,mesh=(12,16)):
    exe=root/"data/avl/avl352.exe"
    if digest(exe.read_bytes())!=AVL_SHA256:
        raise ValueError("同梱AVLのハッシュが一致しません。")
    folder.mkdir(parents=True,exist_ok=False)
    (folder/"model.avl").write_text(geometry(case,device,force,root,folder,mesh),encoding="ascii")
    commands=["plop","g","","load model.avl","oper","mrf"]
    tasks=[]
    for pair in dict.fromkeys([(0.,0.),*device.angles]):
        left,right=pair
        collective,differential=(right+left)/2,(right-left)/2
        for alpha,*_ in force.points:
            file=f"force{len(tasks):03}.txt"
            commands.extend([f"a a {alpha:.12g}",f"d1 d1 {collective:.12g}",f"d2 d2 {differential:.12g}",
                             "x","ft",file])
            tasks.append((pair,alpha,collective,differential,file))
    commands.extend(["","quit",""])
    control=folder/"commands.txt"
    control.write_text("\n".join(commands),encoding="ascii")
    with control.open("rb") as inp,(folder/"avl.log").open("wb") as out:
        with subprocess.Popen([str(exe.resolve())],cwd=folder,stdin=inp,stdout=out,stderr=subprocess.STDOUT,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
            deadline=time.monotonic()+timeout
            while proc.poll() is None:
                if (cancel and cancel.is_set()) or time.monotonic()>=deadline:
                    proc.kill()
                    raise ValueError("AVLの実行が中断またはタイムアウトしました。")
                try:
                    proc.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
            if proc.returncode:
                raise ValueError(f"AVLが終了コード {proc.returncode} を返しました。")
    bref=2*scalar(case,"WGPLNF","SSPN")
    return {(pair,a):read_forces(folder/file,a,force,bref,c,d) for pair,a,c,d,file in tasks}
