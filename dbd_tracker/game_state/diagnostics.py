"""Read-only game state diagnostics, bounded history with original frame IDs."""
import tkinter as tk
from tkinter import ttk

def add_panel(parent,engine,language="ru"):
    ru=language=="ru"
    card=ttk.LabelFrame(parent,text="Состояние игры" if ru else "Game state",padding=10)
    card.pack(fill="x",padx=12,pady=8)
    status=ttk.Label(card,justify="left",wraplength=850)
    status.pack(fill="x")
    history=tk.Text(card,height=7,wrap="word",state="disabled")
    history.pack(fill="x",pady=(6,0))
    def refresh():
        if not card.winfo_exists():return
        snap=engine.snapshot();s=snap.session
        values=(("Этап" if ru else "Phase",snap.phase.value),
                ("Захват" if ru else "Capture",snap.capture.value),
                ("Поколение окна" if ru else "Window epoch",snap.window_epoch),
                ("Матч" if ru else "Match",snap.match_id or "…"),
                ("Карта" if ru else "Map",s.map_id if s else "…"),
                ("Роль" if ru else "Role",s.role.value if s else "…"),
                ("Распознавание" if ru else "Recognition",s.recognition.value if s else "…"),
                ("Сохранение" if ru else "Storage",s.save.value if s else "…"))
        portrait=engine.portrait_stats()
        status.configure(text="   ".join(f"{k}: {v}" for k,v in values)+"\n"+snap.reason+" | "+snap.pending.value+"\nHUD: "+str(portrait))
        history.configure(state="normal");history.delete("1.0","end")
        history.insert("end","\n".join(f"{at:.2f}  {reason}  {source}  {frame}  {mid or ''}" for at,reason,source,frame,mid in engine.journal()[-12:]))
        history.configure(state="disabled")
    timer=[None]
    def tick():
        if card.winfo_viewable():refresh()
        timer[0]=card.after(1000,tick)
    def close(event):
        if event.widget is card and timer[0] is not None:
            card.after_cancel(timer[0]);timer[0]=None
    card.bind("<Destroy>",close,add="+")
    tick()
    return card
