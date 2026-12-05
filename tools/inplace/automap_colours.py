"""First colour map for one job, by role, without an agent (FINAL-PLAN step 4). Palette only: never sampled from
reference PDFs (CLAUDE.md 2026-12-03: Royal #003080, Cobalt #144CA7, Azure #00AAFF, Grey #717171, white).

  python -P -E tools/inplace/automap_colours.py jobs/<slug> [--force]
  -> 02-inplace/colour-map.json (kept if it exists, unless --force) + 01-analysis/colour-proposal.md

Text colours (spans): neutral greys/blacks -> Grey for body, Royal where the colour is mostly heading-size; blues and
teals -> Royal (dark) / Cobalt (mid); text on a dark background -> white (text_dark). Fill colours (the colours
recolor.py leaves unchanged): blue/teal family by lightness -> Royal / Cobalt / Azure / white (light panels).
Never mapped: black/white/greys in fills (masks, photos), the Tata wordmark blue (#3D85C6 family, "keep"), and any
other hue (orange, green, red...): those are Flagged colours for the advisor / user (legends can carry meaning).
"""
import colorsys, json, pathlib, re, subprocess, sys
import pymupdf

ROYAL, COBALT, AZURE, GREY, WHITE = '#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF'
PALETTE = {ROYAL, COBALT, AZURE, GREY, WHITE}
WORDMARK = [(0x3D, 0x85, 0xC6)]  # Tata Communications logo blue: never recoloured
ROOT = pathlib.Path(__file__).resolve().parents[2]


def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def hls(h):
    r, g, b = (c / 255 for c in rgb(h))
    return colorsys.rgb_to_hls(r, g, b)  # hue 0-1, lightness 0-1, saturation 0-1


def family(h):
    """'neutral' | 'blue' (blues, navies, teals, cyans) | 'other' (a hue outside the brand family)."""
    hue, l, s = hls(h)
    r, g, b = rgb(h)
    if s < 0.18 or max(r, g, b) - min(r, g, b) < 28: return 'neutral'
    return 'blue' if 0.42 <= hue <= 0.72 else 'other'


def is_wordmark(h): return any(all(abs(a - b) <= 8 for a, b in zip(rgb(h), w)) for w in WORDMARK)


def text_colours(pdf):
    """{hex: {'chars': n, 'big': n (chars >= 13 pt or bold >= 11 pt)}} for live text."""
    out = {}
    for page in pymupdf.open(pdf):
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                for s in ln['spans']:
                    t = s['text'].strip()
                    if not t or s['alpha'] == 0: continue
                    h = '#%06X' % s['color']
                    d = out.setdefault(h, {'chars': 0, 'big': 0, 'mark': 0})
                    d['chars'] += len(t)
                    if re.fullmatch(r'(?:TATA\s*)?COMMUNICATIONS|TATA', t, re.I): d['mark'] += len(t)   # live-text wordmark
                    if s['size'] >= 13 or (s['size'] >= 11 and (s['flags'] & 16 or 'Bold' in s['font'])): d['big'] += len(t)
    return out


def fill_colours(pdf):
    """Colours recolor.py meets with an empty map, by use count (paths, strokes, shadings and text together)."""
    tmp = pathlib.Path(pdf).parent.parent / '01-analysis' / '_empty-map.json'
    tmp.write_text('{"tolerance": 6}')
    r = subprocess.run([sys.executable, '-P', '-E', str(ROOT / 'tools/inplace/recolor.py'), str(pdf), str(tmp.with_suffix('.pdf')), str(tmp)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    tmp.unlink(); tmp.with_suffix('.pdf').unlink(missing_ok=True)
    if r.returncode: raise SystemExit(f'recolor dry run failed: {r.stderr.strip()[-300:]}')
    line = next((l for l in r.stdout.splitlines() if 'left unchanged' in l), '')
    return {h: int(n) for h, n in re.findall(r'(#[0-9A-F]{6}) x(\d+)', line)}


def text_role(h, d):
    fam = family(h)
    # the wordmark blue keeps only on the wordmark itself; body text in it (Bajaj case study: 3738 chars) is a brand blue
    if fam == 'other' or is_wordmark(h) and d['chars'] - d.get('mark', 0) <= 20: return None
    l = hls(h)[1]
    if l > 0.85: return None                       # white-ish text: stays (it sits on a dark band)
    if fam == 'neutral': return ROYAL if d['big'] > d['chars'] / 2 and l < 0.3 else GREY
    return ROYAL if l < 0.3 else COBALT


def dark_role(h):
    # user 2026-12-05 (decisions.md): every text colour on a Royal/Cobalt band is White, accents, headings and links
    # included; hierarchy comes from size and weight. (Replaces the 2026-12-04 "accent stays Azure" proposal.)
    return WHITE


def quote_marks(pdf, pale):
    """Decorative pale quote marks (decisions.md 2026-12-05). A mark = a small filled shape with curves in one of
    `pale` (colours the fill map would turn white). -> (keep_boxes for marks that overlap text: they keep the source
    pale grey; {colour: AZURE} for a colour whose every use is a mark clear of text)."""
    boxes, uses = [], {}
    for page in pymupdf.open(pdf):
        lines = [pymupdf.Rect(ln['bbox']) for b in page.get_text('dict')['blocks'] for ln in b.get('lines', [])
                 if any(sp['text'].strip() for sp in ln['spans'])]
        for d in page.get_drawings():
            if not d.get('fill'): continue
            h = '#%02X%02X%02X' % tuple(round(c * 255) for c in d['fill'])
            if h not in pale: continue
            r = d['rect']
            mark = 6 <= r.width <= 90 and 6 <= r.height <= 90 and any(it[0] == 'c' for it in d['items'])
            over = mark and any((r & l).get_area() > 0.15 * l.get_area() for l in lines)
            u = uses.setdefault(h, {'mark': 0, 'over': 0, 'other': 0})
            u['over' if over else 'mark' if mark else 'other'] += 1
            if over: boxes.append([page.number + 1, [round(v, 1) for v in r + (-1, -1, 1, 1)]])
    # near-white shapes (#F6F6F6 pills and chips in the case-study template) are not marks: they stay on the white map
    azure = {h: AZURE for h, u in uses.items() if u['mark'] and not u['over'] and not u['other'] and hls(h)[1] < 0.94}
    return boxes, azure


def fill_role(h):
    # a pale grey panel (kotak p6 stat card #EDEDEE) is a light panel: white (decisions.md: no tints, no other greys)
    if family(h) == 'neutral' and hls(h)[1] > 0.9 and not is_wordmark(h): return WHITE
    if family(h) != 'blue' or is_wordmark(h): return None
    l = hls(h)[1]
    return ROYAL if l < 0.3 else COBALT if l < 0.55 else AZURE if l < 0.85 else WHITE


def body_regions(pdf, blues):
    """[{page, bbox, text: {blue: GREY}}] for lines set in one of `blues` at the body size (the most used text size
    by characters, +-0.5 pt), not bold, on a light background (dark-band text has its own text_dark map)."""
    import collections
    doc = pymupdf.open(pdf); sizes = collections.Counter(); lines = []
    for page in doc:
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                for sp in ln['spans']:
                    if sp['text'].strip(): sizes[round(sp['size'] * 2) / 2] += len(sp['text'].strip())
                lines.append((page, ln))
    if not sizes or not blues: return []
    body = sizes.most_common(1)[0][0]; out = []
    for page, ln in lines:
        ss = [sp for sp in ln['spans'] if sp['text'].strip()]
        hs = {'#%06X' % sp['color'] for sp in ss}
        if not ss or not hs <= blues or any(sp['flags'] & 16 or 'bold' in sp['font'].lower() for sp in ss): continue
        if any(abs(sp['size'] - body) > 0.5 for sp in ss): continue
        if re.search(r'www\.|https?://|@\w', ''.join(sp['text'] for sp in ss)) or any(pymupdf.Rect(l['from']).intersects(ln['bbox']) for l in page.get_links()):
            continue                                                            # a link stays Cobalt
        r = pymupdf.Rect(ln['bbox']); pix = page.get_pixmap(dpi=36, clip=r)
        if sum(pix.samples) / max(1, len(pix.samples)) < 160: continue        # on a dark band
        out.append({'page': page.number + 1, 'bbox': [round(v, 1) for v in r + (-1, -1, 1, 1)], 'bold': False, 'text': {h: GREY for h in hs}})
    return out


def heading_regions(pdf, greys):
    out = []
    if not greys: return out
    for page in pymupdf.open(pdf):
        for b in page.get_text('dict')['blocks']:
            ss = [sp for ln in b.get('lines', []) for sp in ln['spans'] if sp['text'].strip()]
            if not ss or not all(sp['flags'] & 16 or 'bold' in sp['font'].lower() for sp in ss): continue
            hs = {'#%06X' % sp['color'] for sp in ss}
            if not hs <= greys or sum(len(sp['text'].strip()) for sp in ss) < 12: continue   # a lone bold word is not a heading
            r = pymupdf.Rect(b['bbox']); pix = page.get_pixmap(dpi=36, clip=r)
            if sum(pix.samples) / max(1, len(pix.samples)) < 160: continue
            out.append({'page': page.number + 1, 'bbox': [round(v, 1) for v in r + (-1, -1, 1, 1)], 'bold': True, 'text': {h: ROYAL for h in hs}})
    return out


def wordmark_boxes(pdf):
    """The vector TATA COMMUNICATIONS wordmark: a row of >= 4 small glyph outlines (<= 16 pt tall, same top/bottom)
    in the wordmark blue, with the blue symbol just above it. -> ([[page, box]], wordmark-blue fills outside them):
    the boxes keep the colour (recolor keep_boxes), the rest of that blue is artwork (Bajaj p5 icons, p6 button)."""
    boxes, outside = [], {}
    for page in pymupdf.open(pdf):
        fs = [d for d in page.get_drawings() if d.get('fill') and is_wordmark('#%02X%02X%02X' % tuple(round(c * 255) for c in d['fill']))]
        rows = {}
        for d in fs:
            r = d['rect']
            if r.height <= 16: rows.setdefault((round(r.y0 / 2), round(r.y1 / 2)), []).append(r)
        mine = []
        for rs in rows.values():
            rs.sort(key=lambda r: r.x0); run = [rs[0]]
            for r in rs[1:] + [None]:
                if r is not None and r.x0 - run[-1].x1 <= 8: run.append(r); continue
                if len(run) >= 4:
                    b = pymupdf.Rect(run[0]);
                    for q in run: b |= q
                    above = b + (0, -30, 0, 0)
                    for d in fs:   # the symbol over the letters
                        if d['rect'] in above + (-4, 0, 4, 0): b |= d['rect']
                    mine.append(b + (-1, -1, 1, 1))
                if r is not None: run = [r]
        boxes += [[page.number + 1, [round(v, 1) for v in b]] for b in mine]
        for d in fs:
            if not any(d['rect'] in b for b in mine):
                h = '#%02X%02X%02X' % tuple(round(c * 255) for c in d['fill']); outside[h] = outside.get(h, 0) + 1
    return boxes, outside


def propose(pdf):
    tc, fc = text_colours(pdf), fill_colours(pdf)
    text = {h: text_role(h, d) for h, d in tc.items() if h not in PALETTE}
    fill = {h: fill_role(h) for h in fc if h not in PALETTE}
    flagged = sorted({h for h in list(tc) + list(fc) if family(h) == 'other' and h not in PALETTE})
    keep = sorted({h for h in list(tc) + list(fc) if is_wordmark(h)})
    marks, mark_azure = quote_marks(pdf, {h for h, v in fill.items() if v == WHITE})
    fill.update(mark_azure)
    # a pale blue used only to stroke thin outlines (cloud-optimisation p2 panel edge #E8F4FD) is a card outline: Azure,
    # so the white card keeps its edge (decisions.md 2026-12-05 "Pale panels"); as a fill it would still go white
    used = {'fill': set(), 'color': set()}
    for page in pymupdf.open(pdf):
        for d in page.get_drawings():
            for k in used:
                if d.get(k) and (k == 'fill' or (d.get('width') or 0) <= 1.5): used[k].add('#%02X%02X%02X' % tuple(round(c * 255) for c in d[k]))
    fill.update({h: AZURE for h, v in fill.items() if v == WHITE and 0.42 <= hls(h)[0] <= 0.72 and max(rgb(h)) - min(rgb(h)) >= 8 and h in used['color'] - used['fill']})   # pale blue by hue: family() calls it neutral
    cmap = {'tolerance': 6,
            'text': {h: v for h, v in text.items() if v},
            'text_dark': {h: dark_role(h) for h in tc if h not in PALETTE and family(h) != 'other' and not (is_wordmark(h) and not text.get(h))},
            'fill': {h: v for h, v in fill.items() if v}, 'keep': keep}
    cmap['text_dark'].update({h: WHITE for h in tc if h in (AZURE, COBALT, ROYAL)})   # palette blues on a dark band too: white
    if marks: cmap['keep_boxes'] = marks
    # blue body copy (D10: body text is Grey on white): a line in a blue at the document's own body size, not bold,
    # goes Grey by region; the blue's other uses (intro, quotes, labels, headings) keep their accent role (Bajaj p6)
    regions = body_regions(pdf, {h for h, v in cmap['text'].items() if v in (COBALT, ROYAL) and family(h) == 'blue'})
    # a heading in the body grey (Bajaj p4 "Here's how...", p5 panel title; user 2026-12-04 "the heading should be blue"):
    # a block that is all bold, in a grey mapped to Grey, on a light background -> Royal
    regions += heading_regions(pdf, {h for h, v in cmap['text'].items() if v == GREY})
    if regions: cmap['regions'] = regions
    # wordmark blue also used as artwork: map it by lightness, the wordmark itself is kept by box
    boxes, outside = wordmark_boxes(pdf)
    if boxes and outside:
        boxes = boxes + cmap.get('keep_boxes', [])
        for h in fc:
            if is_wordmark(h) and h not in PALETTE:
                l = hls(h)[1]; cmap['fill'][h] = ROYAL if l < 0.3 else COBALT if l < 0.55 else AZURE
        cmap['keep_boxes'] = boxes
    return cmap, tc, fc, flagged


def selftest():
    assert family('#009E99') == 'blue' and family('#58595B') == 'neutral' and family('#EC9B31') == 'other'
    assert fill_role('#082B51') == ROYAL and fill_role('#0057CA') == COBALT and fill_role('#CCDEF5') == WHITE
    assert text_role('#58595B', {'chars': 100, 'big': 0}) == GREY and text_role('#082B51', {'chars': 10, 'big': 9}) == ROYAL
    assert is_wordmark('#3D87C7') and fill_role('#3D85C6') is None
    assert text_role('#3D85C6', {'chars': 19, 'big': 19, 'mark': 19}) is None and text_role('#3D85C6', {'chars': 3738, 'big': 0, 'mark': 0}) == COBALT
    assert dark_role('#00CFFF') == WHITE and dark_role('#3975BB') == WHITE and dark_role('#444243') == WHITE
    assert fill_role('#EDEDEE') == WHITE and fill_role('#C0C2C4') is None and fill_role('#000000') is None
    import tempfile, os   # wordmark row kept by box, a blue icon elsewhere is artwork
    doc = pymupdf.open(); pg = doc.new_page(); blue = (0x3D / 255, 0x85 / 255, 0xC6 / 255)
    for i in range(5): pg.draw_rect(pymupdf.Rect(30 + 9 * i, 50, 37 + 9 * i, 60), color=None, fill=blue)
    pg.draw_rect(pymupdf.Rect(300, 300, 340, 340), color=None, fill=blue)
    f = os.path.join(tempfile.mkdtemp(), 't.pdf'); doc.save(f)
    pg.insert_text((30, 200), 'plain body copy set in the usual black ' * 3, fontsize=10)
    pg.insert_text((30, 220), 'blue body copy at body size', fontsize=10, color=blue)
    pg.insert_text((30, 250), 'Blue intro', fontsize=14, color=blue); pg.insert_text((30, 270), 'www.example.com', fontsize=10, color=blue)
    f2 = os.path.join(tempfile.mkdtemp(), 'b.pdf'); doc.save(f2)
    pg.insert_text((30, 300), 'A Heading In Grey Bold', fontsize=12, fontname='hebo', color=(0x6D / 255, 0x6E / 255, 0x71 / 255)); doc.save(f2 := os.path.join(tempfile.mkdtemp(), 'c.pdf'))
    hr = heading_regions(f2, {'#6D6E71'}); assert len(hr) == 1 and hr[0]['text'] == {'#6D6E71': ROYAL}, hr
    rg = body_regions(f2, {'#3D85C6'}); assert len(rg) == 1 and rg[0]['bbox'][1] < 220 < rg[0]['bbox'][3], rg
    q = pymupdf.open(); qp = q.new_page(); pale = (0xE5 / 255, 0xE6 / 255, 0xE7 / 255)   # a quote mark over text keeps pale; clear of text -> Azure
    qp.draw_circle((60, 60), 15, color=None, fill=pale); qp.insert_text((45, 64), 'Our decision to partner with them', fontsize=11)
    q.save(fq := os.path.join(tempfile.mkdtemp(), 'q.pdf')); kb, az = quote_marks(fq, {'#E5E6E7'}); assert len(kb) == 1 and not az, (kb, az)
    q2 = pymupdf.open(); q2.new_page().draw_circle((60, 60), 15, color=None, fill=pale)
    q2.save(fq := os.path.join(tempfile.mkdtemp(), 'q2.pdf')); kb, az = quote_marks(fq, {'#E5E6E7'}); assert not kb and az == {'#E5E6E7': AZURE}, (kb, az)
    bx, out = wordmark_boxes(f); assert len(bx) == 1 and bx[0][1][0] < 30 and bx[0][1][2] > 73 and sum(out.values()) == 1, (bx, out)


if __name__ == '__main__':
    selftest()
    job = pathlib.Path(sys.argv[1]); pdf = job / '00-source/source.pdf'
    cmap, tc, fc, flagged = propose(pdf)
    out = job / '02-inplace/colour-map.json'; out.parent.mkdir(exist_ok=True)
    if out.exists() and '--force' not in sys.argv: print(f'kept existing {out}')
    else: out.write_text(json.dumps(cmap, indent=1), encoding='utf-8')
    md = ['# Colour proposal (automap_colours.py)', '', '| colour | use | family | text -> | fill -> |', '|---|---|---|---|---|']
    for h in sorted(set(tc) | set(fc), key=lambda h: -(tc.get(h, {}).get('chars', 0) + fc.get(h, 0))):
        md.append(f"| {h} | text {tc.get(h, {}).get('chars', 0)} chars, paint {fc.get(h, 0)} | {family(h)}{' (wordmark)' if is_wordmark(h) else ''} "
                  f"| {cmap['text'].get(h, '-')} | {cmap['fill'].get(h, '-')} |")
    md += ['', '**Flagged colours (outside the brand family: ask, never map):** ' + (', '.join(flagged) or 'none')]
    (job / '01-analysis/colour-proposal.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print(f"automap_colours: text {len(cmap['text'])}, fill {len(cmap['fill'])}, flagged {len(flagged)} -> {out}")
