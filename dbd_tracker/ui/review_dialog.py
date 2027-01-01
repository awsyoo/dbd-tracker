"""Retained-scoreboard review. Original crops, no OCR or SQL in widgets."""
import io
from PySide6.QtCore import Qt, QStringListModel
from PySide6.QtGui import QPixmap,QKeySequence,QShortcut
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QScrollArea,QWidget,
    QFrame,QLabel,QLineEdit,QComboBox,QCompleter,QPushButton,QMessageBox)
from .components import combo,muted
from .view_models import LatestRequest


class ReviewDialog(QDialog):
    def __init__(self,services,draft,parent=None,after_save=lambda:None):
        super().__init__(parent)
        self.services,self.draft,self.after_save=services,draft,after_save
        self.inputs=[]
        self.map_changed=False
        self.saving=False
        self.setWindowTitle("DBD Tracker · "+draft.title)
        self.resize(1120,760)
        self.setMinimumSize(720,460)
        layout=QVBoxLayout(self)
        heading=QHBoxLayout()
        heading.addWidget(QLabel(draft.title))
        heading.addStretch()
        choices=draft.choices
        self.map=combo([(label,key) for label,key in choices["map"].items()])
        index=self.map.findData(draft.map_id)
        self.map.setCurrentIndex(max(0,index))
        self.map.currentIndexChanged.connect(self._map_changed)
        if not draft.map_id:self.map.setStyleSheet("border: 1px solid #efa464;")
        heading.addWidget(QLabel(services.L("Карта")))
        heading.addWidget(self.map)
        layout.addLayout(heading)
        uncertain=sum(len(x) for x in draft.warnings)+sum(p is None for r in draft.rows for p in r.perks)
        layout.addWidget(muted(services.L("На проверке")+f": {uncertain}"))
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        body=QWidget()
        rows=QVBoxLayout(body)
        for i,row in enumerate(draft.rows):
            frame=QFrame()
            frame.setProperty("panel",True)
            contents=QVBoxLayout(frame)
            if draft.original is not None and len(row.row_box)==4:
                # Preserve exactly the approved row fragment, not a crop from
                # the legacy reference-resolution canvas.
                data=io.BytesIO();draft.original.crop(row.row_box).save(data,format="PNG")
                pix=QPixmap();pix.loadFromData(data.getvalue(),"PNG")
                fragment=QLabel();fragment.setPixmap(pix.scaled(420,64,Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
                contents.addWidget(fragment)
            fields=QGridLayout()
            character=QComboBox()
            character.setEditable(True)
            character.addItems(choices["characters"][row.role])
            character.setEditText(choices["character_labels"].get(row.character,row.character))
            nickname=QLineEdit(row.nickname)
            score=QLineEdit("" if row.score is None or row.score<0 else str(row.score))
            status=combo([(v,k) for k,v in choices["status"].items()])
            status.setCurrentIndex(max(0,status.findData(row.status)))
            result=combo([(v,k) for k,v in choices["outcome"].items()])
            result.setCurrentIndex(max(0,result.findData(row.outcome)))
            result.setEnabled(row.role=="survivor")
            fields.addWidget(QLabel(f"#{row.slot}"),0,0)
            for column,(title,key,widget) in enumerate((
                    ("Персонаж","character",character),("Ник","nickname",nickname),
                    ("Очки","score",score),("Статус","status",status),("Исход","outcome",result)),1):
                fields.addWidget(muted(services.L(title)),0,column)
                fields.addWidget(widget,1,column)
                if key in draft.warnings[i]:
                    widget.setStyleSheet("border: 1px solid #efa464;")
                if isinstance(widget,QLineEdit):
                    widget.textEdited.connect(lambda _,w=widget:w.setStyleSheet(""))
                elif isinstance(widget,QComboBox):
                    widget.currentTextChanged.connect(lambda _,w=widget:w.setStyleSheet(""))
            contents.addLayout(fields)
            perkline=QGridLayout()
            pickers=[]
            for j in range(4):
                tile=QLabel()
                tile.setFixedSize(48,48)
                tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
                original=draft.crops[i][j]
                if original:
                    pix=QPixmap()
                    pix.loadFromData(original,"PNG")
                    tile.setPixmap(pix.scaled(48,48,Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
                else:
                    tile.setText("–")
                picker=QComboBox()
                picker.setEditable(True)
                picker.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                options=choices["perks"][row.role]
                names=list(options)
                value=row.perks[j]
                aliases=sorted({alias for values in options.values() for alias in values},key=str.casefold)
                picker.addItems([choices["unknown"],choices["empty"],*names])
                # The completer searches both locales and historical identifiers.
                completer=QCompleter(QStringListModel(aliases+names,picker),picker)
                completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                completer.setFilterMode(Qt.MatchFlag.MatchContains)
                picker.setCompleter(completer)
                if value is None:
                    picker.setEditText(choices["unknown"])
                    picker.setStyleSheet("border: 1px solid #efa464;")
                elif value=="":
                    picker.setEditText(choices["empty"])
                else:
                    label=next((label for label,values in options.items() if value in values),value)
                    picker.setEditText(label)
                ranked=draft.candidates[i][j]
                if ranked:
                    tooltip="\n".join(f"{name}: {confidence:.2f}" for name,confidence in ranked)
                    tile.setToolTip(tooltip)
                    picker.setToolTip(tooltip)
                    for name,_ in ranked:
                        if picker.findText(name)<0:
                            picker.insertItem(0,name)
                picker.currentTextChanged.connect(lambda _,w=picker:w.setStyleSheet(""))
                pickers.append(picker)
                perkline.addWidget(tile,0,j*2)
                perkline.addWidget(picker,0,j*2+1)
            contents.addLayout(perkline)
            rows.addWidget(frame)
            self.inputs.append((character,nickname,score,status,result,pickers))
        rows.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll,1)
        footer=QHBoxLayout()
        self.error=muted("")
        footer.addWidget(self.error,1)
        self.defer=QPushButton(services.L("Отложить") if draft.kind=="queue" else services.L("Отмена"))
        self.defer.clicked.connect(self.reject)
        self.save=QPushButton(services.L("Сохранить")+"  Ctrl+Enter")
        self.save.setProperty("primary",True)
        self.save.clicked.connect(self.commit)
        footer.addWidget(self.defer)
        footer.addWidget(self.save)
        layout.addLayout(footer)
        self.shortcut=QShortcut(QKeySequence("Ctrl+Return"),self)
        self.shortcut.activated.connect(self.commit)
        self.request=LatestRequest(self)
        self.request.ready.connect(self.saved)
        self.request.failed.connect(self.failed)

    def _map_changed(self,*args):
        self.map_changed=True
        self.map.setStyleSheet("")

    def commit(self):
        if self.saving:
            return
        rows=[]
        for character,nickname,score,status,result,pickers in self.inputs:
            rows.append({"character":character.currentText(),"nickname":nickname.text(),
                         "score":score.text(),"status":status.currentData(),"outcome":result.currentData(),
                         "perks":[picker.currentText() for picker in pickers]})
        selected=self.map.currentData()
        self.saving=True
        self.save.setEnabled(False)
        self.defer.setEnabled(False)
        self.error.setText(self.services.L("Сохранение..."))
        changed=self.map_changed
        self.request.submit(lambda:self.services.save_draft(self.draft,rows,selected,changed))

    def saved(self,_):
        self.saving=False
        self.after_save()
        self.accept()

    def failed(self,message):
        self.saving=False
        self.error.setText(message)
        self.save.setEnabled(True)
        self.defer.setEnabled(True)

    def reject(self):
        if not self.saving:
            super().reject()

    def closeEvent(self,event):
        if self.saving:
            event.ignore()
        else:
            super().closeEvent(event)
