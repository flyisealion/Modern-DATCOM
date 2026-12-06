"""Language catalog invariants and the two user-visible settings paths."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from string import Formatter
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox
from modern_datcom import ui_language
from modern_datcom.gui.original_app import OriginalWorkbench

ROOT = Path(__file__).resolve().parents[1]


class LanguageTests(unittest.TestCase):
    def test_all_marked_literals_have_english_and_keep_arguments(self):
        catalog = ui_language.english_catalog()
        for path in (ROOT / "src/modern_datcom").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == "tr" and node.args and isinstance(node.args[0], ast.Constant)):
                    continue
                source = node.args[0].value
                with self.subTest(source=source):
                    target = catalog[source]
                    self.assertTrue(target.strip())
                    self.assertNotRegex(target, r"[ぁ-ゖァ-ヺ一-龯]|<unk>")
                    fields = lambda s: sorted((key, spec, conv) for _, key, spec, conv in Formatter().parse(s)
                                              if key is not None)
                    self.assertEqual(fields(source), fields(target))

    def test_select_language_preserves_open_document_and_saves_for_next_session(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / "settings.ini")
            def store():
                return QSettings(path, QSettings.Format.IniFormat)
            with patch.object(ui_language, "settings", store), patch.object(QMessageBox, "information"):
                window = OriginalWorkbench(ROOT)
                try:
                    deck = b"DIM M\nCASEID TEST\nNEXT CASE\n"
                    window.load_bytes(deck)
                    for action in reversed(window.language_menu.actions()):
                        action.trigger()
                        self.assertEqual(ui_language.preferred_language(), action.data())
                        self.assertEqual(window.input_bytes(), deck)
                        self.assertTrue(action.isChecked())
                finally:
                    window.close()
                    app.processEvents()

    def test_language_menu_restarts_empty_session_only(self):
        app = QApplication.instance() or QApplication([])
        from modern_datcom.gui import language_menu
        with patch.object(language_menu, "save_language", return_value=True), \
             patch.object(language_menu.QProcess, "startDetached", return_value=(True, 123)) as restart:
            window = OriginalWorkbench(ROOT)
            other = next(a for a in window.language_menu.actions() if a.data() != ui_language.LANGUAGE)
            other.trigger()
            restart.assert_called_once()
            window.close()
            app.processEvents()
