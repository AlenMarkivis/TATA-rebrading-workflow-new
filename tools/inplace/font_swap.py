"""Brand font: every live text line that is not in Trebuchet MS is re-set in Trebuchet MS (user 2026-12-04: a Gotham
whitepaper left in Gotham was "a big miss"). Same baselines, sizes, colours, weights (Gotham Medium/Bold/Black ->
Trebuchet Bold) and italics; symbol fonts are kept. Trebuchet is ~10 % narrower than Gotham, so a line never overflows:
each line keeps its alignment (left: same start; centred: same centre; right: same end; justified: same measure, the
spare width goes into the word gaps). Words the source set apart (tab-like gaps) keep their own start.
Old glyphs are removed with thin per-span redaction strips (text only: graphics and images untouched), then redrawn.

  python -P -E tools/inplace/font_swap.py <in.pdf> <out.pdf> [pages, e.g. 4,7]
"""
import itertools, os, re, sys, unicodedata
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
import pymupdf
from text_edit import FILES, LINK_KEYS, band, fix_hyphens, redact_keep_links
from recolor import TOK

SYMBOL = ('symbol', 'dingbat', 'wingding')
KEEP = ('trebuchet',) + SYMBOL
_F = {}


MEDIUM_BODY = set()   # families whose Medium is the document's body weight (main fills it)


def medium_body(doc):
    """Families set in Medium for the running text, with no Regular/Book/Light beside it (ev-charging 2026-12-15: Lato Medium
    10 pt body came out bold): there Medium is the regular weight. A Medium heading over Book text stays bold."""
    n, lighter = {}, set()
    for page in doc:
        for b in page.get_text('dict')['blocks']:
            for l in b.get('lines', []):
                for s in l['spans']:
                    f = s['font'].split('+')[-1].lower(); fam = f.split('-')[0].removesuffix('medium')   # 'GothamMedium' beside Gotham-Book (teleport 2026-12-15)
                    if 'medium' in f: n[fam] = n.get(fam, 0) + (len(s['text']) if s['size'] <= 12 else 0)
                    elif not any(w in f for w in ('bold', 'black', 'heavy', 'demi')): lighter.add(fam)
    return {f for f, k in n.items() if k >= 300 and f not in lighter}


def treb(span):
    """(fontfile, resource name, Font) of the Trebuchet style that replaces this span's font."""
    n = span['font'].split('+')[-1].lower()
    # SANS Aleo section pills use the regular font file for visually heavy white
    # 16 pt headings. Its PDF flags carry no bold bit; map that heading style
    # consistently to Trebuchet Bold while keeping 10 pt Aleo pull quotes regular.
    aleo_heading = 'aleo-regular' in n and span.get('size', 0) >= 14 and span.get('color') == 0xFFFFFF
    if n.split('-')[0] in MEDIUM_BODY: n = n.replace('medium', '')
    bold = aleo_heading or span.get('_bold', False) or bool(span['flags'] & 16) or any(w in n for w in ('bold', 'black', 'heavy', 'medium', 'semibold', 'demi'))
    italic = bool(span['flags'] & 2) or 'italic' in n or 'oblique' in n
    stem = {(0, 0): 'trebuc', (1, 0): 'trebucbd', (0, 1): 'trebucit', (1, 1): 'trebucbi'}[(bold, italic)]
    if stem not in _F: _F[stem] = (FILES[stem], 'S' + stem, pymupdf.Font(fontfile=FILES[stem]))   # own name: text_edit's 'F..' is subset
    return _F[stem]


READABLE = set(map(chr, range(32, 127))) | set('’‘“”–—•…®™©°€£₹·×  \r\n\t²³¹±−‑')   # \r: line-end codes in ToUnicode (grofers p2, isansys p8 2026-12-09)
# ²: "5–10 km²" read as an icon, its line dropped (smart-metering p5 2026-12-14); accented letters stay out (from-contact badges "åê")


def type3(span): return span['font'].startswith('Type3')


def icon(span):
    """A Type3 span with a code that is no letter (from-contact p4: the numbered-heading badges read "åê"): an icon
    glyph, drawn as the source draws it."""
    return type3(span) and (span.get('_icon') or any(c['c'] not in READABLE for c in span['chars']))


BAD_T3 = set()   # Type3 fonts whose text map is not the printed text (main fills it)


def bad_type3(doc):
    """Type3 fonts whose text map does not match the printed letters (memory: Figma Title Case text; air-asia 2026-12-09:
    "Tata Communications Kaleyra" reads "TAtA CommunicAtions KAleyrA"). Re-set from that map, the page printed the wrong
    letters everywhere ("SummAry", "GlAnce"); such a font keeps its own glyphs and its lines are left to be flagged.
    Sign: 3+ different words with a capital A inside them before a small letter or ending them ("TAking", "viA"; one real name
    like "AirAsia" is not enough)."""
    words = {}
    for page in doc:
        for b in page.get_text('rawdict')['blocks']:
            for l in b.get('lines', []):
                for sp in l['spans']:
                    if type3(sp):
                        t = ''.join(c['c'] for c in sp['chars'])
                        words.setdefault(sp['font'], set()).update(w for w in re.findall(r'\w+', t) if re.search(r'(?<=\w)A(?=[a-z])|(?<=[a-z])A\b', w))   # "TAking", "SummAry", "viA"
    bad = {f for f, w in words.items() if len(w) >= 3}
    # one export: once a font is clearly broken, a sibling with a single such word is too (air-asia p7 "TAking it A Step")
    return bad | {f for f, w in words.items() if w} if bad else bad


def keep(span):
    # Type3 text (Figma exports, user 2026-12-07 "the font needs to be trebuchet") is re-set like any other font: its
    # ToUnicode is clean, only icon glyphs stay. MuPDF can't redact Type3 text: strip_type3 takes it out of the streams
    return icon(span) or span['font'] in BAD_T3 or (not type3(span) and any(k in span['font'].lower() for k in KEEP))


def to_unicode(doc, fx):
    """{code: str} from a simple font's ToUnicode CMap (bfchar and bfrange)."""
    t, v = doc.xref_get_key(fx, 'ToUnicode')
    if t != 'xref': return {}
    cm = doc.xref_stream(int(v.split()[0])).decode('latin-1'); out = {}
    u = lambda h: bytes.fromhex(h).decode('utf-16-be', 'replace')
    for blk in re.findall(r'beginbfchar(.*?)endbfchar', cm, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', blk): out[int(a, 16)] = u(b)
    for blk in re.findall(r'beginbfrange(.*?)endbfrange', cm, re.S):
        for a, b, c in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])', blk):
            lo, hi = int(a, 16), int(b, 16)
            if c.startswith('<'):
                base = int(c[1:-1], 16)
                for k in range(lo, hi + 1): out[k] = chr(base + k - lo)
            else:
                for k, h in zip(range(lo, hi + 1), re.findall(r'<([0-9A-Fa-f]+)>', c)): out[k] = u(h)
    return out


def pdf_string(tok):
    """Bytes of a PDF literal (...) or hex <...> string token."""
    if tok.startswith(b'<'):
        h = re.sub(rb'\s', b'', tok[1:-1]); return bytes.fromhex((h + b'0' * (len(h) % 2)).decode())
    out, i, t = bytearray(), 0, tok[1:-1]
    esc = {ord('n'): 10, ord('r'): 13, ord('t'): 9, ord('b'): 8, ord('f'): 12}
    while i < len(t):
        c = t[i]
        if c == 92 and i + 1 < len(t):
            n = t[i + 1]
            if 48 <= n <= 55:
                j = i + 1
                while j < len(t) and j < i + 4 and 48 <= t[j] <= 55: j += 1
                out.append(int(t[i + 1:j], 8) & 255); i = j; continue
            if n in (10, 13): i += 2; continue
            out.append(esc.get(n, n)); i += 2; continue
        out.append(c); i += 1
    return bytes(out)


def strip_type3(doc, page):
    """Remove the text shown in Type3 fonts from the page and its forms, except runs with an icon code. -> runs removed."""
    owners = [(page.xref, page.get_contents())]
    owners += [(x[0], [x[0]]) for x in page.get_xobjects() if doc.xref_get_key(x[0], 'Subtype')[1] == '/Form']
    n = 0
    for owner, streams in owners:
        t, v = doc.xref_get_key(owner, 'Resources/Font')
        src = doc.xref_object(int(v.split()[0])) if t == 'xref' else v if t == 'dict' else ''
        t3, adv = {}, {}
        for name, fx in re.findall(r'/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R', src or ''):
            if doc.xref_get_key(int(fx), 'Subtype')[1] == '/Type3' and f'Type3 ({fx} 0 R)' not in BAD_T3:   # a kept font's text stays
                tu = to_unicode(doc, int(fx))   # a code with no ToUnicode entry is an icon too (from-contact p4 badges)
                t3[name.encode()] = {k for k in range(256) if k not in tu or any(c not in READABLE for c in tu[k])}
                num = lambda key: [float(v) for v in re.findall(r'-?[\d.]+', re.sub(r'\d+ 0 R', '', doc.xref_get_key(int(fx), key)[1]))]
                w, first, fm = num('Widths'), num('FirstChar'), num('FontMatrix')
                if w and first and fm: adv[name.encode()] = {int(first[0]) + i: v * fm[0] for i, v in enumerate(w)}
        if not t3: continue
        for x in streams:
            data = doc.xref_stream(x); out, ops, font, stack, k = [], [], None, [], 0
            for m in TOK.finditer(data):
                kind, tok = m.lastgroup, m.group()
                if kind in ('ws', 'com'): (ops if ops else out).append(tok); continue
                if kind != 'op': ops.append(tok); continue
                if tok == b'BI': out += ops + [tok, data[m.end():]]; ops = []; break
                if tok == b'q': stack.append(font)
                elif tok == b'Q': font = stack.pop() if stack else None
                elif tok == b'Tf': font = next((t_[1:] for t_ in ops if t_.startswith(b'/')), font)
                if tok in (b'Tj', b'TJ', b"'", b'"') and font in t3 and \
                        not any(c in t3[font] for t_ in ops if t_[:1] in (b'(', b'<') for c in pdf_string(t_)):
                    k += 1; out.append(b' T* ' if tok in (b"'", b'"') else b' ')
                elif tok == b'TJ' and font in adv and any(t_[:1] in (b'(', b'<') and any(c not in t3[font] for c in pdf_string(t_)) for t_ in ops):
                    # a run with icon glyphs and words (mobile-first p25 2026-12-08: bullet and list item in one TJ): the
                    # icons stay in place, each word glyph becomes its advance, or the re-set words are in the text twice
                    k += 1
                    for t_ in ops:
                        if t_[:1] in (b'(', b'<'):
                            out += [b'<%02X> ' % c if c in t3[font] else b'%.3f ' % (-1000 * adv[font].get(c, 0)) for c in pdf_string(t_)]
                        else: out.append(t_ + b' ')   # "-534.8<44>" in the source: a number glued to the next advance (omnichannel 2026-12-09)
                    out.append(tok)
                else: out += ops + [tok]
                ops = []
            if k: doc.update_stream(x, b''.join(out + ops)); n += k
    return n


def outline_boxes(raw):
    """Redaction boxes for Type3 text blocks. Figma exports draw the visible text twice: Type3 text plus the same words
    as vector outlines (from-contact p4: one #717171 path of 7317 segments per paragraph), so the outlines must go too.
    A box per block (no icon in it) and per line (its non-icon spans, starting after an icon badge): redaction with
    LINE_ART_REMOVE_IF_COVERED removes only paths wholly inside a box, so bands, cards and photos stay."""
    out = []
    for b in raw:
        lines = b.get('lines', [])
        if not any(type3(sp) and sp['chars'] and not icon(sp) and sp['font'] not in BAD_T3 for l in lines for sp in l['spans']): continue
        ic = [pymupdf.Rect(sp['bbox']) for l in lines for sp in l['spans'] if sp['chars'] and (icon(sp) or sp['font'] in BAD_T3)]   # a kept font's outline copy stays
        if not ic: out.append(pymupdf.Rect(b['bbox']) + (-3, -2, 2, 2))
        for l in lines:
            sp = [x for x in l['spans'] if x['chars'] and not icon(x) and x['font'] not in BAD_T3]
            if not sp: continue
            r = pymupdf.Rect(sp[0]['bbox'])
            for x in sp[1:]: r |= x['bbox']
            r += (-3, -2, 2, 2)
            for i in ic:   # never into the badge left of the words: its outline is the badge itself
                if i.y0 < r.y1 and r.y0 < i.y1 and i.x1 <= sp[0]['bbox'][0] + 0.5: r.x0 = max(r.x0, i.x1 + 0.2)
            out.append(r)
    # two neighbouring lines' boxes together (leonardo p7 2026-12-10: an outline piece of an italic "fi" ran from under the
    # line above into its own line, in separate text blocks: wholly inside neither box, it stayed under the re-set text)
    out += [a | b for a, b in zip(out, out[1:]) if abs(b.y0 - a.y1) < 0.5 * a.height and a.x0 < b.x1 and b.x0 < a.x1]
    return out


def weigh(page, spans, full=True):
    """Type3 names carry no weight and Type3 text no real colour (the visible words are the outline copy): bold = mean
    stroke thickness >= 0.085 em (from-contact p4: body 0.067, headings 0.10); colour = the most common ink colour
    (exact: the recoloured outline fill). Sets span['_bold'] and span['color']. full=False: stroke weight only
    (span['_w']), nothing else touched."""
    import numpy as np
    if not spans: return
    z = 4; pix = page.get_pixmap(dpi=72 * z)
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
    a = rgb.astype(np.int32) @ np.array([299, 587, 114]) // 1000
    log = [(t, pymupdf.Rect(b)) for t, b in page.get_bboxlog()]
    def covered(r, kinds=('fill-image', 'fill-shade')):   # its outline is painted over later by a picture or shading
        own = [i for i, (t, b) in enumerate(log) if 'path' in t and not b.is_empty and b in r + (-2, -2, 2, 2)]
        return bool(own) and any(t in kinds and r in b and b.get_area() < 0.25 * page.rect.get_area() for t, b in log[max(own) + 1:])
    fills = [(pymupdf.Rect(d['rect']), d['fill']) for d in page.get_drawings() if d.get('fill') and d.get('fill_opacity', 1) > 0]
    tiles = [b + (-1, -1, 1, 1) for t, b in log if t == 'fill-path' and 0.8 < b.width / max(b.height, 1e-3) < 1.25 and b.width < 0.05 * page.rect.width]
    links = [pymupdf.Rect(k['from']) for k in page.get_links()]
    for sp in spans:
        x0, y0, x1, y1 = (int(v * z) for v in sp['bbox'])
        # its own outline copy painted in the background colour (air-asia p7 2026-12-09: a white "Dinesh, Lead - ..." line
        # under a grey paragraph, read as grey ink and shown): invisible in the source, so redrawn invisible
        r = pymupdf.Rect(sp['bbox'])
        own = [f for b, f in fills if b in r + (-3, -3, 3, 3) and b.width > 0.5 * r.width]
        bg = np.median(rgb[max(0, y0):y1, max(0, x0):x1].reshape(-1, 3), axis=0) if y1 > y0 and x1 > x0 else None
        if full and own and bg is not None and all(np.abs(np.array(f) * 255 - bg).max() <= 12 for f in own):
            sp['_bold'] = False; sp['alpha'] = 0; sp['color'] = 0xFFFFFF; continue
        if sp.get('_ul'): y1 = min(y1, int((sp['origin'][1] + sp['_ul'][0] - sp['_ul'][1]) * z))   # the rule is not stroke weight
        c = a[max(0, y0):y1, max(0, x0):x1]
        if c.size == 0: sp['_bold'] = False; continue
        # covered in the source and no ink shows (banca-widiba p11 2026-12-08: a footer line under the band showed
        # once re-set on top): redrawn invisible, its text kept for extraction. Both tests: a same-colour line is not hidden
        # a social icon's hidden label (smart-metering p8 2026-12-14: "INS" / "LIN" on linked square tiles; the white icon was
        # taken for the words' outline copy, removed, and the letters set on the tile): kept as drawn, like an icon
        if full and len(''.join(c['c'] for c in sp['chars']).strip()) <= 4 and any(r in t for t in tiles) and any(r.intersects(k) for k in links):
            sp['_icon'] = sp['_label'] = True; continue
        if full and np.abs(c - np.median(c)).max() <= 12 and covered(r):
            sp['_bold'] = False; sp['alpha'] = 0; sp['color'] = 0xFFFFFF; continue
        m = (np.abs(c - np.median(c)) > 80)
        per = np.abs(np.diff(m.astype(np.int8), axis=0)).sum() + np.abs(np.diff(m.astype(np.int8), axis=1)).sum()
        sp['_w'] = 2 * m.sum() / max(per, 1) / (sp['size'] * z)
        if not full: continue
        sp['_bold'] = bool(sp['_w'] >= 0.08)
        d = np.abs(c - np.median(c))
        # faint ink is still ink: recoloured text as light as its background (banca-widiba p10 Cobalt link on the purple
        # band, read as the Type3 black)
        w = m if m.any() else d >= max(13, d.max() * 0.75)
        if w.any():
            # the strongest ink only: tiny text is mostly anti-aliased edge (banca-widiba p7 6 pt Royal read #7790BB)
            w &= d >= np.percentile(d[w], 75)
            box = rgb[max(0, y0):y1, max(0, x0):x1]; px = box[w].astype(np.int64)
            k, n = np.unique(px[:, 0] << 16 | px[:, 1] << 8 | px[:, 2], return_counts=True)
            ink = snap_tint(int(k[n.argmax()]), np.median(box.reshape(-1, 3), axis=0))
            # Grey or Royal: the colour map's text rule decides, not the fill rule (mobile-first 2026-12-08: headings and
            # body are one #3D3D3D outline colour, mapped to Royal as a shape; the hidden text carries the text map's
            # choice: body Grey #717171, heading regions Royal)
            sp['color'] = sp['color'] if {ink, sp.get('color')} == {0x717171, 0x003080} else ink
    # one paragraph, one weight (leonardo cover 2026-12-10: title lines measured 0.081 and 0.080 against 0.08, the second
    # was set regular): neighbouring lines of one size and near-equal stroke take their mean's decision
    if full:
        ws = sorted([s for s in spans if '_w' in s and s.get('alpha', 1) != 0], key=lambda s: s['origin'][1])
        for a_, b_ in zip(ws, ws[1:]):
            if abs(a_['size'] - b_['size']) < 0.05 * a_['size'] and 0 < b_['origin'][1] - a_['origin'][1] < 1.6 * a_['size'] \
                    and abs(a_['_w'] - b_['_w']) < 0.05 * max(a_['_w'], b_['_w']) and a_['_bold'] != b_['_bold']:
                a_['_bold'] = b_['_bold'] = bool((a_['_w'] + b_['_w']) / 2 >= 0.08)
        # one line, one weight (logistics p1 2026-12-18: white body words on a dark photo measured 0.075-0.088 against 0.08,
        # so "The", "But many", "support" went bold): in a regular line a word stays bold only when clearly heavier than
        # the line's median (bold_words' margins: figures 1.12x, words 1.2x; air-asia "40%" and bold words still pass)
        import statistics
        rows = {}
        for s in ws: rows.setdefault((round(s['origin'][1]), round(s['size'], 1)), []).append(s)
        for ss in rows.values():
            # by letters, so a cut-off "P" does not weigh like the 40-letter rest of its line (logistics p1)
            med = statistics.median([s['_w'] for s in ss for _ in s.get('chars') or [0]]) if len(ss) >= 2 else 1
            # a regular line: most of its letters measured regular (a line at the 0.08 mark, logistics p1 "and customers")
            n = lambda xs: sum(len(x.get('chars') or [0]) for x in xs)
            regular = med < 0.08 or n([x for x in ss if not x['_bold']]) > 0.5 * n(ss)
            for s in (s for s in ss if regular and s['_bold']):
                t = ''.join(c['c'] for c in s.get('chars', [])).strip()
                fig = any(c.isdigit() for c in t)
                # 1-2 letters cut out of a word (Figma spans p2: "P", "f", "AI" read 0.09+) are too little ink to weigh
                if (len(ss) >= 4 and s['_w'] < (1.12 if fig else 1.2) * med) or (len(t) < 3 and not fig): s['_bold'] = False


def bold_words(page, raw):
    """Bold words inside a regular Type3 run (air-asia p1/p3 2026-12-09: "40%", "10.65", "190+"; Figma's one font holds
    both weights, so weigh() set the whole run regular): a word clearly heavier than its run gets a bold run of its own."""
    words = []
    for b in raw:
        for l in b.get('lines', []):
            for sp in l['spans']:
                if not type3(sp) or len(sp['chars']) < 8 or sp.get('_bold') or sp.get('alpha') == 0 or '_w' not in sp: continue
                for blank, g in itertools.groupby(sp['chars'], key=lambda c: c['c'].isspace()):
                    g = list(g)
                    if not blank and len(g) >= 2: words.append((sp, g))
    def box(g):
        r = pymupdf.Rect(g[0]['bbox'])
        for c in g[1:]: r |= c['bbox']
        return tuple(r)
    parts = [dict(sp, chars=g, bbox=box(g), origin=g[0]['origin']) for sp, g in words]
    weigh(page, parts)
    import statistics
    med = {}   # the run's typical word: its bold words would lift the run's own weight
    for (sp, g), w in zip(words, parts): med.setdefault(id(sp), []).append(w.get('_w', 0))
    heavy = {}
    for (sp, g), w in zip(words, parts):
        base = statistics.median(med[id(sp)])
        # air-asia: regular words 0.066-0.073, bold figures 0.081-0.084, bold words 0.093+; short words ("and", "ID.", "DND")
        # measure up to ~0.085, so a word without a digit needs 4+ characters and a clear margin
        fig = any(c['c'].isdigit() for c in g)
        if w.get('_w', 0) >= (max(0.078, 1.12 * base) if fig else max(0.088, 1.25 * base)) and (fig or len(g) >= 4): heavy.setdefault(id(sp), set()).update(id(c) for c in g)
    for b in raw:
        for l in b.get('lines', []):
            out = []
            for sp in l['spans']:
                h = heavy.get(id(sp))
                if not h: out.append(sp); continue
                grp, cur = [], None   # a space goes with the word before it
                for c in sp['chars']:
                    k = (id(c) in h) if not c['c'].isspace() else cur
                    if grp and k == cur: grp[-1].append(c)
                    else: grp.append([c]); cur = k
                for g in grp:
                    out.append(dict(sp, chars=g, bbox=box(g), origin=g[0]['origin'], _bold=any(id(c) in h for c in g)))
            l['spans'] = out


WEIGHT_WORDS = ('bold', 'black', 'heavy', 'medium', 'semibold', 'demi', 'light', 'thin')


def variable_weights(page, raw):
    """Instances of a variable font all embedded under one name (5-ways-banking 2026-12-09: Work Sans bold lead lines,
    sub-heads and pull quotes were all "WorkSans-Regular" and came out regular): when one plain font name covers 2+ font
    objects on the page, each word is weighed by its ink. Work Sans: regular words 0.063-0.074 em, semibold/bold
    0.076-0.111. A word >= 0.076 is bold; a run 75 % bold is bold as a whole (one thin-measuring word stays in it)."""
    # counted by the full name, subset tag included: instances share one tag (5-ways: "YBIUIQ+WorkSans-Regular" x4); two
    # subsets of one static font have their own tags (hybrid-wan 2026-12-10: "BCDFEE+Calibri" / "BCDGEE+Calibri", regular
    # words in a quote on a photo weighed bold)
    full = [f[3] for f in page.get_fonts(full=True)]
    dup = {n.split('+')[-1] for n in full if full.count(n) > 1 and not any(w in n.lower() for w in WEIGHT_WORDS)}
    if not dup: return
    words = []
    for b in raw:
        for l in b.get('lines', []):
            for sp in l['spans']:
                if type3(sp) or keep(sp) or not sp.get('chars') or sp['font'].split('+')[-1] not in dup: continue
                for blank, g in itertools.groupby(sp['chars'], key=lambda c: c['c'].isspace()):
                    if not blank: words.append((sp, list(g)))
    def box(g):
        r = pymupdf.Rect(g[0]['bbox'])
        for c in g[1:]: r |= c['bbox']
        return tuple(r)
    parts = [dict(sp, chars=g, bbox=box(g)) for sp, g in words]
    weigh(page, parts, full=False)
    heavy, n, nb = {}, {}, {}
    for (sp, g), w in zip(words, parts):
        n[id(sp)] = n.get(id(sp), 0) + 1
        if w.get('_w', 0) >= 0.076:
            heavy.setdefault(id(sp), set()).update(id(c) for c in g); nb[id(sp)] = nb.get(id(sp), 0) + 1
    for b in raw:
        for l in b.get('lines', []):
            out = []
            for sp in l['spans']:
                h = heavy.get(id(sp))
                if not h: out.append(sp); continue
                if nb[id(sp)] >= 0.75 * n[id(sp)]:
                    out.append(dict(sp, _bold=True)); continue
                grp, cur = [], None   # a space goes with the word before it
                for c in sp['chars']:
                    k = (id(c) in h) if not c['c'].isspace() else cur
                    if grp and k == cur: grp[-1].append(c)
                    else: grp.append([c]); cur = k
                out += [dict(sp, chars=g, bbox=box(g), origin=g[0]['origin'], _bold=any(id(c) in h for c in g)) for g in grp]
            l['spans'] = out


PAL = (0x003080, 0x144CA7, 0x00AAFF, 0x717171, 0xFFFFFF)


def snap_tint(col, bg):
    """A palette colour seen through transparency (a 6 pt label at half opacity) is that palette colour: the re-set
    text is opaque, and a tint is off-palette."""
    import numpy as np
    c = np.array([(col >> s) & 255 for s in (16, 8, 0)], float)
    for p in PAL:
        v = np.array([(p >> s) & 255 for s in (16, 8, 0)], float) - bg
        if v @ v < 900: continue
        t = (c - bg) @ v / (v @ v)
        if 0.3 <= t <= 1.05 and np.abs(bg + t * v - c).max() <= 10: return p
    return col


def pattern_ink(page, r):
    """The palette blue nearest the ink a pattern-filled line shows (its box rendered with and without the page's text),
    or None when the line shows no ink: then it is really hidden text."""
    import numpy as np
    bare = pymupdf.open(); bare.insert_pdf(page.parent, from_page=page.number, to_page=page.number); bp = bare[0]
    bp.add_redact_annot(r); bp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    px = lambda pg: (lambda p: np.frombuffer(p.samples, np.uint8).reshape(p.height, p.width, p.n)[..., :3].astype(int))(pg.get_pixmap(dpi=144, clip=r, alpha=False))
    a, b = px(page), px(bp)
    ink = a[np.abs(a - b).max(axis=2) > 40]
    if len(ink) < 20: return None
    c = ink.mean(axis=0)
    blues = [p for p in PAL if p not in (0xFFFFFF, 0x717171)]
    return min(blues, key=lambda p: sum((((p >> s) & 255) - v) ** 2 for s, v in zip((16, 8, 0), c)))


def redraw(page, d):
    """A path from get_drawings() drawn again (lines, rectangles, quads, curves)."""
    sh = page.new_shape()
    for it in d['items']:
        if it[0] == 'l': sh.draw_line(it[1], it[2])
        elif it[0] == 're': sh.draw_rect(it[1])
        elif it[0] == 'qu': sh.draw_quad(it[1])
        elif it[0] == 'c': sh.draw_bezier(*it[1:5])
    sh.finish(color=d.get('color'), fill=d.get('fill'), width=d.get('width') or 1, closePath=d.get('closePath', False),
              even_odd=d.get('even_odd', False), fill_opacity=d.get('fill_opacity') or 1,
              stroke_opacity=d.get('stroke_opacity') or 1, lineCap=max(d.get('lineCap') or [0]), lineJoin=d.get('lineJoin') or 0)
    sh.commit()


def symbol(span): return any(k in span['font'].lower() for k in SYMBOL)


def foreign(span):
    """A symbol-font span with a glyph Trebuchet lacks (a '≥' it has is simply re-set). Wingdings / dingbat codes are
    never the letters they map to (liberty p2 2026-12-11: the Wingdings bullet read 'Ÿ' and was re-set as that letter)."""
    if any(k in span['font'].lower() for k in ('wingding', 'dingbat')): return True
    return symbol(span) and not all(c['c'].isspace() or treb(span)[2].has_glyph(ord(c['c'])) for c in span['chars'])


def alignment(lines, i, shapes, others=(), near=()):
    """left | center | right | justify for line i of a text block. others: bboxes of the page's other lines. near: this
    line's ink box, then the ink boxes of the lines right above and below it (a one-line block only)."""
    ln = lines[i]; x0, x1 = ln['bbox'][0], ln['bbox'][2]
    if len(lines) >= 2:
        a = [l['bbox'][0] for l in lines]; b = [l['bbox'][2] for l in lines]
        if max(a) - min(a) < 1.5:
            # justified: word gaps differ from line to line (ragged text has the natural gap everywhere; line ends
            # that happen to line up in a narrow column are not justification: whitepaper p3)
            # in ems: a 30 pt title above a 24 pt subtitle has wider gaps in points, not justification (gen-ai p1)
            # lines of this line's own size only: a block that also holds a heading in another font has other gaps in
            # ems, and its full-width body lines were stretched (whatsapp-buttons p2 2026-12-08)
            big = lambda l: max(sp['size'] for sp in l['spans'])
            g = [sum(x) / len(x) / big(l) for l in lines[:-1] if abs(big(l) - big(ln)) < 0.2 for x in [gaps(l)] if x]
            # at least two lines must reach the right edge: the one widest line of a ragged title always does, and a
            # display face kerns its word gaps unevenly (automakers p1 2026-12-09: "Landscape    for" stretched to the edge)
            # ...and a quarter of them: 2 of 15 ragged lines met by chance (embedded cellular p4 2026-12-15)
            full = sum(abs(q - max(b)) < 1.5 for q in b[:-1])
            if i < len(lines) - 1 and abs(x1 - max(b)) < 1.5 and full >= max(2, len(b) / 4) and len(g) >= 2 and max(g) > 1.15 * min(g) + 0.01:
                return 'justify'
            return 'left'
        c = [(p + q) / 2 for p, q in zip(a, b)]
        if max(c) - min(c) < 2: return 'center'
        if max(b) - min(b) < 1.5: return 'right'
        return 'left'
    r = min((s for s in shapes if s.contains(pymupdf.Rect(ln['bbox']))), key=lambda s: s.get_area(), default=None)
    # a label centred in its shape; not when other lines in the shape start at its x and are not centred (5-ways-banking
    # p2 2026-12-09: the longest contents entry sat centred in the card by chance and was re-set 14 pt right of the list)
    if r and abs((x0 + x1) / 2 - (r.x0 + r.x1) / 2) < 2 and x0 - r.x0 > 6 and not any(
            r.contains(o) and abs(o.x0 - x0) < 1 and abs((o.x0 + o.x1) / 2 - (x0 + x1) / 2) > 2 for o in map(pymupdf.Rect, others)):
        return 'center'
    # every line its own block (fan-engagement p3, p5, p6 2026-12-15: centred and right-aligned lines were re-set left)
    if len(near) > 1 and all(abs(o.x0 - near[0].x0) > 3 for o in near[1:]):
        if any(abs((o.x0 + o.x1) - (near[0].x0 + near[0].x1)) < 4 for o in near[1:]): return 'center'
        if any(abs(o.x1 - near[0].x1) < 1.5 for o in near[1:]): return 'right'
    return 'left'


def baselines(span):
    """The span's characters in runs that share a baseline."""
    return [list(g) for _, g in itertools.groupby(span['chars'], key=lambda c: round(c['origin'][1]))]


def ink_box(line):
    """The line's box without its spaces (a trailing space moves the right edge and the centre)."""
    r = pymupdf.Rect()
    for s in line['spans']:
        for c in s['chars']:
            if not c['c'].isspace(): r |= pymupdf.Rect(c['bbox'])
    return r


def neighbours(ln, lines):
    """[ink box of ln, ink boxes of the lines of about its size right above / below it]."""
    r = ink_box(ln); out = [r]
    for o in lines:
        q = ink_box(o) if o is not ln else r
        if o is ln or q.is_empty or not 0.6 < q.height / max(r.height, 1e-3) < 1.6: continue
        if min(q.x1, r.x1) > max(q.x0, r.x0) and q.y0 != r.y0 and max(q.y0 - r.y1, r.y0 - q.y1) < 0.9 * r.height \
                and abs((q.y0 + q.y1) - (r.y0 + r.y1)) > r.height: out.append(q)
    return out


def gaps(line):
    """Source distance between words (end of a word's last glyph to the next word's first)."""
    out, prev, sp = [], None, False
    for s in line.get('spans', []):
        for c in s.get('chars', []):
            if c['c'].isspace(): sp = True; continue
            if sp and prev: out.append(c['origin'][0] - prev['bbox'][2])
            prev, sp = c, False
    return out


def words_of(line):
    """([[(char, origin, span), ...] per word], [source gap before each word]) from a rawdict line. The gap runs from
    the previous word's last glyph to this word's first: a space, or more where something sits in it."""
    out, cur, prev, pre, end = [], [], None, [], None
    for s in line['spans']:
        for c in s['chars']:
            # a space char, or a gap the source made by position only ("IZO™" + moved pen + "Internet")
            # a control char (U+0003 around "in calls made to the", winning p11 2026-12-08) is blank: drawn, it is a box
            blank = c['c'].isspace() or c['c'] < ' '
            if blank or (cur and prev and c['origin'][0] - prev['bbox'][2] > 0.2 * s['size']):
                if cur: out.append(leader(cur, end)); cur = []
            if not blank:
                if not cur: pre.append(c['origin'][0] - end if end is not None else 0.0)
                cur.append((c['c'], c['origin'], s)); end = c['bbox'][2]
            prev = c
    if cur: out.append(leader(cur, end))
    return out, pre


def leader(w, end):
    """A TOC dot leader keeps the source's width: Trebuchet's '.' is ~2x Gotham Book's, so 176 dots ran off the page and
    pushed the page numbers away (industry-paper p2 2026-12-10). Dots are trimmed until the run fits; they carry no text.
    The page number glued to the dots ("....3", joined from its own block) is part of the run and stays."""
    t = ''.join(ch for ch, _, _ in w)
    if not re.fullmatch(r'\.{4,}\d*', t): return w
    n = len(t.rstrip('0123456789'))   # dots
    while n > 1 and wlen(w) > end - w[0][1][0] + 0.5: w = w[:n - 1] + w[n:]; n -= 1
    return w


# characters Trebuchet (and the Segoe fallback) has no glyph for -> the same-looking one (Cavell 2026-12-07: the
# non-breaking hyphen U+2011 came out as '.', "in.depth")
SUB = str.maketrans({'‑': '-', '‐': '-'})


def wlen(w): return sum(glyph_font(s, ch.translate(SUB))[2].text_length(ch.translate(SUB), s['size']) for ch, _, s in w)


def own_column(lines, ln):
    """ln starts a text column: 3+ lines of its block share its left edge."""
    return sum(abs(o['bbox'][0] - ln['bbox'][0]) < 0.5 for o in lines) >= 3


def plan_line(line, how, boxes=()):
    """[(x, word)] new start of every word. boxes: small shapes on the page (figure boxes)."""
    ws, pre = words_of(line)
    if not ws: return []
    size = max(s['size'] for s in line['spans'])
    # the space of the smaller neighbour: a 17 pt "60%" set every gap of its 10 pt line to 17 pt spaces (video-intelligence p2)
    sps = [treb(w[0][2])[2].text_length(' ', min(w[0][2]['size'], ws[max(0, k - 1)][-1][2]['size'])) for k, w in enumerate(ws)]
    # a gap wider than 1.5 spaces holds something (secure-ai p3: a drawn arrow in "(pilot → production)"): kept as is
    gaps = [g if g > 1.5 * sp else sp for g, sp in zip(pre, sps)]
    # the text after a list bullet keeps its source start: Trebuchet's wider bullet pushed it off the lines below (mobility2 2026-12-15)
    bullet = len(ws) > 1 and ''.join(c for c, _, _ in ws[0]) == '•' and gaps[1] > sps[1]
    if bullet: gaps[1] = sps[1]
    # tab-like gaps (> 1.5 em): each part keeps its own source start, laid out left; so does a run that turns white or
    # stops being white (a label box in a heading, carpet-bombing p1 2026-12-11: "DDOS ATTACKS" slid off its box)
    col = lambda k: ws[k][0][2].get('color')
    parts, cur = [], [0]
    # a figure in its own drawn box ("[900+ TB] of data", connected-vehicles p5 2026-12-14): the box stays, Trebuchet runs
    # shorter, so the words after it slid into the box: the boxed word and the word after it keep their source start
    box = lambda k: next((i for i, b in enumerate(boxes) if b.contains(pymupdf.Point(ws[k][0][1][0] + 1, ws[k][0][1][1] - 2))), None)
    for k in range(1, len(ws)):
        if pre[k] > 1.5 * size or (bullet and k == 1) or (boxes and box(k) != box(k - 1)) or (size >= 14 and col(k) != col(k - 1) and 0xFFFFFF in (col(k), col(k - 1))): parts.append(cur); cur = [k]
        else: cur.append(k)
    parts.append(cur)
    if len(parts) > 1: how = 'left'
    out = []
    for p in parts:
        widths = [wlen(ws[k]) for k in p]; total = sum(widths) + sum(gaps[k] for k in p[1:])
        x0 = ws[p[0]][0][1][0]
        last = ws[p[-1]][-1]; x1 = line['bbox'][2] if len(parts) == 1 else last[1][0] + last[2]['size'] * 0.5
        if how == 'center': x = (x0 + x1) / 2 - total / 2
        elif how == 'right': x = x1 - total
        else: x = x0 if not out else max(x0, out[-1][0] + wlen(out[-1][1]) + gaps[p[0]])   # never over the part before
        spread = (x1 - x0 - total) / (len(p) - 1) if how == 'justify' and len(p) > 1 else 0
        for n, (k, wd) in enumerate(zip(p, widths)):
            if n: x += gaps[k] + spread
            out.append((x, ws[k])); x += wd
        # a TOC leader ("....3") is refilled to end where the source line ends: page numbers stay right-aligned
        lw = out[-1][1]
        if len(p) > 1 and how == 'left' and re.fullmatch(r'\.{4,}\d*', ''.join(ch for ch, _, _ in lw)):
            num = [c for c in lw if c[0] != '.']; dots = [lw[0]]
            while wlen(dots * 2 + num) <= x1 - out[-1][0]: dots *= 2
            while wlen(dots + [lw[0]] + num) <= x1 - out[-1][0]: dots.append(lw[0])
            out[-1] = (x1 - wlen(dots + num), dots + num)
    return out


SYM = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts', 'seguisym.ttf')   # glyphs Trebuchet lacks (→)
_SYM = []


def glyph_font(span, ch):
    """Trebuchet, or Segoe UI Symbol for a character Trebuchet has no glyph for (secure-ai p3 "pilot → production")."""
    t = treb(span)
    if ch.isspace() or t[2].has_glyph(ord(ch)): return t
    if not _SYM: _SYM.append((SYM, 'Sseguisym', pymupdf.Font(fontfile=SYM)))
    return _SYM[0]


def draw_word(page, x, w):
    run, rs, rf = '', None, None
    def flush(x):
        if not run: return x
        ff, fname, fo = rf
        col = tuple(((rs['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
        page.insert_text((x, ry), run, fontsize=rs['size'], fontfile=ff, fontname=fname, color=col,
                         fill_opacity=rs.get('alpha', 255) / 255)
        if rs.get('_ul'):
            page.draw_line((x, ry + rs['_ul'][0]), (x + fo.text_length(run, rs['size']), ry + rs['_ul'][0]), color=col, width=rs['_ul'][1])
        return x + fo.text_length(run, rs['size'])
    for ch, o, s in w:   # one insert per run of same style and font (a superscript keeps its own raised baseline)
        ch = ch.translate(SUB); f = glyph_font(s, ch)
        if s is not rs or f is not rf:
            x = flush(x); run, rs, rf, ry = '', s, f, o[1]
        run += ch
    flush(x)


def hidden_runs(page):
    """Text the page never shows: clipped away by a clip path or set outside the page (multichannel p9 2026-12-09:
    carousel slides behind the phone screen; e-book p13: a stray code at x=960). MuPDF's default extraction skips it
    (TEXT_CLIP), so it stayed in the source font and the font check failed. -> [(span, chars)] runs, re-set in
    Trebuchet as invisible text in the same place (nothing visible changes, extraction still reads the words)."""
    key = lambda c: (round(c['origin'][0], 1), round(c['origin'][1], 1), c['c'])
    shown = {key(c) for b in page.get_text('rawdict')['blocks'] for l in b.get('lines', []) for s in l['spans'] for c in s['chars']}
    out = []
    for b in page.get_text('rawdict', flags=pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_CLIP)['blocks']:
        for l in b.get('lines', []):
            # shortcut: rotated and Type3 hidden text is left as it is; handle it when a PDF fails the font check on it
            if abs(l['dir'][1]) > 0.05: continue
            for s in l['spans']:
                if keep(s) or foreign(s) or type3(s): continue
                ch, i = s['chars'], 0
                for hid, g in itertools.groupby(ch, key=lambda c: key(c) not in shown):
                    g = list(g); i += len(g)
                    # a word cut by the clip edge ("VAILS|BURG"): the neighbouring shown glyph, so the hidden part is
                    # drawn against the re-set shown part and extraction still reads one word
                    near = lambda c: c if c and not c['c'].isspace() else None
                    if hid and any(not c['c'].isspace() for c in g):
                        out.append((s, g, near(ch[i - len(g) - 1] if i > len(g) else None), near(ch[i] if i < len(ch) else None)))
    return out


def swap_page(page):
    hid = hidden_runs(page)
    cs = page.read_contents()
    clip_text = bool(re.search(rb'(?<![\d.])[4-7]\s+Tr(?![A-Za-z])', cs))
    # text filled with a pattern ("/P2 scn": gradient headings, managed-sase p1-p3 2026-12-11) reads alpha 0 to MuPDF and was
    # re-set as hidden text: the headings vanished. A line that reads alpha 0 but shows ink is re-set in the palette blue
    # nearest its rendered ink (Trebuchet cannot be filled with the gradient)
    pattern_text = bool(re.search(rb'/[^\s/\[\]()<>]+\s+scn\b', cs))
    shapes = [d['rect'] for d in page.get_drawings() if d['rect'].get_area() < 0.25 * page.rect.get_area()]
    # figure boxes: filled, or with straight sides; the open curves of a wavy grid spread every word (video-intelligence p4)
    boxy = [d['rect'] for d in page.get_drawings() if d.get('fill') or any(i[0] != 'c' for i in d['items'])]
    todo, strips, frags, vert, slant = [], [], [], [], []
    raw = page.get_text('rawdict')['blocks']
    # glyphs drawn again over earlier glyphs of the same span (ucc-cx p2 2026-12-10: "1." then "1," at the same x reads
    # "1,"; re-set in a row it became "1.1,"): the later run is what shows, the overprinted chars are dropped
    for b in raw:
        for l in b.get('lines', []):
            for sp in l['spans']:
                kept = []
                for c in sp.get('chars') or []:
                    w = c['bbox'][2] - c['bbox'][0]
                    if kept and not c['c'].isspace() and not unicodedata.combining(c['c'][:1] or 'a') and w > 0 and c['bbox'][0] < kept[-1]['bbox'][2] - 0.5 * w \
                            and abs(c['origin'][1] - kept[-1]['origin'][1]) < 0.5:
                        while kept and kept[-1]['bbox'][0] >= c['bbox'][0] - 0.3: kept.pop()
                    kept.append(c)
                if sp.get('chars') and len(kept) < len(sp['chars']): sp['chars'] = kept
    # a list number or bullet the source gives no character for (fix_tounicode.py: private-use codes; mobile-first p6/p23/
    # p25 2026-12-08) starts its line in the same span as the words: split off, it is an icon like a badge (drawn as the
    # source draws it) and the words after it are re-set
    pua = lambda c: '\uE000' <= c['c'] <= '\uF8FF'
    # an underlined run inside a Type3 line (mobile-first p4/p6/p8 2026-12-08: bold underlined link figures came out
    # plain): a span of its own, so weigh() reads its weight, and its rule is drawn again under the re-set words
    rules = [d['rect'] for d in page.get_drawings() if d['rect'].height <= 1.5 and d['rect'].width >= 6]
    for b in raw:
        for l in b.get('lines', []):
            out = []
            for sp in l['spans']:
                ch = sp.get('chars') or []
                if not type3(sp) or not ch: out.append(sp); continue
                base, mid = ch[0]['origin'][1], lambda c: (c['bbox'][0] + c['bbox'][2]) / 2
                ul = lambda c: next((r for r in rules if 0 < (r.y0 + r.y1) / 2 - base < 0.3 * sp['size']
                                     and r.x0 - 0.5 <= mid(c) <= r.x1 + 0.5), None)
                # icons anywhere in the span (omnichannel p2 2026-12-09: "Disney", a bullet before and a mark
                # after the words: the words still held an icon code and were never re-set); a space after an icon goes with it
                lab, prev = [], False
                for c in ch: prev = pua(c) or (c['c'].isspace() and prev); lab.append(prev)
                parts, k = [], 0
                for ic, g in itertools.groupby(lab):
                    n = len(list(g)); seg = ch[k:k + n]; k += n
                    parts += [(None, seg)] if ic else [(r, list(x)) for r, x in itertools.groupby(seg, key=ul)]
                if len(parts) == 1 and parts[0][0] is None: out.append(sp); continue
                for r, part in parts:
                    box = pymupdf.Rect(part[0]['bbox'])
                    for c in part[1:]: box |= c['bbox']
                    out.append(dict(sp, chars=part, bbox=tuple(box), origin=part[0]['origin'],
                                    _ul=r and ((r.y0 + r.y1) / 2 - base, max(r.height, 0.5))))
            l['spans'] = out
    for b in raw:   # a glyph over twice the line's size is a line of its own, kept as drawn like an icon (air-asia p2
        # 2026-12-09: the 170 pt quote mark on the quote's last line: the words were justified out to it and the mark was lost)
        new = []
        for l in b.get('lines', []):
            sz = [s['size'] for s in l['spans'] if s.get('chars') and ''.join(c['c'] for c in s['chars']).strip()]
            big = lambda s: sz and s['size'] > 2 * min(sz)
            if not sz or not any(big(s) for s in l['spans']): new.append(l); continue
            for part in ([s for s in l['spans'] if not big(s)], [dict(s, _icon=True) for s in l['spans'] if big(s)]):   # the mark: kept as drawn
                if not part: continue
                r = pymupdf.Rect(part[0]['bbox'])
                for s in part[1:]: r |= s['bbox']
                new.append(dict(l, spans=part, bbox=tuple(r)))
        if 'lines' in b: b['lines'] = new
    weigh(page, [sp for b in raw for l in b.get('lines', []) for sp in l['spans'] if type3(sp) and sp['chars']])
    for b in raw:   # an underlined figure ("58.26%", "17%": thin numerals) is bold when clearly heavier than its own line
        for l in b.get('lines', []):
            rest = [s['_w'] for s in l['spans'] if '_w' in s and not s.get('_ul') and len(s['chars']) > 3]
            for s in l['spans']:
                if s.get('_ul') and rest and s.get('_w', 0) >= 1.12 * max(rest): s['_bold'] = True
    bold_words(page, raw)
    variable_weights(page, raw)
    t3boxes = outline_boxes(raw)   # before icon spans are dropped from the lines below
    for sp in (sp for b in raw for l in b.get('lines', []) for sp in l['spans'] if sp.get('_label')):   # its icon stays (not in
        sp.update(_icon=False, _bold=False, alpha=0, color=0xFFFFFF)   # t3boxes); its words are set again, invisible, for extraction
    for b in raw:
        lines = [l for l in b.get('lines', []) if l['spans'] and any(s['chars'] for s in l['spans'])]
        # icon glyphs of a Type3 line stay where they are: the line is planned without them (their gap is kept)
        for l in lines:
            if any(icon(sp) for sp in l['spans']): l['spans'] = [sp for sp in l['spans'] if not icon(sp)] or l['spans']
        # up to 3 degrees off level counts as level (mobile-first p1 2026-12-08: the tilted "BUY" button label lost its
        # outline and its text and was never redrawn)
        frags += [(lines, i, dict(ln)) for i, ln in enumerate(lines) if abs(ln['dir'][1]) <= 0.05 and ln['dir'][0] > 0]
        # vertical labels (build-vs-partner p3 "AGENT LAYER" 2026-12-07 stayed Gotham): re-set along their own direction
        vert += [ln for ln in lines if abs(ln['dir'][0]) <= 0.01 and not any(keep(sp) or foreign(sp) for sp in ln['spans'] if sp['chars'])]
        # text on a curve or slant (tc-india-vno p4 2026-12-09: the ring of service names stayed Gotham): each glyph is
        # re-set on its own origin and angle, so the source's placement along the path is kept
        slant += [ln for ln in lines if abs(ln['dir'][0]) > 0.01 and (abs(ln['dir'][1]) > 0.05 or ln['dir'][0] < 0   # upside-down too
                  # spaces at the flat top of a ring (india-voice p3): under 3 degrees, but the level path skips a space-only line
                  or abs(ln['dir'][1]) > 0.001 and all(c['c'].isspace() for sp in ln['spans'] for c in sp['chars']))
                  and not any(keep(sp) or foreign(sp) or type3(sp) for sp in ln['spans'] if sp['chars'])]
    # one visual line split over blocks (an earlier text edit redrew its tail): join it, or the swapped head
    # shrinks and leaves a gap before the tail (whitepaper p5 "backbone,      Core Connectivity")
    # a raised mark the extractor reads as a line of its own (safepass p1 2026-12-14: "SafePass" + raised "TM" + " 3.0";
    # the re-set words closed up and " 3.0" ran into the TM left in place): it joins its host line in x order, so the
    # mark is laid out with the word before it (draw_word keeps its raised baseline)
    txt = lambda ln: ''.join(c['c'] for s in ln['spans'] for c in s['chars']).strip()
    for f in [f for f in frags if txt(f[2]) in ('TM', '™', '®', 'SM', '℠')]:
        m = f[2]; ms = m['spans'][0]; mx = m['bbox'][0]
        host = next((h[2] for h in frags if h is not f and txt(h[2]) not in ('TM', '™', '®', 'SM', '℠')
                     and ms['size'] < 0.6 * h[2]['spans'][0]['size']
                     and 0 < h[2]['spans'][0]['origin'][1] - ms['origin'][1] < h[2]['spans'][0]['size']
                     and h[2]['bbox'][0] < mx < h[2]['bbox'][2] + h[2]['spans'][0]['size']), None)
        if not host: continue
        before, after = [], []
        for s in host['spans']:
            a = [c for c in s['chars'] if c['origin'][0] < mx]; b = [c for c in s['chars'] if c['origin'][0] >= mx]
            if a: before.append(dict(s, chars=a) if b else s)
            if b: after.append(dict(s, chars=b, origin=b[0]['origin']) if a else s)
        host['spans'] = before + m['spans'] + after
        host['bbox'] = tuple(pymupdf.Rect(host['bbox']) | m['bbox'])
        frags.remove(f)
    frags0 = list(frags)
    frags.sort(key=lambda f: (round(f[2]['spans'][0]['origin'][1]), f[2]['bbox'][0]))
    joined = []
    for f in frags:
        p = joined[-1][2] if joined else None
        size = f[2]['spans'][0]['size']
        # (the largest span's size: a raised TM joined above is no size of its own, safepass p1 2026-12-14)
        # same size only: a big list numeral on the heading's baseline is no part of it (holiday p4/p7 2026-12-09: "1" +
        # "CHANNELS EASY" joined; the joined box covered the line above, which was then drawn invisible)
        if p and abs(p['spans'][0]['origin'][1] - f[2]['spans'][0]['origin'][1]) < 1 \
                and max(size, ps := max(x['size'] for x in p['spans'])) < 1.5 * min(size, ps) \
                and -1 < f[2]['bbox'][0] - p['bbox'][2] < size \
                and not (f[0] is not joined[-1][0] and own_column(f[0], f[2]) and own_column(joined[-1][0], p)):   # side-by-side cards (ultra-live-vdn p1 2026-12-15)
            p['spans'] = p['spans'] + f[2]['spans']; p['bbox'] = tuple(pymupdf.Rect(p['bbox']) | f[2]['bbox'])
        else: joined.append(f)
    # draw in the source reading order (block by block), not baseline order: text extraction and the portal read
    # the stream order, and baseline order interleaves columns (whitepaper p8 "uptime, an / Cloud-native")
    order = {id(f[2]): k for k, f in enumerate(frags0)}
    joined.sort(key=lambda f: order[id(f[2])])
    # the joined copy stands for its line in the block (vpn-dia p1 2026-12-10: the shrink below missed an edited tail
    # "been a sharp increase", left at 12 pt beside a 10.8 pt head, and it ran out of its panel)
    for lines, i, ln in joined: lines[i] = ln
    # a narrow source face (Cavell's serif, 2026-12-08) is wider in Trebuchet: its quotes ran into the next panel. A block
    # whose widest re-set line would pass its source width is set smaller, all lines alike (at most 20 %)
    seen = set()
    for lines, i, ln in joined:
        if id(lines) in seen: continue
        seen.add(id(lines)); f = 1.0; hit = []
        for l in lines:
            if abs(l['dir'][1]) > 0.05 or any(foreign(s) for s in l['spans'] if s['chars']) or all(keep(s) for s in l['spans']): continue
            pl = plan_line(l, 'left')
            if not pl: continue
            old = l['bbox'][2] - pl[0][0]; new = pl[-1][0] + wlen(pl[-1][1]) - pl[0][0]
            if old > 20 and new > old * 1.01: f = min(f, old / new); hit.append((l, old / new))
            # a word before a gap that holds something must not grow into it (Genesys p14 2026-12-09: "spend      hours"
            # with "5.5" laid in the gap; the wider re-set "spend" ran into the 5)
            ws, pre = words_of(l)
            spc = treb(ws[0][0][2])[2].text_length(' ', max(s['size'] for s in l['spans'])) if ws else 0
            for k in range(len(ws) - 1):
                if pre[k + 1] > 1.5 * spc:
                    srcw = ws[k + 1][0][1][0] - pre[k + 1] - ws[k][0][1][0]; nw = wlen(ws[k])
                    gap = pymupdf.Rect(ws[k][0][1][0] + srcw, l['bbox'][1], ws[k + 1][0][1][0], l['bbox'][3])
                    held = any(gap.intersects(c['bbox']) for l2 in lines if l2 is not l for s in l2['spans'] for c in s['chars'] if not c['c'].isspace())
                    if held and srcw > 5 and nw > srcw * 1.01: f = min(f, srcw / nw); hit.append((l, srcw / nw))
        if f < 1:
            # lines of the size that needed it only (cx-ebook p2 2026-12-10: the 36 pt stat "57%" shares a block with the
            # 16 pt card text; shrunk with it, it was smaller than "86%"/"32%" and its "%" stood apart, read as "57 %")
            big = lambda l: max((s['size'] for s in l['spans'] if s['chars']), default=0)
            # a line beside the one that needed it on the same row is no wrapped line of it (connected-healthcare footer
            # 2026-12-14: the page number "2" shrank with the title); a block that is one row (footer title, page number,
            # URL) may go to 70 %: a condensed source face is ~35 % narrower than Trebuchet, and at 80 % the title still
            # ran under the page-number box
            row = lambda a, b: min(a['bbox'][3], b['bbox'][3]) - max(a['bbox'][1], b['bbox'][1]) > 0.5 * min(a['bbox'][3] - a['bbox'][1], b['bbox'][3] - b['bbox'][1])
            one_row = all(row(x, lines[0]) for x in lines)
            for l in lines:
                fl = min((g for h, g in hit if (h is l or not row(h, l)) and max(big(l), big(h)) < 1.5 * min(big(l), big(h))), default=1.0)
                for s in l['spans']: s['size'] *= max(fl, 0.7 if one_row else 0.8)
    # a line under a later one in the same place was covered in the source (winning p12: page number "02" under the
    # tile, "10" on top): redrawn invisible (opacity 0), or both numbers show; its text stays for extraction
    lb = lambda l: pymupdf.Rect(l['bbox'])
    hidden = {id(ln) for _, _, ln in joined for _, _, o in joined
              # a blank line covers nothing (multichannel p6 2026-12-09: a lone space on the title's baseline hid the title)
              if order[id(o)] > order[id(ln)] and ''.join(s['text'] if 'text' in s else ''.join(c['c'] for c in s['chars']) for s in o['spans']).strip()
              and (lb(ln) & lb(o)).get_area() > 0.6 * max(lb(ln).get_area(), lb(o).get_area()) > 0}   # of both boxes: a big figure's tall box over the small line under it is no cover (multichannel p7 "20%")
    # a line under an opaque fill painted after it (5-ways-banking p4 2026-12-09: an SMS inbox list under the phone
    # screen's white panel showed once re-set, since re-set text is drawn on top): redrawn invisible, its text kept.
    # pictures count too (fan-engagement p3 2026-12-15: last page's title under the full-page photo); shows() below keeps the
    # text a cut-out PNG lets through
    log = page.get_bboxlog()
    opaque = {d['seqno'] for d in page.get_drawings() if 'f' in d['type'] and (d.get('fill_opacity') or 0) >= 0.99}
    # with the character: a covered line and the line shown over it can start at one point (cdn-esd p1 2026-12-15: both
    # intro paragraphs showed); without it as the fallback
    seq = {k: t['seqno'] for t in page.get_texttrace() for ch in t['chars'] for k in ((round(ch[2][0]), round(ch[2][1])), (round(ch[2][0]), round(ch[2][1]), chr(ch[0])))}
    def under(ln):
        cs = [c for s in ln['spans'] for c in s['chars'] if not c['c'].isspace()]
        at = (round(cs[0]['origin'][0]), round(cs[0]['origin'][1])) if cs else None
        s0 = seq.get((*at, cs[0]['c']), seq.get(at)) if cs else None
        if s0 is None: return False
        r = lb(ln) + (0.5, 0.5, -0.5, -0.5)
        return any(r in pymupdf.Rect(b) and (t in ('fill-shade', 'fill-image') or t == 'fill-path' and i in opaque)
                   for i, (t, b) in enumerate(log[s0 + 1:], s0 + 1))
    # ...and shows no ink: a later fill may be see-through (seamless-cx p4 2026-12-09: a band in a transparency group,
    # opacity 1.0 to get_drawings, painted after its text; all its text went invisible). Its box renders the same with
    # the page's text removed. shortcut: text inside form XObjects is not removed for that render, so a covered line in a
    # form would read as invisible; check the render when a PDF has one
    cand = [ln for _, _, ln in joined if not any(type3(s) for s in ln['spans']) and under(ln)]
    if cand:
        import numpy as np
        bare = pymupdf.open(); bare.insert_pdf(page.parent, from_page=page.number, to_page=page.number); bp = bare[0]
        bp.add_redact_annot(bp.rect); bp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        px = lambda pg: (lambda p: np.frombuffer(p.samples, np.uint8).reshape(p.height, p.width, p.n)[..., :3].astype(np.int16))(pg.get_pixmap(dpi=144))
        a, b = px(page), px(bp)
        def shows(ln):
            x0, y0, x1, y1 = (int(v * 2) for v in lb(ln))
            d = np.abs(a[max(0, y0):y1, max(0, x0):x1] - b[max(0, y0):y1, max(0, x0):x1])
            # another line's ink over this box is not this line showing (the heading bar over the covered title); 1 pt more up
            # and down: descenders run past a tight font box (cdn-esd p1 2026-12-15)
            for _, _, o in joined:
                if id(o) in cands: continue
                q = lb(o) + (0, -1, 0, 1); d[max(0, int(q.y0 * 2) - max(0, y0)):max(0, int(q.y1 * 2) + 1 - max(0, y0)), max(0, int(q.x0 * 2) - max(0, x0)):max(0, int(q.x1 * 2) + 1 - max(0, x0))] = 0
            return d.size and d.max() > 24
        cands = {id(ln) for ln in cand}
        # topmost first: a line found to show is another line's ink for those under it (cdn-esd p1 2026-12-15: a see-through
        # picture over the page made every line a candidate, and the hidden intro passed on the shown intro's ink)
        for ln in sorted(cand, key=lambda l: order[id(l)], reverse=True):
            if shows(ln): cands.discard(id(ln))
            else: hidden.add(id(ln))
    # a field of binary digits ("1 0 1 1 0", 20+ lines) is a texture drawn with a blend mode (mitre p1 2026-12-11: re-set,
    # it lost the blend and came out opaque white over the photo): kept as the source draws it
    bits = lambda l: re.fullmatch(r'[01\s]+', ''.join(c['c'] for s in l['spans'] for c in s['chars'])) is not None
    texture = sum(bits(l) for _, _, l in joined) >= 20
    for lines, i, ln in joined:
        if texture and bits(ln): continue
        if all(keep(s) or all(c['c'].isspace() for c in s['chars']) for s in ln['spans']): continue   # a Calibri space alone is no reason
        if any(s['font'] in BAD_T3 for s in ln['spans'] if s['chars']): continue   # part in a kept font: the whole line stays (air-asia p7 "TAking it A Step" + "Further")
        if any(foreign(s) for s in ln['spans'] if s['chars']):
            # the symbol glyphs (a Wingdings bullet) stay where they are; the line's words are re-set around them
            # (liberty p2 2026-12-11: bullet lines were left in Gotham)
            rest = [s for s in ln['spans'] if not (s['chars'] and foreign(s))]
            if not any(''.join(c['c'] for c in s['chars']).strip() for s in rest): continue
            ln = dict(ln, spans=rest)
        # text used as a clipping path (render mode 4-7: the letters are a window onto a picture, juniper p1 2026-12-09:
        # the cover's title and award line are white picture seen through SofiaPro glyphs) is not live text to re-set:
        # taking the glyphs out closed the window and the words vanished from the page
        # span by span: a gradient run-in label shares its line with plain text (managed-sase p2 "Day 0 (Assess):")
        if pattern_text and not any(type3(s) for s in ln['spans']):
            for s in ln['spans']:
                if s['chars'] and s.get('alpha') == 0 and (ink_col := pattern_ink(page, pymupdf.Rect(s['bbox']))) is not None:
                    s['alpha'], s['color'] = 255, ink_col
        if clip_text and all(s.get('alpha') == 0 for s in ln['spans'] if s['chars']) and not any(type3(s) for s in ln['spans']): continue
        # text across the page edge is a print slug (e-book p13/p14 2026-12-09: a stray "B0BC25" colour code split over the
        # spread): kept exactly as the source draws it; check-pdf / compare report it as in the source
        # inked glyphs only (seamless-cx p4 2026-12-09: trailing spaces ran a pull-quote line 0.5 pt past the edge; it stayed Gotham)
        ink = [pymupdf.Rect(c['bbox']) for s in ln['spans'] for c in s['chars'] if not c['c'].isspace()]
        if ink and not all(page.rect.contains(r) for r in ink): continue
        if id(ln) in hidden:
            for s in ln['spans']: s['alpha'], s['color'] = 0, 0xFFFFFF   # invisible: any palette colour
        # a hidden twin of a shown line (the source draws the line twice in one place) is removed, not re-set: re-set, the two
        # copies read different alignments and the hidden one landed 9 pt off (connected-vehicles p6 2026-12-14: the email read twice)
        txt = lambda l: ''.join(c['c'] for s in l['spans'] for c in s['chars']).strip()
        if id(ln) in hidden and any(o is not ln and id(o) not in hidden and txt(o) == txt(ln) and (lb(o) & lb(ln)).get_area() > 0.9 * lb(ln).get_area() > 0
                                    for _, _, o in joined):
            strips += [band(s['bbox'][0], s['bbox'][2], s, 0.2) for s in ln['spans'] if s['chars']]; continue
        how = alignment(lines, i, shapes, [lb(o) for _, _, o in joined if o is not ln],
                        neighbours(ln, [o for _, _, o in joined]) if len(lines) == 1 else ())
        # one word with text right after it (a list numeral before its heading, holiday p4 2026-12-09: the wider
        # Trebuchet "1" ran into "MAKE"): it keeps its right edge
        # only when it would reach that text set left (Genesys p3 2026-12-09: right-aligned "1." started left of its box)
        r = lb(ln); w1 = words_of(ln)[0]
        if how == 'left' and len(w1) == 1 and any(o is not ln and 0 <= lb(o).x0 - r.x1 < r.height and lb(o).y0 < r.y1
                                                  and lb(o).y1 > r.y0 and r.x0 + wlen(w1[0]) > lb(o).x0 - 2 for _, _, o in joined):
            how = 'right'
        figs = [b for b in boxy if 8 < b.height < 3 * max(s['size'] for s in ln['spans']) and b.width < 0.5 * lb(ln).width and b.intersects(lb(ln))]
        todo.append(plan_line(ln, how, figs))
        # one strip per baseline: a leading space 10 pt above its line put the strip there (hard-drives p1 2026-12-15: line kept in Gotham)
        strips += [band(g[0]['bbox'][0], g[-1]['bbox'][2], dict(s, origin=g[0]['origin']), 0.2) for s in ln['spans'] for g in baselines(s)]
    strips += [pymupdf.Rect(sp['bbox']) + (-0.2, -0.2, 0.2, 0.2) for ln in vert for sp in ln['spans'] if sp['chars']]
    strips += [pymupdf.Rect(c['bbox']) for ln in slant for sp in ln['spans'] for c in sp['chars']]   # spaces too: a lone one kept the font
    strips += [band(g[0]['bbox'][0], g[-1]['bbox'][2], dict(s, origin=g[0]['origin']), 0.2) for s, g, _p, _n in hid]
    if not todo and not vert and not slant and not hid: return 0, 0
    if t3boxes:   # Type3 text and its outline copy: a pass of its own (thin strips must never remove line art)
        # a small shape inside a line's box that touches no character is art between the words, not a glyph outline
        # (banca-widiba p8 form check-boxes "Gender: [] Male [] Female" were removed with the line): redrawn after
        chars = [pymupdf.Rect(c['bbox']) + (0.5, 0.5, -0.5, -0.5) for b in raw for l in b.get('lines', [])
                 for sp in l['spans'] if type3(sp) for c in sp['chars'] if not c['c'].isspace()]
        boxes = [d for d in page.get_drawings() if 2 <= d['rect'].width and 2 <= d['rect'].height and d['rect'].get_area() < 400
                 and any(d['rect'] in r for r in t3boxes) and not any(d['rect'].intersects(c) for c in chars)]
        # boxes that overlap go in separate passes, biggest first: applied together, MuPDF kept the part of a paragraph's
        # outline path under a second line's box (air-asia p7 2026-12-09: a clipped "Dinesh, Lead" line over the paragraph,
        # the old words stayed under the re-set ones)
        todo_boxes = sorted(t3boxes, key=lambda r: -r.get_area())
        while todo_boxes:
            take = []
            for r in todo_boxes:
                if not any(r.intersects(t) for t in take): take.append(r)
            todo_boxes = [r for r in todo_boxes if not any(r is t for t in take)]
            for r in take: page.add_redact_annot(r, fill=False)
            redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        for d in boxes: redraw(page, d)
    for r in strips: page.add_redact_annot(r, fill=False)
    redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
           text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    if any(type3(sp) for ws in todo for _, w in ws for _c, _o, sp in w) or any(type3(sp) for ln in vert for sp in ln['spans']):
        print(f'  p{page.number + 1}: {strip_type3(page.parent, page)} Type3 text run(s) removed')
    tried = {(round(o[0]), round(o[1]), ch) for words in todo for _, w in words for ch, o, _s in w}
    left = {(round(o[0]), round(o[1]), c) for c, o in old_chars(page)} & tried
    n = 0
    for ln in vert:
        up = ln['dir'][1] < 0; o = None
        # Trebuchet runs shorter: keep the label's centre (a label on a column edge is centred on it)
        W = sum(glyph_font(sp, 'a')[2].text_length(''.join(c['c'] for c in sp['chars']), sp['size']) for sp in ln['spans'])
        # ...or longer (Genesys p27 2026-12-09: a brush-script "SUMMARY" re-set ran under the white panel): set smaller to
        # the source length, at most 40 %
        H = pymupdf.Rect(ln['bbox']).height
        if W > H * 1.01:
            f = max(H / W, 0.6); W *= f
            for sp in ln['spans']: sp['size'] *= f
        shift = (H - W) / 2
        for sp in ln['spans']:
            t = ''.join(c['c'] for c in sp['chars']).translate(SUB)
            if not t: continue
            if o is None: o0 = sp['chars'][0]['origin']; o = (o0[0], o0[1] - shift) if up else (o0[0], o0[1] + shift)
            ff, fname, fo = glyph_font(sp, t.strip()[:1] or ' ')
            col = tuple(((sp['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
            page.insert_text(o, t, fontsize=sp['size'], fontfile=ff, fontname=fname, color=col, rotate=90 if up else 270)
            w = fo.text_length(t, sp['size']); o = (o[0], o[1] - w) if up else (o[0], o[1] + w)
        n += 1
    for ln in slant:
        dx, dy = ln['dir']
        for sp in ln['spans']:
            col = tuple(((sp['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
            for c in sp['chars']:
                if c['c'].isspace(): continue
                ff, fname, _fo = glyph_font(sp, c['c'])
                o = pymupdf.Point(c['origin'])
                page.insert_text(o, c['c'].translate(SUB), fontsize=sp['size'], fontfile=ff, fontname=fname, color=col,
                                 morph=(o, pymupdf.Matrix(dx, -dy, dy, dx, 0, 0)))
        n += 1
    # a hidden part of a cut word is drawn inside the word (opacity 0), in its stream place: drawn apart, extraction
    # read it as a line of its own ("VAILS" + "BURG")
    k1 = lambda o: (round(o[0], 1), round(o[1], 1))
    inv = lambda s, g: [(c['c'], c['origin'], hs) for hs in [dict(s, alpha=0, _ul=None)] for c in g]
    post = {k1(p['origin']): r for r in hid for s, g, p, _n in [r] if p}
    pre = {k1(nx['origin']): r for r in hid for s, g, p, nx in [r] if nx and not p}
    used = set()
    for words in todo:
        if any((round(o[0]), round(o[1]), ch) in left for _, w in words for ch, o, _s in w):
            continue   # its glyphs are still there (e.g. inside a form the redaction did not reach): never draw twice
        for k, (x, w) in enumerate(words):
            a, b = pre.get(k1(w[0][1])), post.get(k1(w[-1][1]))
            if a: x -= wlen(inv(*a[:2])); w = inv(*a[:2]) + w; used.add(id(a))
            if b: w = w + inv(*b[:2]); used.add(id(b))
            words[k] = (x, w)
        for k, (x, w) in enumerate(words):   # real space chars between words: text extraction needs them
            if k == len(words) - 1: draw_word(page, x, w); continue
            sp = w[-1][2]   # the space after an underlined run is underlined only when the next word is too
            draw_word(page, x, w + [(' ', w[-1][1], sp if not sp.get('_ul') or words[k + 1][1][0][2].get('_ul') else dict(sp, _ul=None))])
        n += 1
    for r in hid:   # the rest: render mode 3, invisible as the source shows it
        if id(r) in used: continue
        s, g = r[:2]; t = ''.join(c['c'] for c in g).translate(SUB).strip()
        ff, fname, _ = glyph_font(s, t[:1])
        page.insert_text(g[0]['origin'], t, fontsize=s['size'], fontfile=ff, fontname=fname, render_mode=3)
    return n, len(left)


def old_chars(page):
    for b in page.get_text('rawdict')['blocks']:
        for l in b.get('lines', []):
            for s in l['spans']:
                if not foreign(s):   # every glyph we are about to redraw, Trebuchet ones too
                    for c in s['chars']:
                        if not c['c'].isspace(): yield c['c'], c['origin']


def drop_undefined(data, have):
    """Text shown in a font the resources do not define is invalid PDF: MuPDF draws nothing, pdf.js/Acrobat draw a
    fallback Helvetica (kubernetes p2: clipped TOC dot leaders in /T1_0). Drop those show operators, keep the rest."""
    out, ops, font, stack, n = [], [], None, [], 0
    for m in TOK.finditer(data):
        kind, tok = m.lastgroup, m.group()
        if kind in ('ws', 'com'): (ops if ops else out).append(tok); continue
        if kind != 'op': ops.append(tok); continue
        if tok == b'BI':  # inline image: copy the rest unchanged (rare in text pages)
            out += ops + [tok, data[m.end():]]; return b''.join(out), n
        if tok == b'q': stack.append(font)
        elif tok == b'Q': font = stack.pop() if stack else None
        elif tok == b'Tf': font = next((t for t in ops if t.startswith(b'/')), font)
        if tok in (b'Tj', b'TJ', b"'", b'"') and font and font[1:] not in have:
            n += 1; out.append(b' T* ' if tok in (b"'", b'"') else b' ')  # ' and " also move to the next line
        else: out += ops + [tok]
        ops = []
    return b''.join(out + ops), n


def main(src, dst, pages=None):
    """pages: "4,7" = only those pages (run.sh/triage: the pages whose edits hit a font with no installed file; a
    full early swap re-wrapped paragraphs elsewhere, vayu-edge-brief p6 2026-12-07)"""
    doc = pymupdf.open(src)
    MEDIUM_BODY.clear(); MEDIUM_BODY.update(medium_body(doc))
    BAD_T3.clear(); BAD_T3.update(bad_type3(doc))
    if BAD_T3: print(f'  Type3 font(s) with a text map that is not the printed text, kept as they are: {", ".join(sorted(BAD_T3))}')
    tot, left = 0, 0
    only = {int(p) for p in pages.split(',') if p} if pages else None
    saved = {page.number: page.get_links() for page in doc}
    for page in doc:
        if only and page.number + 1 not in only: continue
        have = {f[4].encode() for f in page.get_fonts()}
        for x in page.get_contents():
            new, k = drop_undefined(doc.xref_stream(x), have)
            if k: doc.update_stream(x, new); print(f'  p{page.number + 1}: {k} text run(s) in an undefined font removed')
        n, l = swap_page(page); tot += n; left += l
        if l: print(f'  p{page.number + 1}: {l} glyph(s) in a non-brand font could not be removed: left as they are')
    # links back on fresh Page objects: two redaction passes on one page (Type3 boxes, then strips) lost the second
    # pass's links on the stale page (banca-widiba p11 2026-12-07: both tatacommunications.com links)
    page = None
    key = lambda l: (l.get('uri'), l.get('page'), tuple(round(v, 1) for v in l['from']))
    for pno, links in saved.items():
        pg = doc[pno]; have = {key(l) for l in pg.get_links()}
        for l in links:
            if key(l) not in have: pg.insert_link({k: v for k, v in l.items() if k in LINK_KEYS}); have.add(key(l))
        pg = None
    doc.subset_fonts(); fix_hyphens(doc)
    doc.save(dst, garbage=3, deflate=True)
    print(f'font swap: {tot} line(s) re-set in Trebuchet MS -> {dst}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    L = lambda xs: {'bbox': (xs[0], 0, xs[1], 10)}
    C = lambda x0, g: {'size': 10, 'chars': [{'c': 'a', 'origin': (x0, 0), 'bbox': (x0, 0, x0 + 5, 9)}, {'c': ' '},
                                 {'c': 'b', 'origin': (x0 + 5 + g, 0), 'bbox': (0, 0, 0, 0)}]}
    J = lambda xs, g: {'bbox': (xs[0], 0, xs[1], 10), 'spans': [C(xs[0], g)]}
    assert alignment([J((10, 100), 3), J((10, 100), 3), J((10, 60), 3)], 0, []) == 'left'      # ends line up by chance
    assert alignment([J((10, 100), 3), J((10, 100), 5), J((10, 60), 3)], 0, []) == 'justify'
    assert alignment([J((10, 100), 3), J((10, 100), 5)] + [J((10, 60 + k), 3) for k in range(10)], 0, []) == 'left'
    assert alignment([L((20, 80)), L((30, 70))], 0, []) == 'center'
    T = lambda xs, g, sz: {'bbox': (xs[0], 0, xs[1], 10), 'spans': [dict(C(xs[0], g), size=sz)]}
    assert alignment([T((10, 100), 7.5, 30), T((10, 100), 6, 24), T((10, 60), 6, 24)], 1, []) == 'left'   # gen-ai p1 title + subtitle
    card = [pymupdf.Rect(0, 0, 200, 100)]   # one-line blocks in a card: the list's centred-by-chance line stays left
    assert alignment([L((20, 180))], 0, card, [(20, 20, 120, 30)]) == 'left'
    assert alignment([L((20, 180))], 0, card) == 'center'
    R = lambda x0, x1: pymupdf.Rect(x0, 0, x1, 10)   # one-line blocks: aligned as the lines above / below them
    assert alignment([L((20, 180))], 0, [], (), [R(20, 180), R(40, 161)]) == 'center'
    assert alignment([L((20, 180))], 0, [], (), [R(20, 180), R(90, 180)]) == 'right'
    assert alignment([L((20, 180))], 0, [], (), [R(20, 180), R(20, 150), R(90, 180)]) == 'left'
    assert drop_undefined(b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf [(..)] TJ (b) Tj ET', {b'F1'}) == (b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf     ET', 2)
    assert drop_undefined(b'q /F1 9 Tf Q (a) Tj', {b'F1'})[1] == 0   # no font set: left alone
    if sys.argv[1:] == ['selftest']:   # a boxed figure and the word after it keep their source starts
        sp = {'size': 11, 'font': 'Gotham-Book', 'flags': 0, 'color': 0}
        ch = lambda t, x: [{'c': c, 'origin': (x + 8 * i, 20), 'bbox': (x + 8 * i, 10, x + 8 * i + 7.5, 22)} for i, c in enumerate(t)]
        ln = {'bbox': (10, 10, 200, 22), 'spans': [dict(sp, chars=ch('900', 10) + ch(' ', 31) + ch('of', 35) + ch(' ', 48) + ch('data', 52))]}
        xs = [x for x, _ in plan_line(ln, 'left', [pymupdf.Rect(8, 8, 33, 24)])]
        assert xs[0] == 10 and xs[1] == 35 and xs[2] > 35, xs   # without the box "of" starts at ~31, inside it
        assert plan_line(ln, 'left')[1][0] < 33
        big = dict(sp, size=17); mix = {'bbox': (10, 10, 200, 22), 'spans': [dict(big, chars=ch('60', 10)), dict(sp, chars=ch(' ', 26) + ch('of', 29) + ch(' ', 45) + ch('data', 48))]}
        ws = plan_line(mix, 'left'); assert ws[2][0] - ws[1][0] - wlen(ws[1][1]) < 4, ws   # a 10 pt space (3.3), not the figure's (5.1)
        bl = {'bbox': (10, 10, 200, 22), 'spans': [dict(sp, chars=ch('•', 10) + ch(' ', 18) + ch('Need', 28))]}
        assert [x for x, _ in plan_line(bl, 'left')] == [10, 28]   # the text stays at its source start
        col = [L((10, 90)), L((10, 80)), L((10, 70))]; assert own_column(col, col[0]) and not own_column(col, L((60, 90)))
        print('selftest ok'); sys.exit()
    main(*sys.argv[1:4])
