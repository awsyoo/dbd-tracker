"""Secondary analytical workspaces, loaded on demand from the existing domain."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPen, QBrush, QPainter
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QWidget,
    QSplitter,QGraphicsView,QGraphicsScene,QTableWidget,QTableWidgetItem,QHeaderView,QSpinBox,QComboBox)
from .components import GridModel,grid,selected_key,combo,muted
from .view_models import LatestRequest
from .advanced_services import Analytics,Report


ANALYSES=(
    ("personal","Моя статистика","Personal statistics"),
    ("characters","Персонажи","Characters"),
    ("maps","Статистика карт","Map statistics"),
    ("sessions","Игровые сессии","Play sessions"),
    ("matchups","Против убийц","Against killers"),
    ("heatmap","Тепловая карта","Activity heatmap"),
    ("graph","Граф знакомств","Encounter graph"),
)


class GraphView(QGraphicsView):
    focused=Signal(object)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setMinimumHeight(190)

    def set_graph(self, data):
        scene=self.scene();scene.clear()
        if not data:return
        nodes,edges,focus=data
        coords={key:(x,y) for key,_,x,y in nodes}
        for a,b,width in edges:
            if a in coords and b in coords:
                scene.addLine(*coords[a],*coords[b],QPen(QColor("#464957"),width))
        for key,label,x,y in nodes:
            circle=scene.addEllipse(x-9,y-9,18,18,QPen(QColor("#858b9b")),
                                    QBrush(QColor("#D05056" if key==focus else "#728EC0")))
            circle.setData(0,key);circle.setToolTip(label)
            caption=scene.addSimpleText(label)
            caption.setBrush(QBrush(QColor("#dddddf")))
            caption.setPos(x-caption.boundingRect().width()/2,y+12)
            caption.setData(0,key)
        if nodes:self.fitInView(scene.itemsBoundingRect().adjusted(-20,-20,20,20),Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self,event):
        factor=1.15 if event.angleDelta().y()>0 else 1/1.15
        if .04<self.transform().m11()*factor<12:self.scale(factor,factor)

    def mouseDoubleClickEvent(self,event):
        item=self.itemAt(event.position().toPoint())
        if item is not None and item.data(0) is not None:
            self.focused.emit(tuple(item.data(0)) if isinstance(item.data(0),list) else item.data(0))
            return
        super().mouseDoubleClickEvent(event)


class AnalyticsDialog(QDialog):
    def __init__(self,shell,kind,focus=None):
        super().__init__(shell)
        self.shell,self.kind,self.focus=shell,kind,focus
        self.analytics=Analytics(shell.services)
        self.report=None
        self.loaded=False
        self.closing=False
        self.setWindowTitle(next(shell.tr(ru,en) for k,ru,en in ANALYSES if k==kind))
        self.resize(1060,670)
        self.setMinimumSize(720,460)
        layout=QVBoxLayout(self)
        controls=QHBoxLayout();layout.addLayout(controls)
        self.filters={}
        def add(key,items):
            box=combo(items); controls.addWidget(box);self.filters[key]=box.currentData
            box.currentIndexChanged.connect(self.schedule)
            return box
        tr=shell.tr
        add("days",[(tr("Всё время","All time"),None),("7",7),("30",30),("90",90)])
        if kind in ("personal","maps","heatmap"):
            add("role",shell.role_choices())
        if kind=="characters":
            add("role",shell.role_choices(False))
            add("source",[(tr("Мои","Mine"),"self"),(tr("Все","All"),"all"),
                          (tr("Союзники","Allies"),"ally"),(tr("Противники","Opponents"),"opponent"),
                          (tr("Другие","Others"),"others")])
        if kind in ("characters","maps","matchups","graph"):
            search=QLineEdit();search.setClearButtonEnabled(True);search.setPlaceholderText(tr("Поиск…","Search…"))
            controls.addWidget(search,1);self.filters["query"]=search.text
            search.textChanged.connect(self.schedule)
        if kind in ("maps","matchups","heatmap"):
            from dbd_tracker import tracker as domain
            options=[(tr("Все персонажи","All characters"),"")]
            options+=sorted((domain.character_display_name(k,shell.language),k) for k,v in domain.CHARACTERS.items()
                             if kind!="matchups" or v["role"]=="survivor")
            add("character",options)
        if kind=="sessions":
            add("gap",[(f"{n} "+tr("мин","min"),n) for n in (60,30,90,120,180)])
        if kind=="heatmap":
            add("metric",[(tr("Матчи","Matches"),"matches"),(tr("Победы","Wins"),"win_rate"),
                          (tr("Очки","Score"),"score"),(tr("Побеги","Escapes"),"escape_rate"),
                          (tr("Убийства за матч","Kills per match"),"kills_per_match"),
                          (tr("Убийства","Kill rate"),"kill_rate"),("4K","four_k_rate")])
        if kind=="graph":
            minimum=QSpinBox();minimum.setRange(1,100);minimum.setPrefix(tr("Связей ≥ ","Shared ≥ "))
            controls.addWidget(minimum);self.filters["minimum"]=minimum.value
            minimum.valueChanged.connect(self.schedule)
            reset=QPushButton(tr("Весь граф","Full graph"))
            reset.clicked.connect(self.reset_focus);controls.addWidget(reset)
        controls.addStretch()
        self.note=muted("");layout.addWidget(self.note)
        self.summary=muted("");layout.addWidget(self.summary)
        self.model=GridModel(self);self.table=grid(self.model)
        self.details=GridModel(self);self.detail_view=grid(self.details)
        self.detail_note=muted("")
        if kind=="heatmap":
            self.heat=QTableWidget(7,24)
            self.heat.setHorizontalHeaderLabels([str(i) for i in range(24)])
            self.heat.setVerticalHeaderLabels(tr("Пн Вт Ср Чт Пт Сб Вс","Mon Tue Wed Thu Fri Sat Sun").split())
            self.heat.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.heat.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.heat.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            layout.addWidget(self.heat,1)
        else:
            split=QSplitter(Qt.Orientation.Vertical)
            if kind=="graph":
                self.graph=GraphView();split.addWidget(self.graph);self.graph.focused.connect(self.set_focus)
            split.addWidget(self.table)
            if kind!="personal":
                detail=QWidget();box=QVBoxLayout(detail);box.addWidget(self.detail_note);box.addWidget(self.detail_view,1)
                split.addWidget(detail)
            layout.addWidget(split,1)
        self.table.selectionModel().selectionChanged.connect(self.selection)
        self.detail_view.doubleClicked.connect(self.open_match)
        if kind=="graph":self.table.doubleClicked.connect(lambda _:self.set_focus(selected_key(self.table,self.model)))
        self.request=LatestRequest(self,cancel_reads=True);self.request.ready.connect(self.apply);self.request.failed.connect(self.note.setText)
        self.debounce=QTimer(self);self.debounce.setSingleShot(True);self.debounce.setInterval(180)
        self.debounce.timeout.connect(self.refresh)
        self.refresh()

    def schedule(self,*_):
        if not hasattr(self,"debounce"):return
        self.request.invalidate();self.debounce.start()

    def reset_focus(self):
        self.focus=None;self.refresh()

    def set_focus(self,key):
        if key is not None:self.focus=key;self.refresh()

    def refresh(self):
        args={k:getter() for k,getter in self.filters.items()}
        if self.kind=="graph":args["focus"]=self.focus
        self.note.setText(self.shell.t("load"))
        self.request.submit(lambda:getattr(self.analytics,self.kind)(**args))

    def apply(self,report):
        self.report=report
        self.note.setText(report.note)
        self.summary.setText("   ·   ".join(f"{label}: {value}" for label,value in report.summary))
        if self.kind=="heatmap":
            for y,row in enumerate(report.heatmap):
                for x,(value,color,sample) in enumerate(row):
                    item=QTableWidgetItem(value);item.setBackground(QColor(color))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter);item.setToolTip(self.shell.tr("Выборка","Sample")+f": {sample}")
                    self.heat.setItem(y,x,item)
            self.loaded=True
            return
        self.model.replace(report)
        if self.kind=="graph":self.graph.set_graph(report.graph)
        if report.rows and report.keys:self.table.selectRow(0)
        else:self.selection()
        self.loaded=True

    def selection(self,*_):
        if self.report is None:return
        key=selected_key(self.table,self.model)
        details=self.report.details.get(key,Report((),()))
        self.details.replace(details);self.detail_note.setText(details.note)

    def open_match(self,*_):
        key=selected_key(self.detail_view,self.details)
        if key is not None:
            self.accept();self.shell.open_draft(lambda:self.shell.services.history_draft(key))

    def done(self,result):
        self.debounce.stop();self.request.close()
        super().done(result)
