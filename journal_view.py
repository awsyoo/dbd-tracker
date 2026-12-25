"""Compact diagnostic list with a status glyph and hover details per entry."""
import tkinter as tk
from tkinter import ttk
from datetime import datetime
import desktop_theme as theme
from twitch_api import candidates


class HoverTip:
    """Delayed tooltip, no focus or input grab; safely cancelled on destruction."""
    def __init__(self,widget):
        self.widget=widget;self.text="";self.timer=None;self.popup=None
        widget.bind("<Enter>",self.enter,add="+")
        widget.bind("<Leave>",self.leave,add="+")
        widget.bind("<FocusIn>",self.enter,add="+")
        widget.bind("<FocusOut>",self.leave,add="+")
        widget.bind("<Destroy>",self.leave,add="+")
    def enter(self,event=None):
        self.leave()
        if self.text:self.timer=self.widget.after(350,self.show)
    def show(self):
        self.timer=None
        if not self.text or not self.widget.winfo_ismapped():return
        top=tk.Toplevel(self.widget);top.withdraw();top.overrideredirect(True)
        top.attributes("-topmost",True)
        label=tk.Label(top,text=self.text,justify="left",wraplength=300,bg=theme.FIELD,fg=theme.TEXT,padx=10,pady=8,bd=0)
        label.pack()
        top.update_idletasks()
        x=self.widget.winfo_rootx()+self.widget.winfo_width()-10
        y=self.widget.winfo_rooty()+self.widget.winfo_height()+4
        x=min(x,self.widget.winfo_screenwidth()-top.winfo_reqwidth()-8)
        y=min(y,self.widget.winfo_screenheight()-top.winfo_reqheight()-8)
        top.geometry(f"+{max(0,x)}+{max(0,y)}");top.deiconify()
        self.popup=top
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
        super().__init__(parent,style="Surface.TFrame",padding=(14,12))
        self.tr=lambda ru,en:ru if language=="ru" else en
        tr=self.tr
        header=ttk.Frame(self,style="Surface.TFrame");header.pack(fill="x")
        ttk.Label(header,text=tr("Журнал лобби","Lobby activity"),style="SurfaceHeading.TLabel").pack(side="left")
        self.count=tk.StringVar(value="0/4")
        ttk.Label(header,textvariable=self.count,style="SurfaceMuted.TLabel").pack(side="right")
        self.info=tk.StringVar()
        ttk.Label(self,textvariable=self.info,style="SurfaceMuted.TLabel",wraplength=320,justify="left").pack(anchor="w",fill="x",pady=(5,12))
        self.rows=[]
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
            if i<3:tk.Frame(self,bg=theme.LINE,height=1).pack(fill="x",pady=(0,5))
        self.footer=tk.StringVar()
        ttk.Label(self,textvariable=self.footer,style="SurfaceMuted.TLabel",wraplength=320,justify="left").pack(anchor="w",fill="x",pady=(8,0))
        self.signature=None

    def render(self,journal):
        tr=self.tr
        signature=(journal.rows,journal.active,journal.reason,journal.captured_at,journal.attempted_at,journal.scan_count,journal.request_count,journal.overlay_error,journal.overlay_count)
        if signature==self.signature:return
        self.signature=signature
        self.count.set(f"{len(journal.rows)}/4")
        reasons={
            "waiting":tr("Ожидание окна игры","Waiting for game window"),
            "main_menu":tr("Главный экран · ожидание лобби","Main screen · waiting for lobby"),
            "paused":tr("Пауза · последний снимок сохранён","Paused · last snapshot retained"),
            "killer_emblem":tr("Не распознан признак лобби убийцы","Killer lobby marker not recognized"),
            "lobby_controls":tr("Не распознаны кнопки лобби","Lobby controls not recognized"),
            "lobby":tr("Лобби обнаружено","Lobby detected"),
            "empty":tr("Лобби есть, подписи пока не распознаны","Lobby found, no labels recognized yet"),
            "ocr_error":tr("Ошибка распознавания","OCR error"),
            "stale":tr("Снимок устарел · проверка приостановлена","Capture stale · detection paused"),
        }
        self.info.set(reasons.get(journal.reason,journal.reason)+(tr("\nОшибка вывода индикаторов Windows","\nWindows badge display error") if journal.overlay_error else ""))
        states={
            "recognizing":("◌",theme.MUTED,tr("Подпись распознана · ждём подтверждения","Label found · confirming")),
            "queued":("◌",theme.MUTED,tr("Ник подтверждён · ожидание запроса","Name confirmed · queued")),
            "checking":("◷",theme.UNCERTAIN_TEXT,tr("Выполняется запрос Twitch","Twitch lookup in progress")),
            "offline":("–",theme.MUTED,tr("Канал найден · не в эфире","Channel found · offline")),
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
                icon.configure(text="·",fg=theme.MUTED,bg=theme.FIELD)
                nick.configure(text="—",fg=theme.MUTED);detail.configure(text="")
                tip.text="";nick_tip.text=""
                continue
            item=journal.rows[i]
            glyph,color,meaning=states.get(item.state,states["unknown"])
            # Keep the prior result visible while a background refresh is running.
            icon.configure(text=glyph,fg=color,bg=theme.MISSING_BG if item.state.startswith("live") else theme.FIELD)
            shown=item.nickname if len(item.nickname)<=24 else item.nickname[:23]+"…"
            nick.configure(text=shown+(f" ({item.meetings})" if item.meetings is not None else ""),fg=theme.TEXT)
            detail.configure(text=("@"+item.channel) if item.channel else item.character.title())
            parts=[meaning]
            if item.refreshing:parts.append(tr("Обновляется…","Refreshing…"))
            if item.channel:parts.append("@"+item.channel)
            if item.meetings is not None:parts.append(tr("Прошлых матчей: ","Previous matches: ")+str(item.meetings))
            if item.state not in ("anonymous","self","ambiguous_ocr"):
                parts.append(tr("Варианты: ","Variants: ")+(", ".join(candidates(item.nickname)) or "—"))
            parts.append(tr("Уверенность OCR: ","OCR confidence: ")+f"{item.confidence:.0%}")
            if item.checked_at:parts.append(tr("Проверено: ","Checked: ")+moment(item.checked_at))
            tip.text="\n".join(parts);nick_tip.text=item.nickname+"\n"+meaning
        bits=[]
        if journal.attempted_at:bits.append(tr("Кадр ","Frame ")+moment(journal.attempted_at))
        if journal.scan_count:bits.append(tr("кадров лобби: ","lobby frames: ")+str(journal.scan_count))
        bits.append(tr("запросов Twitch (пакетов): ","Twitch lookup batches: ")+str(journal.request_count))
        if journal.active:bits.append(tr("индикаторов: ","badges: ")+str(journal.overlay_count))
        if journal.captured_at and not journal.active:bits.append(tr("снимок ","snapshot ")+moment(journal.captured_at))
        self.footer.set(" · ".join(bits) if bits else tr("Данных пока нет","No observations yet"))
