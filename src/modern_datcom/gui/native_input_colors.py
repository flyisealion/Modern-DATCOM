"""Colour cues for the two ways to specify values in the Original workbench."""
from ..ui_language import tr
from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QDialog, QInputDialog, QLabel, QTextEdit

from ..native_geometry_edit import ENGINE_FIELDS, GROUPS, LOCATIONS, STATIONS, surface_fields


class InputKind(Enum):
    COMPONENT = (tr("部品設定と連動"), "#d8effa", "#123b52")
    SEPARATE = (tr("個別入力"), "#fff0cc", "#493308")

    def __init__(self, label, background, foreground):
        self.label = label
        self.background = background
        self.foreground = foreground

    def colors(self):
        return f"background-color:{self.background}; color:{self.foreground}"


# Only fields the part editors can actually write. For example XW and XCG
# share a namelist, but dragging a wing never determines the centre of gravity.
_COMPONENT_FIELDS = {key for part in LOCATIONS for key in surface_fields(part)}
_COMPONENT_FIELDS.update((GROUPS[part], "TYPE") for part in LOCATIONS)
_COMPONENT_FIELDS.update((GROUPS[part], key) for part, fields in ENGINE_FIELDS.items() for key in fields)
_COMPONENT_FIELDS.update(("BODY", key) for key in (*STATIONS, "NX"))


def input_kind(group, name):
    if group == "NACA" or (group, name.partition("(")[0]) in _COMPONENT_FIELDS:
        return InputKind.COMPONENT
    return InputKind.SEPARATE


def input_legend():
    legend = QLabel(tr("入力値の色　") + "　".join(
        f'<span style="{kind.colors()}">　{kind.label}　</span>' for kind in InputKind))
    legend.setToolTip(tr("水色：部品エディターで設定する寸法・取付位置・断面・翼型。"
                      "淡黄色：飛行条件・重心・基準量・翼型の空力特性など、個別に指定する値。"))
    return legend


def color_item(item, kind):
    item.setBackground(QColor(kind.background))
    item.setForeground(QColor(kind.foreground))
    description = f"{kind.label}　{item.text()}"
    item.setToolTip(description)
    item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, description)


def color_editor(widget, kind):
    widget.setStyleSheet(f"QLineEdit:enabled, QPlainTextEdit:enabled {{ {kind.colors()} }}")
    widget.setAccessibleDescription(kind.label)


def edit_text(parent, title, prompt, value, kind, multiline=False):
    dialog = QInputDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(f"【{kind.label}】{prompt}")
    dialog.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput, multiline)
    dialog.setTextValue(value)
    color_editor(dialog, kind)
    value = dialog.textValue() if dialog.exec() == QDialog.DialogCode.Accepted else None
    dialog.deleteLater()
    return value


def highlight_deck(editor, text, cases):
    selections = []
    formats = {}
    for kind in InputKind:
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(kind.background))
        fmt.setForeground(QColor(kind.foreground))
        formats[kind] = fmt
    # DATCOM decks are ASCII. In a partially edited deck a non-BMP character
    # occupies two Qt cursor positions; convert offsets once in that case.
    offsets = None
    if not text.isascii() and any(ord(c)>0xffff for c in text):
        offsets = [0]
        for c in text:
            offsets.append(offsets[-1] + 1 + (ord(c)>0xffff))
    cursor = QTextCursor(editor.document())
    for case in cases:
        for field in (*case.fields, *case.airfoils):
            start = field.start + (9 if field.group=="NACA" else 0)
            if start >= field.end:
                continue
            cursor.setPosition(offsets[start] if offsets else start)
            cursor.setPosition(offsets[field.end] if offsets else field.end, QTextCursor.MoveMode.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(cursor)
            selection.format = formats[input_kind(field.group,field.name)]
            selections.append(selection)
    editor.setExtraSelections(selections)
