import sys, fitz
doc = fitz.open(sys.argv[1])
pages = [int(x)-1 for x in sys.argv[2:]]
for pi in pages:
    p = doc[pi]
    print(f"=== page {pi+1} size {p.rect}")
    print("-- images --")
    for img in p.get_images(full=True):
        xref = img[0]
        bbox = p.get_image_bbox(img)
        print(f"  xref {xref} {img[2]}x{img[3]} bpc{img[4]} cs={img[5]} bbox={bbox}")
    print("-- drawings (fills) --")
    seen={}
    for d in p.get_drawings():
        f=d.get("fill")
        if f is None: continue
        r=d["rect"]
        area=r.width*r.height
        hexf="#%02X%02X%02X"%tuple(int(round(c*255)) for c in f)
        key=hexf
        seen.setdefault(key,[0,0])
        seen[key][0]+=1
        seen[key][1]=max(seen[key][1],area)
    for k,v in sorted(seen.items(),key=lambda x:-x[1][1]):
        print(f"  {k} count={v[0]} maxarea={v[1]:.0f}")
