import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QToolBar, QToolButton

from modern_datcom.gui.original_app import OriginalWorkbench
from modern_datcom.native_backend import NativeRunResult
from modern_datcom.validation.parser import parse_output

ROOT = Path(__file__).resolve().parents[1]


class WorkbenchLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run_dir = Path(temp.name)
        self.w = OriginalWorkbench(ROOT, archive_root=self.run_dir)
        self.addCleanup(self.w.close)
        self.w.resize(1024, 720)
        self.w.show()
        self.app.processEvents()

    def publish(self, success=True):
        output = parse_output(ROOT / 'references/validation/windows/ex3.out') if success else None
        for log in ('stdout.log', 'stderr.log'):
            (self.run_dir / log).write_text('')
        metadata = dict(engine={}, input_sha256='input', output_sha256='output')
        result = NativeRunResult('COMPLETED' if success else 'FAILED', 'test', self.run_dir, metadata, output)
        self.w.accept_result(self.w.lifecycle.begin(), result)
        self.app.processEvents()

    def test_shared_command_states_and_toolbar_split(self):
        w = self.w
        bar = w.findChild(QToolBar)
        opener = w.open_tool
        self.assertIs(opener.menu(), w.open_menu)
        self.assertEqual(opener.popupMode(), QToolButton.ToolButtonPopupMode.InstantPopup)
        opened = []
        def on_open():
            opened.append(True)
            QTimer.singleShot(0, w.open_menu.close)
        w.open_menu.aboutToShow.connect(on_open)
        QTest.mouseClick(opener, Qt.MouseButton.LeftButton)
        self.assertEqual(opened, [True])
        w.set_running(True)
        self.assertFalse(opener.isEnabled())
        self.assertTrue(all(not a.isEnabled() for a in w.sample_actions.values()))
        w.set_running(False)
        self.assertTrue(opener.isEnabled())
        self.assertTrue(all(a.isEnabled() for a in w.sample_actions.values()))
        run = bar.widgetForAction(w.run_button)
        self.assertIs(run.defaultAction(), w.run_button)
        self.assertIn(w.all_controls_button, run.menu().actions())
        self.assertIn(w.fixed_stick, run.menu().actions())
        self.assertEqual(w.run_button.shortcut().toString(), 'F5')
        self.assertEqual(w.open_button.shortcut().toString(), 'Ctrl+O')
        self.assertFalse(w.excel_button.isEnabled())
        w.set_running(True)
        self.assertFalse(run.isEnabled())
        self.assertFalse(w.all_controls_button.isEnabled())
        self.assertFalse(w.new_action.isEnabled())
        self.assertTrue(bar.widgetForAction(w.cancel_button).isEnabled())
        w.set_running(False)
        self.assertTrue(run.isEnabled())
        self.assertFalse(bar.widgetForAction(w.cancel_button).isEnabled())

    def test_result_navigation_context_and_narrow_window(self):
        w = self.w
        self.publish()
        self.assertIs(w.tabs.currentWidget(), w.results_page)
        self.assertTrue(w.result_tree.isVisible())
        self.assertFalse(w.table_picker.isVisible())
        self.assertLessEqual(w.width(), 1024)
        self.assertLess(w.result_tree.mapTo(w, QPoint(0,0)).y(), w.height()/4)
        self.assertTrue(w.context_label.text() in w.context_label.toolTip())
        w.tree_toggle.trigger()
        self.assertTrue(w.table_picker.isVisible())
        w.table_picker.setCurrentIndex(0)
        observed = w.current_table
        w.tree_toggle.trigger()
        self.assertTrue(w.result_tree.isVisible())
        self.assertIs(w.current_table, observed)
        self.assertEqual(w.result_tree.currentItem(), w.result_tree.leaves[0])
        results = next(m for m in w.menuBar().findChildren(QMenu) if '結果' in m.title())
        next(a for a in results.actions() if a.text()=='計算の根拠').trigger()
        self.assertIs(w.tabs.currentWidget(), w.records)
        self.assertIs(w.records.currentWidget(), w.details)
        w.invalidate_input()
        self.assertFalse(w.excel_button.isEnabled())
        self.assertEqual(w.details.toPlainText(), '')
        self.assertFalse(w.table_picker.toolTip())

    def test_calculation_failure_opens_log_and_keeps_exports_disabled(self):
        self.publish(success=False)
        self.assertIs(self.w.tabs.currentWidget(), self.w.records)
        self.assertIs(self.w.records.currentWidget(), self.w.logs)
        self.assertFalse(self.w.excel_button.isEnabled())
        self.assertIn('CALCULATION_FAILED', self.w.status.text())

    def test_settings_and_help_remain_reachable(self):
        w = self.w
        analysis = next(m for m in w.menuBar().findChildren(QMenu) if '解析' in m.title())
        next(a for a in analysis.actions() if '実行設定' in a.text()).trigger()
        dialog = w.timeout.window()
        self.assertIsInstance(dialog, QDialog)
        self.assertTrue(dialog.isVisible())
        self.assertIn('SHA256', w.engine_label.text())
        w.timeout.setValue(125)
        dialog.close()
        self.assertEqual(w.timeout.value(), 125)
        w.activateWindow()
        self.app.processEvents()
        QTest.keyClick(w, Qt.Key.Key_F1)
        self.app.processEvents()
        self.assertTrue(any(d.windowTitle()=='使い方・適用範囲' and d.isVisible() for d in w.findChildren(QDialog)))
