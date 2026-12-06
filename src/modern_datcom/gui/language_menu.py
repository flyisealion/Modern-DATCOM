"""Discoverable even when the current interface language is unfamiliar."""
import sys
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMessageBox

from ..ui_language import LANGUAGE, save_language


def add_language_menu(window):
    menu = window.menuBar().addMenu("Language / 言語")
    choices = QActionGroup(menu)
    for code, title in (("ja", "日本語"), ("en", "English")):
        action = menu.addAction(title)
        action.setData(code)
        action.setCheckable(True)
        choices.addAction(action)
        action.setChecked(code == LANGUAGE)

    def choose(action):
        if save_language(action.data()):
            if action.data() != LANGUAGE:
                if not window.editor.toPlainText() and window.worker is None and not window.last_run:
                    program = sys.executable
                    args = [] if getattr(sys, "frozen", False) else [
                        str(Path(__file__).resolve().parents[3] / "scripts/run_gui.py")]
                    # Installed console entry points may not have a source checkout.
                    if args and not Path(args[0]).is_file():
                        args = ["-m", "modern_datcom.gui.original_app"]
                    if QProcess.startDetached(program, args)[0]:
                        window.close()
                        return
                QMessageBox.information(window, "Language / 言語",
                    "English will be used the next time you start Modern DATCOM."
                    if action.data() == "en" else "次回の起動から日本語で表示します。")
        else:
            QMessageBox.warning(window, "Language / 言語",
                                "Could not save the language setting. / 言語設定を保存できません。")
            for item in choices.actions():
                item.setChecked(item.data() == LANGUAGE)
    choices.triggered.connect(choose)
    return menu
