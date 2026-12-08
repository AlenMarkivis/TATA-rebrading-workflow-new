import fitz
from PIL import Image
base = r"D:/TATA Rebrand Workflow/jobs/boost-your-brand-with-whatsapp-business-platform"
doc = fitz.open(base + "/00-source/source.pdf")
for pno in (3, 6):
    pg = doc[pno]
    im = Image.open(base + "/02-inplace/qa/sheet-p%02d.png" % (pno + 1))
    sx = im.size[0] / pg.rect.width
    sy = im.size[1] / pg.rect.height
    print("=== page", pno + 1, "ptsize", [round(pg.rect.width, 1), round(pg.rect.height, 1)],
          "sheet", im.size, "scale", round(sx, 3), round(sy, 3))
    d = pg.get_text("dict")
    for b in d["blocks"]:
        if "lines" not in b:
            continue
        for l in b["lines"]:
            for s in l["spans"]:
                t = s["text"].strip()
                if not t:
                    continue
                up = t.upper()
                if any(k in up for k in ["COUNTRY", "DOWNLOAD", "BUSINESS PLATFORM", "CONSUMER", "BUSINESS APP"]):
                    bb = s["bbox"]
                    print("  #%06X" % s["color"], "pt", [round(x, 1) for x in bb],
                          "sheet", [round(bb[0]*sx), round(bb[1]*sy), round(bb[2]*sx), round(bb[3]*sy)], repr(t))
