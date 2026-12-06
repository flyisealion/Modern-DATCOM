"""Native Windows-style commands shared by the workbench menus and toolbar."""
from ..ui_language import tr
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence, QPainter
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QSizePolicy, QStyle,
    QToolBar, QToolButton, QVBoxLayout)

from ..build_info import display_identity
from ..native_aircraft_examples import AIRCRAFT_EXAMPLES


class SingleLineLabel(QLabel):
    """Keep long paths and case names readable on demand without enlarging the window."""
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setTextFormat(Qt.TextFormat.PlainText)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)
        self.setAccessibleDescription(text)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        line = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.contentsRect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, line)
        painter.end()


def install_commands(w, help_text):
    """Install one QAction per operation so both entry points share enablement and shortcuts."""
    style = w.style()
    icons = QStyle.StandardPixmap

    def command(menu, text, slot, *, icon=None, short=None, shortcut=None):
        action = QAction(text, w)
        if icon is not None:
            action.setIcon(style.standardIcon(icon))
        if short:
            action.setIconText(short)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda checked=False: slot())
        menu.addAction(action)
        return action

    def toggle(menu, text, checked, handler):
        action = menu.addAction(text)
        action.setCheckable(True)
        action.setChecked(checked)
        action.toggled.connect(handler)
        return action

    def show_record(page):
        w.records.setCurrentWidget(page)
        w.tabs.setCurrentWidget(w.records)

    def show_dialog(dialog):
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    from .language_menu import add_language_menu
    menu = w.menuBar()
    files = menu.addMenu(tr("ファイル(&F)"))
    view = menu.addMenu(tr("表示(&V)"))
    analysis = menu.addMenu(tr("解析(&A)"))
    results = menu.addMenu(tr("結果(&R)"))
    help_menu = menu.addMenu(tr("ヘルプ(&H)"))

    w.language_menu = add_language_menu(w)

    w.new_action = command(files, tr("機体を新規作成…"), w.new_design,
                           shortcut=QKeySequence.StandardKey.New)
    w.open_menu = files.addMenu(style.standardIcon(icons.SP_DialogOpenButton), tr("開く"))
    w.open_button = command(w.open_menu, tr("入力ファイルを開く…"), w.open_deck,
                            icon=icons.SP_DialogOpenButton, shortcut=QKeySequence.StandardKey.Open)
    w.samples_menu = QMenu(tr("サンプルデータ"), w.open_menu)
    w.open_menu.addMenu(w.samples_menu)
    w.sample_actions = {model.filename: command(w.samples_menu, model.title,
                        lambda model=model: w.open_sample(model)) for model in AIRCRAFT_EXAMPLES}
    w.save_button = command(files, tr("入力を保存…"), w.save_deck, short=tr("保存"),
                            icon=icons.SP_DialogSaveButton, shortcut=QKeySequence.StandardKey.Save)
    w.json_button = command(files, tr("既存の機体JSONから作成…"), w.open_aircraft_json)
    files.addSeparator()
    command(files, tr("終了"), w.close, shortcut="Alt+F4")

    w.open_shape = command(view, tr("入力形状を別ウィンドウで表示"), w.inspector.show_shape,
                           icon=icons.SP_DesktopIcon, short=tr("3D形状"))
    w.raw_toggle = toggle(view, tr("入力カード原文を表示"), True, w.editor.setVisible)
    w.tree_toggle = toggle(view, tr("結果のケースツリーを表示"), True, w.show_result_tree)
    w.show_result_tree(True)

    w.check_action = command(analysis, tr("計算前チェック"), w.show_check, icon=icons.SP_DialogApplyButton,
                             short=tr("入力チェック"))
    w.run_button = command(analysis, tr("Original DATCOMで計算"), w.start_run,
                           icon=icons.SP_MediaPlay, short=tr("計算"), shortcut="F5")
    w.all_controls_button = command(analysis, tr("舵角別の全機解析"), w.run_all_controls)
    w.cancel_button = command(analysis, tr("計算を中止"), w.cancel_run, icon=icons.SP_MediaStop, short=tr("中止"))
    w.cancel_button.setEnabled(False)
    analysis.addSeparator()
    w.fixed_stick = toggle(analysis, tr("舵固定の中立点・静的余裕を追加解析"), False, w.invalidate_input)
    w.cg_button = command(analysis, tr("重心範囲の条件…"), w.edit_cg_limits)
    w.free_cg_button = command(analysis, tr("舵自由・重心限界図…"), w.show_free_cg)
    w.polar_button = analysis.addMenu(tr("固定舵角ポーラ CSV"))
    command(w.polar_button, tr("現在の全機条件でCSV雛形を保存…"), w.save_polar_template)
    command(w.polar_button, tr("全機 CM・CN を読み込む…"), w.choose_fixed_polar)
    command(w.polar_button, tr("読み込みを解除"), lambda: w.set_fixed_polar(None))

    settings = QDialog(w)
    settings.setWindowTitle(tr("計算エンジン・実行設定"))
    form = QFormLayout(settings)
    w.engine_label = QLabel()
    w.engine_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    form.addRow(tr("使用中のエンジン"), w.engine_label)
    engines = QHBoxLayout()
    w.engine_button = QPushButton(tr("別のDATCOM exeを選択…"))
    w.engine_button.clicked.connect(w.choose_engine)
    engines.addWidget(w.engine_button)
    w.bundled_button = QPushButton(tr("同梱エンジンに戻す"))
    w.bundled_button.clicked.connect(w.load_bundled_engine)
    engines.addWidget(w.bundled_button)
    form.addRow(engines)
    w.timeout = QDoubleSpinBox()
    w.timeout.setRange(1, 3600)
    w.timeout.setValue(60)
    w.timeout.setSuffix(tr(" 秒"))
    form.addRow(tr("実行タイムアウト"), w.timeout)
    close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    close.rejected.connect(settings.close)
    form.addRow(close)
    analysis.addSeparator()
    command(analysis, tr("計算エンジン・実行設定…"), lambda: show_dialog(settings))

    command(results, tr("結果・グラフを表示"), lambda: w.tabs.setCurrentWidget(w.results_page))
    command(results, tr("縦安定・設計比較"), lambda: w.tabs.setCurrentWidget(w.study))
    results.addSeparator()
    command(results, tr("ログ・警告"), lambda: show_record(w.logs))
    command(results, tr("計算の根拠"), lambda: show_record(w.details))
    command(results, tr("原文出力"), lambda: show_record(w.raw_output))
    results.addSeparator()
    w.excel_button = command(results, tr("全ケースをExcelに保存…"), w.export_excel_current,
                             icon=icons.SP_ArrowDown, short=tr("Excel出力"))
    w.export_button = command(results, tr("CSV・JSON・原文を一式保存…"), w.export_current)
    for action in (w.excel_button, w.export_button):
        action.setEnabled(False)

    guide = QDialog(w)
    guide.setWindowTitle(tr("使い方・適用範囲"))
    guide.resize(740, 520)
    QVBoxLayout(guide).addWidget(help_text)
    command(help_menu, tr("使い方・適用範囲"), lambda: show_dialog(guide), shortcut="F1")
    command(help_menu, tr("バージョン情報…"), lambda: QMessageBox.about(
        w, "Modern DATCOM", display_identity(w.build_info) + "\n" + w.engine_label.text()))

    bar = QToolBar(tr("標準ツールバー"), w)
    bar.setObjectName("workbenchToolbar")
    bar.setMovable(False)
    bar.setIconSize(QSize(16, 16))
    bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    w.addToolBar(bar)
    w.open_tool = QToolButton(bar)
    w.open_tool.setText(w.open_menu.title())
    w.open_tool.setIcon(w.open_menu.icon())
    w.open_tool.setToolButtonStyle(bar.toolButtonStyle())
    w.open_tool.setMenu(w.open_menu)
    w.open_tool.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    bar.addWidget(w.open_tool)
    bar.addAction(w.save_button)
    for group in ((w.open_shape,), (w.check_action, w.run_button, w.cancel_button), (w.excel_button,)):
        bar.addSeparator()
        bar.addActions(group)
    run = bar.widgetForAction(w.run_button)
    modes = QMenu(run)
    modes.addAction(w.run_button)
    modes.addAction(w.all_controls_button)
    modes.addSeparator()
    modes.addAction(w.fixed_stick)
    run.setMenu(modes)
    run.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
    for action in (w.open_button, w.save_button, w.check_action, w.run_button, w.cancel_button,
                   w.open_shape, w.excel_button):
        action.setToolTip(action.text() + (f" ({action.shortcut().toString()})" if action.shortcut() else ""))

    w.status = SingleLineLabel()
    w.status.setAccessibleName(tr("解析状態"))
    w.statusBar().addWidget(w.status, 1)
    identity = QLabel(f"Modern DATCOM  {w.build_info['version']}")
    identity.setToolTip(display_identity(w.build_info))
    w.statusBar().addPermanentWidget(identity)
