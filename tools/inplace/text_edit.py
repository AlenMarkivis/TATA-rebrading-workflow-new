"""In-place text edits on a PDF: wording changes only, the format stays the source's. For each approved edit it finds
the old text in its line (case-sensitive), removes the glyphs from the match to the end of the line, and writes the
new text back on the same baseline in Trebuchet (Windows fonts), keeping every character's size, colour, weight and
the line's letter spacing. If the new line would run past the paragraph's measure, the rest of the paragraph is
re-wrapped onto its own baselines (one extra line is added below only if the space is free). Graphics and images are
never touched. The edit is written in the source span's own font when an installed file matches (Trebuchet, Gotham
Book/Light/Medium, Calibri, Arial); otherwise it is NOT DONE with "UNSUPPORTED FONT" (triage routes the page to T2).

Usage: python -P tools/inplace/text_edit.py <in.pdf> <out.pdf> <change-map.md | edits.json>
From a change map: rows "| ID | page | ... | Original | Proposed | Type | ... | Approved |". Split rows (L-002 /
L-002b) are each a one-line edit. Image-text rows ("(image text)") are reported as SKIPPED.
Capitals: the source's are kept (keep_case). A row with "[exact-case]" in any cell (JSON: "exact_case": true) applies
the Proposed capitals exactly: product names with the name map's official capitals (CLAUDE.md 2026-12-03).
"""
import json, pathlib, re, sys
import pymupdf

import os
LINK_KEYS = ('kind', 'from', 'uri', 'page', 'to', 'zoom', 'file', 'name', 'nameddest')


def redact_keep_links(page, **kw):
    """apply_redactions that keeps the page's links: PyMuPDF deletes a link annotation a redaction touches
    (hackathon p4: the "Explore ... AI Studio" button lost its link when its text was edited)."""
    links = page.get_links()
    page.apply_redactions(**kw)
    key = lambda l: (l.get('uri'), l.get('page'), tuple(round(v, 1) for v in l['from']))
    have = {key(l) for l in page.get_links()}
    for l in links:
        if key(l) not in have: page.insert_link({k: v for k, v in l.items() if k in LINK_KEYS})


FONT_DIRS = ['C:/Windows/Fonts', os.path.expandvars('%LOCALAPPDATA%/Microsoft/Windows/Fonts')]
FILES = {os.path.splitext(f)[0].lower(): os.path.join(d, f) for d in FONT_DIRS if os.path.isdir(d) for f in os.listdir(d)
         if f.lower().endswith(('.ttf', '.otf'))}
FAMILIES = {  # family -> {(bold, italic): installed file stem}; the edit is written in the source's own font when installed
    'trebuchet': {(False, False): 'trebuc', (True, False): 'trebucbd', (False, True): 'trebucit', (True, True): 'trebucbi'},
    'calibri': {(False, False): 'calibri', (True, False): 'calibrib', (False, True): 'calibrii', (True, True): 'calibriz'},
    'arial': {(False, False): 'arial', (True, False): 'arialbd', (False, True): 'ariali', (True, True): 'arialbi'},
}
_CACHE = {}


def font_of(span):
    """(fontfile, pdf font name, Font) for a source span, or None when no installed file matches (report, never
    substitute: a different font on one word is a visible defect -> T2 / Manual, FINAL-PLAN §3)."""
    n = span['font'].split('+')[-1].lower().replace(' ', '').replace('-', '')
    bold = bool(span['flags'] & 16) or 'bold' in n or 'black' in n
    italic = bool(span['flags'] & 2) or 'italic' in n or 'oblique' in n
    stem = None
    if 'gotham' in n and not italic:
        w = 'light' if 'light' in n else 'medium' if 'medium' in n else 'bold' if bold else 'book'
        stem = ('gothamnarrow-' if 'narrow' in n else 'gotham-') + w
    for fam, files in FAMILIES.items():
        if fam in n: stem = files[(bold, italic)]
    if not stem or stem not in FILES: return None
    if stem not in _CACHE: _CACHE[stem] = (FILES[stem], 'F' + re.sub(r'\W', '', stem)[:12], pymupdf.Font(fontfile=FILES[stem]))
    return _CACHE[stem]


def edits_from_map(path):
    rows, cells = [], [[x.strip() for x in line.split('|')] for line in open(path, encoding='utf-8')]
    # a grammar row inside protected text on its line is void (sbcaas p2 2026-12-08: "Toll Free" -> "Toll-Free"
    # hyphenated the approved name "International Toll Free", protected by a later row)
    prot = [(c[2], c[3], c[4]) for c in cells if len(c) >= 10 and c[-2] == 'Protected']
    for c in cells:
        if len(c) >= 10 and c[6] == 'LANGUAGE' and c[-2] == 'Approved' and any(
                (p, l) == (c[2], c[3]) and c[4] in o and c[4] != o for p, l, o in prot):
            rows.append({'id': c[1], 'skip': 'inside protected text'}); c[-2] = 'Void'
    for c in cells:
        if len(c) < 10 or not re.match(r'^(N|L|F|P)-\d+[a-z]?$', c[1]) or c[-2] != 'Approved': continue
        rid, page, orig, prop = c[1], c[2], c[4], c[5]
        if any('[outlined]' in x for x in c): rows.append({'id': rid, 'skip': 'outlined text: outline_text.py'}); continue
        if not page.isdigit() or orig.startswith('('): rows.append({'id': rid, 'skip': 'image text, not live text'}); continue
        fit = ' '.join(re.findall(r'\[fit:([a-z-]+)\]', ' '.join(c)))
        if c[6] == 'LANGUAGE' and len(prop) - len(orig) <= 2: fit += ' shrink'  # a hyphen must not block delivery (sovereign p5)
        rows.append({'id': rid, 'page': int(page), 'old': orig, 'new': prop, 'fit': fit, 'line': c[3],
                     # a row that only changes capitals (24X7 -> 24x7) is a casing fix: keep_case would undo it
                     'exact_case': any('[exact-case]' in x.lower() for x in c) or (orig != prop and orig.lower() == prop.lower())})
    return rows


def keep_case(old, new, caps=None):
    """User 2026-12-03: the source's capitalisation is format, not wording. ALL-CAPS stays all caps; a word that is
    in the source keeps the source's casing; only new/changed words come from the map."""
    if caps is None: caps = any(c.isalpha() for c in old) and old.upper() == old   # caps: judged on the whole source line
    # a term with fixed mixed capitals (CCaaS, CPaaS, SaaS) keeps them on an all-caps line: "CCAAS" is no word and the
    # content check reads it as extra (instacc 2026-12-09, "TATA COMMUNICATIONS CCaaS")
    if caps: return re.sub(r'[A-Za-z]+', lambda m: m.group(0) if re.fullmatch(r'[A-Z]+[a-z]+[A-Z]+[a-z]*', m.group(0)) else m.group(0).upper(), new)
    olds = [w for w in re.findall(r'[A-Za-z0-9™®]+', old)]
    out, k = [], 0
    for tok in re.split(r'([A-Za-z0-9™®]+)', new):
        hit = next((j for j in range(k, len(olds)) if olds[j].lower() == tok.lower()), None) if tok else None
        if hit is not None: out.append(olds[hit]); k = hit + 1
        else: out.append(tok)
    return ''.join(out)


assert keep_case('INSTACC DEDICATED', 'Tata Communications CCaaS') == 'TATA COMMUNICATIONS CCaaS' and keep_case('IZO WAN', 'Global WAN') == 'GLOBAL WAN'


assert keep_case('NETWORK FABRIC', 'Network Fabric') == 'NETWORK FABRIC'
assert keep_case('Key Use Cases', 'Key use cases') == 'Key Use Cases'
assert keep_case('First time right deployment', 'First-time-right deployment') == 'First-time-right deployment'
assert keep_case('IZO™+ Multi Cloud Connect', 'Tata Communications Multi Cloud Connect') == 'Tata Communications Multi Cloud Connect'
assert keep_case('IZO™+', 'Tata Communications', caps=False) == 'Tata Communications'  # fragment of a mixed-case line (A's fix)


def width(chars):
    return sum(font_of(s)[2].text_length(ch, s['size']) for ch, s in chars)


def lines_of(page):
    out = []
    for b in page.get_text('rawdict')['blocks']:   # rawdict: real glyph positions for apply_edit's x0
        for ln in b.get('lines', []):
            for s in ln['spans']: s['text'] = ''.join(c['c'] for c in s['chars'])
            spans = [s for s in ln['spans'] if s['text']]
            if spans: out.append(spans)
    return out


def joined(lines):
    """Word pieces of one justified line joined back into one line. font_swap sets a justified line word by word and
    MuPDF then reads each wide-spaced word as a line of its own, so a name over several words was never found (revenue-
    cycle p1 2026-12-09: "Communications' InstaCC(TM) Cloud" left in). Only for apply_edit: lines_of keeps the source
    count that the change map's Line ids use."""
    nxt = {}
    for l in lines:
        if not l[-1]['text'].endswith(' '): continue
        e, y, sz = l[-1]['bbox'][2], l[-1]['origin'][1], l[-1]['size']
        m = min((m for m in lines if m is not l and id(m) not in nxt.values() and abs(m[0]['origin'][1] - y) < 0.3
                 and abs(m[0]['size'] - sz) < 0.2 and 0 <= m[0]['bbox'][0] - e < 2 * sz), key=lambda m: m[0]['bbox'][0], default=None)
        if m is not None: nxt[id(l)] = id(m)
    by_id, tails, out = {id(l): l for l in lines}, set(nxt.values()), []
    for l in lines:
        if id(l) in tails: continue
        cur, k = list(l), id(l)
        while k in nxt: k = nxt[k]; cur += by_id[k]
        out.append(cur)
    return out


def tracking(spans):
    """Extra advance per character the source line uses (letter spacing / justification)."""
    chars = [(ch, s) for s in spans for ch in s['text']]
    natural = width(chars)
    real = sum(s['bbox'][2] - s['origin'][0] for s in spans)   # inside spans: gaps between joined() word pieces are word spacing
    return (real - natural) / max(1, len(chars) - 1) if abs(real - natural) > 0.3 else 0.0


def following(lines, spans):
    """Lines that continue the same paragraph below `spans`: same left edge (or the paragraph's), same size."""
    size, y, x = spans[0]['size'], spans[0]['origin'][1], spans[0]['origin'][0]
    out = []
    while True:
        nxt = [l for l in lines if abs(l[0]['size'] - size) < 0.2 and 0.9 * size < l[0]['origin'][1] - y < 1.9 * size
               and abs(l[0]['origin'][0] - x) < 3]
        if not nxt: return out
        l = min(nxt, key=lambda l: l[0]['origin'][1])
        # a blank line ends the paragraph (whatsapp-buttons p5 2026-12-08: Work Sans spacer lines survive the font swap,
        # and every edit above them was refused as UNSUPPORTED FONT)
        if not ''.join(s['text'] for s in l).strip(): return out
        out.append(l); y = l[0]['origin'][1]


def preceding(lines, spans):
    """Lines above `spans` in the same paragraph (same left edge, same size, one line apart), top line first."""
    size, y, x = spans[0]['size'], spans[0]['origin'][1], spans[0]['origin'][0]
    out = []
    while True:
        prv = [l for l in lines if abs(l[0]['size'] - size) < 0.2 and 0.9 * size < y - l[0]['origin'][1] < 1.9 * size
               and abs(l[0]['origin'][0] - x) < 3
               # same colour and weight: a heading of the body's size is not part of the paragraph (kotak p6)
               and l[0]['color'] == spans[0]['color'] and (l[0]['flags'] & 16) == (spans[0]['flags'] & 16)]
        if not prv: return out[::-1]
        l = max(prv, key=lambda l: l[0]['origin'][1]); y = l[0]['origin'][1]
        # an earlier edit redrew this line's tail as its own fragment (kotak p6 N-004): take every piece on the baseline
        # (only pieces that touch the line, never the next column on the same baseline)
        same = sorted([m for m in lines if m is not l and abs(m[0]['origin'][1] - y) < 1 and abs(m[0]['size'] - size) < 0.2
                       and m[0]['color'] == l[0]['color']], key=lambda m: m[0]['origin'][0])
        merged = list(l)
        for m in same:
            if -2 <= m[0]['bbox'][0] - merged[-1]['bbox'][2] <= size:
                # ...when there is a gap: a piece that starts where the other ends continues the word (boost p14
                # 2026-12-08: "CPaaS" + ", Tata Communications" came out as "CPaaS , Tata")
                if not merged[-1]['text'].endswith(' ') and not m[0]['text'].startswith(' ') and m[0]['bbox'][0] - merged[-1]['bbox'][2] > 0.12 * size:
                    merged.append(dict(merged[-1], text=' ', chars=[]))   # the gap between the pieces is a word space
                merged += m
        out.append(merged)


def band(x0, x1, s, right=0.5, stop=float('inf')):
    """Redaction area for one line: a thin strip through the letters' middle. The full bbox of a tightly set line
    overlaps the next line's glyphs, and the redaction then deletes that line too (whitepaper p6 "Connect (MCC)").
    The side margins (0.2 pt left, `right` pt right) shrink with the size: in 0.38 pt text a glyph is 0.1 pt wide and a
    fixed 0.2 pt took the "o " before the match (instacc-cloud p4 2026-12-09: "migrating t our CCaaS")."""
    oy, k = s['origin'][1], min(1.0, s['size'] / 8)
    return pymupdf.Rect(x0 - 0.2 * k, oy - 0.6 * s['size'], min(x1 + right * k, stop - 0.01), oy - 0.2 * s['size'])


def next_glyph(lines, spans, right):
    """x of the first glyph of another line that starts at the line's end inside its band (a raised "TM" after the
    name: webexcontact p1 2026-12-09, the 0.5 pt margin took its T and left "CCaaS M")."""
    oy, sz = spans[0]['origin'][1], spans[0]['size']
    return min((c['bbox'][0] for l in lines if l is not spans for t in l for c in t['chars'] if right - 0.01 <= c['bbox'][0] < right + 0.5
                and c['bbox'][1] < oy - 0.2 * sz and c['bbox'][3] > oy - 0.6 * sz), default=float('inf'))


def draw(page, x, y, chars, tc):
    for ch, s in chars:
        if not ch.strip('\r\n'): continue   # insert_text fails on '' and on a bare line break
        ff, fname, fo = font_of(s)
        col = tuple(((s['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
        page.insert_text((x, y), ch, fontsize=s['size'], fontfile=ff, fontname=fname, color=col)
        x += fo.text_length(ch, s['size']) + tc


def glued(words, names):
    """Words that spell one of `names` (the last word may carry punctuation) joined into one unbreakable word."""
    toks = sorted([n.split() for n in names if len(n.split()) > 1], key=len, reverse=True)   # the full product name first
    text = lambda w: ''.join(c[0] for c in w)
    out, i = [], 0
    while i < len(words):
        t = next((t for t in toks if i + len(t) <= len(words) and [text(w) for w in words[i:i + len(t) - 1]] == t[:-1]
                  and text(words[i + len(t) - 1]).startswith(t[-1])), None)
        if not t: out.append(words[i]); i += 1; continue
        w = list(words[i])
        for nxt in words[i + 1:i + len(t)]: w += [(' ', nxt[0][1])] + nxt
        out.append(w); i += len(t)
    return out


def layout(stream, x0, para_x, measure, tc, k=1.0, glue=()):
    """Wrap (char, span) stream onto lines within the measure at size scale k: (lines, None) or (None, reason).
    `glue`: names never broken across lines (user 2026-12-01: company and product name on one line); when a glued
    name cannot fit, the plain wrap is used."""
    plain = stream
    if k != 1.0:
        scaled = {}
        stream = [(ch, scaled.setdefault(id(s), dict(s, size=s['size'] * k))) for ch, s in stream]
    words, cur = [], []
    for c in stream:
        if c[0] == ' ': words.append(cur); cur = []
        else: cur.append(c)
    words.append(cur)
    if glue: words = glued([w for w in words if w], glue)
    out, cur_line = [], []
    space = lambda s: font_of(s)[2].text_length(' ', s['size']) + tc
    for w in words:
        if not w: continue
        need = (space(w[0][1]) if cur_line else 0) + width(w) + tc * len(w)
        start = x0 if not out else para_x
        if cur_line and start + width(cur_line) + tc * len(cur_line) + need > measure:
            out.append(cur_line); cur_line = []
        if cur_line: cur_line.append((' ', w[0][1]))
        cur_line += w
    out.append(cur_line)
    if x0 + width(out[0]) + tc * len(out[0]) > measure + 1 or any(para_x + width(l) + tc * len(l) > measure + 1 for l in out[1:]):
        if glue: return layout(plain, x0, para_x, measure, tc, k)   # a glued name wider than the line: wrap it plainly
        return None, 'overflow: a word is wider than the measure'
    return out, None


_PAGE = {}  # per-page cache of drawings and text lines (get_drawings is slow on vector-heavy pages); cleared on each edit


def cached(page):
    k = (id(page.parent), page.number)
    if k not in _PAGE:
        _PAGE[k] = dict(rects=[d['rect'] for d in page.get_drawings()], images=[pymupdf.Rect(i['bbox']) for i in page.get_image_info()],
                        lines=[(pymupdf.Rect(ln['bbox']), ''.join(x['text'] for x in ln['spans']))
                               for b in page.get_text('dict')['blocks'] for ln in b.get('lines', [])])
    return _PAGE[k]


def sub_rects(page):
    """The rectangles inside compound paths: a table whose cells are one path of line quads (boost p7 2026-12-08)."""
    c = cached(page)
    if 'sub' not in c:
        out = []
        for d in page.get_drawings():
            run = []
            for it in d['items'] + [('end',)]:
                if it[0] == 'l' and (not run or abs(it[1] - run[-1]) < 0.01): run += [it[1], it[2]] if not run else [it[2]]; continue
                if len(run) >= 3: out.append(pymupdf.Rect(min(p.x for p in run), min(p.y for p in run), max(p.x for p in run), max(p.y for p in run)))
                run = [it[1], it[2]] if it[0] == 'l' else []
        c['sub'] = out
    return c['sub']


def area_free(page, r, text_only=False):
    """No text and (unless text_only) no vector shape inside r (a background that covers the whole area doesn't count)."""
    c = cached(page)
    if any(t.strip() and lr.intersects(r) for lr, t in c['lines']): return False
    return text_only or not any(d.intersects(r) and not d.contains(r) for d in c['rects'])


def push_down(page, lines, ours, top, dy):
    """Make room on a plain text page: every text line below `top` moves down by dy (maximise p9 2026-12-08: a renamed
    paragraph needed two more lines, the next paragraph was in the way and half the page was empty). Only when nothing
    but text and underlines is below, the fonts are installed, the page has the room, and no other column's paragraph
    would be cut in two. Underlines and link areas follow in design.py (realign_underlines)."""
    c = cached(page)
    low = [[s for s in l if s['text'].strip()] for l in lines if l[0]['origin'][1] > top]
    low = [l for l in low if l]
    if not low: return True
    if any(not font_of(s) for l in low for s in l): return False
    if max(l[0]['bbox'][3] for l in low) + dy > page.rect.height - 36: return False
    box = pymupdf.Rect(min(l[0]['bbox'][0] for l in low), top, max(l[-1]['bbox'][2] for l in low), max(l[0]['bbox'][3] for l in low))
    # white (or nearly white) boxes are a Word export's line backgrounds: nothing to see, nothing to move
    solid = [d['rect'] for d in page.get_drawings() if not (d.get('fill') and min(d['fill']) >= 0.94 and not d.get('color'))]
    if any(r.y1 > top and r.height > 1.5 and not r.contains(box) for r in solid) or any(r.y1 > top for r in c['images']): return False
    for l in low:
        if any(id(u) not in ours and u[0]['origin'][1] <= top and 0 < l[0]['origin'][1] - u[0]['origin'][1] < 1.9 * u[0]['size']
               and abs(u[0]['origin'][0] - l[0]['origin'][0]) < 3 and abs(u[0]['size'] - l[0]['size']) < 0.2 and ''.join(s['text'] for s in u).strip()
               for u in lines): return False
    for l in low: page.add_redact_annot(band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]))
    redact_keep_links(page, images=0, graphics=0, text=0); _PAGE.clear()
    for l in low: draw(page, l[0]['origin'][0], l[0]['origin'][1] + dy, [(ch, s) for s in l for ch in s['text']], tracking(l))
    return True


def room(page, lines, ours, below, lead, text_only, tight=False):
    """Space for the extra lines of a re-wrapped paragraph: free as it is, or made by push_down. An extra line set on
    the blank line before the next paragraph is no room: the two paragraphs would run together."""
    c = cached(page)
    gap = pymupdf.Rect(below.x0, below.y1, below.x1, below.y1 + 0.6 * lead)
    eats = any(not t.strip() and lr.intersects(below) for lr, t in c['lines']) and any(t.strip() and lr.intersects(gap) for lr, t in c['lines'])
    # [fit:tight] (user-chosen only, 10dlc p11 2026-12-08: a 3-line heading over its intro, graphics below so no push_down):
    # the extra line may take the blank line; give the gap back with a design.json move of the next paragraph
    if area_free(page, below, text_only) and (tight or not eats): return True
    return push_down(page, lines, ours, below.y0, below.height)


def free_right(page, spans):
    """Right edge a one-line label can grow to: the next text on its band, else the page margin (mirror of its left)."""
    b = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], spans[-1]['bbox'][2], spans[-1]['bbox'][3])
    # the page's left text margin mirrored (unified p7: a right-column heading at x 442 mirrored its own x to 400)
    edge = page.rect.width - max(min([r.x0 for r, t in cached(page)['lines'] if t.strip()] + [b.x0]), 20)
    for r, t in cached(page)['lines']:
        if r.x0 >= b.x1 - 1 and r.y0 < b.y1 and r.y1 > b.y0 and t.strip(): edge = min(edge, r.x0 - 6)
    # a picture or a drawn shape beside the label stops it too (practo cover 2026-12-08: the renamed title ran over the
    # shield icon and the photo); one that holds the label is its background, not an obstacle
    for r in cached(page)['rects'] + cached(page)['images']:
        if r.x0 >= b.x1 - 1 and r.y0 < b.y1 and r.y1 > b.y0 and not r.contains(b): edge = min(edge, r.x0 - 6)
    return edge


def exact_first(lines, old):
    """Lines whose whole text is `old` come first (a one-line call-out beats the same words inside a paragraph);
    otherwise the page order is kept (stable sort)."""
    return sorted(lines, key=lambda l: ''.join(s['text'] for s in l).strip() != old)


def cell_layout(page, spans, rest, stream, x0, para_x, measure, tc, lead, fit):
    """[fit:cell] (dc p3 table header "IZO™ DC Dynamic / Connectivity" needs 3 lines): the smallest shape that holds
    the paragraph is its cell; if only this paragraph is in it, lay the text out inside the cell (same left padding
    on the right), centred vertically. (lines, scale, first baseline) or None. Never leaves the cell."""
    para = [spans] + rest
    box = pymupdf.Rect(min(l[0]['bbox'][0] for l in para), min(l[0]['bbox'][1] for l in para),
                       max(l[-1]['bbox'][2] for l in para), max(l[0]['bbox'][3] for l in para))
    cells = [r for r in cached(page)['rects'] if r.contains(box) and r.get_area() < 0.2 * page.rect.get_area() and r.height >= box.height]
    if not cells or x0 > para_x + 0.5: return None   # only an edit at the start of the paragraph's first line
    cell = +min(cells, key=lambda r: r.get_area())
    # a fill can run on under the next cell (drawn on top): the cell ends where the next shape or text column starts
    for r in cached(page)['rects']:
        if box.x1 < r.x0 < cell.x1 and r.y0 < cell.y1 and r.y1 > cell.y0: cell.x1 = r.x0
    for lr, t in cached(page)['lines']:
        if t.strip() and box.x1 < lr.x0 < cell.x1 and lr.y0 < cell.y1 and lr.y1 > cell.y0: cell.x1 = lr.x0 - 6
    mine = [pymupdf.Rect(l[0]['bbox'][0], l[0]['bbox'][1], l[-1]['bbox'][2], l[0]['bbox'][3]) for l in para]
    if any(t.strip() and lr.intersects(cell) and not any(lr.intersects(m) for m in mine) for lr, t in cached(page)['lines']): return None
    size = spans[0]['size']
    right = cell.x1 - (para_x - cell.x0)   # the cell, not the old line ends, is the measure here
    for k in ([1.0] + [round(1 - 0.03 * j, 2) for j in range(1, 6)] if 'shrink' in fit else [1.0]):
        lines_out, why = layout(stream, x0, para_x, right, tc, k)
        if why: continue
        h = lead * k * (len(lines_out) - 1) + size * k
        y = cell.y0 + (cell.height - h) / 2 + 0.78 * size * k
        if y - 0.78 * size * k >= cell.y0 + 1 and y + lead * k * (len(lines_out) - 1) + 0.22 * size * k <= cell.y1 - 1:
            return lines_out, k, y
    return None


def anchor(doc, edits):
    """Pin each edit to its source line: the row's Line id (P3.L34) counted on the unedited page -> that line's origin.
    After an earlier edit on the page the line order changes, and the first match can be another line (dc p3:
    N-004's table cell edit landed on the title)."""
    lines = {}
    for e in edits:
        m = re.match(r'P(\d+)\.L(\d+)$', e.get('line') or '')
        if 'skip' in e or not m or int(m[1]) != e['page']: continue
        ls = lines.setdefault(e['page'], lines_of(doc[e['page'] - 1]))
        k = int(m[2]) - 1
        if k < len(ls) and e['old'] in ''.join(s['text'] for s in ls[k]): e['at'] = ls[k][0]['origin']


_ORIG = {}   # (doc, page) -> its lines before the first edit: a re-centred neighbour no longer shows the label's shape


def apply_edit(page, e):
    lines = joined(lines_of(page))
    orig = _ORIG.setdefault((id(page.parent), page.number), lines)   # first edit on the page: still the source
    order = exact_first(lines, e['old'])
    if e.get('at'):   # the anchored line first; others only when it is gone (e.g. a second-line part already redrawn)
        d = lambda l: abs(l[0]['origin'][0] - e['at'][0]) + abs(l[0]['origin'][1] - e['at'][1])
        near = [l for l in order if d(l) < 3]
        # nearest first when the anchored line moved (interglobe p6 2026-12-07: N-002's re-wrap pushed the "SDWAN" line
        # 12 pt down and N-002b deleted the first "SDWAN" on the page, inside N-003's line)
        order = near + sorted([l for l in order if d(l) >= 3], key=d)
    for spans in order:
        text = ''.join(s['text'] for s in spans)
        i = text.find(e['old'])
        if i < 0: continue
        # a deletion at the line start takes the space after it (interglobe p5 N-001b: "SDWAN expansion" -> " expansion"
        # started the line with a space); at the line end, the space before it
        if not e['new'] and i == 0 and text[len(e['old']):len(e['old']) + 1] == ' ': e = dict(e, old=e['old'] + ' ')
        elif not e['new'] and i > 0 and text[i - 1] == ' ' and not text[i + len(e['old']):].strip(): e = dict(e, old=' ' + e['old']); i -= 1
        elif not e['new'] and i > 0 and text[i - 1] == ' ' and text[i + len(e['old']):i + len(e['old']) + 1] == ' ': e = dict(e, old=e['old'] + ' ')   # mid-line: one space stays
        if not e.get('exact_case'):
            e = dict(e, new=keep_case(e['old'], e['new'], any(c.isalpha() for c in text) and text.upper() == text))
        if e['old'] == e['new']: return 'unchanged (case-only change, source capitals kept)'
        rest = following(lines, spans)
        missing = {s['font'] for l in [spans] + rest for s in l if not font_of(s)}
        if missing: return 'UNSUPPORTED FONT (no installed file): ' + ', '.join(sorted(missing))
        chars = [(ch, s) for s in spans for ch in s['text']]
        # the glyph's real position: font widths miss kerning, and a band started short wipes the char before (kotak p6 "limits.")
        x0 = [c for s in spans for c in s['chars']][i]['origin'][0]
        y = spans[0]['origin'][1]
        tc = tracking(spans)
        # new tail, each character keeping the style of the source character it replaces
        old_tail = chars[i:]
        new_tail = []
        MARK = lambda sp: sp['text'].strip() in ('®', '™', '©', '℠')   # a raised small mark: its style is not the word's
        for k, ch in enumerate(e['new']):
            j = min(k, len(e['old']) - 1)
            while j > 0 and MARK(old_tail[j][1]) and not (ch in '®™©℠'): j -= 1   # ushering p3: the space after "Kubernetes" took the ® size
            new_tail.append((ch, old_tail[j][1]))
        new_tail += old_tail[len(e['old']):]
        measure = max([spans[-1]['bbox'][2]] + [l[-1]['bbox'][2] for l in rest]) + 0.5
        right = spans[-1]['bbox'][2]
        # a paragraph's last line (lines above it, none below) is a body line: it wraps at the column the lines above
        # use, never grows into free space (unified p8 2026-12-08 N-007 ran across the empty right column)
        prev = preceding(lines, spans) if not rest else []
        if prev: measure = max([measure] + [l[-1]['bbox'][2] + 0.5 for l in prev])
        # a table cell's text may use the cell's width, same padding right as left (boost p7 2026-12-08: "an" -> "and"
        # wrapped a 3-line cell onto 4 lines and onto its border), never past free space
        pb = pymupdf.Rect(min(l[0]['bbox'][0] for l in [spans] + rest + prev), min(l[0]['bbox'][1] for l in [spans] + rest + prev),
                          max(l[-1]['bbox'][2] for l in [spans] + rest + prev), max(l[0]['bbox'][3] for l in [spans] + rest + prev))
        cell = min([r for r in cached(page)['rects'] + sub_rects(page) if r.contains(pb) and r.get_area() < 0.05 * page.rect.get_area()], key=lambda r: r.get_area(), default=None)
        if cell: measure = max(measure, min([cell.x1 - (pb.x0 - cell.x0)] + [free_right(page, l) for l in [spans] + rest]))
        if (not rest and not prev) or spans[0]['size'] >= 12:  # a label or heading may grow into free space
            measure = max(measure, min(free_right(page, l) for l in [spans] + rest))
        redact = [band(x0, right, spans[0], stop=next_glyph(lines, spans, right))] + [band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]) for l in rest]
        # a whole line of a stacked centred label (ushering p3 cloud: "Cloud Platform Services for" / "Kubernetes® Solutions",
        # both centred): the new line is centred on the old line's centre, not drawn from its left edge
        c = (spans[0]['bbox'][0] + right) / 2; sz = spans[0]['size']
        if text.strip() == e['old'].strip() and any(
                0.5 < abs(l[0]['origin'][1] - y) < 2.2 * sz and abs((l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2 - c) < 2
                and abs(l[0]['bbox'][0] - spans[0]['bbox'][0]) > 3 for l in orig):
            w = width(new_tail) + tc * len(new_tail); nx = c - w / 2
            lb = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], right, spans[0]['bbox'][3])
            # inside its card (banca-widiba p9 "Customer Interaction Platform" ran over the label's outline): the label's
            # lines are set smaller together, centred (at most 25 %, with [fit:shrink]); else left to the layout below
            card = min([r for r in cached(page)['rects'] if r.contains(lb) and r.get_area() < 0.5 * page.rect.get_area()],
                       key=lambda r: r.get_area(), default=None)
            f = 1.0
            if card and (nx < card.x0 + 2 or nx + w > card.x1 - 2):
                f = (card.width - 2 * min(6, max(2, lb.x0 - card.x0))) / w
                if 'shrink' not in e.get('fit', '') or f < 0.75: f = 0
            if f and nx >= 0 and nx + w <= page.rect.width:
                mates = [l for l in orig if 0.5 < abs(l[0]['origin'][1] - y) < 2.2 * sz and (card + (-1, -1, 1, 1)).contains(
                         pymupdf.Rect(l[0]['bbox'][0], l[0]['bbox'][1], l[-1]['bbox'][2], l[-1]['bbox'][3]))] if f < 1 else []
                for l in [None] + mates:
                    t = new_tail if l is None else [(ch, s) for s in l for ch in s['text']]
                    if f < 1: t = [(ch, dict(s, size=s['size'] * f)) for ch, s in t]
                    ww = width(t) + tc * f * len(t)
                    cx = c if l is None else (l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2
                    s0 = spans[0] if l is None else l[0]
                    lo, hi = (min(x0, cx - ww / 2), max(right, cx + ww / 2)) if l is None else (l[0]['bbox'][0], l[-1]['bbox'][2])
                    page.add_redact_annot(band(lo, hi, s0)); redact_keep_links(page, images=0, graphics=0, text=0); _PAGE.clear()
                    draw(page, cx - ww / 2, y if l is None else l[0]['origin'][1], t, tc * f)
                return 'applied (centred label line re-centred)' if f == 1 else f'applied (centred label set at {f:.0%} in its card)'
        if x0 + width(new_tail) + tc * len(new_tail) <= measure:  # fits on its own line: only that line changes
            page.add_redact_annot(redact[0]); redact_keep_links(page, images=0, graphics=0, text=0); _PAGE.clear()
            draw(page, x0, y, new_tail, tc)
            return 'applied' if x0 + width(new_tail) + tc * len(new_tail) <= right + 1 else 'applied (line longer, into free space)'
        if not rest:   # a one-line text centred in its box (a call-out): re-centre the whole line, same size
            full = chars[:i] + new_tail
            lb = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], spans[-1]['bbox'][2], spans[-1]['bbox'][3])
            boxes = [r for r in cached(page)['rects'] if r.contains(lb) and abs((r.x0 + r.x1) / 2 - (lb.x0 + lb.x1) / 2) < max(3, 0.015 * r.width)
                     and r.get_area() < 0.5 * page.rect.get_area()]
            if boxes:
                box = min(boxes, key=lambda r: r.get_area())
                w = width(full) + tc * len(full)
                nx = (box.x0 + box.x1) / 2 - w / 2
                if nx >= box.x0 + min(8, lb.x0 - box.x0):
                    page.add_redact_annot(band(lb.x0, right, spans[0], stop=next_glyph(lines, spans, right))); redact_keep_links(page, images=0, graphics=0, text=0); _PAGE.clear()
                    draw(page, nx, y, full, tc)
                    return 'applied (centred line re-centred in its box)'
        para_x = rest[0][0]['origin'][0] if rest else spans[0]['origin'][0]
        lead = (rest[0][0]['origin'][1] - y) if rest else 1.2 * spans[0]['size']
        stream = list(new_tail)
        for l in rest:   # a line ending in a hyphen joins the next with none (unified p8 "cutting-" / "edge": not "cutting- edge")
            while stream and stream[-1][0] == ' ': stream.pop()
            if not (stream and stream[-1][0] in '-‐'): stream.append((' ', l[0]))
            stream += [(ch, s) for s in l for ch in s['text']]
        # company and renamed product name kept on one line (user 2026-12-01; unified p8 N-007 split after "Communications")
        glue = ['Tata Communications'] + ([e['new'][e['new'].find('Tata Communications'):]] if 'Tata Communications' in e['new'] else [])
        fit = e.get('fit', '')
        # Laid out first; nothing is removed unless the result fits (an edit that doesn't fit is NOT DONE, no text lost).
        # fit options (change-map Reason cell, chosen by the advisor): [fit:shrink] scales the paragraph down to 85 %;
        # [fit:extra-lines] lets up to 2 extra lines sit over graphics/photos (never over text).
        why = None
        # a shrunk paragraph is re-set from its first line, so all of it shares one size (kotak p6: only the tail was smaller)
        above = preceding(lines, spans) if 'shrink' in fit else []
        # no lines above (the paragraph runs on from the page before, unified p8 2026-12-08 N-103): still re-set from the
        # line start, or the words before the edit stay at full size
        if 'shrink' in fit and not above and i > 0:
            whole, wx, wy, wmeasure = chars[:i] + stream, spans[0]['origin'][0], y, measure
        if above:
            whole = []
            for l in above:
                lc = [(ch, s) for s in l for ch in s['text']]
                while lc and lc[-1][0].isspace(): lc.pop()
                whole += lc + [(' ', l[0])]
            whole += chars[:i] + stream
            wx, wy = above[0][0]['origin'][0], above[0][0]['origin'][1]
            wmeasure = max([measure] + [l[-1]['bbox'][2] + 0.5 for l in above])
        # [fit:shrink-more] (user-chosen only, Power p12 2026-12-05: long name in a narrow cell) goes on down to 70 %
        for k in ([1.0] + [round(1 - 0.03 * j, 2) for j in range(1, 11 if 'shrink-more' in fit else 6)] if 'shrink' in fit else [1.0]):
            if k < 1 and (above or ('shrink' in fit and i > 0)):
                lines_out, why = layout(whole, wx, wx, wmeasure, tc, k, glue)
                if why: continue
                n_old = len(above) + len(rest)
                extra = len(lines_out) - n_old - 1
                if extra > 2: why = f'overflow: needs {extra} extra lines'; continue
                if extra > 0:
                    below = pymupdf.Rect(wx, wy + lead * k * n_old + 0.3 * lead, wmeasure, wy + lead * k * (n_old + extra) + 0.3 * lead)
                    if 'tight' in fit: below.y0 = max(below.y0, max(l[0]['bbox'][3] for l in [spans] + rest))   # a shrunk paragraph's own old lines are not in the way
                    if not room(page, lines, {id(l) for l in [spans] + rest + above}, below, lead * k, 'extra-lines' in fit, 'tight' in fit): why = f'overflow: no room for {extra} extra line(s)'; continue
                redact = ([band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]) for l in above]
                          + [band(spans[0]['bbox'][0], right, spans[0])] + redact[1:])
                x0, y, para_x = wx, wy, wx
                break
            lines_out, why = layout(stream, x0, para_x, measure, tc, k, glue)
            if why: continue
            extra = len(lines_out) - len(rest) - 1
            if extra > 2: why = f'overflow: needs {extra} extra lines'; continue
            if extra > 0:
                below = pymupdf.Rect(para_x, y + lead * k * len(rest) + 0.3 * lead, measure, y + lead * k * (len(rest) + extra) + 0.3 * lead)
                if 'tight' in fit: below.y0 = max(below.y0, max(l[0]['bbox'][3] for l in [spans] + rest))   # a shrunk paragraph's own old lines are not in the way
                if not room(page, lines, {id(l) for l in [spans] + rest + above}, below, lead * k, 'extra-lines' in fit, 'tight' in fit): why = f'overflow: no room for {extra} extra line(s)'; continue
            break
        if why and 'cell' in fit:   # [fit:cell]: re-set the paragraph vertically centred inside its table cell
            got = cell_layout(page, spans, rest, stream, x0, para_x, measure, tc, lead, fit)
            if got: lines_out, k, y = got; why = None
        if why: return why + (' (fit options tried: ' + fit + ')' if fit else '')
        for r in redact: page.add_redact_annot(r)
        redact_keep_links(page, images=0, graphics=0, text=0); _PAGE.clear()
        for n, ln in enumerate(lines_out):
            draw(page, x0 if n == 0 else para_x, y + lead * k * n, ln, tc)
        out = lines_out
        if k < 1: return f'applied (paragraph set at {k:.0%} size on {len(out)} lines, fit:shrink)'
        if len(out) == 1: return 'applied' if x0 + width(out[0]) <= right + 1 else 'applied (line longer, into free space)'
        return f'applied (paragraph re-wrapped onto {len(out)} lines)'
    return None


def fix_hyphens(doc):
    """Trebuchet's hyphen glyph serves U+002D and U+2010; the embedded font's text map picks U+2010, so copy/search
    (and our content checks) would see a different character. Map it back to the plain hyphen the source uses."""
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Type')[1] != '/Font' or doc.xref_get_key(x, 'ToUnicode')[0] != 'xref': continue
        tu = int(doc.xref_get_key(x, 'ToUnicode')[1].split()[0])
        s = doc.xref_stream(tu)
        if re.search(rb'<2010>', s): doc.update_stream(tu, re.sub(rb'<2010>', b'<002D>', s))


def main(src, dst, spec):
    edits = edits_from_map(spec) if spec.endswith('.md') else json.load(open(spec, encoding='utf-8'))
    doc = pymupdf.open(src)
    done, missing, skipped = [], [], []
    anchor(doc, edits)
    for e in edits:
        if 'skip' in e: skipped.append(f"{e['id']}: {e['skip']}"); continue
        r = apply_edit(doc[e['page'] - 1], e)
        if not r:
            # an earlier row re-wrapped the paragraph and the row's words now straddle a line break (maximise p9
            # 2026-12-08: "account with / Kaleyra"): the changed words alone, nearest the row's own line
            ow, nw = e['old'].split(' '), e['new'].split(' '); n = len(ow)
            while len(ow) > 1 and len(nw) > 1 and ow[0] == nw[0]: ow, nw = ow[1:], nw[1:]
            while len(ow) > 1 and len(nw) > 1 and ow[-1] == nw[-1]: ow, nw = ow[:-1], nw[:-1]
            if len(ow) < n and len(' '.join(ow)) >= 4: r = apply_edit(doc[e['page'] - 1], dict(e, old=' '.join(ow), new=' '.join(nw)))
        # a heading with the full name that doesn't fit (GlobalRapide p3 2026-12-07 "Tata Communications Managed UCaaS to
        # the Rescue: ...", no room for a 2nd line): when an earlier row already gave the full name, the short name is
        # used ("once per document", user 2026-12-07) and the change map row says so
        CO = 'Tata Communications '
        if r and r.startswith('overflow') and e['id'].startswith('N') and e['new'].startswith(CO) and spec.endswith('.md')                 and any(x is not e and x.get('new', '').startswith(e['new']) and (x['page'], x['id']) < (e['page'], e['id']) for x in edits):
            short = dict(e, new=e['new'][len(CO):], fit=e.get('fit', '') + ' shrink')
            r2 = apply_edit(doc[e['page'] - 1], short)
            if r2 and not r2.startswith(('UNSUPPORTED', 'overflow')):
                md = pathlib.Path(spec); t = md.read_text(encoding='utf-8')
                row = next(l for l in t.splitlines() if l.startswith(f"| {e['id']} |"))
                c = row.split('|'); c[5] = f" {short['new']} "; c[7] = c[7].rstrip() + ' [short: the full name did not fit; given in full earlier]' + ('' if '[fit:shrink' in c[7] else ' [fit:shrink]') + ' '
                md.write_text(t.replace(row, '|'.join(c)), encoding='utf-8')
                e, r = short, r2 + ' (short name: full name did not fit)'
        bad = not r or r.startswith(('UNSUPPORTED', 'overflow'))
        (missing if bad else done).append(f"{e['id']} p{e['page']}: {e['old']!r} -> {e['new']!r}  {r or 'not found'}")
    doc.subset_fonts()
    fix_hyphens(doc)
    doc.save(dst, garbage=3, deflate=True)
    print(f'applied {len(done)}, not found {len(missing)}, skipped {len(skipped)} -> {dst}')
    for t in done: print('  OK       ', t)
    for t in missing: print('  NOT DONE ', t)
    for t in skipped: print('  SKIPPED  ', t)


if __name__ == '__main__':
    L = lambda t: [{'text': t}]
    assert exact_first([L('and business continuity disciplines'), L('business continuity ')], 'business continuity')[0] == L('business continuity ')
    assert exact_first([L('a b'), L('b')], 'x') == [L('a b'), L('b')]
    sys.stdout.reconfigure(encoding='utf-8')   # piped through tee (run.sh) the console code page can't print 'ﬀ' (vayu-edge-brief)
    main(*sys.argv[1:4])
