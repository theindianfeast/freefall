import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from PIL import Image, ImageDraw
import engine

class FakeAI:
    def __init__(self,status): status("Fake AI")
    def score(self,images): return [(0.85,0.82,"Mountains & hills") for i in images]

class EngineTests(unittest.TestCase):
    def test_full_pipeline(self):
        with TemporaryDirectory() as td:
            root=Path(td); photos=root/"photos"; photos.mkdir(); sub=photos/"another";sub.mkdir()
            im=Image.new("RGB",(1920,1080),"#a0c6e8")
            d=ImageDraw.Draw(im); d.polygon([(0,1080),(700,190),(1100,800),(1500,290),(1920,1080)],fill="#243f52")
            im.save(photos/"mountain.jpg",quality=96)
            im.save(sub/"mountain-copy.png")
            Image.new("RGB",(1920,1080),"#f5a024").save(photos/"sunset.jpg")
            Image.new("RGB",(1080,1920)).save(photos/"portrait.jpg")
            (photos/"broken.jpg").write_bytes(b"not an image")
            (photos/"metadata.json").write_text("{}")
            before={p:p.read_bytes() for p in photos.rglob("*") if p.is_file()}
            args=(photos,lambda *x:None,lambda:False,root/"cache.db")
            result,stats=engine.scan(*args,scorer_factory=FakeAI,batch_size=2)
            self.assertEqual(len(result),3)
            self.assertEqual(stats["total"],5)
            self.assertEqual(stats["geometry"],1)
            self.assertEqual(stats["errors"],1)
            picked,rejected=engine.shortlist(result)
            self.assertEqual(len(picked),2)
            self.assertEqual(rejected["duplicates"],1)
            self.assertEqual(len(engine.shortlist(result,dedup=False)[0]),3)
            def no_ai(status):raise AssertionError("Cached images should not load AI")
            cached,st=engine.scan(*args,scorer_factory=no_ai)
            self.assertEqual(st["cached"],3)
            self.assertEqual(cached,result)
            run,count,errors=engine.export_photos(picked,root/"output")
            self.assertEqual(count,2);self.assertFalse(errors)
            self.assertTrue((run/"selection.csv").exists())
            for p in run.glob("*.jpg"):
                with Image.open(p) as saved:self.assertEqual(saved.size,(1920,1080))
            run2,*_=engine.export_photos(picked,root/"output")
            self.assertNotEqual(run,run2)
            self.assertEqual(before,{p:p.read_bytes() for p in photos.rglob("*") if p.is_file()})
    def test_semantics(self):
        n,m,g,b=map(len,(engine.POS,engine.NEG,engine.GOOD,engine.BAD))
        scenic,aesthetic,_=engine.scene_and_aesthetic([.3]*n+[.2]*m+[.33]*g+[.19]*b)
        self.assertGreater(scenic,.9);self.assertGreater(aesthetic,.9)
        scenic,aesthetic,_=engine.scene_and_aesthetic([.2]*n+[.35]*m+[.1]*g+[.3]*b)
        self.assertLess(scenic,.1);self.assertLess(aesthetic,.1)
    def test_orientation(self):
        with TemporaryDirectory() as td:
            p=Path(td)/"rotated.jpg";im=Image.new("RGB",(800,1400))
            exif=im.getexif();exif[274]=6;im.save(p,exif=exif)
            self.assertEqual(engine.open_photo(p).size,(1400,800))
    def test_cancel_and_profiles(self):
        with TemporaryDirectory() as td:
            r,st=engine.scan(td,lambda *a:None,lambda:True,Path(td)/"cache.sqlite",FakeAI)
            self.assertTrue(st["cancelled"]);self.assertFalse(r)
        p=engine.Photo("x",1920,1080,.55,.40,.7,57,"Other","0"*16,"00"*48)
        self.assertEqual(len(engine.shortlist([p],"Strict")[0]),0)
        self.assertEqual(len(engine.shortlist([p],"Balanced")[0]),1)
        self.assertEqual(len(engine.shortlist([p],"Balanced",min_width=2500)[0]),0)

if __name__=="__main__": unittest.main()
