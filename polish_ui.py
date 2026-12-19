"""Photo polish mode: local preview, per-photo overrides and batch export."""
from __future__ import annotations
import os, queue, subprocess, sys, threading
from dataclasses import replace
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import ImageTk
import engine
import polish

class PolishWindow(tk.Toplevel):
    def __init__(self,parent,initial=None):
        super().__init__(parent)
        self.title("Wallpaper Scout — Photo polish")
        self.geometry("1120x760");self.minsize(920,660)
        self.transient(parent);self.protocol("WM_DELETE_WINDOW",self.close)
        self.source=tk.StringVar(value=str(initial or ""));self.dest=tk.StringVar(value=str(Path.home()/"Pictures"/"Wallpaper Scout"))
        self.style=tk.StringVar(value="Natural");self.aspect=tk.StringVar(value="16:9")
        self.level=tk.BooleanVar(value=False);self.noise=tk.BooleanVar(value=True)
        self.auto=tk.BooleanVar(value=True);self.tilt=tk.DoubleVar(value=0);self.zoom=tk.DoubleVar(value=1)
        self.fx=tk.DoubleVar(value=.5);self.fy=tk.DoubleVar(value=.5);self.exp=tk.DoubleVar(value=0)
        self.bypass=tk.BooleanVar(value=False)
        self.status=tk.StringVar(value="Choose the folder containing your approved photos.")
        self.caption=tk.StringVar(value="No photograph selected")
        self.paths=[];self.index=0;self.overrides={};self.default=polish.Settings()
        self.q=queue.Queue();self.stop=threading.Event();self.busy=False;self.art=[];self.pending=None
        self.last=None;self.base_img=None;self.controls=[]
        self.build()
        self.after(100,self.poll)
        if initial and Path(initial).is_dir():self.load_folder()
    def build(self):
        root=ttk.Frame(self,padding=16);root.pack(fill="both",expand=True)
        ttk.Label(root,text="Photo polish",style="Title.TLabel").pack(anchor="w")
        ttk.Label(root,text="Fine-tune your favourite photos. Original files stay untouched.",style="Muted.TLabel").pack(anchor="w",pady=(0,12))
        for title,var,cmd in [("Photo folder",self.source,self.choose_source),("Save copies to",self.dest,self.choose_dest)]:
            row=ttk.Frame(root);row.pack(fill="x",pady=3)
            ttk.Label(row,text=title,width=14).pack(side="left")
            e=ttk.Entry(row,textvariable=var);e.pack(side="left",fill="x",expand=True,ipady=4);self.controls.append(e)
            b=ttk.Button(row,text="Browse…",command=cmd);b.pack(side="left",padx=(6,0));self.controls.append(b)
            if var is self.source:
                b=ttk.Button(row,text="Load folder",command=self.load_folder);b.pack(side="left",padx=(6,0));self.controls.append(b)
        settings=ttk.Frame(root);settings.pack(fill="x",pady=8)
        for name,var,vals,width in [("Look",self.style,list(polish.STYLES),13),("Screen",self.aspect,list(polish.ASPECTS),10)]:
            ttk.Label(settings,text=name).pack(side="left",padx=(0,5))
            c=ttk.Combobox(settings,textvariable=var,values=vals,width=width,state="readonly");c.pack(side="left",padx=(0,12));c.bind("<<ComboboxSelected>>",self.schedule);self.controls.append(c)
        for label,var in [("Auto straighten",self.level),("Noise reduction",self.noise),("Auto crop position",self.auto)]:
            c=ttk.Checkbutton(settings,text=label,variable=var,command=self.schedule);c.pack(side="left",padx=6);self.controls.append(c)
        gallery=ttk.Frame(root);gallery.pack(fill="both",expand=True)
        gallery.columnconfigure(0,weight=1,uniform="pre");gallery.columnconfigure(1,weight=1,uniform="pre");gallery.rowconfigure(1,weight=1)
        for i,title in enumerate(("Original","Enhanced preview")):
            ttk.Label(gallery,text=title,style="Section.TLabel").grid(row=0,column=i,sticky="w",padx=4)
        self.before=tk.Label(gallery,bg="#182b32",fg="white",text="Choose a folder")
        self.after_img=tk.Label(gallery,bg="#182b32",fg="white",text="Preview")
        self.before.grid(row=1,column=0,sticky="nsew",padx=4,pady=4);self.after_img.grid(row=1,column=1,sticky="nsew",padx=4,pady=4)
        nav=ttk.Frame(root);nav.pack(fill="x",pady=4)
        for label,fn in [("‹ Previous",lambda:self.move(-1)),("Next ›",lambda:self.move(1)),("Reset this photo",self.reset)]:
            b=ttk.Button(nav,text=label,command=fn);b.pack(side="left",padx=(0,6));self.controls.append(b)
        ttk.Label(nav,textvariable=self.caption,style="Muted.TLabel").pack(side="left",padx=6)
        c=ttk.Checkbutton(nav,text="Keep this photo unedited",variable=self.bypass,command=self.schedule);c.pack(side="right");self.controls.append(c)
        sliders=ttk.Frame(root);sliders.pack(fill="x")
        for k,(title,var,lo,hi) in enumerate([("Tilt °",self.tilt,-8,8),("Zoom",self.zoom,1,1.5),("Exposure",self.exp,-.5,.5),("Crop X",self.fx,0,1),("Crop Y",self.fy,0,1)]):
            cell=ttk.Frame(sliders);cell.pack(side="left",fill="x",expand=True,padx=5)
            label=ttk.Label(cell,text=title);label.pack(anchor="w")
            def update(*_,l=label,t=title,v=var):
                l.configure(text=f"{t}: {v.get():.2f}")
            var.trace_add("write",update);update()
            sc=ttk.Scale(cell,variable=var,from_=lo,to=hi,command=self.schedule);sc.pack(fill="x");self.controls.append(sc)
        ttk.Label(root,text="Crop X/Y apply when Auto crop position is off. Auto straighten is optional; inspect tilted edges.",style="Muted.TLabel").pack(anchor="w",pady=4)
        actions=ttk.Frame(root);actions.pack(fill="x",pady=(4,6))
        for label,fn,style in [("Use current settings for all",self.apply_all,"TButton"),("Export polished photos",self.export,"Accent.TButton")]:
            b=ttk.Button(actions,text=label,command=fn,style=style);b.pack(side="left",padx=(0,6));self.controls.append(b)
        self.stop_btn=ttk.Button(actions,text="Stop export",command=self.stop.set,state="disabled");self.stop_btn.pack(side="left")
        self.open_btn=ttk.Button(actions,text="Open polished folder",command=self.open_folder,state="disabled");self.open_btn.pack(side="right")
        self.progress=ttk.Progressbar(root);self.progress.pack(fill="x",pady=3)
        ttk.Label(root,textvariable=self.status,style="Muted.TLabel",wraplength=1000).pack(anchor="w")
    def choose_source(self):
        start=Path.home()/"Pictures"/"Wallpaper Scout"
        p=filedialog.askdirectory(parent=self,title="Choose your approved wallpapers",initialdir=self.source.get() or str(start if start.is_dir() else Path.home()/"Pictures"))
        if p:self.source.set(p);self.load_folder()
    def choose_dest(self):
        p=filedialog.askdirectory(parent=self,title="Choose destination",initialdir=self.dest.get())
        if p:self.dest.set(p)
    def load_folder(self):
        if self.busy:return
        p=Path(self.source.get())
        if not self.source.get().strip() or not p.is_dir():
            messagebox.showwarning("Photo folder","Choose an existing photo folder.",parent=self);return
        self.paths=polish.photos_in(p);self.index=0;self.overrides={};self.base_img=None
        self.status.set(f"{len(self.paths)} photos. No AI download or USB scan required.")
        self.show_current()
    def settings(self):
        return polish.Settings(self.style.get(),self.aspect.get(),self.level.get(),self.noise.get(),
            self.tilt.get(),self.zoom.get(),self.fx.get(),self.fy.get(),self.auto.get(),self.exp.get(),self.bypass.get())
    def set_settings(self,s):
        for var,val in [(self.style,s.style),(self.aspect,s.aspect),(self.level,s.auto_level),(self.noise,s.denoise),
            (self.tilt,s.tilt),(self.zoom,s.zoom),(self.fx,s.focus_x),(self.fy,s.focus_y),(self.auto,s.automatic_crop),(self.exp,s.exposure),(self.bypass,s.bypass)]:
            var.set(val)
    def remember(self):
        if self.paths:self.overrides[str(self.paths[self.index])]=self.settings()
    def reset(self):
        if self.paths:self.overrides.pop(str(self.paths[self.index]),None);self.set_settings(self.default);self.schedule()
    def apply_all(self):
        if not self.paths:return
        if messagebox.askyesno("Batch defaults","Apply current settings to all photos, replacing individual adjustments?",parent=self):
            self.default=replace(self.settings(),bypass=False);self.overrides.clear();self.set_settings(self.default)
            self.schedule();self.status.set("Batch defaults applied; each photo is still analysed individually.")
    def move(self,d):
        if not self.paths or self.busy:return
        self.remember();self.index=(self.index+d)%len(self.paths);self.show_current()
    def show_current(self):
        if not self.paths:
            self.caption.set("No photographs found");self.before.configure(image="",text="Choose a folder");self.after_img.configure(image="",text="Preview");return
        path=self.paths[self.index]
        self.set_settings(self.overrides.get(str(path),self.default))
        self.caption.set(f"{self.index+1}/{len(self.paths)} · {path.name}")
        try:self.base_img=polish.sample(engine.open_photo(path),960);self.preview()
        except Exception as e:
            self.base_img=None;self.before.configure(image="",text="Cannot read photo");self.after_img.configure(image="",text=str(e))
    def schedule(self,*_):
        if self.pending:self.after_cancel(self.pending)
        self.pending=self.after(180,self.preview)
    def preview(self):
        self.pending=None
        if self.base_img is None or self.busy:return
        try:
            before=self.base_img.copy();after,angle=polish.enhance(self.base_img,self.settings())
            # Fit both without stretching; show approximate screen crop.
            for im in (before,after):im.thumbnail((460,300))
            self.art=[ImageTk.PhotoImage(before),ImageTk.PhotoImage(after)]
            self.before.configure(image=self.art[0],text="")
            self.after_img.configure(image=self.art[1],text="")
            self.status.set(f"Preview · correction {angle:+.1f}° · full-size output on export")
        except Exception as e:self.status.set(f"Preview failed: {e}")
    def export(self):
        if self.busy or not self.paths:return
        if not self.dest.get().strip():
            messagebox.showwarning("Destination","Choose an output folder.",parent=self);return
        self.remember()
        if not messagebox.askyesno("Export copies",f"Create a new folder with {len(self.paths)} JPEG copies? Original photos will not change.",parent=self):return
        self.busy=True;self.stop.clear()
        for c in self.controls:c.configure(state="disabled")
        self.stop_btn.configure(state="normal");self.progress.configure(maximum=len(self.paths),value=0)
        paths=list(self.paths);dest=self.dest.get();default=self.default;overrides=dict(self.overrides)
        def worker():
            try:
                r=polish.export_batch(paths,dest,default,overrides,lambda *v:self.q.put(("progress",v)),self.stop.is_set)
                self.q.put(("done",r))
            except Exception as e:self.q.put(("error",str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                action,v=self.q.get_nowait()
                if action=="progress":
                    i,n,name=v;self.progress.configure(value=i);self.status.set(f"Polishing {i}/{n} · {name}")
                else:
                    self.busy=False;self.stop_btn.configure(state="disabled")
                    for c in self.controls:c.configure(state="readonly" if isinstance(c,ttk.Combobox) else "normal")
                    if action=="done":
                        self.last,ok,errors=v;self.open_btn.configure(state="normal")
                        self.status.set(f"{ok} copies saved · {len(errors)} failed" + (" · stopped" if self.stop.is_set() else ""))
                        messagebox.showinfo("Polished copies",f"{ok} JPEG copies saved in:\n{self.last}\n\n{len(errors)} failed. Originals unchanged."+ (f"\nFirst error: {errors[0][1]}" if errors else ""),parent=self)
                    else:messagebox.showerror("Export error",v,parent=self)
        except queue.Empty:pass
        self.after(100,self.poll)
    def open_folder(self):
        if self.last:
            if os.name=="nt":os.startfile(str(self.last))
            else:subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(self.last)])
    def close(self):
        if self.busy:
            messagebox.showinfo("Export running","Stop export or wait until it finishes.",parent=self);return
        self.destroy()
