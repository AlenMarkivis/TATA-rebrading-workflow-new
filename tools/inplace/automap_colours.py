"""First colour map for one job, by role, without an agent (FINAL-PLAN step 4). Palette only: never sampled from
reference PDFs (CLAUDE.md 2026-12-03: Royal #003080, Cobalt #144CA7, Azure #00AAFF, Grey #717171, white).

  python -P -E tools/inplace/automap_colours.py jobs/<slug> [--force]
  -> 02-inplace/colour-map.json (kept if it exists, unless --force) + 01-analysis/colour-proposal.md

Text colours (spans): neutral greys/blacks -> Grey for body, Royal where the colour is mostly heading-size; blues and
teals -> Royal (dark) / Cobalt (mid); text on a dark background -> white (text_dark). Fill colours (the colours
recolor.py leaves unchanged): blue/teal family by lightness -> Royal / Cobalt / Azure / white (light panels).
Other hues (orange, green, red, purple...) map to blues by lightness too (user 2026-12-07: "only blue as the graphic
colours; other colours only in a company logo, a real photograph or an illustration with human elements"). Kept:
skin/hair tones (warm, HSV saturation < 0.6: human figures). Flagged for the user: a non-blue colour that looks like a
logo (one small cluster of shapes on one or two pages). Never mapped: black/white/greys in fills (masks, photos) and
the Tata wordmark blue (#3D85C6 family, "keep").
"""
import collections, colorsys, json, pathlib, re, subprocess, sys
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


def skin(h):
    """A skin / hair / wood tone: warm hue, HSV saturation < 0.6 (#E0AC69 0.53, #8D5524 0.75 is not: dark skin is
    kept by the human-figure check of the advisor, never by colour alone). Orange accents (#FF8536 0.79) are not."""
    r, g, b = rgb(h); hue = hls(h)[0] * 360
    return (hue <= 45 or hue >= 345) and max(r, g, b) and (max(r, g, b) - min(r, g, b)) / max(r, g, b) < 0.6


def other_fill(h):
    """A non-blue graphic colour -> the blue of the same weight (skin tones keep)."""
    l = hls(h)[1]
    if l >= 0.85: return WHITE          # a pale tint panel (peach, mint): white, as the blue tints
    if skin(h): return None
    # by HLS lightness: saturated mid tones (orange #FF8536 0.61, green #4CAF50 0.49) are accents -> Cobalt, as the
    # user's evolving answer (#FF8536 -> #144CA7); only light tints are Azure
    return ROYAL if l < 0.3 else COBALT if l < 0.65 else AZURE


def is_wordmark(h): return any(all(abs(a - b) <= 8 for a, b in zip(rgb(h), w)) for w in WORDMARK)


def heading_size(sizes):
    """Smallest size that counts as a heading: a quarter above the document's body size (the median size by characters;
    a Canva design sets body copy anywhere from 13 to 15 pt, boost 2026-12-08), never under 13 pt."""
    n, half = 0, sum(sizes.values()) / 2
    for s in sorted(sizes):
        n += sizes[s]
        if n >= half: return max(13, 1.25 * s)
    return 13


def text_colours(pdf):
    """{hex: {'chars': n, 'big': n (chars >= 13 pt or bold >= 11 pt)}} for live text."""
    out = {}
    spans = [s for page in pymupdf.open(pdf) for b in page.get_text('dict')['blocks'] for ln in b.get('lines', [])
             for s in ln['spans'] if s['text'].strip() and s['alpha'] != 0]
    # heading size is measured from the document's own body size: a Word export set in 13.5 pt body copy counted as
    # all headings, and its body went Royal (whatsapp-buttons 2026-12-08, D10)
    sizes = collections.Counter()
    for s in spans: sizes[round(s['size'] * 2) / 2] += len(s['text'].strip())
    big = heading_size(sizes)
    for s in spans:
        t = s['text'].strip()
        h = '#%06X' % s['color']
        d = out.setdefault(h, {'chars': 0, 'big': 0, 'mark': 0})
        d['chars'] += len(t)
        if re.fullmatch(r'(?:TATA\s*)?COMMUNICATIONS|TATA', t, re.I): d['mark'] += len(t)   # live-text wordmark
        if s['size'] >= big or (s['size'] >= 11 and (s['flags'] & 16 or 'Bold' in s['font'])): d['big'] += len(t)
    return out


def implicit_pages(pdf, cmap):
    """Pages whose black text is still black after the map: it is drawn in the PDF default black, with no colour
    operator to rewrite (boost p7 table 2026-12-08). recolor.py maps it when the page is in "implicit_black"."""
    if '#000000' not in cmap['text']: return []
    tmp = pathlib.Path(pdf).parent.parent / '01-analysis' / '_implicit-map.json'
    tmp.write_text(json.dumps({k: v for k, v in cmap.items() if k in ('tolerance', 'text', 'fill')}))
    r = subprocess.run([sys.executable, '-P', '-E', str(ROOT / 'tools/inplace/recolor.py'), str(pdf), str(tmp.with_suffix('.pdf')), str(tmp)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    pages = [] if r.returncode else [p.number + 1 for p in pymupdf.open(tmp.with_suffix('.pdf'))
                                     if any(s['color'] == 0 and s['text'].strip() and s['alpha'] != 0
                                            for b in p.get_text('dict')['blocks'] for ln in b.get('lines', []) for s in ln['spans'])]
    tmp.unlink(); tmp.with_suffix('.pdf').unlink(missing_ok=True)
    return pages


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
    if is_wordmark(h) and d['chars'] - d.get('mark', 0) <= 20: return None
    l = hls(h)[1]
    if l > 0.85: return None
    if fam == 'other': return ROYAL if l < 0.3 else COBALT   # text is never orange/green/red (user 2026-12-07)                       # white-ish text: stays (it sits on a dark band)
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
            # against the smaller box: a long quote line over the mark's corner is 14 % of the line (DKSH p4 2026-12-07:
            # the pale mark went Azure, solid, over the quote's first words)
            over = mark and any((r & l).get_area() > 0.15 * min(l.get_area(), r.get_area()) for l in lines)
            u = uses.setdefault(h, {'mark': 0, 'over': 0, 'other': 0})
            u['over' if over else 'mark' if mark else 'other'] += 1
            if over: boxes.append([page.number + 1, [round(v, 1) for v in r + (-1, -1, 1, 1)]])
    # near-white shapes (#F6F6F6 pills and chips in the case-study template) are not marks: they stay on the white map
    azure = {h: AZURE for h, u in uses.items() if u['mark'] and not u['over'] and not u['other'] and hls(h)[1] < 0.94}
    return boxes, azure


def fill_role(h):
    # a pale grey panel (kotak p6 stat card #EDEDEE) is a light panel: white (decisions.md: no tints, no other greys)
    if family(h) == 'neutral' and hls(h)[1] > 0.9 and not is_wordmark(h): return WHITE
    if family(h) == 'other' and not is_wordmark(h): return other_fill(h)
    # a near-black charcoal band (gen-ai #424142, l 0.26) is a graphic colour too: Royal (blue only, user 2026-12-07;
    # visual target "no near-black"). Mid and light greys stay
    if family(h) == 'neutral' and 0.15 <= hls(h)[1] < 0.3 and not is_wordmark(h): return ROYAL   # black / rich black stay (selftest)
    # a near-black navy (from-contact footer bands #0E1529: blue 27 over red, too dark for family() to see its hue) is
    # a navy, not a black: Royal (visual target "no near-black navies"). Black and rich black (#231F20) have no blue cast
    r, g, b = rgb(h)
    if family(h) == 'neutral' and hls(h)[1] < 0.15 and b - r >= 20 and b - g >= 12: return ROYAL
    if family(h) != 'blue' or is_wordmark(h): return None
    l = hls(h)[1]
    if l < 0.3: return ROYAL
    if l >= 0.85: return WHITE
    # a light grey-blue (card shadow / tint, interglobe #9FB3CC s 0.31) is not an accent: Azure made a cyan glow around
    # every card (2026-12-07); it keeps its source colour like the greys (decisions.md "colours by hue")
    if l >= 0.6 and hls(h)[2] < 0.4: return None
    # Cobalt vs Azure by perceived luminance, not HLS lightness: a bright cyan (Ushering cube face #09BDDD, l 0.45) went
    # Cobalt and vanished into its Cobalt disc (2026-12-07). Y 0.3 keeps #3D86C6 (0.22) Cobalt and #9BB7E0 (0.46) Azure
    lin = [(c / 255) / 12.92 if c <= 10 else ((c / 255 + 0.055) / 1.055) ** 2.4 for c in rgb(h)]
    return AZURE if 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] >= 0.3 else COBALT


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
    doc = pymupdf.open(pdf); sizes = collections.Counter()
    for page in doc:
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                for sp in ln['spans']: sizes[round(sp['size'] * 2) / 2] += len(sp['text'].strip())
    big = heading_size(sizes)
    bold = lambda sp: bool(sp['flags'] & 16 or 'bold' in sp['font'].lower())
    for page in doc:
        for b in page.get_text('dict')['blocks']:
            lines = [[sp for sp in ln['spans'] if sp['text'].strip()] for ln in b.get('lines', [])]
            lines = [l for l in lines if l]
            if not lines: continue
            if all(bold(sp) for l in lines for sp in l): units = [lines]
            else:
                # a heading set in the same block as its body copy (Word exports, maximise 2026-12-08: every heading
                # stayed Grey): runs of lines that are all bold, or all in a heading size
                units, run = [], []
                for l in lines + [None]:
                    if l and (all(bold(sp) for sp in l) or all(sp['size'] >= big for sp in l)): run.append(l)
                    elif run: units.append(run); run = []
            for u in units:
                ss = [sp for l in u for sp in l]; large = all(sp['size'] >= big for sp in ss)
                hs = {'#%06X' % sp['color'] for sp in ss}; n = sum(len(sp['text'].strip()) for sp in ss)
                if not hs <= greys or (n < 12 and not large): continue   # a lone bold word is not a heading
                # a bold paragraph is no heading: it stays Grey (globalrapide-for-teams p2 2026-12-08, D10)
                if n > 100 and not large: continue
                r = pymupdf.Rect(b['bbox']) if u is lines else pymupdf.Rect(min(sp['bbox'][0] for sp in ss), min(sp['bbox'][1] for sp in ss), max(sp['bbox'][2] for sp in ss), max(sp['bbox'][3] for sp in ss))
                pix = page.get_pixmap(dpi=36, clip=r)
                if sum(pix.samples) / max(1, len(pix.samples)) < 160: continue
                out.append({'page': page.number + 1, 'bbox': [round(v, 1) for v in r + (-1, -1, 1, 1)], **({'bold': True} if all(bold(sp) for sp in ss) else {}), 'text': {h: ROYAL for h in hs}})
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
            if r.height > 16: continue
            # same row within 1.5 pt, not rounded buckets: 210.9 and 211.1 fell apart ("COMM" left out, retail 2026-12-07)
            k = next((k for k in rows if abs(k[0] - r.y0) <= 1.5 and abs(k[1] - r.y1) <= 1.5), (r.y0, r.y1))
            rows.setdefault(k, []).append(r)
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


def grey_wordmarks(pdf):
    """The TATA COMMUNICATIONS logos drawn in a light grey on a white header (isansys every page, verisure p2-p6
    2026-12-09: #C6C6C6, user "the logo is not visible"): the wordmark is blue on white (decisions.md "Logo band").
    >= 8 small shapes of one light grey in the top 15 % of a page, on a light background -> fill_boxes entries
    [page, box, {grey: Royal}]; that grey elsewhere (dashed rings, rules) keeps its own mapping."""
    out = []
    for page in pymupdf.open(pdf):
        top = page.rect.height * 0.15; by = {}
        for d in page.get_drawings():
            r = d['rect']
            if not d.get('fill') or len(d['fill']) != 3 or r.y1 > top or r.height > 40: continue
            h = '#%02X%02X%02X' % tuple(round(c * 255) for c in d['fill'])
            if family(h) == 'neutral' and 0.6 <= hls(h)[1] < 0.88 and not is_wordmark(h): by.setdefault(h, []).append(r)
        for h, rs in by.items():
            if len(rs) < 8: continue
            b = pymupdf.Rect(rs[0])
            for r in rs[1:]: b |= r
            pix = page.get_pixmap(clip=b + (-6, -6, 6, 6), dpi=24)
            if sorted(pix.samples)[len(pix.samples) // 2] < 200: continue   # on a dark band the grey is a deliberate tint
            out.append([page.number + 1, [round(v, 1) for v in b + (-1, -1, 1, 1)], {h: ROYAL}])
    return out


def logo_like(pdf, cols):
    """Colours of `cols` whose every shape sits in one small area (0.1-2 % of the page) on at most 2 pages."""
    where = {}
    for page in pymupdf.open(pdf):
        area = page.rect.get_area()
        for d in page.get_drawings():
            for k in ('fill', 'color'):
                if not d.get(k) or len(d[k]) != 3: continue
                h = '#%02X%02X%02X' % tuple(round(c * 255) for c in d[k])
                if h not in cols: continue
                w = where.setdefault(h, {}); r = w.get(page.number)
                w[page.number] = d['rect'] if r is None else r | d['rect']
        for h, w in where.items():
            if page.number in w and w[page.number].get_area() > 0.02 * area: w[page.number] = None
    # a logo is at least ~40x15 pt (0.1 % of A4): a 12 pt orange star in an illustration (evolving p1) is not one
    return {h for h, w in where.items() if len(w) <= 2 and all(r is not None for r in w.values())
            and max(r.get_area() for r in w.values()) >= 0.001 * 595 * 842}


def propose(pdf):
    tc, fc = text_colours(pdf), fill_colours(pdf)
    text = {h: text_role(h, d) for h, d in tc.items() if h not in PALETTE}
    # past the 12 most used colours only chart-like ones are mapped: non-blue, teal (Cavell #3DD6C6 #76C5BD), pale tints;
    # the rare true blues and dark greys are an illustration's shading and stay (ushering p1 2026-12-08: its dark navy
    # cover went flat Royal once the dry run listed 40 colours instead of 12)
    rare = lambda h: family(h) == 'other' or hls(h)[1] >= 0.88 or (family(h) == 'blue' and hls(h)[0] * 360 < 195)
    fill = {h: fill_role(h) for i, h in enumerate(fc) if h not in PALETTE and (i < 12 or rare(h))}
    # a non-blue colour drawn only as one small cluster on <= 2 pages may be a company logo: asked, never mapped
    flagged = sorted(h for h in logo_like(pdf, {h for h in fc if family(h) == 'other' and h not in PALETTE and not skin(h)}) if h not in tc)
    for h in flagged: fill.pop(h, None)
    # asked only for the 12 most used colours, as before the list grew to 40 (2026-12-08): a rarer logo-like colour is
    # kept without a question, as it always was
    flagged = [h for h in flagged if h in list(fc)[:12]]
    keep = sorted({h for h in list(tc) + list(fc) if is_wordmark(h)})
    marks, mark_azure = quote_marks(pdf, {h for h, v in fill.items() if v == WHITE})
    fill.update(mark_azure)
    # a pale blue used only to stroke thin outlines (cloud-optimisation p2 panel edge #E8F4FD) is a card outline: Azure,
    # so the white card keeps its edge (decisions.md 2026-12-05 "Pale panels"); as a fill it would still go white
    used = {'fill': set(), 'color': set()}; panels = set()
    for page in pymupdf.open(pdf):
        for d in page.get_drawings():
            # a near-black drawn as a whole panel (Cavell #172426, 2026-12-08) is a band: Royal (visual target "no
            # near-black"); black used only for small shapes (icons, rules) stays
            if d.get('fill') and d['rect'].get_area() > 0.15 * page.rect.get_area(): panels.add('#%02X%02X%02X' % tuple(round(c * 255) for c in d['fill']))
            for k in used:
                if d.get(k) and (k == 'fill' or (d.get('width') or 0) <= 1.5): used[k].add('#%02X%02X%02X' % tuple(round(c * 255) for c in d[k]))
    black = {h for h in panels if h in fill and not fill[h] and family(h) == 'neutral' and hls(h)[1] < 0.15 and not is_wordmark(h)}
    # with the near-black panels Royal, a dark blue on them would vanish (Cavell p4 bar, p6 pie slice #1F6678): Cobalt
    if black: fill.update({h: COBALT for h, v in fill.items() if v == ROYAL and family(h) == 'blue' and hls(h)[1] >= 0.2})
    fill.update({h: ROYAL for h in black})
    # two different source colours must not land on one palette colour side by side (ccaas-survey p6 2026-12-09: the
    # chart's blue 'High priority' and olive 'Low priority' bars both went Cobalt and the chart lost its meaning): where a
    # blue and a non-blue both go Cobalt and each is used at least 3 times, the non-blue one takes Royal
    cob = [h for h, v in fill.items() if v == COBALT and fc.get(h, 0) >= 3]
    if any(family(h) == 'blue' or is_wordmark(h) for h in cob):
        fill.update({h: ROYAL for h in cob if family(h) == 'other' and not is_wordmark(h)})
    # the body-text grey also painted as a fill (bullets, rules, text the PDF paints through the fill colour) is not a
    # charcoal band: Grey like the text, or one paragraph comes out half Grey, half Royal (microsoft-teams p2 #3B3C3E,
    # globalrapide-cisco p1 #333333: 3551 chars of body copy, 2026-12-08). A whole panel in it stays Royal
    fill.update({h: GREY for h, v in fill.items() if v == ROYAL and family(h) == 'neutral' and text.get(h) == GREY and h not in panels})
    fill.update({h: AZURE for h, v in fill.items() if v == WHITE and 0.42 <= hls(h)[0] <= 0.72 and max(rgb(h)) - min(rgb(h)) >= 8 and h in used['color'] - used['fill']})   # pale blue by hue: family() calls it neutral
    # a pale grey only ever stroked thin is a table rule (pricing list 2026-12-07: #EBECEC 0.75 pt cell borders went white
    # and the table lost its grid): rules are Azure (decisions.md palette roles)
    # ...but not one too pale to see on white (interactive-ebook-bfsi p4 2026-12-11: #FAF7F7 outlines of white diamonds on
    # the grid crossings came out as bright Azure marks)
    fill.update({h: AZURE for h, v in fill.items() if v == WHITE and family(h) == 'neutral' and hls(h)[1] <= 0.96 and h in used['color'] - used['fill']})
    cmap = {'tolerance': 6,
            'text': {h: v for h, v in text.items() if v},
            'text_dark': {h: dark_role(h) for h in tc if h not in PALETTE and not (is_wordmark(h) and not text.get(h))},
            'fill': {h: v for h, v in fill.items() if v}, 'keep': keep}
    cmap['text_dark'].update({h: WHITE for h in tc if h in (AZURE, COBALT, ROYAL)})   # palette blues on a dark band too: white
    # Azure text on white is never an approved pair (decisions.md contrast): Royal. Before, only the contrast fix caught it,
    # page by page, and missed one (Unified p6 title 2026-12-07 stayed Azure while p3/p4 went Royal)
    if AZURE in tc: cmap['text'][AZURE] = ROYAL
    if marks: cmap['keep_boxes'] = marks
    # blue body copy (D10: body text is Grey on white): a line in a blue at the document's own body size, not bold,
    # goes Grey by region; the blue's other uses (intro, quotes, labels, headings) keep their accent role (Bajaj p6)
    regions = body_regions(pdf, {h for h, v in cmap['text'].items() if v in (COBALT, ROYAL) and family(h) == 'blue'})
    # a heading in the body grey (Bajaj p4 "Here's how...", p5 panel title; user 2026-12-04 "the heading should be blue"):
    # a block that is all bold, in a grey mapped to Grey, on a light background -> Royal
    regions += heading_regions(pdf, {h for h, v in cmap['text'].items() if v == GREY})
    if regions: cmap['regions'] = regions
    imp = implicit_pages(pdf, cmap)
    if imp: cmap['implicit_black'] = imp
    # wordmark blue also used as artwork: map it by lightness, the wordmark itself is kept by box
    boxes, outside = wordmark_boxes(pdf)
    if boxes and outside:
        boxes = boxes + cmap.get('keep_boxes', [])
        for h in fc:
            if is_wordmark(h) and h not in PALETTE:
                l = hls(h)[1]; cmap['fill'][h] = ROYAL if l < 0.3 else COBALT if l < 0.55 else AZURE
        cmap['keep_boxes'] = boxes
    grey = grey_wordmarks(pdf)
    if grey: cmap['fill_boxes'] = cmap.get('fill_boxes', []) + grey
    return cmap, tc, fc, flagged


def selftest():
    assert fill_role('#FF8536') == COBALT and fill_role('#F09323') == COBALT and fill_role('#FFE0CC') == WHITE and fill_role('#E0AC69') is None and fill_role('#5A1E0A') == ROYAL
    assert text_role('#FF8536', {'chars': 50, 'big': 0}) == COBALT and skin('#F1C27D') and not skin('#4CAF50')
    assert family('#009E99') == 'blue' and family('#58595B') == 'neutral' and family('#EC9B31') == 'other'
    assert fill_role('#082B51') == ROYAL and fill_role('#0057CA') == COBALT and fill_role('#CCDEF5') == WHITE
    assert text_role('#58595B', {'chars': 100, 'big': 0}) == GREY and text_role('#082B51', {'chars': 10, 'big': 9}) == ROYAL
    assert is_wordmark('#3D87C7') and fill_role('#3D85C6') is None
    assert text_role('#3D85C6', {'chars': 19, 'big': 19, 'mark': 19}) is None and text_role('#3D85C6', {'chars': 3738, 'big': 0, 'mark': 0}) == COBALT
    assert dark_role('#00CFFF') == WHITE and dark_role('#3975BB') == WHITE and dark_role('#444243') == WHITE
    assert fill_role('#EDEDEE') == WHITE and fill_role('#C0C2C4') is None and fill_role('#000000') is None
    assert fill_role('#0E1529') == ROYAL and fill_role('#231F20') is None and fill_role('#111111') is None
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
    md += ['', '**Flagged colours (outside the brand family: ask, never map):** ' + (', '.join(flagged) or 'none'),
           '', 'Kept as skin/hair tones (human figures): ' + (', '.join(sorted(h for h in set(tc) | set(fc) if family(h) == 'other' and skin(h) and h not in cmap['text'] and h not in cmap['fill'])) or 'none')]
    (job / '01-analysis/colour-proposal.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print(f"automap_colours: text {len(cmap['text'])}, fill {len(cmap['fill'])}, flagged {len(flagged)} -> {out}")
