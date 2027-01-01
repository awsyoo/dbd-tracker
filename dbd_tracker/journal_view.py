"""Compact diagnostic list with a status glyph and hover details per entry."""
import ctypes
import sys
import tkinter as tk
import webbrowser
from tkinter import ttk
from datetime import datetime
from dbd_tracker import desktop_theme as theme
from dbd_tracker.twitch_api import candidates, LOGIN, unverified_advertisement
from dbd_tracker.overlay_window import native_window, KEY


LIVE_STATES={"live","live_dbd","live_cached","live_dbd_cached"}
LINK_COLOR="#8EAFFF"


def stream_url(state,channel):
    """Only the confirmed login from a live lookup; never an OCR-supplied URL."""
    login=channel.casefold()
    return "https://www.twitch.tv/"+login if state in LIVE_STATES and LOGIN.fullmatch(login) else ""


def tooltip_position(cursor,size,workarea):
    """Keep the entire tooltip in the cursor's monitor, including negative x/y."""
    x,y=cursor;w,h=size;l,t,r,b=workarea
    px=x+14;py=y+20
    if px+w>r-8:px=x-w-14
    if py+h>b-8:py=y-h-12
    return max(l+8,min(px,r-w-8)),max(t+8,min(py,b-h-8))


def cursor_workarea(widget,x,y):
    if sys.platform=="win32":
        from ctypes import wintypes as w
        class MonitorInfo(ctypes.Structure):
            _fields_=[("cbSize",w.DWORD),("rcMonitor",w.RECT),("rcWork",w.RECT),("dwFlags",w.DWORD)]
        u=ctypes.windll.user32
        u.MonitorFromPoint.argtypes=[w.POINT,w.DWORD];u.MonitorFromPoint.restype=w.HMONITOR
        u.GetMonitorInfoW.argtypes=[w.HMONITOR,ctypes.POINTER(MonitorInfo)];u.GetMonitorInfoW.restype=w.BOOL
        handle=u.MonitorFromPoint(w.POINT(x,y),2)
        info=MonitorInfo();info.cbSize=ctypes.sizeof(info)
        if handle and u.GetMonitorInfoW(handle,ctypes.byref(info)):
            q=info.rcWork
            return q.left,q.top,q.right,q.bottom
        # Fall back to the actual monitor bounds, never the primary monitor.
        from dbd_tracker.overlay_window import monitor_rects
        for l,t,r,b in monitor_rects():
            if l<=x<r and t<=y<b:return l,t,r,b
    l=widget.winfo_vrootx();t=widget.winfo_vrooty()
    return l,t,l+widget.winfo_vrootwidth(),t+widget.winfo_vrootheight()


class HoverTip:
    """Delayed tooltip, no focus or input grab; safely cancelled on destruction."""
    def __init__(self,widget):
        self.widget=widget;self.text="";self.timer=None;self.popup=None;self.keyboard=False
        widget.bind("<Enter>",self.enter,add="+")
        widget.bind("<Leave>",self.leave,add="+")
        widget.bind("<FocusIn>",self.enter,add="+")
        widget.bind("<FocusOut>",self.leave,add="+")
        widget.bind("<Destroy>",self.leave,add="+")
    def enter(self,event=None):
        self.leave()
        self.keyboard=event is not None and event.type==tk.EventType.FocusIn
        if self.text:self.timer=self.widget.after(350,self.show)
    def show(self):
        self.timer=None
        if not self.text or not self.widget.winfo_ismapped():return
        top=tk.Toplevel(self.widget);top.withdraw();top.overrideredirect(True)
        self.popup=top
        try:
            top.attributes("-topmost",True)
            if sys.platform=="win32":top.attributes("-transparentcolor",KEY)
            label=tk.Label(top,text=self.text,justify="left",wraplength=300,bg=theme.FIELD,fg=theme.TEXT,padx=10,pady=8,bd=0)
            label.pack()
            top.update_idletasks()
            if self.keyboard:
                x=self.widget.winfo_rootx()+self.widget.winfo_width()//2
                y=self.widget.winfo_rooty()+self.widget.winfo_height()//2
            else:
                x,y=self.widget.winfo_pointerxy()
            w,h=top.winfo_reqwidth(),top.winfo_reqheight()
            px,py=tooltip_position((x,y),(w,h),cursor_workarea(self.widget,x,y))
            if sys.platform=="win32":
                # Tk's negative geometry offsets are relative to the primary
                # display's far edge, not absolute virtual-desktop coordinates.
                top.geometry(f"{w}x{h}");top.update_idletasks()
                u,hwnd=native_window(top)
                u.SetWindowPos(hwnd,None,px,py,w,h,0x0010|0x0004)
                top.deiconify();top.update_idletasks()
                u,hwnd=native_window(top)
                if not u.SetWindowPos(hwnd,ctypes.c_void_p(-1),px,py,w,h,0x0010|0x0040):
                    raise OSError("Could not position tooltip")
            else:
                top.geometry(f"{w}x{h}{px:+d}{py:+d}");top.deiconify()
        except (OSError,tk.TclError):
            self.leave()
    def leave(self,event=None):
        if self.timer is not None:
            try:self.widget.after_cancel(self.timer)
            except tk.TclError:pass
            self.timer=None
        if self.popup:
            try:self.popup.destroy()
            except tk.TclError:pass
            self.popup=None


def moment(value):
    return datetime.fromtimestamp(value).strftime("%H:%M:%S") if value else "—"


class JournalPanel(ttk.Frame):
    def __init__(self,parent,language):
        super().__init__(parent,style="Card.TFrame",padding=(14,12))
        self.tr=lambda ru,en:ru if language=="ru" else en
        tr=self.tr
        header=ttk.Frame(self,style="Surface.TFrame");header.pack(fill="x")
        ttk.Label(header,text=tr("Журнал лобби","Lobby activity"),style="SurfaceHeading.TLabel").pack(side="left")
        self.count=tk.StringVar(master=self,value="0/4")
        ttk.Label(header,textvariable=self.count,style="SurfaceMuted.TLabel").pack(side="right")
        self.info=tk.StringVar(master=self)
        ttk.Label(self,textvariable=self.info,style="SurfaceMuted.TLabel",wraplength=320,justify="left").pack(anchor="w",fill="x",pady=(5,12))
        self.rows=[]
        self.links=[""]*4
        for i in range(4):
            line=ttk.Frame(self,style="Surface.TFrame");line.pack(fill="x",pady=(0,6))
            icon=tk.Label(line,text="·",bg=theme.FIELD,fg=theme.MUTED,width=4,font=("Segoe UI Semibold",10),pady=4,takefocus=1)
            icon.pack(side="right",padx=(8,0))
            tip=HoverTip(icon)
            text=ttk.Frame(line,style="Surface.TFrame");text.pack(side="left",fill="x",expand=True)
            nick=tk.Label(text,text="—",bg=theme.SURFACE,fg=theme.TEXT,anchor="w",font=("Segoe UI Semibold",10))
            nick.pack(fill="x")
            detail=tk.Label(text,text="",bg=theme.SURFACE,fg=theme.MUTED,anchor="w",font=("Segoe UI",9))
            detail.pack(fill="x")
            nick_tip=HoverTip(nick)
            self.rows.append((icon,nick,detail,tip,nick_tip))
            for target in (icon,nick,detail):
                target.bind("<Button-1>",lambda e,index=i:self.open_stream(index),add="+")
                target.bind("<Return>",lambda e,index=i:self.open_stream(index),add="+")
                target.bind("<space>",lambda e,index=i:self.open_stream(index),add="+")
            if i<3:tk.Frame(self,bg=theme.LINE,height=1).pack(fill="x",pady=(0,5))
        self.footer=tk.StringVar(master=self)
        ttk.Label(self,textvariable=self.footer,style="SurfaceMuted.TLabel",wraplength=320,justify="left").pack(anchor="w",fill="x",pady=(8,0))
        self.signature=None

    def open_stream(self,index):
        url=self.links[index]
        if url:
            self.rows[index][3].leave();self.rows[index][4].leave()
            webbrowser.open(url,new=2)
            return "break"
        return None

    def render(self,journal):
        tr=self.tr
        signature=(journal.rows,journal.active,journal.reason,journal.role,journal.captured_at,journal.attempted_at,journal.scan_count,journal.capture_count,journal.processed_count,journal.stale_count,journal.scan_ms,journal.request_count,journal.overlay_error,journal.overlay_count)
        if signature==self.signature:return
        self.signature=signature
        self.count.set(f"{len(journal.rows)}/4")
        from dbd_tracker.streamer_journal import lobby_status_text
        reasons={
            "background_paused":tr("Фоновый захват выключен · вернись в DBD","Background capture off · return to DBD"),
            "background_unavailable":tr("Фоновый захват недоступен · вернись в DBD","Background capture unavailable · return to DBD"),
            "frame_wait":tr("Нет свежего кадра DBD · повторяем захват","No fresh DBD frame · retrying capture"),
            "waiting":tr("Ожидание окна DBD","Waiting for DBD window"),
            "scanning":tr("Игра обнаружена · проверяем лобби","Game detected · scanning lobby"),
            "phase_wait":tr("Вне лобби · проверка приостановлена","Outside lobby · detection paused"),
            "disabled":tr("Выключено","Disabled"),
            "main_menu":tr("Главный экран · ожидание лобби","Main screen · waiting for lobby"),
            "paused":tr("Пауза · последний снимок сохранён","Paused · last snapshot retained"),
            "killer_emblem":tr("Не распознан признак лобби","Lobby marker not recognized"),
            "calibration_required":tr("Настройте зоны лобби в калибровке","Calibrate lobby regions first"),
            "lobby_role":tr("Не подтверждено лобби по никам · проверь прямоугольники","Lobby not confirmed by names · inspect rectangles"),
            "confirming_lobby":tr("Ники прочитаны · подтверждаем лобби следующим кадром","Names read · confirming lobby on another frame"),
            "survivor_identity":tr("Не найден свой ник в лобби выживших","Own name not found in survivor lobby"),
            "lobby_controls":tr("Не распознаны кнопки лобби","Lobby controls not recognized"),
            "lobby":lobby_status_text(journal.role,tr),
            "empty":lobby_status_text(journal.role,tr)+" · "+tr("подписи пока не распознаны","no labels recognized yet"),
            "ocr_error":tr("Ошибка распознавания","OCR error"),
            "stale":tr("Снимок устарел · повторяем распознавание","Capture stale · scanning again"),
        }
        self.info.set(reasons.get(journal.reason,journal.reason)+(tr("\nОшибка вывода индикаторов Windows","\nWindows badge display error") if journal.overlay_error else ""))
        states={
            "unreadable":("◌",theme.MUTED,tr("Ник ещё не прочитан","Nickname not yet read")),
            "recognizing":("◌",theme.MUTED,tr("Подпись распознана · ждём подтверждения","Label found · confirming")),
            "queued":("◌",theme.MUTED,tr("Ник подтверждён · ожидание запроса","Name confirmed · queued")),
            "checking":("◷",theme.UNCERTAIN_TEXT,tr("Выполняется запрос Twitch","Twitch lookup in progress")),
            "offline":("TV",theme.MUTED,tr("Канал найден · не в эфире","Channel found · offline")),
            "live":("TV",theme.MISSING_TEXT,tr("Канал найден · в эфире","Channel found · live")),
            "live_dbd":("TV",theme.MISSING_TEXT,tr("В эфире · Dead by Daylight","Live · Dead by Daylight")),
            "live_cached":("TV~",theme.MISSING_TEXT,tr("Эфир по кэшированным данным DecAPI (до 5 минут)","Cached DecAPI live status (up to 5 minutes)")),
            "live_dbd_cached":("TV~",theme.MISSING_TEXT,tr("Эфир DBD по кэшированным данным DecAPI","Cached DecAPI DBD stream")),
            "no_channel":("×",theme.MUTED,tr("Канал Twitch не найден среди вариантов ника","No Twitch channel among nickname variants")),
            "channel_unknown":("?",theme.UNCERTAIN_TEXT,tr("Канал найден · статус эфира неизвестен","Channel found · stream status unknown")),
            "unknown":("?",theme.UNCERTAIN_TEXT,tr("Не удалось проверить все варианты","Some variants could not be checked")),
            "ambiguous":("?",theme.UNCERTAIN_TEXT,tr("Несколько возможных каналов","Several possible channels")),
            "anonymous":("–",theme.MUTED,tr("Анонимный ник · запрос не отправлен","Anonymous name · no request sent")),
            "self":("–",theme.MUTED,tr("Собственный ник · пропущен","Your name · skipped")),
            "unsupported":("?",theme.MUTED,tr("Ник не соответствует формату Twitch","Unsupported Twitch login")),
            "ambiguous_ocr":("?",theme.UNCERTAIN_TEXT,tr("Неоднозначная подпись · запрос не отправлен","Ambiguous label · no request sent")),
            "error":("!",theme.UNCERTAIN_TEXT,tr("Ошибка запроса или лимит сервиса","Request error or rate limit")),
            "interrupted":("◌",theme.MUTED,tr("Проверка прервана при выходе из лобби или смене окна","Lookup interrupted on lobby exit or focus change")),
        }
        for i,(icon,nick,detail,tip,nick_tip) in enumerate(self.rows):
            if i>=len(journal.rows):
                self.links[i]=""
                icon.configure(text="·",fg=theme.MUTED,bg=theme.FIELD,cursor="")
                nick.configure(text="—",fg=theme.MUTED,cursor="");detail.configure(text="",fg=theme.MUTED,cursor="",font=("Segoe UI",9),takefocus=0)
                tip.text="";nick_tip.text=""
                continue
            item=journal.rows[i]
            glyph,color,meaning=states.get(item.state,states["unknown"])
            if unverified_advertisement(item.nickname,item.state):
                glyph="TV?"
                meaning=tr("В нике указан Twitch · ","Twitch indicated in nickname · ")+meaning
            url=stream_url(item.state,item.channel);self.links[i]=url
            cursor="hand2" if url else ""
            # Keep the prior result visible while a background refresh is running.
            icon.configure(text=glyph,fg=color,bg=theme.MISSING_BG if item.state.startswith("live") else theme.FIELD,cursor=cursor)
            shown=tr("Ник не прочитан","Nickname not read") if item.state=="unreadable" else item.nickname if len(item.nickname)<=24 else item.nickname[:23]+"…"
            nick.configure(text=shown+(f" ({item.meetings})" if item.meetings is not None else ""),fg=theme.TEXT,cursor=cursor)
            detail.configure(text=("@"+item.channel+(" ↗" if url else "")) if item.channel else item.character.title(),
                             fg=LINK_COLOR if url else theme.MUTED,cursor=cursor,takefocus=1 if url else 0,
                             font=("Segoe UI",9,"underline") if url else ("Segoe UI",9))
            parts=[meaning]
            if item.refreshing:parts.append(tr("Обновляется…","Refreshing…"))
            if item.channel:parts.append("@"+item.channel)
            if url:parts.append(tr("Нажми, чтобы открыть трансляцию","Click to open stream"))
            if item.meetings is not None:parts.append(tr("Прошлых матчей: ","Previous matches: ")+str(item.meetings))
            if item.state not in ("anonymous","self","ambiguous_ocr","unreadable"):
                parts.append(tr("Варианты: ","Variants: ")+(", ".join(candidates(item.nickname)) or "—"))
            parts.append(tr("Уверенность OCR: ","OCR confidence: ")+f"{item.confidence:.0%}")
            if item.checked_at:parts.append(tr("Проверено: ","Checked: ")+moment(item.checked_at))
            tip.text="\n".join(parts);nick_tip.text=shown+"\n"+meaning+(("\n"+tr("Открыть трансляцию","Open stream")) if url else "")
        bits=[]
        if journal.attempted_at:bits.append(tr("Кадр ","Frame ")+moment(journal.attempted_at))
        bits.append(tr("захвачено: ","captured: ")+str(journal.capture_count))
        bits.append(tr("обработано: ","processed: ")+str(journal.processed_count))
        bits.append(tr("кадров лобби: ","lobby frames: ")+str(journal.scan_count))
        if journal.scan_ms:bits.append(tr("обработка: ","processing: ")+f"{journal.scan_ms/1000:.1f} s")
        if journal.stale_count:bits.append(tr("устаревших: ","stale: ")+str(journal.stale_count))
        bits.append(tr("запросов Twitch (пакетов): ","Twitch lookup batches: ")+str(journal.request_count))
        if journal.active:bits.append(tr("индикаторов: ","badges: ")+str(journal.overlay_count))
        if journal.captured_at and not journal.active:bits.append(tr("снимок ","snapshot ")+moment(journal.captured_at))
        self.footer.set(" · ".join(bits) if bits else tr("Данных пока нет","No observations yet"))
