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


_PINS = {}   # id((char, span)) of a tail character -> its source origin (apply_edit, draw)
_EDIT_OLD = ''   # the old text of the edit apply_edit is making (redact_keep_links' keep_invisible)


def invisible_chars(page):
    """Characters of opacity-0 text (rawdict), each with its span's size."""
    return [dict(c, size=sp['size'], font=sp['font'], flags=sp['flags'], _sp=(bi, li, si)) for bi, b in enumerate(page.get_text('rawdict')['blocks'])
            for li, l in enumerate(b.get('lines', [])) for si, sp in enumerate(l['spans']) if sp.get('alpha') == 0 for c in sp['chars']]


def redact_keep_links(page, keep_invisible=False, **kw):
    """apply_redactions that keeps the page's links: PyMuPDF deletes a link annotation a redaction touches
    (hackathon p4: the "Explore ... AI Studio" button lost its link when its text was edited). keep_invisible: invisible
    text a strip only grazed is kept (air-asia p7 2026-12-09: a white "Dinesh, Lead - ..." line under a re-wrapped
    paragraph was cut, and the content check reported its words lost)."""
    links = page.get_links()
    hid = invisible_chars(page) if keep_invisible else []
    if hid:   # an invisible line holding the edit's old words is its target, not grazed
        spans = {}
        for c in hid: spans.setdefault(c['_sp'], []).append(c)
        hid = [c for cs in spans.values() if not (_EDIT_OLD and _EDIT_OLD in ''.join(c['c'] for c in cs)) for c in cs]
        # a hidden copy of visible text in the same place (font_swap hides a duplicate source line under its twin;
        # connected-vehicles 2026-12-14) is that text: the edit re-sets the visible one, the copy put back read as extra words
        pos = lambda c: (c['c'], round(c['origin'][0]), round(c['origin'][1]))
        seen = {pos(c) for b in page.get_text('rawdict')['blocks'] for l in b.get('lines', []) for sp in l['spans']
                if sp.get('alpha') != 0 for c in sp['chars']}
        hid = [c for c in hid if pos(c) not in seen]
    page.apply_redactions(**kw)
    if hid:   # put back the invisible characters the strips took
        left = {(c['c'], round(c['origin'][0], 1), round(c['origin'][1], 1)) for c in invisible_chars(page)}
        runs = []   # consecutive taken characters of one span as one string: one by one they read back as "Custome r"
        for k, c in enumerate(hid):
            if (c['c'], round(c['origin'][0], 1), round(c['origin'][1], 1)) in left: continue
            if runs and runs[-1][-1][0] == k - 1 and runs[-1][-1][1]['_sp'] == c['_sp']: runs[-1].append((k, c))
            else: runs.append([(k, c)])
        for r in runs:
            c = r[0][1]; f = font_of(c)   # its own font: in another, the brand-font pass re-sets it with the visible line it touches
            page.insert_text(c['origin'], ''.join(x['c'] for _, x in r), fontsize=c['size'], fontname=f[1] if f else 'helv',
                             fontfile=f[0] if f else None, render_mode=3)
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
    if not stem or stem not in FILES: return EMBED.get(span['font'].split('+')[-1])
    if stem not in _CACHE: _CACHE[stem] = (FILES[stem], 'F' + re.sub(r'\W', '', stem)[:12], pymupdf.Font(fontfile=FILES[stem]))
    return _CACHE[stem]


EMBED = {}   # base font name -> (file, pdf name, Font): the source's own embedded font when no installed file matches


def load_embedded(doc):
    """The source's embedded fonts as files, for spans no installed font matches (voice magazine p5 2026-12-14:
    GothamNarrow-Medium is not installed; its subset in the PDF has every glyph a deletion or a missing letter needs)."""
    import tempfile
    for page in doc:
        for xref, ext, _, name, _, _ in page.get_fonts():
            base = name.split('+')[-1]
            if base in EMBED or ext in ('n/a', '') or font_of({'font': base, 'flags': 0}): continue
            buf = doc.extract_font(xref)[3]
            if not buf: continue
            fp = os.path.join(tempfile.gettempdir(), f'te-{abs(hash(buf))}.{ext}')
            open(fp, 'wb').write(buf)
            EMBED[base] = (fp, 'E' + re.sub(r'\W', '', base)[:12], pymupdf.Font(fontbuffer=buf))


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
        if not page.isdigit() or orig.startswith('(image'): rows.append({'id': rid, 'skip': 'image text, not live text'}); continue   # not every "(": fs-infobrief p2 2026-12-11 "(BFSI) have" was skipped
        fit = ' '.join(re.findall(r'\[fit:([a-z-]+)\]', ' '.join(c)))
        if c[6] == 'LANGUAGE' and len(prop) - len(orig) <= 2: fit += ' shrink'  # a hyphen must not block delivery (sovereign p5)
        rows.append({'id': rid, 'page': int(page), 'old': orig, 'new': prop, 'fit': fit, 'line': c[3],
                     'hidden': any('[hidden]' in x for x in c) and not prop,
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
    """Pieces of one visual line joined back into one line, for apply_edit only (lines_of keeps the source count that
    the change map's Line ids use):
      - word pieces of a justified line: font_swap sets it word by word and MuPDF reads each wide-spaced word as a line
        of its own, so a name over several words was never found (revenue-cycle p1 2026-12-09: "InstaCC(TM) Cloud" left);
      - a raised "TM" / "(R)" right after the line, and the text after it: the mark moves with a renamed word instead of
        staying behind a gap (webexcontact p1/p2 2026-12-09: "Our CCaaS          TM is"). Its span gets `_raise`, the
        offset from the line's baseline, which draw() keeps."""
    MARKS = ('TM', '™', '®', 'SM', '℠')
    mark = lambda l: l[0]['text'].strip() in MARKS   # the text after the mark may share its line ("TM is a next-gen")
    nxt, prev = {}, {}
    def link(l, m):
        nxt[id(l)] = id(m); prev[id(m)] = l
    for l in lines:   # word pieces, and a mark glued to a line's end
        if mark(l): continue
        e, y, sz = l[-1]['bbox'][2], l[-1]['origin'][1], l[-1]['size']
        free = lambda m: m is not l and id(m) not in prev
        mk = [m for m in lines if free(m) and mark(m) and m[0]['size'] < 0.8 * sz and abs(m[0]['bbox'][0] - e) < 0.6
              and y - sz < m[0]['origin'][1] < y]
        if mk: link(l, mk[0]); continue
        sp = l[-1]['text'].endswith(' ')
        # a bullet or icon before the words (vayu gpu datasheet p2: "" 12 pt left of "Multi-cloud") is no word piece
        if not sp and not any(c.isalnum() for s_ in l for c in s_['text']): continue
        # ...also pieces with no space at all (food case study p1 2026-12-09: a Word justified line, one piece per word;
        # "GlobalRapide" re-wrapped alone put "UCaaS" after the next line's end): a word gap, a space span is added
        m = min((m for m in lines if free(m) and abs(m[0]['origin'][1] - y) < 0.3 and abs(m[0]['size'] - sz) < 0.2
                 and (0 if sp else 0.15 * sz) <= m[0]['bbox'][0] - e < (2 if sp else 1.5) * sz), key=lambda m: m[0]['bbox'][0], default=None)
        if m is None: continue
        if not sp and l[-1].get('chars') and m[0]['text'][:1].strip():
            b = l[-1]['bbox']
            l.append(dict(l[-1], text=' ', bbox=(e, b[1], m[0]['bbox'][0], b[3]), origin=(e, y),
                          chars=[dict(l[-1]['chars'][-1], c=' ', origin=(e, y), bbox=(e, b[1], m[0]['bbox'][0], b[3]))]))
        link(l, m)
    for l in lines:   # the text after a mark, back on the line's baseline
        if not (mark(l) and id(l) in prev): continue
        base = prev[id(l)][-1]; e, y, sz = l[-1]['bbox'][2], base['origin'][1], base['size']
        l[0]['_raise'] = l[0]['origin'][1] - y
        if len(l) > 1: continue
        m = min((m for m in lines if m is not l and id(m) not in prev and abs(m[0]['origin'][1] - y) < 0.3
                 and abs(m[0]['size'] - sz) < 0.2 and -0.3 <= m[0]['bbox'][0] - e < 2 * sz), key=lambda m: m[0]['bbox'][0], default=None)
        if m is not None: link(l, m)
    by_id, out = {id(l): l for l in lines}, []
    for l in lines:
        if id(l) in prev: continue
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


def bulleted(page, l):
    """A list item's first line: a small dot or bullet glyph just left of its first word (vno p4 2026-12-09: "InstaCC
    Global" renamed longer re-wrapped the next three bullet items as one paragraph, the words ran across the bullets)."""
    if page is None: return False
    # Some PDFs encode bullet glyphs as U+FFFD in ToUnicode rather than as
    # vector dots. Treat that text marker as a list boundary too, or a reflow
    # can pull neighbouring list items into the edited paragraph.
    if re.match(r'^\s*[�•●▪■◦·‣⁃–-]\s', ''.join(s['text'] for s in l)):
        return True
    # a numbered item ("1) One of the key areas", "2. ", "a) "): intelligent-last-mile p13 2026-12-14, a renamed line
    # above re-wrapped "1) One of the key areas where MOVE is" into its paragraph and the words were lost
    if re.match(r'^\s*(?:\d{1,2}|[a-z])[.)]\s', ''.join(s['text'] for s in l)):
        return True
    sz, (x, y) = l[0]['size'], l[0]['origin']
    near = lambda r: x - 2.5 * sz < r.x1 <= x + 0.5 and y - sz < (r.y0 + r.y1) / 2 < y
    c = cached(page)
    return any(near(r) and r.width <= 0.6 * sz and r.height <= 0.6 * sz for r in c['solid'])         or any(near(r) and t.strip() in ('•', '●', '▪', '■', '◦', '·', '-', '–') for r, t in c['lines'])


def line_step(lines, spans):
    """Baseline step of the paragraph around `spans`: the nearest same-size line above or below at the same left edge."""
    size, y, x = spans[0]['size'], spans[0]['origin'][1], spans[0]['origin'][0]
    return min((abs(l[0]['origin'][1] - y) for l in lines if l is not spans and abs(l[0]['size'] - size) < 0.2
                and 0.9 * size < abs(l[0]['origin'][1] - y) < 1.9 * size and abs(l[0]['origin'][0] - x) < 3), default=None)


def looks(line):
    """(bold, colour) when every inked span of the line has the same; None for a mixed line (an inline bold word)."""
    k = {((sp['flags'] & 16) or 'bold' in sp['font'].lower() or 'black' in sp['font'].lower(), sp['color']) for sp in line if sp['text'].strip()}
    return k.pop() if len(k) == 1 else None


def hid(l):
    """An invisible copy of a line (opacity 0: drawn again under the visible one; connected-vehicles 2026-12-14, white once
    font_swap re-set it): never the line edited nor part of its paragraph; its style became the new line's."""
    return all(sp.get('alpha') == 0 for sp in l if sp['text'].strip())


def dash_inside(prev, l):
    """A line starting with a sentence's own dash ("... data centres worldwide / – ensuring large builds", always-game p2
    2026-12-15), not a dash list item: the line above is as wide, stops mid-sentence and is no dash item itself."""
    a, b = (''.join(s['text'] for s in x).strip() for x in (prev, l))
    return bool(re.match(r'[–-]\s+[a-z]', b) and re.search(r'[a-z,]$', a) and not re.match(r'[–-]\s', a) and prev[-1]['bbox'][2] >= l[-1]['bbox'][2])


def following(lines, spans, page=None):
    """Lines that continue the same paragraph below `spans`: same left edge (or the paragraph's), same size."""
    size, y, x = spans[0]['size'], spans[0]['origin'][1], spans[0]['origin'][0]
    out, step, prev = [], line_step(lines, spans), spans
    while True:
        nxt = [l for l in lines if not hid(l) and abs(l[0]['size'] - size) < 0.2 and 0.9 * size < l[0]['origin'][1] - y < 1.9 * size
               and abs(l[0]['origin'][0] - x) < 3]
        if not nxt: return out
        l = min(nxt, key=lambda l: l[0]['origin'][1])
        # a step wider than the paragraph's own line step is a paragraph gap (signalling-2022 2026-12-14: 13 pt lines,
        # 16 pt between paragraphs; a renamed line re-wrapped two paragraphs into one)
        if step and abs(l[0]['origin'][1] - y) > 1.15 * step: return out
        # a blank line ends the paragraph (whatsapp-buttons p5 2026-12-08: Work Sans spacer lines survive the font swap,
        # and every edit above them was refused as UNSUPPORTED FONT)
        if not ''.join(s['text'] for s in l).strip(): return out
        if bulleted(page, l) and not dash_inside(prev, l): return out   # the next list item
        # a line all in another weight or colour is another paragraph: a bold card title over its body text (smarter
        # cities p5 2026-12-14: "Smart Parking" renamed, the body "Sensors in each ..." was re-wrapped into the title)
        if looks(prev) and looks(l) and looks(prev) != looks(l): return out
        out.append(l); y = l[0]['origin'][1]; prev = l


def preceding(lines, spans, page=None):
    """Lines above `spans` in the same paragraph (same left edge, same size, one line apart), top line first."""
    size, y, x = spans[0]['size'], spans[0]['origin'][1], spans[0]['origin'][0]
    out, step = [], line_step(lines, spans)
    if bulleted(page, spans): return out   # a list item's first line: the lines above are other items
    while True:
        prv = [l for l in lines if not hid(l) and abs(l[0]['size'] - size) < 0.2 and 0.9 * size < y - l[0]['origin'][1] < 1.9 * size
               and abs(l[0]['origin'][0] - x) < 3
               # same colour and weight: a heading of the body's size is not part of the paragraph (kotak p6)
               and l[0]['color'] == spans[0]['color'] and (l[0]['flags'] & 16) == (spans[0]['flags'] & 16)]
        if not prv: return out[::-1]
        l = max(prv, key=lambda l: l[0]['origin'][1])
        # a step wider than the paragraph's own line step is a paragraph gap (signalling-2022 2026-12-14: 13 pt lines,
        # 16 pt between paragraphs; a renamed line re-wrapped two paragraphs into one)
        if step and abs(l[0]['origin'][1] - y) > 1.15 * step: return out[::-1]
        y = l[0]['origin'][1]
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
        if bulleted(page, l): return out[::-1]


def band(x0, x1, s, right=0.5, stop=float('inf'), start=float('-inf')):
    """Redaction area for one line: a thin strip through the letters' middle. The full bbox of a tightly set line
    overlaps the next line's glyphs, and the redaction then deletes that line too (whitepaper p6 "Connect (MCC)").
    The side margins (0.2 pt left, `right` pt right) shrink with the size: in 0.38 pt text a glyph is 0.1 pt wide and a
    fixed 0.2 pt took the "o " before the match (instacc-cloud p4 2026-12-09: "migrating t our CCaaS")."""
    oy, k = s['origin'][1], min(1.0, s['size'] / 8)
    # start: the glyph before ends there (ucc-cx p5 2026-12-10: "(IZO™ Cloud)" -> "Cloud)", the "(" overlapped the band by 0.2 pt)
    return pymupdf.Rect(max(x0 - 0.2 * k, start), oy - 0.6 * s['size'], min(x1 + right * k, stop - 0.01), oy - 0.2 * s['size'])


def next_glyph(lines, spans, right):
    """x of the first glyph of another line that starts at the line's end inside its band (a raised "TM" after the
    name: webexcontact p1 2026-12-09, the 0.5 pt margin took its T and left "CCaaS M")."""
    oy, sz = spans[0]['origin'][1], spans[0]['size']
    return min((c['bbox'][0] for l in lines if l is not spans for t in l for c in t['chars'] if right - 0.01 <= c['bbox'][0] < right + 0.5
                and c['bbox'][1] < oy - 0.2 * sz and c['bbox'][3] > oy - 0.6 * sz), default=float('inf'))


_COATS = 1   # copies of the line being edited the source paints over each other (apply_edit sets it)


def draw(page, x, y, chars, tc):
    for _ in range(_COATS):
        cx = x
        for c in chars:
            ch, s = c
            pin = _PINS.get(id(c))
            if pin and abs(pin[1] - y) < 1: cx = max(cx, pin[0])   # on its source line: not left of its source start
            if not ch.strip('\r\n'): continue   # insert_text fails on '' and on a bare line break
            ff, fname, fo = font_of(s)
            # a Symbol-font bullet (signalling-2022 p1 2026-12-14): the embedded subset has no U+2022 glyph and drew a box;
            # the glyph comes from a font of the same line that has it
            if not fo.has_glyph(ord(ch)):
                ff, fname, fo = next((f for f in (font_of(t) for _, t in chars) if f and f[2].has_glyph(ord(ch))), (ff, fname, fo))
            col =tuple(((s['color'] >> sh) & 255) / 255 for sh in (16, 8, 0))
            page.insert_text((cx, y + s.get('_raise', 0)), ch, fontsize=s['size'], fontfile=ff, fontname=fname, color=col)   # a raised mark stays raised (joined)
            cx += fo.text_length(ch, s['size']) + tc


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


_VOCAB = set()   # lower-case words of the whole document (main), to tell a line-break hyphen from a compound's

def join_line(st, lc):
    """Appends line lc to the stream st as re-wrapped text: a space between lines; a line ending in a hyphen joins with none,
    and the hyphen goes when it only broke a word ("lev-" / "eraging", ilm p13 2026-12-14): the joined word is in the document,
    or the second half is not a word of its own. A word after it and the join unknown ("asset-" / "tracking") keep it."""
    while st and st[-1][0].isspace(): st.pop()
    if not st or not lc: st += lc; return st
    if st[-1][0] not in '-‐': st.append((' ', lc[0][1]))
    else:
        k = len(st) - 1
        while k and st[k - 1][0].isalpha(): k -= 1
        a, b = ''.join(c for c, _ in st[k:-1]), re.match(r'[^\W\d_]*', ''.join(c for c, _ in lc))[0]
        if a and b[:1].islower() and ((a + b).lower() in _VOCAB or b.lower() not in _VOCAB): st.pop()
    st += lc
    return st
_VOCAB.update({'cutting', 'edge', 'be', 'low', 'below', 'tracking'})
_j = lambda a, b: ''.join(c for c, _ in join_line([(c, 0) for c in a], [(c, 0) for c in b]))
assert [_j('lev-', 'eraging'), _j('be-', 'low'), _j('cutting-', 'edge'), _j('asset-', 'tracking'), _j('ends ', 'here')] == ['leveraging', 'below', 'cutting-edge', 'asset-tracking', 'ends here']
_VOCAB.clear()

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
        ds = page.get_drawings()
        # an outline only blocks where it is drawn (red-cross p1 2026-12-09: the page frame's L-shaped grey lines, their
        # box covering the whole cover, left the renamed title no room): stroke-only paths count segment by segment
        # +0.5 pt: a straight rule is a zero-width rect, and an empty rect never intersects (5-ways-banking p17 2026-12-09:
        # a renamed heading's second line ran into the stat columns' vertical dividers)
        solid = [d['rect'] for d in ds if d.get('fill')] + [(pymupdf.Rect(*it[1], *it[1]) | it[-1] if it[0] == 'l' else pymupdf.Rect(it[1])
                 if it[0] == 're' else it[1].rect if it[0] == 'qu' else pymupdf.Rect(it[1], it[1]) | it[2] | it[3] | it[4]) + (-0.5, -0.5, 0.5, 0.5)
                 for d in ds if not d.get('fill') for it in d['items']]
        _PAGE[k] = dict(rects=[d['rect'] for d in ds], solid=solid, images=[pymupdf.Rect(i['bbox']) for i in page.get_image_info()],
                        # a band painted as a shading through a clip is no drawing: its clip is its edge (area_free only)
                        clips=[pymupdf.Rect(d['scissor']) for d in page.get_drawings(extended=True) if d.get('type') == 'clip' and d.get('scissor')],
                        # invisible text (opacity 0) blocks no layout: it is no ink (connected-vehicles p2 2026-12-14)
                        lines=[(pymupdf.Rect(ln['bbox']), ''.join(x['text'] for x in ln['spans']))
                               for b in page.get_text('dict')['blocks'] for ln in b.get('lines', [])
                               if not all(x.get('alpha') == 0 for x in ln['spans'] if x['text'].strip())])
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
    # clips too (revenue-cycle p3 2026-12-09: a heading's second line went below its blue banner, a shading in a clip)
    # [fit:extra-lines] may sit over graphics, never out of the card that holds the paragraph (video playbook p8 2026-12-09:
    # the 4th line crossed the white card's bottom edge): a shape holding the line above but not this one
    if text_only: return not any(d.contains(pymupdf.Point(r.x0 + 1, r.y0 - 2)) and not d.contains(r) and d.get_area() < 0.6 * page.rect.get_area()
                                   and d.width < 0.9 * page.rect.width for d in c['solid'])   # a card, not a full-width band (dc-dynamic p1 title runs onto the photo)
    return not any(d.intersects(r) and not d.contains(r) for d in c['solid'] + c['clips'])


def push_down(page, lines, ours, top, dy):
    """Make room on a plain text page: every text line below `top` moves down by dy (maximise p9 2026-12-08: a renamed
    paragraph needed two more lines, the next paragraph was in the way and half the page was empty). Only when nothing
    but text and underlines is below, the fonts are installed, the page has the room, and no other column's paragraph
    would be cut in two. Underlines and link areas follow in design.py (realign_underlines)."""
    c = cached(page)
    low = [[s for s in l if s['text'].strip()] for l in lines if l[0]['origin'][1] > top]
    low = [l for l in low if l]
    # nothing below to push: the area was not free because of a shape (isansys p1 2026-12-09: a title's fifth line
    # went over the customer logo pill); moving no text makes no room
    if not low: return False
    if any(not font_of(s) for l in low for s in l): return False
    if max(l[0]['bbox'][3] for l in low) + dy > page.rect.height - 36: return False
    box = pymupdf.Rect(min(l[0]['bbox'][0] for l in low), top, max(l[-1]['bbox'][2] for l in low), max(l[0]['bbox'][3] for l in low))
    # white (or nearly white) boxes are a Word export's line backgrounds: nothing to see, nothing to move
    # ...line-sized ones only: a white card (video playbook p8 2026-12-09) is a box the text must stay in
    solid = [d['rect'] for d in page.get_drawings() if not (d.get('fill') and min(d['fill']) >= 0.94 and not d.get('color') and d['rect'].height < 3 * dy)]
    if any(r.y1 > top and r.height > 1.5 and not r.contains(box) for r in solid) or any(r.y1 > top for r in c['images']): return False
    for l in low:
        if any(id(u) not in ours and u[0]['origin'][1] <= top and 0 < l[0]['origin'][1] - u[0]['origin'][1] < 1.9 * u[0]['size']
               and abs(u[0]['origin'][0] - l[0]['origin'][0]) < 3 and abs(u[0]['size'] - l[0]['size']) < 0.2 and ''.join(s['text'] for s in u).strip()
               for u in lines): return False
    for l in low: page.add_redact_annot(band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]))
    redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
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
    return push_down(page, lines, ours, below.y0, below.height) or push_in_card(page, lines, ours, below.y0, below.height)


def push_in_card(page, lines, ours, top, dy):
    """push_down inside one drawn card only (multimodal logistics p2 2026-12-18: a renamed card title needs a 2nd line,
    the card's description is right below and the card has the room under it; push_down refuses, the page is full of
    shapes). The text below `top` inside the smallest card holding the edited line moves down by dy, when it all still
    fits in the card and nothing else of the card's band is in the way."""
    own = [l for l in lines if id(l) in ours]
    if not own: return False
    lr = pymupdf.Rect(min(l[0]['bbox'][0] for l in own), min(l[0]['bbox'][1] for l in own),
                      max(l[-1]['bbox'][2] for l in own), max(l[0]['bbox'][3] for l in own))
    d = card_of(page, lr)
    if not d: return False
    card = d['rect']
    box = lambda l: pymupdf.Rect(l[0]['bbox'][0], l[0]['bbox'][1], l[-1]['bbox'][2], l[0]['bbox'][3])
    low = [[s for s in l if s['text'].strip()] for l in lines if id(l) not in ours and l[0]['origin'][1] > top and card.contains(box(l))]
    low = [l for l in low if l]
    if not low or any(not font_of(s) for l in low for s in l): return False
    # the card's inside bottom edge under each line (a ring outline, a slanted side), not its box
    if any(l[0]['bbox'][3] + dy > top + min(ray(d, x, top, 0, 1) for x in (l[0]['bbox'][0] + 0.5, l[-1]['bbox'][2] - 0.5)) - 1 for l in low): return False
    for l in low: page.add_redact_annot(band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]))
    redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
    for l in low: draw(page, l[0]['origin'][0], l[0]['origin'][1] + dy, [(ch, s) for s in l for ch in s['text']], tracking(l))
    return True


def free_right(page, spans):
    """Right edge a one-line label can grow to: the next text on its band, else the page margin (mirror of its left)."""
    b = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], spans[-1]['bbox'][2], spans[-1]['bbox'][3])
    # the page's left text margin mirrored (unified p7: a right-column heading at x 442 mirrored its own x to 400)
    edge = page.rect.width - max(min([r.x0 for r, t in cached(page)['lines'] if t.strip()] + [b.x0]), 20)
    for r, t in cached(page)['lines']:
        # 2 em short of the next text: nearer, joined() reads both as one line and the next edit wraps under this one's
        # left edge (logistics card titles 2026-12-18: card 3's "Analytics" landed under card 2)
        if r.x0 >= b.x1 - 1 and r.y0 < b.y1 and r.y1 > b.y0 and t.strip(): edge = min(edge, r.x0 - max(6, 2 * spans[0]['size']))
    # a picture or a drawn shape beside the label stops it too (practo cover 2026-12-08: the renamed title ran over the
    # shield icon and the photo); one that holds the label is its background, not an obstacle
    for r in cached(page)['rects'] + cached(page)['images']:
        if r.x0 >= b.x1 - 1 and r.y0 < b.y1 and r.y1 > b.y0 and not r.contains(b): edge = min(edge, r.x0 - 6)
    # a card drawn as a picture holds the label: its right padding mirrors the left (leonardo p3 2026-12-10: the white
    # card with its shadow is one image; a renamed line ran past it onto the Cobalt band)
    # ...never left of where the label already ends: then the picture is a background (multimodal logistics p2 2026-12-18:
    # a 40 % page graphic running off the page set the edge at 567, left of the card title's own start at 618)
    for r in cached(page)['images']:
        if r.contains(b) and r.get_area() < 0.5 * page.rect.get_area() and r.x1 - max(6, b.x0 - r.x0) >= b.x1: edge = min(edge, r.x1 - max(6, b.x0 - r.x0))
    # a card drawn as a filled path (an arrow shape) holds the label: same padding right as left
    # ...measured to its inside edge at the label's height, not its box (multimodal p2: a slanted chevron, the renamed
    # title ran over the diagonal)
    card = card_of(page, b)
    if card:
        lim = b.x0 + min(ray(card, b.x0, yy, 1, 0) for yy in (b.y0 + 0.5, b.y1 - 0.5)) - 0.5 * spans[0]['size']
        if lim >= b.x1: edge = min(edge, lim)
    return edge


def card_of(page, r):
    """The smallest filled shape (a drawn card) holding `r`, or None."""
    cards = [d for d in page.get_drawings() if d.get('fill') and d['rect'].contains(r) and d['rect'].get_area() < 0.1 * page.rect.get_area()]
    return min(cards, key=lambda d: d['rect'].get_area(), default=None)


def ray(d, x, y, dx, dy):
    """Distance from (x, y), going right (dx=1) or down (dy=1), to the nearest edge of drawing d (curves as chords)."""
    best = float('inf')
    for it in d['items']:
        if it[0] == 're': r = it[1]; pts = [r.tl, r.tr, r.br, r.bl, r.tl]
        elif it[0] == 'qu': q = it[1]; pts = [q.ul, q.ur, q.lr, q.ll, q.ul]
        else: pts = [q for q in it[1:] if hasattr(q, 'x')]
        for a, b in zip(pts, pts[1:]):
            if dx:
                if a.y == b.y or (a.y - y) * (b.y - y) > 0: continue
                t = a.x + (y - a.y) * (b.x - a.x) / (b.y - a.y) - x
            else:
                if a.x == b.x or (a.x - x) * (b.x - x) > 0: continue
                t = a.y + (x - a.x) * (b.y - a.y) / (b.x - a.x) - y
            if t > 0: best = min(best, t)
    return best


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
    global _EDIT_OLD, _COATS
    _COATS = 1; _PINS.clear()
    # spacing only ("DDoS  service" -> "DDoS service"): font_swap re-sets every line with single spaces; edited after the
    # swap the row took the one space left (ddos-protection p2 2026-12-11: "DDoSservice")
    if e['old'] != e['new'] and ' '.join(e['old'].split()) == ' '.join(e['new'].split()):
        return 'unchanged (spacing only: the Trebuchet re-set writes single spaces)'
    _EDIT_OLD = e['old'].strip()
    lines = joined(lines_of(page))
    # a line an earlier edit re-set reads its spaces as U+00A0 (the embedded font's map; pov p6 2026-12-10: L-006 "just few
    # hours" not found after N-007 re-set the paragraph, and once found the re-wrap could not break the line): plain spaces
    for l in lines:
        for sp in l:
            if '\xa0' in sp['text']:
                sp['text'] = sp['text'].replace('\xa0', ' ')
                for c in sp.get('chars', []): c['c'] = ' ' if c['c'] == '\xa0' else c['c']
    orig = _ORIG.setdefault((id(page.parent), page.number), lines)   # first edit on the page: still the source
    order = exact_first(lines, e['old'])
    if e.get('at'):   # the anchored line first; others only when it is gone (e.g. a second-line part already redrawn)
        d = lambda l: abs(l[0]['origin'][0] - e['at'][0]) + abs(l[0]['origin'][1] - e['at'][1])
        near = [l for l in order if d(l) < 3]
        # nearest first when the anchored line moved (interglobe p6 2026-12-07: N-002's re-wrap pushed the "SDWAN" line
        # 12 pt down and N-002b deleted the first "SDWAN" on the page, inside N-003's line)
        order = near + sorted([l for l in order if d(l) >= 3], key=d)
    order = sorted(order, key=hid)   # the visible copy first (hid)
    for spans in order:
        # a line an earlier edit re-set reads U+2010 for '-' until fix_hyphens (instacc p1 2026-12-09: L-004 "on-premise" after L-003)
        text = ''.join(s['text'] for s in spans).replace('‐', '-')
        i = text.find(e['old'])
        if i < 0: continue
        # the source may paint a line several times over itself (darker text; sase p1/p2 2026-12-10): the redaction takes
        # every copy, so every draw() of this edit paints its text as many times, or it reads lighter than its neighbours
        same = lambda l: not hid(l) and ''.join(s['text'] for s in l).replace('‐', '-') == text and abs(l[0]['origin'][0] - spans[0]['origin'][0]) < 0.5 and abs(l[0]['origin'][1] - spans[0]['origin'][1]) < 0.5
        _COATS = min(4, max(1, sum(1 for l in lines if same(l))))
        # a deletion at the line start takes the space after it (interglobe p5 N-001b: "SDWAN expansion" -> " expansion"
        # started the line with a space); at the line end, the space before it
        if not e['new'] and i == 0 and text[len(e['old']):len(e['old']) + 1] == ' ': e = dict(e, old=e['old'] + ' ')
        elif not e['new'] and i > 0 and text[i - 1] == ' ' and not text[i + len(e['old']):].strip(): e = dict(e, old=' ' + e['old']); i -= 1
        elif not e['new'] and i > 0 and text[i - 1] == ' ' and text[i + len(e['old']):i + len(e['old']) + 1] == ' ': e = dict(e, old=e['old'] + ' ')   # mid-line: one space stays
        if not e.get('exact_case'):
            e = dict(e, new=keep_case(e['old'], e['new'], any(c.isalpha() for c in text) and text.upper() == text))
        if e['old'] == e['new']: return 'unchanged (case-only change, source capitals kept)'
        rest = following(lines, spans, page)
        # a space in another font has no glyph to match: it takes its neighbour's font (shiprocket p1 2026-12-09: the
        # spaces of "Tata Communications Kaleyra" were Helvetica, font_swap leaves such a line, the edit was refused)
        for l in [spans] + rest:
            for k, sp in enumerate(l):
                nb = next((o for o in l[k - 1::-1] + l[k + 1:] if o['text'].strip() and font_of(o)), None) if k else next((o for o in l[1:] if o['text'].strip() and font_of(o)), None)
                if not sp['text'].strip() and not font_of(sp) and nb: sp['font'], sp['flags'] = nb['font'], nb['flags']
        # only the spans re-drawn count: a bullet in Symbol before the match is never touched (signalling p1 2026-12-14)
        drawn = [s for k, s in enumerate(spans) if len(''.join(x['text'] for x in spans[:k + 1])) > i] + [s for l in rest for s in l]
        missing = {s['font'] for s in drawn if not font_of(s)}
        # an embedded subset must hold every new character
        missing |= {s['font'] + ' (subset lacks glyphs)' for s in drawn if font_of(s) and font_of(s)[1].startswith('E')
                    and any(c.strip() and not font_of(s)[2].has_glyph(ord(c)) for c in e['new'])}
        if missing: return 'UNSUPPORTED FONT (no installed file): ' + ', '.join(sorted(missing))
        chars = [(ch, s) for s in spans for ch in s['text']]
        # the glyph's real position: font widths miss kerning, and a band started short wipes the char before (kotak p6 "limits.")
        x0 = [c for s in spans for c in s['chars']][i]['origin'][0]
        y = spans[0]['origin'][1]
        tc = tracking(spans)
        # new tail, each character keeping the style of the source character it replaces
        old_tail = chars[i:]
        new_tail = []
        # a raised small mark: its style is not the word's; also typed as letters (seamless-cx p8 2026-12-09: "IZOTM Private"
        # -> "Private" drew "va" in the 6 pt "TM" size)
        MARK = lambda sp: sp['text'].strip() in ('®', '™', '©', '℠', 'TM', 'SM')
        for k, ch in enumerate(e['new']):
            j = min(k, len(e['old']) - 1)
            while j > 0 and MARK(old_tail[j][1]) and not (ch in '®™©℠'): j -= 1   # ushering p3: the space after "Kubernetes" took the ® size
            new_tail.append((ch, old_tail[j][1]))
        new_tail += old_tail[len(e['old']):]
        # a figure in its own drawn box ("Up to [60%] reduction", connected-vehicles p5 2026-12-14): the box stays, Trebuchet
        # runs shorter, the next word slid into it: a boxed word and the word after a box keep their source start (draw)
        src = [c for s in spans for c in s.get('chars', [])]
        if len(src) == len(chars):
            lr = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], spans[-1]['bbox'][2], spans[-1]['bbox'][3])
            figs = [r for r in cached(page)['rects'] if 8 < r.height < 3 * max(s['size'] for s in spans) and r.width < 0.5 * lr.width and r.intersects(lr)]
            box = lambda c: next((n for n, b in enumerate(figs) if b.contains(pymupdf.Point(c['origin'][0] + 1, c['origin'][1] - 2))), None)
            last = box(src[i + len(e['old']) - 1]) if e['old'] else None
            for j in range(i + len(e['old']), len(chars)):
                if not chars[j][0].strip(): continue
                b = box(src[j])
                if figs and j and not chars[j - 1][0].strip() and b != last: _PINS[id(chars[j])] = src[j]['origin']
                last = b
        measure = max([spans[-1]['bbox'][2]] + [l[-1]['bbox'][2] for l in rest]) + 0.5
        right = spans[-1]['bbox'][2]
        # a paragraph's last line (lines above it, none below) is a body line: it wraps at the column the lines above
        # use, never grows into free space (unified p8 2026-12-08 N-007 ran across the empty right column)
        prev = preceding(lines, spans, page) if not rest else []
        if prev: measure = max([measure] + [l[-1]['bbox'][2] + 0.5 for l in prev])
        # a table cell's text may use the cell's width, same padding right as left (boost p7 2026-12-08: "an" -> "and"
        # wrapped a 3-line cell onto 4 lines and onto its border), never past free space
        pb = pymupdf.Rect(min(l[0]['bbox'][0] for l in [spans] + rest + prev), min(l[0]['bbox'][1] for l in [spans] + rest + prev),
                          max(l[-1]['bbox'][2] for l in [spans] + rest + prev), max(l[0]['bbox'][3] for l in [spans] + rest + prev))
        cell = min([r for r in cached(page)['rects'] + sub_rects(page) if r.contains(pb) and r.get_area() < 0.05 * page.rect.get_area()], key=lambda r: r.get_area(), default=None)
        if cell: measure = max(measure, min([cell.x1 - (pb.x0 - cell.x0)] + [free_right(page, l) for l in [spans] + rest]))
        # a label or heading may grow into free space, but not out of the shape that holds it (us-guide-to-mms p13
        # 2026-12-10: a renamed FAQ question ran past its speech bubble)
        if not cell and ((not rest and not prev) or spans[0]['size'] >= 12):
            measure = max(measure, min(free_right(page, l) for l in [spans] + rest))
        before = [c for s in spans for c in s['chars']][i - 1]['bbox'][2] + 0.01 if i > 0 else float('-inf')
        redact = [band(x0, right, spans[0], stop=next_glyph(lines, spans, right), start=min(before, x0))] + [band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]) for l in rest]
        # a whole line of a stacked centred label (ushering p3 cloud: "Cloud Platform Services for" / "Kubernetes® Solutions",
        # both centred): the new line is centred on the old line's centre, not drawn from its left edge
        c = (spans[0]['bbox'][0] + right) / 2; sz = spans[0]['size']
        # also a name inside a one-line centred label (logistics p2 2026-12-18: "CPaaS & Customer Interaction Solutions
        # (Via Kaleyra)" over its centred text grew left onto the hexagon icon): the whole line is re-centred
        whole = chars[:i] + new_tail
        if (text.strip() == e['old'].strip() or (not rest and not prev)) and any(
                0.5 < abs(l[0]['origin'][1] - y) < 2.2 * sz and abs((l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2 - c) < 3   # 3: a line's trailing space moves its centre 2 pt (red-cross p1)
                and abs(l[0]['bbox'][0] - spans[0]['bbox'][0]) > 3 for l in orig):
            w = width(whole) + tc * len(whole); nx = c - w / 2
            lb = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], right, spans[0]['bbox'][3])
            # inside its card (banca-widiba p9 "Customer Interaction Platform" ran over the label's outline): the label's
            # lines are set smaller together, centred (at most 25 %, with [fit:shrink]); else left to the layout below
            cards = sorted([r for r in cached(page)['rects'] if r.contains(lb) and r.get_area() < 0.5 * page.rect.get_area()], key=lambda r: r.get_area())
            card = cards[0] if cards else None
            f = 1.0
            # a white backing under the card's outline is the smallest shape (grofers p3 2026-12-09): the next larger
            # shape around the label that still holds it at >= 75 % is the card
            for cd in [r for r in cards if r.get_area() <= 2.5 * cards[0].get_area()]:   # the card, not a panel around it
                if not (nx < cd.x0 + 2 or nx + w > cd.x1 - 2): card, f = cd, 1.0; break
                card, f = cd, (cd.width - 2 * min(6, max(2, lb.x0 - cd.x0))) / w
                if 'shrink' in e.get('fit', '') and f >= 0.75: break
            else:
                if card and f < 1 and ('shrink' not in e.get('fit', '') or f < 0.75): f = 0
            # no card, [fit:shrink]: back toward the source line's width, at most 15 % (logistics p2 2026-12-18: the
            # re-centred label touched the hexagon icons on both sides)
            if not card and 'shrink' in e.get('fit', '') and w > lb.width: f = max(0.85, lb.width / w)
            if f and nx >= 0 and nx + w <= page.rect.width:
                mates = [l for l in orig if 0.5 < abs(l[0]['origin'][1] - y) < 2.2 * sz and (card + (-1, -1, 1, 1)).contains(
                         pymupdf.Rect(l[0]['bbox'][0], l[0]['bbox'][1], l[-1]['bbox'][2], l[-1]['bbox'][3]))] if f < 1 and card else []
                for l in [None] + mates:
                    t = whole if l is None else [(ch, s) for s in l for ch in s['text']]
                    if f < 1: t = [(ch, dict(s, size=s['size'] * f)) for ch, s in t]
                    ww = width(t) + tc * f * len(t)
                    cx = c if l is None else (l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2
                    s0 = spans[0] if l is None else l[0]
                    lo, hi = (min(spans[0]['bbox'][0], cx - ww / 2), max(right, cx + ww / 2)) if l is None else (l[0]['bbox'][0], l[-1]['bbox'][2])
                    page.add_redact_annot(band(lo, hi, s0)); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                    draw(page, cx - ww / 2, y if l is None else l[0]['origin'][1], t, tc * f)
                return 'applied (centred label line re-centred)' if f == 1 else f'applied (centred label set at {f:.0%}' + (' in its card)' if card else ')')
        # a centred paragraph (leonardo p7 2026-12-10: three centred lead lines, the first grew by the new name and was
        # wrapped from its left edge, the rest left where they were): its lines are re-wrapped together, each new line
        # centred on the paragraph's centre, on the old baselines, never more lines than before (else the usual layout)
        cen = lambda l: (l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2
        wid = lambda l: l[-1]['bbox'][2] - l[0]['bbox'][0]
        def chain(dirn):   # the centred lines above (-1) or below (+1), one baseline step at a time
            got, cur = [], spans
            while True:
                nxt = [l for l in lines if l is not cur and abs(l[0]['size'] - sz) < 0.03 * sz and 0.9 * sz < dirn * (l[0]['origin'][1] - cur[0]['origin'][1]) < 1.9 * sz
                       and abs(cen(l) - c) < max(8, 0.02 * max(wid(l), wid(spans)))]
                if len(nxt) != 1: return got
                got.append(nxt[0]); cur = nxt[0]
        if not rest and not prev and x0 + width(new_tail) + tc * len(new_tail) > measure:
            para = chain(-1)[::-1] + [spans] + chain(1)
            ys = [l[0]['origin'][1] for l in para]; steps = [b - a for a, b in zip(ys, ys[1:])]
            bullet = (''.join(s['text'] for s in spans).lstrip()[:1] or 'x') in '•·▪‣◦●■'   # a bullet's hanging indent is not centring (SASE p21)
            if bullet:   # the bullet's own lines below (same size, one baseline step, same indent) re-wrap with it, hanging indent kept
                para, cur = [spans], spans
                while True:
                    nxt = [l for l in lines if l is not cur and abs(l[0]['size'] - sz) < 0.03 * sz and 0.9 * sz < l[0]['origin'][1] - cur[0]['origin'][1] < 1.9 * sz
                           and (len(para) == 1 and l[0]['bbox'][0] > spans[0]['bbox'][0] + 2 or len(para) > 1 and abs(l[0]['bbox'][0] - para[1][0]['bbox'][0]) < 2)]
                    if len(nxt) != 1: break
                    para.append(nxt[0]); cur = nxt[0]
                if len(para) > 1:
                    st = []
                    for l in para:
                        join_line(st, chars[:i] + new_tail if l is spans else [(ch, s) for s in l for ch in s['text']])
                    while st and st[-1][0].isspace(): st.pop()
                    # the bullet keeps its place and its text starts on the hanging indent, as in the other items
                    # (signalling-2022 p1 2026-12-14: "• Select…" was set one space after the bullet)
                    while st and st[0][0].isspace(): st.pop(0)
                    st = st[1:]
                    while st and st[0][0].isspace(): st.pop(0)
                    hx, rx = para[1][0]['origin'][0], max([measure] + [l[-1]['bbox'][2] for l in para])
                    lead_ = para[1][0]['origin'][1] - spans[0]['origin'][1]
                    glue_ = ['Tata Communications'] + ([e['new'][e['new'].find('Tata Communications'):]] if 'Tata Communications' in e['new'] else []) + e.get('_pending', [])
                    for k in [1.0] + ([round(1 - 0.03 * j, 2) for j in range(1, 11 if 'shrink-more' in e.get('fit', '') else 6)] if 'shrink' in e.get('fit', '') else []):
                        out_, why_ = layout(st, hx, hx, rx, tc, k, glue_)
                        if not why_ and len(out_) <= len(para): break
                    else: out_ = None
                    if out_:
                        for l in para: page.add_redact_annot(band(hx - 0.5 if l is spans else l[0]['bbox'][0], l[-1]['bbox'][2], l[0]))   # the source bullet stays
                        redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                        for n, ln in enumerate(out_):
                            draw(page, hx, spans[0]['origin'][1] + lead_ * k * n, ln, tc)
                        return f'applied (bullet re-wrapped on {len(out_)} lines' + (f', set at {k:.0%})' if k < 1 else ')')
            elif len(para) > 1 and max(steps) - min(steps) < 0.15 * min(steps) and max(l[0]['bbox'][0] for l in para) - min(l[0]['bbox'][0] for l in para) > 3:
                pc = sum(cen(l) for l in para) / len(para)
                st = []
                for l in para:   # a line ending in a hyphen joins the next with none ("on-" / "field")
                    join_line(st, chars[:i] + new_tail if l is spans else [(ch, s) for s in l for ch in s['text']])
                while st and st[-1][0].isspace(): st.pop()
                glue_ = ['Tata Communications'] + ([e['new'][e['new'].find('Tata Communications'):]] if 'Tata Communications' in e['new'] else []) + e.get('_pending', [])
                w_, lim, got = max(wid(l) for l in para), 2 * min(pc - 20, page.rect.width - 20 - pc), None
                for k in [1.0] + ([round(1 - 0.03 * j, 2) for j in range(1, 11 if 'shrink-more' in e.get('fit', '') else 6)] if 'shrink' in e.get('fit', '') else []):
                    for g in (1.0, 1.05, 1.1, 1.15):   # a little wider than the widest old line first, then smaller
                        M = min(w_ * g, lim)
                        out_, why_ = layout(st, pc - M / 2, pc - M / 2, pc + M / 2, tc, k, glue_)
                        if not why_ and len(out_) <= len(para): got = (out_, k); break
                    if got: break
                if got:
                    out_, k = got
                    for l in para: page.add_redact_annot(band(l[0]['bbox'][0], l[-1]['bbox'][2], l[0]))
                    redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                    for n, ln in enumerate(out_):
                        ww = width(ln) + tc * len(ln)
                        draw(page, pc - ww / 2, ys[0] + steps[0] * k * n, ln, tc)
                    return f'applied (centred paragraph re-wrapped on {len(out_)} lines' + (f', set at {k:.0%})' if k < 1 else ')')
        # [fit:rewrap] (satel p3 2026-12-15): a shorter name left a short line mid-paragraph; the lines below are re-wrapped too
        if x0 + width(new_tail) + tc * len(new_tail) <= measure and not (rest and 'rewrap' in e.get('fit', '')):  # fits on its own line: only that line changes
            page.add_redact_annot(redact[0]); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
            draw(page, x0, y, new_tail, tc)
            return 'applied' if x0 + width(new_tail) + tc * len(new_tail) <= right + 1 else 'applied (line longer, into free space)'
        # a one-line heading centred on the page, no box around it (5-ways-banking p17 2026-12-09: "Why Kaleyra?" became
        # "Why Tata Communications Customer Experience Platform?", wrapped and ran into the stat columns' dividers):
        # re-centred on the page between the text margins and the shapes beside it on its band (there: decorative rings),
        # at most 15 % smaller, when no other text is on its band
        if not rest and not prev:
            hb = pymupdf.Rect(spans[0]['bbox'][0], spans[0]['bbox'][1], right, spans[0]['bbox'][3]); W = page.rect.width
            if abs((hb.x0 + hb.x1) / 2 - W / 2) < 3:
                c_ = cached(page); full = chars[:i] + new_tail; w = width(full) + tc * len(full)
                margin = max(20, min([r.x0 for r, t in c_['lines'] if t.strip()] + [hb.x0]))
                row = pymupdf.Rect(margin, hb.y0, W - margin, hb.y1)
                side = [d for d in c_['solid'] if d.intersects(row) and not d.contains(hb)]
                lo = max([margin] + [d.x1 + 4 for d in side if d.x1 <= hb.x0])
                hi = min([W - margin] + [d.x0 - 4 for d in side if d.x0 >= hb.x1])
                f = min(1.0, 2 * min(W / 2 - lo, hi - W / 2) / w)
                cross = any(d.x1 > hb.x0 and d.x0 < hb.x1 for d in side)   # a shape under the old line itself: leave it to the layout
                if f >= 0.85 and not cross and not any(t.strip() and r.intersects(row) and (r & hb).get_area() < 0.5 * r.get_area() for r, t in c_['lines']):
                    t_ = [(ch, dict(s, size=s['size'] * f)) for ch, s in full] if f < 1 else full
                    page.add_redact_annot(band(hb.x0, right, spans[0])); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                    draw(page, W / 2 - w * f / 2, y, t_, tc * f)
                    return 'applied (centred heading re-centred on the page' + (f', set at {f:.0%})' if f < 1 else ')')
                # too long for one line (leonardo p7 2026-12-10: "How Tata Communications Customer Experience Platform
                # addressed ..." ran its second line out of the white strip onto the Cobalt band): two centred lines,
                # smaller together, inside the smallest shape around the heading
                strip = min([r for r in c_['rects'] if r.contains(hb) and r.get_area() < 0.5 * page.rect.get_area()], key=lambda r: r.get_area(), default=None)
                if strip and not cross and not any(t.strip() and r.intersects(strip) and (r & hb).get_area() < 0.5 * r.get_area() for r, t in c_['lines']):
                    glue_ = ['Tata Communications'] + ([e['new'][e['new'].find('Tata Communications'):]] if 'Tata Communications' in e['new'] else [])
                    pad = hb.y0 - strip.y0
                    for k in [round(1 - 0.03 * j, 2) for j in range(0, 11)]:
                        out_, why_ = layout(full, lo, lo, hi, tc, k, glue_)
                        if why_ or len(out_) > 2: continue
                        lead_ = 1.15 * spans[0]['size'] * k
                        top = (hb.y0 + hb.y1) / 2 - (lead_ * len(out_)) / 2   # the two lines centred on the old line's middle
                        if top < strip.y0 + 0.25 * pad or top + lead_ * len(out_) > strip.y1 - 0.25 * pad: continue
                        page.add_redact_annot(band(hb.x0, right, spans[0])); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                        for n, ln in enumerate(out_):
                            draw(page, W / 2 - (width(ln) + tc * k * len(ln)) / 2, top + lead_ * n + 0.8 * spans[0]['size'] * k, ln, tc * k)
                        return f'applied (centred heading on {len(out_)} lines in its strip, set at {k:.0%})'
        # a one-line label blocked on its right (multichannel footer 2026-12-09: "© 2023 Tata Communications. All rights
        # reserved." against the page number) keeps its right edge and grows left, when nothing is there on its band
        if not rest and not prev:
            full = chars[:i] + new_tail; lx = spans[0]['bbox'][0]; nx = right - width(full) - tc * len(full)
            b = spans[0]['bbox']; lh = b[3] - b[1]
            # a line of a left-aligned column (pov p8 2026-12-10: a bullet's second line, its own block, grew left into the
            # sidebar): a text line just above or below starts at the same left edge
            column = any(t.strip() and abs(r.x0 - lx) < 1.5 and not (r.y0 < b[3] and r.y1 > b[1]) and min(abs(r.y0 - b[3]), abs(b[1] - r.y1)) < 1.5 * lh
                         for r, t in cached(page)['lines'])
            # never out of the card that holds it (logistics-network-planning p2 2026-12-18: "Tata Communications IoT & Edge
            # Intelligence" grew left over its card's border)
            lb_ = pymupdf.Rect(lx, b[1], right, b[3])
            box = min([r for r in cached(page)['rects'] if r.contains(lb_) and r.get_area() < 0.5 * page.rect.get_area()], key=lambda r: r.get_area(), default=None)
            if nx >= 20 and not (box and nx < box.x0 + 2) and not column and not any(r.x1 > nx - 6 and r.x0 < lx - 1 and r.y0 < b[3] and r.y1 > b[1] and t.strip() for r, t in cached(page)['lines']):
                page.add_redact_annot(band(lx, right, spans[0])); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                draw(page, nx, y, full, tc)
                return 'applied (line grown to the left, right edge kept)'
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
                    page.add_redact_annot(band(lb.x0, right, spans[0], stop=next_glyph(lines, spans, right))); redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
                    draw(page, nx, y, full, tc)
                    return 'applied (centred line re-centred in its box)'
        para_x = rest[0][0]['origin'][0] if rest else spans[0]['origin'][0]
        lead = (rest[0][0]['origin'][1] - y) if rest else 1.2 * spans[0]['size']
        stream = list(new_tail)
        for l in rest:   # a line ending in a hyphen joins the next with none (unified p8 "cutting-" / "edge": not "cutting- edge")
            join_line(stream, [(ch, s) for s in l for ch in s['text']])
        # company and renamed product name kept on one line (user 2026-12-01; unified p8 N-007 split after "Communications")
        glue = ['Tata Communications'] + ([e['new'][e['new'].find('Tata Communications'):]] if 'Tata Communications' in e['new'] else [])
        # names later rows on this page still have to find on one line (air-asia p7 2026-12-09: N-028's re-wrap broke
        # "Tata Communications / Kaleyra's", N-029 then renamed the next paragraph's name and N-030 was not found)
        glue += e.get('_pending', [])
        fit = e.get('fit', '')
        # Laid out first; nothing is removed unless the result fits (an edit that doesn't fit is NOT DONE, no text lost).
        # fit options (change-map Reason cell, chosen by the advisor): [fit:shrink] scales the paragraph down to 85 %;
        # [fit:extra-lines] lets up to 2 extra lines sit over graphics/photos (never over text).
        why = None
        # a shrunk paragraph is re-set from its first line, so all of it shares one size (kotak p6: only the tail was smaller)
        above = preceding(lines, spans, page) if 'shrink' in fit else []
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
                x0, y = wx, wy   # para_x stays: a bullet's hanging indent (SASE p21 2026-12-11: line 2 under the dot)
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
        redact_keep_links(page, True, images=0, graphics=0, text=0); _PAGE.clear()
        # a one-line title centred over the text below it (logistics card titles 2026-12-18) wraps centred, not from its
        # left edge; a left-aligned title (same left edge as the text below) keeps the plain wrap. Only an edit from the
        # line's start: the words before the edit stay where they are
        mid = lambda l: (l[0]['bbox'][0] + l[-1]['bbox'][2]) / 2
        centred = i == 0 and k == 1.0 and not rest and not prev and len(lines_out) > 1 and any(
            l is not spans and 0 < l[0]['origin'][1] - y < 3 * sz and abs(mid(l) - c) < 2 and abs(l[0]['bbox'][0] - spans[0]['bbox'][0]) > 2
            for l in lines)
        for n, ln in enumerate(lines_out):
            lx = c - (width(ln) + tc * len(ln)) / 2 if centred else x0 if n == 0 else para_x
            draw(page, lx, y + lead * k * n, ln, tc)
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
        if re.search(rb'<2010>', s): doc.update_stream(tu, hyphen_cmap(s))


def hyphen_cmap(s):
    """U+2010 -> U+002D in a ToUnicode CMap. A bfrange whose run covers U+2010 is split so only that one code changes
    (cx-ebook p9 2026-12-10: '<0163> <0165> <2010>' rewritten whole read U+2011 as '.' and the figure dash U+2012 as '/')."""
    # entries are read as strict token groups: a source code can be <2010> too (Segoe UI Symbol has glyph 0x2010)
    tok = lambda body: re.findall(rb'<[0-9A-Fa-f]*>|\[[^\]]*\]', body)
    dst = lambda t: b'<002D>' if t.upper() == b'<2010>' else t

    def rng(lo, hi, d):   # codes lo..hi -> d, d+1, ...
        if d.startswith(b'['): return [b'%s %s [%s]' % (lo, hi, b' '.join(dst(t) for t in tok(d[1:-1])))]
        a, b, u = int(lo[1:-1], 16), int(hi[1:-1], 16), int(d[1:-1] or b'0', 16)
        if len(d) != 6 or not u <= 0x2010 <= u + b - a: return [b'%s %s %s' % (lo, hi, d)]
        h, c = a + 0x2010 - u, lambda n: b'<%0*X>' % (len(lo) - 2, n)
        parts = ([(a, h - 1, u)] if h > a else []) + [(h, h, 0x002D)] + ([(h + 1, b, 0x2011)] if h < b else [])
        return [c(p) + b' ' + c(q) + b' <%04X>' % v for p, q, v in parts]

    def bfrange(m):
        t, ents = tok(m.group(1)), []
        for i in range(0, len(t) - 2, 3): ents += rng(*t[i:i + 3])
        return b'%d beginbfrange\n%s\nendbfrange' % (len(ents), b'\n'.join(ents))

    def bfchar(m):
        t = tok(m.group(1))
        return b'beginbfchar\n%s\nendbfchar' % b'\n'.join(t[i] + b' ' + dst(t[i + 1]) for i in range(0, len(t) - 1, 2))

    s = re.sub(rb'\d+\s+beginbfrange(.*?)endbfrange', bfrange, s, flags=re.S)
    return re.sub(rb'beginbfchar(.*?)endbfchar', bfchar, s, flags=re.S)


def remove_hidden(page, rows):
    """[hidden] removal rows (user 2026-12-09, decisions.md "Hidden placeholder text"): template text under the artwork
    that shares its place with visible text (multichannel p20: "Lorem ipsum" lines on the baselines of the visible
    paragraph; a redaction strip cut the visible words). Removed from the page stream by font instead: every show
    operator in the fonts of these lines goes. Only when all text of the page in those fonts belongs to the rows,
    else None (nothing touched). -> number of operators removed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
    from recolor import TOK
    norm =lambda t: re.sub(r'\s+', ' ', t).strip()
    olds = [norm(e['old']) for e in rows]
    fonts, others = set(), []
    for b in page.get_text('dict')['blocks']:
        for ln in b.get('lines', []):
            t = norm(''.join(s['text'] for s in ln['spans']))
            if not t: continue
            if any(o == t or (o and o in t and len(o) >= 0.8 * len(t)) for o in olds):
                fonts |= {s['font'] for s in ln['spans'] if s['text'].strip()}
            else: others.append(ln)
    if not fonts: return 0 if not any(o in norm(page.get_text()) for o in olds) else None   # already removed (an earlier pass)
    if any(s['font'] in fonts and s['text'].strip() for ln in others for s in ln['spans']): return None
    # resource names per stream: the page and a form can both call different fonts "T1_0" (customer-experiences p3 2026-12-18:
    # the form's MyriadPro and the page's heading font; one name set removed the headings too)
    own = {}
    for f in page.get_fonts(full=True):
        if f[3].split('+')[-1] in fonts: own.setdefault(f[-1], set()).add(f[4].encode())
    n = 0
    # + forms drawn straight on the page (customer-experiences p3 2026-12-18: the hidden mailto line sits in the button's Fm0)
    forms = set(own) & {f[0] for f in page.get_xobjects() if f[2] == 0}
    for x in page.get_contents() + sorted(forms):
        names = own.get(x if x in forms else 0, set())
        out, ops, font, stack = [], [], None, []
        for m in TOK.finditer(page.parent.xref_stream(x)):
            kind, tok = m.lastgroup, m.group()
            if kind in ('ws', 'com'): (ops if ops else out).append(tok); continue
            if kind != 'op': ops.append(tok); continue
            if tok == b'q': stack.append(font)
            elif tok == b'Q': font = stack.pop() if stack else None
            elif tok == b'Tf': font = next((t[1:] for t in ops if t.startswith(b'/')), font)
            if tok in (b'Tj', b'TJ', b"'", b'"') and font in names: n += 1; out.append(b' T* ' if tok in (b"'", b'"') else b' ')
            else: out += ops + [tok]
            ops = []
        page.parent.update_stream(x, b''.join(out + ops))
    # shortcut: page streams + first-level forms only; a hidden line in a nested form stays and is reported NOT DONE below
    left = [o for o in olds if o in norm(page.get_text())]
    return None if left else n


def tj_runs(st):
    """[(start, end, [(a, b, text)])] per Tj/TJ operator of a content stream: its literal strings and where they sit."""
    out = []
    for m in re.finditer(rb'(\[(?:[^\]\\]|\\.)*\]|\((?:[^()\\]|\\.)*\))\s*(TJ|Tj)', st):
        frags = [(m.start(1) + f.start() + 1, m.start(1) + f.end() - 1, f.group(1))
                 for f in re.finditer(rb'\(((?:[^()\\]|\\.)*)\)', m.group(1))]
        out.append((m.start(), m.end(), frags))
    return out


ESC = {b'n': b'\n', b'r': b'\r', b't': b'\t', b'b': b'\b', b'f': b'\f'}
def unesc(b): return re.sub(rb'\\([0-7]{1,3}|.)', lambda m: bytes([int(m[1], 8) & 255]) if m[1][:1].isdigit() else ESC.get(m[1], m[1]), b).decode('latin-1')
def esc(t): return b''.join(b'\\' + bytes([c]) if c in b'\\()' else b'%c' % c if 32 <= c < 127 else b'\\%03o' % c for c in t.encode('latin-1'))


def button_edit(page, e):
    """A row whose words sit in a form button's appearance (interactive-ebook-bfsi p11 2026-12-11: the four "stages"
    pop-ups hold "ensuing", "conectivity"): edited in each appearance stream, inside one text run, left-aligned as set.
    The new text goes in the run's first changed fragment; the kerning of the fragments it replaces is dropped."""
    doc, n = page.parent, 0
    old, new = e['old'], e['new']
    try: old.encode('latin-1'); new.encode('latin-1')
    except UnicodeEncodeError: return None   # shortcut: simple-font strings only; a CID button font needs its CMap
    for w in page.widgets():
        t, v = doc.xref_get_key(w.xref, 'AP/N')
        if t != 'xref': continue
        x = int(v.split()[0]); st = doc.xref_stream(x)
        for s0, s1, frags in reversed(tj_runs(st)):
            text = ''.join(unesc(f[2]) for f in frags)
            i = text.find(old)
            if i < 0: continue
            pos, keep = 0, []   # fragment k covers text[pos:pos+len]
            for a, b, raw in frags:
                t_ = unesc(raw); keep.append((a, b, pos, pos + len(t_))); pos += len(t_)
            j = i + len(old)
            hit = [k for k in keep if k[3] > i and k[2] < j] or [k for k in keep if k[2] <= i <= k[3]][:1]
            if not hit: continue
            first, last = hit[0], hit[-1]
            body = text[first[2]:i] + new + text[j:last[3]]
            # the fragments from first to last become one: their kerning numbers between them go
            st = st[:first[0]] + esc(body) + st[last[1]:]
            n += 1
        if n: doc.update_stream(x, st)
    return f'applied in {n} button appearance(s)' if n else None


def button_text(path):
    """{page: text} of the form buttons' appearances, as button_edit reads them: the content check (compare.mjs) needs it."""
    doc, out = pymupdf.open(path), {}
    for page in doc:
        for w in page.widgets() or []:
            t, v = doc.xref_get_key(w.xref, 'AP/N')
            if t == 'xref':
                out[page.number + 1] = out.get(page.number + 1, '') + ' ' + ' '.join(
                    ''.join(unesc(f[2]) for f in r[2]).encode('latin-1').decode('cp1252', 'replace') for r in tj_runs(doc.xref_stream(int(v.split()[0])) or b''))
    return out


def main(src, dst, spec, hidden_only=False):
    edits = edits_from_map(spec) if spec.endswith('.md') else json.load(open(spec, encoding='utf-8'))
    doc = pymupdf.open(src)
    load_embedded(doc)
    _VOCAB.update(w.lower() for pg in doc   # a word broken at a line end counts whole, hyphen kept
                  for w in re.findall(r'[^\W\d_]+(?:[-\u2010][^\W\d_]+)*', re.sub(r'([-\u2010])\s*\n', r'\1', pg.get_text())))
    done, missing, skipped = [], [], []
    for pno in sorted({e['page'] for e in edits if e.get('hidden')}):
        rows = [e for e in edits if e.get('hidden') and e['page'] == pno]
        r = remove_hidden(doc[pno - 1], rows)
        for e in rows:
            e['skip'] = 'hidden text removed by font'   # never redacted: the strip would cut the visible text in its place
            (done if r is not None else missing).append(f"{e['id']} p{pno}: {e['old']!r} -> ''  " + (f'hidden text removed ({r} show operators)' if r is not None else
                                            'NOT DONE: other text of the page shares its fonts, or it sits in a form'))
    edits = [] if hidden_only else [e for e in edits if not e.get('hidden')]   # hidden_only: before a font re-set (run.sh)
    anchor(doc, edits)
    for n, e in enumerate(edits):
        e['_pending'] = [x['old'].strip() for x in edits[n + 1:] if x.get('page') == e.get('page') and 'skip' not in x and len(x['old'].split()) > 1]
        if 'skip' in e: skipped.append(f"{e['id']}: {e['skip']}"); continue
        r = apply_edit(doc[e['page'] - 1], e)
        if not r:
            # an earlier row re-wrapped the paragraph and the row's words now straddle a line break (maximise p9
            # 2026-12-08: "account with / Kaleyra"): the changed words alone, nearest the row's own line
            ow, nw = e['old'].split(' '), e['new'].split(' '); n = len(ow)
            while len(ow) > 1 and len(nw) > 1 and ow[0] == nw[0]: ow, nw = ow[1:], nw[1:]
            while len(ow) > 1 and len(nw) > 1 and ow[-1] == nw[-1]: ow, nw = ow[:-1], nw[:-1]
            if len(ow) < n and len(' '.join(ow)) >= 4: r = apply_edit(doc[e['page'] - 1], dict(e, old=' '.join(ow), new=' '.join(nw)))
        if not r or r.startswith('UNSUPPORTED'): r = button_edit(doc[e['page'] - 1], e) or r   # page text search also reads button text
        # a heading with the full name that doesn't fit (GlobalRapide p3 2026-12-07 "Tata Communications Managed UCaaS to
        # the Rescue: ...", no room for a 2nd line): when another row gives the full name, the short name is used ("once
        # per document", user 2026-12-07; any row, also a heading split "Tata / Communications X": food case study
        # 2026-12-09, change-map order is not page order) and the change map row says so
        CO = 'Tata Communications '; ci = e['new'].find(CO)   # row ", Tata ..." too
        # the possessive "Tata Communications’ SD-WAN" gets the same fit retries (pov p8 2026-12-10: a bullet line, no room;
        # same length as CO, so its short form never matches an earlier full name and is not used)
        if ci < 0 and 'Tata Communications’' in e['new']: ci = e['new'].find('Tata Communications’')
        sn = e['new'][:ci] + e['new'][ci + len(CO):]
        def note(e, new, tag):   # the change map row says what was done (QA and the change log read it)
            md = pathlib.Path(spec); t = md.read_text(encoding='utf-8')
            row = next(l for l in t.splitlines() if l.startswith(f"| {e['id']} |"))
            c = row.split('|'); c[5] = f" {new} "; c[7] = c[7].rstrip() + f' {tag} '
            md.write_text(t.replace(row, '|'.join(c)), encoding='utf-8')
        if r and r.startswith('overflow') and e['id'].startswith('N') and ci >= 0 and not e['new'][:ci].strip(' ,;:(') and spec.endswith('.md'):
            # the full name stays where automap gave it (first mention, heading, CTA: user 2026-12-07); a line that can't
            # hold it gets more room first (video playbook 2026-12-09: the TOC entry and three headings read only "Video API")
            pos = lambda x: (x['page'], (x.get('at') or (0, 0))[1])
            earlier = any(x is not e and 'Communications ' + e['new'][ci + len(CO):] in x.get('new', '') and pos(x) < pos(e) for x in edits)
            # 85 % first, then extra lines over graphics (a paragraph in a card stays in it: video playbook p8); an all-caps
            # heading keeps the full name down to 70 %; body text takes the short name (when the full name is
            # already given earlier in the document: page, then line) before it gets that small (food case study p1)
            for opt in ['shrink', 'extra-lines'] + (['shrink-more', 'short'] if e['old'].isupper() else ['short', 'shrink-more']):
                if not r.startswith('overflow'): break
                if opt == 'short':
                    if not earlier: continue
                    short = dict(e, new=sn, fit=e.get('fit', '') + ' shrink')
                    r2 = apply_edit(doc[e['page'] - 1], short)
                    if r2 and not r2.startswith(('UNSUPPORTED', 'overflow')):
                        note(e, sn, '[short: the full name did not fit; given in full earlier]' + ('' if 'shrink' in e.get('fit', '') else ' [fit:shrink]'))
                        e, r = short, r2 + ' (short name: full name did not fit)'
                    continue
                if opt in e.get('fit', '').split(): continue   # already tried as set
                r2 = apply_edit(doc[e['page'] - 1], dict(e, fit=e.get('fit', '') + ' ' + opt))
                if r2 and not r2.startswith(('UNSUPPORTED', 'overflow')):
                    note(e, e['new'], f'[fit:{opt}] [full name kept: it did not fit as set]'); r = r2 + f' (fit:{opt}: full name kept)'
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
    _d = {'items': [('l', pymupdf.Point(0, 0), pymupdf.Point(100, 0)), ('l', pymupdf.Point(100, 0), pymupdf.Point(150, 50)),
                    ('l', pymupdf.Point(150, 50), pymupdf.Point(0, 50))]}   # a chevron: top edge to 100, slant to (150, 50)
    assert abs(ray(_d, 10, 20, 1, 0) - 110) < 0.01 and abs(ray(_d, 10, 5, 0, 1) - 45) < 0.01
    L = lambda t: [{'text': t}]
    assert exact_first([L('and business continuity disciplines'), L('business continuity ')], 'business continuity')[0] == L('business continuity ')
    assert exact_first([L('a b'), L('b')], 'x') == [L('a b'), L('b')]
    sys.stdout.reconfigure(encoding='utf-8')   # piped through tee (run.sh) the console code page can't print 'ﬀ' (vayu-edge-brief)
    assert unesc(esc('a(b)\\c\x92')) == 'a(b)\\c\x92' and unesc(rb'It\222s') == 'It\x92s' and [unesc(f[2]) for f in tj_runs(b'[(con)15 (ect\\)ivity)]TJ')[0][2]] == ['con', 'ect)ivity']
    if sys.argv[1] == 'button-text': print(json.dumps(button_text(sys.argv[2])))
    elif sys.argv[1] == 'hidden': main(*sys.argv[2:5], hidden_only=True)
    else: main(*sys.argv[1:4])
