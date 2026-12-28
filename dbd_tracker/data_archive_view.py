"""Native bilingual transfer dialogs."""
from datetime import datetime
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import zipfile

from dbd_tracker import desktop_theme as theme
from dbd_tracker import data_archive as archive


def open_transfer(parent, store, cfg, config_path, data_dir, language, notify=lambda *_args, **_kwargs:None):
    tr=lambda ru,en:ru if language=="ru" else en
    names={
        "history": (tr("История матчей","Match history"),tr("Участники, результаты, карты, перки и билды","Participants, results, maps, perks and builds")),
        "timeline": (tr("Хронология матчей","Match timelines"),tr("События и замечания к записанным матчам","Events and feedback for saved matches")),
        "players": (tr("Дополнительные данные игроков","Player metadata"),tr("Метки личности и найденные Twitch-каналы","Identity labels and Twitch channel candidates")),
        "settings": (tr("Настройки приложения","App settings"),tr("Ник, язык, производительность и локальные параметры","Nickname, language, performance and local preferences")),
        "layout": (tr("Расположение оверлеев","Overlay layout"),tr("Позиции, размеры и калибровка HUD","Positions, sizes and HUD calibration")),
    }
    window=tk.Toplevel(parent)
    window.title(tr("Перенос данных","Data transfer"))
    window.configure(bg=theme.BG);window.transient(parent);window.resizable(False,False)
    body=ttk.Frame(window,padding=20);body.pack(fill="both",expand=True)
    ttk.Label(body,text=tr("Перенос данных","Data transfer"),style="Heading.TLabel").pack(anchor="w")
    ttk.Label(body,text=tr("Один ZIP-архив для экспорта и импорта.","One ZIP archive for export and import."),style="Muted.TLabel").pack(anchor="w",pady=(4,13))
    tabs=ttk.Notebook(body,style="Settings.TNotebook");tabs.pack(fill="both",expand=True)
    export=ttk.Frame(tabs,padding=12);import_tab=ttk.Frame(tabs,padding=12)
    tabs.add(export,text=tr("Экспорт","Export"));tabs.add(import_tab,text=tr("Импорт","Import"))
    variables={key:tk.BooleanVar(master=window,value=key in ("history","timeline","players")) for key in names}
    controls={}
    result=[]
    folder=Path(data_dir)/"overlays"
    def error(exc):
        messagebox.showerror("DBD Tracker",tr("Операция не выполнена. Проверь архив и доступ к файлам.","Operation failed. Check the archive and file access.")+"\n"+str(exc)[:250],parent=window)
    def refresh():
        enabled=variables["history"].get()
        for key in ("timeline","players"):
            if not enabled:variables[key].set(False)
            controls[key].configure(state="normal" if enabled else "disabled")
        export_button.configure(state="normal" if any(v.get() for v in variables.values()) else "disabled")
    for key,(title,detail) in names.items():
        controls[key]=ttk.Checkbutton(export,text=title,variable=variables[key],command=refresh)
        controls[key].pack(anchor="w",pady=(7,0))
        ttk.Label(export,text=detail,style="Muted.TLabel",wraplength=430).pack(anchor="w",padx=24,pady=(0,4))
    ttk.Separator(export).pack(fill="x",pady=10)
    ttk.Label(export,text=tr("Архив может содержать ники. Ключи, токены, снимки и изображения карт не включаются.",
                             "The archive may contain nicknames. Keys, tokens, screenshots and map images are excluded."),
              style="Muted.TLabel",wraplength=430,justify="left").pack(anchor="w")
    def export_file():
        path=filedialog.asksaveasfilename(parent=window,defaultextension=".zip",filetypes=[("DBD Tracker ZIP","*.zip")],
                   initialfile="DBD-Tracker-"+datetime.now().strftime("%Y-%m-%d_%H%M")+".zip")
        if not path:return
        try:
            if Path(path).resolve() in {Path(store.path).resolve(),Path(config_path).resolve()}:raise ValueError("Choose a separate archive file")
            selected=[k for k,v in variables.items() if v.get()]
            window.configure(cursor="watch");window.update_idletasks()
            archive.write_archive(path,archive.snapshot(store.path,selected,cfg,folder))
            notify("export_success")
            messagebox.showinfo("DBD Tracker",tr("Архив сохранён.","Archive saved."),parent=window)
        except (OSError,ValueError,sqlite3.Error,zipfile.BadZipFile,RuntimeError,OverflowError) as exc:notify("export_error");error(exc)
        finally:window.configure(cursor="")
    export_button=ttk.Button(export,text=tr("Экспортировать ZIP","Export ZIP"),style="Accent.TButton",command=export_file)
    export_button.pack(anchor="e",pady=(12,0))
    ttk.Label(import_tab,text=tr("Выбери файл, созданный DBD Tracker.","Choose a file exported by DBD Tracker."),style="Section.TLabel").pack(anchor="w")
    chosen=tk.StringVar(master=window,value=tr("Файл не выбран","No archive selected"))
    ttk.Label(import_tab,textvariable=chosen,style="Muted.TLabel",wraplength=430).pack(anchor="w",pady=(8,6))
    summary=tk.StringVar(master=window)
    ttk.Label(import_tab,textvariable=summary,justify="left",wraplength=430).pack(anchor="w",pady=10)
    ttk.Label(import_tab,text=tr("Матчи объединяются без перезаписи существующих. Настройки и расположение из архива заменяют соответствующие локальные параметры. Перед импортом создаётся резервная копия.",
                                 "Matches merge without overwriting existing records. Included preferences and layout replace the corresponding local values. A backup is created before import."),
              style="Muted.TLabel",wraplength=430,justify="left").pack(anchor="w",pady=10)
    state={}
    def choose():
        path=filedialog.askopenfilename(parent=window,filetypes=[("DBD Tracker ZIP","*.zip")])
        if not path:return
        state.clear();apply.configure(state="disabled");summary.set("");chosen.set(Path(path).name)
        try:
            window.configure(cursor="watch");window.update_idletasks()
            data=archive.read_archive(path)
            tables=data["tables"]
            details=[f"{names[k][0]}"+(f": {len(tables['matches'])}" if k=="history" else f": {len(tables['timeline_sessions'])}" if k=="timeline" else "") for k in names if k in data["groups"]]
            summary.set("\n".join(details));state["data"]=data;apply.configure(state="normal")
        except (OSError,ValueError,sqlite3.Error,zipfile.BadZipFile,RuntimeError,OverflowError) as exc:notify("import_error");error(exc)
        finally:window.configure(cursor="")
    ttk.Button(import_tab,text=tr("Выбрать ZIP","Choose ZIP"),command=choose).pack(anchor="w",pady=(0,12))
    def do_import():
        data=state.get("data")
        if data is None:return
        if not messagebox.askyesno("DBD Tracker",tr("Импортировать выбранный архив? Несохранённые изменения в окне настроек будут отменены.",
                                                    "Import this archive? Unsaved changes in the settings window will be discarded."),parent=window):return
        try:
            window.configure(cursor="watch");window.update_idletasks()
            backup=Path(data_dir)/"backups";backup.mkdir(parents=True,exist_ok=True)
            name=backup/("before-import-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".zip")
            archive.write_archive(name,archive.snapshot(store.path,(*archive.GROUPS,"settings","layout"),cfg,folder))
            counts,updated=archive.apply_archive(store.path,data,cfg,config_path,folder)
            notify("import_success",**counts)
            messagebox.showinfo("DBD Tracker",tr("Импорт завершён.\nДобавлено матчей: {added}\nУже существовали: {duplicates}\nДобавлено хронологий: {timelines}",
                                                 "Import complete.\nMatches added: {added}\nAlready present: {duplicates}\nTimelines added: {timelines}").format(**counts),parent=window)
            result.append((updated,data["groups"]));window.destroy()
        except (OSError,ValueError,sqlite3.Error,zipfile.BadZipFile,RuntimeError,OverflowError) as exc:notify("import_error");error(exc)
        finally:
            if window.winfo_exists():window.configure(cursor="")
    apply=ttk.Button(import_tab,text=tr("Импортировать","Import"),style="Accent.TButton",command=do_import,state="disabled")
    apply.pack(anchor="e",pady=8)
    ttk.Button(body,text=tr("Закрыть","Close"),command=window.destroy).pack(anchor="e",pady=(12,0))
    window.bind("<Escape>",lambda _:window.destroy())
    window.update_idletasks();theme.dark_titlebar(window)
    previous=parent.grab_current()
    window.grab_set();window.focus_set()
    parent.wait_window(window)
    if previous is not None and previous.winfo_exists():previous.grab_set()
    return result[0] if result else None
