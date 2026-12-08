import fitz, sys, collections
doc=fitz.open(sys.argv[1])
for pno in [int(x) for x in sys.argv[2:]]:
    pg=doc[pno-1]
    c=collections.Counter()
    boxes={}
    for d in pg.get_drawings():
        for key in ("fill","color"):
            col=d.get(key)
            if col:
                h="#%02X%02X%02X"%tuple(int(round(v*255)) for v in col)
                c[h]+=1
                r=d["rect"]
                if h not in boxes:
                    boxes[h]=[r.x0,r.y0,r.x1,r.y1]
                else:
                    b=boxes[h]
                    b[0]=min(b[0],r.x0);b[1]=min(b[1],r.y0);b[2]=max(b[2],r.x1);b[3]=max(b[3],r.y1)
    print("=== page",pno,"H=",pg.rect.height)
    for h,n in c.most_common(40):
        b=boxes[h]
        print(h,n,"[%d,%d,%d,%d]"%(b[0],b[1],b[2],b[3]))
doc.close()
