"""Last text pass: every text span that is below WCAG AA on its FINAL background (after recolour and design.py) is
recoloured to white or Royal, whichever reads better (user 2026-12-04: dc p3 table and p4 map labels unreadable). Text
colours are first chosen during recolouring, before the design step changes backgrounds (a fade flattened into a
solid cell, a card made white), so only this pass can see the result. Only plain backgrounds are judged (a photo
under the text is left alone: its source contrast is kept, QA reports it). The text is not redrawn: each failing
span becomes a recolor.py region (page, bbox, its colour -> the new one), so only colour operators change and glyphs,
kerning and ligatures stay byte-identical (a redraw split kerned words, "T ata", and overprinted ligatures).

  python -P -E tools/inplace/contrast_fix.py <in.pdf> <out.pdf>
"""
import itertools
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


def fix_page(page, bg, pinned=(), hidden=lambda page, s: False, was=lambda page, s: None):
    arr = np.frombuffer(bg.samples, np.uint8).reshape(bg.height, bg.width, bg.n)[..., :3]
    todo, blocks = [], []
    for b in page.get_text('rawdict')['blocks']:
        seen = []   # (span, patch, need, new colour or None, line x0): every span of the block that was judged
        blocks.append(seen)
        for l in b.get('lines', []):
            for s in l['spans']:
                chars = [c for c in s['chars'] if not c['c'].isspace()]
                if not chars or foreign(s) or not s["alpha"]: continue   # invisible (clipped in the source, font_swap hidden_runs): nothing to read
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
                # a colour the user pinned for this area (colour-map region from the answers file; sbcaas p3 map labels
                # carry the legend's Azure over bright map dots, as in the source) is a decision, not an AA miss
                o = s['origin']
                if any(r.get('page') == page.number + 1 and pymupdf.Rect(r['bbox']).contains(pymupdf.Point(o))
                       and '#%02X%02X%02X' % tuple(col) in {v.upper() for k in ('text', 'text_dark') for v in r.get(k, {}).values()}
                       for r in pinned): continue
                # ...and on a kept off-palette background (evolving 2026-12-07: white callouts on orange #FF8536 panels the
                # user kept became Royal, an unapproved pair): the text keeps the source's pairing
                med = np.median(patch, axis=0); hue = colorsys.rgb_to_hsv(*(med / 255))[0]
                if med.max() - med.min() > 60 and not 0.42 <= hue <= 0.72: continue
                large = s['size'] >= 18 or (s['size'] >= 14 and (s['flags'] & 16 or 'bold' in s['font'].lower()))
                need = 3.0 if large else 4.5
                now = worst(col, patch)
                if now >= need: seen.append((s, patch, need, None, l['bbox'][0])); continue
                # text the source hid (white on white: a template's placeholder, boost p3 2026-12-08 'www.reallygreatsite.com')
                # stays hidden: making it readable would add content the reader never saw
                if now < 1.3 and hidden(page, s): continue
                # no worse than the source at the same spot (hybrid-wan p1 2026-12-10: a white stat label on the pale sky of
                # a photo became Royal while the next line stayed white): the source's own pairing, as the contrast gate judges
                src = was(page, s)
                if src is not None and now >= 0.97 * src: seen.append((s, patch, need, None, l['bbox'][0])); continue
                best = max(CHOICES, key=lambda h: worst(CHOICES[h], patch))
                # an accent blue (Cobalt/Azure: heading, label, link) on a dark band stays an accent when Azure reads:
                # white made Prometheus headings and links look like body text (QA 2026-12-04)
                if '#%02X%02X%02X' % tuple(col) in ('#144CA7', '#00AAFF') and best == '#FFFFFF' and worst(AZURE, patch) >= need: best = '#00AAFF'
                seen.append((s, patch, need, best if worst(CHOICES.get(best, AZURE), patch) >= need else None, l['bbox'][0]))
    # a label whose lines are separate text blocks (hybrid-wan p1 2026-12-10: '1 voice ticket in 2.5' / 'years of usage'
    # came out Royal / White) is one paragraph too: blocks with a line of the same colour and size stacked right under
    # another (x overlap, gap under 0.8 of the size) are judged together
    def stacked(a, c):
        sa, sc = a[0], c[0]
        if sa['color'] != sc['color'] or round(sa['size']) != round(sc['size']): return False
        if min(sa['bbox'][2], sc['bbox'][2]) <= max(sa['bbox'][0], sc['bbox'][0]): return False
        gap = max(sa['bbox'][1], sc['bbox'][1]) - min(sa['bbox'][3], sc['bbox'][3])
        return gap < 0.8 * sa['size']
    root = list(range(len(blocks)))
    def find(i):
        while root[i] != i: i = root[i]
        return i
    for i, j in itertools.combinations(range(len(blocks)), 2):
        if any(stacked(a, c) for a in blocks[i] for c in blocks[j]): root[find(j)] = find(i)
    merged = {}
    for i, sb in enumerate(blocks): merged.setdefault(find(i), []).extend(sb)
    for seen in merged.values():
        # one paragraph, one colour (automakers p3 2026-12-09: white intro on a band that fades paler came out lines 1-2
        # White, lines 3-4 Royal). Where spans of one source colour and size in a block got different answers, all take
        # the colour that reads on every line (the source colour, White or Royal); where none does, the source colour
        # stays on all of them, as the source had it
        groups = {}
        for e in seen: groups.setdefault((e[0]['color'], round(e[0]['size'])), []).append(e)
        for (c0, _), es in groups.items():
            # only on one background that fades (line-to-line steps under 0.25 in luminance): lines on two separate
            # panels keep their own answers
            med = [float(np.median(lum(e[1]))) for e in es]
            if len({e[3] for e in es}) > 1 and max(abs(p - q) for p, q in zip(med, med[1:])) < 0.25:
                cands = {'#%06X' % c0: [(c0 >> k) & 255 for k in (16, 8, 0)], **CHOICES}
                fit = lambda h: min(worst(cands[h], e[1]) / e[2] for e in es)
                one = max(cands, key=fit)
                if fit(one) < 1: one = '#%06X' % c0
                es = [(e[0], e[1], e[2], None if one == '#%06X' % c0 else one, e[4]) for e in es]
            todo += [(e[0], e[3], e[4]) for e in es if e[3]]
    # a region per span: its own colour -> the new one, for text shown in its box (a text op starts on its left edge; a hair inside elsewhere, so neighbours stay)
    # from the line's left edge: a mid-line span is often shown by a text op that starts at the line start (prometheus
    # p7 "Cortex:"); only this colour is mapped, so the rest of the line keeps its own
    return [dict(page=page.number + 1, bbox=[min(s['bbox'][0], x0) - 0.5, s['bbox'][1] + 0.2, s['bbox'][2] - 0.2, s['bbox'][3] - 0.2],
                 text={'#%06X' % s['color']: h}, text_dark={'#%06X' % s['color']: h}) for s, h, x0 in todo]


def main(src, dst):
    doc = pymupdf.open(src)
    bgs = background(doc)
    cm = os.path.join(os.path.dirname(os.path.abspath(src)), 'colour-map.json')   # the job's map, beside the build
    pinned = [r for r in json.load(open(cm, encoding='utf-8')).get('regions', []) if r.get('pinned')] if os.path.isfile(cm) else []
    source = os.path.join(os.path.dirname(os.path.abspath(src)), '..', '00-source', 'source.pdf'); S = {}

    def source_span(page, s):
        """(colour, background patch) of the same text at the same place in the source, or None."""
        if not os.path.isfile(source): return None
        if not S: S['doc'] = pymupdf.open(source); S['bg'] = background(S['doc'])
        if page.number >= len(S['doc']): return None
        arr = np.frombuffer(S['bg'][page.number].samples, np.uint8).reshape(S['bg'][page.number].height, S['bg'][page.number].width, S['bg'][page.number].n)[..., :3]
        text = ''.join(c['c'] for c in s['chars']).strip()
        for b in S['doc'][page.number].get_text('dict')['blocks']:
            for l in b.get('lines', []):
                for o in l['spans']:
                    if o['text'].strip() != text or abs(o['origin'][0] - s['origin'][0]) > 3 or abs(o['origin'][1] - s['origin'][1]) > 3: continue
                    x0, y0, x1, y1 = (int(round(v)) for v in o['bbox'])
                    patch = arr[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3)
                    return (np.array([(o['color'] >> k) & 255 for k in (16, 8, 0)]), patch) if len(patch) else None
        return None

    def hidden(page, s):
        f = source_span(page, s)
        return bool(f) and ratio(float(lum(f[0])), float(np.median(lum(f[1])))) < 1.3

    def was(page, s):
        f = source_span(page, s)
        return worst(f[0], f[1]) if f else None
    regions = [r for p in doc for r in fix_page(p, bgs[p.number], pinned, hidden, was)]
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
