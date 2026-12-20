"""Discovery library UI with a durable index, feedback, and screen preview."""
from __future__ import annotations
import os, queue, threading, subprocess, sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from PIL import ImageTk
import discover as d
import polish, usb_scan

class DiscoverWindow(tk.Toplevel):
    def __init__(self,parent,dbpath=None):
        super().__init__(parent);self.title("Wallpaper Scout — Discover potential")
        self.geometry("1240x790");self.minsize(950,620);self.transient(parent)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.dbpath=dbpath or d.index_path();self.q=queue.Queue();self.stop=threading.Event();self.busy=False
        self.records=[];self.ranked=[];self.selected=set();self.active=None;self.art=[];self.last=None
        self.screen=tk.StringVar(value="Laptop 16:9");self.category=tk.StringVar(value="All")
        self.style=tk.StringVar(value="Natural");self.dedup=tk.BooleanVar(value=True);self.personal=tk.BooleanVar(value=True)
        self.nonphoto=tk.BooleanVar(value=False);self.minres=tk.BooleanVar(value=False);self.clock=tk.BooleanVar(value=True)
        self.dest=tk.StringVar(value=str(Path.home()/"Pictures"/"Wallpaper Scout"));self.status=tk.StringVar(value="Index all accessible images once; re-rank later without a full scan.")
        self.summary=tk.StringVar();self.details=tk.StringVar(value="Select a photograph to preview.")
        self.controls=[];self.build();self.reload();self.after(100,self.poll)
    def button(self,frame,text,cmd,accent=False):
        b=ttk.Button(frame,text=text,command=cmd,style="Accent.TButton" if accent else "TButton")
        b.pack(side="left",padx=(0,6));self.controls.append(b);return b
    def build(self):
        root=ttk.Frame(self,padding=14);root.pack(fill="both",expand=True)
        ttk.Label(root,text="Discover potential",style="Title.TLabel").pack(anchor="w")
        ttk.Label(root,text="Find beauty in any subject • local photo index • phone and laptop framing",style="Muted.TLabel").pack(anchor="w",pady=(0,8))
        row=ttk.Frame(root);row.pack(fill="x",pady=3)
        self.button(row,"Scan / resume iPhone",lambda:self.scan("usb"),True)
        self.button(row,"Test 20",lambda:self.scan("usb",True))
        self.button(row,"Add photo folder",lambda:self.scan("folder"))
        self.button(row,"Learn from favourites",lambda:self.scan("reference"))
        self.stop_btn=ttk.Button(row,text="Stop",command=self.stop.set,state="disabled");self.stop_btn.pack(side="left")
        row=ttk.Frame(root);row.pack(fill="x",pady=4)
        for title,var,vals,width,cmd in [("Screen",self.screen,list(d.SCREENS),16,self.rerank),("Subject",self.category,["All"]+d.LABELS,20,self.rerank),("Finish",self.style,list(polish.STYLES),12,self.preview)]:
            ttk.Label(row,text=title).pack(side="left",padx=(0,4))
            c=ttk.Combobox(row,textvariable=var,values=vals,width=width,state="readonly");c.pack(side="left",padx=(0,10));c.bind("<<ComboboxSelected>>",cmd);self.controls.append(c)
        for name,var,cmd in [("Group similar",self.dedup,self.rerank),("Use my taste",self.personal,self.rerank),("Clock preview",self.clock,self.preview)]:
            cb=ttk.Checkbutton(row,text=name,variable=var,command=cmd);cb.pack(side="left",padx=5);self.controls.append(cb)
        filterrow=ttk.Frame(root);filterrow.pack(fill="x")
        for name,var in [("Include possible screenshots / documents",self.nonphoto),("Require crop short edge ≥ 1080 px",self.minres)]:
            cb=ttk.Checkbutton(filterrow,text=name,variable=var,command=self.rerank);cb.pack(side="left",padx=(0,12));self.controls.append(cb)
        ttk.Label(root,textvariable=self.summary,style="Section.TLabel").pack(anchor="w",pady=5)
        body=ttk.Frame(root);body.pack(fill="both",expand=True)
        left=ttk.Frame(body);left.pack(side="left",fill="both",expand=True)
        self.tree=ttk.Treeview(left,columns=("rank","name","category","pick"),show="headings",selectmode="browse",height=12)
        for col,label,w in [("rank","Score",58),("name","Photograph",190),("category","Subject",135),("pick","Export",60)]:
            self.tree.heading(col,text=label);self.tree.column(col,width=w,minwidth=45,stretch=col=="name")
        scroll=ttk.Scrollbar(left,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",self.choose);self.tree.bind("<Double-1>",lambda _:self.toggle())
        right=ttk.Frame(body,padding=(10,0));right.pack(side="right",fill="both",expand=True)
        ttk.Label(right,text="Original                              Wallpaper preview",style="Section.TLabel").pack(anchor="w")
        frame=ttk.Frame(right);frame.pack(fill="both",expand=True)
        self.before=tk.Label(frame,bg="#182b32",fg="white",text="Original",width=20)
        self.after_img=tk.Label(frame,bg="#182b32",fg="white",text="Preview",width=20)
        self.before.pack(side="left",fill="both",expand=True,padx=(0,3));self.after_img.pack(side="left",fill="both",expand=True,padx=(3,0))
        ttk.Label(right,textvariable=self.details,style="Muted.TLabel",wraplength=470).pack(anchor="w",pady=6)
        row=ttk.Frame(right);row.pack(fill="x")
        self.button(row,"Like",lambda:self.rate(1));self.button(row,"Dislike",lambda:self.rate(-1));self.button(row,"Toggle export",self.toggle)
        row=ttk.Frame(root);row.pack(fill="x",pady=5)
        self.button(row,"Select best 100",self.top);self.button(row,"Clear selection",self.clear);self.button(row,"Reset feedback",self.reset_feedback)
        self.button(row,"Show all ranked",lambda:self.rerank(all_rows=True))
        self.count=ttk.Label(row,text="0 selected",style="Section.TLabel");self.count.pack(side="right")
        row=ttk.Frame(root);row.pack(fill="x",pady=3)
        ttk.Label(row,text="Save to").pack(side="left",padx=(0,6));e=ttk.Entry(row,textvariable=self.dest);e.pack(side="left",fill="x",expand=True,padx=(0,6));self.controls.append(e)
        self.button(row,"Browse…",self.pick_dest);self.button(row,"Export selected",self.export,True)
        self.open_btn=ttk.Button(row,text="Open export",state="disabled",command=self.open_output);self.open_btn.pack(side="right")
        self.progress=ttk.Progressbar(root,mode="indeterminate");self.progress.pack(fill="x",pady=3)
        ttk.Label(root,textvariable=self.status,style="Muted.TLabel",wraplength=1050).pack(anchor="w")
    def reload(self):
        with d.Index(self.dbpath) as idx:self.records=idx.records()
        self.rerank()
    def rerank(self,*_,all_rows=False):
        if self.busy:return
        self.ranked=d.rank(self.records,self.screen.get(),self.category.get(),self.nonphoto.get(),self.dedup.get(),self.personal.get(),1080 if self.minres.get() else 0, None if all_rows else 300)
        self.selected={r["id"] for _,r in self.ranked[:100]};self.active=None
        self.tree.delete(*self.tree.get_children())
        self.byid={r["id"]:r for _,r in self.ranked}
        for score,r in self.ranked:
            self.tree.insert("", "end",iid=r["id"],values=(f"{score:.0f}",r["label"].replace("\\","/").rsplit("/",1)[-1],r["category"],"Yes" if r["id"] in self.selected else ""))
        lib=sum(r["kind"]!="reference" for r in self.records);refs=sum(r["kind"]=="reference" for r in self.records)
        self.summary.set(f"{lib:,} indexed photos · {refs:,} reference photos · {len(self.ranked):,} shown")
        if self.ranked:
            id=self.ranked[0][1]["id"];self.tree.selection_set(id);self.tree.focus(id);self.active=id;self.preview()
        else:
            self.before.configure(image="",text="Original");self.after_img.configure(image="",text="Preview");self.details.set("No matches. Try another subject or include possible screenshots.")
        self.update_count()
    def choose(self,*_):
        sel=self.tree.selection()
        if sel:self.active=sel[0];self.preview()
    def preview(self,*_):
        if not self.active or self.active not in self.byid:return
        r=self.byid[self.active];screen=self.screen.get();v=r["variants"][screen]
        try:
            with d.Index(self.dbpath) as idx:im=idx.thumb(r["id"])
            if im is None:return
            out=d.preview_variant(im,v["box"],self.style.get())
            if self.clock.get():out=d.mock_clock(out,screen)
            im.thumbnail((225,315));out.thumbnail((225,315))
            self.art=[ImageTk.PhotoImage(im),ImageTk.PhotoImage(out)]
            self.before.configure(image=self.art[0],text="",width=0);self.after_img.configure(image=self.art[1],text="",width=0)
            self.details.set(f'{r["category"]} • {r["width"]}×{r["height"]} original → {v["width"]}×{v["height"]} crop\nApproximate clock placement; exported image has no clock. Rating: {r["rating"]:+d}')
        except Exception as e:self.details.set(f"Preview unavailable: {e}")
    def update_count(self):self.count.configure(text=f"{len(self.selected)} selected")
    def toggle(self):
        if self.busy or not self.active:return
        if self.active in self.selected:self.selected.remove(self.active)
        else:self.selected.add(self.active)
        self.tree.set(self.active,"pick","Yes" if self.active in self.selected else "");self.update_count()
    def top(self):
        self.selected={r["id"] for _,r in self.ranked[:100]}
        for id in self.tree.get_children():self.tree.set(id,"pick","Yes" if id in self.selected else "")
        self.update_count()
    def clear(self):
        self.selected.clear()
        for id in self.tree.get_children():self.tree.set(id,"pick","")
        self.update_count()
    def rate(self,value):
        if self.busy or not self.active:return
        with d.Index(self.dbpath) as idx:idx.rate(self.active,value)
        self.reload();self.status.set("Preference saved locally; ranking updated and top 100 reselected.")
    def reset_feedback(self):
        if self.busy:return
        if messagebox.askyesno("Reset feedback","Clear all likes and dislikes? Imported favourite examples remain.",parent=self):
            with d.Index(self.dbpath) as idx:idx.db.execute("UPDATE indexed SET rating=0");idx.commit()
            self.reload()
    def pick_dest(self):
        p=filedialog.askdirectory(parent=self,title="Choose wallpaper export folder")
        if p:self.dest.set(p)
    def working(self,on):
        self.busy=on
        for c in self.controls:c.configure(state="disabled" if on else "readonly" if isinstance(c,ttk.Combobox) else "normal")
        self.stop_btn.configure(state="normal" if on else "disabled")
        if on:self.stop.clear();self.progress.start(15)
        else:self.progress.stop()
    def scan(self,kind,test=False):
        if self.busy:return
        folder=None
        if kind=="usb":
            if os.name!="nt":messagebox.showwarning("iPhone","USB access is Windows-only.",parent=self);return
            if not messagebox.askyesno("Index accessible iPhone photos","Connect and unlock the same iPhone. This new index needs one initial scan, including photos rejected by the old version. Changes to ranking later use the index. Start?",parent=self):return
        else:
            folder=filedialog.askdirectory(parent=self,title="Pick the 66 approved images" if kind=="reference" else "Choose photo library")
            if not folder:return
            if Path(folder).resolve()==d.index_path().parent.resolve() or d.index_path().parent.resolve() in Path(folder).resolve().parents:
                messagebox.showwarning("Folder","Choose photos outside the application cache.",parent=self);return
        self.working(True);self.status.set("Opening source…")
        def worker():
            try:
                with (usb_scan.WindowsPhone() if kind=="usb" else d.LocalSource(folder)) as source:
                    result=d.scan(self.dbpath,source,kind,lambda *v:self.q.put(("status",v[0])),self.stop.is_set,max_new=20 if test else None)
                self.q.put(("scan",result))
            except Exception as e:self.q.put(("error",str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def export(self):
        if self.busy or not self.selected:return
        records=[r for _,r in self.ranked if r["id"] in self.selected]
        if not self.dest.get().strip():messagebox.showwarning("Destination","Select an export folder.",parent=self);return
        usb=any(r["kind"]=="usb" for r in records)
        if not messagebox.askyesno("Export copies",f"Export {len(records)} polished, screen-cropped copies into a new folder?"+("\nConnect and unlock the iPhone for USB originals." if usb else "")+"\nYour original files are unchanged.",parent=self):return
        dest=self.dest.get();screen=self.screen.get();style=self.style.get();self.working(True)
        def worker():
            try:self.q.put(("export",d.export(records,screen,dest,lambda msg:self.q.put(("status",msg)),self.stop.is_set,style=style)))
            except Exception as e:self.q.put(("error",str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def open_output(self):
        if self.last:
            if os.name=="nt":os.startfile(str(self.last))
            else:subprocess.Popen(["open" if sys.platform=="darwin" else "xdg-open",str(self.last)])
    def poll(self):
        try:
            while True:
                event,value=self.q.get_nowait()
                if event=="status":self.status.set(value);continue
                self.working(False)
                if event=="scan":
                    self.reload();msg=f'{value["added"]:,} new indexed · {value["known"]:,} previously indexed for source · {value["seen"]:,} entries visited · {value["errors"]} read errors'
                    if value.get("inventory"):
                        inv=value["inventory"];msg+=f' · USB exposed {inv["photos"]} photos, {inv["videos"]} videos, {inv["other"]} other files'
                    if value["stopped"] or value["test"]:msg+=" · partial scan"
                    if value["interrupted"]:msg+=" · paused";messagebox.showwarning("Scan paused",value["interrupted"]+"\nSaved index can be resumed.",parent=self)
                    self.status.set(msg)
                elif event=="export":
                    self.last,ok,errors=value;self.open_btn.configure(state="normal")
                    self.status.set(f"{ok} copies saved · {len(errors)} errors"+(" · stopped" if self.stop.is_set() else ""))
                    messagebox.showinfo("Export results",f"{ok} copies saved to:\n{self.last}\n{len(errors)} errors"+(f"\nFirst: {errors[0][1]}" if errors else ""),parent=self)
                else:self.status.set("Operation interrupted; saved index retained.");messagebox.showerror("Discover potential",value,parent=self)
        except queue.Empty:pass
        self.after(100,self.poll)
    def close(self):
        if self.busy:messagebox.showinfo("Operation running","Stop and wait for the operation to finish.",parent=self);return
        self.destroy()
