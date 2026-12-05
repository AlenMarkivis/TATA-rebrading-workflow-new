"""Brand font: every live text line that is not in Trebuchet MS is re-set in Trebuchet MS (user 2026-12-04: a Gotham
whitepaper left in Gotham was "a big miss"). Same baselines, sizes, colours, weights (Gotham Medium/Bold/Black ->
Trebuchet Bold) and italics; symbol fonts are kept. Trebuchet is ~10 % narrower than Gotham, so a line never overflows:
each line keeps its alignment (left: same start; centred: same centre; right: same end; justified: same measure, the
spare width goes into the word gaps). Words the source set apart (tab-like gaps) keep their own start.
Old glyphs are removed with thin per-span redaction strips (text only: graphics and images untouched), then redrawn.

  python -P -E tools/inplace/font_swap.py <in.pdf> <out.pdf>
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
import pymupdf
from text_edit import FILES, band, fix_hyphens, redact_keep_links
from recolor import TOK

SYMBOL = ('symbol', 'dingbat', 'wingding')
KEEP = ('trebuchet',) + SYMBOL
_F = {}


def treb(span):
    """(fontfile, resource name, Font) of the Trebuchet style that replaces this span's font."""
    n = span['font'].split('+')[-1].lower()
    bold = bool(span['flags'] & 16) or any(w in n for w in ('bold', 'black', 'heavy', 'medium', 'semibold', 'demi'))
    italic = bool(span['flags'] & 2) or 'italic' in n or 'oblique' in n
    stem = {(0, 0): 'trebuc', (1, 0): 'trebucbd', (0, 1): 'trebucit', (1, 1): 'trebucbi'}[(bold, italic)]
    if stem not in _F: _F[stem] = (FILES[stem], 'S' + stem, pymupdf.Font(fontfile=FILES[stem]))   # own name: text_edit's 'F..' is subset
    return _F[stem]


def keep(span): return any(k in span['font'].lower() for k in KEEP)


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
            g = [sum(x) / len(x) for x in map(gaps, lines[:-1]) if x]
            if i < len(lines) - 1 and abs(x1 - max(b)) < 1.5 and len(g) >= 2 and max(g) > 1.15 * min(g) + 0.1:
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
            if c['c'].isspace() or (cur and prev and c['origin'][0] - prev['bbox'][2] > 0.2 * s['size']):
                if cur: out.append(cur); cur = []
            if not c['c'].isspace():
                if not cur: pre.append(c['origin'][0] - end if end is not None else 0.0)
                cur.append((c['c'], c['origin'], s)); end = c['bbox'][2]
            prev = c
    if cur: out.append(cur)
    return out, pre


def wlen(w): return sum(glyph_font(s, ch)[2].text_length(ch, s['size']) for ch, _, s in w)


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
        return x + fo.text_length(run, rs['size'])
    for ch, o, s in w:   # one insert per run of same style and font (a superscript keeps its own raised baseline)
        f = glyph_font(s, ch)
        if s is not rs or f is not rf:
            x = flush(x); run, rs, rf, ry = '', s, f, o[1]
        run += ch
    flush(x)


def swap_page(page):
    shapes = [d['rect'] for d in page.get_drawings() if d['rect'].get_area() < 0.25 * page.rect.get_area()]
    todo, strips, frags = [], [], []
    for b in page.get_text('rawdict')['blocks']:
        lines = [l for l in b.get('lines', []) if l['spans'] and any(s['chars'] for s in l['spans'])]
        frags += [(lines, i, dict(ln)) for i, ln in enumerate(lines) if abs(ln['dir'][1]) <= 0.01]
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
    for lines, i, ln in joined:
        if all(keep(s) or all(c['c'].isspace() for c in s['chars']) for s in ln['spans']): continue   # a Calibri space alone is no reason
        if any(foreign(s) for s in ln['spans'] if s['chars']):
            continue   # shortcut: lines mixing a symbol font are left as they are; split them when a PDF has one
        todo.append(plan_line(ln, alignment(lines, i, shapes)))
        strips += [band(s['bbox'][0] - 0.2, s['bbox'][2] + 0.2, s) for s in ln['spans'] if s['chars']]
    if not todo: return 0, 0
    for r in strips: page.add_redact_annot(r, fill=False)
    redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
           text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    tried = {(round(o[0]), round(o[1]), ch) for words in todo for _, w in words for ch, o, _s in w}
    left = {(round(o[0]), round(o[1]), c) for c, o in old_chars(page)} & tried
    n = 0
    for words in todo:
        if any((round(o[0]), round(o[1]), ch) in left for _, w in words for ch, o, _s in w):
            continue   # its glyphs are still there (e.g. inside a form the redaction did not reach): never draw twice
        for k, (x, w) in enumerate(words):   # real space chars between words: text extraction needs them
            draw_word(page, x, w + [(' ', w[-1][1], w[-1][2])] if k < len(words) - 1 else w)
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


def main(src, dst):
    doc = pymupdf.open(src)
    tot, left = 0, 0
    for page in doc:
        have = {f[4].encode() for f in page.get_fonts()}
        for x in page.get_contents():
            new, k = drop_undefined(doc.xref_stream(x), have)
            if k: doc.update_stream(x, new); print(f'  p{page.number + 1}: {k} text run(s) in an undefined font removed')
        n, l = swap_page(page); tot += n; left += l
        if l: print(f'  p{page.number + 1}: {l} glyph(s) in a non-brand font could not be removed: left as they are')
    doc.subset_fonts(); fix_hyphens(doc)
    doc.save(dst, garbage=3, deflate=True)
    print(f'font swap: {tot} line(s) re-set in Trebuchet MS -> {dst}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    L = lambda xs: {'bbox': (xs[0], 0, xs[1], 10)}
    C = lambda x0, g: {'chars': [{'c': 'a', 'origin': (x0, 0), 'bbox': (x0, 0, x0 + 5, 9)}, {'c': ' '},
                                 {'c': 'b', 'origin': (x0 + 5 + g, 0), 'bbox': (0, 0, 0, 0)}]}
    J = lambda xs, g: {'bbox': (xs[0], 0, xs[1], 10), 'spans': [C(xs[0], g)]}
    assert alignment([J((10, 100), 3), J((10, 100), 3), J((10, 60), 3)], 0, []) == 'left'      # ends line up by chance
    assert alignment([J((10, 100), 3), J((10, 100), 5), J((10, 60), 3)], 0, []) == 'justify'
    assert alignment([L((20, 80)), L((30, 70))], 0, []) == 'center'
    assert drop_undefined(b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf [(..)] TJ (b) Tj ET', {b'F1'}) == (b'BT /F1 9 Tf (a) Tj /T1_0 1 Tf     ET', 2)
    assert drop_undefined(b'q /F1 9 Tf Q (a) Tj', {b'F1'})[1] == 0   # no font set: left alone
    main(*sys.argv[1:3])
