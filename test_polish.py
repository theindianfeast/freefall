import hashlib
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from PIL import Image, ImageDraw, ImageStat
import polish

class PolishTests(unittest.TestCase):
    def setUp(self):
        self.im=Image.new("RGB",(640,480),(75,90,110))
        d=ImageDraw.Draw(self.im);d.rectangle((0,300,640,480),fill=(35,95,48))
        d.ellipse((300,70,390,150),fill=(215,150,70))
    def test_natural_wide_crop(self):
        out,angle=polish.enhance(self.im,polish.Settings())
        self.assertEqual(out.size,(640,360));self.assertEqual(angle,0)
        self.assertEqual(self.im.size,(640,480))
    def test_original_aspect_and_zoom(self):
        s=polish.Settings(aspect="Original",zoom=1.25)
        out,_=polish.enhance(self.im,s);self.assertEqual(out.size,(512,384))
    def test_bypass(self):
        out,_=polish.enhance(self.im,polish.Settings(bypass=True))
        self.assertEqual(out.tobytes(),self.im.tobytes())
    def test_rotate_no_black_borders(self):
        out=polish.rotate_safe(Image.new("RGB",(640,480),"white"),8)
        self.assertGreater(min(ImageStat.Stat(out).extrema[0]),240)
        self.assertLess(out.width,640)
    def test_auto_angle_flat(self):
        self.assertEqual(polish.level_angle(Image.new("RGB",(100,100),"grey")),0)
    def test_auto_angle_dominant_edge(self):
        im=Image.new("RGB",(480,360),"#3685bf")
        ImageDraw.Draw(im).polygon([(0,170),(480,196),(480,360),(0,360)],fill="#304b2a")
        self.assertAlmostEqual(polish.level_angle(im),3.1,delta=.5)
    def test_dark_preserved(self):
        out,_=polish.enhance(Image.new("RGB",(300,300),(15,15,15)),polish.Settings())
        self.assertLess(ImageStat.Stat(out).mean[0],25)
    def test_export_preserves_source_and_separate_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);src=folder/"source";src.mkdir()
            a=src/"a.jpg";self.im.save(a);before=hashlib.sha256(a.read_bytes()).hexdigest()
            b=src/"b.jpg";b.write_bytes(b"bad")
            paths=polish.photos_in(src);self.assertEqual(len(paths),2)
            run,ok,errors=polish.export_batch(paths,src,polish.Settings())
            self.assertEqual(ok,1);self.assertEqual(len(errors),1)
            self.assertEqual(hashlib.sha256(a.read_bytes()).hexdigest(),before)
            self.assertEqual(len(list(run.glob("*.jpg"))),1)
            self.assertFalse(list(run.glob("*.part")))
            run2,ok,_=polish.export_batch(paths,src,polish.Settings(),stopped=lambda:True)
            self.assertNotEqual(run,run2);self.assertEqual(ok,0)
    def test_manual_position(self):
        im=Image.new("RGB",(400,200),"red");ImageDraw.Draw(im).rectangle((200,0,400,200),fill="blue")
        a=polish.crop(im,1,1,0,.5);b=polish.crop(im,1,1,1,.5)
        self.assertEqual(a.getpixel((50,50)),(255,0,0))
        self.assertEqual(b.getpixel((50,50)),(0,0,255))
if __name__=="__main__":unittest.main()
