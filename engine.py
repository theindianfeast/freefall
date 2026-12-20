"""Local image ranking, persistent analysis cache, deduplication and safe export."""
from __future__ import annotations
import csv
import json
import math
import os
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable
from PIL import Image, ImageOps
import numpy as np

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF_AVAILABLE = True
except ImportError:
    HEIF_AVAILABLE = False

MODEL_ID = "openai/clip-vit-base-patch32"
CACHE_VERSION = "scout-1.1-clip32-v2"
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}
POS = [
    "a breathtaking wide landscape photograph of mountains or hills",
    "a scenic countryside landscape with winding roads, trails, forests or open green fields",
    "a scenic wide landscape photograph of a river through trees, lake or waterfall, with or without a tiny distant person",
    "a beautiful coastal landscape or ocean view",
    "a spectacular sunset or sunrise over a natural landscape",
    "a beautiful photograph of the night sky, stars, Milky Way or a galaxy",
    "a dramatic natural landscape with snow, desert, clouds or rock formations",
    "a panoramic scenic city skyline or architecture viewed from a distance",
]
NEG = [
    "a selfie, portrait, or close-up photograph of a person",
    "a casual snapshot of friends, people, a crowd or a family gathering",
    "an ordinary street snapshot, parked cars, traffic or shop fronts",
    "a photograph of food, drink, a restaurant table or a product",
    "a screenshot, document, receipt, text, poster, meme or phone screen",
    "a close-up photograph of an indoor room, object, pet, flower or insect",
    "a casual uninteresting snapshot with clutter and no scenic subject",
]
GOOD = [
    "a stunning professional fine art landscape wallpaper, beautiful light and balanced composition",
    "a carefully composed scenic photograph with striking visual depth, color and detail",
    "a striking professional astrophotography image with elegant composition",
]
BAD = [
    "a mediocre casual snapshot with awkward composition and distracting clutter",
    "an uninteresting badly framed blurry low quality photograph",
    "a dull flat ordinary snapshot with no visual appeal",
]
LABELS = ["Mountains & hills","Countryside & forest","Water & lakes","Coast & ocean","Sunrise & sunset","Night sky & astronomy","Natural scenery","City skyline"]

@dataclass
class Photo:
    path: str
    width: int
    height: int
    scene: float
    aesthetic: float
    technical: float
    score: float
    label: str
    dhash: str
    colorhash: str
    original_path: str | None = None

def clamp(v, lo=0, hi=1):
    return max(lo, min(hi, v))

def sigmoid(v):
    return 1 / (1 + math.exp(-max(-40, min(40, v))))

def scene_and_aesthetic(sims):
    sims = list(map(float, sims))
    n, m, g = len(POS), len(NEG), len(GOOD)
    p, q = sims[:n], sims[n:n+m]
    a, b = sims[n+m:n+m+g], sims[n+m+g:]
    idx = int(np.argmax(p))
    # Relative evidence, not a probability calibrated on personal photographs.
    scene = sigmoid((max(p)-max(q)) / .026)
    aesthetic = sigmoid((max(a)-max(b)) / .030)
    return scene, aesthetic, LABELS[idx]

def open_photo(path):
    with Image.open(path) as raw:
        # EXIF orientation matters for phone photographs.
        im = ImageOps.exif_transpose(raw)
        return im.convert("RGB")

def inspect_image(im):
    w, h = im.size
    small = im.copy()
    small.thumbnail((512,512))
    gray = np.asarray(small.convert("L"), dtype=np.float32)/255
    # Robust sharpness and tonal span; avoid penalizing a dark night sky simply for being dark.
    if min(gray.shape) >= 3:
        lap = -4*gray[1:-1,1:-1] + gray[:-2,1:-1] + gray[2:,1:-1] + gray[1:-1,:-2] + gray[1:-1,2:]
        sharp = clamp(float(np.sqrt(np.mean(lap**2))) / .085)
    else:
        sharp = 0
    contrast = clamp(float(np.percentile(gray, 95)-np.percentile(gray, 5))/.65)
    # JPEGs with colorful sky or quiet compositions should not be rejected on technical score alone.
    resolution = clamp(min(w/1920,h/1080))
    technical = .55*sharp + .25*contrast + .20*resolution
    g = np.asarray(small.convert("L").resize((9,8), Image.Resampling.LANCZOS))
    bits = (g[:,1:] > g[:,:-1]).reshape(-1)
    dhash = np.packbits(bits).tobytes().hex()
    color = np.asarray(small.resize((4,4), Image.Resampling.BILINEAR),dtype=np.uint8)//16
    return technical, dhash, color.tobytes().hex()

def rank_score(w,h,scene,aesthetic,technical):
    ratio=w/h
    frame = max(0, 1-abs(math.log(ratio/(16/9)))/.55)
    return round(100*(.48*scene + .31*aesthetic + .15*technical + .06*frame),1)

class ClipScorer:
    """Downloads weights once, then all image inference runs on the local CPU."""
    def __init__(self, status: Callable[[str],None], prompts=None):
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY","1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
        status("Loading local AI • first run may download model weights (about 600 MB)")
        import torch
        from transformers import CLIPModel, CLIPProcessor
        torch.set_num_threads(max(1, min(6, (os.cpu_count() or 2)-1)))
        self.torch = torch
        # Prefer the local cache, so normal subsequent launches make no network request.
        try:
            self.processor = CLIPProcessor.from_pretrained(MODEL_ID, local_files_only=True)
            self.model = CLIPModel.from_pretrained(MODEL_ID, local_files_only=True).eval()
        except OSError:
            self.processor = CLIPProcessor.from_pretrained(MODEL_ID)
            self.model = CLIPModel.from_pretrained(MODEL_ID).eval()
        with torch.inference_mode():
            inputs = self.processor(text=prompts if prompts is not None else POS+NEG+GOOD+BAD, padding=True, return_tensors="pt")
            vec = self.model.get_text_features(**inputs)
            self.text = torch.nn.functional.normalize(vec,dim=-1)

    def features(self, images):
        torch=self.torch
        # Letterboxing preserves the entire wide photo, rather than CLIP's default center crop.
        fitted=[]
        for im in images:
            canvas=Image.new("RGB",(224,224),(123,117,104))
            fit=ImageOps.contain(im,(224,224),Image.Resampling.LANCZOS)
            canvas.paste(fit,((224-fit.width)//2,(224-fit.height)//2))
            fitted.append(canvas)
        with torch.inference_mode():
            pixels=self.processor(images=fitted,return_tensors="pt")["pixel_values"]
            v=self.model.get_image_features(pixel_values=pixels)
            v=torch.nn.functional.normalize(v,dim=-1)
            sims=(v @ self.text.T).cpu().numpy()
        return sims,v.cpu().numpy()

    def score(self, images):
        sims,_=self.features(images)
        return [scene_and_aesthetic(row) for row in sims]

def cache_path():
    base=Path(os.environ.get("LOCALAPPDATA",Path.home()/".cache"))/"WallpaperScout"
    base.mkdir(parents=True, exist_ok=True)
    return base/"analysis.sqlite3"

class Cache:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS photos (path TEXT PRIMARY KEY, size INTEGER, mtime INTEGER, version TEXT, data TEXT)")
    def get(self,path,st):
        r=self.db.execute("SELECT data FROM photos WHERE path=? AND size=? AND mtime=? AND version=?",(str(path),st.st_size,st.st_mtime_ns,CACHE_VERSION)).fetchone()
        if r:
            try: return Photo(**json.loads(r[0]))
            except (ValueError,TypeError): pass
        return None
    def put(self,p,st):
        self.db.execute("INSERT OR REPLACE INTO photos VALUES(?,?,?,?,?)",(p.path,st.st_size,st.st_mtime_ns,CACHE_VERSION,json.dumps(asdict(p))))
    def close(self):
        self.db.commit()
        self.db.close()

def scan(root, progress, stopped, cache_file=None, scorer_factory=ClipScorer, batch_size=8):
    root=Path(root).resolve()
    paths=[]
    for folder, dirs, files in os.walk(root, followlinks=False):
        if stopped(): return [], {"total":len(paths),"errors":0,"geometry":0,"cached":0,"cancelled":True}
        dirs[:] = [d for d in dirs if not Path(folder,d).is_symlink() and not (d.startswith("Wallpapers-") and Path(folder,d,"selection.csv").is_file())]
        for f in files:
            p=Path(folder,f)
            if p.suffix.lower() in EXTENSIONS and not p.is_symlink():
                paths.append(p)
    stats={"total":len(paths),"errors":0,"geometry":0,"cached":0,"cancelled":False}
    results=[]; cache=Cache(cache_file or cache_path()); scorer=None; batch=[]
    def flush():
        nonlocal scorer
        if not batch: return
        if scorer is None: scorer=scorer_factory(lambda msg:progress(msg,0,len(paths)))
        estimates=scorer.score([i[2] for i in batch])
        for (p,st,im,w,h,tech,dh,ch),(scene,aesthetic,label) in zip(batch,estimates):
            photo=Photo(str(p),w,h,scene,aesthetic,tech,rank_score(w,h,scene,aesthetic,tech),label,dh,ch)
            cache.put(photo,st); results.append(photo)
        batch.clear(); cache.db.commit()
    try:
        for index,p in enumerate(paths,1):
            if stopped(): stats["cancelled"]=True; break
            try:
                st=p.stat()
                old=cache.get(p,st)
                if old:
                    results.append(old); stats["cached"]+=1
                else:
                    im=open_photo(p)
                    w,h=im.size
                    if w/h < 1.18 or w<960 or h<540:
                        stats["geometry"]+=1
                    else:
                        tech,dh,ch=inspect_image(im)
                        im.thumbnail((512,512),Image.Resampling.LANCZOS)
                        batch.append((p,st,im,w,h,tech,dh,ch))
            except (OSError, ValueError, Image.DecompressionBombError, SyntaxError, OverflowError):
                stats["errors"]+=1
            if len(batch)>=batch_size: flush()
            if index%5==0 or index==len(paths):
                progress(f"Analysing {index:,} of {len(paths):,} photos",index,len(paths))
        if not stopped(): flush()
        else: stats["cancelled"]=True
    finally:
        cache.close()
    return sorted(results,key=lambda p:p.score,reverse=True),stats

def is_duplicate(a,b):
    if abs(math.log((a.width/a.height)/(b.width/b.height)))>.09: return False
    if (int(a.dhash,16)^int(b.dhash,16)).bit_count()>6: return False
    x=np.frombuffer(bytes.fromhex(a.colorhash),dtype=np.uint8).astype(np.int16)
    y=np.frombuffer(bytes.fromhex(b.colorhash),dtype=np.uint8).astype(np.int16)
    return float(np.mean(abs(x-y)))<=2.5

PROFILES={"Strict":(.62,.47),"Balanced":(.52,.35),"Broad":(.43,.25)}

def shortlist(photos,profile="Strict",min_width=1920,min_height=1080,limit=300,dedup=True):
    scene,ast=PROFILES[profile]
    selected=[]; rejected={"subject":0,"resolution":0,"duplicates":0,"beyond_limit":0}
    for p in sorted(photos,key=lambda x:x.score,reverse=True):
        if p.width<min_width or p.height<min_height: rejected["resolution"]+=1; continue
        if p.scene<scene or p.aesthetic<ast: rejected["subject"]+=1; continue
        if len(selected)>=limit: rejected["beyond_limit"]+=1; continue
        if dedup and any(is_duplicate(p,q) for q in selected): rejected["duplicates"]+=1; continue
        selected.append(p)
    return selected,rejected

def export_photos(photos,destination,progress=lambda *args:None):
    """Create a new unique run directory. Never change inputs or overwrite existing files."""
    from datetime import datetime
    destination=Path(destination).expanduser().resolve()
    destination.mkdir(parents=True,exist_ok=True)
    label=datetime.now().strftime("Wallpapers-%Y%m%d-%H%M%S")
    run=destination/label; counter=2
    while run.exists():
        run=destination/f"{label}-{counter}"; counter+=1
    run.mkdir()
    success=[]; failures=[]
    for i,p in enumerate(photos,1):
        name=f"{i:03d}.jpg"
        out=run/name; temp=run/(name+".part")
        try:
            im=open_photo(p.path)
            # Full-resolution Windows-compatible JPEG copies; no crop; omit GPS/EXIF.
            im.save(temp,format="JPEG",quality=95,subsampling=0)
            temp.replace(out)
            success.append((name,p))
        except Exception as e:
            temp.unlink(missing_ok=True)
            failures.append((p.path,str(e)))
        progress(f"Exporting {i} of {len(photos)}",i,len(photos))
    with (run/"selection.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f);writer.writerow(["File","Original path","Score","Subject","Width","Height"])
        for name,p in success: writer.writerow([name,p.original_path or p.path,p.score,p.label,p.width,p.height])
    return run,len(success),failures
