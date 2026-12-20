"""Wallpaper Scout desktop app. Launch with START.bat on Windows."""
from __future__ import annotations
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps
import engine
import usb_scan
from polish_ui import PolishWindow
from discover_ui import DiscoverWindow

BG="#edf1f3"; PANEL="#ffffff"; INK="#182b32"; SUB="#577079"; ACC="#176f65"; BORDER="#d5e0e2"
PAGE_SIZE=12

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Wallpaper Scout 1.4 — Discover potential")
        self.geometry("1160x800"); self.minsize(900,620)
        self.configure(bg=BG)
        self.source=tk.StringVar(); self.dest=tk.StringVar(value=str(Path.home()/"Pictures"/"Wallpaper Scout"))
        self.profile=tk.StringVar(value="Strict"); self.res=tk.StringVar(value="1920 × 1080")
        self.target=tk.StringVar(value="100"); self.duplicate=tk.BooleanVar(value=True)
        self.status=tk.StringVar(value="Choose a folder containing your photos to begin.")
        self.summary=tk.StringVar(value="No photos analysed yet"); self.count=tk.StringVar(value="0 selected")
        self.pages=tk.StringVar(value="Page 0 of 0")
        self.photos=[]; self.candidates=[]; self.chosen=set(); self.page=0; self.stats={}
        self.busy=False; self.q=queue.Queue(); self.stop=threading.Event()
        self.art=[]; self.last_output=None; self.had_scan=False; self.usb_mode=False; self.filter_widgets=[]
        self.configure_styles()
        self.build(); self.after(100,self.poll)
        self.protocol("WM_DELETE_WINDOW",self.close)
    def configure_styles(self):
        s=ttk.Style(self);s.theme_use("clam")
        s.configure(".",font=("Segoe UI",10),background=BG,foreground=INK)
        s.configure("TFrame",background=BG);s.configure("Panel.TFrame",background=PANEL)
        s.configure("TLabel",background=BG,foreground=INK);s.configure("Panel.TLabel",background=PANEL)
        s.configure("Muted.TLabel",foreground=SUB,background=BG)
        s.configure("Title.TLabel",font=("Segoe UI",24,"bold"),background=BG,foreground=INK)
        s.configure("Section.TLabel",font=("Segoe UI",12,"bold"),background=BG)
        s.configure("TButton",padding=(12,8),background=PANEL,bordercolor=BORDER)
        s.map("TButton",background=[("active","#e1ecec"),("disabled","#e8eded")])
        s.configure("Accent.TButton",background=ACC,foreground="white",bordercolor=ACC,font=("Segoe UI",10,"bold"))
        s.map("Accent.TButton",background=[("active","#115c54"),("disabled","#a7b7b8")],foreground=[("disabled","#f3f6f6")])
        s.configure("TCheckbutton",background=BG);s.configure("TCombobox",padding=5)
        s.configure("Horizontal.TProgressbar",background=ACC,troughcolor="#dce6e7",bordercolor=BG)
    def build(self):
        outer=ttk.Frame(self,padding=18);outer.pack(fill="both",expand=True)
        header=ttk.Frame(outer);header.pack(fill="x")
        ttk.Label(header,text="Wallpaper Scout",style="Title.TLabel").pack(side="left")
        self.polish_btn=ttk.Button(header,text="Polish photos…",style="Accent.TButton",command=self.open_polish);self.polish_btn.pack(side="right",pady=4)
        self.discover_btn=ttk.Button(header,text="Discover potential…",style="Accent.TButton",command=self.open_discover);self.discover_btn.pack(side="right",padx=8,pady=4)
        ttk.Label(outer,text="Discover beautiful wallpaper compositions. Legacy landscape scan below; use Discover potential for all subjects.",style="Muted.TLabel").pack(anchor="w",pady=(0,14))
        folder=ttk.Frame(outer);folder.pack(fill="x",pady=(0,8));folder.columnconfigure(1,weight=1)
        ttk.Label(folder,text="Photo library").grid(row=0,column=0,sticky="w",padx=(0,12))
        self.src_entry=ttk.Entry(folder,textvariable=self.source);self.src_entry.grid(row=0,column=1,sticky="ew",ipady=6)
        self.browse_src=ttk.Button(folder,text="Browse…",command=self.pick_source);self.browse_src.grid(row=0,column=2,padx=6)
        self.scan_btn=ttk.Button(folder,text="Scan photos",style="Accent.TButton",command=self.start_scan);self.scan_btn.grid(row=0,column=3)
        self.stop_btn=ttk.Button(folder,text="Stop",command=self.cancel_scan,state="disabled");self.stop_btn.grid(row=0,column=4,padx=(6,0))
        usb=ttk.Frame(outer);usb.pack(fill="x",pady=(0,8))
        ttk.Label(usb,text="iPhone USB").pack(side="left",padx=(0,12))
        self.usb_test=ttk.Button(usb,text="Test first 20",command=lambda:self.start_usb(True));self.usb_test.pack(side="left",padx=(0,6))
        self.usb_btn=ttk.Button(usb,text="Scan / resume iPhone",style="Accent.TButton",command=lambda:self.start_usb(False));self.usb_btn.pack(side="left",padx=(0,6))
        self.usb_review=ttk.Button(usb,text="Review saved USB photos",command=self.review_usb);self.usb_review.pack(side="left",padx=(0,6))
        self.usb_discard=ttk.Button(usb,text="Discard USB session",command=self.discard_usb);self.usb_discard.pack(side="left",padx=(0,6))
        self.batch_btn=ttk.Button(usb,text="Add imported batch",command=lambda:self.start_usb(False,True));self.batch_btn.pack(side="left")
        filters=ttk.Frame(outer);filters.pack(fill="x",pady=(4,8))
        for title,var,vals,w in [("Selection",self.profile,list(engine.PROFILES),12),("Minimum resolution",self.res,["1920 × 1080","1600 × 900","1280 × 720","960 × 540"],15),("Target",self.target,["25","50","100","150"],6)]:
            ttk.Label(filters,text=title).pack(side="left",padx=(0,5))
            cb=ttk.Combobox(filters,textvariable=var,values=vals,width=w,state="readonly");cb.pack(side="left",padx=(0,16))
            cb.bind("<<ComboboxSelected>>",lambda e:self.filter_changed())
            if var is not self.target:self.filter_widgets.append(cb)
            else:self.target_widget=cb
        self.dedup_widget=ttk.Checkbutton(filters,text="Remove similar photos",variable=self.duplicate,command=self.filter_changed);self.dedup_widget.pack(side="left")
        self.progress=ttk.Progressbar(outer,mode="determinate");self.progress.pack(fill="x",pady=(2,4))
        ttk.Label(outer,textvariable=self.status,style="Muted.TLabel",wraplength=1000).pack(anchor="w",pady=(0,8))
        tools=ttk.Frame(outer);tools.pack(fill="x")
        ttk.Label(tools,textvariable=self.summary,style="Section.TLabel").pack(side="left")
        self.select_btn=ttk.Button(tools,text="Select top",command=self.select_top);self.select_btn.pack(side="right")
        self.clear_btn=ttk.Button(tools,text="Clear selection",command=self.clear);self.clear_btn.pack(side="right",padx=6)
        self.gridbox=ttk.Frame(outer);self.gridbox.pack(fill="both",expand=True,pady=(8,0))
        self.canvas=tk.Canvas(self.gridbox,bg=BG,highlightthickness=0)
        scroll=ttk.Scrollbar(self.gridbox,orient="vertical",command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        self.gallery=ttk.Frame(self.canvas);self.win=self.canvas.create_window((0,0),anchor="nw",window=self.gallery)
        self.gallery.bind("<Configure>",lambda e:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(self.win,width=e.width))
        self.canvas.bind_all("<MouseWheel>",self.wheel)
        pagination=ttk.Frame(outer);pagination.pack(fill="x",pady=(8,8))
        self.prev=ttk.Button(pagination,text="‹ Previous",command=lambda:self.change_page(-1));self.prev.pack(side="left")
        ttk.Label(pagination,textvariable=self.pages,style="Muted.TLabel").pack(side="left",padx=12)
        self.next=ttk.Button(pagination,text="Next ›",command=lambda:self.change_page(1));self.next.pack(side="left")
        ttk.Label(pagination,textvariable=self.count,style="Section.TLabel").pack(side="right")
        export=ttk.Frame(outer);export.pack(fill="x");export.columnconfigure(1,weight=1)
        ttk.Label(export,text="Save copies to").grid(row=0,column=0,padx=(0,12))
        ttk.Entry(export,textvariable=self.dest).grid(row=0,column=1,sticky="ew",ipady=6)
        ttk.Button(export,text="Browse…",command=self.pick_dest).grid(row=0,column=2,padx=6)
        self.open_btn=ttk.Button(export,text="Open export",command=self.open_output,state="disabled");self.open_btn.grid(row=0,column=3,padx=(0,6))
        self.export_btn=ttk.Button(export,text="Export selected",style="Accent.TButton",command=self.export);self.export_btn.grid(row=0,column=4)
        self.render()
    def open_discover(self):
        if self.busy:return
        win=DiscoverWindow(self);win.grab_set();return win
    def open_polish(self):
        if self.busy:return
        win=PolishWindow(self,self.last_output)
        win.grab_set()
        return win
    def wheel(self,event):
        if self.canvas.winfo_containing(event.x_root,event.y_root):
            self.canvas.yview_scroll(-int(event.delta/120),"units")
    def pick_source(self):
        p=filedialog.askdirectory(title="Choose your photo collection")
        if p:self.source.set(p)
    def pick_dest(self):
        p=filedialog.askdirectory(title="Choose wallpaper destination")
        if p:self.dest.set(p)
    def start_scan(self):
        if self.busy:return
        p=Path(self.source.get()).expanduser()
        if not self.source.get().strip() or not p.is_dir():
            messagebox.showwarning("Photo library","Choose an existing folder first.");return
        self.usb_mode=False;self.busy=True;self.stop.clear();self.photos=[];self.candidates=[];self.chosen.clear();self.had_scan=False;self.page=0
        self.summary.set("Preparing scan…");self.status.set("Finding image files in the folder and subfolders…")
        self.progress.configure(value=0,maximum=100);self.render();self.set_busy(True,True)
        def worker():
            try:
                result,stats=engine.scan(p,lambda *v:self.q.put(("progress",v)),self.stop.is_set)
                self.q.put(("scan",(result,stats)))
            except Exception as exc:self.q.put(("error",str(exc)))
        threading.Thread(target=worker,daemon=True).start()
    def apply_usb_settings(self,cfg):
        self.profile.set(cfg["profile"]);self.res.set(f"{cfg['width']} × {cfg['height']}")
        self.duplicate.set(cfg["dedup"]);self.target.set("100")
    def start_usb(self,test=False,manual=False):
        if self.busy:return
        if os.name!="nt":
            messagebox.showwarning("iPhone USB","This mode is available on Windows 11.");return
        folder=None
        if manual:
            folder=filedialog.askdirectory(title="Choose one imported iPhone photo folder")
            if not folder:return
            folder=Path(folder).resolve()
            cache=usb_scan.session_path().resolve()
            if folder==cache or cache in folder.parents or folder in cache.parents:
                messagebox.showwarning("Import folder","Choose a photo folder outside the Wallpaper Scout cache.");return
        root=usb_scan.session_path()
        saved=(root/"state.json").is_file()
        if saved:
            if not messagebox.askyesno("Resume saved USB session","Continue the same import mode and photo collection. Previously completed photos will be skipped. Resume using the original scan filters?"):return
        elif not manual:
            if not messagebox.askyesno("iPhone USB","Connect your iPhone with a data cable. Unlock it, tap Trust, and verify it appears in This PC.\n\nThe first step may download the AI model. Only up to 100 chosen photos and one small transfer batch are kept locally. Start?"):return
        try:
            w,h=map(int,self.res.get().split(" × "))
            session=usb_scan.Session(root,self.profile.get(),w,h,self.duplicate.get())
        except Exception as exc:
            messagebox.showerror("USB checkpoint",str(exc));return
        self.apply_usb_settings(session.settings)
        self.usb_mode=True;self.busy=True;self.had_scan=False;self.stop.clear();self.page=0
        self.photos=[];self.candidates=[];self.chosen.clear()
        self.summary.set("Preparing iPhone USB scan…");self.status.set("Opening your trusted iPhone…")
        self.render();self.set_busy(True,True)
        def worker():
            try:
                with (usb_scan.ImportedBatch(folder) if manual else usb_scan.WindowsPhone()) as phone:
                    result=usb_scan.scan(session,phone,lambda *v:self.q.put(("progress",v)),self.stop.is_set,max_new=20 if test else None)
                self.q.put(("scan",result))
            except Exception as exc:
                self.q.put(("scan",session.result(interrupted=str(exc))))
        threading.Thread(target=worker,daemon=True).start()
    def review_usb(self):
        if self.busy:return
        root=usb_scan.session_path()
        if not (root/"state.json").is_file():
            messagebox.showinfo("USB session","No saved iPhone scan yet.");return
        try:
            session=usb_scan.Session(root)
            self.apply_usb_settings(session.settings)
            self.usb_mode=True;self.photos,self.stats=session.result();self.had_scan=True
            self.set_busy(False);self.rebuild()
        except Exception as exc:messagebox.showerror("USB session",str(exc))
    def discard_usb(self):
        if self.busy:return
        if not (usb_scan.session_path()/"state.json").is_file():
            messagebox.showinfo("USB session","Nothing to discard.");return
        if not messagebox.askyesno("Discard temporary copies","Remove the saved USB checkpoint and retained temporary photo copies from this laptop? Already exported wallpapers and iPhone originals will not be touched."):return
        try:
            usb_scan.discard_session(usb_scan.session_path())
            if self.usb_mode:
                self.usb_mode=False;self.photos=[];self.candidates=[];self.chosen.clear();self.had_scan=False;self.page=0;self.summary.set("No photos analysed yet");self.status.set("USB session discarded.");self.render()
            self.set_busy(False)
        except Exception as exc:messagebox.showerror("USB session",str(exc))
    def cancel_scan(self):
        self.stop.set();self.stop_btn.configure(state="disabled");self.status.set("Stopping after the current AI batch…")
    def set_busy(self,busy,scanning=False):
        self.busy=busy
        for w in (self.scan_btn,self.browse_src,self.src_entry,self.usb_test,self.usb_btn,self.usb_review,self.usb_discard,self.batch_btn,self.polish_btn,self.discover_btn):
            w.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy and scanning else "disabled")
        for w in self.filter_widgets:w.configure(state="disabled" if busy or self.usb_mode else "readonly")
        self.dedup_widget.configure(state="disabled" if busy or self.usb_mode else "normal")
        self.target_widget.configure(state="disabled" if busy else "readonly",values=["25","50","100"] if self.usb_mode else ["25","50","100","150"])
        self.update_buttons()
    def poll(self):
        try:
            while True:
                action,v=self.q.get_nowait()
                if action=="progress":
                    msg,n,total=v;self.status.set(msg)
                    if total:
                        self.progress.stop();self.progress.configure(mode="determinate",maximum=max(1,total),value=n)
                    elif str(self.progress.cget("mode"))!="indeterminate":
                        self.progress.configure(mode="indeterminate");self.progress.start(20)
                elif action=="scan":
                    self.progress.stop();self.progress.configure(mode="determinate",maximum=100,value=100);self.photos,self.stats=v;self.had_scan=True;self.set_busy(False)
                    self.rebuild()
                    if self.stats.get("interrupted"):
                        messagebox.showwarning("USB scan paused",self.stats["interrupted"]+"\n\nCompleted candidates are saved. Resume with the same iPhone.")
                        self.status.set("USB scan paused • "+self.status.get())
                    elif self.stats.get("test"):self.status.set(f"USB test finished ({self.stats.get('attempted',0)} new photos attempted). Click Scan / resume iPhone to continue.")
                    elif self.stats["cancelled"]:self.status.set("Scan stopped. Review partial results or resume from the checkpoint.")
                elif action=="export":
                    run,ok,errors=v;self.last_output=run;self.set_busy(False);self.open_btn.configure(state="normal")
                    self.status.set(f"Exported {ok} wallpapers to {run}")
                    detail=f"{ok} full-resolution JPEG copies saved. Your originals were not changed.\n\n{run}"
                    if errors:detail+=f"\n\n{len(errors)} skipped (first error: {errors[0][1]})"
                    messagebox.showinfo("Export complete",detail)
                elif action=="error":
                    self.progress.stop();self.set_busy(False);self.status.set("Operation could not finish. See error; cached results remain available.")
                    messagebox.showerror("Wallpaper Scout",v+"\n\nIf the AI could not load, check internet access on first run and retry. See README for setup help.")
        except queue.Empty:pass
        self.after(100,self.poll)
    def filter_changed(self):
        if not self.busy and self.had_scan:self.rebuild()
    def rebuild(self):
        w,h=map(int,self.res.get().split(" × "))
        if self.usb_mode:
            self.candidates=list(self.photos)
            self.summary.set(f"{len(self.candidates):,} retained USB candidates (max 100)")
            st=self.stats
            self.status.set(f"{st.get('visited',0):,} device photos processed • {st.get('geometry',0):,} small/portrait • {st.get('subject',0):,} rejected subjects • {st.get('errors',0):,} read errors • checkpoint saved")
            self.page=0;self.select_top();return
        self.candidates,rejected=engine.shortlist(self.photos,self.profile.get(),w,h,dedup=self.duplicate.get())
        self.summary.set(f"{len(self.candidates):,} wallpaper candidates")
        st=self.stats
        self.status.set(f"{st.get('total',0):,} files found • {st.get('cached',0):,} cached • {st.get('geometry',0)+rejected['resolution']:,} small/portrait • {rejected['subject']:,} irrelevant/low aesthetic • {rejected['duplicates']:,} near-duplicates • {st.get('errors',0):,} unreadable")
        self.page=0;self.select_top()
    def select_top(self):
        if self.busy:return
        self.chosen={x.path for x in self.candidates[:int(self.target.get())]}
        self.render()
    def clear(self):
        if self.busy:return
        self.chosen.clear();self.render()
    def toggle(self,p,var):
        if self.busy:var.set(p.path in self.chosen);return
        if var.get():self.chosen.add(p.path)
        else:self.chosen.discard(p.path)
        self.update_buttons()
    def update_buttons(self):
        self.count.set(f"{len(self.chosen)} selected")
        self.export_btn.configure(state="normal" if self.chosen and not self.busy else "disabled")
        for widget in (self.select_btn,self.clear_btn):
            widget.configure(state="normal" if self.candidates and not self.busy else "disabled")
    def render(self):
        for child in self.gallery.winfo_children():child.destroy()
        self.art=[]
        if not self.candidates:
            text="No matches with these filters. Try Balanced or a lower resolution." if self.had_scan else "Your ranked photographs will appear here after scanning."
            ttk.Label(self.gallery,text=text,style="Muted.TLabel",padding=24).grid(sticky="w")
        for col in range(3):self.gallery.grid_columnconfigure(col,weight=1,uniform="card")
        start=self.page*PAGE_SIZE
        for j,p in enumerate(self.candidates[start:start+PAGE_SIZE]):
            tile=tk.Frame(self.gallery,bg=PANEL,highlightbackground=BORDER,highlightthickness=1,padx=7,pady=7)
            tile.grid(row=j//3,column=j%3,sticky="nsew",padx=4,pady=4)
            try:
                im=engine.open_photo(p.path)
                im.thumbnail((244,136),Image.Resampling.LANCZOS)
                canvas=Image.new("RGB",(244,136),(29,47,52))
                canvas.paste(im,((244-im.width)//2,(136-im.height)//2))
                art=ImageTk.PhotoImage(canvas);self.art.append(art)
                label=tk.Label(tile,image=art,bg=PANEL,cursor="hand2")
                label.pack(fill="x");label.bind("<Button-1>",lambda e,photo=p:self.preview(photo))
            except Exception:tk.Label(tile,text="Preview unavailable",bg=PANEL,height=7).pack(fill="x")
            v=tk.BooleanVar(value=p.path in self.chosen)
            ck=tk.Checkbutton(tile,text=f"{start+j+1:02d}  •  Score {p.score:.0f}/100",variable=v,command=lambda x=p,y=v:self.toggle(x,y),bg=PANEL,fg=INK,activebackground=PANEL,anchor="w",font=("Segoe UI",10,"bold"))
            ck.pack(fill="x")
            tk.Label(tile,text=f"{p.label}  ·  {p.width}×{p.height}",bg=PANEL,fg=SUB,font=("Segoe UI",9),anchor="w").pack(fill="x")
        count=(len(self.candidates)+PAGE_SIZE-1)//PAGE_SIZE
        self.pages.set(f"Page {self.page+1 if count else 0} of {count}")
        self.prev.configure(state="normal" if self.page>0 else "disabled")
        self.next.configure(state="normal" if self.page+1<count else "disabled")
        self.canvas.yview_moveto(0);self.update_buttons()
    def change_page(self,delta):
        self.page+=delta;self.render()
    def preview(self,p):
        win=tk.Toplevel(self);win.title(Path(p.path).name);win.configure(bg="#182b32");win.geometry("900x620")
        try:
            im=engine.open_photo(p.path);im.thumbnail((860,500),Image.Resampling.LANCZOS)
            image=ImageTk.PhotoImage(im)
            label=tk.Label(win,image=image,bg="#182b32");label.image=image;label.pack(pady=10,expand=True)
        except Exception:tk.Label(win,text="Image unavailable").pack()
        tk.Label(win,text=f"{p.label}   |   {p.width} × {p.height}   |   Rank score {p.score:.1f}/100\nScenic match {p.scene:.0%} • Aesthetic estimate {p.aesthetic:.0%} • Technical quality {p.technical:.0%}",bg="#182b32",fg="white",font=("Segoe UI",11)).pack(pady=6)
        tk.Label(win,text=p.original_path or p.path,bg="#182b32",fg="#b8c9cd",wraplength=850).pack(pady=8)
    def export(self):
        if self.busy:return
        chosen=[p for p in self.candidates if p.path in self.chosen]
        if not chosen:return
        if not self.dest.get().strip():
            messagebox.showwarning("Destination","Choose your wallpaper output folder.");return
        dest=Path(self.dest.get()).expanduser()
        if not messagebox.askyesno("Export wallpaper copies",f"Save {len(chosen)} full-resolution JPEG copies in a NEW subfolder of:\n{dest}\n\nOriginal photographs are not modified."):return
        self.set_busy(True);self.status.set("Creating wallpaper copies…")
        def worker():
            try:self.q.put(("export",engine.export_photos(chosen,dest,lambda *v:self.q.put(("progress",v)))))
            except Exception as exc:self.q.put(("error",str(exc)))
        threading.Thread(target=worker,daemon=True).start()
    def open_output(self):
        if self.last_output:
            if os.name=="nt":os.startfile(str(self.last_output))
            elif sys.platform=="darwin":subprocess.Popen(["open",str(self.last_output)])
            else:subprocess.Popen(["xdg-open",str(self.last_output)])
    def close(self):
        if self.busy:
            messagebox.showinfo("Operation running","Stop the scan or wait for the export to complete before closing.");return
        self.destroy()

if __name__=="__main__":
    App().mainloop()
