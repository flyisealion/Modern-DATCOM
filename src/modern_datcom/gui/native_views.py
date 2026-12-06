"""Native deck editing companion and condition-based results navigation."""
from ..ui_language import tr, translated_guide
import json
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import Qt, QSignalBlocker, QTimer
from PySide6.QtGui import QActionGroup, QTextCursor
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QTableWidget,
    QMenu, QToolButton, QTableWidgetItem, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
    QPushButton, QSizePolicy, QStackedWidget, QLineEdit, QSplitter)
from .aircraft_input_diagram import DiagramCanvas, GUIDE_DIR
from .orthographic_views import AircraftThreeView
from .projection_images import ProjectionImageDialog
from .shape_3d import AircraftModelCanvas, VIEW_NAMES
from .geometry_browser import GeometryBrowser
from .control_surface_editor import ControlsBar
from .native_input_colors import InputKind, color_editor, color_item, edit_text, highlight_deck, input_kind, input_legend
from ..native_preview import PLAN, naca_card, read_cases
from ..native_propulsion_preview import PropulsionPreview, powered_case, propulsion_preview
from ..native_study import condition
from ..native_result_labels import CATEGORIES, CATEGORY_HELP, SHORT_KINDS, WHOLE, case_label, flight_label
from ..native_section_preview import section_coordinates
from ..native_shape_panels import display_panels
from ..control_surface import NAMES as DEVICE_NAMES, host as control_host
from ..native_fields import definition, units, converted, METRES
from ..native_weight import WEIGHT_CHOICES, deck_force_unit, weight_value
from ..native_cards import decimal_field, next_array_field

_section_reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="datcom-section")
SURFACES = {"wing":(tr("主翼"),"W"), "tail":(tr("水平尾翼"),"H"), "vertical":(tr("垂直尾翼"),"V"), "ventral":(tr("腹びれ"),"F")}


class UnitButton(QToolButton):
    def __init__(self,label,choices,refresh):
        super().__init__()
        self.label = label
        self.value = choices[0][1]
        menu = QMenu(self)
        self.options = QActionGroup(self)
        for title,value in choices:
            action = menu.addAction(title)
            action.setCheckable(True)
            action.setData(value)
            self.options.addAction(action)
        self.options.actions()[0].setChecked(True)
        self.setText(f"{label}　{choices[0][0]}")
        def select(action):
            self.value = action.data()
            self.setText(f"{label}　{action.text()}")
            refresh()
        self.options.triggered.connect(select)
        self.setMenu(menu)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)


class DeckInspector(QWidget):
    def __init__(self, root, editor, owner=None):
        super().__init__()
        self.editor = editor
        self.root = root
        self.profile_jobs = {}
        self.profile_codes = {}
        self.profiles = {}
        self.profile_status = ""
        self.propulsion = PropulsionPreview()
        self.profile_timer = QTimer(self)
        self.profile_timer.setInterval(60)
        self.profile_timer.timeout.connect(self.poll_profiles)
        self.cases = []
        layout = QVBoxLayout(self)
        self.picker = QComboBox()
        layout.addWidget(self.picker)
        self.conditions = QLabel()
        self.conditions.setWordWrap(True)
        self.conditions.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(self.conditions)
        tabs = QTabWidget()
        self.input_tabs=tabs
        layout.addWidget(tabs, 1)
        self.shape = QDialog(owner, Qt.WindowType.Window)
        self.shape.setWindowTitle(tr("Modern DATCOM — 入力形状"))
        self.shape.resize(1080,670)
        sl = QVBoxLayout(self.shape)
        self.shape_case = QLabel()
        self.shape_case.setTextFormat(Qt.TextFormat.PlainText)
        self.shape_case.setWordWrap(True)
        self.shape_case.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        sl.addWidget(self.shape_case)
        self.control_bar=ControlsBar(self)
        sl.addWidget(self.control_bar)
        bar = QHBoxLayout()
        sl.addLayout(bar)
        self.shape_mode = QComboBox()
        self.shape_mode.addItems([tr("3Dモデル"), tr("三面図（正投影）")])
        self.shape_mode.setAccessibleName(tr("入力形状の表示方式"))
        bar.addWidget(self.shape_mode)
        self.surface_style = QComboBox()
        self.surface_style.setAccessibleName(tr("3Dモデルの表面表示"))
        for label, style in ((tr("ソリッド"), "solid"), (tr("表面メッシュ"), "mesh"), (tr("ワイヤーフレーム"), "wire")):
            self.surface_style.addItem(label, style)
        self.surface_style.setToolTip(tr("表面メッシュは面に格子線を重ねます。ワイヤーフレームは奥側を含む辺を表示します。"))
        bar.addWidget(self.surface_style)
        self.drag_mode = QComboBox()
        self.drag_mode.setAccessibleName(tr("3Dドラッグ操作"))
        for label,mode in ((tr("視点を回転"),"rotate"),(tr("部品移動：前後・上下"),"xz"),
                           (tr("部品移動：前後 X"),"x"),(tr("部品移動：上下 Z"),"z"),(tr("推進系移動：左右 Y"),"y")):
            self.drag_mode.addItem(label,mode)
        bar.addWidget(self.drag_mode)
        reset = QPushButton(tr("全体表示に戻す"))
        bar.addWidget(reset)
        bar.addStretch()
        self.shape_views = QStackedWidget()
        self.model_canvas = AircraftModelCanvas()
        self.view_picker = QComboBox()
        self.view_picker.setAccessibleName(tr("3Dモデルの視点"))
        self.view_picker.setPlaceholderText(tr("視点：自由回転"))
        for key, title in VIEW_NAMES.items():
            self.view_picker.addItem(tr("視点：")+title, key)
        self.view_picker.setCurrentIndex(0)
        bar.insertWidget(1, self.view_picker)
        self.view_picker.currentIndexChanged.connect(
            lambda index: self.model_canvas.set_view(self.view_picker.itemData(index)) if index >= 0 else None)
        self.model_canvas.view_changed.connect(self.reflect_view)
        self.dimension=QComboBox()
        self.dimension.setAccessibleName(tr("3D寸法線"))
        self.dimension.addItem(tr("寸法線を選択"),"")
        for part,name in (("wing",tr("主翼")),("horizontal_tail.planform",tr("水平尾翼"))):
            for key,title in (("span",tr("全幅")),("semispan",tr("理論半幅 SSPN")),("exposed_semispan",tr("露出半幅 SSPNE")),
                              ("root_chord",tr("翼根弦長")),("tip_chord",tr("翼端弦長"))):
                self.dimension.addItem(name+" "+title,part+"."+key)
        self.dimension.addItem(tr("原点から重心 XCG"),"reference.xcg")
        bar.addWidget(self.dimension)
        self.dimension_guide=QPushButton(tr("原典寸法図"))
        bar.addWidget(self.dimension_guide)
        self.dimension.currentIndexChanged.connect(self.display_dimension)
        self.dimension_guide.clicked.connect(self.open_dimension_guide)
        self.surface_style.currentIndexChanged.connect(
            lambda: self.model_canvas.set_surface_style(self.surface_style.currentData()))
        self.canvas = AircraftThreeView(self.model_canvas)
        self.image_settings = ProjectionImageDialog(self.canvas, self.shape)
        self.image_button = QPushButton(tr("下絵を設定…"))
        self.image_button.setToolTip(tr("各図の画像の位置、大きさ、回転角、前面・背面を設定します。"))
        self.image_button.clicked.connect(self.image_settings.show)
        bar.insertWidget(2, self.image_button)
        self.canvas.open_view.connect(self.open_projection)
        self.shape_views.addWidget(self.model_canvas)
        self.shape_views.addWidget(self.canvas)
        self.geometry_browser = GeometryBrowser(self)
        self.model_canvas.part_selected.connect(self.geometry_browser.select_part)
        self.model_canvas.translated.connect(self.geometry_browser.translate)
        self.model_canvas.lateral_translated.connect(lambda part,dy:self.geometry_browser.translate(part,0.,0.,dy))
        self.model_canvas.move_notice.connect(self.geometry_browser.note.setText)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.geometry_browser)
        split.addWidget(self.shape_views)
        split.setCollapsible(1,False)
        split.setStretchFactor(1,1)
        split.setSizes([290,770])
        sl.addWidget(split, 1)
        self.shape_hint = QLabel()
        self.shape_hint.setWordWrap(True)
        self.shape_hint.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        sl.addWidget(self.shape_hint)
        self.shape_mode.currentIndexChanged.connect(self.switch_view)
        self.drag_mode.currentIndexChanged.connect(self.change_drag_mode)
        self.switch_view(0)
        reset.clicked.connect(lambda: self.shape_views.currentWidget().fit())
        guide = QWidget()
        gl = QVBoxLayout(guide)
        self.directory = root / GUIDE_DIR
        self.pages = translated_guide(json.loads((self.directory/"guide.json").read_text(encoding="utf8"))["pages"])
        self.page = QComboBox()
        self.page.addItems([p["title"] for p in self.pages])
        self.drawing = DiagramCanvas()
        self.measure = QLabel()
        self.measure.setWordWrap(True)
        gl.addWidget(self.page)
        gl.addWidget(self.drawing,1)
        gl.addWidget(self.measure)
        tabs.addTab(guide, tr("寸法の測り方"))
        inputs = QWidget()
        il = QVBoxLayout(inputs)
        airfoil_bar = QHBoxLayout()
        il.addLayout(airfoil_bar)
        airfoil_bar.addWidget(QLabel(tr("NACA翼型")))
        self.airfoil_surface = QComboBox()
        for name, code in SURFACES.values():
            self.airfoil_surface.addItem(name, code)
        airfoil_bar.addWidget(self.airfoil_surface)
        self.airfoil_number = QLineEdit()
        color_editor(self.airfoil_number, InputKind.COMPONENT)
        self.airfoil_number.setAccessibleName(tr("NACA翼型番号"))
        self.airfoil_number.setPlaceholderText(tr("例：2412、0012、23012、65A004"))
        airfoil_bar.addWidget(self.airfoil_number, 1)
        self.airfoil_apply = QPushButton(tr("翼型を反映"))
        airfoil_bar.addWidget(self.airfoil_apply)
        self.airfoil_note = QLabel()
        self.airfoil_note.setWordWrap(True)
        il.addWidget(self.airfoil_note)
        self.airfoil_surface.currentIndexChanged.connect(self.show_airfoil)
        self.airfoil_apply.clicked.connect(self.apply_airfoil)
        self.airfoil_number.returnPressed.connect(self.apply_airfoil)
        bar = QHBoxLayout()
        il.addLayout(bar)
        self.length_units = UnitButton(tr("長さ・面積"),[(tr("デッキ指定"),None)]+[
            (unit,unit) for unit in ("m","cm","mm","ft","in")],self.refresh_fields)
        self.angle_units = UnitButton(tr("角度"),[("°","deg"),("rad","rad")],self.refresh_fields)
        self.length_units.options.triggered.connect(self.geometry_browser.refresh)
        self.angle_units.options.triggered.connect(self.geometry_browser.refresh)
        bar.addWidget(self.length_units)
        bar.addWidget(self.angle_units)
        self.weight_units = UnitButton(tr('重量'), [(tr(title), key) for title, key in WEIGHT_CHOICES], self.refresh_fields)
        bar.addWidget(self.weight_units)
        self.weight_button = QPushButton(tr('機体重量を設定…'))
        self.weight_button.clicked.connect(self.show_weight)
        bar.addWidget(self.weight_button)
        self.flight_button = QPushButton(tr('速度・高度 → Mach / Re'))
        self.flight_button.clicked.connect(self.show_flight)
        bar.addWidget(self.flight_button)
        bar.addStretch()
        il.addWidget(input_legend())
        self.cards_button = QPushButton(tr('全入力項目・制御カードを追加 / 編集（操舵・推進・地面効果など）'))
        self.cards_button.clicked.connect(self.show_cards)
        il.addWidget(self.cards_button)
        self.fields = QTableWidget(0, 4)
        self.fields.setHorizontalHeaderLabels([tr("カード"), tr("項目"), tr("入力値"), tr("数値の意味")])
        self.fields.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.fields.setColumnWidth(0,75)
        self.fields.setColumnWidth(1,80)
        self.fields.setColumnWidth(2,140)
        self.fields.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.fields.setToolTip(tr("値をダブルクリックして、選んだ単位で編集します。原文はデッキ指定単位です。"))
        il.addWidget(self.fields)
        tabs.insertTab(0,inputs, tr("入力項目"))
        tabs.setCurrentWidget(inputs)
        self.fields.cellClicked.connect(lambda row,col:self.focus_assignment(row,col,False))
        self.fields.currentCellChanged.connect(self.field_dimension)
        self.fields.cellDoubleClicked.connect(self.edit_assignment)
        self.picker.currentIndexChanged.connect(self.show_case)
        self.page.currentIndexChanged.connect(self.show_page)
        self.drawing.selected.connect(lambda key:self.explain(key, navigate=True))
        self.show_page(0)
        editor.textChanged.connect(self.refresh)
        self.refresh()

    def show_flight(self):
        from .native_flight import NativeFlightDialog
        if not hasattr(self, 'flight_dialog'):
            self.flight_dialog = NativeFlightDialog(self)
        self.flight_dialog.show()
        self.flight_dialog.raise_()

    def show_weight(self):
        self.show_cards()
        dialog = self.cards_dialog
        dialog.tabs.setCurrentIndex(0)
        dialog.group.setCurrentIndex(dialog.group.findData('FLTCON'))
        dialog.search.setText('WT')
        if dialog.weight_row is None:
            dialog.message.setText(tr('DIM を M、CM、FT、IN のいずれかに設定してください。'))
            return
        dialog.weight_unit.setCurrentIndex(dialog.weight_unit.findData(self.weight_units.value))
        row = dialog.weight_row
        dialog.table.setCurrentCell(row, 2)
        dialog.table.editItem(dialog.table.item(row, 2))

    def show_cards(self):
        from .native_cards import NativeCardsDialog
        if not hasattr(self,'cards_dialog'):
            self.cards_dialog=NativeCardsDialog(self)
        self.cards_dialog.show()
        self.cards_dialog.raise_()

    def show_page(self, index):
        page = self.pages[index]
        self.drawing.load_page(self.directory/page["svg"], page["bindings"])
        self.explain(page["bindings"][0]["key"])

    def display_dimension(self):
        key=self.dimension.currentData() or ""
        self.model_canvas.dimension=key
        self.model_canvas.update()

    def field_dimension(self,row,*_):
        item=self.fields.item(row,0)
        field=self.fields.item(row,1)
        if item and field:
            self.measure_field(item.text(),field.text())

    def measure_field(self,group,field):
        key=""
        part={"WGPLNF":"wing","HTPLNF":"horizontal_tail.planform"}.get(group)
        if part:
            key=next((part+"."+k for k,v in PLAN.items() if v==field),"")
        elif (group,field)==("SYNTHS","XCG"):
            key="reference.xcg"
        self.dimension.setCurrentIndex(max(0,self.dimension.findData(key)))

    def open_dimension_guide(self):
        key=self.dimension.currentData()
        if key:
            key=key.removesuffix(".span")+".semispan" if key.endswith(".span") else key
            for i,page in enumerate(self.pages):
                if any(b["key"]==key for b in page["bindings"]):
                    self.page.setCurrentIndex(i)
                    self.explain(key)
                    break
        self.window().tabs.setCurrentWidget(self.window().input_page)
        self.input_tabs.setCurrentIndex(1)
        self.window().raise_()
        self.window().activateWindow()

    def explain(self, key, navigate=False):
        if navigate:
            self.dimension.setCurrentIndex(max(0,self.dimension.findData(key)))
        self.guide_key = key
        field = next(b for b in self.pages[self.page.currentIndex()]["bindings"] if b["key"]==key)
        self.drawing.highlight(key)
        description = field["diagram_label"]+"　"+field["measure"]
        group, _, name = key.rpartition(".")
        target = {"wing":"WGPLNF","horizontal_tail.planform":"HTPLNF","body":"BODY",
            "reference":"SYNTHS","horizontal_tail":"SYNTHS","section":"WGSCHR",
            "horizontal_tail_section":"HTSCHR"}.get(group)
        var = PLAN.get(name,name.removesuffix("_deg").upper())
        if key in ("reference.cbarr","reference.sref"):
            target = "OPTINS"
        if key=="alpha_deg":
            target,var = "FLTCON","ALSCHD"
        if self.picker.currentIndex()>=0 and target:
            for i,f in reversed(list(enumerate(self.cases[self.picker.currentIndex()].fields))):
                if f.group==target and f.name.split("(")[0]==var:
                    description += tr('\n入力カード\u3000{0}\u3000{1} = {2}').format(target, f.name, f.value)
                    if navigate:
                        self.focus_assignment(i,1)
                    break
        self.measure.setText(description)

    def refresh(self):
        previous = self.picker.currentIndex()
        text = self.editor.toPlainText()
        self.cases = read_cases(text)
        highlight_deck(self.editor,text,self.cases)
        with QSignalBlocker(self.picker):
            self.picker.clear()
            self.picker.addItems([f"{i+1}　{c.title}" for i,c in enumerate(self.cases)])
            self.picker.setCurrentIndex(min(max(previous,0),len(self.cases)-1))
        self.show_case(self.picker.currentIndex())

    def show_case(self,index):
        case = self.cases[index] if 0<=index<len(self.cases) else None
        self.control_bar.bind(case,index)
        self.show_airfoil()
        self.refresh_fields()
        explicit_body = case and any(f.group=="BODY" for f in case.fields)
        display_case, group = powered_case(self.cases, index)
        self.propulsion = propulsion_preview(display_case, group)
        model = display_case.preview() if case and (group or not case.inherited or (case.saved_body and explicit_body)) else None
        self.preview_model = model
        self.update_profiles(display_case, model)
        self.geometry_browser.bind(case)
        self.explain(self.guide_key)
        if case is None:
            self.conditions.setText(tr("入力デッキを編集するかファイルを開いてください。"))
            self.shape_case.setText(self.conditions.text())
            return
        def schedule(key,count):
            values = case.vector("FLTCON",key)
            n = case.scalar("FLTCON",count)
            if n in range(1,401):
                values = values[:int(n)]
            return ", ".join(str(v) for v in values) or tr("このケースに明示なし")
        info = tr('Mach  {0}\u3000｜\u3000迎角 [°]  {1}').format(schedule('MACH', 'NMACH'), schedule('ALSCHD', 'NALPHA'))
        inheritance = tr("　｜　SAVE：胴体の継承入力にこのケースの変更を反映。") if model else tr("　｜　SAVE：継承元の形状を確認してください。")
        if case.inherited and group:
            inheritance = tr("　｜　SAVE：同じ単位の継承形状と、このケースの推進系を表示。")
        self.conditions.setText(info + (inheritance if case.inherited else tr('\u3000｜\u3000入力長さ {0}').format(case.unit)))
        detail = ""
        if model and explicit_body:
            body = next(c for c in model.components if c.key=="body")
            if body.status != "DRAWN":
                detail = tr("　｜　胴体を描画できません：")+"、".join(body.reasons)
            self.shape_case.setToolTip(" ".join(body.notes or body.reasons))
        else:
            self.shape_case.setToolTip("")
        self.shape_case.setText(case.title+"\n"+self.conditions.text()+detail)

    def switch_view(self, index):
        if index==0:
            self.image_button.hide()
            self.image_settings.hide()
        self.view_picker.setVisible(index==0)
        self.dimension.setVisible(index==0)
        self.dimension_guide.setVisible(index==0)
        self.shape_views.setCurrentIndex(index)
        self.drag_mode.setVisible(index==0)
        if index:
            self.image_button.show()
            self.model_canvas.cancel_move()
            self.shape_hint.setText(tr("下絵の拡縮・回転・重なり順は「下絵を設定…」から。ドラッグとホイールで図全体を操作。ダブルクリックで単独表示。 ")+self.profile_status)
        else:
            hint=(tr("クリックで部品を選択、左ドラッグで回転、ホイールで拡大・縮小。")
                  if self.drag_mode.currentData()=="rotate" else
                  tr("部品を左ドラッグし、離して確定。Escで取消。胴体は前後のみ。"))
            self.shape_hint.setText(hint+" "+self.profile_status)
        self.shape.layout().activate()

    def reflect_view(self, key):
        with QSignalBlocker(self.view_picker):
            self.view_picker.setCurrentIndex(self.view_picker.findData(key))

    def open_projection(self, key):
        self.shape_mode.setCurrentIndex(0)
        self.model_canvas.set_view(key)
        self.model_canvas.fit()

    def change_drag_mode(self):
        self.model_canvas.set_move_mode(self.drag_mode.currentData())
        self.switch_view(self.shape_mode.currentIndex())

    def update_profiles(self, case, model):
        codes = {}
        self.shape_panels, self.panel_notices = display_panels(case, model)
        if model:
            drawn = {p.part for p in self.shape_panels}
            for part, (_, surface) in SURFACES.items():
                if part in drawn:
                    cards = case.airfoil_cards(surface)
                    code = cards[0].value[9:].strip().upper() if len(cards) == 1 else ""
                    try:
                        if code and naca_card(surface,code)[7] == cards[0].value[7]:
                            codes[part] = code
                    except ValueError:
                        pass  # Unknown or incomplete raw card: keep the reference plane.
        wanted = set(codes.values())
        for code in self.profile_jobs.keys() - wanted:
            self.profile_jobs.pop(code).cancel()
        self.profile_codes = codes
        self.profiles = {c:p for c,p in self.profiles.items() if c in wanted}
        for code in wanted - self.profiles.keys() - self.profile_jobs.keys():
            self.profile_jobs[code] = _section_reader.submit(section_coordinates,self.root,code)
        self.collect_profiles()

    def collect_profiles(self):
        for code, job in list(self.profile_jobs.items()):
            if job.done():
                del self.profile_jobs[code]
                try:
                    self.profiles[code] = job.result()
                except (OSError, ValueError, RuntimeError, KeyError):
                    self.profiles[code] = None
        profiles = {}
        labels = []
        for part, code in self.profile_codes.items():
            if self.profiles.get(code):
                profiles[part] = self.profiles[code]
                state = tr("断面表示")
            else:
                state = tr("読込中") if code in self.profile_jobs else tr("取得失敗・基準面表示")
            labels.append(f"{SURFACES[part][0]} NACA {code}（{state}）")
        twists = {p.part:p.twist for p in self.shape_panels if p.twist}
        if twists:
            labels.append(tr("翼端ねじり ") + "、".join(f"{SURFACES[p][0]} {a:g}°" for p,a in twists.items())
                          + tr("（表示は1/4翼弦まわり・翼幅方向に線形）"))
        control=None
        device=self.control_bar.device
        row=self.control_bar.angles.currentIndex()
        if device and row>=0:
            case=self.cases[self.control_bar.bound_index]
            if any(p.part==control_host(device.kind) for p in self.shape_panels):
                control=(device,METRES[case.unit],row)
                labels.append(f"{tr(DEVICE_NAMES[device.kind])} {device.angle_label(row)}")
                labels.append(tr("破線：ヒンジ線／後縁下げが正"))
            else:
                labels.append(tr('{0}未描画：取付位置や翼形状を確認してください。').format(tr(DEVICE_NAMES[device.kind])))
        self.model_canvas.set_model(self.preview_model, profiles, self.shape_panels, control, self.propulsion)
        self.profile_status = " / ".join([*self.propulsion.notices, *labels, *self.panel_notices, tr("翼型未指定・未対応は基準面。")])
        self.switch_view(self.shape_mode.currentIndex())
        if self.profile_jobs:
            self.profile_timer.start()
        else:
            self.profile_timer.stop()

    def poll_profiles(self):
        if any(job.done() for job in self.profile_jobs.values()):
            self.collect_profiles()

    def show_shape(self):
        self.shape.showNormal()
        self.shape.raise_()

    def show_airfoil(self):
        index = self.picker.currentIndex()
        case = self.cases[index] if 0 <= index < len(self.cases) else None
        cards = case.airfoil_cards(self.airfoil_surface.currentData()) if case else []
        self.airfoil_number.setText(cards[-1].value[9:].strip() if cards else "")
        self.airfoil_apply.setEnabled(len(cards) <= 1)
        if len(cards) > 1:
            message = tr("同じ翼面に複数のNACAカードがあります。入力デッキで確認してください。")
        elif cards:
            message = tr("このケースの指定　") + cards[0].value.strip()
        elif case and case.inherited:
            message = tr("このケースでの明示指定はありません。SAVE継承元を確認してください。")
        else:
            message = tr("対象の翼面と番号を選び、現在のケースに反映してください。")
        self.airfoil_note.setText(message)

    def apply_airfoil(self):
        surface = self.airfoil_surface.currentData()
        try:
            card = naca_card(surface, self.airfoil_number.text())
        except ValueError as exc:
            self.airfoil_note.setText(tr(str(exc)))
            return
        text = self.editor.toPlainText()
        index = self.picker.currentIndex()
        case = self.cases[index] if 0 <= index < len(self.cases) else None
        cards = case.airfoil_cards(surface) if case else []
        if len(cards) > 1:
            self.show_airfoil()
            return
        if cards:
            start, end = cards[0].start, cards[0].end
            if text[start:end].rstrip() == card:
                return
        else:
            start = end = case.insert_at if case else len(text)
            card = ("\n" if start and text[start-1] != "\n" else "") + card + "\n"
        cursor = self.editor.textCursor()
        cursor.setPosition(len(text[:start].encode("utf-16-le"))//2)
        cursor.setPosition(len(text[:end].encode("utf-16-le"))//2, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(card)

    def field_display(self,case,field):
        kind, meaning = definition(field)
        meaning = tr(meaning)
        factor, unit = units(kind,case.unit,self.length_units.value,self.angle_units.value,self.weight_units.value)
        try:
            value = converted(field.value,factor)
        except ValueError:
            return field.value,1.0,tr("原文"),meaning
        return value,factor,unit,meaning

    def refresh_fields(self,*_):
        index = self.picker.currentIndex()
        case = self.cases[index] if 0<=index<len(self.cases) else None
        fields = case.fields if case else []
        self.fields.setRowCount(len(fields))
        for row,field in enumerate(fields):
            value,_,unit,meaning = self.field_display(case,field)
            for col,label in enumerate((field.group,field.name,(value+" "+unit).strip(),meaning)):
                item = QTableWidgetItem(label)
                item.setToolTip(label)
                if col==2:
                    color_item(item,input_kind(field.group,field.name))
                self.fields.setItem(row,col,item)
        self.fields.resizeRowsToContents()

    def focus_assignment(self,row,col,focus=True):
        f = self.cases[self.picker.currentIndex()].fields[row]
        text = self.editor.toPlainText()
        # QTextCursor positions are UTF-16 units, including in an unfinished deck.
        pos = lambda i: len(text[:i].encode("utf-16-le"))//2
        cursor = self.editor.textCursor()
        cursor.setPosition(pos(f.start))
        cursor.setPosition(pos(f.end), QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        if focus:
            self.editor.setFocus()

    def edit_assignment(self,row,col):
        case = self.cases[self.picker.currentIndex()]
        field = case.fields[row]
        shown,factor,unit,meaning = self.field_display(case,field)
        value = edit_text(self, field.group, tr('{0}\u3000{1}\u3000{2}（配列はカンマ区切り）').format(field.name, meaning, unit),
                          shown, input_kind(field.group,field.name), multiline=True)
        if value is not None and value != shown:
            try:
                if definition(field)[0] == 'weight' and case.unit not in ('ft','in','m','cm'):
                    raise ValueError(tr('WT の入力には有効な DIM が必要です。'))
                native = (weight_value(value, unit, deck_force_unit(case.unit))
                          if definition(field)[0] == 'weight' else converted(value, 1/factor))
                self.replace_assignment(row,native, wrap=factor!=1.0)
            except ValueError as exc:
                QMessageBox.warning(self,tr("入力カード"),tr(str(exc)))

    def replace_assignment(self,row,value,*,wrap=False):
        field = self.cases[self.picker.currentIndex()].fields[row]
        text = self.editor.toPlainText()
        if not value.strip() or not value.isascii() or any(c in value for c in "$="):
            raise ValueError(tr("ASCIIの値を入力してください。カード構造は原文で編集できます。"))
        decimal = decimal_field(field.group, field.name, value)
        wrap = wrap or decimal != value
        value = decimal
        start = text.rfind("\n",0,field.start)+1
        end = text.find("\n",field.end)
        prefix = text[start:field.start]
        suffix = text[field.end:end if end>=0 else None]
        if wrap and "," in value:
            tokens = [v.strip() for v in value.split(",")]
            lines = [prefix]
            target = field.name
            for i,token in enumerate(tokens):
                final = i==len(tokens)-1
                if len(lines[-1])+len(token)+(len(suffix) if final else 1)>80:
                    if not i:
                        raise ValueError(tr("先頭の値が80桁に収まりません。入力カードを分けてください。"))
                    lines.append("  " + target + "=")
                lines[-1] += token+("" if final else ",")
                target = next_array_field(target, token)
            value = "\n".join(lines)[len(prefix):]
        lines = (prefix+value+suffix).splitlines()
        if any(len(line)>80 for line in lines):
            raise ValueError(tr("カードが80桁を超えます。配列値をカンマの後で改行してください。"))
        self.focus_assignment(row,1)
        self.editor.textCursor().insertText(value)


class ResultTree(QTreeWidget):
    def __init__(self, picker):
        super().__init__()
        self.setHeaderLabel(tr("ケース → 飛行条件 → 機体構成 → 出力表"))
        self.setIndentation(12)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.picker = picker
        self.leaves = []
        self.currentItemChanged.connect(self.activate_leaf)
        picker.currentIndexChanged.connect(self.follow_table)

    def reset_tables(self):
        self.leaves.clear()
        self.clear()

    def populate(self, tables, labels):
        self.reset_tables()
        cases = {}
        for i, table in enumerate(tables):
            flights = cases.setdefault(table.context.get("case_id"), {})
            groups = flights.setdefault(condition(table), {})
            groups.setdefault(labels[i].scope, []).append(i)
        self.leaves = [None] * len(tables)

        def branch(parent, title):
            node = QTreeWidgetItem(parent, [title])
            node.setFlags(node.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            return node

        for title, flights in cases.items():
            case_node = branch(self.invisibleRootItem(), case_label(title))
            case_node.setToolTip(0, title or tr("ケース名未指定"))
            for groups in flights.values():
                first = next(iter(groups.values()))[0]
                flight = flight_label(tables[first])
                flight_node = branch(case_node, flight)
                flight_node.setToolTip(0, flight)
                for scope in CATEGORIES:
                    if scope not in groups:
                        continue
                    group_node = branch(flight_node, scope)
                    group_node.setToolTip(0, CATEGORY_HELP[scope])
                    if scope == WHOLE:
                        font = group_node.font(0)
                        font.setBold(True)
                        group_node.setFont(0, font)
                    for i in groups[scope]:
                        short_kind = SHORT_KINDS.get(tables[i].kind, labels[i].kind)
                        caption = "　".join(filter(None, (tr('表{0}').format(i + 1), labels[i].power, short_kind, labels[i].configuration)))
                        item = QTreeWidgetItem(group_node, [caption])
                        item.setData(0,Qt.ItemDataRole.UserRole,i)
                        item.setToolTip(0, labels[i].caption(i+1)+"\n"+self.picker.itemData(i,Qt.ItemDataRole.ToolTipRole))
                        self.leaves[i] = item
                    group_node.setExpanded(True)
        self.follow_table(self.picker.currentIndex())

    def activate_leaf(self,item,previous):
        if item is not None:
            index = item.data(0,Qt.ItemDataRole.UserRole)
            if index is not None:
                self.picker.setCurrentIndex(index)

    def follow_table(self,index):
        if 0<=index<len(self.leaves):
            item = self.leaves[index]
            self.setCurrentItem(item)
            self.scrollToItem(item)
            self.horizontalScrollBar().setValue(0)
