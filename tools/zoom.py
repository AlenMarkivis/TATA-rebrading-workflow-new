"""Source | output crop of one area, for QA and the builder: one small image instead of full pages.

  python -P -E tools/zoom.py jobs/<slug> <out.pdf> <page> <x0> <y0> <x1> <y1> [--scale 3]   -> 05-qa/zoom-p<page>-<x0>-<y0>.png
Coordinates in page points, y down (as in text.md / QA findings).
"""
import pathlib, sys
import pymupdf

a = sys.argv[1:]
job, out, page = pathlib.Path(a[0]), a[1], int(a[2])
r = pymupdf.Rect(*map(float, a[3:7]))
k = float(a[a.index('--scale') + 1]) if '--scale' in a else 3
src, doc = pymupdf.open(job / '00-source/source.pdf'), pymupdf.open(out)
sheet = pymupdf.open(); pg = sheet.new_page(width=2 * r.width + 6, height=r.height)
pg.show_pdf_page(pymupdf.Rect(0, 0, r.width, r.height), src, page - 1, clip=r)
pg.show_pdf_page(pymupdf.Rect(r.width + 6, 0, 2 * r.width + 6, r.height), doc, page - 1, clip=r)
d = job / '05-qa'; d.mkdir(exist_ok=True)
f = d / f'zoom-p{page}-{int(r.x0)}-{int(r.y0)}.png'
pg.get_pixmap(dpi=int(72 * k)).save(f)
print(f)
