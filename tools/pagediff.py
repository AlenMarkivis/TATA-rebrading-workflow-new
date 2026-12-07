"""Page-by-page picture difference between two PDFs: how far a build is from its target.
Usage: python -P -E tools/pagediff.py <a.pdf> <b.pdf> [out.json]
Prints one line per differing page with the largest changed areas (x y w h as page fractions, mean colour a -> b).
score = mean changed share over all pages, in percent (0 = same pictures). Used by `job.mjs learn` and `regress`."""
import sys, json
import numpy as np, pymupdf

DPI, THR = 40, 24   # shortcut: 40 dpi sees objects, not hairlines; raise it if a thin-rule regression slips through


def shot(page):
    p = page.get_pixmap(dpi=DPI, alpha=False)
    return np.frombuffer(p.samples, np.uint8).reshape(p.height, p.width, 3).astype(int)


def regions(a, c, m):
    out, bands, st = [], [], None
    for y, v in enumerate(list(m.any(1)) + [False]):   # horizontal bands of changed rows, gaps under 6 px joined
        if v and st is None: st = y
        if not v and st is not None:
            if bands and st - bands[-1][1] < 6: bands[-1][1] = y
            else: bands.append([st, y])
            st = None
    H, W = m.shape
    for y0, y1 in bands:
        cols = np.where(m[y0:y1].any(0))[0]; x0, x1 = cols[0], cols[-1] + 1
        if (x1 - x0) * (y1 - y0) < 0.0008 * W * H: continue
        mm = m[y0:y1, x0:x1]; hx = lambda v: '#%02X%02X%02X' % tuple(v[mm].mean(0).round().astype(int))
        out.append(dict(x=round(float(x0) / W, 2), y=round(y0 / H, 2), w=round(float(x1 - x0) / W, 2), h=round((y1 - y0) / H, 2),
                        a=hx(a[y0:y1, x0:x1]), b=hx(c[y0:y1, x0:x1])))
    return sorted(out, key=lambda r: -r['w'] * r['h'])[:6]


def diff(fa, fb):
    A, B = pymupdf.open(fa), pymupdf.open(fb); pages = []
    for i in range(max(len(A), len(B))):
        if i >= len(A) or i >= len(B): pages.append(dict(page=i + 1, changed=100.0, note='page missing in one file', regions=[])); continue
        a, c = shot(A[i]), shot(B[i])
        if a.shape != c.shape: pages.append(dict(page=i + 1, changed=100.0, note='page size differs', regions=[])); continue
        m = np.abs(a - c).max(2) > THR
        wa, wb = sorted(w[4] for w in A[i].get_text('words')), sorted(w[4] for w in B[i].get_text('words'))
        pages.append(dict(page=i + 1, changed=round(float(m.mean()) * 100, 2), text_same=wa == wb, regions=regions(a, c, m) if m.any() else []))
    return dict(a=fa, b=fb, score=round(sum(p['changed'] for p in pages) / max(1, len(pages)), 2), pages=pages)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1] == '--selftest':   # a page against itself is 0; against a page with a new box it is not
        d = pymupdf.open(); d.new_page(); d.save(sys.argv[2] + '/a.pdf'); d[0].draw_rect((100, 100, 300, 300), fill=(0.5, 0.5, 0.5)); d.save(sys.argv[2] + '/b.pdf')
        assert diff(sys.argv[2] + '/a.pdf', sys.argv[2] + '/a.pdf')['score'] == 0
        r = diff(sys.argv[2] + '/a.pdf', sys.argv[2] + '/b.pdf'); assert r['score'] > 5 and r['pages'][0]['regions'][0]['b'].startswith('#7'), r   # grey box, edges softened by the render
        print('pagediff selftest ok'); sys.exit(0)
    r = diff(sys.argv[1], sys.argv[2])
    if len(sys.argv) > 3: json.dump(r, open(sys.argv[3], 'w', encoding='utf-8'), indent=1)
    print(f"score {r['score']} (mean % of each page that differs)")
    for p in r['pages']:
        if p['changed'] < 0.05 and p.get('text_same', True): continue
        print(f" p{p['page']}: {p['changed']}%{'' if p.get('text_same', True) else ' TEXT DIFFERS'} {p.get('note', '')}")
        for g in p['regions']: print(f"    x{g['x']} y{g['y']} w{g['w']} h{g['h']}  {g['a']} -> {g['b']}")
