"""Input controls and a read-only view of the landing equilibrium curve."""
from ..ui_language import tr
from math import isfinite
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGroupBox, QLabel,
                               QLineEdit, QVBoxLayout, QWidget)
from ..landing_flare import GIVEN, HEIGHTS, MANUAL, LandingCondition


FIELDS = {
    "clmax":tr("着陸形態の主翼 CLmax"), "cmac":tr("同形態の主翼 Cm,ac（機首上げ正）"),
    "ac":tr("着陸形態の主翼空力中心 [% MAC]"), "arm":tr("主翼MAC前縁→着陸時尾翼空力中心 [m]"),
    "qratio":tr("着陸時の尾翼動圧比 qₕ/q∞"), "ah":tr("尾翼面積基準の揚力傾斜 [1/°]"),
    "tau":tr("着陸時の昇降舵効き τ"), "ih":tr("尾翼取付角 i′ₕ（主翼弦線基準・下向き正）[°]"),
    "up_stop":tr("有効な上げ舵限界（負）[°]"), "min_cg":tr("検討区間の始点 [% MAC]"),
    "max_cg":tr("検討区間の終点 [% MAC]"), "alpha":tr("主翼失速迎角 [°]"),
    "epsilon":tr("地面近傍の吹き下ろし角 [°]"), "aw":tr("主翼面積基準の揚力傾斜 [1/°]"),
    "alpha0":tr("着陸形態の主翼ゼロ揚力角 [°]"), "deps_dcl":tr("自由大気の dε/dCLw [°/1]"),
    "wing_height":tr("着陸姿勢の主翼¼弦点地上高 [m]"), "tail_height":tr("同姿勢の尾翼¼弦点地上高 [m]"),
    "wake_width":tr("着陸形態の有効後流幅 [m]"),
}
ANGLE_KEYS = ("alpha","epsilon")
HEIGHT_KEYS = ("aw","alpha0","deps_dcl","wing_height","tail_height","wake_width")


class LandingInputs(QGroupBox):
    changed = Signal()

    def __init__(self):
        super().__init__(tr("重心前限の求め方"))
        layout=QVBoxLayout(self)
        self.mode=QComboBox()
        for title,key in ((tr("既知の前限を入力"),MANUAL),(tr("引き起こし計算 ｜ 着陸時の角度を指定"),GIVEN),
                          (tr("引き起こし計算 ｜ 地上高から吹き下ろしを推算"),HEIGHTS)):
            self.mode.addItem(title,key)
        layout.addWidget(self.mode)
        self.panel=QWidget()
        self.form=QFormLayout(self.panel)
        self.form.setContentsMargins(0,0,0,0)
        hint=QLabel(tr("共通の主翼MAC・主翼面積・尾翼面積を使います。以下は着陸形態の値です。舵角は後縁上げが負です。"))
        hint.setWordWrap(True)
        self.form.addRow(hint)
        self.source=QLineEdit()
        self.source.setPlaceholderText(tr("例：着陸フラップ角、重量、試験資料・頁"))
        self.form.addRow(tr("着陸条件と出典"),self.source)
        self.edits={}
        for key,title in FIELDS.items():
            edit=QLineEdit()
            edit.setMaximumWidth(128)
            edit.setPlaceholderText(tr("未入力"))
            edit.setAccessibleName(title)
            self.form.addRow(title,edit)
            self.edits[key]=edit
            edit.textChanged.connect(self.notify)
        self.confirm=QCheckBox(tr("この着陸条件で尾翼特性・上げ舵の有効性を確認"))
        self.form.addRow(self.confirm)
        layout.addWidget(self.panel)
        self.mode.currentIndexChanged.connect(self.update_mode)
        self.source.textChanged.connect(self.notify)
        self.confirm.toggled.connect(self.notify)
        self.update_mode()

    def notify(self):
        self.changed.emit()

    def update_mode(self):
        mode=self.mode.currentData()
        self.panel.setVisible(mode!=MANUAL)
        for k in ANGLE_KEYS+HEIGHT_KEYS:
            self.form.setRowVisible(self.edits[k], (mode==GIVEN)==(k in ANGLE_KEYS))
        self.changed.emit()

    def draft(self):
        return self.mode.currentData(),self.source.text(),self.confirm.isChecked(),{k:e.text() for k,e in self.edits.items()}

    def restore(self, saved, defaults):
        if saved is None:
            saved=(MANUAL,"",False,defaults)
        mode,source,confirmed,values=saved
        self.mode.setCurrentIndex(self.mode.findData(mode))
        self.source.setText(source)
        self.confirm.setChecked(confirmed)
        for k,e in self.edits.items():
            e.setText(str(values.get(k,"")))
            if k == "ih":
                e.setToolTip(tr("選択ケースの翼根取付角から ALIW − ALIH [°]。着陸形態で異なる場合は編集できます。")
                             if k in defaults else tr("同じケースの主翼・水平尾翼と両方の取付角が必要です。"))
        self.update_mode()

    def condition(self):
        mode=self.mode.currentData()
        if mode==MANUAL:
            return None
        values={}
        for key,edit in self.edits.items():
            if key in (ANGLE_KEYS if mode==HEIGHTS else HEIGHT_KEYS):
                continue
            try:
                value=float(edit.text())
                if isfinite(value):
                    values[key]=value
            except ValueError:
                pass
        return LandingCondition(mode,self.source.text().strip(),self.confirm.isChecked(),values)


class FlareCurve(QWidget):
    def __init__(self):
        super().__init__()
        self.report={}
        self.setMinimumHeight(145)
        self.setAccessibleName(tr("重心位置と必要昇降舵角、上げ舵限界との交点"))

    def bind(self, report):
        self.report=report or {}
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(self.rect(),QColor("#f7fafc"))
            p.setPen(QColor("#243d50"))
            rows=self.report.get("curve",[])
            if not rows:
                p.drawText(self.rect().adjusted(10,5,-10,-5), Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,
                           tr(self.report.get("reason") or "") or tr("引き起こし計算を選択すると、位置ごとの釣合い舵角を表示します。"))
                return
            box=QRectF(self.rect()).adjusted(54,31,-24,-39)
            lim=self.report["trace"]["landing_inputs"]["up_stop"]
            xmin,xmax=rows[0]["cg_percent"],rows[-1]["cg_percent"]
            ymin=min(lim,min(r["elevator_deg"] for r in rows))
            ymax=max(lim,max(r["elevator_deg"] for r in rows))
            if ymax<=ymin or xmax<=xmin:
                return
            def point(x,y):
                return QPointF(box.left()+(x-xmin)/(xmax-xmin)*box.width(),
                              box.bottom()-(y-ymin)/(ymax-ymin)*box.height())
            p.drawText(6,17,tr("必要昇降舵角 [°]　　破線：有効上げ舵限界"))
            p.drawRect(box)
            p.drawText(2,round(box.top()+10),f"{ymax:.1f}")
            p.drawText(2,round(box.bottom()),f"{ymin:.1f}")
            p.drawText(round(box.left()),self.height()-19,f"{xmin:g}")
            p.drawText(round(box.right()-20),self.height()-19,f"{xmax:g}")
            p.drawText(round(box.center().x()-55),self.height()-5,tr("重心位置 [% MAC]"))
            p.setPen(QPen(QColor("#a55839"),1.5,Qt.PenStyle.DashLine))
            p.drawLine(point(xmin,lim),point(xmax,lim))
            p.setPen(QPen(QColor("#146e8d"),2))
            p.drawPolyline(QPolygonF([point(r["cg_percent"],r["elevator_deg"]) for r in rows]))
            if self.report.get("forward") is not None:
                p.setBrush(QColor("#ad5534"))
                p.drawEllipse(point(self.report["forward"],lim),4,4)
        finally:
            p.end()
