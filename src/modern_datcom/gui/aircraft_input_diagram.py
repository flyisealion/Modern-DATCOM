"""Read-only measurement guide with navigation into the existing central draft."""
from ..ui_language import LANGUAGE, tr, translated_guide
from xml.etree import ElementTree
from PySide6.QtCore import QByteArray
import html
import json
from pathlib import Path
from PySide6.QtCore import Qt,Signal,QRectF,QUrl
from PySide6.QtGui import QColor,QPen,QBrush,QFont,QDesktopServices,QPainter,QPixmap
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
    QPushButton,QSplitter,QListWidget,QTextBrowser,QGraphicsView,QGraphicsScene,
    QGraphicsEllipseItem,QGraphicsSimpleTextItem,QWidget,QTabWidget)

GUIDE_DIR='data/gui/aircraft_input_guide'

def runtime_files(root):
    root=Path(root)
    data=json.loads((root/GUIDE_DIR/'guide.json').read_text(encoding='utf8'))
    return [root/GUIDE_DIR/'guide.json',*[root/GUIDE_DIR/p['svg'] for p in data['pages']],
            *[root/GUIDE_DIR/p['image'] for p in data['original_pages']]]


class OriginalFigureCanvas(QGraphicsView):
    """Literal local reference page, no input markers or geometry calculations."""
    def __init__(self):
        super().__init__();self.setScene(QGraphicsScene(self))
        self.setAccessibleName(tr('Digital DATCOM原典の図と定義表。拡大・移動できます。'))
        self.setBackgroundBrush(QBrush(QColor('white')))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def load_page(self,path):
        pixmap=QPixmap(str(path))
        if pixmap.isNull():raise ValueError('Missing DATCOM original figure: '+str(path))
        self.scene().clear();self.scene().addPixmap(pixmap)
        self.scene().setSceneRect(QRectF(pixmap.rect()));self.fit_diagram()

    def fit_diagram(self):self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.fit_diagram()

class DiagramCanvas(QGraphicsView):
    selected=Signal(str)

    def __init__(self):
        super().__init__();self.setScene(QGraphicsScene(self));self.markers={}
        self.setAccessibleName(tr('機体寸法の説明図。番号を選択。右の一覧からも選択できます。'))
        self.setBackgroundBrush(QBrush(QColor('white')))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumSize(420,270);self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

    def load_page(self,path,bindings):
        self.scene().clear();self.markers={}
        item=QGraphicsSvgItem(str(path))
        if LANGUAGE == "en":
            xml = ElementTree.parse(path)
            for node in xml.iter():
                if node.text and node.tag.rsplit("}", 1)[-1] in ("text", "tspan", "title", "desc"):
                    node.text = tr(node.text)
            item.renderer().load(QByteArray(ElementTree.tostring(xml.getroot(), encoding="utf-8")))
        if not item.renderer().isValid():raise ValueError('Invalid input-guide SVG: '+str(path))
        self.scene().addItem(item);self.scene().setSceneRect(QRectF(0,0,840,500))
        for row in bindings:
            x,y=row['xy'];circle=QGraphicsEllipseItem(x-15,y-15,30,30)
            circle.setPen(QPen(QColor('white'),2));circle.setBrush(QBrush(QColor('#174b6b')))
            circle.setData(0,row['key']);circle.setToolTip(row['diagram_label'])
            circle.setCursor(Qt.CursorShape.PointingHandCursor);self.scene().addItem(circle)
            label=QGraphicsSimpleTextItem(row['mark'],circle);font=QFont('Segoe UI',12);font.setBold(True)
            label.setFont(font);label.setBrush(QBrush(QColor('white')))
            label.setPos(x-label.boundingRect().width()/2,y-label.boundingRect().height()/2)
            label.setData(0,row['key']);self.markers[row['key']]=circle
        self.fit_diagram()

    def fit_diagram(self):self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.fit_diagram()

    def highlight(self,key):
        for name,item in self.markers.items():
            item.setBrush(QBrush(QColor('#ba571b' if name==key else '#174b6b')))

    def mouseReleaseEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        if item and item.data(0):self.selected.emit(str(item.data(0)))
        super().mouseReleaseEvent(event)

class AircraftInputDiagram(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.root=Path(owner.root)
        self.data=translated_guide(json.loads((self.root/GUIDE_DIR/'guide.json').read_text(encoding='utf8')))
        self.setWindowTitle(tr('機体寸法のポンチ絵 — DATCOM原典と入力欄'));self.resize(1240,820)
        self.setMinimumSize(780,600)
        layout=QVBoxLayout(self)
        heading=QLabel(tr('① 図の番号／一覧を選ぶ　→　② 測定方法を確認　→　③「入力欄へ移動」'))
        heading.setWordWrap(True);layout.addWidget(heading)
        note=QLabel(tr('Digital DATCOM Volume IのFigures 5–8に沿う説明図です。「原典図」で元の図・定義表も確認できます。'
                    ' 入力中の形状を描く3面図とは別です。原典の全機能への対応を意味しません。'))
        note.setWordWrap(True);layout.addWidget(note)
        self.tabs=QTabWidget();layout.addWidget(self.tabs,1)
        page=QWidget();content=QVBoxLayout(page);bar=QHBoxLayout()
        self.page_picker=QComboBox();self.page_picker.setAccessibleName(tr('図の種類'))
        for p in self.data['pages']:self.page_picker.addItem(p['title'],p['id'])
        bar.addWidget(self.page_picker,1)
        for label,factor in [(tr('＋ 拡大'),1.25),(tr('－ 縮小'),.8)]:
            b=QPushButton(label);b.clicked.connect(lambda _,v=factor:self.canvas.scale(v,v));bar.addWidget(b)
        fit=QPushButton(tr('全体表示'));fit.clicked.connect(lambda:self.canvas.fit_diagram());bar.addWidget(fit)
        original=QPushButton(tr('原典図を確認'));original.clicked.connect(lambda:self.tabs.setCurrentIndex(1));bar.addWidget(original)
        content.addLayout(bar);split=QSplitter();self.canvas=DiagramCanvas();split.addWidget(self.canvas)
        self.fields=QListWidget();self.fields.setAccessibleName(tr('図の番号と実際の入力欄'))
        self.fields.setMinimumWidth(280);split.addWidget(self.fields);split.setSizes([820,340]);content.addWidget(split,1)
        self.details=QTextBrowser();self.details.setOpenExternalLinks(False);self.details.setMaximumHeight(215)
        self.details.setMinimumHeight(155);content.addWidget(self.details)
        nav=QHBoxLayout();self.target=QComboBox();self.target.setAccessibleName(tr('移動する入力欄'))
        nav.addWidget(self.target,1);self.go=QPushButton(tr('入力欄へ移動'));self.go.clicked.connect(self.navigate)
        nav.addWidget(self.go);content.addLayout(nav);self.tabs.addTab(page,tr('図から入力する'))
        original_page=QWidget();original_layout=QVBoxLayout(original_page);original_bar=QHBoxLayout()
        self.original_picker=QComboBox();self.original_picker.setAccessibleName(tr('DATCOM原典図の選択'))
        for p in self.data['original_pages']:self.original_picker.addItem(p['figure']+' — '+p['title'],p['id'])
        original_bar.addWidget(self.original_picker,1)
        self.original_canvas=OriginalFigureCanvas()
        for label,factor in [(tr('＋ 拡大'),1.4),(tr('－ 縮小'),1/1.4)]:
            b=QPushButton(label);b.clicked.connect(lambda _,v=factor:self.original_canvas.scale(v,v));original_bar.addWidget(b)
        original_fit=QPushButton(tr('全体表示'));original_fit.clicked.connect(self.original_canvas.fit_diagram)
        original_bar.addWidget(original_fit);original_layout.addLayout(original_bar)
        self.original_caption=QLabel();self.original_caption.setWordWrap(True);original_layout.addWidget(self.original_caption)
        original_layout.addWidget(self.original_canvas,1)
        original_note=QLabel(tr('原典ページの画像です。未対応の折れ曲がり翼・垂直尾翼等も原図のまま含みます。'
                            ' 入力する欄は「図から入力する」で確認してください。拡大後はドラッグで移動できます。'))
        original_note.setWordWrap(True);original_layout.addWidget(original_note)
        self.tabs.addTab(original_page,tr('DATCOM原典図・定義表'))
        self.original_picker.currentIndexChanged.connect(self.change_original)
        compare=QTextBrowser();compare.setOpenExternalLinks(False)
        esc=html.escape
        compare.setHtml(tr('<h2>DATCOM原典と本ソフトの対応</h2><p>Volume Iの入力図を基準に、'
            '測定起点・寸法線・記号を合わせています。日本語、青い番号、角度・断面の拡大補助図を追加しています。</p>'
            '<table border="1" cellpadding="8"><tr><th>参照図の量</th><th>本ソフト</th><th>注意</th></tr>')+
            ''.join('<tr>'+''.join('<td>'+esc(t)+'</td>' for t in row)+'</tr>' for row in self.data['differences'])+
            '</table><p>'+esc(self.data['attribution'])+'</p><p>'+esc(self.data['source_url'])+'</p>'+
            tr('<p>原典画像は配布版に同梱し、インターネット接続なしでも確認できます。'
            '原図の数値を自動入力する機能ではありません。</p>'))
        self.tabs.addTab(compare,tr('参照図との違い・未対応項目'))
        footer=QHBoxLayout();ref=QPushButton(tr('Digital DATCOMの配布元を開く'))
        ref.clicked.connect(lambda:QDesktopServices.openUrl(QUrl(self.data['source_url'])))
        footer.addWidget(ref);footer.addStretch();close=QPushButton(tr('閉じる'));close.clicked.connect(self.hide)
        footer.addWidget(close);layout.addLayout(footer)
        self.page_picker.currentIndexChanged.connect(self.change_page)
        self.fields.currentRowChanged.connect(self.select_row);self.canvas.selected.connect(self.select_key)
        owner.draft.listeners.append(self.refresh_current)
        self.change_page(0)

    def change_page(self,index):
        self.page=self.data['pages'][index]
        source_id=self.page['source_ids'][0]
        source_index=self.original_picker.findData(source_id)
        self.original_picker.setCurrentIndex(source_index);self.change_original(source_index)
        self.canvas.load_page(self.root/GUIDE_DIR/self.page['svg'],self.page['bindings'])
        self.fields.clear()
        for row in self.page['bindings']:
            f=self.owner.guidance.fields[row['key']]
            self.fields.addItem(row['mark']+'  '+row['diagram_label']+'\n     '+f['label']['ja'])
        self.fields.setCurrentRow(0)

    def change_original(self,index):
        if index<0:return
        p=self.data['original_pages'][index]
        self.original_canvas.load_page(self.root/GUIDE_DIR/p['image'])
        self.original_caption.setText('Digital DATCOM Volume I — '+p['figure']+
            tr(' / PDF通算 ')+str(p['physical_page'])+tr('ページ / 印刷ページ ')+p['printed_page']+
            ' / AFFDL-TR-79-3032 (ADA086557)')

    def select_key(self,key):
        for i,row in enumerate(self.page['bindings']):
            if row['key']==key:self.fields.setCurrentRow(i);return

    def select_row(self,index):
        if index<0:return
        row=self.page['bindings'][index];self.canvas.highlight(row['key'])
        self.target.clear()
        for key in [row['key'],*row['related']]:
            self.target.addItem(self.owner.guidance.fields[key]['label']['ja']+' — '+key,key)
        self.refresh_current()

    def refresh_current(self,*_):
        index=self.fields.currentRow()
        if index<0:return
        row=self.page['bindings'][index];key=row['key'];f=self.owner.guidance.fields[key]
        m=self.owner.draft.metadata[key];tab=self.owner.tab_for(key,m);esc=html.escape
        unit=f['unit'];length=self.owner.draft.get('length_unit')
        suffix=(tr('（現在の長さ単位：')+(str(length) if length else tr('未選択・m/ftを選ぶ'))+'）') if 'length' in unit else ''
        value=self.owner.draft.display_text(key) if not key.startswith('derived.') else tr('既存Geometryの読取専用値')
        tail_note=tr('尾翼を入力する場合はAircraft Input上部のInclude horizontal tailを明示的に選択してください。') if key.startswith('horizontal_tail') and self.owner.draft.get('horizontal_tail') is None else ''
        self.details.setHtml('<h3 style="margin:2px">'+esc(row['mark']+'  '+f['label']['ja'])+'</h3>'+
            tr('<p><b>入力先：</b>Aircraft Input → ')+esc(tab)+' → '+esc(f['label']['ja'])+
            tr('<br><b>欄ID：</b>')+esc(key)+tr('　 <b>単位：</b>')+esc(unit+suffix)+
            tr('<br><b>測る量：</b>')+esc(row['measure'])+tr('<br><b>注意：</b>')+esc(row['note'])+
            tr('<br><b>現在の入力：</b>')+esc(value or tr('未入力'))+
            tr('<br><b>原典：</b>Digital DATCOM Volume I / ')+esc(', '.join(
                p['figure']+' (PDF '+str(p['physical_page'])+', p.'+p['printed_page']+')'
                for p in self.data['original_pages'] if p['id'] in self.page['source_ids']))+
            '</p><p>'+esc(tail_note)+'</p>')

    def navigate(self):
        key=self.target.currentData()
        if key:
            self.hide();window=self.owner.window();window.raise_();window.activateWindow()
            self.owner.navigate_key(key)
            # The common form sits inside the main window's workspace scroll.
            if hasattr(window,'workspace_scroll'):
                window.workspace_scroll.ensureWidgetVisible(self.owner.fields.get(key,self.owner))

    def show_page(self,page_id=None):
        if page_id is not None:
            index=self.page_picker.findData(page_id)
            if index>=0:self.page_picker.setCurrentIndex(index)
        self.refresh_current();self.show();self.raise_();self.canvas.fit_diagram()
