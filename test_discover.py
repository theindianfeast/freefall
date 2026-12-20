import tempfile
import unittest
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np
import discover as d
from test_usb import FakePhone

class FakeScorer:
    def __init__(self,status):status("mock")
    def features(self,images):
        rows=[];vec=[]
        for im in images:
            s=np.zeros(len(d.PROMPTS));s[3]=.3;s[len(d.SUBJECTS):len(d.SUBJECTS)+len(d.NONPHOTO)]=.1
            s[len(d.SUBJECTS)+len(d.NONPHOTO)]=.31;rows.append(s)
            # Stable vector for similar images
            a=np.array([1.,.2,.1],dtype=np.float32);vec.append(a/np.linalg.norm(a))
        return np.array(rows),np.array(vec)

class DiscoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.src=self.root/"photos";self.src.mkdir();self.db=self.root/"index.sqlite3"
        for name,size in [("portrait.jpg",(540,960)),("wide.jpg",(960,540)),("square.jpg",(640,640))]:
            im=Image.new("RGB",size,(38,101,135));ImageDraw.Draw(im).rectangle((size[0]//2,size[1]//2,size[0],size[1]),fill=(130,70,40));im.save(self.src/name)
    def tearDown(self):self.tmp.cleanup()
    def scan(self,kind="folder",source=None,**kwargs):
        return d.scan(self.db,source or d.LocalSource(self.src),kind,lambda *a:None,lambda:False,FakeScorer,**kwargs)
    def test_index_all_aspects_and_resume(self):
        a=self.scan(max_new=2);self.assertEqual(a["added"],2)
        b=self.scan();self.assertEqual(b["added"],1);self.assertEqual(b["known"],2)
        with d.Index(self.db) as idx:
            rows=idx.records();self.assertEqual(len(rows),3)
            self.assertTrue(all(r["category"]=="Food & drink" for r in rows))
            self.assertEqual(len(d.rank(rows,"Laptop 16:9",dedup=False)),3)
            self.assertEqual(len(d.rank(rows,"Phone 9:19.5",dedup=False)),3)
            self.assertIsNotNone(idx.thumb(rows[0]["id"]))
        self.assertEqual(self.scan()["added"],0)
    def test_usb_stop_resume_retrieve_original(self):
        paths=list(self.src.glob("*.jpg"));phone=FakePhone(self.src,paths,"1")
        r=self.scan("usb",phone);self.assertEqual(r["added"],1);self.assertIsNotNone(r["interrupted"])
        good=FakePhone(self.src,paths);self.assertEqual(self.scan("usb",good)["added"],2)
        self.assertEqual(good.copied,["1","2"])
        with d.Index(self.db) as idx:rows=idx.records()
        selected=rows[:1]
        class ContextPhone(FakePhone):
            def __enter__(self):return self
            def __exit__(self,*a):pass
        run,n,err=d.export(selected,"Laptop 16:9",self.root/"output",lambda *a:None,lambda:False,
            phone_factory=lambda:ContextPhone(self.src,paths))
        self.assertEqual(n,1);self.assertFalse(err)
    def test_preview_export_and_source_unchanged(self):
        self.scan()
        with d.Index(self.db) as idx:rows=idx.records()
        before={p:d.digest(p) for p in self.src.iterdir()}
        run,n,err=d.export(rows,"Phone 9:19.5",self.root/"output",lambda *a:None,lambda:False)
        self.assertEqual(n,3);self.assertFalse(err)
        for p in run.glob("*.jpg"):
            with Image.open(p) as im:self.assertAlmostEqual(im.width/im.height,9/19.5,delta=.01)
        self.assertEqual(before,{p:d.digest(p) for p in self.src.iterdir()})
    def test_feedback_and_reference(self):
        self.scan();self.scan("reference")
        with d.Index(self.db) as idx:
            rows=idx.records();row=next(r for r in rows if r["kind"]=="folder");idx.rate(row["id"],-1)
            ranked=d.rank(idx.records(),"Laptop 16:9",dedup=False)
            self.assertEqual(len(ranked),2);self.assertTrue(all(r["kind"]=="folder" for _,r in ranked))
    def test_nonphoto_only_exclusion(self):
        self.scan()
        with d.Index(self.db) as idx:rows=idx.records()
        rows[0]["nonphoto"]=.99
        self.assertEqual(len(d.rank(rows,"Laptop 16:9",dedup=False)),2)
        self.assertEqual(len(d.rank(rows,"Laptop 16:9",include_nonphotos=True,dedup=False)),3)
    def test_exact_duplicates(self):
        self.scan()
        with d.Index(self.db) as idx:rows=idx.records()
        copy=dict(rows[0]);copy["id"]="duplicate"
        ranked=d.rank([rows[0],copy],"Laptop 16:9")
        self.assertEqual(len(ranked),1)
if __name__=="__main__":unittest.main()
