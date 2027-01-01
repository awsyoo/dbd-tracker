"""Production Qt shell. Views request application services asynchronously."""
from pathlib import Path
import tempfile
import time
import sys
import os

from PySide6.QtCore import QSettings, QTimer, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,
    QFrame,QLabel,QLineEdit,QPushButton,QStackedWidget,QComboBox,QCheckBox,QSpinBox,QDoubleSpinBox,
    QFormLayout,QProgressBar,QScrollArea,QTabWidget,QMessageBox,QFileDialog,QInputDialog,QDialog,QSystemTrayIcon,QMenu)

from .components import GridModel,grid,selected_key,combo,muted
from .theme import stylesheet
from .view_models import LatestRequest
from .production_services import ProductionServices,Table
from .review_dialog import ReviewDialog
from .layout_editor import LayoutEditor
from .native_overlays import QtOverlayPresenter
from .advanced_dialog import AnalyticsDialog, ANALYSES
from .maintenance_dialog import MaintenanceDialog

PAGES=(
    ("overview","Обзор","Overview"),
    ("matches","Матчи","Matches"),
    ("players","Игроки","Players"),
    ("perks","Перки и билды","Perks & builds"),
    ("statistics","Статистика","Statistics"),
    ("timeline","Хронология","Timeline"),
    ("overlays","Оверлеи","Overlays"),
    ("diagnostics","Диагностика","Diagnostics"),
    ("settings","Настройки","Settings"),
)

TEXT={
    "review":"На проверке","load":"Загрузка…","empty":"Нет данных","refresh":"Обновить",
    "save":"Сохранить","edit":"Редактировать","delete":"Удалить","queue":"Очередь проверки",
    "history":"История матчей","details":"Подробнее","previous":"Назад","next":"Далее",
    "check":"Проверить обновления","demo":"Тестовый матч","search":"Поиск…",
}
EN={"review":"Needs review","load":"Loading…","empty":"No data","refresh":"Refresh",
    "save":"Save","edit":"Edit","delete":"Delete","queue":"Review queue","history":"Match history",
    "details":"Details","previous":"Previous","next":"Next","check":"Check updates",
    "demo":"Demo match","search":"Search…"}


class DataPage(QWidget):
    def __init__(self,shell,key):
        super().__init__()
        self.shell,self.key=shell,key
        self.layout=QVBoxLayout(self)
        self.layout.setContentsMargins(0,0,0,0)
        self.controls=QHBoxLayout()
        self.layout.addLayout(self.controls)
        self.model=GridModel(self)
        self.table=grid(self.model)
        self.layout.addWidget(self.table,1)
        self.footer=QHBoxLayout()
        self.status=muted("")
        self.footer.addWidget(self.status,1)
        self.layout.addLayout(self.footer)
        self.request=LatestRequest(self,cancel_reads=True)
        self.request.ready.connect(self.apply)
        self.request.failed.connect(self.error)
        self.debounce=QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(180)
        self.debounce.timeout.connect(self.refresh)
        self.loader=None
        self.on_result=None
        self.loaded=False
        self.header_restored=False

    def button(self,text,callback,footer=False):
        button=QPushButton(text)
        button.clicked.connect(callback)
        (self.footer if footer else self.controls).addWidget(button)
        return button

    def search(self):
        field=QLineEdit()
        field.setPlaceholderText(self.shell.t("search"))
        field.setClearButtonEnabled(True)
        field.setText(str(self.shell.prefs.value(self.key+"/search","")))
        field.textChanged.connect(lambda value:self.shell.prefs.setValue(self.key+"/search",value))
        self.controls.addWidget(field,1)
        return field

    def filter(self,name,items):
        field=combo(items)
        old=self.shell.prefs.value(self.key+"/"+name)
        index=field.findData(old)
        if index>=0:
            field.setCurrentIndex(index)
        field.currentIndexChanged.connect(lambda _:self.shell.prefs.setValue(self.key+"/"+name,field.currentData()))
        self.controls.addWidget(field)
        return field

    def schedule(self):
        self.request.invalidate()
        self.debounce.start()

    def refresh(self):
        if self.shell.current!=self.key or not self.shell.ready or not self.loader or not self.shell.isVisible():
            return
        self.status.setText(self.shell.t("load"))
        function=self.loader()
        self.request.submit(function)

    def apply(self,result):
        self.loaded=True
        if self.on_result:
            self.on_result(result)
        else:
            self.show_table(result)

    def show_table(self,table):
        self.model.replace(table)
        if table.headers and not self.header_restored:
            state=self.shell.prefs.value(self.key+"/header")
            if state is not None:
                self.table.horizontalHeader().restoreState(state)
            self.header_restored=True
        self.status.setText(str(table.total) if table.rows else self.shell.t("empty"))

    def error(self,message):
        self.status.setText(message)

    def deactivate(self):
        self.debounce.stop()
        self.request.invalidate()
        if self.header_restored:
            self.shell.prefs.setValue(self.key+"/header",self.table.horizontalHeader().saveState())

    def close_request(self):
        self.deactivate()
        self.request.close()


class ProductionShell(QMainWindow):
    def __init__(self,runtime,services,*,prefs=None):
        super().__init__()
        self.runtime,self.services=runtime,services
        self.prefs=prefs or QSettings("DBD Tracker","Qt UI")
        self.language=services.language
        self.ready=False
        self.current="overview"
        self.pages={}
        self.widgets={}
        self.match_page=0
        self.match_total=0
        self.queue_mode=False
        self.timeline_match=None
        self.last_revision=None
        self.review=None
        self.pending_review=None
        self.closing=False
        self.update_tag=None
        self.setWindowTitle("DBD Tracker")
        self.setStyleSheet(stylesheet())
        self.resize(1200,760)
        self.setMinimumSize(780,480)
        geometry=self.prefs.value("window/geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self.collapsed=str(self.prefs.value("sidebar/collapsed","false")).lower()=="true"
        self.commands=LatestRequest(self)
        self.commands.ready.connect(self.command_result)
        self.commands.failed.connect(self.command_failed)
        self.command_callback=None
        self.command_busy=False
        self.setup_shell()
        self.presenter=QtOverlayPresenter(runtime.portal,self)
        self.poller=QTimer(self)
        self.poller.setInterval(500)
        self.poller.timeout.connect(self.poll)
        self.poller.start()
        self.setup_tray()
        self.shortcuts=[QShortcut(QKeySequence("Ctrl+K"),self)]
        self.shortcuts[0].activated.connect(self.command_menu)
        for i,(key,_,_) in enumerate(PAGES):
            shortcut=QShortcut(QKeySequence(f"Ctrl+{i+1}"),self)
            shortcut.activated.connect(lambda key=key:self.navigate(key))
            self.shortcuts.append(shortcut)
        self.navigate("overview")
        self.run_command(runtime.start,self.started)

    def tr(self,ru,en):
        return ru if self.language=="ru" else en

    def t(self,key):
        return (TEXT if self.language=="ru" else EN).get(key,key)

    def setup_shell(self):
        root=QWidget()
        self.setCentralWidget(root)
        row=QHBoxLayout(root)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(0)
        self.sidebar=QFrame()
        self.sidebar.setProperty("panel",True)
        self.nav_layout=QVBoxLayout(self.sidebar)
        self.nav_layout.setContentsMargins(10,18,10,12)
        self.brand=QLabel("DBD Tracker")
        self.brand.setStyleSheet("font-size: 18px;font-weight: 600;background:transparent")
        self.nav_layout.addWidget(self.brand)
        self.version=muted("Qt "+self.services.version)
        self.nav_layout.addWidget(self.version)
        self.nav={}
        for key,ru,en in PAGES:
            button=QPushButton()
            button.setProperty("nav",True)
            button.setCheckable(True)
            button.clicked.connect(lambda _,key=key:self.navigate(key))
            self.nav[key]=button
            self.nav_layout.addWidget(button)
        self.nav_layout.addStretch()
        self.notify_btn=QPushButton("!")
        self.notify_btn.clicked.connect(self.notifications)
        self.nav_layout.addWidget(self.notify_btn)
        self.update_btn=QPushButton("↻")
        self.update_btn.setToolTip(self.t("check"))
        self.update_btn.clicked.connect(self.check_update)
        self.nav_layout.addWidget(self.update_btn)
        self.collapse_btn=QPushButton("‹")
        self.collapse_btn.clicked.connect(self.toggle_sidebar)
        self.nav_layout.addWidget(self.collapse_btn)
        row.addWidget(self.sidebar)
        area=QWidget()
        column=QVBoxLayout(area)
        column.setContentsMargins(22,18,22,14)
        top=QHBoxLayout()
        self.title=QLabel()
        self.title.setProperty("heading",True)
        top.addWidget(self.title)
        top.addStretch()
        self.game_status=muted(self.tr("Запуск ядра…","Starting core…"))
        top.addWidget(self.game_status)
        column.addLayout(top)
        self.stack=QStackedWidget()
        column.addWidget(self.stack,1)
        self.message=muted("")
        column.addWidget(self.message)
        row.addWidget(area,1)
        self.relabel()

    def relabel(self):
        symbols=("O","M","P","B","S","T","V","D","⚙")
        self.sidebar.setFixedWidth(64 if self.collapsed else 208)
        self.brand.setText("DBD" if self.collapsed else "DBD Tracker")
        self.version.setVisible(not self.collapsed)
        for symbol,(key,ru,en) in zip(symbols,PAGES):
            title=self.tr(ru,en)
            self.nav[key].setText(symbol if self.collapsed else title)
            self.nav[key].setToolTip(title)
            self.nav[key].setChecked(key==self.current)
        self.collapse_btn.setText("›" if self.collapsed else "‹")
        self.update_btn.setToolTip(self.t("check"))

    def toggle_sidebar(self):
        self.collapsed=not self.collapsed
        self.prefs.setValue("sidebar/collapsed",self.collapsed)
        self.relabel()

    def started(self,_):
        self.ready=True
        self.message.setText("")
        self.navigate(self.current)
        if self.runtime.cfg.get("auto_check_updates",True):
            QTimer.singleShot(1500,self.check_update)

    def run_command(self,function,callback=lambda _:None):
        if self.command_busy:
            self.message.setText(self.tr("Дождитесь завершения операции","Wait for the current operation"))
            return
        self.command_busy=True
        self.command_callback=callback
        self.commands.submit(function)

    def command_result(self,value):
        callback=self.command_callback
        self.command_callback=None
        self.command_busy=False
        if callback:
            callback(value)

    def command_failed(self,message):
        self.command_callback=None
        self.command_busy=False
        self.message.setText(message)
        if not self.ready:
            self.game_status.setText(self.tr("Ошибка запуска ядра","Core startup failed"))

    def command_menu(self):
        commands=[(self.tr(ru,en),lambda key=key:self.navigate(key)) for key,ru,en in PAGES]
        commands.extend((self.tr(ru,en),lambda key=key:self.open_analysis(key)) for key,ru,en in ANALYSES)
        commands.extend(((self.tr("Хранилище","Storage"),self.open_maintenance),
                         (self.tr("История версий","Release notes"),self.show_release_notes),
                         (self.t("demo"),lambda:self.open_draft(self.services.demo_draft)),
                         (self.t("check"),self.check_update)))
        # A searchable, keyboard-first command menu, not a long static combo.
        dialog=QDialog(self);dialog.setWindowTitle("Ctrl+K");dialog.resize(500,400)
        from PySide6.QtWidgets import QListWidget
        box=QVBoxLayout(dialog);search=QLineEdit();search.setPlaceholderText(self.t("search"));box.addWidget(search)
        items=QListWidget();box.addWidget(items,1)
        def fill(query=""):
            items.clear()
            for title,callback in commands:
                if query.casefold() in title.casefold():items.addItem(title)
            if items.count():items.setCurrentRow(0)
        def invoke():
            selected=items.currentItem()
            if selected:
                title=selected.text();dialog.accept()
                next(callback for name,callback in commands if name==title)()
        search.textChanged.connect(fill);search.returnPressed.connect(invoke)
        items.itemActivated.connect(lambda _:invoke())
        def down():
            items.setFocus();items.setCurrentRow(min(items.count()-1,items.currentRow()+1))
        shortcut=QShortcut(QKeySequence("Down"),search);shortcut.activated.connect(down)
        fill();search.setFocus();dialog.exec()

    def open_analysis(self,key,focus=None):
        dialog=AnalyticsDialog(self,key,focus)
        dialog.finished.connect(lambda _:dialog.deleteLater())
        dialog.open()
        return dialog

    def open_maintenance(self):
        if getattr(self,"maintenance",None) is None:self.maintenance=MaintenanceDialog(self)
        self.maintenance.open()

    def show_release_notes(self):
        def show(notes):
            dialog=QDialog(self);dialog.setWindowTitle(self.tr("История версий","Release notes"));dialog.resize(860,650)
            from PySide6.QtWidgets import QTextBrowser
            layout=QVBoxLayout(dialog);browser=QTextBrowser()
            browser.setMarkdown("\n\n".join(f"## {version}\n{body}" for version,body in notes))
            layout.addWidget(browser);dialog.exec()
        self.run_command(self.services.release_notes,show)

    def navigate(self,key):
        if key not in self.nav:
            return
        old=self.pages.get(self.current)
        if old is not None and key!=self.current:
            old.deactivate()
        self.current=key
        self.relabel()
        _,ru,en=next(x for x in PAGES if x[0]==key)
        self.title.setText(self.tr(ru,en))
        if key not in self.pages:
            page=getattr(self,"page_"+key)()
            self.pages[key]=page
            self.stack.addWidget(page)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].refresh()

    def role_choices(self,all=True):
        return ([(self.tr("Все роли","All roles"),"")] if all else [])+[
            (self.tr("Выживший","Survivor"),"survivor"),(self.tr("Убийца","Killer"),"killer")]

    def page_overview(self):
        page=DataPage(self,"overview")
        metrics=QHBoxLayout()
        self.metrics={}
        for key,ru,en in (("total","Матчей","Matches"),("escape","Побеги","Escapes"),
                           ("today","Сегодня","Today"),("review","На проверке","Needs review")):
            panel=QFrame()
            panel.setProperty("panel",True)
            box=QVBoxLayout(panel)
            box.addWidget(muted(self.tr(ru,en)))
            value=QLabel("…")
            value.setProperty("value",True)
            box.addWidget(value)
            self.metrics[key]=value
            metrics.addWidget(panel,1)
        page.layout.insertLayout(1,metrics)
        page.loader=lambda:self.services.overview
        def render(data):
            for key,widget in self.metrics.items():
                widget.setText(str(data[key]))
            page.show_table(data["recent"])
        page.on_result=render
        page.button(self.t("demo"),lambda:self.open_draft(self.services.demo_draft))
        page.button(self.t("refresh"),page.refresh)
        page.controls.addStretch()
        page.table.doubleClicked.connect(lambda _:self.edit_match(page))
        return page

    def page_matches(self):
        page=DataPage(self,"matches")
        search=page.search()
        role=page.filter("role",self.role_choices())
        toggle=page.button(self.t("queue"),lambda:self.toggle_history(page,toggle))
        def change(*_):
            self.match_page=0
            page.schedule()
        search.textChanged.connect(change)
        role.currentIndexChanged.connect(change)
        page.button(self.t("edit"),lambda:self.edit_match(page))
        page.button(self.t("delete"),lambda:self.remove_match(page))
        actions=QPushButton(self.tr("Действия","Actions"))
        menu=QMenu(actions)
        menu.addAction(self.tr("Хронология","Timeline"),lambda:self.show_match_timeline(page))
        menu.addAction(self.tr("Исправления","Corrections"),lambda:self.show_corrections(page))
        menu.addAction(self.tr("Повторить распознавание","Retry recognition"),lambda:self.queue_action(page,"retry"))
        menu.addAction(self.tr("Отменить задание","Discard job"),lambda:self.queue_action(page,"discard"))
        menu.addAction(self.tr("Привязать к матчу","Attach to match"),lambda:self.attach_capture(page))
        actions.setMenu(menu);page.controls.addWidget(actions)
        previous=page.button(self.t("previous"),lambda:self.go_page(page,-1),True)
        following=page.button(self.t("next"),lambda:self.go_page(page,1),True)
        def loader():
            role_value,query,index=role.currentData(),search.text(),self.match_page
            return (lambda:self.services.queue(index)) if self.queue_mode else lambda:self.services.matches(role_value,query,index)
        page.loader=loader
        def render(data):
            self.match_total=data.total
            page.show_table(data)
            previous.setEnabled(self.match_page>0)
            following.setEnabled((self.match_page+1)*100<data.total)
            if data.total:
                page.status.setText(f"{self.match_page*100+1}–{self.match_page*100+len(data.rows)} / {data.total}")
        page.on_result=render
        page.table.doubleClicked.connect(lambda _:self.edit_match(page))
        return page

    def toggle_history(self,page,button):
        self.queue_mode=not self.queue_mode
        self.match_page=0
        button.setText(self.t("history") if self.queue_mode else self.t("queue"))
        page.refresh()

    def go_page(self,page,delta):
        candidate=max(0,self.match_page+delta)
        if candidate*100<self.match_total:
            self.match_page=candidate
            page.refresh()

    def open_draft(self,function):
        if self.review and self.review.isVisible():
            self.review.raise_()
            return
        def show(draft):
            dialog=ReviewDialog(self.services,draft,self,self.refresh_current)
            self.review=dialog
            dialog.finished.connect(lambda _:self.review_closed(dialog))
            dialog.open()
        self.run_command(function,show)

    def review_closed(self,dialog):
        if self.review is dialog:
            self.review=None
        dialog.deleteLater()

    def edit_match(self,page):
        key=selected_key(page.table,page.model)
        if key is not None:
            if page.key=="matches" and self.queue_mode:
                self.open_draft(lambda:self.services.review_draft(key))
            else:
                self.open_draft(lambda:self.services.history_draft(key))

    def remove_match(self,page):
        key=selected_key(page.table,page.model)
        if key is None:
            return
        if self.queue_mode:
            self.queue_action(page,"discard")
            return
        if QMessageBox.question(self,"DBD Tracker",self.tr("Удалить выбранный матч?","Delete selected match?"))==QMessageBox.StandardButton.Yes:
            self.run_command(lambda:self.services.delete_match(key),lambda _:page.refresh())

    def show_corrections(self,page):
        match=selected_key(page.table,page.model)
        if self.queue_mode or match is None:
            return
        def display(table):
            dialog=QDialog(self)
            dialog.setWindowTitle(self.tr("Журнал исправлений","Correction history"))
            dialog.resize(780,480)
            layout=QVBoxLayout(dialog)
            model=GridModel(dialog)
            model.replace(table)
            view=grid(model)
            layout.addWidget(view)
            button=QPushButton(self.tr("Отменить исправление","Undo correction"))
            def undo():
                correction=selected_key(view,model)
                if correction is not None and QMessageBox.question(dialog,"DBD Tracker",self.tr("Отменить это исправление?","Undo this correction?"))==QMessageBox.StandardButton.Yes:
                    dialog.accept()
                    self.run_command(lambda:self.services.undo_correction(match,correction),lambda _:page.refresh())
            button.clicked.connect(undo)
            layout.addWidget(button)
            dialog.exec()
        self.run_command(lambda:self.services.corrections(match),display)

    def queue_action(self,page,action):
        key=selected_key(page.table,page.model)
        if not self.queue_mode or key is None:
            return
        if action=="discard" and QMessageBox.question(self,"DBD Tracker",self.tr("Отменить сохранение снимка?","Discard this retained capture?"))!=QMessageBox.StandardButton.Yes:
            return
        self.run_command(lambda:self.services.queue_action(key,action),lambda _:page.refresh())

    def attach_capture(self,page):
        key=selected_key(page.table,page.model)
        if not self.queue_mode or key is None:return
        mid,ok=QInputDialog.getInt(self,"DBD Tracker",self.tr("Номер существующего матча","Existing match ID"),1,1)
        if ok and QMessageBox.question(self,"DBD Tracker",self.tr("Привязать снимок к матчу?","Attach capture to match?"))==QMessageBox.StandardButton.Yes:
            self.run_command(lambda:self.services.attach_capture(key,mid),lambda _:page.refresh())

    def page_players(self):
        page=DataPage(self,"players")
        search=page.search()
        relation=page.filter("relation",[(self.tr("Все отношения","All relations"),""),
            (self.tr("Союзник","Ally"),"ally"),(self.tr("Противник","Opponent"),"opponent")])
        search.textChanged.connect(page.schedule)
        relation.currentIndexChanged.connect(page.schedule)
        def loader():
            query,r=search.text(),relation.currentData()
            return lambda:self.services.players(query,r)
        page.loader=loader
        def details():
            key=selected_key(page.table,page.model)
            if key is None:
                return
            self.run_command(lambda:self.services.player_details(key),self.show_player)
        page.button(self.t("details"),details)
        page.button(self.tr("Граф знакомств","Encounter graph"),lambda:self.open_analysis("graph",selected_key(page.table,page.model)))
        page.table.doubleClicked.connect(lambda _:details())
        return page

    def show_player(self,data):
        dialog=QDialog(self)
        dialog.setWindowTitle(data["title"])
        dialog.resize(800,520)
        layout=QVBoxLayout(dialog)
        for login,checked in data["channels"]:
            button=QPushButton("Twitch · "+login)
            button.clicked.connect(lambda _,name=login:QDesktopServices.openUrl(QUrl("https://www.twitch.tv/"+name)))
            layout.addWidget(button)
        model=GridModel(dialog)
        model.replace(data["table"])
        view=grid(model)
        layout.addWidget(view)
        def open_match():
            key=selected_key(view,model)
            if key is not None:
                dialog.accept()
                self.open_draft(lambda:self.services.history_draft(key))
        button=QPushButton(self.t("edit"))
        button.clicked.connect(open_match)
        layout.addWidget(button)
        view.doubleClicked.connect(lambda _:open_match())
        identity=QPushButton(self.tr("Уточнить личность игрока","Set player identity"))
        def set_identity():
            rows=view.selectionModel().selectedRows()
            if not rows:return
            match,slot,nickname,old=data["seats"][rows[0].row()]
            name,ok=QInputDialog.getText(dialog,self.tr("Метка игрока","Player label"),
                self.tr("Локальная метка (пусто для удаления)","Local label (empty to clear)"),text=old)
            if ok:
                dialog.accept()
                self.run_command(lambda:self.services.set_identity(match,slot,nickname,name),lambda _:self.refresh_current())
        identity.clicked.connect(set_identity)
        layout.addWidget(identity)
        dialog.exec()

    def page_perks(self):
        page=DataPage(self,"perks")
        search=page.search()
        role=page.filter("role",self.role_choices(False))
        source=page.filter("source",[(self.tr("Мои","Mine"),"self"),(self.tr("Все игроки","All"),"all"),
            (self.tr("Союзники","Allies"),"ally"),(self.tr("Противники","Opponents"),"opponent")])
        period=page.filter("period",[(self.tr("Всё время","All time"),None),("7",7),("30",30),("90",90)])
        mode=page.filter("mode",[(self.tr("Перки","Perks"),"perks"),(self.tr("Билды","Builds"),"builds"),(self.tr("Пары","Pairs"),"pairs"),(self.tr("Тройки","Triples"),"triples")])
        for widget in (role,source,period,mode):
            widget.currentIndexChanged.connect(page.schedule)
        search.textChanged.connect(page.schedule)
        def loader():
            args=(role.currentData(),source.currentData(),period.currentData(),search.text(),mode.currentData())
            return lambda:self.services.perks(*args)
        page.loader=loader
        return page

    def page_statistics(self):
        page=DataPage(self,"statistics")
        role=page.filter("role",self.role_choices())
        days=page.filter("days",[(self.tr("Всё время","All time"),None),("7",7),("30",30),("90",90)])
        group=page.filter("group",[(self.tr("Персонажи","Characters"),"character"),(self.tr("Карты","Maps"),"map"),
                                   (self.tr("Роли","Roles"),"role")])
        for item in (role,days,group):
            item.currentIndexChanged.connect(page.schedule)
        def loader():
            args=days.currentData(),role.currentData(),group.currentData()
            return lambda:self.services.statistics(*args)
        page.loader=loader
        advanced=combo([(self.tr("Расширенная статистика","Advanced statistics"),""),
            *((self.tr(ru,en),key) for key,ru,en in ANALYSES if key!="graph")])
        page.controls.addWidget(advanced)
        def open_advanced(_):
            selected=advanced.currentData()
            if selected:
                advanced.blockSignals(True);advanced.setCurrentIndex(0);advanced.blockSignals(False)
                self.open_analysis(selected)
        advanced.currentIndexChanged.connect(open_advanced)
        bars=QWidget()
        chart=QVBoxLayout(bars)
        chart.setContentsMargins(0,0,0,0)
        page.layout.insertWidget(1,bars)
        def render(data):
            page.show_table(data)
            while chart.count():
                item=chart.takeAt(0)
                if item.widget():item.widget().deleteLater()
            largest=max((row[2] for row in data.rows),default=1)
            for name,role,count,_,result in data.rows[:5]:
                bar=QProgressBar()
                bar.setRange(0,largest)
                bar.setValue(count)
                bar.setFormat(f"{name} · {count} · {result}")
                chart.addWidget(bar)
        page.on_result=render
        return page

    def page_timeline(self):
        page=DataPage(self,"timeline")
        claim=QLineEdit()
        claim.setPlaceholderText(self.tr("ID матча (пусто: текущий)","Match ID (empty: live)"))
        page.controls.addWidget(claim,1)
        page.button(self.t("refresh"),page.refresh)
        def loader():
            value=claim.text().strip()
            return lambda:self.services.timeline(int(value) if value else self.timeline_match)
        page.loader=loader
        def reset():
            self.timeline_match=None
            claim.clear()
            page.refresh()
        page.button(self.tr("Текущий матч","Live match"),reset)
        def feedback():
            selected=selected_key(page.table,page.model)
            if selected is None:return
            options=[self.tr("Верно","Correct"),self.tr("Неверно","Incorrect")]
            choice,ok=QInputDialog.getItem(self,"DBD Tracker",self.tr("Оценка события","Event feedback"),options,0,False)
            if not ok:return
            note,ok=QInputDialog.getText(self,"DBD Tracker",self.tr("Комментарий","Comment"))
            if not ok:return
            value=claim.text().strip()
            try:mid=int(value) if value else self.timeline_match
            except ValueError:return
            verdict=("correct","incorrect")[options.index(choice)]
            self.run_command(lambda:self.services.timeline_feedback(mid,selected,verdict,note),lambda _:page.refresh())
        page.button(self.tr("Оценить событие","Event feedback"),feedback)
        return page

    def show_match_timeline(self,page):
        if self.queue_mode:
            return
        self.timeline_match=selected_key(page.table,page.model)
        if self.timeline_match is not None:
            self.navigate("timeline")

    def runtime_label(self,value):
        labels={
            "starting":("Запуск","Starting"),"ready":("Готово","Ready"),"active":("Активен","Active"),
            "running":("Работает","Running"),"stopped":("Остановлен","Stopped"),"unknown":("Не определено","Unknown"),
            "menu":("Меню","Menu"),"lobby":("Лобби","Lobby"),"search":("Поиск матча","Searching"),"loading":("Загрузка","Loading"),"results":("Итоги матча","Match results"),"lobby_survivor":("Лобби выживших","Survivor lobby"),
            "lobby_killer":("Лобби убийцы","Killer lobby"),"survivor_lobby":("Лобби выживших","Survivor lobby"),
            "killer_lobby":("Лобби убийцы","Killer lobby"),"match":("Матч","Match"),"gameplay":("Матч","In match"),
            "scoreboard":("Итоги матча","Scoreboard"),"disabled":("Отключено","Disabled"),
            "waiting":("Ожидание","Waiting"),"visible":("Отображается","Visible"),"error":("Ошибка","Error"),
            "map_not_confirmed":("Карта ещё не распознана","Map not confirmed"),
            "map_image_missing":("Схема отсутствует. Импортируйте её в разделе оверлеев.","Map image missing. Import it in Overlays."),
            "not_foreground":("Игра не на переднем плане","Game not in foreground"),
            "game_not_foreground":("Игра не на переднем плане","Game not in foreground"),
            "render_error":("Ошибка отрисовки. Проверьте раздел оверлеев.","Render error. Check Overlays."),
            "pending":("Ожидает","Pending"),"processing":("Распознавание","Recognizing"),
            "review":("На проверке","Needs review"),"saved":("Сохранено","Saved"),
            "discarded":("Отменено","Discarded"),
        }
        pair=labels.get(str(value))
        return self.tr(*pair) if pair else str(value)

    def page_diagnostics(self):
        page=DataPage(self,"diagnostics")
        def fetch():
            snapshot=self.runtime.snapshot()
            rows=[(self.tr("Захват","Capture"),self.runtime_label(snapshot.get("capture","starting")),""),
                  (self.tr("Состояние игры","Game state"),self.runtime_label(snapshot.get("phase","unknown")),""),
                  (self.tr("Хронология","Timeline"),snapshot.get("timeline_status","unknown"),""),
                  (self.tr("Последняя ошибка","Last error"),snapshot.get("error",""),""),
                  (self.tr("Каталог","Catalog"),snapshot.get("catalog","idle"),""),
                  (self.tr("База данных","Database"),"OK",str(self.runtime.store.path))]
            for key,val in snapshot.get("overlays",{}).items():
                rows.append((key,self.runtime_label(val.get("state","")),self.runtime_label(val.get("reason","") or val.get("error",""))))
            for key,val in snapshot.get("capture_metrics",{}).items():
                rows.append(("Capture · "+key,str(val),""))
            for key,val in snapshot.get("recognition",{}).items():
                rows.append(("Recognition · "+key,str(val),""))
            return Table((self.tr("Компонент","Component"),self.tr("Состояние","State"),self.tr("Причина","Reason")),tuple(rows),(),len(rows))
        page.loader=lambda:fetch
        page.button(self.t("refresh"),page.refresh)
        page.controls.addStretch()
        return page

    def form_page(self,key):
        page=DataPage(self,key)
        page.table.hide()
        page.controls.addStretch()
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        widget=QWidget()
        container=QVBoxLayout(widget)
        scroll.setWidget(widget)
        page.layout.insertWidget(1,scroll,1)
        return page,container

    def field(self,form,label,value,kind,options=(),minimum=0,maximum=100):
        if kind=="bool":
            widget=QCheckBox()
            widget.setChecked(bool(value))
            getter=widget.isChecked
        elif kind=="enum":
            widget=combo(options)
            widget.setCurrentIndex(max(0,widget.findData(value)))
            getter=widget.currentData
        elif kind=="int":
            widget=QSpinBox()
            widget.setRange(minimum,maximum)
            widget.setValue(int(value))
            getter=widget.value
        elif kind=="float":
            widget=QDoubleSpinBox()
            widget.setDecimals(3)
            widget.setRange(minimum,maximum)
            widget.setValue(float(value))
            getter=widget.value
        else:
            widget=QLineEdit(str(value or ""))
            getter=widget.text
        form.addRow(label,widget)
        return widget,getter

    def page_overlays(self):
        page,container=self.form_page("overlays")
        page.loader=lambda:self.services.settings
        def render(data):
            # Do not overwrite in-progress edits with a periodic refresh.
            while container.count():
                item=container.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            tabs=QTabWidget()
            container.addWidget(tabs)
            for name,ru,en in (("maps","Карта","Map"),("timers","Осколок и стойкость","Will to Live & Endurance"),
                               ("streamers","Twitch","Twitch")):
                panel=QWidget()
                vertical=QVBoxLayout(panel)
                form=QFormLayout()
                vertical.addLayout(form)
                values=data[name]
                fields={}
                def add(key,ru,en,kind,options=(),minimum=0,maximum=100):
                    fields[key]=self.field(form,self.tr(ru,en),values.get(key),kind,options,minimum,maximum)
                if name=="maps":
                    from dbd_tracker.hotkeys import MAP_SHORTCUT
                    shortcut_hint=QLabel(self.tr(f"{MAP_SHORTCUT} · Скрыть / показать карту",f"{MAP_SHORTCUT} · Show / hide map"))
                    shortcut_hint.setStyleSheet("color: #a3a3aa; font-size: 11px;")
                    vertical.addWidget(shortcut_hint)
                    add("enabled","Включён","Enabled","bool")
                    add("automatic","Автоматическое определение","Automatic map","bool")
                    add("selected","Карта","Map","enum",list(self.services.map_options().items()))
                    add("monitor","Монитор","Monitor","enum",[(self.tr("Игровой","Game"),"game"),(self.tr("Другой","Other"),"other")])
                    add("game_language","Язык игры","Game language","enum",[("Русский","ru"),("English","en")])
                    add("size","Размер","Size","int",minimum=10,maximum=65)
                    add("opacity","Прозрачность","Opacity","int",minimum=15,maximum=100)
                    add("x","Положение X","Position X","float",minimum=0,maximum=1)
                    add("y","Положение Y","Position Y","float",minimum=0,maximum=1)
                    editor=LayoutEditor()
                    width=values["size"]/100
                    editor.set_box("map",(values["x"]*(1-width),values["y"]*.65,width,.35))
                    vertical.addWidget(editor)
                    def position(box,fields=fields):
                        x,y,w,h=box
                        fields["size"][0].setValue(round(w*100))
                        fields["x"][0].setValue(x/max(.01,1-w))
                        fields["y"][0].setValue(y/max(.01,1-h))
                    editor.changed.connect(position)
                elif name=="timers":
                    add("ds","Осколок","Will to Live","bool")
                    add("endurance","Стойкость","Endurance","bool")
                    add("revive_endurance","Стойкость после подъёма","Revive endurance","bool")
                    add("hook_stage","Стадия крюка","Hook stage","bool")
                    add("scale","Размер","Size","int",minimum=70,maximum=130)
                    add("opacity","Прозрачность","Opacity","int",minimum=30,maximum=100)
                    add("delay","Поправка времени","Timing correction","float",minimum=-2,maximum=4)
                    add("profile_mode","Профиль","Profile","enum",[(self.tr("Авто","Auto"),"auto"),*self.role_choices(False)])
                    role=combo(self.role_choices(False))
                    vertical.addWidget(role)
                    editor=LayoutEditor()
                    def reset_editor(*_,editor=editor,role=role,values=values):
                        p=values["profiles"].get(role.currentData(),{"x":.058,"y":.45,"diameter":.05,"pitch":.09})
                        w=p["diameter"]*9/16
                        editor.set_box("hud",(p["x"]-w/2,p["y"]-p["diameter"]/2,w,p["diameter"]+3*p["pitch"]))
                    role.currentIndexChanged.connect(reset_editor)
                    reset_editor()
                    vertical.addWidget(editor)
                    def apply_hud(editor=editor,role=role):
                        x,y,w,h=editor.box
                        sw=editor.pixmap.width() if editor.pixmap else 1600
                        sh=editor.pixmap.height() if editor.pixmap else 900
                        box=(round(x*sw),round(y*sh),round((x+w)*sw),round((y+h)*sh))
                        chosen=role.currentData()
                        self.run_command(lambda:self.runtime.calibrate(chosen,box,sw,sh),lambda _:self.message.setText(self.t("save")))
                    cal=QPushButton(self.tr("Сохранить HUD","Save HUD"))
                    cal.clicked.connect(apply_hud)
                    vertical.addWidget(cal)
                    screenshot=QPushButton(self.tr("Снимок через 3 с","Capture in 3 s"))
                    def capture_frame(editor=editor):
                        self.message.setText(self.tr("Переключитесь в игру","Switch to the game"))
                        self.run_command(self.services.calibration_frame,editor.set_image)
                    screenshot.clicked.connect(capture_frame)
                    vertical.addWidget(screenshot)
                    upload=QPushButton(self.tr("Открыть снимок","Open screenshot"))
                    def choose_frame(editor=editor):
                        path,_=QFileDialog.getOpenFileName(self,"HUD","","Images (*.png *.jpg *.jpeg *.webp)")
                        if path:self.run_command(lambda:self.services.calibration_frame(path),editor.set_image)
                    upload.clicked.connect(choose_frame)
                    vertical.addWidget(upload)
                else:
                    add("enabled","Включён","Enabled","bool")
                    add("show_offline","Офлайн-каналы","Offline channels","bool")
                    add("background_capture","Фоновый захват","Background capture","bool")
                    add("badge_scale","Размер значка","Badge size","int",minimum=70,maximum=150)
                    add("nickname_tolerance","Допустимые различия в нике","Max nickname edit distance","int",minimum=0,maximum=3)
                    vertical.addWidget(muted(self.tr("Допуск только для уже подтверждённого ника; короткие ники проверяются строже. Не влияет на поиск канала.","Tolerance applies only to confirmed names; short names are checked more strictly. Never used for channel search.")))
                    add("language","Язык игры","Game language","enum",[("Русский","ru"),("English","en")])
                    add("provider","Провайдер","Provider","enum",[("DecAPI","decapi"),("HeatSync","heatsync"),("Twitch","official")])
                    add("client_id","Client ID","Client ID","text")
                    vertical.addWidget(muted(self.tr("Значки следуют за никнеймами в обоих лобби. Позиция не редактируется.",
                                                    "Badges follow names in both lobbies. Position cannot be edited.")))
                    journal=GridModel(panel)
                    snapshot=self.runtime.snapshot()
                    self.twitch_status_label=muted(self.twitch_lobby_status(snapshot))
                    vertical.addWidget(self.twitch_status_label)
                    rows=snapshot.get("twitch_rows",[])
                    journal.replace(self.twitch_table(rows))
                    view=grid(journal)
                    self.twitch_model=journal
                    def channel_link(index,model=journal):
                        if 0<=index.row()<len(model.rows):
                            login=model.rows[index.row()][1]
                            if login and all(c.isascii() and (c.isalnum() or c=="_") for c in login):
                                QDesktopServices.openUrl(QUrl("https://www.twitch.tv/"+login))
                    view.doubleClicked.connect(channel_link)
                    vertical.addWidget(view,1)
                buttons=QHBoxLayout()
                save=QPushButton(self.t("save"))
                save.setProperty("primary",True)
                def apply(name=name,fields=fields):
                    changes={k:getter() for k,(_,getter) in fields.items()}
                    self.run_command(lambda:self.runtime.apply_overlay(name,changes),lambda _:self.message.setText(self.t("save")))
                save.clicked.connect(apply)
                buttons.addWidget(save)
                if name!="streamers":
                    preview=QPushButton(self.tr("Пример","Preview"))
                    preview.clicked.connect(lambda _,name=name:self.run_command(lambda:self.runtime.preview_overlay(name)))
                    buttons.addWidget(preview)
                if name=="maps":
                    manual=QPushButton(self.tr("Выбрать вручную","Select manually"))
                    def select_manual(fields=fields):
                        chosen=fields["selected"][1]()
                        if chosen:self.run_command(lambda:self.runtime.choose_map(chosen))
                    manual.clicked.connect(select_manual)
                    buttons.addWidget(manual)
                    def import_file(fields=fields):
                        path,_=QFileDialog.getOpenFileName(self,self.tr("Выбрать схему","Choose map image"),"", "Images (*.png *.jpg *.jpeg *.webp)")
                        if path:
                            selected=fields["selected"][1]()
                            self.run_command(lambda:self.services.import_map(path,selected),lambda _:self.message.setText(self.tr("Схема импортирована","Map imported")))
                    imp=QPushButton(self.tr("Импорт схемы","Import map"))
                    imp.clicked.connect(import_file)
                    buttons.addWidget(imp)
                buttons.addStretch()
                vertical.addLayout(buttons)
                vertical.addStretch()
                tabs.addTab(panel,self.tr(ru,en))
            page.status.clear()
        page.on_result=render
        return page

    def page_settings(self):
        page,container=self.form_page("settings")
        page.loader=lambda:self.services.settings
        def render(data):
            while container.count():
                item=container.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            widget=QWidget()
            form=QFormLayout(widget)
            values=data["config"]
            fields={}
            for key,ru,en,kind in (
                ("my_nickname","Мой ник","My nickname","text"),
                ("spreadsheet_id","Таблица Google","Google spreadsheet","text"),
                ("service_account_file","Ключ сервисного аккаунта","Service-account key path","text"),
                ("auto_record_matches","Автозапись матчей","Automatic match recording","bool"),
                ("map_tracking_enabled","Распознавание карт","Map recognition","bool"),
                ("timeline_enabled","Хронология","Timeline","bool"),
                ("auto_sync_google","Автосинхронизация Google","Automatic Google sync","bool"),
                ("auto_check_updates","Проверять обновления","Check updates automatically","bool"),
                ("auto_check_catalog","Проверять каталог","Check catalog automatically","bool"),
                ("ui_animations","Анимации","Animations","bool")):
                fields[key]=self.field(form,self.tr(ru,en),values.get(key),kind)
            fields["auto_review_min_confidence"]=self.field(form,self.tr("Порог автоматического сохранения","Automatic save threshold"),values.get("auto_review_min_confidence",.8),"float",minimum=0,maximum=1)
            fields["language"]=self.field(form,self.tr("Язык","Language"),values.get("language"),"enum",[("Русский","ru"),("English","en")])
            tray=QCheckBox()
            tray.setChecked(str(self.prefs.value("tray","true")).lower()=="true")
            form.addRow(self.tr("Сворачивать в трей","Minimize to tray"),tray)
            startup=QCheckBox()
            startup.setChecked(data["startup"])
            form.addRow(self.tr("Запуск вместе с Windows","Start with Windows"),startup)
            backup=QSpinBox()
            backup.setRange(1,365)
            backup.setValue(data["backup_keep"])
            form.addRow(self.tr("Резервные копии, дни","Backup retention, days"),backup)
            retention=QSpinBox()
            retention.setRange(0,365)
            retention.setValue(data["capture_days"])
            form.addRow(self.tr("Снимки, дни","Capture retention, days"),retention)
            form.addRow(muted(self.tr("Параметры захвата требуют перезапуска приложения","Capture settings require restart")))
            capture=values.get("capture",{})
            backend=combo([("Windows Graphics Capture","wgc"),("GDI","gdi")])
            backend.setCurrentIndex(max(0,backend.findData(capture.get("backend"))))
            fps=QSpinBox()
            fps.setRange(1,60)
            fps.setValue(int(capture.get("fps",10)))
            background=QCheckBox()
            background.setChecked(bool(capture.get("background",False)))
            form.addRow(self.tr("Захват","Capture"),backend)
            form.addRow("FPS",fps)
            form.addRow(self.tr("Фоновый режим","Background capture"),background)
            from dbd_tracker.capture_rates import RATES,normalize_rates
            rates=normalize_rates(values.get("capture_fps"))
            rate_fields={}
            for key,spec in RATES.items():
                rate_fields[key]=self.field(form,self.tr(spec.ru,spec.en),rates[key],"float",minimum=spec.minimum,maximum=spec.maximum)[1]
            fields["chase_merge_gap"]=self.field(form,self.tr("Объединение погонь, с","Chase merge gap, s"),values.get("chase_merge_gap",5),"float",minimum=0,maximum=30)
            container.addWidget(widget)
            buttons=QHBoxLayout()
            save=QPushButton(self.t("save"))
            save.setProperty("primary",True)
            def apply():
                changes={k:getter() for k,(_,getter) in fields.items()}
                changes["capture_fps"]={k:getter() for k,getter in rate_fields.items()}
                changes["capture"]={**capture,"backend":backend.currentData(),"fps":fps.value(),"background":background.isChecked()}
                self.prefs.setValue("tray",tray.isChecked())
                start_at_login,keep,days=startup.isChecked(),backup.value(),retention.value()
                self.run_command(lambda:self.services.save_settings(changes,start_at_login,keep,days),lambda _:self.config_saved(changes))
            save.clicked.connect(apply)
            buttons.addWidget(save)
            sync=QPushButton(self.tr("Экспорт / синхронизация","Export / sync"))
            sync.clicked.connect(lambda:self.run_command(lambda:(self.runtime.exports.request("csv"),
                self.runtime.exports.request("google") if self.runtime.cfg.get("spreadsheet_id") else None)))
            buttons.addWidget(sync)
            demo=QPushButton(self.t("demo"))
            demo.clicked.connect(lambda:self.open_draft(self.services.demo_draft))
            buttons.addWidget(demo)
            button=QPushButton(self.t("check"))
            button.clicked.connect(self.check_update)
            buttons.addWidget(button)
            catalog=QPushButton(self.tr("Проверить каталог","Check catalog"))
            catalog.clicked.connect(self.runtime.check_catalog)
            buttons.addWidget(catalog)
            buttons.addStretch()
            bar=QWidget()
            bar.setLayout(buttons)
            container.addWidget(bar)
            storage=QPushButton(self.tr("Хранилище и перенос данных","Storage and data transfer"))
            storage.clicked.connect(self.open_maintenance);container.addWidget(storage)
            changelog=QPushButton(self.tr("История версий","Release notes"))
            changelog.clicked.connect(self.show_release_notes);container.addWidget(changelog)
            page.status.clear()
        page.on_result=render
        return page

    def config_saved(self,changes):
        previous=self.language
        self.language=changes.get("language",self.language)
        self.services.set_language(self.language)
        self.message.setText(self.t("save"))
        if previous!=self.language:
            self.twitch_model=None;self.twitch_status_label=None
            for page in self.pages.values():
                page.close_request()
                self.stack.removeWidget(page)
                page.deleteLater()
            self.pages.clear()
            self.navigate(self.current)

    def notifications(self):
        def show(rows):
            body="\n\n".join(f"{date} · {text[0]}\n{text[1]}" for _,text,date,_ in rows)
            QMessageBox.information(self,self.tr("Уведомления","Notifications"),body or self.t("empty"))
            self.run_command(self.services.mark_notifications)
        self.run_command(self.services.notifications,show)

    def check_update(self):
        def available(release):
            if not release:
                self.message.setText(self.tr("Установлена последняя версия","Up to date"))
                return
            version=release.tag if hasattr(release,"tag") else str(release)
            if QMessageBox.question(self,"DBD Tracker",self.tr("Установить обновление ","Install update ")+version+"?")==QMessageBox.StandardButton.Yes:
                self.run_command(lambda:self.services.download_update(release),self.install_update)
        self.run_command(self.services.check_update,available)

    def install_update(self,tag):
        self.update_tag=tag
        self.exit_program()

    def refresh_current(self):
        page=self.pages.get(self.current)
        if page:
            page.refresh()

    def twitch_table(self,rows):
        return Table(tuple(self.tr(ru,en) for ru,en in (("Ник","Nickname"),("Канал","Channel"),("Статус","State"),("Встречи","Meetings"))),
            tuple((r["nickname"],r["channel"],r["state"],r["meetings"]) for r in rows),
            tuple(r["nickname"] for r in rows),len(rows))

    def twitch_lobby_status(self,snapshot):
        from dbd_tracker.streamer_journal import lobby_status_text
        role=snapshot.get("twitch_lobby_role","")
        phase=snapshot.get("phase","unknown")
        reason=snapshot.get("twitch_lobby_reason",snapshot.get("twitch_status","waiting"))
        if phase=="lobby" and role:return lobby_status_text(role,self.tr)
        if reason=="disabled":return self.tr("Распознавание отключено","Detection disabled")
        if phase=="lobby":return lobby_status_text("",self.tr)
        if phase in ("match","loading","results"):return self.tr("Вне лобби","Outside lobby")
        return self.tr("Ожидание или распознавание лобби","Waiting for or detecting lobby")

    def poll(self):
        snapshot=self.runtime.snapshot()
        phase=snapshot.get("phase","unknown")
        role=snapshot.get("twitch_lobby_role","")
        phase_label=self.runtime_label("lobby_"+role if phase=="lobby" and role in ("killer","survivor") else phase)
        self.game_status.setText(self.runtime_label(snapshot.get("capture","starting"))+" · "+phase_label)
        self.notify_btn.setText("! "+str(snapshot.get("notifications",0)))
        self.notify_btn.setToolTip(self.tr("Уведомления","Notifications"))
        if snapshot.get("error"):
            self.message.setText(snapshot["error"])
        if self.isVisible() and self.current=="overlays" and getattr(self,"twitch_model",None) is not None:
            self.twitch_model.replace(self.twitch_table(snapshot.get("twitch_rows",[])))
            if getattr(self,"twitch_status_label",None) is not None:self.twitch_status_label.setText(self.twitch_lobby_status(snapshot))
        revision=snapshot.get("revision")
        if self.ready and self.isVisible() and revision!=self.last_revision:
            self.last_revision=revision
            if self.current in ("overview","matches","players","perks","statistics","diagnostics"):
                self.refresh_current()
        if self.ready and self.isVisible() and self.current in ("diagnostics","timeline"):
            page=self.pages.get(self.current)
            if page and page.request._running is None:
                self.refresh_current()
        while True:
            try:
                kind,key=self.runtime.ui_events.get_nowait()
            except Exception:
                break
            if kind=="review":
                self.pending_review=key
        if self.pending_review and self.ready and not self.command_busy and self.review is None:
            key=self.pending_review
            self.pending_review=None
            self.showNormal()
            self.open_draft(lambda:self.services.review_draft(key))

    def setup_tray(self):
        self.tray=None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray=QSystemTrayIcon(self)
            self.tray.setIcon(self.windowIcon())
            menu=QMenu()
            menu.addAction(self.tr("Открыть","Open"),self.showNormal)
            menu.addAction(self.tr("Выход","Exit"),self.exit_program)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(lambda reason:self.showNormal() if reason==QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()

    def exit_program(self):
        self.closing=True
        self.close()

    def closeEvent(self,event):
        if self.review is not None and self.review.saving:
            event.ignore()
            return
        if not self.closing and self.tray and str(self.prefs.value("tray","true")).lower()=="true":
            self.hide()
            event.ignore()
            return
        self.closing=True
        self.prefs.setValue("window/geometry",self.saveGeometry())
        self.poller.stop()
        for page in self.pages.values():
            page.close_request()
        self.commands.close()
        if self.review:
            self.review.reject()
        self.runtime.close()
        self.presenter.close()
        if self.tray:
            self.tray.hide()
        self.prefs.sync()
        event.accept()
        QApplication.instance().quit()


def run_production(cfg,store,*,data=None,config_path=None):
    from dbd_tracker import tracker as domain
    from dbd_tracker.runtime import CoreRuntime
    app=QApplication.instance() or QApplication(["DBD Tracker"])
    app.setApplicationName("DBD Tracker")
    icon=QIcon(str(domain.ROOT/"assets"/"logo.ico"))
    app.setWindowIcon(icon)
    if not cfg.get("my_nickname"):
        name,ok=QInputDialog.getText(None,"DBD Tracker",
            "Ник в итоговой таблице / Scoreboard nickname")
        if not ok or not name.strip():
            return None
        cfg={**cfg,"my_nickname":name.strip()}
        domain.save_config(domain.validate_settings(cfg),config_path or domain.CONFIG)
    def screen_size():
        if sys.platform=="win32":
            import ctypes
            u=ctypes.windll.user32
            return u.GetSystemMetrics(0),u.GetSystemMetrics(1)
        return 1920,1080
    runtime=CoreRuntime(cfg,store,data or domain.DATA,config_path or domain.CONFIG,screen_size=screen_size)
    services=ProductionServices(runtime)
    shell=ProductionShell(runtime,services)
    shell.setWindowIcon(icon)
    shell.show()
    try:
        app.exec()
    finally:
        runtime.close()
    return shell.update_tag
