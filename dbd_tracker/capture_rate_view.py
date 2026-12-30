"""Two-way linked sliders and numeric fields for capture frequency."""
import tkinter as tk
from tkinter import ttk
from dbd_tracker.capture_rates import RATES,normalize_rates,parse_rate

class CaptureRateView(ttk.Frame):
    def __init__(self,parent,config,language):
        super().__init__(parent,padding=(10,12))
        ru=language=="ru"
        self.ru=ru
        self.fields={};self.sliders={}
        self.columnconfigure(1,weight=1)
        ttk.Label(self,text="Частота анализа, кадров/с" if ru else "Analysis rate, frames/s",style="Section.TLabel").grid(row=0,column=0,columnspan=3,sticky="w")
        ttk.Label(self,text=("Максимальная частота анализа для каждого модуля. Общий источник кадров работает независимо. При ожидании, ошибке или долгой обработке анализ происходит реже. Низкие значения могут пропускать короткие события. F9 не ограничивается." if ru else "Maximum analysis rate per module. The shared capture source runs independently. Idle scans, errors and slow processing may reduce the actual rate. Low rates can miss short events. F9 is not limited."),wraplength=480,justify="left",style="Muted.TLabel").grid(row=1,column=0,columnspan=3,sticky="ew",pady=(5,12))
        values=normalize_rates(config.get("capture_fps"))
        for row,(key,spec) in enumerate(RATES.items(),2):
            ttk.Label(self,text=spec.ru if ru else spec.en).grid(row=row,column=0,sticky="w",pady=7,padx=(0,12))
            var=tk.StringVar(master=self,value=f"{values[key]:g}")
            scale_var=tk.DoubleVar(master=self,value=values[key])
            scale=ttk.Scale(self,from_=spec.minimum,to=spec.maximum,variable=scale_var,length=200,style="Capture.Horizontal.TScale")
            scale.grid(row=row,column=1,sticky="ew",padx=(0,12))
            field=ttk.Entry(self,textvariable=var,width=7)
            field.grid(row=row,column=2,sticky="e")
            # Scale updates string; typing may be temporarily incomplete.
            def moved(v,var=var,scale_var=scale_var,spec=spec):
                value=round(max(spec.minimum,min(spec.maximum,float(v))),1)
                scale_var.set(value);var.set(f"{value:g}")
            scale.configure(command=moved)
            def typed(*_,var=var,scale_var=scale_var,spec=spec):
                try:value=parse_rate(var.get(),spec)
                except (ValueError,TypeError):return
                scale_var.set(value)
            var.trace_add("write",typed)
            self.fields[key]=var;self.sliders[key]=scale_var
        ttk.Button(self,text="Сбросить частоты" if ru else "Reset capture rates",command=self.reset).grid(row=7,column=0,columnspan=3,sticky="w",pady=(12,0))
    def reset(self):
        for key,spec in RATES.items():self.fields[key].set(f"{spec.default:g}")
    def values(self):
        result={}
        for key,spec in RATES.items():
            try:result[key]=parse_rate(self.fields[key].get(),spec)
            except (ValueError,TypeError):
                label=spec.ru if self.ru else spec.en
                raise ValueError(f"{label}: введи число от {spec.minimum:g} до {spec.maximum:g}." if self.ru else f"{label}: enter a number between {spec.minimum:g} and {spec.maximum:g}.") from None
        return result
