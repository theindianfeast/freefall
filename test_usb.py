import csv
import hashlib
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
import engine
import usb_scan

class FakeScorer:
    def __init__(self,status):status("Mock AI")
    def score(self,images):
        return [(0.8+im.getpixel((0,0))[0]/2550,0.85,"Countryside") for im in images]

class FakePhone:
    identity="Test iPhone"
    def __init__(self,root,paths,fail=None):
        self.root=root;self.paths=paths;self.fail=fail;self.copied=[]
    def entries(self,stopped):
        for i,p in enumerate(self.paths):
            if stopped():return
            yield usb_scan.Entry(str(i),"Apple iPhone/Internal Storage/DCIM/"+p.name,p,p.stat().st_size)
    def copy(self,e,d,stopped):
        if e.key==self.fail:raise usb_scan.TransferError("Unplugged")
        self.copied.append(e.key)
        return Path(shutil.copy2(e.item,d/e.item.name))

class USBTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
        self.source=self.root/"phone";self.source.mkdir()
        self.photos=[]
        for i in range(18):
            p=self.source/f"IMG_{i}.png"
            Image.new("RGB",(960,540),(i*13,60,110)).save(p)
            self.photos.append(p)
        self.before={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.photos}
    def tearDown(self):self.temp.cleanup()
    def new(self,dedup=False):return usb_scan.Session(self.root/"checkpoint","Balanced",960,540,dedup)
    def scan(self,session,phone,**kw):return usb_scan.scan(session,phone,lambda *a:None,lambda:False,FakeScorer,batch_size=3,**kw)
    def test_streaming_top_limit_and_resume(self):
        with patch.object(usb_scan,"CAPACITY",5):
            a=self.new();p=FakePhone(self.source,self.photos)
            r,st=self.scan(a,p,max_new=8)
            self.assertEqual(st["visited"],8);self.assertTrue(st["test"])
            self.assertEqual(len(r),5);self.assertEqual(len(list(a.files.iterdir())),5)
            b=self.new();q=FakePhone(self.source,self.photos)
            r,st=self.scan(b,q)
            self.assertEqual(q.copied,[str(i) for i in range(8,18)])
            self.assertEqual(st["visited"],18);self.assertEqual(len(r),5)
            self.assertEqual({x.original_path.rsplit("/",1)[-1] for x in r},{f"IMG_{i}.png" for i in range(13,18)})
            self.assertEqual(len(list(b.files.iterdir())),5);self.assertFalse(list(b.incoming.iterdir()))
            run,n,errors=engine.export_photos(r,self.root/"output")
            self.assertEqual(n,5);self.assertFalse(errors)
            with (run/"selection.csv").open(encoding="utf-8-sig") as f:
                self.assertTrue(all(row["Original path"].startswith("Apple iPhone/") for row in csv.DictReader(f)))
            usb_scan.discard_session(b.root)
            self.assertTrue(run.exists());self.assertFalse(b.root.exists())
        self.assertEqual(self.before,{p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.photos})
    def test_disconnect_checkpoint(self):
        a=self.new();r,st=self.scan(a,FakePhone(self.source,self.photos,"5"))
        self.assertIn("Unplugged",st["interrupted"]);self.assertEqual(st["visited"],5)
        b=self.new();p=FakePhone(self.source,self.photos)
        r,st=self.scan(b,p)
        self.assertEqual(st["visited"],18);self.assertEqual(p.copied[0],"5")
    def test_cancel_mid_batch(self):
        a=self.new();p=FakePhone(self.source,self.photos)
        r,st=usb_scan.scan(a,p,lambda *args:None,lambda:len(p.copied)>=4,FakeScorer,batch_size=3)
        self.assertTrue(st["cancelled"]);self.assertEqual(st["visited"],4)
        self.assertEqual(len(list(a.files.iterdir())),4)
    def test_dedup_and_portrait(self):
        dupe=self.source/"copy.png";shutil.copy2(self.photos[0],dupe)
        portrait=self.source/"portrait.png";Image.new("RGB",(540,960)).save(portrait)
        a=self.new(True);r,st=self.scan(a,FakePhone(self.source,[self.photos[0],dupe,portrait]))
        self.assertEqual(len(r),1);self.assertEqual(st["geometry"],1);self.assertEqual(st["duplicates"],1)
    def test_local_batch_fallback(self):
        a=self.new();source=usb_scan.ImportedBatch(self.source)
        r,st=self.scan(a,source,max_new=3)
        self.assertEqual(st["visited"],3)
        b=self.new();r,st=self.scan(b,source)
        self.assertEqual(st["visited"],18)
        self.assertEqual(self.before,{p:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.photos})
    def test_actual_cap_100(self):
        a=self.new()
        photos=[]
        for i in range(116):
            file=a.files/f"{i}.jpg"
            photos.append(engine.Photo(str(file),1920,1080,.9,.9,.9,i,"Landscape","0"*16,"00"*48))
        for i in range(0,116,8):
            for p in photos[i:i+8]:Path(p.path).write_bytes(b"test")
            a.accept(photos[i:i+8],[str(j) for j in range(i,min(i+8,116))],0,0)
        self.assertEqual(len(a.photos),100)
        self.assertEqual(len(list(a.files.iterdir())),100)
        self.assertEqual([p.score for p in a.photos],list(range(115,15,-1)))
    def test_different_phone(self):
        a=self.new();a.device="Other iPhone";a.save()
        with self.assertRaises(usb_scan.TransferError):
            self.scan(a,FakePhone(self.source,self.photos))

if __name__=="__main__":unittest.main()
