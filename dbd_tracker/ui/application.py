"""Stage 0.17.0: an opt-in, isolated Qt Widgets executable preview."""
import os
import sys
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QPushButton, QStackedWidget, QTableView,
    QVBoxLayout, QWidget, QHeaderView, QAbstractItemView, QInputDialog)

from .services import DemoServices, PAGE_SIZE
from .theme import stylesheet
from .view_models import LatestRequest, MatchesModel

STRINGS = {
    "ru": {"overview":"Обзор", "matches":"Матчи", "demo":"Демонстрационный режим · реальные данные не используются",
        "total":"Матчей", "escape":"Побеги", "survivor":"Матчи выжившего", "review":"На проверке",
        "recent":"Последние матчи", "search":"Поиск по матчам…", "all":"Все роли",
        "killer":"Убийца", "survivor_role":"Выживший", "previous":"Назад", "next":"Далее",
        "loading":"Загрузка…", "empty":"Матчи не найдены", "error":"Не удалось загрузить",
        "collapse":"Свернуть меню", "palette":"Команды", "language":"English"},
    "en": {"overview":"Overview", "matches":"Matches", "demo":"Demo mode · no real profile data",
        "total":"Matches", "escape":"Escapes", "survivor":"Survivor matches", "review":"Needs review",
        "recent":"Recent matches", "search":"Search matches…", "all":"All roles",
        "killer":"Killer", "survivor_role":"Survivor", "previous":"Previous", "next":"Next",
        "loading":"Loading…", "empty":"No matches found", "error":"Unable to load",
        "collapse":"Collapse menu", "palette":"Commands", "language":"Русский"},
}

def label(text="", property_name=None):
    item = QLabel(text)
    if property_name:
        item.setProperty(property_name, True)
    return item

def table(model):
    view = QTableView()
    view.setModel(model)
    view.setAlternatingRowColors(True)
    view.setShowGrid(False)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(38)
    header = view.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(True)
    view.setColumnWidth(0, 74)
    view.setColumnWidth(1, 150)
    view.setColumnWidth(2, 125)
    view.setColumnWidth(3, 195)
    return view

class Shell(QMainWindow):
    def __init__(self, service, language="ru"):
        super().__init__()
        self.service = service
        self.language = language
        self.page = 0
        self.total = 0
        self.current = "overview"
        self.collapsed = False
        self.overview_loaded = False
        self.setWindowTitle("DBD Tracker | Qt 0.17.0 preview")
        self.resize(1060, 690)
        self.setMinimumSize(820, 520)
        self.setStyleSheet(stylesheet())
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setProperty("panel", True)
        self.sidebar.setFixedWidth(204)
        nav = QVBoxLayout(self.sidebar)
        nav.setContentsMargins(12, 20, 12, 12)
        nav.setSpacing(8)
        self.brand = label("DBD Tracker")
        self.brand.setStyleSheet("font-weight: 600; font-size: 18px; background: transparent;")
        nav.addWidget(self.brand)
        self.version = label("Qt preview 0.17.0", "muted")
        nav.addWidget(self.version)
        nav.addSpacing(15)
        self.nav_buttons = {}
        for key in ("overview", "matches"):
            button = QPushButton()
            button.setProperty("nav", True)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, key=key: self.navigate(key))
            self.nav_buttons[key] = button
            nav.addWidget(button)
        nav.addStretch(1)
        self.lang_button = QPushButton()
        self.lang_button.clicked.connect(self.toggle_language)
        nav.addWidget(self.lang_button)
        self.collapse_button = QPushButton("‹")
        self.collapse_button.clicked.connect(self.toggle_sidebar)
        nav.addWidget(self.collapse_button)
        layout.addWidget(self.sidebar)
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(24, 21, 24, 18)
        column.setSpacing(14)
        top = QHBoxLayout()
        self.heading = label("", "heading")
        top.addWidget(self.heading)
        top.addStretch(1)
        self.command_button = QPushButton()
        self.command_button.clicked.connect(self.command_palette)
        top.addWidget(self.command_button)
        column.addLayout(top)
        self.demo_notice = label("", "muted")
        self.demo_notice.setWordWrap(True)
        column.addWidget(self.demo_notice)
        self.stack = QStackedWidget()
        column.addWidget(self.stack, 1)
        layout.addWidget(content, 1)
        self.model = MatchesModel(language, self)
        self.recent_model = MatchesModel(language, self)
        self.overview_request = LatestRequest(self)
        self.overview_request.ready.connect(self.show_overview)
        self.overview_request.failed.connect(self.overview_error)
        self.match_request = LatestRequest(self)
        self.match_request.ready.connect(self.show_matches)
        self.match_request.failed.connect(self.match_error)
        self.stack.addWidget(self._overview_page())
        self.stack.addWidget(self._matches_page())
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(180)
        self.debounce.timeout.connect(self.load_matches)
        self.search.textChanged.connect(self.filter_changed)
        self.role.currentIndexChanged.connect(self.filter_changed)
        self.shortcuts = [QShortcut(QKeySequence("Ctrl+K"), self), QShortcut(QKeySequence("Ctrl+1"), self),
                          QShortcut(QKeySequence("Ctrl+2"), self)]
        self.shortcuts[0].activated.connect(self.command_palette)
        self.shortcuts[1].activated.connect(lambda: self.navigate("overview"))
        self.shortcuts[2].activated.connect(lambda: self.navigate("matches"))
        self.localize()
        self.navigate("overview")

    def tr_key(self, key):
        return STRINGS[self.language][key]

    def _overview_page(self):
        page = QWidget()
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(14)
        metrics = QHBoxLayout()
        self.metric_labels = {}
        for key in ("total", "escape", "survivor", "review"):
            card = QFrame()
            card.setProperty("panel", True)
            info = QVBoxLayout(card)
            info.setContentsMargins(12, 12, 12, 12)
            title = label("", "muted")
            value = label("…", "value")
            info.addWidget(title)
            info.addWidget(value)
            self.metric_labels[key] = (title, value)
            metrics.addWidget(card, 1)
        rows.addLayout(metrics)
        self.recent_title = label(" ")
        rows.addWidget(self.recent_title)
        rows.addWidget(table(self.recent_model), 1)
        self.overview_status = label("", "muted")
        rows.addWidget(self.overview_status)
        return page

    def _matches_page(self):
        page = QWidget()
        rows = QVBoxLayout(page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(10)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        filters.addWidget(self.search, 1)
        self.role = QComboBox()
        for key in ("", "survivor", "killer"):
            self.role.addItem(key, key)
        filters.addWidget(self.role)
        rows.addLayout(filters)
        rows.addWidget(table(self.model), 1)
        pager = QHBoxLayout()
        self.match_status = label("", "muted")
        pager.addWidget(self.match_status, 1)
        self.previous = QPushButton()
        self.next = QPushButton()
        self.previous.clicked.connect(lambda: self.go_page(-1))
        self.next.clicked.connect(lambda: self.go_page(1))
        self.previous.setEnabled(False)
        self.next.setEnabled(False)
        pager.addWidget(self.previous)
        pager.addWidget(self.next)
        rows.addLayout(pager)
        return page

    def localize(self):
        for key, button in self.nav_buttons.items():
            text = self.tr_key(key)
            button.setText(text[:1] if self.collapsed else text)
            button.setToolTip(text)
        self.demo_notice.setText(self.tr_key("demo"))
        self.heading.setText(self.tr_key(self.current))
        self.command_button.setText(self.tr_key("palette") + "  Ctrl+K")
        self.lang_button.setText(("EN" if self.language == "ru" else "RU") if self.collapsed else self.tr_key("language"))
        self.collapse_button.setToolTip(self.tr_key("collapse"))
        self.search.setPlaceholderText(self.tr_key("search"))
        for index, key in enumerate(("all", "survivor_role", "killer")):
            self.role.setItemText(index, self.tr_key(key))
        self.previous.setText(self.tr_key("previous"))
        self.next.setText(self.tr_key("next"))
        self.recent_title.setText(self.tr_key("recent"))
        for key, (title, value) in self.metric_labels.items():
            title.setText(self.tr_key(key))
        self.model.set_language(self.language)
        self.recent_model.set_language(self.language)
        if self.current == "matches" and self.model.rows:
            self.update_pager()

    def toggle_language(self):
        self.language = "en" if self.language == "ru" else "ru"
        self.localize()

    def toggle_sidebar(self):
        self.collapsed = not self.collapsed
        self.sidebar.setFixedWidth(68 if self.collapsed else 204)
        self.brand.setText("DBD" if self.collapsed else "DBD Tracker")
        self.version.setVisible(not self.collapsed)
        self.collapse_button.setText("›" if self.collapsed else "‹")
        self.localize()

    def command_palette(self):
        keys = ("overview", "matches")
        choices = [self.tr_key(key) for key in keys]
        value, accepted = QInputDialog.getItem(self, self.tr_key("palette"), self.tr_key("palette"), choices, 0, False)
        if accepted:
            self.navigate(keys[choices.index(value)])

    def navigate(self, key):
        self.current = key
        self.heading.setText(self.tr_key(key))
        for name, button in self.nav_buttons.items():
            button.setChecked(name == key)
        self.stack.setCurrentIndex(0 if key == "overview" else 1)
        if key == "overview":
            self.debounce.stop()
            self.match_request.invalidate()
            if not self.overview_loaded:
                self.overview_status.setText(self.tr_key("loading"))
                self.overview_request.submit(self.service.overview)
        else:
            self.overview_request.invalidate()
            self.load_matches()

    def show_overview(self, result):
        self.overview_loaded = True
        values = (result.matches, f"{result.escaped/result.survivor:.0%}" if result.survivor else "0%",
                  result.survivor, result.review)
        for (_, value), data in zip(self.metric_labels.values(), values):
            value.setText(str(data))
        self.recent_model.replace(result.recent)
        self.overview_status.clear()

    def overview_error(self, message):
        self.overview_status.setText(self.tr_key("error") + ": " + message)

    def filter_changed(self, *args):
        self.page = 0
        self.match_request.invalidate()
        if self.current == "matches":
            self.previous.setEnabled(False)
            self.next.setEnabled(False)
            self.match_status.setText(self.tr_key("loading"))
            self.debounce.start()

    def load_matches(self):
        if self.current != "matches":
            return
        self.match_status.setText(self.tr_key("loading"))
        self.previous.setEnabled(False)
        self.next.setEnabled(False)
        role, query, page = self.role.currentData(), self.search.text(), self.page
        self.match_request.submit(lambda: self.service.matches(role, query, page, PAGE_SIZE))

    def show_matches(self, result):
        self.total = result.total
        self.model.replace(result.rows)
        self.update_pager()

    def update_pager(self):
        first = self.page * PAGE_SIZE
        self.match_status.setText(
            f"{first+1}–{first+len(self.model.rows)} / {self.total}" if self.total else self.tr_key("empty"))
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(first + PAGE_SIZE < self.total)

    def match_error(self, message):
        self.model.replace(())
        self.match_status.setText(self.tr_key("error") + ": " + message)
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(False)

    def go_page(self, delta):
        if delta < 0 and self.page == 0:
            return
        if delta > 0 and (self.page + 1) * PAGE_SIZE >= self.total:
            return
        self.page += delta
        self.load_matches()

    def closeEvent(self, event):
        self.debounce.stop()
        self.match_request.close()
        self.overview_request.close()
        super().closeEvent(event)

def _wait_for(app, predicate, timeout=12):
    until = time.monotonic() + timeout
    while not predicate() and time.monotonic() < until:
        app.processEvents()
        time.sleep(0.005)
    if not predicate():
        raise RuntimeError("Qt preview timed out")

def run_preview(self_test=False):
    if self_test:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(["DBD Tracker"])
    app.setApplicationName("DBD Tracker Qt Preview")
    window = Shell(DemoServices())
    window.show()
    if not self_test:
        return app.exec()
    try:
        _wait_for(app, lambda: window.overview_loaded)
        if window.recent_model.rowCount() != 7:
            raise RuntimeError("Overview did not load")
        window.navigate("matches")
        _wait_for(app, lambda: window.model.rowCount() == 100)
        if window.total != 50000:
            raise RuntimeError("Pagination count mismatch")
        window.go_page(1)
        _wait_for(app, lambda: window.model.rows and window.model.rows[0].id == 49900)
        window.search.setText("nonexistent")
        window.search.setText("The Spirit")
        _wait_for(app, lambda: window.model.rows and window.model.rows[0].character == "The Spirit" and window.total == 16667)
        window.search.setText("no such demo player")
        _wait_for(app, lambda: window.total == 0)
        window.toggle_language()
        window.toggle_sidebar()
        if window.language != "en" or not window.collapsed:
            raise RuntimeError("Navigation controls failed")
        window.navigate("overview")
        app.processEvents()
        return 0
    finally:
        window.close()
        app.processEvents()
