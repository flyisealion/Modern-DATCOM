"""Separate, opt-in stick-free design assessment. Widgets only display engine quantities."""
from ..ui_language import tr
import json

from math import isfinite

from PySide6.QtCore import Qt, QRectF, QLineF, QPointF, QSignalBlocker
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit, QScrollArea, QSplitter,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..stick_free_cg import (SOURCE, assess, component_reference_slopes, downwash_points,
                             landing_incidence, planform_inputs)
from ..native_preview import read_cases
from .shape_3d import VIEW_BASIS
from .landing_flare import LandingInputs, FlareCurve, FIELDS as LANDING_FIELDS
from ..landing_flare import MANUAL

GROUPS = (
    (tr("基準と翼の位置"), (("mac",tr("主翼 MAC [m]")), ("lemac",tr("機体原点からMAC前縁まで [m]")),
        ("arm",tr("MAC前縁から尾翼空力中心まで [m]")), ("ac",tr("主翼空力中心 [% MAC]")))),
    (tr("同一飛行条件の翼・尾翼"), (("sw",tr("主翼面積 [m²]")), ("sh",tr("水平尾翼面積 [m²]")),
        ("aw",tr("主翼揚力傾斜・主翼面積基準 [1/°]")), ("ah",tr("尾翼揚力傾斜・尾翼面積基準 [1/°]")),
        ("eta",tr("尾翼動圧比 qₕ/q∞")), ("deps",tr("吹き下ろし勾配 dε/dα")))),
    (tr("昇降舵（後縁下げ正）"), (("tau",tr("舵効き τ = −∂α₀/∂δ")), ("cha",tr("ヒンジ勾配 Chα・尾翼局所迎角 [1/°]")),
        ("chd",tr("ヒンジ勾配 Chδ・舵角 [1/°]")))),
    (tr("限界と公差"), (("reserve",tr("中立点から前方へ取る余裕 [% MAC]")),
        ("forward",tr("引き起こし前限・公差適用前 [% MAC]")), ("tolerance",tr("片側の公差 [% 最終範囲幅]")))),
)
NAMES = dict(forward=tr("重心前限（公差適用前）"), aft=tr("重心後限（公差適用前）"),
             inner_forward=tr("公差を確保した前限"), inner_aft=tr("公差を確保した後限"), free_np=tr("舵自由中立点"))


class SideEnvelope(QWidget):
    """Use the same orthographic projection and metre datum as AircraftThreeView."""
    def __init__(self, inspector):
        super().__init__()
        self.inspector = inspector
        self.expected_case = None
        self.result = None
        self.setMinimumHeight(138)
        self.setAccessibleName(tr("入力3Dモデルの左側面と重心位置"))
        inspector.model_canvas.scene_changed.connect(self.update)
        inspector.picker.currentIndexChanged.connect(self.update_view)

    def update_view(self, *_):
        self.update()

    def marker_pixels(self, frame):
        scene,_,origin,scale=frame
        stations=self.result.stations_m if self.result else {}
        return {k:origin.x()+(station-scene.center[0])*scale for k,station in stations.items()}

    def frame(self):
        i = self.inspector.picker.currentIndex()
        scene = self.inspector.model_canvas
        if (not scene.faces or self.expected_case is None or i<0 or i>=len(self.inspector.cases)
                or (i,self.inspector.cases[i].title)!=self.expected_case):
            return None
        (xmin,xmax),_,(zmin,zmax)=scene.bounds
        if xmax<=xmin:
            return None
        area = QRectF(self.rect()).adjusted(12,25,-12,-22)
        scale = min(area.width()/(xmax-xmin),area.height()/(zmax-zmin) if zmax>zmin else float("inf"))*.96
        origin = area.center()+QPointF((scene.center[0]-(xmin+xmax)/2)*scale,
                                      ((zmin+zmax)/2-scene.center[2])*scale)
        return scene,area,origin,scale

    def paintEvent(self, event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(),QColor("#f3f7fa"))
            p.setPen(QColor("#203c50"))
            p.drawText(self.rect().adjusted(7,3,-5,0),Qt.AlignmentFlag.AlignTop,tr("機体左側面　　機首 ←　　　→ 機尾"))
            frame=self.frame()
            if frame is None:
                message=(tr("対応する機体形状がありません") if self.expected_case is None
                         else tr("入力形状で同じケースを選択すると、側面図を表示します"))
                p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,message)
                return
            scene,area,origin,scale=frame
            p.save()
            p.setClipRect(area)
            scene.draw_projection(p,VIEW_BASIS["left"],origin,scale)
            xs=self.marker_pixels(frame)
            outside=any(not area.left()<=value<=area.right() for value in xs.values())
            # Off-frame bands are clipped without sending huge coordinates to Qt.
            xs={key:max(area.left()-2,min(area.right()+2,v)) for key,v in xs.items()}
            if "inner_aft" in xs:
                for a,b in (("forward","inner_forward"),("inner_aft","aft")):
                    rect=QRectF(xs[a],area.top(),xs[b]-xs[a],area.height())
                    p.fillRect(rect,QBrush(QColor("#b17d2c"),Qt.BrushStyle.BDiagPattern))
                p.fillRect(QRectF(xs["inner_forward"],area.top(),xs["inner_aft"]-xs["inner_forward"],
                                  area.height()),QColor(20,154,110,62))
            for key,col in (("forward","#99652b"),("aft","#99652b"),("free_np","#754f86"),
                            ("inner_forward","#146b54"),("inner_aft","#146b54")):
                if key in xs:
                    style=Qt.PenStyle.DashLine if key=="free_np" else Qt.PenStyle.SolidLine
                    p.setPen(QPen(QColor(col),1.6,style))
                    p.drawLine(QLineF(xs[key],area.top(),xs[key],area.bottom()))
            p.restore()
            p.setPen(QColor("#29465a"))
            text=(tr("緑：公差確保後　 斜線：公差　 茶：前後限　 紫破線：舵自由中立点")
                  if xs else tr("機体に重ねるには、MAC・MAC前縁 STA と限界または中立点が必要です"))
            if outside:
                text+=tr("　図外の位置あり")
            p.drawText(self.rect().adjusted(6,0,-6,-1),Qt.AlignmentFlag.AlignBottom,text)
        finally:
            p.end()


class EnvelopeDiagram(QWidget):
    def __init__(self):
        super().__init__()
        self.result = None
        self.setMinimumSize(420, 194)
        self.setAccessibleName(tr("重心制限範囲図。位置と単位は下の表にも表示"))

    def paintEvent(self, event):
        paint = QPainter(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.fillRect(self.rect(), QColor("#fafcfd"))
        pos = self.result.positions if self.result else {}
        center = Qt.AlignmentFlag.AlignCenter
        def label(x0, y, x1, h, text, color="#203c50", align=center):
            paint.setPen(QColor(color))
            paint.drawText(QRectF(x0, y, x1-x0, h), align, text)
        w, h = self.width(), self.height()
        label(12, 3, w-12, 24, tr("機首側　←　　　　主翼MAC前縁からの位置 [% MAC]　　　　→　機尾側"))
        if not pos:
            label(10, 36, w-10, h-44, tr("位置を計算できると、ここに重心限界図が表示されます。"))
            paint.end()
            return
        lo, hi = min(pos.values()), max(pos.values())
        if hi == lo:
            lo, hi = lo-1, hi+1
        def x(value):
            return 52 + (w-104)*((value-lo)/(hi-lo))
        y = h*.49
        def line(x1,y1,x2,y2,color="#456377",width=1):
            paint.setPen(QPen(QColor(color),width))
            paint.drawLine(QLineF(x1,y1,x2,y2))
        def dimension(a,b,height,text):
            line(a,height,b,height)
            for side in (a,b):
                line(side,height-4,side,height+4)
            label(8,height+2,w-8,21,text)
        if "inner_aft" in pos:
            for a,b in (("forward","inner_forward"),("inner_aft","aft")):
                left, right = x(pos[a]), x(pos[b])
                rect = QRectF(left,y-14,right-left,27)
                paint.fillRect(rect, QColor("#fff0d7"))
                paint.fillRect(rect,QBrush(QColor("#b77b30"),Qt.BrushStyle.BDiagPattern))
            a,b = x(pos["inner_forward"]),x(pos["inner_aft"])
            paint.fillRect(QRectF(a,y-14,b-a,27),QColor("#b0dfcf"))
            for side in (a,b):
                line(side,y-15,side,y+15,"#146b54",2)
            dimension(a,b,y+32,tr('公差適用後\u3000{0:.2f} ～ {1:.2f} % MAC').format(pos['inner_forward'], pos['inner_aft']))
        line(12,y,w-12,y)
        for key,level in (("forward",y-42),("aft",y-66),("free_np",y+7)):
            if key in pos:
                xx=x(pos[key])
                color = "#754f86" if key=="free_np" else "#213e51"
                line(xx,y,xx,level+(17 if level<y else 8),color)
                left=max(0,min(w-140,xx-70))
                label(left,level,left+140,21,
                      {"forward":tr("前限"),"aft":tr("後限"),"free_np":tr("舵自由中立点")}[key]+f" {pos[key]:.2f}%",color)
        if "aft" in pos and "forward" in pos and pos["forward"]<pos["aft"]:
            dimension(x(pos["forward"]),x(pos["aft"]),h-37,tr("公差適用前の前限から後限まで"))
        paint.end()


class StickFreeWindow(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(tr("舵自由中立点と重心限界図"))
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1080, 695)
        self.drafts = {}
        self.inspector = parent.inspector
        self.active = None
        self.edits = {}
        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("評価する飛行条件")))
        self.context = QComboBox()
        self.context.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        top.addWidget(self.context,1)
        outer.addLayout(top)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        outer.addWidget(self.notice)
        split = QSplitter()
        outer.addWidget(split,1)
        pane = QWidget()
        forms = QVBoxLayout(pane)
        self.landing=LandingInputs()
        forms.addWidget(self.landing)
        for title, items in GROUPS:
            box = QGroupBox(title)
            form = QFormLayout(box)
            for k,text in items:
                edit = QLineEdit()
                edit.setAccessibleName(text)
                edit.setMaximumWidth(138)
                edit.setPlaceholderText(tr("未入力"))
                form.addRow(text,edit)
                if k=="forward":
                    self.limits_form=form
                self.edits[k]=edit
                edit.textChanged.connect(self.refresh)
            forms.addWidget(box)
        self.condition_note = QLineEdit()
        self.condition_note.setPlaceholderText(tr("例：機体名、速度、高度、形態"))
        self.source = QLineEdit()
        self.source.setPlaceholderText(tr("例：着陸形態・試験記録・頁"))
        extra = QFormLayout()
        extra.addRow(tr("評価条件の記録"), self.condition_note)
        extra.addRow(tr("公差適用前の前限の出典"), self.source)
        self.notes_form=extra
        forms.addLayout(extra)
        self.confirm = QCheckBox(tr("可逆な昇降舵・線形域。摩擦、ばね、タブの影響を無視できる"))
        self.confirm.toggled.connect(self.refresh)
        forms.insertWidget(0,self.confirm)
        for edit in (self.condition_note,self.source):
            edit.textChanged.connect(self.refresh)
        self.landing.changed.connect(self.refresh)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(pane)
        split.addWidget(scroll)
        right=QWidget()
        column=QVBoxLayout(right)
        self.side=SideEnvelope(self.inspector)
        column.addWidget(self.side,2)
        self.diagram=EnvelopeDiagram()
        column.addWidget(self.diagram,2)
        tabs=QTabWidget()
        self.table=QTableWidget(len(NAMES),3)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels([tr("量"),tr("位置 [% MAC]"),"STA [m]"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        tabs.addTab(self.table,tr("位置一覧"))
        self.flare_curve=FlareCurve()
        tabs.addTab(self.flare_curve,tr("引き起こし釣合い舵角"))
        self.trace=QPlainTextEdit()
        self.trace.setReadOnly(True)
        tabs.addTab(self.trace,tr("計算の根拠・入力値"))
        column.addWidget(tabs,2)
        self.message=QLabel()
        self.message.setWordWrap(True)
        self.widths=QLabel()
        self.widths.setWordWrap(True)
        column.addWidget(self.widths)
        column.addWidget(self.message)
        split.addWidget(right)
        split.setSizes([420,590])
        self.context.currentIndexChanged.connect(self.select_condition)
        self.bind(None, [])

    def bind(self, output, labels, center_report=None):
        self.active = None
        self.drafts.clear()
        cases = read_cases(self.parent().editor.toPlainText())
        self.options = []
        geometry = []
        for i,case in enumerate(cases):
            values = planform_inputs(case)
            link = dict(case_id=case.title, case_index=i, geometry_keys=list(values),
                        has_tail=any(f.group=="HTPLNF" for f in case.fields) or case.inherited,
                        landing_defaults=landing_incidence(case))
            geometry.append((values,link))
            self.options.append((tr("入力形状 ｜ ")+case.title, values, link))
        self.options.append((tr("機体・条件を手入力（図なし）"),{},{}))
        centers=(center_report["records"] if center_report and output is not None
                 and center_report.get("primary_output_sha256")==output.source_sha256 else [])
        if output is not None:
            slope_cache={}
            for title,values,info in downwash_points(output,labels):
                matching=[(d,link) for d,link in geometry if link["case_id"]==info["case_id"]]
                if len(matching)==1:
                    d,link=matching[0]
                    n=info["table"]
                    if n not in slope_cache:
                        slope_cache[n]=component_reference_slopes(output,output.tables[n-1],d)
                    slopes,sources=slope_cache[n]
                    observed=[r for r in centers if r["case_index"]==link["case_index"]
                              and r["case_id"]==info["case_id"] and r["flight"]==info["flight"]
                              and not r["controlled"]]
                    ac_data=self.center_evidence(observed[0],center_report) if len(observed)==1 else {}
                    self.options.append((title,{**d,**values,**slopes,**{k:s["value"] for k,s in ac_data.items()}},
                                         {**link,**info,"slope_sources":sources,"center_sources":ac_data}))
                else:
                    self.options.append((title,values,info))
            for r in centers:
                i=r["case_index"]
                if not 0<=i<len(cases) or cases[i].title!=r["case_id"]:
                    continue
                d,link=geometry[i]
                ac_data=self.center_evidence(r,center_report)
                flight=r["flight"]
                mach=flight["MACH"]["value"]
                alt=flight.get("ALTITUDE",{}).get("raw","").strip()
                name=tr('翼単体の線形空力中心 ｜ {0} ｜ M {1:g}').format(r['case_id'], mach)
                if alt:
                    name+=tr(' ｜ 高度 {0} {1}').format(alt, cases[i].unit)
                self.options.append((name,{**d,**{k:s["value"] for k,s in ac_data.items()}},
                                     {**link,"flight":flight,"center_sources":ac_data,"centers_only":True}))
        chosen=max(0,min(self.inspector.picker.currentIndex(),len(cases)-1))
        if output is not None:
            chosen=next((i for i,(_,_,info) in enumerate(self.options)
                         if info.get("case_index")==chosen and info.get("alpha_deg")==0),
                        next((i for i,(_,_,info) in enumerate(self.options)
                              if info.get("case_index")==chosen and info.get("centers_only")),chosen))
        with QSignalBlocker(self.context):
            self.context.clear()
            self.context.addItems([name for name,_,_ in self.options])
            self.context.setCurrentIndex(chosen)
        self.select_condition(chosen)

    @staticmethod
    def center_evidence(record,report):
        return {k:dict(data, probe_output_sha256=record["output_sha256"], probe_archive=report["archive"],
                       original_input_sha256=report["input_sha256"], engine_sha256=report["engine_sha256"],
                       algorithm="CMALPH / SYNDIM; Xac = Xexposed_LE + (C6 or CHT6) * exposed chord")
                for k,data in record["surfaces"].items()}

    def select_condition(self, index):
        if index < 0:
            return
        if self.active is not None:
            self.drafts[self.active] = ({k:e.text() for k,e in self.edits.items()},
                self.source.text(), self.condition_note.text(), self.confirm.isChecked(),self.landing.draft())
        self.active = None
        name, values, info = self.options[index]
        data, src, note, ok, landing = self.drafts.get(index, (values,"",name if "table" in info else "",False,None))
        self.landing.restore(landing,info.get("landing_defaults",{}))
        for k,e in self.edits.items():
            # Keep native values at full precision in the calculation and trace.
            e.setText(f"{values[k]:.10g}" if k in values else str(data[k]) if k in data else "")
            e.setCursorPosition(0)
            e.setReadOnly(k in values)
            if k in info.get("center_sources",{}):
                ac=info["center_sources"][k]
                e.setToolTip(tr('原版 CMALPH・翼単体、線形域。機体原点から後方 {0:.5f} m。詳細は「計算の根拠・入力値」。').format(ac['station_m']))
            elif k in info.get("slope_sources",{}):
                origin=info["slope_sources"][k]
                e.setToolTip(tr('原版の部品単体 表{0}・行{1} の α=0° CLA。部品面積基準、1/°。線形域用。').format(origin['table'], origin['line']))
            else:
                e.setToolTip(tr("同じケースの翼平面形・配置") if k in info.get("geometry_keys",()) else
                             tr("選択した飛行条件・迎角行の原版出力") if k in values else "")
        self.source.setText(src)
        self.condition_note.setText(note)
        self.condition_note.setReadOnly("table" in info)
        self.confirm.setChecked(ok)
        if info.get("centers_only"):
            self.notice.setText(tr("原版で求めた舵中立・単体の線形空力中心です。着陸形態・舵を切った状態の空力中心は別途指定してください。"))
        elif info.get("has_tail") is False:
            self.notice.setText(tr("このケースには水平尾翼がありません。舵自由中立点の評価には、水平尾翼を含む全機ケースを選んでください。"))
        elif "table" in info:
            self.notice.setText(tr("動圧比と吹き下ろし勾配は選択した迎角行から取得します。揚力傾斜の自動入力には、同じ条件の部品単体表（BUILD）と迎角0°のCLAが必要です。"))
        else:
            self.notice.setText(tr("機体寸法は選択ケースから読み込みます。計算後に表番号・迎角のある条件を選ぶと、その行の空力データを使えます。"))
        ac_sources=info.get("center_sources",{})
        if ac_sources:
            stations=[f"{label} {ac_sources[k]['station_m']:.4f} m" for k,label in
                      (("ac",tr("主翼")),("arm",tr("水平尾翼"))) if k in ac_sources]
            self.notice.setText(self.notice.text()+tr("　翼単体の空力中心（機体原点から後方）　")+" ／ ".join(stations))
        i = info.get("case_index")
        self.side.expected_case=(i,info["case_id"]) if i is not None else None
        if (i is not None and i<len(self.inspector.cases) and self.inspector.cases[i].title==info["case_id"]
                and self.inspector.picker.currentIndex()!=i):
            self.inspector.picker.setCurrentIndex(i)
        self.active=index
        self.refresh()

    def refresh(self):
        if self.active is None:
            return
        name, defaults, info = self.options[self.active]
        manual=self.landing.mode.currentData()==MANUAL
        self.limits_form.setRowVisible(self.edits["forward"],manual)
        self.notes_form.setRowVisible(self.source,manual)
        v, bad = {}, []
        for key,edit in self.edits.items():
            if key=="forward" and not manual:
                continue
            if key in defaults:
                v[key]=defaults[key]
                continue
            text=edit.text().strip()
            if text:
                try:
                    number=float(text)
                    if not isfinite(number):
                        raise ValueError
                    v[key]=number
                except ValueError:
                    bad.append(edit.accessibleName())
        condition = self.condition_note.text().strip()
        self.result = assess(v,reversible=self.confirm.isChecked() and bool(condition),
            condition=condition or name,landing=self.landing.condition(),
            evidence={**info,"forward_source":self.source.text() if manual else self.landing.source.text(),
            "landing_incidence_source":(tr("同一ケースの SYNTHS.ALIW − ALIH [°]")
                if self.landing.edits["ih"].text()==str(info.get("landing_defaults",{}).get("ih")) else tr("手入力または未指定")),
            "source_by_input":{k:(tr("原版CMALPHの翼単体・線形空力中心を露出翼根基準から換算")
                if k in info.get("center_sources",{}) else tr("原版部品単体表の迎角0° CLAを部品面積・1/°基準に換算")
                if k in info.get("slope_sources",{}) else tr("同一ケースの翼平面形・配置")
                if k in info.get("geometry_keys",()) else tr("DATCOM 印字値") if k in defaults else tr("手入力")) for k in v}})
        self.side.result=self.result
        self.side.update()
        self.diagram.result=self.result
        self.flare_curve.bind(self.result.intermediates.get("landing_flare"))
        self.diagram.update()
        for i,(key,title) in enumerate(NAMES.items()):
            p=self.result.positions.get(key)
            sta=self.result.stations_m.get(key)
            for j,txt in enumerate((title,tr("未評価") if p is None else f"{p:.3f}",
                                    "—" if sta is None else f"{sta:.5f}")):
                self.table.setItem(i,j,QTableWidgetItem(txt))
        reasons=list(self.result.reasons)
        missing=self.result.intermediates.get("landing_flare",{}).get("trace",{}).get("missing_inputs",[])
        if missing:
            labels={**LANDING_FIELDS,"mac":tr("主翼MAC"),"sw":tr("主翼面積"),"sh":tr("水平尾翼面積")}
            reasons.append(tr("入力待ち　")+"、".join(labels[k] for k in missing[:3])
                           +(tr(' ほか{0}項目').format(len(missing) - 3) if len(missing)>3 else ""))
        if not condition:
            reasons.insert(0,tr("舵自由中立点・後限の評価には、機体と飛行条件を記入してください。"))
        if bad:
            reasons.insert(0,tr("数値を確認してください　")+"、".join(bad))
        self.message.setText(tr(self.result.status)+"　"+" ".join(tr(r) for r in reasons))
        terms=self.result.intermediates
        self.widths.clear()
        if "each_tolerance_percent" in terms:
            text=tr('片側の公差\u3000{0:.3f} % MAC').format(terms['each_tolerance_percent'])
            if "each_tolerance_mm" in terms:
                text+=f" （{terms['each_tolerance_mm']:.2f} mm）"
            self.widths.setText(text)
        self.trace.setPlainText(SOURCE+tr("\nR = ηh (ah/aw)(Sh/Sw)(1−dε/dα)\nF = 1−τ Chα/Chδ\n"
            "h自由 = (hac+RF L)/(1+RF), L = 尾翼空力中心までの距離 / MAC\n"
            "後限 = 舵自由中立点 − 指定余裕。実用幅 = 公差適用前の幅 / (1+2t)。\n")
            +(tr("前限：資料 pp.57–60, 69–71。M=0 と有効上げ舵限界を同時に満たす重心を計算。\n"
              "K = (qh/q∞)(Sh/Sw)ah(α失速−ε地面−i′h+τδ限界)。h = (K L + hac CLw − Cm,ac)/(CLw+K)。\n")
              if not manual else "")
            +json.dumps(self.result.record(),ensure_ascii=False,indent=2,allow_nan=False))
