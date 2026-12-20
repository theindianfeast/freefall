"""Read-only Windows portable-device bridge, bounded streaming selection and resume."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

import engine

SESSION_VERSION = 1
CAPACITY = 100
BATCH_SIZE = 8

@dataclass
class Entry:
    key: str
    label: str
    item: object = None
    size: int | None = None

class TransferError(RuntimeError):
    pass

def session_path():
    return Path(os.environ.get("LOCALAPPDATA", Path.home()/".cache"))/"WallpaperScout"/"usb-session"

class Session:
    """Owns only a dedicated app folder; never deletes anything on the device."""
    def __init__(self, root, profile="Strict", width=1920, height=1080, dedup=True):
        self.root=Path(root).resolve()
        self.files=self.root/"candidates"
        self.incoming=self.root/"incoming"
        self.state=self.root/"state.json"
        self.settings={"profile":profile,"width":width,"height":height,"dedup":dedup}
        self.processed=set()
        self.photos=[]
        self.stats={"geometry":0,"errors":0,"subject":0,"duplicates":0,"beyond_limit":0}
        self.device=None
        if self.state.exists():
            data=json.loads(self.state.read_text(encoding="utf-8"))
            if data.get("version")!=SESSION_VERSION:raise ValueError("Incompatible USB checkpoint.")
            self.settings=data["settings"]
            self.processed=set(data["processed"])
            self.photos=[engine.Photo(**p) for p in data["photos"]]
            self.stats.update(data["stats"])
            self.device=data.get("device")
            for p in self.photos:
                if not self.owns(p.path):
                    raise ValueError("Unexpected retained photo path; original files not touched.")
            self.photos=[p for p in self.photos if Path(p.path).is_file()]
        self.files.mkdir(parents=True,exist_ok=True)
        self.incoming.mkdir(parents=True,exist_ok=True)
        self.save()
        self.prune()
        # Previous interrupted batches may leave a temporary transfer; each run uses unique paths.
        for d in self.incoming.iterdir():
            if d.is_dir() and not d.is_symlink():
                with contextlib.suppress(OSError):shutil.rmtree(d)
    def owns(self,p):
        p=Path(p)
        return p.parent.resolve()==self.files.resolve() and not p.is_symlink()
    def save(self):
        data={"version":SESSION_VERSION,"settings":self.settings,"processed":sorted(self.processed),
              "photos":[asdict(p) for p in self.photos],"stats":self.stats,"device":self.device}
        tmp=self.root/"state.tmp"
        tmp.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
        os.replace(tmp,self.state)
    def prune(self):
        keep={Path(p.path).name for p in self.photos}
        for p in self.files.iterdir():
            if p.is_file() and not p.is_symlink() and p.name not in keep:
                p.unlink()
    def accept(self,photos,processed,geometry,errors):
        cfg=self.settings
        selected,rejected=engine.shortlist(self.photos+photos, cfg["profile"],cfg["width"],cfg["height"],limit=CAPACITY,dedup=cfg["dedup"])
        self.photos=selected
        self.processed.update(processed)
        self.stats["geometry"]+=geometry
        self.stats["errors"]+=errors
        for name in ("subject","duplicates","beyond_limit"):self.stats[name]+=rejected[name]
        # Persist before purging losers; after a crash, checkpoint is still coherent.
        self.save()
        self.prune()
    def result(self,cancelled=False,interrupted=None,found=None):
        return self.photos,{**self.stats,"total":found if found is not None else len(self.processed),
            "visited":len(self.processed),"cached":0,"cancelled":cancelled,"interrupted":interrupted,"usb":True}

def discard_session(root):
    """Remove only a known, app-owned state directory, never user-selected paths."""
    root=Path(root)
    if not root.exists():return
    if root.is_symlink() or not (root/"state.json").is_file():
        raise ValueError("Not a recognized USB session; no files deleted.")
    shutil.rmtree(root)

def value(item,name,default=None):
    try:
        x=getattr(item,name)
        return x if x is not None else default
    except Exception:return default

def extension_name(item):
    name=str(value(item,"Name",""))
    try:
        actual=item.ExtendedProperty("System.FileName")
        if actual and Path(str(actual)).suffix:return str(actual)
        ext=item.ExtendedProperty("System.FileExtension")
        if ext and not Path(name).suffix: name+=str(ext)
    except Exception:pass
    if not Path(name).suffix:
        path=str(value(item,"Path",""))
        tail=path.replace("\\","/").rsplit("/",1)[-1]
        if Path(tail).suffix.lower() in engine.EXTENSIONS:name=tail
    return name

class WindowsPhone:
    """Uses Explorer's Shell namespace. COM objects live only in the worker STA."""
    def __enter__(self):
        if os.name!="nt":raise RuntimeError("iPhone USB mode requires Windows 11.")
        import pythoncom
        import win32com.client
        self.com=pythoncom
        self.com.CoInitialize()
        try:
            self.shell=win32com.client.Dispatch("Shell.Application")
            pc=self.shell.NameSpace(17) # This PC
            if pc is None:raise TransferError("Cannot open This PC.")
            devices=[i for i in pc.Items() if "iphone" in str(value(i,"Name","")).casefold()]
            if len(devices)!=1:raise TransferError("Connect exactly one iPhone. Unlock it, tap Trust, then check it is visible in File Explorer > This PC.")
            self.device=devices[0]
            self.name=str(self.device.Name)
            self.identity=self.name
            self.root=self.device.GetFolder
            if self.root is None:raise TransferError("iPhone storage cannot be opened; unlock and trust the PC.")
            return self
        except Exception:
            self.close();raise
    def close(self):
        self.root=None;self.device=None;self.shell=None
        self.com.CoUninitialize()
    def __exit__(self,*args):self.close()
    def entries(self,stopped):
        self.inventory={"photos":0,"videos":0,"other":0,"folders":0}
        def walk(folder,prefix,depth=0):
            if depth>16:raise TransferError("Unexpected portable-device folder nesting.")
            for item in folder.Items():
                if stopped():return
                name=str(value(item,"Name",""))
                if value(item,"IsFolder",False):
                    self.inventory["folders"]+=1
                    child=item.GetFolder
                    if child is not None:yield from walk(child,prefix+"/"+name,depth+1)
                    continue
                name=extension_name(item)
                ext=Path(name).suffix.lower()
                if ext not in engine.EXTENSIONS:
                    self.inventory["videos" if ext in {".mov",".mp4",".m4v",".avi",".hevc"} else "other"]+=1
                    continue
                self.inventory["photos"]+=1
                label=prefix+"/"+name
                try:
                    size=int(item.ExtendedProperty("System.Size") or 0) or None
                except Exception:size=None
                modified=str(value(item,"ModifyDate",""))
                key=json.dumps([label,size,modified],ensure_ascii=False)
                yield Entry(key,label,item,size)
        yield from walk(self.root,self.name)
    def copy(self,entry,directory,stopped):
        """Copy one virtual item and wait for a stable, readable, closed file."""
        import win32file
        import win32con
        target=self.shell.NameSpace(str(directory))
        if target is None:raise TransferError("Cannot open temporary local folder.")
        # Copy only. Some shell providers ignore UI-suppression flags.
        target.CopyHere(entry.item,4|512|1024|8192)
        start=time.monotonic(); stable=None; last=None
        while time.monotonic()-start<90:
            self.com.PumpWaitingMessages()
            files=[p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in engine.EXTENSIONS]
            if len(files)==1:
                p=files[0]
                try:
                    st=p.stat();sig=(st.st_size,st.st_mtime_ns)
                    if sig!=last:stable=time.monotonic();last=sig
                    size_ok=st.st_size>0 and (entry.size is None or st.st_size==entry.size)
                    # If size is unavailable, wait a little longer for settling.
                    wait=.25 if entry.size else 1.25
                    if size_ok and stable is not None and time.monotonic()-stable>=wait:
                        handle=win32file.CreateFile(str(p),win32con.GENERIC_READ,0,None,win32con.OPEN_EXISTING,win32con.FILE_ATTRIBUTE_NORMAL,None)
                        handle.Close()
                        return p
                except Exception:pass
            # Do not start a new transfer after stop. Wait for the outstanding copy to settle.
            if stopped() and time.monotonic()-start>12:
                raise TransferError("Stopped while a Windows copy was outstanding; reconnect before resuming.")
            time.sleep(.12)
        raise TransferError("USB copy timed out or file size changed. Check the phone is unlocked, the cable is connected, and Photos transfer is set to Keep Originals if available.")

class ImportedBatch:
    """Fallback: scan a locally imported DCIM folder, retaining cumulative top 100.
    Copies from local source; never deletes the user's imported folder.
    """
    identity="Manual iPhone imports"
    def __init__(self,root):self.root=Path(root).resolve()
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def entries(self,stopped):
        for folder,dirs,files in os.walk(self.root,followlinks=False):
            dirs[:]=[d for d in dirs if not Path(folder,d).is_symlink()]
            for f in files:
                if stopped():return
                p=Path(folder,f)
                if p.is_symlink() or p.suffix.lower() not in engine.EXTENSIONS:continue
                stat=p.stat();key=json.dumps([str(p),stat.st_size,stat.st_mtime_ns])
                yield Entry(key,str(p),p,stat.st_size)
    def copy(self,entry,directory,stopped):
        p=directory/Path(entry.item).name
        shutil.copy2(entry.item,p)
        return p

def scan(session,source,progress,stopped,scorer_factory=engine.ClipScorer,batch_size=BATCH_SIZE,max_new=None):
    """Streaming top-100; only eight new files plus retained candidates occupy disk.
    Entries that fail to transfer are retried on the next scan. A checkpoint is
    committed after each scored batch. Does not store device image data elsewhere.
    """
    if session.device is not None and session.device!=source.identity:
        raise TransferError("This session belongs to another source. Discard it to scan a different iPhone or switch import mode.")
    session.device=source.identity;session.save()
    cfg=session.settings;batch=[];done=[];geometry=errors=0;seen=0;attempted=0
    scorer=None;interrupted=None;flush_failed=False
    def flush():
        nonlocal batch,done,geometry,errors,scorer
        photos=[]
        if batch:
            if scorer is None:scorer=scorer_factory(lambda m:progress(m,len(session.processed),0))
            estimates=scorer.score([b[1] for b in batch])
            if len(estimates)!=len(batch):raise RuntimeError("AI returned an incomplete batch.")
            for (entry,im,p,w,h,tech,dh,ch),(scene,aes,label) in zip(batch,estimates):
                photos.append(engine.Photo(str(p),w,h,scene,aes,tech,engine.rank_score(w,h,scene,aes,tech),label,dh,ch,entry.label))
        if done or errors:
            session.accept(photos,done,geometry,errors)
        batch=[];done=[];geometry=errors=0
    try:
        for entry in source.entries(stopped):
            if stopped():break
            seen+=1
            if entry.key in session.processed:continue
            if max_new is not None and attempted>=max_new:break
            attempted+=1
            progress(f"iPhone USB • {len(session.processed)+len(done):,} processed • {len(session.photos)} retained • copying {entry.label.rsplit('/',1)[-1]}",len(session.processed)+len(done),0)
            directory=session.incoming/uuid.uuid4().hex
            directory.mkdir()
            try:
                try: local=source.copy(entry,directory,stopped)
                except Exception as exc:raise TransferError(str(exc)) from exc
                # Never process or move anything outside our staging area.
                local=Path(local)
                if local.parent.resolve()!=directory.resolve() or local.is_symlink():raise TransferError("Unexpected temporary transfer location.")
                dest=session.files/(uuid.uuid4().hex+local.suffix.lower())
                local.replace(dest)
                try:
                    im=engine.open_photo(dest);w,h=im.size
                    if w/h<1.18 or w<cfg["width"] or h<cfg["height"]:
                        geometry+=1;dest.unlink()
                    else:
                        tech,dh,ch=engine.inspect_image(im)
                        im.thumbnail((512,512))
                        batch.append((entry,im,dest,w,h,tech,dh,ch))
                    done.append(entry.key)
                except (OSError,ValueError,OverflowError,SyntaxError,engine.Image.DecompressionBombError):
                    errors+=1;dest.unlink(missing_ok=True)
                    # Read errors can be incomplete transfers; retry on later scan.
            finally:
                with contextlib.suppress(OSError):shutil.rmtree(directory)
            if len(done)+errors>=batch_size:
                try:flush()
                except Exception:
                    flush_failed=True
                    raise
    except TransferError as exc:interrupted=str(exc)
    except Exception as exc:
        interrupted=f"USB access or analysis interrupted: {exc}"
    if not seen and not stopped() and not interrupted:
        interrupted="No accessible photos were found. Unlock the phone and verify Internal Storage is visible in File Explorer, or select an imported photo folder."
    try:
        if flush_failed:
            session=Session(session.root)
        else:flush()
    except Exception as exc:
        interrupted=f"AI or checkpoint error: {exc}"
        # No committed candidate is discarded.
        session=Session(session.root)
    photos,stats=session.result(stopped(),interrupted,seen if not interrupted and not stopped() and max_new is None else None)
    stats["test"]=max_new is not None
    stats["attempted"]=attempted
    return photos,stats
