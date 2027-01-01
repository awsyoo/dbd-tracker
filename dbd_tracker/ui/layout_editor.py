"""Normalized drag/resize editor, independent from any live overlay window."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter,QColor,QPen,QPixmap
from PySide6.QtWidgets import QWidget

class LayoutEditor(QWidget):
    changed=Signal(object)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setMinimumHeight(190)
        self.mode="map"
        self.box=(.75,.05,.22,.35)
        self.drag=None
        self.pixmap=None
        self.preview_boxes=()

    def set_image(self,data):
        if data:
            pix=QPixmap()
            pix.loadFromData(data)
            self.pixmap=pix
        else:
            self.pixmap=None
        self.update()

    def screen(self):
        ratio=self.pixmap.width()/self.pixmap.height() if self.pixmap and self.pixmap.height() else 16/9
        w=min(self.width()-16,(self.height()-16)*ratio)
        h=w/ratio
        return QRectF((self.width()-w)/2,(self.height()-h)/2,w,h)

    def geometry_box(self):
        s=self.screen()
        x,y,w,h=self.box
        return QRectF(s.left()+s.width()*x,s.top()+s.height()*y,s.width()*w,s.height()*h)

    def set_box(self,mode,box):
        self.mode=mode
        self.box=tuple(float(v) for v in box)
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        screen=self.screen()
        p.fillRect(screen,QColor("#24262d"))
        if self.pixmap:
            p.drawPixmap(screen,self.pixmap,QRectF(self.pixmap.rect()))
        if self.preview_boxes:
            p.setPen(QPen(QColor("#45bf82"),1))
            for x,y,w,h in self.preview_boxes:
                target=QRectF(screen.left()+screen.width()*x,screen.top()+screen.height()*y,screen.width()*w,screen.height()*h)
                p.fillRect(target,QColor(69,191,130,25));p.drawRect(target)
        p.setPen(QPen(QColor("#c193ff"),2))
        box=self.geometry_box()
        p.fillRect(box,QColor(122,100,170,50))
        p.drawRect(box)
        if self.mode=="hud":
            diameter=box.width()
            pitch=(box.height()-diameter)/3
            for i in range(4):
                p.drawEllipse(QRectF(box.left(),box.top()+pitch*i,diameter,diameter))
        elif self.mode!="region":
            p.drawText(box,Qt.AlignmentFlag.AlignCenter,"MAP")
        p.fillRect(QRectF(box.right()-5,box.bottom()-5,10,10),QColor("#c193ff"))
        p.end()

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:
            return
        box=self.geometry_box()
        point=event.position()
        if self.mode=="region" and self.screen().contains(point):
            self.drag=(point,self.box,"region")
            event.accept()
            return
        if box.adjusted(-8,-8,8,8).contains(point):
            corner=abs(point.x()-box.right())<10 and abs(point.y()-box.bottom())<10
            self.drag=(point,self.box,corner)
            event.accept()

    def mouseMoveEvent(self,event):
        if not self.drag:
            return
        p,box,resize=self.drag
        screen=self.screen()
        dx=(event.position().x()-p.x())/screen.width()
        dy=(event.position().y()-p.y())/screen.height()
        x,y,w,h=box
        if resize=="region":
            def normalized(p):
                return max(0,min(1,(p.x()-screen.left())/screen.width())),max(0,min(1,(p.y()-screen.top())/screen.height()))
            a,b=normalized(p);c,d=normalized(event.position())
            if abs(c-a)>=3/max(1,self.pixmap.width() if self.pixmap else 1920) and abs(d-b)>=3/max(1,self.pixmap.height() if self.pixmap else 1080):
                self.box=min(a,c),min(b,d),abs(c-a),abs(d-b)
                self.update()
            return
        if resize:
            w=max(.025,min(1-x,w+dx))
            h=max(.05,min(1-y,h+dy))
        else:
            x=max(0,min(1-w,x+dx))
            y=max(0,min(1-h,y+dy))
        self.box=x,y,w,h
        self.update()

    def mouseReleaseEvent(self,event):
        if self.drag:
            self.drag=None
            self.changed.emit(self.box)
