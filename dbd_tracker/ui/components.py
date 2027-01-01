"""Shared models and controls for production pages."""
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QPixmap,QIcon
from PySide6.QtWidgets import QTableView, QHeaderView, QAbstractItemView, QComboBox, QLabel


class GridModel(QAbstractTableModel):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.headers=()
        self.rows=()
        self.keys=()
        self.decorations={}
        self.icons={}

    def rowCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self,parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self,section,orientation,role=Qt.ItemDataRole.DisplayRole):
        if role==Qt.ItemDataRole.DisplayRole and orientation==Qt.Orientation.Horizontal:
            if 0<=section<len(self.headers):
                return self.headers[section]
        return super().headerData(section,orientation,role)

    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0<=index.row()<len(self.rows):
            return None
        row=self.rows[index.row()]
        if role==Qt.ItemDataRole.DisplayRole and 0<=index.column()<len(row):
            return str(row[index.column()]) if row[index.column()] is not None else ""
        if role==Qt.ItemDataRole.DecorationRole:
            key=(index.row(),index.column())
            if key in self.decorations:
                if key not in self.icons:
                    image=QPixmap()
                    image.loadFromData(self.decorations[key],"PNG")
                    if len(self.icons)>=256:self.icons.clear()
                    self.icons[key]=QIcon(image.scaled(26,26,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
                return self.icons[key]
        if role==Qt.ItemDataRole.UserRole and index.row()<len(self.keys):
            return self.keys[index.row()]
        return None

    def replace(self,table):
        decorations={(r,c):data for r,c,data in getattr(table,"decorations",()) if data}
        artwork_changed=decorations!=self.decorations
        if artwork_changed:
            self.decorations=decorations;self.icons.clear()
        # Preserve the QModelIndex and selection for unchanged snapshots.
        if self.headers==table.headers and self.keys==table.keys and len(self.rows)==len(table.rows):
            old=self.rows
            self.rows=table.rows
            for i,(before,after) in enumerate(zip(old,self.rows)):
                if (before!=after or artwork_changed) and self.headers:
                    self.dataChanged.emit(self.index(i,0),self.index(i,len(self.headers)-1))
            return
        self.beginResetModel()
        self.headers,self.rows,self.keys=table.headers,table.rows,table.keys
        self.endResetModel()


def grid(model):
    table=QTableView()
    table.setModel(model)
    table.setAlternatingRowColors(True)
    table.setShowGrid(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(34)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    table.horizontalHeader().setStretchLastSection(True)
    return table


def selected_key(table,model):
    rows=table.selectionModel().selectedRows()
    return model.keys[rows[0].row()] if rows and rows[0].row()<len(model.keys) else None


def combo(items):
    result=QComboBox()
    for title,value in items:
        result.addItem(title,value)
    return result


def muted(text=""):
    result=QLabel(text)
    result.setProperty("muted",True)
    result.setWordWrap(True)
    return result
