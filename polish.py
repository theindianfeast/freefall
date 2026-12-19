"""Local, conservative, non-generative photo enhancement; no AI model required."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import csv
import math
import numpy as np
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import engine

STYLES = {"Natural": (0.65, 1.035, 1.045, 65),
          "Cinematic": (0.65, 1.13, 0.96, 75),
          "Vibrant": (0.85, 1.08, 1.16, 85)}
ASPECTS = {"Original": None, "16:9": 16/9, "16:10": 16/10}

@dataclass(frozen=True)
class Settings:
    style: str = "Natural"
    aspect: str = "16:9"
    auto_level: bool = False
    denoise: bool = True
    tilt: float = 0.0
    zoom: float = 1.0
    focus_x: float = 0.5
    focus_y: float = 0.5
    automatic_crop: bool = True
    exposure: float = 0.0
    bypass: bool = False

def photos_in(folder):
    return sorted((p for p in Path(folder).iterdir() if p.is_file() and
                   p.suffix.lower() in engine.EXTENSIONS), key=lambda p:p.name.casefold())

def sample(im, size=480):
    cp=im.copy()
    cp.thumbnail((size,size),Image.Resampling.LANCZOS)
    return cp

def level_angle(im):
    """Only suggest a tiny correction for a dominant, nearly horizontal long edge.
    Return zero for weak/ambiguous evidence. Positive PIL angle is counterclockwise."""
    gray=np.asarray(sample(im).convert("L"),dtype=np.float32)
    if min(gray.shape)<50:return 0.
    gy,gx=np.gradient(gray)
    h,w=gray.shape
    yy,xx=np.indices((h,w))
    keep=(np.abs(gy)>np.maximum(9.,2.5*np.abs(gx))) & (yy>h*.12) & (yy<h*.88) & (xx>w*.06) & (xx<w*.94)
    y,x=np.nonzero(keep)
    if len(y)<w*.45:return 0.
    strengths=np.clip(np.abs(gy[y,x]),0,55)
    angles=np.arange(-5.,5.01,.25)
    scores=[]; rows=[]
    for a in angles:
        bins=np.rint(y-np.tan(np.radians(a))*(x-w/2)).astype(int)+h
        hist=np.bincount(bins,weights=strengths,minlength=3*h)
        # tolerate an edge spread across three rows
        hist=np.convolve(hist,[.5,1,.5],mode="same")
        j=int(hist.argmax());scores.append(float(hist[j]));rows.append(j)
    i=int(np.argmax(scores));a=float(angles[i])
    if abs(a)<.5 or abs(a)>=5:return 0.
    if scores[i]<1.25*scores[20]:return 0.
    others=[s for j,s in enumerate(scores) if abs(angles[j]-a)>1.5]
    if scores[i]<1.15*max(others):return 0.
    bins=np.rint(y-np.tan(np.radians(a))*(x-w/2)).astype(int)+h
    xs=x[np.abs(bins-rows[i])<=2]
    if len(np.unique(xs//max(1,w//12)))<8:return 0.
    return a

def rotate_safe(im,angle):
    if abs(angle)<.05:return im
    # Rotate about centre, then crop a guaranteed interior rectangle of original aspect.
    w,h=im.size
    t=math.radians(abs(angle)); c,s=math.cos(t),math.sin(t)
    scale=min(w/(w*c+h*s),h/(w*s+h*c),1.)
    nw,nh=max(1,int(w*scale)-2),max(1,int(h*scale)-2)
    r=im.rotate(angle,Image.Resampling.BICUBIC,expand=True)
    x=(r.width-nw)//2;y=(r.height-nh)//2
    return r.crop((x,y,x+nw,y+nh))

def focus(im):
    """Texture-weighted centre, with strong centre bias: not a subject detector."""
    gray=np.asarray(sample(im,240).convert("L"),dtype=np.float32)
    if min(gray.shape)<3:return .5,.5
    gy,gx=np.gradient(gray)
    weight=np.minimum(np.hypot(gx,gy),35)
    h,w=gray.shape
    yy,xx=np.mgrid[0:h,0:w];xx=xx/max(1,w-1);yy=yy/max(1,h-1)
    weight*=np.exp(-((xx-.5)**2+(yy-.5)**2)*3)
    total=float(weight.sum())
    if total<=0:return .5,.5
    return tuple(float(np.clip(.5+.65*((v*weight).sum()/total-.5),.25,.75)) for v in (xx,yy))

def crop(im,ratio,zoom,fx,fy):
    w,h=im.size;ratio=ratio or w/h
    cw=min(w,h*ratio)/max(1.,zoom);ch=cw/ratio
    cw,ch=max(1,round(cw)),max(1,round(ch))
    x=max(0,min(w-cw,round(fx*w-cw/2)));y=max(0,min(h-ch,round(fy*h-ch/2)))
    return im.crop((x,y,x+cw,y+ch))

def analyse(im,settings):
    """Parameters are derived from a bounded sample, then used on full resolution."""
    sm=sample(im)
    gray=np.asarray(sm.convert("L"),dtype=np.float32)
    p10,p50,p90,p99=np.percentile(gray,[10,50,90,99])
    strength,contrast,saturation,sharp=STYLES[settings.style]
    # Protect night skies and intentionally low-key photos: moderate lift only.
    lift=float(np.clip((112-p50)/112,0,.42))*strength
    if p50<36 and p90<110:lift*=.25
    if p99>245:lift*=.75
    darken=float(np.clip((p50-165)/110,0,.25))*strength
    # Smooth midtone curve with fixed black/white points, gentle shoulder.
    x=np.arange(256)/255.
    lut=np.clip(np.rint((x+(lift-darken)*4*x*(1-x)**2)*255),0,255).astype(np.uint8)
    # Avoid stretching very flat scenes or oversaturating already-colourful photos.
    if p90-p10<35:contrast=1+(contrast-1)*.5
    rgb=np.asarray(sm,dtype=np.float32)
    sat=float(np.mean((rgb.max(2)-rgb.min(2))/np.maximum(rgb.max(2),1)))
    if sat>.55:saturation=1+(saturation-1)*.5
    # Noise estimate from residual in the smoothest areas; use only a mild filter.
    blurred=np.asarray(sm.convert("L").filter(ImageFilter.GaussianBlur(1)),dtype=np.float32)
    if min(gray.shape)>=3:
        gy,gx=np.gradient(blurred)
        smooth=np.hypot(gx,gy)<3
        noise=float(np.median(np.abs(gray-blurred)[smooth])) if smooth.any() else 0
    else:noise=0
    return lut.tolist(),contrast,saturation,sharp,noise

def enhance(im,settings):
    if settings.bypass:return im.copy(),0.
    angle=settings.tilt+(level_angle(im) if settings.auto_level else 0.)
    angle=max(-12.,min(12.,angle))
    im=rotate_safe(im,angle)
    fx,fy=focus(im) if settings.automatic_crop else (settings.focus_x,settings.focus_y)
    im=crop(im,ASPECTS[settings.aspect],settings.zoom,fx,fy)
    lut,contrast,saturation,sharp,noise=analyse(im,settings)
    # process luma, not individual RGB channels, to preserve colour relationships.
    y,cb,cr=im.convert("YCbCr").split()
    exposure=2**settings.exposure
    lut=[int(np.clip(round(v*exposure),0,255)) for v in lut]
    y=y.point(lut)
    if settings.denoise and noise>=1.8:
        y=Image.blend(y,y.filter(ImageFilter.MedianFilter(3)),.30)
        sharp=int(sharp*.65)
    y=ImageEnhance.Contrast(y).enhance(contrast)
    if min(im.size)>=64:y=y.filter(ImageFilter.UnsharpMask(radius=1.2,percent=sharp,threshold=4))
    out=Image.merge("YCbCr",(y,cb,cr)).convert("RGB")
    out=ImageEnhance.Color(out).enhance(saturation)
    return out,angle

def export_batch(paths,dest,default,overrides=None,progress=lambda *v:None,stopped=lambda:False):
    """Create a fresh output directory. Never overwrite or delete an original."""
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    label=datetime.now().strftime("Polished-%Y%m%d-%H%M%S")
    run=dest/label;n=2
    while True:
        try:run.mkdir();break
        except FileExistsError:run=dest/f"{label}-{n}";n+=1
    overrides=overrides or {};ok=0;errors=[]
    with (run/"enhancement.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f);writer.writerow(["Source","Copy","Style","Rotation","Dimensions","Status"])
        for i,path in enumerate(paths,1):
            if stopped():break
            path=Path(path);s=overrides.get(str(path),default)
            name=f"{i:03d}-{path.stem[:80]}.jpg";tmp=run/(name+".part")
            try:
                im=engine.open_photo(path);out,angle=enhance(im,s)
                out.save(tmp,format="JPEG",quality=95,subsampling=0)
                tmp.replace(run/name);ok+=1
                writer.writerow([path.name,name,"Original" if s.bypass else s.style,round(angle,2),f"{out.width}x{out.height}","Saved"])
            except Exception as e:
                tmp.unlink(missing_ok=True);errors.append((path.name,str(e)))
                writer.writerow([path.name,"","","","","Failed: "+str(e)])
            f.flush();progress(i,len(paths),path.name)
    return run,ok,errors
