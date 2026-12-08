"""Last text pass: every text span that is below WCAG AA on its FINAL background (after recolour and design.py) is
recoloured to white or Royal, whichever reads better (user 2026-12-04: dc p3 table and p4 map labels unreadable). Text
colours are first chosen during recolouring, before the design step changes backgrounds (a fade flattened into a
solid cell, a card made white), so only this pass can see the result. Only plain backgrounds are judged (a photo
under the text is left alone: its source contrast is kept, QA reports it). The text is not redrawn: each failing
span becomes a recolor.py region (page, bbox, its colour -> the new one), so only colour operators change and glyphs,
kerning and ligatures stay byte-identical (a redraw split kerned words, "T ata", and overprinted ligatures).

  python -P -E tools/inplace/contrast_fix.py <in.pdf> <out.pdf>
"""
import colorsys, json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
import numpy as np
import pymupdf
import recolor
from recolor import background
from font_swap import foreign

CHOICES = {'#FFFFFF': (255, 255, 255), '#003080': (0, 48, 128)}
AZURE = (0, 170, 255)
PALETTE = {'#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF'}


def lum(rgb):
    c = np.asarray(rgb, dtype=float) / 255
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722])


def ratio(a, b): return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def worst(col, patch):
    """Contrast of a colour against the worst part (5 %) of the background under the text."""
    lb = lum(patch); lc = float(lum(col))
    return min(ratio(lc, float(np.percentile(lb, 5))), ratio(lc, float(np.percentile(lb, 95))))


def fix_page(page, bg):
    arr = np.frombuffer(bg.samples, np.uint8).reshape(bg.height, bg.width, bg.n)[..., :3]
    todo = []
    for b in page.get_text('rawdict')['blocks']:
        for l in b.get('lines', []):
            for s in l['spans']:
                chars = [c for c in s['chars'] if not c['c'].isspace()]
                if not chars or foreign(s): continue
                x0, y0, x1, y1 = (int(round(v)) for v in s['bbox'])
                patch = arr[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3)
                # photo / busy art under it: not ours to judge. Busy = over 25 % of the pixels away from the median: a
                # spread test skipped small text on a plain bubble with an icon edge in its box (voice-apis p10 2026-12-07)
                if not len(patch): continue
                lp = lum(patch)
                busy = (np.abs(lp - np.median(lp)) > 0.15).mean() > 0.25
                # two light tones (or two dark ones) are not a photo: the same text colour reads on both, so the span is
                # judged on its worst part (NBFC p7 2026-12-08: Grey on white + pale blue, 3.9:1, skipped as busy and
                # left for a builder round every run)
                if busy and not (np.percentile(lp, 5) > 0.55 or np.percentile(lp, 95) < 0.2): continue
                if not busy: patch = patch[np.abs(lp - np.median(lp)) <= 0.15]   # judge the plain background, not the icon edge
                col = [(s['color'] >> k) & 255 for k in (16, 8, 0)]
                if '#%02X%02X%02X' % tuple(col) not in PALETTE: continue   # kept/Flagged colour: stays as in the source
                # ...and on a kept off-palette background (evolving 2026-12-07: white callouts on orange #FF8536 panels the
                # user kept became Royal, an unapproved pair): the text keeps the source's pairing
                med = np.median(patch, axis=0); hue = colorsys.rgb_to_hsv(*(med / 255))[0]
                if med.max() - med.min() > 60 and not 0.42 <= hue <= 0.72: continue
                large = s['size'] >= 18 or (s['size'] >= 14 and (s['flags'] & 16 or 'bold' in s['font'].lower()))
                need = 3.0 if large else 4.5
                now = worst(col, patch)
                if now >= need: continue
                best = max(CHOICES, key=lambda h: worst(CHOICES[h], patch))
                # an accent blue (Cobalt/Azure: heading, label, link) on a dark band stays an accent when Azure reads:
                # white made Prometheus headings and links look like body text (QA 2026-12-04)
                if '#%02X%02X%02X' % tuple(col) in ('#144CA7', '#00AAFF') and best == '#FFFFFF' and worst(AZURE, patch) >= need: best = '#00AAFF'
                if worst(CHOICES.get(best, AZURE), patch) >= need: todo.append((s, best, l['bbox'][0]))
    # a region per span: its own colour -> the new one, for text shown in its box (a text op starts on its left edge; a hair inside elsewhere, so neighbours stay)
    # from the line's left edge: a mid-line span is often shown by a text op that starts at the line start (prometheus
    # p7 "Cortex:"); only this colour is mapped, so the rest of the line keeps its own
    return [dict(page=page.number + 1, bbox=[min(s['bbox'][0], x0) - 0.5, s['bbox'][1] + 0.2, s['bbox'][2] - 0.2, s['bbox'][3] - 0.2],
                 text={'#%06X' % s['color']: h}, text_dark={'#%06X' % s['color']: h}) for s, h, x0 in todo]


def main(src, dst):
    doc = pymupdf.open(src)
    bgs = background(doc)
    regions = [r for p in doc for r in fix_page(p, bgs[p.number])]
    doc.close()
    if not regions:
        pymupdf.open(src).save(dst, garbage=3, deflate=True)
    else:
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as t:
            json.dump({'tolerance': 2, 'regions': regions}, t)
        try: recolor.main(src, dst, t.name)
        finally: os.unlink(t.name)
    print(f'contrast fix: {len(regions)} span(s) recoloured for AA -> {dst}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    assert abs(ratio(float(lum((255, 255, 255))), float(lum((0, 0, 0)))) - 21) < 0.01
    main(*sys.argv[1:3])
