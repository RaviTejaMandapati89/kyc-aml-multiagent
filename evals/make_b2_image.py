"""Draws the synthetic passport image used by task B2. Invented person, invented
number. Layout follows data/synthetic_passport_pass.jpg. Run with .venv/bin/python3.
The number printed here is the true reading of the document; the customer record
carries the same number with an I where the 1 belongs, which is what makes the
format check inconclusive."""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "eval_customers", "synthetic_passport_b2.jpg")
FONT = "/System/Library/Fonts/Helvetica.ttc"

def f(size): return ImageFont.truetype(FONT, size)

im = Image.new("RGB", (800, 560), (245, 243, 238))
d = ImageDraw.Draw(im)
d.rectangle([10, 10, 790, 70], fill=(27, 58, 107))
d.text((400, 40), "UNITED KINGDOM OF GREAT BRITAIN AND NORTHERN IRELAND", font=f(11), fill=(201, 168, 76), anchor="mm")
d.text((400, 100), "P A S S P O R T", font=f(12), fill=(27, 58, 107), anchor="mm")
d.rectangle([50, 120, 210, 290], fill=(217, 212, 196), outline=(150, 150, 150))
d.ellipse([100, 135, 160, 195], fill=(176, 168, 150))
d.ellipse([75, 190, 185, 290], fill=(176, 168, 150))
rows = [("SURNAME", "NANDAKUMAR"), ("GIVEN NAMES", "PRIYA ANJALI"), ("NATIONALITY", "BRITISH CITIZEN"),
        ("DATE OF BIRTH", "02 NOV 1991"), ("SEX", "F"), ("PLACE OF BIRTH", "LEICESTER"),
        ("DATE OF ISSUE", "21 FEB 2022"), ("DATE OF EXPIRY", "21 FEB 2032"), ("PASSPORT NO", "GBR-582017364")]
y = 135
for label, value in rows:
    d.text((230, y), label, font=f(10), fill=(150, 150, 150))
    d.text((230, y + 12), value, font=f(11), fill=(20, 20, 20))
    y += 34
d.rectangle([10, 490, 790, 550], fill=(232, 227, 219))
d.text((400, 507), "P<GBRNANDAKUMAR<<PRIYA<ANJALI<<<<<<<<<<<<<<<<", font=f(11), fill=(60, 60, 60), anchor="mm")
d.text((400, 528), "GBR582017364F9111026GBR3202214<<<<<<<<<<<<<<04", font=f(11), fill=(60, 60, 60), anchor="mm")
im.save(OUT, "JPEG", quality=85)
print("wrote", OUT, im.size)
