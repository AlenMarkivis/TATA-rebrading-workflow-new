"""Brand font: every live text line that is not in Trebuchet MS is re-set in Trebuchet MS (user 2026-12-04: a Gotham
whitepaper left in Gotham was "a big miss"). Same baselines, sizes, colours, weights (Gotham Medium/Bold/Black ->
Trebuchet Bold) and italics; symbol fonts are kept. Trebuchet is ~10 % narrower than Gotham, so a line never overflows:
each line keeps its alignment (left: same start; centred: same centre; right: same end; justified: same measure, the
spare width goes into the word gaps). Words the source set apart (tab-like gaps) keep their own start.
Old glyphs are removed with thin per-span redaction strips (text only: graphics and images untouched), then redrawn.

  python -P -E tools/inplace/font_swap.py <in.pdf> <out.pdf> [pages, e.g. 4,7]
"""
import itertools, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
import pymupdf
from text_edit import FILES, LINK_KEYS, band, fix_hyphens, redact_keep_links
from recolor import TOK

SYMBOL = ('symbol', 'dingbat', 'wingding')
KEEP = ('trebuchet',) + SYMBOL
_F = {}


def treb(span):
    """(fontfile, resource name, Font) of the Trebuchet style that replaces this span's font."""
    n = span['font'].split('+')[-1].lower()
    bold = span.get('_bold', False) or bool(span['flags'] & 16) or any(w in n for w in ('bold', 'black', 'heavy', 'medium', 'semibold', 'demi'))
    italic = bool(span['flags'] & 2) or 'italic' in n or 'oblique' in n
    stem = {(0, 0): 'trebuc', (1, 0): 'trebucbd', (0, 1): 'trebucit', (1, 1): 'trebucbi'}[(bold, italic)]
    if stem not in _F: _F[stem] = (FILES[stem], 'S' + stem, pymupdf.Font(fontfile=FILES[stem]))   # own name: text_edit's 'F..' is subset
    return _F[stem]


READABLE = set(map(chr, range(32, 127))) | set('’‘“”–—•…®™©°€£₹·×  \n\t')


def type3(span): return span['font'].startswith('Type3')


def icon(span):
    """A Type3 span with a code that is no letter (from-contact p4: the numbered-heading badges read "åê"): an icon
    glyph, drawn as the source draws it."""
    return type3(span) and any(c['c'] not in READABLE for c in span['chars'])


def keep(span):
    # Type3 text (Figma exports, user 2026-12-07 "the font needs to be trebuchet") is re-set like any other font: its
    # ToUnicode is clean, only icon glyphs stay. MuPDF can't redact Type3 text: strip_type3 takes it out of the streams
    return icon(span) or (not type3(span) and any(k in span['font'].lower() for k in KEEP))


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
            if doc.xref_get_key(int(fx), 'Subtype')[1] == '/Type3':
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
                        else: out.append(t_)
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
        if not any(type3(sp) and sp['chars'] and not icon(sp) for l in lines for sp in l['spans']): continue
        ic = [pymupdf.Rect(sp['bbox']) for l in lines for sp in l['spans'] if sp['chars'] and icon(sp)]
        if not ic: out.append(pymupdf.Rect(b['bbox']) + (-3, -2, 2, 2))
        for l in lines:
            sp = [x for x in l['spans'] if x['chars'] and not icon(x)]
            if not sp: continue
            r = pymupdf.Rect(sp[0]['bbox'])
            for x in sp[1:]: r |= x['bbox']
            r += (-3, -2, 2, 2)
            for i in ic:   # never into the badge left of the words: its outline is the badge itself
                if i.y0 < r.y1 and r.y0 < i.y1 and i.x1 <= sp[0]['bbox'][0] + 0.5: r.x0 = max(r.x0, i.x1 + 0.2)
            out.append(r)
    return out


def weigh(page, spans):
    """Type3 names carry no weight and Type3 text no real colour (the visible words are the outline copy): bold = mean
    stroke thickness >= 0.085 em (from-contact p4: body 0.067, headings 0.10); colour = the most common ink colour
    (exact: the recoloured outline fill). Sets span['_bold'] and span['color']."""
    import numpy as np
    if not spans: return
    z = 4; pix = page.get_pixmap(dpi=72 * z)
    rgb = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
    a = rgb.astype(np.int32) @ np.array([299, 587, 114]) // 1000
    log = [(t, pymupdf.Rect(b)) for t, b in page.get_bboxlog()]
    def covered(r):   # its outline is painted over later by a picture or shading
        own = [i for i, (t, b) in enumerate(log) if 'path' in t and not b.is_empty and b in r + (-2, -2, 2, 2)]
        return bool(own) and any(t in ('fill-image', 'fill-shade') and r in b for t, b in log[max(own) + 1:])
    for sp in spans:
        x0, y0, x1, y1 = (int(v * z) for v in sp['bbox'])
        if sp.get('_ul'): y1 = min(y1, int((sp['origin'][1] + sp['_ul'][0] - sp['_ul'][1]) * z))   # the rule is not stroke weight
        c = a[max(0, y0):y1, max(0, x0):x1]
        if c.size == 0: sp['_bold'] = False; continue
        # covered in the source and no ink shows (banca-widiba p11 2026-12-08: a footer line under the band showed
        # once re-set on top): redrawn invisible, its text kept for extraction. Both tests: a same-colour line is not hidden
        if np.abs(c - np.median(c)).max() <= 12 and covered(pymupdf.Rect(sp['bbox'])):
            sp['_bold'] = False; sp['alpha'] = 0; sp['color'] = 0xFFFFFF; continue
        m = (np.abs(c - np.median(c)) > 80)
        per = np.abs(np.diff(m.astype(np.int8), axis=0)).sum() + np.abs(np.diff(m.astype(np.int8), axis=1)).sum()
        sp['_w'] = 2 * m.sum() / max(per, 1) / (sp['size'] * z); sp['_bold'] = bool(sp['_w'] >= 0.08)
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
    """A symbol-font span with a glyph Trebuchet lacks (a '≥' it has is simply re-set)."""
    return symbol(span) and not all(c['c'].isspace() or treb(span)[2].has_glyph(ord(c['c'])) for c in span['chars'])


def alignment(lines, i, shapes):
    """left | center | right | justify for line i of a text block."""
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
            full = sum(abs(q - max(b)) < 1.5 for q in b[:-1])
            if i < len(lines) - 1 and abs(x1 - max(b)) < 1.5 and full >= 2 and len(g) >= 2 and max(g) > 1.15 * min(g) + 0.01:
                return 'justify'
            return 'left'
        c = [(p + q) / 2 for p, q in zip(a, b)]
        if max(c) - min(c) < 2: return 'center'
        if max(b) - min(b) < 1.5: return 'right'
        return 'left'
    r = min((s for s in shapes if s.contains(pymupdf.Rect(ln['bbox']))), key=lambda s: s.get_area(), default=None)
    if r and abs((x0 + x1) / 2 - (r.x0 + r.x1) / 2) < 2 and x0 - r.x0 > 6: return 'center'   # a label centred in its shape
    return 'left'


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
                if cur: out.append(cur); cur = []
            if not blank:
                if not cur: pre.append(c['origin'][0] - end if end is not None else 0.0)
                cur.append((c['c'], c['origin'], s)); end = c['bbox'][2]
            prev = c
    if cur: out.append(cur)
    return out, pre


# characters Trebuchet (and the Segoe fallback) has no glyph for -> the same-looking one (Cavell 2026-12-07: the
# non-breaking hyphen U+2011 came out as '.', "in.depth")
SUB = str.maketrans({'‑': '-', '‐': '-'})


def wlen(w): return sum(glyph_font(s, ch.translate(SUB))[2].text_length(ch.translate(SUB), s['size']) for ch, _, s in w)


def plan_line(line, how):
    """[(x, word)] new start of every word."""
    ws, pre = words_of(line)
    if not ws: return []
    size = max(s['size'] for s in line['spans'])
    sp = treb(ws[0][0][2])[2].text_length(' ', size)
    # a gap wider than 1.5 spaces holds something (secure-ai p3: a drawn arrow in "(pilot → production)"): kept as is
    gaps = [g if g > 1.5 * sp else sp for g in pre]
    # tab-like gaps (> 1.5 em): each part keeps its own source start, laid out left
    parts, cur = [], [0]
    for k in range(1, len(ws)):
        if pre[k] > 1.5 * size: parts.append(cur); cur = [k]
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
        else: x = x0
        spread = (x1 - x0 - total) / (len(p) - 1) if how == 'justify' and len(p) > 1 else 0
        for n, (k, wd) in enumerate(zip(p, widths)):
            if n: x += gaps[k] + spread
            out.append((x, ws[k])); x += wd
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


def swap_page(page):
    clip_text = bool(re.search(rb'(?<![\d.])[4-7]\s+Tr(?![A-Za-z])', page.read_contents()))
    shapes = [d['rect'] for d in page.get_drawings() if d['rect'].get_area() < 0.25 * page.rect.get_area()]
    todo, strips, frags, vert = [], [], [], []
    raw = page.get_text('rawdict')['blocks']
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
                j = next((k for k, c in enumerate(ch) if not (pua(c) or c['c'].isspace())), len(ch))
                j = j if 0 < j < len(ch) and any(pua(c) for c in ch[:j]) else 0
                base, mid = ch[0]['origin'][1], lambda c: (c['bbox'][0] + c['bbox'][2]) / 2
                ul = lambda c: next((r for r in rules if 0 < (r.y0 + r.y1) / 2 - base < 0.3 * sp['size']
                                     and r.x0 - 0.5 <= mid(c) <= r.x1 + 0.5), None)
                parts = ([(None, ch[:j])] if j else []) + [(r, list(g)) for r, g in itertools.groupby(ch[j:], key=ul)]
                if len(parts) == 1 and parts[0][0] is None: out.append(sp); continue
                for r, part in parts:
                    box = pymupdf.Rect(part[0]['bbox'])
                    for c in part[1:]: box |= c['bbox']
                    out.append(dict(sp, chars=part, bbox=tuple(box), origin=part[0]['origin'],
                                    _ul=r and ((r.y0 + r.y1) / 2 - base, max(r.height, 0.5))))
            l['spans'] = out
    weigh(page, [sp for b in raw for l in b.get('lines', []) for sp in l['spans'] if type3(sp) and sp['chars']])
    for b in raw:   # an underlined figure ("58.26%", "17%": thin numerals) is bold when clearly heavier than its own line
        for l in b.get('lines', []):
            rest = [s['_w'] for s in l['spans'] if '_w' in s and not s.get('_ul') and len(s['chars']) > 3]
            for s in l['spans']:
                if s.get('_ul') and rest and s.get('_w', 0) >= 1.12 * max(rest): s['_bold'] = True
    t3boxes = outline_boxes(raw)   # before icon spans are dropped from the lines below
    for b in raw:
        lines = [l for l in b.get('lines', []) if l['spans'] and any(s['chars'] for s in l['spans'])]
        # icon glyphs of a Type3 line stay where they are: the line is planned without them (their gap is kept)
        for l in lines:
            if any(icon(sp) for sp in l['spans']): l['spans'] = [sp for sp in l['spans'] if not icon(sp)] or l['spans']
        # up to 3 degrees off level counts as level (mobile-first p1 2026-12-08: the tilted "BUY" button label lost its
        # outline and its text and was never redrawn)
        frags += [(lines, i, dict(ln)) for i, ln in enumerate(lines) if abs(ln['dir'][1]) <= 0.05]
        # vertical labels (build-vs-partner p3 "AGENT LAYER" 2026-12-07 stayed Gotham): re-set along their own direction
        vert += [ln for ln in lines if abs(ln['dir'][0]) <= 0.01 and not any(keep(sp) or foreign(sp) for sp in ln['spans'] if sp['chars'])]
    # one visual line split over blocks (an earlier text edit redrew its tail): join it, or the swapped head
    # shrinks and leaves a gap before the tail (whitepaper p5 "backbone,      Core Connectivity")
    frags0 = list(frags)
    frags.sort(key=lambda f: (round(f[2]['spans'][0]['origin'][1]), f[2]['bbox'][0]))
    joined = []
    for f in frags:
        p = joined[-1][2] if joined else None
        size = f[2]['spans'][0]['size']
        if p and abs(p['spans'][0]['origin'][1] - f[2]['spans'][0]['origin'][1]) < 1 \
                and -1 < f[2]['bbox'][0] - p['bbox'][2] < size:
            p['spans'] = p['spans'] + f[2]['spans']; p['bbox'] = tuple(pymupdf.Rect(p['bbox']) | f[2]['bbox'])
        else: joined.append(f)
    # draw in the source reading order (block by block), not baseline order: text extraction and the portal read
    # the stream order, and baseline order interleaves columns (whitepaper p8 "uptime, an / Cloud-native")
    order = {id(f[2]): k for k, f in enumerate(frags0)}
    joined.sort(key=lambda f: order[id(f[2])])
    # a narrow source face (Cavell's serif, 2026-12-08) is wider in Trebuchet: its quotes ran into the next panel. A block
    # whose widest re-set line would pass its source width is set smaller, all lines alike (at most 20 %)
    seen = set()
    for lines, i, ln in joined:
        if id(lines) in seen: continue
        seen.add(id(lines)); f = 1.0
        for l in lines:
            if abs(l['dir'][1]) > 0.05 or any(foreign(s) for s in l['spans'] if s['chars']) or all(keep(s) for s in l['spans']): continue
            pl = plan_line(l, 'left')
            if not pl: continue
            old = l['bbox'][2] - pl[0][0]; new = pl[-1][0] + wlen(pl[-1][1]) - pl[0][0]
            if old > 20 and new > old * 1.01: f = min(f, old / new)
        if f < 1:
            for l in lines:
                for s in l['spans']: s['size'] *= max(f, 0.8)
    # a line under a later one in the same place was covered in the source (winning p12: page number "02" under the
    # tile, "10" on top): redrawn invisible (opacity 0), or both numbers show; its text stays for extraction
    lb = lambda l: pymupdf.Rect(l['bbox'])
    hidden = {id(ln) for _, _, ln in joined for _, _, o in joined
              if order[id(o)] > order[id(ln)] and (lb(ln) & lb(o)).get_area() > 0.6 * min(lb(ln).get_area(), lb(o).get_area()) > 0}
    for lines, i, ln in joined:
        if all(keep(s) or all(c['c'].isspace() for c in s['chars']) for s in ln['spans']): continue   # a Calibri space alone is no reason
        if any(foreign(s) for s in ln['spans'] if s['chars']):
            continue   # shortcut: lines mixing a symbol font are left as they are; split them when a PDF has one
        # text used as a clipping path (render mode 4-7: the letters are a window onto a picture, juniper p1 2026-12-09:
        # the cover's title and award line are white picture seen through SofiaPro glyphs) is not live text to re-set:
        # taking the glyphs out closed the window and the words vanished from the page
        if clip_text and all(s.get('alpha') == 0 for s in ln['spans'] if s['chars']) and not any(type3(s) for s in ln['spans']): continue
        if id(ln) in hidden:
            for s in ln['spans']: s['alpha'], s['color'] = 0, 0xFFFFFF   # invisible: any palette colour
        todo.append(plan_line(ln, alignment(lines, i, shapes)))
        strips += [band(s['bbox'][0] - 0.2, s['bbox'][2] + 0.2, s) for s in ln['spans'] if s['chars']]
    strips += [pymupdf.Rect(sp['bbox']) + (-0.2, -0.2, 0.2, 0.2) for ln in vert for sp in ln['spans'] if sp['chars']]
    if not todo and not vert: return 0, 0
    if t3boxes:   # Type3 text and its outline copy: a pass of its own (thin strips must never remove line art)
        # a small shape inside a line's box that touches no character is art between the words, not a glyph outline
        # (banca-widiba p8 form check-boxes "Gender: [] Male [] Female" were removed with the line): redrawn after
        chars = [pymupdf.Rect(c['bbox']) + (0.5, 0.5, -0.5, -0.5) for b in raw for l in b.get('lines', [])
                 for sp in l['spans'] if type3(sp) for c in sp['chars'] if not c['c'].isspace()]
        boxes = [d for d in page.get_drawings() if 2 <= d['rect'].width and 2 <= d['rect'].height and d['rect'].get_area() < 400
                 and any(d['rect'] in r for r in t3boxes) and not any(d['rect'].intersects(c) for c in chars)]
        for r in t3boxes: page.add_redact_annot(r, fill=False)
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
        shift = (pymupdf.Rect(ln['bbox']).height - W) / 2
        for sp in ln['spans']:
            t = ''.join(c['c'] for c in sp['chars']).translate(SUB)
            if not t: continue
            if o is None: o0 = sp['chars'][0]['origin']; o = (o0[0], o0[1] - shift) if up else (o0[0], o0[1] + shift)
            ff, fname, fo = glyph_font(sp, t.strip()[:1] or ' ')
            col = tuple(((sp['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
            page.insert_text(o, t, fontsize=sp['size'], fontfile=ff, fontname=fname, color=col, rotate=90 if up else 270)
            w = fo.text_length(t, sp['size']); o = (o[0], o[1] - w) if up else (o[0], o[1] + w)
        n += 1
    for words in todo:
        if any((round(o[0]), round(o[1]), ch) in left for _, w in words for ch, o, _s in w):
            continue   # its glyphs are still there (e.g. inside a form the redaction did not reach): never draw twice
        for k, (x, w) in enumerate(words):   # real space chars between words: text extraction needs them
            if k == len(words) - 1: draw_word(page, x, w); continue
            sp = w[-1][2]   # the space after an underlined run is underlined only when the next word is too
            draw_word(page, x, w + [(' ', w[-1][1], sp if not sp.get('_ul') or words[k + 1][1][0][2].get('_ul') else dict(sp, _ul=None))])
        n += 1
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
    assert alignment([L((20, 80)), L((30, 70))], 0, []) == 'center'
    T = lambda xs, g, sz: {'bbox': (xs[0], 0, xs[1], 10), 'spans': [dict(C(xs[0], g), size=sz)]}
    assert alignment([T((10, 100), 7.5, 30), T((10, 100), 6, 24), T((10, 60), 6, 24)], 1, []) == 'left'   # gen-ai p1 title + subtitle
    assert drop_undefined(b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf [(..)] TJ (b) Tj ET', {b'F1'}) == (b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf     ET', 2)
    assert drop_undefined(b'q /F1 9 Tf Q (a) Tj', {b'F1'})[1] == 0   # no font set: left alone
    main(*sys.argv[1:4])
