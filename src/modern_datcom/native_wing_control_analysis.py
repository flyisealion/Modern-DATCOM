"""Bind wing control cases to authenticated complete-aircraft reference tables."""
from dataclasses import replace
import re
from .control_surface import GROUPS, NAMES, read_surface
from .fixed_control_avl import AVL_SHA256, solve
from .native_preview import GROUP, CASE_END
from .native_fixed_stick import estimate

ORIGIN="DATCOM全機＋AVL操舵増分"
LIMIT="薄翼・付着流の局所推定。胴体荷重と粘性抗力の操舵による変化、剥離はモデルの対象外。"


def signature(case, omit=(), omit_synth=()):
    """Resolved native arrays, including flight schedule and body stations in their native units."""
    entries={}
    for group,name in {(f.group,f.name.split("(")[0]) for f in case.fields}:
        if group in (*GROUPS,*omit) or (group=="SYNTHS" and name in omit_synth):
            continue
        values=case.vector(group,name)
        entries[group,name]=tuple(values) if values else tuple(f.value.upper().strip()
                     for f in case.fields if f.group==group and f.name.split("(")[0]==name)
    airfoils=sorted(card.value.strip().upper() for card in case.airfoils
                    if {"H":"HTPLNF","V":"VTPLNF"}.get(card.name) not in omit)
    return case.unit,sorted(entries.items()),airfoils


def matches(case, complete):
    groups={f.group for f in case.fields}
    omit=[]
    omit_synth=[]
    names={f.name for f in case.fields if f.group=="SYNTHS"}
    for group,keys in (("HT",("XH","ZH","ALIH","PHIH")),("VT",("XV","YV","ZV","VERTUP","PHIV"))):
        if group+"PLNF" not in groups:
            omit.extend((group+"PLNF",group+"SCHR"))
            omit_synth.extend(k for k in keys if k not in names)
    return signature(case)==signature(complete,omit,omit_synth)


def additional_tables(deck, cases, anchors, output, folder, root, timeout, cancel):
    case_starts=[0]+[end.end() for end in CASE_END.finditer(deck)]
    result,skipped,handled=[],[],set()
    for index,(start,case) in enumerate(zip(case_starts,cases)):
        groups={f.group for f in case.fields}
        if not groups.intersection(GROUPS) or ("SYMFLP" in groups and "HTPLNF" in groups):
            continue
        candidates=[j for j,t in enumerate(output.tables,1)
                    if t.kind=="static" and t.context.get("case_id")==case.title]
        if not candidates:
            continue
        try:
            block=GROUP.sub("",deck[start:case.insert_at])
            if (case.inherited or sum(c.title==case.title for c in cases)!=1
                    or re.search(r"(?im)^\s*(?:TRIM|SAVE|GROUND|INLET|JETPOW|PROPWR)\b",block)
                    or groups.intersection({"PROPWR","JETPWR","GRNDEF","CONTAB","VFPLNF","TVTPAN"})
                    or any(k.startswith("EXPR") for k in groups)):
                raise ValueError("操舵ケースの識別・動力・地面・入力上書き条件が対象外です。")
            device=read_surface(case)
            if device.kind=="flap" and case.scalar("SYMFLP","CB") not in (None,0):
                raise ValueError("バランス部を持つフラップはこの追加解析の対象外です。")
            compatible=[a for a in anchors if matches(case,a[0])]
            if any(a[0].title==case.title for a in compatible):
                compatible=[a for a in compatible if a[0].title==case.title]
            if not compatible:
                raise ValueError("同じ機体・飛行条件の全機基準がありません。尾翼を含む中立ケースを同じ入力に含めてください。")
            first=compatible[0][0]
            if any(signature(a[0])!=signature(first) for a in compatible):
                raise ValueError("該当する全機に異なる尾翼または配置があります。全機の参照ケースを一意にしてください。")
            # Identical complete cases may be repeated for each control. Prefer the
            # explicit neutral case, but keep all its distinct native flight tables.
            owner=next((a[0] for a in compatible if not any(f.group in GROUPS for f in a[0].fields)),first)
            for base,force,samples,reference in compatible:
                if base is not owner:
                    continue
                handled.add(case.title)
                number=reference["table"]
                if not 0<=force.mach<=.6:
                    skipped.append(dict(table=number,case_id=case.title,reason="AVL追加解析の確認範囲は Mach 0～0.6 です。"))
                    continue
                run_folder=folder/f"case-{index+1}-table-{number}"
                values=solve(root,run_folder,base,device,force,timeout,cancel)
                for left,right in device.angles:
                    curve,terms=[],[]
                    for i,(alpha,cm,cn) in enumerate(force.points):
                        held=values[(left,right),alpha]
                        clean=values[(0.,0.),alpha]
                        dm,dn=held["cm"]-clean["cm"],held["cn"]-clean["cn"]
                        curve.append((alpha,cm+dm if samples[i] else None,cn+dn if samples[i] else None))
                        terms.append(dict(alpha=alpha,datcom_cm=cm if samples[i] else None,datcom_cn=cn if samples[i] else None,
                                          avl_clean=clean,avl_held=held,increment_cm=dm,increment_cn=dn))
                    force_held=replace(force,points=tuple(curve))
                    points=[]
                    for i,(_,cm,cn) in enumerate(curve):
                        pt=estimate(force_held,i,samples)
                        pt.update(fixed_cm=cm,fixed_cn=cn,control_terms=terms[i])
                        pt["control_stencil"]=[terms[k] for k in pt.get("stencil_indices",())]
                        if pt["x_np"] is not None:
                            pt["reason"]=LIMIT
                        points.append(pt)
                    result.append(dict(reference,control_case=case.title,control=f"{NAMES[device.kind]} 左{left:+g}° 右{right:+g}° 固定",
                                source="Original HEADR + AVL 3.52 paired control runs",origin=ORIGIN,
                                control_kind=device.kind,left_deg=left,right_deg=right,limits=LIMIT,
                                mesh="12 chordwise; 16 spanwise per semispan with breaks at hinge endpoints",
                                avl_sha256=AVL_SHA256,archive=run_folder.relative_to(folder.parent).as_posix(),points=points))
        except (ValueError, KeyError, IndexError, OSError, OverflowError) as exc:
            handled.add(case.title)
            skipped.append(dict(table=candidates[-1],case_id=case.title,reason=f"舵角別全機解析を実行できません。{exc}"))
    return result,skipped,handled
