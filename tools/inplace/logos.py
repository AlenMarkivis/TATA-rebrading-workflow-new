"""Old izo / izo+ and vayu sub-brand logos (rules/decisions.md 2026-12-03 / 2026-12-04: remove them; the product name
in the text carries it).

  python -P -E tools/inplace/logos.py find <source.pdf>        -> JSON [[page, [x0,y0,x1,y1], "image"|"vector", score]]

A candidate is an image, or a cluster of vector paths, of logo size (0.2-5 % of the page, wider than tall). Its ink
(pixels that differ from the region's background) is compared with the reference logos in reference/izo-logos/*.png
(same comparison, so colour does not matter: a recoloured logo is still found). Removal is in design.py
("remove_logo"): the image or the paths themselves leave the page; nothing is painted over them.
"""
import glob, json, pathlib, sys
import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[2]
SIZE = (24, 72)   # rows, cols of the compared ink mask
DPI = 150
THRESHOLD = 0.6   # IoU of the masks; measured on the test PDFs: izo logos 0.88-1.0, all other small art <= 0.34


def ink(rgb):
    """Bool mask of the logo's ink, cropped to it and resized to SIZE."""
    # logo ink = strongly coloured pixels (izo teal); photos, washes and textures behind a logo are greyish or pale.
    # Run on the SOURCE (before recolouring) so the logo still has its own colour.
    c = rgb.astype(int)
    m = c.max(axis=2) - c.min(axis=2) > 70
    m[m.mean(axis=1) > 0.9] = False          # a band edge running through the box (dc p4: the footer band) is not ink
    if m.sum() < 30: return None
    ys, xs = np.where(m)
    m = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    yi = (np.arange(SIZE[0]) * m.shape[0] / SIZE[0]).astype(int)
    xi = (np.arange(SIZE[1]) * m.shape[1] / SIZE[1]).astype(int)
    return m[yi][:, xi]


def pixels(page, rect, dpi=150):
    pix = page.get_pixmap(clip=rect, dpi=dpi, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)


def references():
    out = []
    for f in sorted(glob.glob(str(ROOT / 'reference/*-logos/*.png'))):
        pix = pymupdf.Pixmap(f)
        if pix.alpha: pix = pymupdf.Pixmap(pix, 0)
        m = ink(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3])
        if m is not None: out.append(m)
    return out


def score(a, b): return float((a & b).sum() / max(1, (a | b).sum()))


def candidates(page):
    area = page.rect.get_area()
    ok = lambda r: 0.002 * area <= r.get_area() <= 0.05 * area and 1.5 <= r.width / max(r.height, 1) <= 6
    for img in page.get_images(full=True):
        for r in page.get_image_rects(img[0]):
            if ok(r): yield 'image', r
    # vector clusters: paths with one fill colour, close together (a logo is drawn as a few glyph outlines)
    groups = []
    for d in page.get_drawings():
        r, c = d['rect'], d.get('fill')
        if not c or r.get_area() > 0.05 * area: continue
        for g in groups:
            if g['fill'] == c and (g['rect'] + (-12, -12, 12, 12)).intersects(r): g['rect'] |= r; g['n'] += 1; break
        else: groups.append(dict(fill=c, rect=pymupdf.Rect(r), n=1))
    for g in groups:
        if g['n'] >= 3 and ok(g['rect']): yield 'vector', g['rect']


def find(pdf):
    refs, out = references(), []
    for page in pymupdf.open(pdf):
        cands, full = list(candidates(page)), None
        for kind, r in cands:
            if full is None: full = pixels(page, page.rect, DPI)   # one render per page, cropped per candidate
            k = DPI / 72; c = (r + (-2, -2, 2, 2)) & page.rect
            m = ink(full[int(c.y0 * k):int(c.y1 * k) + 1, int(c.x0 * k):int(c.x1 * k) + 1])
            s = max((score(m, ref) for ref in refs), default=0) if m is not None else 0
            if s >= THRESHOLD: out.append([page.number + 1, [round(v, 1) for v in r], kind, round(s, 2)])
    return out


def lockups(pdf):
    """An old logo that shares one image with the TATA COMMUNICATIONS wordmark (LOTI p3: wordmark above "vayu | Cloud"):
    the image's opaque rows split into bands; when one band matches a reference logo and another doesn't, the
    non-matching rows are kept -> {"WxH": [y0, y1]} for design.json image_keep_rows."""
    refs, out, doc = references(), {}, pymupdf.open(pdf)
    seen = {}
    for page in doc:
        for img in page.get_images(full=True):
            seen.setdefault(f'{img[2]}x{img[3]}', set()).add(img[0])
    for key, xrefs in seen.items():
        if len(xrefs) != 1: continue                       # image_keep_rows addresses an image by size: must be unique
        x = next(iter(xrefs)); sm = doc.xref_get_key(x, 'SMask')
        if sm[0] != 'xref': continue                       # keep_rows hides rows through the SMask
        pix = pymupdf.Pixmap(doc, x)
        if pix.alpha: pix = pymupdf.Pixmap(pix, 0)
        if pix.n != 3: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
        m = pymupdf.Pixmap(doc, int(sm[1].split()[0]))
        alpha = np.frombuffer(m.samples, np.uint8).reshape(m.height, m.width)
        if alpha.shape != rgb.shape[:2]:   # mask at another resolution (kotak p4: 2x): sample it at the image's pixels
            alpha = alpha[(np.arange(rgb.shape[0]) * alpha.shape[0] // rgb.shape[0])][:, (np.arange(rgb.shape[1]) * alpha.shape[1] // rgb.shape[1])]
        on = rgb.astype(float) * (alpha[..., None] / 255) + 255 * (1 - alpha[..., None] / 255)   # over white
        rows = (alpha > 32).any(axis=1)
        bands, y = [], 0
        while y < len(rows):
            if rows[y]:
                y0 = y
                while y < len(rows) and rows[y]: y += 1
                bands.append((y0, y))
            y += 1
        if len(bands) < 2: continue
        hit = []
        for y0, y1 in bands:
            b = ink(on[y0:y1].astype(np.uint8))
            hit.append(b is not None and max((score(b, r) for r in refs), default=0) >= THRESHOLD)
        keep = [b for b, h in zip(bands, hit) if not h]
        if any(hit) and keep: out[key] = [min(b[0] for b in keep), max(b[1] for b in keep)]
    return out


if __name__ == '__main__':
    refs = references()
    assert refs, 'no reference logos in reference/*-logos/'
    print(json.dumps(find(sys.argv[2])))
