import pymupdf, sys
doc = pymupdf.open(sys.argv[1])
pages = [int(x) for x in sys.argv[2:]]
for pno in pages:
    page = doc[pno-1]
    print(f"=== page {pno} (size {page.rect.width:.1f} x {page.rect.height:.1f}) ===")
    d = page.get_text("dict")
    for b in d["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                t = s["text"].strip()
                if not t:
                    continue
                hx = "#%06X" % s["color"]
                bb = s["bbox"]
                print(f"  {hx} [{bb[0]:.1f},{bb[1]:.1f},{bb[2]:.1f},{bb[3]:.1f}] bold={bool(s['flags']&16)} {t!r}")
