import sys, pymupdf
doc = pymupdf.open(sys.argv[1])
pg = doc[0]
H = pg.rect.height
# finding bbox ~30,1570,140,1595 (design coords, y down from top; page height scaling)
box = pymupdf.Rect(20, 1550, 170, 1615)
# scale: design.py uses 2x? print page height
print("page rect", pg.rect)
for d in pg.get_drawings():
    r = d["rect"]
    if r.intersects(box):
        print("fill=", d.get("fill"), "stroke=", d.get("color"), "rect=", [round(v,1) for v in r], "type=", d.get("type"))
