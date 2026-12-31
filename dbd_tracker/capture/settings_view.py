"""Capture settings page; diagnostics read only the supervisor snapshot."""
import math
import tkinter as tk
from tkinter import ttk

from dbd_tracker.capture.config import normalize_capture

LABELS = {"wgc": "Windows Graphics Capture", "gdi": "GDI / PrintWindow"}
STATES = {
    "stopped": ("Остановлен", "Stopped"),
    "waiting_window": ("Ожидание игрового окна", "Waiting for game window"),
    "minimized": ("Игра свёрнута", "Game minimized"),
    "background": ("Фоновый захват выключен", "Background capture disabled"),
    "unverified": ("Игровое окно не подтверждено", "Game window not verified"),
    "connecting": ("Подключение", "Connecting"),
    "running": ("Подключено", "Connected"),
    "waiting_frame": ("Ожидание свежего кадра", "Waiting for a fresh frame"),
    "recovering": ("Восстановление", "Recovering"),
    "stopping": ("Остановка", "Stopping"),
    "failed": ("Ошибка захвата", "Capture failed"),
}


class CaptureSettingsView(ttk.Frame):
    def __init__(self, parent, cfg, language, snapshot=None):
        super().__init__(parent, padding=(14,12))
        self.ru = language == "ru"
        self.snapshot = snapshot
        self.timer = None
        self.active = True
        tr = self.tr
        settings = normalize_capture(cfg.get("capture"))
        self.engine = tk.StringVar(master=self, value=LABELS[settings["backend"]])
        self.fps = tk.StringVar(master=self, value=f'{settings["fps"]:g}')
        self.background = tk.BooleanVar(master=self, value=settings["background"])
        self.readout = tk.StringVar(master=self, value=tr("Захват не запущен", "Capture not running"))
        self.columnconfigure(1,weight=1)
        ttk.Label(self,text=tr("Захват игры","Game capture"),style="Heading.TLabel").grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,8))
        ttk.Label(self,textvariable=self.readout,justify="left",wraplength=460).grid(row=1,column=0,columnspan=2,sticky="ew",pady=(0,12))
        ttk.Separator(self).grid(row=2,column=0,columnspan=2,sticky="ew",pady=(0,12))
        ttk.Label(self,text=tr("Выбор окна","Window selection")).grid(row=3,column=0,sticky="w",pady=6)
        ttk.Label(self,text=tr("Автоматический","Automatic")).grid(row=3,column=1,sticky="e")
        ttk.Label(self,text=tr("Способ захвата","Capture backend")).grid(row=4,column=0,sticky="w",pady=6)
        ttk.Combobox(self,textvariable=self.engine,values=tuple(LABELS.values()),state="readonly",width=25).grid(row=4,column=1,sticky="e")
        ttk.Label(self,text=tr("Частота захвата (FPS)","Capture frequency (FPS)")).grid(row=5,column=0,sticky="w",pady=6)
        ttk.Entry(self,textvariable=self.fps,width=8).grid(row=5,column=1,sticky="e")
        self.background_check=ttk.Checkbutton(self,text=tr("Фоновый захват проверенного окна","Capture verified window in background"),variable=self.background)
        self.background_check.grid(row=6,column=0,columnspan=2,sticky="w",pady=6)
        ttk.Label(self,text=tr("Автоматическое восстановление включено","Automatic recovery enabled")).grid(row=7,column=0,columnspan=2,sticky="w",pady=6)
        ttk.Label(self,text=tr("Способ и FPS применяются после перезапуска. GDI доступен только на переднем плане. Оверлеи отображаются только над активной игрой.",
                              "Backend and FPS take effect after restarting. GDI is foreground-only. Overlays appear only over the active game."),
                  wraplength=460,style="Muted.TLabel",justify="left").grid(row=8,column=0,columnspan=2,sticky="ew",pady=(10,0))
        self.engine.trace_add("write",self._update_backend)
        self._update_backend()
        self.bind("<Destroy>",self._destroy,add="+")
        if self.snapshot is not None:
            self._refresh()

    def tr(self,ru,en):
        return ru if self.ru else en

    def _update_backend(self,*_):
        self.background_check.configure(state="disabled" if self.engine.get()==LABELS["gdi"] else "normal")

    def values(self):
        raw=self.fps.get().strip().replace(",",".")
        try:
            fps=float(raw)
            if not math.isfinite(fps) or not 5 <= fps <= 30:
                raise ValueError
        except ValueError:
            raise ValueError(self.tr("Частота захвата должна быть от 5 до 30 FPS.","Capture frequency must be 5 to 30 FPS.")) from None
        return normalize_capture({"backend":next(k for k,v in LABELS.items() if v==self.engine.get()),"fps":fps,"background":self.background.get()})

    def _refresh(self):
        self.timer=None
        if not self.active:
            return
        try:
            s=self.snapshot()
            state=STATES.get(s.get("status"),STATES["stopped"])[0 if self.ru else 1]
            target=s.get("target")
            lines=[state+" · "+LABELS.get(s.get("backend"),"—")]
            if target:
                lines.append(f"{target.width} × {target.height}  ·  X {target.bbox[0]}, Y {target.bbox[1]}")
            def val(key, suffix=""):
                result=s.get(key)
                return f"{result:.1f}{suffix}" if result is not None else "—"
            lines.append(f"FPS: {val('recent_fps')}  ·  P95: {val('delivery_p95_ms',' ms')}")
            lines.append(self.tr("Отброшено","Rejected")+f": {s.get('discarded_frames',0)}  ·  "+self.tr("Восстановлений","Recovery attempts")+f": {s.get('recoveries',0)}")
            lines.append(self.tr("Буфер","Buffer")+f": {s.get('buffer_bytes',0)/1048576:.1f} MiB")
            lines.append(self.tr("Пропущено получателями","Skipped by consumers")+f": {s.get('consumer_skipped_total',0)}")
            lines.append(self.tr("Очередь F9 / авто","F9 / auto queue")+f": {s.get('pending_manual',0)} / {s.get('pending_automatic',0)}")
            lines.append(self.tr("Не принято F9 / авто","Refused F9 / auto")+f": {s.get('rejected_manual',0)} / {s.get('rejected_automatic',0)}")
            recognition=s.get("recognition",{})
            if recognition:
                live=recognition.get("live_ocr",{})
                frames=recognition.get("frames",{})
                lines.append(self.tr("Очередь OCR / отменено","OCR queue / cancelled")+
                             f": {live.get('pending',0)} / {live.get('cancelled',0)}")
                lines.append(self.tr("Повторно использованные области","Reused regions")+
                             f": {frames.get('region_hits',0)}")
            self.readout.set("\n".join(lines))
        except (RuntimeError,tk.TclError):
            pass
        if self.active:
            self.timer=self.after(500,self._refresh)

    def _destroy(self,event):
        if event.widget is not self:
            return
        self.active=False
        if self.timer is not None:
            try:self.after_cancel(self.timer)
            except tk.TclError:pass
            self.timer=None
