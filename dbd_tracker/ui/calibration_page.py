"""One explicit recognition calibration editor for all live modules."""
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QLineEdit,QFileDialog,QMessageBox
from dbd_tracker.calibration import REGIONS,SCORE_FIELDS,size_key
from .layout_editor import LayoutEditor
import json
from pathlib import Path


class CalibrationPage(QWidget):
    def __init__(self,shell):
        super().__init__();self.shell=shell;self.runtime=shell.runtime;self.services=shell.services
        self.frame=None;self.size=None;self.dirty=False;self.profile={};self.preview={};self.loaded=True
        t=shell.tr
        layout=QVBoxLayout(self)
        desc=QLabel(t("Выделяйте точные области на кадре игры. Без калибровки соответствующий модуль не работает. Ctrl+Alt+C сохраняет кадр, F9 сохраняет матч.","Draw exact regions on a game frame. Uncalibrated modules stay inactive. Ctrl+Alt+C captures a calibration frame; F9 saves a match."));desc.setWordWrap(True);layout.addWidget(desc)
        actions=QHBoxLayout();layout.addLayout(actions)
        self.button(actions,t("Снимок через 3 с","Capture in 3 s"),lambda:self.shell.run_command(self.services.calibration_frame,self.load_frame))
        self.button(actions,t("Последний снимок (Ctrl+Alt+C)","Last capture (Ctrl+Alt+C)"),self.last_frame)
        self.button(actions,t("Открыть снимок","Open screenshot"),self.open_frame)
        self.status=QLabel();layout.addWidget(self.status)
        self.group=QComboBox();self.area=QComboBox();bar=QHBoxLayout();bar.addWidget(self.group,1);bar.addWidget(self.area,2);layout.addLayout(bar)
        groups=(("map",t("Карта","Map")),("hud",t("Игровой HUD","Gameplay HUD")),("lobby",t("Меню и лобби","Menu and lobbies")),("scoreboard",t("Итоговая таблица","Scoreboard")))
        for key,name in groups:self.group.addItem(name,key)
        self.expected=QLineEdit();self.expected.setPlaceholderText(t("Точный текст маяка роли (необязательно)","Exact role marker text (optional)"));layout.addWidget(self.expected)
        self.editor=LayoutEditor();self.editor.setMinimumHeight(300);layout.addWidget(self.editor,1)
        buttons=QHBoxLayout();layout.addLayout(buttons)
        self.save=self.button(buttons,t("Подтвердить область","Confirm region"),self.save_region)
        self.remove=self.button(buttons,t("Удалить область","Remove region"),self.remove_region)
        self.test=self.button(buttons,t("Проверить область","Test region"),self.test_region)
        self.repeat=self.button(buttons,t("Повторить строки 2–5","Repeat rows 2–5"),self.repeat_rows)
        io=QHBoxLayout();layout.addLayout(io)
        self.button(io,t("Экспорт профилей","Export profiles"),self.export_profiles)
        self.button(io,t("Импорт профилей","Import profiles"),self.import_profiles)
        io.addStretch(1)
        self.group.currentIndexChanged.connect(self.populate)
        self.area.currentIndexChanged.connect(self.select)
        self.editor.changed.connect(self.drawn)
        self.expected.textEdited.connect(lambda _:self.update_buttons())
        self.populate();self.refresh()

    def button(self,layout,label,action):
        button=QPushButton(label);button.clicked.connect(action);layout.addWidget(button);return button

    def refresh(self):
        self.profile=self.runtime.calibration.snapshot()["profiles"]
        self.populate()

    def deactivate(self):pass

    def close_request(self):
        # Commands are owned and closed by ProductionShell, not this page.
        self.deactivate()

    def populate(self,*_):
        prior=self.area.currentData();group=self.group.currentData();entries=self.entries()
        self.area.blockSignals(True);self.area.clear()
        for key,(ru,en) in REGIONS.items():
            if key.startswith(group+"."):
                label=self.shell.tr(ru,en)+( "  ✓" if key in entries else "")
                self.area.addItem(label,key)
        if prior and self.area.findData(prior)>=0:self.area.setCurrentIndex(self.area.findData(prior))
        self.area.blockSignals(False);self.select()

    def entries(self):return self.profile.get(size_key(self.size),{}) if self.size else {}

    def select(self,*_):
        key=self.area.currentData();entry=self.entries().get(key);self.dirty=False;self.preview={};self.editor.preview_boxes=()
        self.expected.setVisible(key in ("lobby.killer.marker","lobby.survivor.marker"))
        self.expected.setText(entry.get("expected","") if entry else "")
        if entry and self.size:self.editor.set_box("region",self.normalized(entry["box"]))
        else:self.editor.set_box("region",(.0,.0,.0,.0))
        self.update_buttons()

    def normalized(self,box):
        x,y,r,b=box;w,h=self.size;return (x/w,y/h,(r-x)/w,(b-y)/h)

    def pixels(self):
        x,y,w,h=self.editor.box;sw,sh=self.size;return [round(x*sw),round(y*sh),round((x+w)*sw),round((y+h)*sh)]

    def drawn(self,box):
        if self.frame and box[2]>0 and box[3]>0:self.dirty=True
        self.update_buttons()

    def update_buttons(self):
        key=self.area.currentData();entries=self.entries();old=entries.get(key)
        ready=bool(self.frame and self.size and (self.dirty or old))
        self.save.setEnabled(ready);self.test.setEnabled(ready);self.remove.setEnabled(bool(old))
        self.repeat.setEnabled(bool(self.frame and self.group.currentData()=="scoreboard"))
        if not self.size:
            self.status.setText(self.shell.tr("Сначала откройте полноразмерный кадр окна игры","Open a full-size game window frame first"));return
        groups={"map":("map.intro","map.tab"),"hud":("hud.portraits","hud.killer.objective","hud.survivor.objective"),"lobby":("lobby.ready","lobby.back","lobby.killer.marker","lobby.survivor.marker",*(f"lobby.{r}.nick.{i}" for r in ("killer","survivor") for i in range(1,5))),"scoreboard":("scoreboard.title",*SCORE_FIELDS)}
        required=groups[self.group.currentData()];done=sum(k in entries for k in required)
        self.status.setText(f"{self.size[0]}×{self.size[1]} | "+self.shell.tr(f"Настроено {done}/{len(required)} основных зон",f"Configured {done}/{len(required)} primary regions"))

    def load_frame(self,data):
        if not data:raise ValueError("No saved calibration frame")
        self.editor.set_image(data)
        if self.editor.pixmap is None or self.editor.pixmap.isNull():raise ValueError("Invalid screenshot")
        self.frame=data;self.size=(self.editor.pixmap.width(),self.editor.pixmap.height());self.refresh()

    def open_frame(self):
        path,_=QFileDialog.getOpenFileName(self,self.shell.tr("Кадр окна игры","Game window frame"),"","Images (*.png *.jpg *.jpeg *.webp)")
        if path:self.shell.run_command(lambda:self.services.calibration_frame(path),self.load_frame)

    def last_frame(self):self.shell.run_command(self.services.last_calibration_frame,self.load_frame)

    def saved(self,raw):
        self.profile=raw["profiles"];self.populate();self.shell.message.setText(self.shell.tr("Область сохранена","Region saved"))

    def save_region(self):
        if not self.size:return
        key=self.area.currentData();entry={"box":self.pixels(),"expected":self.expected.text().strip() if self.expected.isVisible() else ""};size=self.size
        self.shell.run_command(lambda:self.runtime.save_calibration(size,{key:entry}),self.saved)

    def remove_region(self):
        size=self.size;key=self.area.currentData()
        if size and QMessageBox.question(self,self.shell.tr("Удаление","Remove"),self.shell.tr("Удалить эту область?","Remove this calibrated area?"))==QMessageBox.StandardButton.Yes:
            self.shell.run_command(lambda:self.runtime.save_calibration(size,{key:None}),self.saved)

    def test_region(self):
        data,size,key,box=self.frame,self.size,self.area.currentData(),self.pixels()
        self.shell.run_command(lambda:self.services.test_calibration_region(data,size,key,box),lambda result:self.shell.message.setText(str(result)))

    def repeat_rows(self):
        try:preview=self.runtime.calibration.repeat_scoreboard(self.size)
        except ValueError as exc:self.shell.message.setText(str(exc));return
        self.editor.preview_boxes=tuple(self.normalized(entry["box"]) for entry in preview.values());self.editor.update()
        if QMessageBox.question(self,self.shell.tr("Проверка строк","Review generated rows"),self.shell.tr("Проверьте зелёные прямоугольники. Подтвердить строки 2–5? Каждую зону можно потом изменить.","Check the green rectangles. Approve rows 2–5? Every area can be edited later."))==QMessageBox.StandardButton.Yes:
            size=self.size;self.shell.run_command(lambda:self.runtime.save_calibration(size,preview),self.saved)
        else:self.editor.preview_boxes=();self.editor.update()

    def export_profiles(self):
        path,_=QFileDialog.getSaveFileName(self,self.shell.tr("Экспорт калибровки","Export calibration"),"calibration.json","JSON (*.json)")
        if path:
            raw=self.runtime.calibration.snapshot()
            self.shell.run_command(lambda:Path(path).write_text(json.dumps(raw,ensure_ascii=False,indent=2),encoding="utf-8"))

    def import_profiles(self):
        path,_=QFileDialog.getOpenFileName(self,self.shell.tr("Импорт калибровки","Import calibration"),"","JSON (*.json)")
        if path and QMessageBox.question(self,self.shell.tr("Импорт","Import"),self.shell.tr("Заменить профили совпадающих разрешений?","Replace profiles with matching resolutions?"))==QMessageBox.StandardButton.Yes:
            self.shell.run_command(lambda:self.runtime.import_calibration(json.loads(Path(path).read_text(encoding="utf-8"))),self.saved)
