"""Persistent, private, screen-aware photo discovery. No device writes."""
from __future__ import annotations
import base64, contextlib, csv, hashlib, io, json, math, os, sqlite3, tempfile
from pathlib import Path
from datetime import datetime
import numpy as np
from PIL import Image, ImageOps, ImageFilter, ImageDraw, ImageFont
import engine, polish, usb_scan

SCREENS={"Laptop 16:9":16/9,"Phone 9:19.5":9/19.5}
LABELS=["Nature","City & architecture","Street & travel","Food & drink","People & moments","Astronomy","Animals & details","Other photography"]
SUBJECTS=["a photograph of natural scenery, trees, mountains, water, countryside, parks or beaches",
"a photograph of buildings, architecture, skyline, historic monuments or interiors",
"a street photography or travel photograph, urban life, road, bridge or public space",
"a photograph of a beautifully presented meal, food or drink","a portrait or candid photograph of people, a person or a group",
"a photograph of the moon, night sky, stars or galaxies","a photograph of an animal, flower, object or close up detail","a photograph of a scene"]
NONPHOTO=["a screenshot of a phone, computer or app interface with text and buttons","a scan of a document, receipt, menu, timetable or printed page","a digital meme, text graphic, advertisement or QR code"]
GOOD=["beautiful fine art photography with compelling composition, interesting subject, visual depth and intentional framing",
"a striking photograph with leading lines, interesting geometry, balanced negative space and beautiful light",
"an artistic photograph suitable for a screen background, atmospheric, expressive and well composed"]
BAD=["a poorly composed blurry photograph with distracting clutter and awkward framing",
"a careless snapshot, uninteresting composition or washed out image"]
PROMPTS=SUBJECTS+NONPHOTO+GOOD+BAD

def index_path():
    return engine.cache_path().parent/"potential-v1.sqlite3"

class Index:
    def __init__(self,path=None):
        path=Path(path or index_path());path.parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path,timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS indexed(id TEXT PRIMARY KEY, source TEXT, kind TEXT, entry TEXT, data TEXT, thumb BLOB, vector TEXT, rating INTEGER DEFAULT 0)""")
        self.db.commit()
    def __enter__(self):return self
    def __exit__(self,*_):self.db.close()
    def known(self,source):
        return {r[0] for r in self.db.execute("SELECT entry FROM indexed WHERE source=?",(source,))}
    def put(self,r,thumb,vector):
        self.db.execute("INSERT OR IGNORE INTO indexed(id,source,kind,entry,data,thumb,vector) VALUES(?,?,?,?,?,?,?)",
            (r["id"],r["source"],r["kind"],r["entry"],json.dumps(r),thumb,encode(vector)))
    def commit(self):self.db.commit()
    def records(self):
        out=[]
        for data,vec,rating in self.db.execute("SELECT data,vector,rating FROM indexed"):
            r=json.loads(data);r["vector"]=decode(vec);r["rating"]=rating;out.append(r)
        return out
    def thumb(self,id):
        row=self.db.execute("SELECT thumb FROM indexed WHERE id=?",(id,)).fetchone()
        if row:
            with Image.open(io.BytesIO(row[0])) as im:return im.convert("RGB")
    def rate(self,id,rating):
        self.db.execute("UPDATE indexed SET rating=? WHERE id=?",(rating,id));self.db.commit()

def encode(vec):
    return base64.b64encode(np.asarray(vec,dtype="<f2").tobytes()).decode("ascii")
def decode(s):
    a=np.frombuffer(base64.b64decode(s),dtype="<f2").astype(np.float32)
    return a/max(float(np.linalg.norm(a)),1e-8)
def digest(p):
    with open(p,"rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def image_bytes(im):
    b=io.BytesIO();im.save(b,format="JPEG",quality=84);return b.getvalue()
def key(source,entry):
    return hashlib.sha256((source+"\x00"+entry).encode("utf-8")).hexdigest()

class Scorer:
    def __init__(self,status):self.clip=engine.ClipScorer(status,prompts=PROMPTS)
    def features(self,images):return self.clip.features(images)

def evidence(s):
    s=np.asarray(s,dtype=float);n=len(SUBJECTS);q=n+len(NONPHOTO);g=q+len(GOOD)
    # Strong non-photo evidence is the only subject exclusion; no food/people penalty.
    nonphoto=engine.sigmoid((max(s[n:q])-max(s[:n]))/.023)
    aesthetics=engine.sigmoid((max(s[q:g])-max(s[g:]))/.035)
    return float(nonphoto),float(aesthetics),LABELS[int(np.argmax(s[:n]))]

def technical(im):
    # Exposure or contrast can be editable; don't punish dark/low-key images heavily.
    gray=np.asarray(polish.sample(im,360).convert("L"),dtype=np.float32)/255
    if min(gray.shape)<3:return 0.
    lap=gray[1:-1,1:-1]*-4+gray[:-2,1:-1]+gray[2:,1:-1]+gray[1:-1,:-2]+gray[1:-1,2:]
    sharp=engine.clamp(float(np.sqrt(np.mean(lap**2)))/.08)
    clipped=float(((gray<.008)|(gray>.992)).mean())
    return .75*sharp+.25*(1-clipped)

def crop_choices(im,ratio):
    """Search alternative positions and modest zooms using salient detail and clock space."""
    w,h=im.size;gray=np.asarray(polish.sample(im,256).convert("L"),dtype=np.float32)/255
    if min(gray.shape)<3:return (0.,0.,1.,1.),.5
    gy,gx=np.gradient(gray);sal=np.minimum(np.hypot(gx,gy),.18)+.008
    gh,gw=sal.shape;total=float(sal.sum())
    best=None
    for zoom in (1.,1.12,1.25):
        cw=min(w,h*ratio)/zoom;ch=cw/ratio
        for x in (0,.25,.5,.75,1):
            for y in (0,.25,.5,.75,1):
                l=x*(w-cw)/w;t=y*(h-ch)/h;r=l+cw/w;b=t+ch/h
                xx,yy,rr,bb=round(l*gw),round(t*gh),max(round(l*gw)+1,round(r*gw)),max(round(t*gh)+1,round(b*gh))
                cut=sal[yy:bb,xx:rr]
                if not cut.size:continue
                density=float(cut.mean())/max(float(sal.mean()),.001)
                coverage=float(cut.sum())/total
                # Prefer a quieter top third for phone clock and lower left for laptop UI.
                region=cut[:max(1,cut.shape[0]//3),:] if ratio<1 else cut[-max(1,cut.shape[0]//3):,:max(1,cut.shape[1]//3)]
                quiet=1-engine.clamp(float(region.mean())/.11)
                center=1-(abs(x-.5)+abs(y-.5))*.45
                score=.40*engine.clamp(density/1.5)+.26*coverage+.22*quiet+.12*center-.12*(zoom-1)
                if best is None or score>best[0]:best=(score,(l,t,r,b),quiet)
    return best[1],float(best[2])

def apply_crop(im,box):
    w,h=im.size;l,t,r,b=box
    return im.crop((round(l*w),round(t*h),max(round(l*w)+1,round(r*w)),max(round(t*h)+1,round(b*h))))

def preview_variant(im,box,style="Natural"):
    cut=apply_crop(im,box)
    out,_=polish.enhance(cut,polish.Settings(style=style,aspect="Original",automatic_crop=False,denoise=True))
    return out

def prepare(im):
    thumb=polish.sample(im,720);tech=technical(thumb);_,dh,ch=engine.inspect_image(thumb)
    candidates=[];images=[thumb]
    for mode,ratio in SCREENS.items():
        box,quiet=crop_choices(thumb,ratio)
        # Test the proposed crop after gentle exposure correction with CLIP.
        crop=preview_variant(thumb,box)
        images.append(crop);candidates.append((mode,box,quiet))
    return thumb,tech,dh,ch,candidates,images

def record(source,kind,e,im,sha,prepared,sims,vec):
    thumb,tech,dh,ch,candidates,_=prepared
    n,a,label=evidence(sims[0]);w,h=im.size
    variants={}
    for i,(mode,box,quiet) in enumerate(candidates,1):
        _,aes,_=evidence(sims[i]);l,t,r,b=box
        cw=round(w*(r-l));chh=round(h*(b-t))
        target=(1920,1080) if mode.startswith("Laptop") else (1080,2340)
        pixels=engine.clamp(min(cw/target[0],chh/target[1]))
        # Original aesthetics and enhanced crop aesthetics both contribute.
        score=100*(.28*a+.32*aes+.16*quiet+.12*tech+.12*pixels)
        variants[mode]={"box":box,"quiet":quiet,"aesthetic":aes,"width":cw,"height":chh,"score":round(score,1)}
    r={"id":key(source,e.key),"source":source,"kind":kind,"entry":e.key,"label":e.label,"category":label,"sha":sha,
       "width":w,"height":h,"nonphoto":n,"aesthetic":a,"technical":tech,"dhash":dh,"colorhash":ch,"variants":variants}
    return r,image_bytes(thumb),vec[0]

class LocalSource(usb_scan.ImportedBatch):
    def __init__(self,root):
        super().__init__(root);self.identity=str(self.root)
    def entries(self,stopped):
        for e in super().entries(stopped):
            # Never re-index generated export folders under source.
            if any(p.startswith(("Discovered-","Polished-","Wallpapers-")) for p in Path(e.item).relative_to(self.root).parts[:-1]):continue
            yield e

def scan(dbpath,source,kind,progress,stopped,scorer_factory=Scorer,max_new=None):
    scope=kind+":"+source.identity
    with Index(dbpath) as idx:
        known=idx.known(scope);seen=attempted=added=errors=0;scorer=None;pending=[];interrupted=None
        def flush():
            nonlocal scorer,added
            if not pending:return
            if scorer is None:scorer=scorer_factory(lambda msg:progress(msg,seen,added))
            images=[im for _,_,_,prep in pending for im in prep[-1]]
            sims,vectors=scorer.features(images)
            if len(sims)!=len(images) or len(vectors)!=len(images):raise RuntimeError("Incomplete AI batch")
            for i,(entry,im_size,sha,prep) in enumerate(pending):
                r,thumb,vec=record(scope,kind,entry,im_size,sha,prep,sims[i*3:i*3+3],vectors[i*3:i*3+3])
                idx.put(r,thumb,vec);added+=1
            idx.commit();pending.clear()
        # Retain only small decoded thumbnails in memory; full USB file immediately discarded after analysis prep.
        try:
            for e in source.entries(stopped):
                if stopped():break
                seen+=1
                if e.key in known:continue
                if max_new is not None and attempted>=max_new:break
                attempted+=1
                progress(f"Reading {Path(e.label).name} · {len(known)+added:,} indexed",seen,added)
                try:
                    if kind in ("folder","reference"):
                        p=Path(e.item);im=engine.open_photo(p);sha=digest(p)
                    else:
                        with tempfile.TemporaryDirectory(prefix="wallpaper-scout-") as tmp:
                            p=source.copy(e,Path(tmp),stopped)
                            if Path(p).parent.resolve()!=Path(tmp).resolve() or Path(p).is_symlink():raise usb_scan.TransferError("Unexpected transfer location")
                            im=engine.open_photo(p);sha=digest(p)
                    prep=prepare(im)
                    # Only size and bounded variant previews remain, not full resolution images.
                    from types import SimpleNamespace
                    pending.append((e,SimpleNamespace(size=im.size),sha,prep))
                    del im
                except usb_scan.TransferError as e:
                    interrupted=str(e);break
                except (OSError,ValueError,SyntaxError,OverflowError,Image.DecompressionBombError):errors+=1
                if len(pending)>=4:flush()
            flush()
        except Exception as e:
            interrupted=str(e)
        return {"seen":seen,"added":added,"known":len(known),"errors":errors,"interrupted":interrupted,"stopped":stopped(),"test":max_new is not None,"inventory":getattr(source,"inventory",None)}

def rank(records,screen,category="All",include_nonphotos=False,dedup=True,personal=True,min_size=0,limit=None):
    liked=[r["vector"] for r in records if r["rating"]>0 or (r["kind"]=="reference" and r["rating"]>=0)]
    disliked=[r["vector"] for r in records if r["rating"]<0]
    def prototype(xs):
        if not xs:return None
        v=np.mean(xs,axis=0);return v/max(float(np.linalg.norm(v)),1e-8)
    pos,neg=prototype(liked),prototype(disliked)
    scored=[]
    for r in records:
        if r["kind"]=="reference" or r["rating"]<0:continue
        if category!="All" and r["category"]!=category:continue
        if not include_nonphotos and r["nonphoto"]>.80:continue
        v=r["variants"][screen]
        if min(v["width"],v["height"])<min_size:continue
        score=v["score"]
        if personal and pos is not None:score+=12*float(r["vector"]@pos)
        if personal and neg is not None:score-=8*float(r["vector"]@neg)
        if r["rating"]>0:score+=8
        scored.append((max(0,min(100,score)),r))
    scored.sort(key=lambda p:p[0],reverse=True)
    if not dedup:return scored[:limit] if limit else scored
    # Compare embeddings plus coarse perceptual structure. Do not collapse generic subjects.
    out=[];seen=set();hashes=[];colors=[]
    if not scored:return out
    vecs=np.empty((len(scored),len(scored[0][1]["vector"])),dtype=np.float32)
    for score,r in scored:
        if r["sha"] in seen:continue
        h=int(r["dhash"],16);c=np.frombuffer(bytes.fromhex(r["colorhash"]),dtype=np.uint8).astype(np.int16)
        dup=False
        if out:
            sim=np.einsum("ij,j->i",vecs[:len(out)],r["vector"])
            for i in np.flatnonzero(sim>.92):
                hd=(h^hashes[i]).bit_count()
                if (sim[i]>.985 and hd<=22) or (hd<=12 and np.mean(abs(c-colors[i]))<=3):dup=True;break
        if dup:continue
        vecs[len(out)]=r["vector"];out.append((score,r));seen.add(r["sha"]);hashes.append(h);colors.append(c)
        if limit and len(out)>=limit:break
    return out

def mock_clock(im,screen):
    out=im.copy();d=ImageDraw.Draw(out);w,h=out.size
    try:font=ImageFont.truetype("arial.ttf",max(14,int(w*(.16 if screen.startswith("Phone") else .055))))
    except OSError:font=ImageFont.load_default(size=max(14,int(w*.08)))
    if screen.startswith("Phone"):d.text((w/2,h*.14),"10:01",anchor="mt",font=font,fill="white",stroke_width=1,stroke_fill="#444444")
    else:d.text((w*.05,h*.77),"10:01",font=font,fill="white",stroke_width=1,stroke_fill="#444444")
    return out

def export(records,screen,destination,progress,stopped,phone_factory=usb_scan.WindowsPhone,style="Natural"):
    dest=Path(destination);dest.mkdir(parents=True,exist_ok=True)
    label=datetime.now().strftime("Discovered-%Y%m%d-%H%M%S");run=dest/label;n=2
    while True:
        try:run.mkdir();break
        except FileExistsError:run=dest/f"{label}-{n}";n+=1
    errors=[];ok=0;usb={r["entry"]:r for r in records if r["kind"]=="usb"}
    completed=set()
    def save(r,path):
        nonlocal ok
        if digest(path)!=r["sha"]:raise ValueError("Source content changed since indexing; re-index the current file.")
        im=engine.open_photo(path);out=preview_variant(im,r["variants"][screen]["box"],style)
        name=f"{ids[r['id']]:03d}-{Path(r['label']).stem[:65]}.jpg";tmp=run/(name+".part")
        try:out.save(tmp,format="JPEG",quality=95,subsampling=0);tmp.replace(run/name)
        finally:tmp.unlink(missing_ok=True)
        ok+=1;completed.add(r["id"]);writer.writerow([name,r["label"],screen,out.width,out.height]);f.flush()
        progress(f"Saved {ok} of {len(records)}")
    ids={r["id"]:i for i,r in enumerate(records,1)}
    with (run/"selection.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f);writer.writerow(["File","Original","Screen","Width","Height"])
        for r in records:
            if stopped():break
            if r["kind"]!="folder":continue
            try:save(r,Path(r["label"]))
            except Exception as e:errors.append((r["label"],str(e)))
        if usb and not stopped():
            try:
                with phone_factory() as phone:
                    for e in phone.entries(stopped):
                        if stopped():break
                        r=usb.get(e.key)
                        if not r or r["source"]!="usb:"+phone.identity:continue
                        try:
                            with tempfile.TemporaryDirectory(prefix="wallpaper-scout-") as tmp:
                                p=phone.copy(e,Path(tmp),stopped)
                                if Path(p).parent.resolve()!=Path(tmp).resolve() or Path(p).is_symlink():raise ValueError("Unexpected transfer location")
                                save(r,p)
                        except Exception as exc:errors.append((r["label"],str(exc)))
                        usb.pop(e.key,None)
                        if not usb:break
                if not stopped():errors.extend((r["label"],"Not accessible on connected iPhone") for r in usb.values())
            except Exception as e:errors.append(("iPhone",str(e)))
    return run,ok,errors
