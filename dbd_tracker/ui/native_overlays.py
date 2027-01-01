"""Qt-only desktop presentation of the three existing overlays.

The core owns decisions/coordinates; the portal coalesces frames until GUI
dispatch. Native positioning on Windows uses physical desktop coordinates.
"""
import ctypes
import math
import sys
import time

from PySide6.QtCore import QRectF, Qt, QTimer, QPointF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPolygonF, QGuiApplication
from PySide6.QtWidgets import QWidget

from dbd_tracker.map_overlay import map_window_layout, map_hint_width
from dbd_tracker.hook_timer_window import draw_slot, hook_badge_geometry, _face
from dbd_tracker.streamer_window import LABELS, PENDING, badge_anchor
from dbd_tracker.twitch_api import advertises, unverified_advertisement


def _color(value, opacity=1.):
    color = QColor(value or "transparent")
    color.setAlphaF(max(0., min(1., opacity * color.alphaF())))
    return color


class Surface(QWidget):
    def __init__(self,on_error=lambda:None):
        flags = (Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                 Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                 Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.draw = None
        self.on_error=on_error
        self.error=False
        self.position = None
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def place(self, x, y, w, h):
        self.error=False
        pos = tuple(map(int, (x, y, w, h)))
        if min(pos[2:]) <= 0:
            self.hide()
            return
        if pos != self.position or not self.isVisible():
            if sys.platform == "win32" and QGuiApplication.platformName().casefold()=="windows":
                from ctypes import wintypes
                hwnd = int(self.winId())
                u = ctypes.windll.user32
                get = u.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else u.GetWindowLongW
                put = u.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else u.SetWindowLongW
                get.argtypes = [wintypes.HWND, ctypes.c_int]
                get.restype = ctypes.c_ssize_t
                put.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
                put.restype = ctypes.c_ssize_t
                put(hwnd, -20, (get(hwnd,-20) | 0x20 | 0x08000000 | 0x80) & ~0x40000)
                self.show()
                u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
                u.SetWindowPos.restype = wintypes.BOOL
                if not u.SetWindowPos(hwnd, ctypes.c_void_p(-1), *pos, 0x0010 | 0x0040):
                    self.hide()
                    raise OSError("Could not position overlay")
                try:
                    u.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
                    u.SetWindowDisplayAffinity(hwnd, 0x11)
                except (AttributeError, OSError):
                    pass
            else:
                self.setGeometry(*pos)
                self.show()
            self.position = pos
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            p.fillRect(self.rect(), Qt.GlobalColor.transparent)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            if self.position and self.draw:
                p.scale(self.width()/max(1,self.position[2]), self.height()/max(1,self.position[3]))
                self.draw(p)
        except Exception:
            self.error=True
            self.on_error()
            # Remove the failed draw, not the logical timer or game state.
            self.draw=None
        finally:
            p.end()


class MapWindow:
    def __init__(self,on_error=lambda:None):
        self.surface = Surface(on_error)
        self.image = None
        self.key = None

    def show(self, pixels, rect, cfg, hint=""):
        key,width,height,rgba=pixels
        if key != self.key:
            self.image=QImage(rgba,width,height,width*4,QImage.Format.Format_RGBA8888).copy()
            self.key=key
        (x,y,w,h),image_box,band,font_size=map_window_layout(
            rect,(self.image.width(),self.image.height()),cfg,hint)
        def paint(p):
            p.setOpacity(cfg.opacity/100)
            if band:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(32,33,37,210))
                caption_width=min(w,map_hint_width(hint,font_size))
                caption_left=(w-caption_width)/2
                p.drawRoundedRect(QRectF(caption_left,0,caption_width,band),3,3)
                font=QFont("Segoe UI")
                font.setPixelSize(font_size)
                p.setFont(font)
                p.setPen(QColor("#cfd0d4"))
                p.drawText(QRectF(caption_left+5,0,caption_width-10,band),Qt.AlignmentFlag.AlignCenter,hint)
            p.drawImage(QRectF(*image_box),self.image)
        self.surface.draw = paint
        self.surface.place(x,y,w,h)
        return 1

    def hide(self):
        self.surface.hide()

    def destroy(self):
        self.surface.close()
        self.surface.deleteLater()


class Canvas:
    """Painter adapter for the established, tested timer geometry."""
    def __init__(self, p):
        self.p = p

    def _alpha(self, kwargs):
        key = kwargs.get("stipple", kwargs.get("outlinestipple", ""))
        return {"gray75":.75,"gray50":.5,"gray25":.25}.get(key,1.)

    def _pen(self, color, width=1, **kwargs):
        if not color:
            self.p.setPen(Qt.PenStyle.NoPen)
        else:
            pen = QPen(_color(color,self._alpha(kwargs)))
            pen.setWidthF(float(width))
            if kwargs.get("capstyle")=="round":
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            self.p.setPen(pen)

    def _brush(self, fill, kwargs):
        self.p.setBrush(_color(fill,self._alpha(kwargs)) if fill else Qt.BrushStyle.NoBrush)

    def create_oval(self,x0,y0,x1,y1,**kwargs):
        self._pen(kwargs.get("outline"),kwargs.get("width",1),**{k:v for k,v in kwargs.items() if k!="width"})
        self._brush(kwargs.get("fill"),kwargs)
        self.p.drawEllipse(QRectF(x0,y0,x1-x0,y1-y0))

    def create_arc(self,x0,y0,x1,y1,**kwargs):
        self._pen(kwargs.get("outline"),kwargs.get("width",1),**{k:v for k,v in kwargs.items() if k!="width"})
        self.p.setBrush(Qt.BrushStyle.NoBrush)
        self.p.drawArc(QRectF(x0,y0,x1-x0,y1-y0),round(kwargs["start"]*16),round(kwargs["extent"]*16))

    def create_text(self,x,y,**kwargs):
        spec = kwargs["font"]
        font = QFont(spec[0])
        font.setPixelSize(abs(spec[1]))
        font.setBold(len(spec)>2 and spec[2]=="bold")
        self.p.setFont(font)
        self._pen(kwargs.get("fill"),**kwargs)
        m = QFontMetrics(font)
        self.p.drawText(QRectF(x-m.horizontalAdvance(kwargs["text"])/2-2,y-m.height()/2,
                            m.horizontalAdvance(kwargs["text"])+4,m.height()),
                        Qt.AlignmentFlag.AlignCenter,kwargs["text"])

    def create_polygon(self,*coords,**kwargs):
        self._pen(kwargs.get("outline"),kwargs.get("width",1),**{k:v for k,v in kwargs.items() if k!="width"})
        self._brush(kwargs.get("fill"),kwargs)
        self.p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in zip(coords[::2],coords[1::2])]))

    def create_line(self,x0,y0,x1,y1,**kwargs):
        self._pen(kwargs.get("fill"),kwargs.get("width",1),**{k:v for k,v in kwargs.items() if k!="width"})
        self.p.drawLine(QPointF(x0,y0),QPointF(x1,y1))


class TimerWindow:
    def __init__(self,on_error=lambda:None):
        self.surface = Surface(on_error)

    def show(self, centres, values, scale, opacity, rect=None):
        bounds = []
        for (x,y,d), row in zip(centres,values):
            if any(_face(v) for v in row[:2]):
                bounds.append((x-d*1.4,y-d*.85,x+d*.95,y+d*.95))
            if len(row)>2 and row[2]:
                bx,cy,bw,bh,_,_ = hook_badge_geometry(x,y,d,row[2],scale)
                bounds.append((bx-2,cy-bh/2-2,bx+bw+3,cy+bh/2+2))
        if not bounds:
            self.hide()
            return 0
        left,top = math.floor(min(b[0] for b in bounds)),math.floor(min(b[1] for b in bounds))
        right,bottom = math.ceil(max(b[2] for b in bounds)),math.ceil(max(b[3] for b in bounds))
        if rect:
            left,top,right,bottom = max(left,rect[0]),max(top,rect[1]),min(right,rect[2]),min(bottom,rect[3])
        width,height = right-left,bottom-top
        if min(width,height)<=0:
            self.hide()
            return 0
        def paint(p):
            p.setOpacity(opacity/100)
            canvas=Canvas(p)
            now=time.monotonic()
            for (x,y,d),row in zip(centres,values):
                draw_slot(canvas,x-left,y-top,d,*row[:2],scale,min_x=(rect[0]-left if rect else -left),
                          now=now,hook=row[2] if len(row)>2 else None,max_x=width)
        self.surface.draw = paint
        self.surface.place(left,top,width,height)
        return sum(v is not None for row in values for v in row)

    def hide(self):
        self.surface.hide()

    def destroy(self):
        self.surface.close()
        self.surface.deleteLater()


class TwitchWindow:
    def __init__(self,on_error=lambda:None):
        self.on_error=on_error
        self.badges = {}
        self.last_error = False

    def show(self,rect,players,statuses,offline,meetings=None,settings=None):
        meetings=meetings or {}
        left,top,right,bottom=rect
        self.last_error=False
        shown=0
        for nick,player in players.items():
            kind,_=statuses.get(nick,("recognizing",""))
            text,color=LABELS.get(kind,("…","#38383d"))
            if kind in PENDING:
                text,color="…","#38383d"
            if kind in ("live","live_dbd","live_cached","live_dbd_cached") and not advertises(nick):
                text+="?"
            if unverified_advertisement(nick,kind):
                text="TV?"
            if kind=="offline" and not offline:
                text="·"
            if meetings.get(nick) is not None:
                text+=f" ({meetings[nick]})"
            scale=getattr(settings,"badge_scale",100)
            font=QFont("Segoe UI")
            font.setPixelSize(max(8,round(13*scale/100)))
            font.setBold(True)
            metrics=QFontMetrics(font)
            w,h=metrics.horizontalAdvance(text)+12,metrics.height()+4
            x,y=badge_anchor(rect,player.box)
            x=max(left,min(x,right-w))
            y=max(top,min(y-h//2,bottom-h))
            if nick not in self.badges:
                self.badges[nick]=Surface(self.on_error)
            surface=self.badges[nick]
            def paint(p,text=text,color=color,font=font,w=w,h=h):
                p.fillRect(QRectF(0,0,w,h),QColor(color))
                p.setPen(QColor("white"))
                p.setFont(font)
                p.drawText(QRectF(0,0,w,h),Qt.AlignmentFlag.AlignCenter,text)
            try:
                surface.draw=paint
                surface.place(x,y,w,h)
                shown+=1
            except Exception:
                self.last_error=True
                self.badges.pop(nick).deleteLater()
        for nick in set(self.badges)-set(players):
            surface=self.badges.pop(nick)
            surface.close()
            surface.deleteLater()
        return shown

    def hide(self):
        for surface in self.badges.values():
            surface.hide()

    def destroy(self):
        for surface in self.badges.values():
            surface.close()
            surface.deleteLater()
        self.badges.clear()


class QtOverlayPresenter:
    """Created and disposed exclusively on the Qt GUI thread."""
    factories={"maps":MapWindow,"timers":TimerWindow,"streamers":TwitchWindow}
    def __init__(self, portal, parent):
        self.portal=portal
        self.windows={}
        self.timer=QTimer(parent)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.drain)
        self.timer.start()

    def drain(self):
        for name,(epoch,serial,action,args) in self.portal.take().items():
            if not self.portal.current(name,epoch):
                continue
            existing=self.windows.get(name)
            try:
                if existing and existing[0]!=epoch:
                    existing[1].destroy()
                    self.windows.pop(name,None)
                    existing=None
                if action=="show":
                    if not existing:
                        existing=(epoch,self.factories[name](lambda n=name,e=epoch:self.portal.ack(n,e,0,True)))
                        self.windows[name]=existing
                    count=existing[1].show(*args)
                    self.portal.ack(name,epoch,count,getattr(existing[1],"last_error",False) or getattr(getattr(existing[1],"surface",None),"error",False))
                elif existing:
                    if action=="destroy":
                        existing[1].destroy()
                        self.windows.pop(name,None)
                    else:
                        existing[1].hide()
                    self.portal.ack(name,epoch,0,False)
            except Exception:
                self.portal.ack(name,epoch,0,True)
                if existing:
                    try:
                        existing[1].destroy()
                    except Exception:
                        pass
                    self.windows.pop(name,None)

    def close(self):
        self.timer.stop()
        for _,window in self.windows.values():
            window.destroy()
        self.windows.clear()
