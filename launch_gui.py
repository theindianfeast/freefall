"""Console-free bootstrap with local diagnostics and a packaged UI smoke test."""
from __future__ import annotations
import os
import sys
import traceback
from pathlib import Path

base=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"WallpaperScout"
base.mkdir(parents=True,exist_ok=True)
log=(base/"gui.log").open("a",encoding="utf-8",buffering=1)
sys.stdout=log
sys.stderr=log
os.environ.setdefault("HF_HOME",str(base/"models"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY","1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS","1")
os.environ.setdefault("TOKENIZERS_PARALLELISM","false")

def report(exc_type,exc,tb):
    traceback.print_exception(exc_type,exc,tb,file=log)
    if "--smoke-test" in sys.argv:return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,f"{exc}\n\nDiagnostics: {base/'gui.log'}","Wallpaper Scout error",0x10)
    except Exception:pass

if __name__=="__main__":
    try:
        from app import App
        a=App()
        a.report_callback_exception=report
        if "--smoke-test" in sys.argv:
            a.update_idletasks();a.update()
            polish=a.open_polish()
            from tempfile import TemporaryDirectory
            from PIL import Image
            with TemporaryDirectory() as tmp:
                Image.new("RGB",(640,480),(70,120,180)).save(Path(tmp)/"sample.jpg")
                polish.source.set(tmp);polish.load_folder()
                polish.update_idletasks();polish.update()
                assert len(polish.paths)==1 and len(polish.art)==2, "Photo polish preview failed"
            polish.destroy()
            import discover
            from discover_ui import DiscoverWindow
            import numpy as np
            class FakeScorer:
                def __init__(self,status):pass
                def features(self,images):
                    sims=np.zeros((len(images),len(discover.PROMPTS)));sims[:,0]=.3
                    return sims,np.ones((len(images),3),dtype=np.float32)
            with TemporaryDirectory() as tmp:
                root=Path(tmp);folder=root/"photos";folder.mkdir()
                Image.new("RGB",(540,960),(70,120,180)).save(folder/"sample.jpg")
                db=root/"test.sqlite3"
                result=discover.scan(db,discover.LocalSource(folder),"folder",lambda *args:None,lambda:False,FakeScorer)
                assert result["added"]==1, result
                win=DiscoverWindow(a,db);win.update_idletasks();win.update()
                assert len(win.ranked)==1 and len(win.art)==2, "Discovery preview failed"
                win.destroy()
            a.destroy()
            (base/"packaged-ui-smoke.ok").write_text("Packaged GUI initialized successfully",encoding="utf-8")
        else:a.mainloop()
    except BaseException:
        report(*sys.exc_info())
        raise SystemExit(1)
