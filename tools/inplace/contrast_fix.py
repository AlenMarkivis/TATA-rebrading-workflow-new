"""Last text pass: every text span that is below WCAG AA on its FINAL background (after recolour and design.py) is
redrawn in white or Royal, whichever reads better (user 2026-12-04: dc p3 table and p4 map labels unreadable). Text
colours are first chosen during recolouring, before the design step changes backgrounds (a fade flattened into a
solid cell, a card made white), so only this pass can see the result. Only plain backgrounds are judged (a photo
under the text is left alone: its source contrast is kept, QA reports it). Same glyph positions, size and weight.

  python -P -E tools/inplace/contrast_fix.py <in.pdf> <out.pdf>
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
import numpy as np
import pymupdf
from recolor import background
from font_swap import glyph_font, foreign
from text_edit import band, fix_hyphens

CHOICES = {'#FFFFFF': (255, 255, 255), '#003080': (0, 48, 128)}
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
                if not len(patch) or lum(patch).std() > 0.12: continue   # photo / busy art under it: not ours to judge
                col = [(s['color'] >> k) & 255 for k in (16, 8, 0)]
                if '#%02X%02X%02X' % tuple(col) not in PALETTE: continue   # kept/Flagged colour: stays as in the source
                large = s['size'] >= 18 or (s['size'] >= 14 and (s['flags'] & 16 or 'bold' in s['font'].lower()))
                need = 3.0 if large else 4.5
                now = worst(col, patch)
                if now >= need: continue
                best = max(CHOICES, key=lambda h: worst(CHOICES[h], patch))
                if worst(CHOICES[best], patch) >= need: todo.append((s, best))
    if not todo: return 0
    for s, _ in todo: page.add_redact_annot(band(s['bbox'][0] - 0.2, s['bbox'][2] + 0.2, s), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    for s, h in todo:
        col = tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
        groups = []   # a ligature (ffi) comes as its first char plus zero-width chars: drawn together at its origin
        for c in s['chars']:
            if c['c'] in (chr(13), chr(10)): continue
            if groups and c['bbox'][2] - c['bbox'][0] < 0.01 and not c['c'].isspace(): groups[-1][1] += c['c']
            else: groups.append([c['origin'], c['c']])
        for origin, t in groups:   # each glyph at its own source origin (spaces too: text extraction needs them)
            ff, fname, _ = glyph_font(s, t[0])
            page.insert_text(origin, t, fontsize=s['size'], fontfile=ff, fontname='C' + fname[1:], color=col)
    return len(todo)


def main(src, dst):
    doc = pymupdf.open(src)
    bgs = background(doc)
    n = sum(fix_page(p, bgs[p.number]) for p in doc)
    doc.subset_fonts(); fix_hyphens(doc)
    doc.save(dst, garbage=3, deflate=True)
    print(f'contrast fix: {n} span(s) recoloured for AA -> {dst}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    assert abs(ratio(float(lum((255, 255, 255))), float(lum((0, 0, 0)))) - 21) < 0.01
    main(*sys.argv[1:3])
