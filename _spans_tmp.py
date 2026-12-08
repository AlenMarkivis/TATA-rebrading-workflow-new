import pymupdf, sys
doc = pymupdf.open(sys.argv[1])
pg = doc[1]  # page 2
areas = {
 "Q1 bold para": (44,126,600,170),
 "Q2 bullets":   (40,315,600,465),
 "Q3 48 countries": (28,460,600,478),
}
for name,(x0,y0,x1,y1) in areas.items():
    print("==",name)
    d = pg.get_text("dict", clip=pymupdf.Rect(x0,y0,x1,y1))
    for b in d["blocks"]:
        for l in b.get("lines",[]):
            for s in l["spans"]:
                c=s["color"]; hexc="#%06X"%c
                print("  %s flags=%s font=%r '%s'"%(hexc,s['flags'],s['font'],s['text'][:45]))
