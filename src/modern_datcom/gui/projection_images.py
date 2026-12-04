"""User-supplied drawing references, positioned in the aircraft projection plane."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QImage, QImageReader
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout)

from .shape_3d import VIEW_NAMES


@dataclass
class ProjectionImage:
    image: QImage
    filename: str
    horizontal: float       # Image centre, metres from the aircraft datum, screen-right positive.
    vertical: float         # Screen-up positive.
    width: float            # Width in metres, preserving image aspect ratio.
    opacity: float = .55


AXES = {"top": ("+Y", "−X"), "front": ("−Y", "+Z"), "left": ("+X", "+Z")}


def read_image(path):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    if image.isNull():
        raise ValueError(f"{Path(path).name}: {reader.errorString()}")
    return image


def save_settings(path, layers):
    items = {}
    for view, layer in layers.items():
        try:
            filename = os.path.relpath(layer.filename, path.parent)
        except ValueError:  # Different Windows drives.
            filename = layer.filename
        items[view] = dict(file=filename, horizontal=layer.horizontal, vertical=layer.vertical,
                           width=layer.width, opacity=layer.opacity)
    path.write_text(json.dumps({"format":"datcom-underlay/1","views":items},
                               ensure_ascii=False,indent=2),encoding="utf8")


def load_settings(path):
    doc = json.loads(path.read_text(encoding="utf8"))
    if not isinstance(doc,dict) or doc.get("format") != "datcom-underlay/1" or not isinstance(doc.get("views"),dict):
        raise ValueError("Modern DATCOM の下絵設定を選択してください。")
    layers = {}
    for view,item in doc["views"].items():
        if view not in AXES or not isinstance(item,dict) or not isinstance(item.get("file"),str):
            raise ValueError("下絵の投影面または画像ファイルを確認してください。")
        values = [item.get(k) for k in ("horizontal","vertical","width","opacity")]
        if (not all(type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e8 for v in values)
                or values[2]<.000001 or not 0<=values[3]<=1):
            raise ValueError("下絵の位置、画像全幅、不透明度を確認してください。")
        image_path = path.parent/item["file"]
        if image_path.drive.startswith("\\\\"):
            raise ValueError("画像をローカルドライブに置いてください。")
        layers[view] = ProjectionImage(read_image(image_path),str(image_path.resolve()),*values)
    return layers


class ProjectionImageDialog(QDialog):
    def __init__(self, canvas, parent):
        super().__init__(parent)
        self.canvas = canvas
        self.setWindowTitle("三面図の下絵")
        layout = QVBoxLayout(self)
        self.view = QComboBox()
        for key in AXES:
            self.view.addItem(VIEW_NAMES[key], key)
        layout.addWidget(self.view)
        buttons = QHBoxLayout()
        load = QPushButton("画像を開く…")
        self.remove = QPushButton("この図の下絵を外す")
        buttons.addWidget(load)
        buttons.addWidget(self.remove)
        layout.addLayout(buttons)
        self.filename = QLabel()
        self.filename.setWordWrap(True)
        layout.addWidget(self.filename)
        self.form = QFormLayout()
        layout.addLayout(self.form)
        self.controls = {}
        for key, label, low, high, suffix in (
            ('horizontal','画像中心・横',-1e8,1e8,' m'), ('vertical','画像中心・縦',-1e8,1e8,' m'),
            ('width','画像全幅',.000001,1e8,' m'), ('opacity','不透明度',0,100,' %')):
            box = QDoubleSpinBox()
            box.setDecimals(0 if key == 'opacity' else 6)
            box.setRange(low, high)
            box.setSingleStep(5 if key == 'opacity' else .1)
            box.setSuffix(suffix)
            box.setKeyboardTracking(False)
            self.controls[key] = box
            self.form.addRow(label, box)
            box.valueChanged.connect(lambda value,k=key: self.change(k,value))
        help_text = QLabel("位置は機体の共通原点からの距離です。画像全幅に実寸を入れると縮尺が合います。\n"
                           "図の上で Shift＋ドラッグすると下絵が移動し、Shift＋ホイールで倍率を調整できます。")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        files = QHBoxLayout()
        save = QPushButton("下絵設定を保存…")
        restore = QPushButton("下絵設定を開く…")
        files.addWidget(save)
        files.addWidget(restore)
        layout.addLayout(files)
        save.clicked.connect(lambda: self.settings_file(True))
        restore.clicked.connect(lambda: self.settings_file(False))
        self.view.currentIndexChanged.connect(self.refresh)
        self.remove.clicked.connect(lambda: self.canvas.remove_image(self.view.currentData()))
        load.clicked.connect(self.choose)
        canvas.images_changed.connect(self.refresh)
        self.refresh()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "三面図の下絵を開く", "",
                                             "画像 (*.png *.jpg *.jpeg *.bmp);;すべてのファイル (*)")
        if not path:
            return
        try:
            self.canvas.set_image(self.view.currentData(), read_image(path), path)
        except ValueError as exc:
            QMessageBox.warning(self, "画像を開けません", str(exc))

    def settings_file(self, save):
        chooser = QFileDialog.getSaveFileName if save else QFileDialog.getOpenFileName
        path,_ = chooser(self,"三面図の下絵設定","","下絵設定 (*.json)")
        if not path:
            return
        try:
            if save:
                save_settings(Path(path),self.canvas.images)
            else:
                self.canvas.images = load_settings(Path(path))
                self.canvas.images_changed.emit()
                self.canvas.update()
        except (ValueError,OSError,OverflowError) as exc:
            QMessageBox.warning(self,"下絵設定",str(exc))

    def refresh(self):
        view = self.view.currentData()
        layer = self.canvas.images.get(view)
        self.filename.setText(Path(layer.filename).name if layer else "下絵は未設定です")
        self.remove.setEnabled(layer is not None)
        for key, axis in zip(('horizontal','vertical'), AXES[view]):
            self.form.labelForField(self.controls[key]).setText(f"画像中心 {axis} 方向")
        for key, box in self.controls.items():
            box.setEnabled(layer is not None)
            with QSignalBlocker(box):
                value = getattr(layer,key) if layer else 0.
                box.setValue(100*value if key=='opacity' else value)

    def change(self, key, value):
        layer = self.canvas.images.get(self.view.currentData())
        if layer:
            setattr(layer,key,value / 100 if key=='opacity' else value)
            self.canvas.update()
