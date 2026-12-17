"""Wording edits on OUTLINED text (glyphs drawn as vector paths, no live text: e.g. Illustrator "create outlines").
For each edit it removes the glyph paths of one source line and sets the new line as live Trebuchet text on the same
baseline, with the size, letter spacing and colours measured from the removed glyphs. Rows come from the change map
(Approved N-/L- rows with "[outlined]" in a cell; text_edit.py skips those); the geometry from a JSON file.

  python -P -E tools/inplace/outline_text.py lines <pdf> <page> [x0 y0 x1 y1]   # glyph lines in an area (page pt, y down):
                                                                               #   box, glyph count, word count, colours
  python -P -E tools/inplace/outline_text.py apply <in.pdf> <out.pdf> <change-map.md> <outline-edits.json>

outline-edits.json:
  {"edits": {"L-003": {"box": [x0,y0,x1,y1],     # covers the whole source line's glyphs (nothing else)
                       "bold": false,            # or "bold_upto": 17 (a bold run-in: first 17 chars of old and new)
                       "bold_text": ["access to the"],  # or bold phrases anywhere in the old / new line
                       "italic": true,
                       "colors": ["#717171", "#144CA7"],  # optional: [plain, bold] instead of the old glyphs' colours
                       "align": "left",          # "right": keep the right ink edge; "center": keep the centre (badges)
                       "wrap": 243, "lead": 12,  # optional: wrap the new text at this width onto extra baselines
                       "size": 10, "track": 0}},  # optional: fix size/letter spacing when the fit is poor (kerning)
   "move":  [{"page": 3, "box": [x0,y0,x1,y1], "dy": 12}],   # shift every path fill inside box down by dy pt
   "paint": [{"page": 4, "box": [x0,y0,x1,y1], "from": "#144CA7", "color": "#003080"}]}   # path fills of colour
                                                 #   `from` (after recolour) inside box -> `color` (button, icon tiles)
Glyph colours: each new character takes the colour of the old glyph at the same index (run-in labels keep theirs).
shortcut: top-level page content only (glyphs inside form XObjects are not seen); fills only (f/f*). Size and spacing are
fitted to Windows Trebuchet MS, which is what these PDFs were set in; report other fonts instead of using this.
"""
import json, re, sys
import numpy as np
import pymupdf

TOK = re.compile(rb"""(?P<ws>\s+) | (?P<com>%[^\r\n]*) | (?P<str>\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)) |
    (?P<hex><[0-9A-Fa-f\s]*>) | (?P<dict><<|>>) | (?P<arr>[\[\]]) | (?P<name>/[^\s/\[\]()<>{}%]*) |
    (?P<num>[+-]?(?:\d+\.?\d*|\.\d+)) | (?P<op>[A-Za-z'"*0-9]+|[^\s])""", re.X | re.S)
FONTS = {False: 'C:/Windows/Fonts/trebuc.ttf', True: 'C:/Windows/Fonts/trebucbd.ttf', 'i': 'C:/Windows/Fonts/trebucit.ttf'}
NAMES = {False: 'TrebR', True: 'TrebB', 'i': 'TrebI'}
FONT = {b: pymupdf.Font(fontfile=f) for b, f in FONTS.items()}
_ink = {}


def mul(a, b):
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def rgb(op, n):
    if op == b'k' and len(n) == 4: return tuple((1 - c) * (1 - n[3]) for c in n[:3])
    if op in (b'rg', b'sc', b'scn') and len(n) == 3: return tuple(n)
    if op == b'g' and len(n) == 1: return (n[0],) * 3
    return None


def units(doc, page):
    """Every path fill at the page's top level: {'r': Rect (y down), 'col': rgb 0-1, 's': start, 'e': end, 'ctm'}."""
    page.clean_contents()
    xref = page.get_contents()[0]
    data = doc.xref_stream(xref)
    H = page.mediabox.y1
    ctm, col, stack, nums, path, pstart, opstart, out = [1, 0, 0, 1, 0, 0], (0, 0, 0), [], [], [], None, None, []
    for m in TOK.finditer(data):
        k = m.lastgroup
        if k in ('ws', 'com'): continue
        if k != 'op':
            if opstart is None: opstart = m.start()
            if k == 'num': nums.append(float(m.group()))
            continue
        op = m.group()
        if op in (b'm', b'l', b'c', b'v', b'y', b're', b'h'):
            if not path and pstart is None: pstart = opstart if opstart is not None else m.start()
            if op == b're':
                x, y, w, h = nums[-4:]; pts = [(x, y), (x + w, y + h)]
            else: pts = list(zip(nums[0::2], nums[1::2]))
            path += [(ctm[0] * x + ctm[2] * y + ctm[4], ctm[1] * x + ctm[3] * y + ctm[5]) for x, y in pts]
            if op == b'h' and not path: pass
        elif op in (b'f', b'f*', b'F') and path:
            xs, ys = [p[0] for p in path], [p[1] for p in path]
            out.append({'r': pymupdf.Rect(min(xs), H - max(ys), max(xs), H - min(ys)), 'col': col, 's': pstart,
                        'e': m.end(), 'ctm': ctm})
            path, pstart = [], None
        elif op in (b'n', b'S', b's', b'B', b'B*', b'b', b'b*', b'f', b'f*', b'F'): path, pstart = [], None
        elif op == b'q': stack.append((ctm, col))
        elif op == b'Q' and stack: ctm, col = stack.pop()
        elif op == b'cm' and len(nums) >= 6: ctm = mul(nums[-6:], ctm)
        elif op in (b'k', b'rg', b'g', b'sc', b'scn'): col = rgb(op, nums) or col
        nums, opstart = [], None
    return xref, data, out


def glyphs_in(us, box):
    """Units whose centre is inside box, small enough to be glyphs, in x order, duplicates (same box) dropped."""
    sel = [u for u in us if box.contains((u['r'].tl + u['r'].br) / 2) and u['r'].width < 60 and u['r'].height < 60]   # a 50 pt cover title (instacc p1 2026-12-10) is glyphs too
    uniq = []
    for u in sorted(sel, key=lambda u: u['r'].x0):
        if not any(abs(u['r'].x0 - v['r'].x0) < .3 and abs(u['r'].y1 - v['r'].y1) < .3 and abs(u['r'].x1 - v['r'].x1) < .3 for v in uniq):
            uniq.append(u)
    # glyph parts that overlap in x (e.g. a separate dot) belong to one glyph
    merged = []
    for u in uniq:
        if merged and u['r'].x0 < merged[-1]['r'].x1 - 0.25 * min(u['r'].width, merged[-1]['r'].width) and u['r'].width < 1.5 and merged[-1]['r'].width > 0:
            merged[-1] = dict(merged[-1], r=merged[-1]['r'] | u['r'])
        else: merged.append(dict(u))
    return sel, merged


def ink(ch, bold):
    """Ink extents of one Trebuchet glyph at 1 pt: (x0, x1, top, bottom) relative to the pen and baseline (y up)."""
    if (ch, bold) not in _ink:
        d = pymupdf.open(); p = d.new_page(width=400, height=400)
        p.insert_text((100, 300), ch, fontsize=200, fontfile=FONTS[bold], fontname=NAMES[bold])
        a = np.frombuffer(p.get_pixmap(colorspace=pymupdf.csGRAY).samples, np.uint8).reshape(400, 400) < 128
        cols, rows = np.where(a.any(0))[0], np.where(a.any(1))[0]
        _ink[(ch, bold)] = ((cols[0] - 100) / 200, (cols[-1] + 1 - 100) / 200, (300 - rows[0]) / 200, (300 - rows[-1] - 1) / 200) if len(cols) else None
    return _ink[(ch, bold)]


def fit(gl, chars, size=None, track=None):
    """Least-squares pen x, size, tracking and baseline from glyph boxes matched 1:1 to the non-space chars.
    A given size/track (kerned lines fit badly: Illustrator kerning isn't modelled) leaves only the pen x to fit."""
    A, bx, pos, n = [], [], 0.0, 0
    for i, (ch, bold) in enumerate(chars):
        if ch != ' ':
            g = ink(ch, bold)
            u = gl[n]['r']; n += 1
            A += [[1, pos + g[0], i], [1, pos + g[1], i]]; bx += [u.x0, u.x1]
        pos += FONT[bold].text_length(ch, 1)
    if size is not None:
        pen = float(np.median([b - size * a[1] - (track or 0) * a[2] for a, b in zip(A, bx)])); track = track or 0
    else: (pen, size, track), res, *_ = np.linalg.lstsq(np.array(A), np.array(bx), rcond=None)
    rms = float(np.sqrt(np.mean((np.array(A) @ [pen, size, track] - bx) ** 2)))
    base = [gl[j]['r'].y1 + size * ink(c, b)[3] for j, (c, b) in enumerate((c, b) for c, b in chars if c != ' ')]
    return pen, size, track, float(np.median(base)), rms


def styles(text, e):
    """Font key of each character: True bold, 'i' italic, False regular."""
    if e.get('italic'): return ['i'] * len(text)
    nb = e.get('bold_upto', len(text) if e.get('bold') else 0)
    out = [i < nb for i in range(len(text))]
    for b in e.get('bold_text', []):
        k = text.find(b)
        if k >= 0: out[k:k + len(b)] = [True] * len(b)
    return out


def edits_from_map(path):
    rows = {}
    for line in open(path, encoding='utf-8'):
        c = [x.strip() for x in line.split('|')]
        if len(c) < 10 or c[-2] != 'Approved' or not any('[outlined]' in x for x in c): continue
        rows[c[1]] = {'page': int(c[2]), 'old': c[4], 'new': c[5]}
    return rows


def wrap(chars, width, size, track):
    lines, cur = [[]], 0.0
    words = ''.join(c for c, _ in chars).split(' ')
    k = 0
    for w in words:
        wc = chars[k:k + len(w)]; k += len(w) + 1
        ww = sum(FONT[b].text_length(c, size) + track for c, b in wc)
        sp = FONT[False].text_length(' ', size) + track
        if lines[-1] and cur + sp + ww > width: lines.append([]); cur = 0.0
        if lines[-1]: lines[-1].append((' ', wc[0][1] if wc else False)); cur += sp
        lines[-1] += wc; cur += ww
    return lines


def apply(src, dst, cmap, spec):
    rows, cfg = edits_from_map(cmap), json.load(open(spec, encoding='utf-8'))
    doc = pymupdf.open(src)
    report = []
    for page in doc:
        pno = page.number + 1
        todo = [(rid, dict(rows[rid], **g)) for rid, g in cfg.get('edits', {}).items() if rid in rows and rows[rid]['page'] == pno]
        moves = [m for m in cfg.get('move', []) if m['page'] == pno]
        paints = [m for m in cfg.get('paint', []) if m['page'] == pno]
        if not todo and not moves and not paints: continue
        xref, data, us = units(doc, page)
        cut, wrapped, draws = {}, {}, []
        for rid, e in todo:
            box = pymupdf.Rect(e['box'])
            sel, gl = glyphs_in(us, box)
            old = list(zip(e['old'], styles(e['old'], e)))
            n_old = sum(c != ' ' for c, _ in old)
            if len(gl) != n_old:
                report.append(f'  FAIL {rid} p{pno}: {len(gl)} glyphs in box, old text has {n_old} characters'); continue
            pen, size, track, base, rms = fit(gl, old, e.get('size'), e.get('track'))
            cols = [u['col'] for u in gl]
            new, ci, own = [], 0, [pymupdf.sRGB_to_pdf(int(h[1:], 16)) for h in e.get('colors', [])]
            for ch, b in zip(e['new'], styles(e['new'], e)):
                new.append((ch, b, own[b is True] if own else cols[min(ci, len(cols) - 1)]))
                if ch != ' ': ci += 1
            width = sum(FONT[b].text_length(c, size) + track for c, b, _ in new) - track
            old_w = sum(FONT[b].text_length(c, size) + track for c, b in old) - track
            x = pen + (old_w - width) * {'right': 1, 'center': 0.5}.get(e.get('align'), 0)
            if e.get('align') == 'center': x = (gl[0]['r'].x0 + gl[-1]['r'].x1 - width) / 2   # the ink's centre / right edge,
            if e.get('align') == 'right':   # not the fitted pen's: labels of one column ended up to 3 pt apart (msps 2026-12-15)
                c1, b1, _ = new[-1]; x = gl[-1]['r'].x1 - width + FONT[b1].text_length(c1, size) - size * ink(c1, b1)[1]
            if e.get('align', 'left') == 'left':   # keep the left ink edge (instacc p1: a fitted pen sat 6 pt right of it)
                c0 = next((c, b) for c, b, _ in new if c != ' '); x = gl[0]['r'].x0 - size * ink(*c0)[0]
            lines = wrap([(c, b) for c, b, _ in new], e['wrap'], size, track) if e.get('wrap') else [[(c, b) for c, b, _ in new]]
            k = 0
            for n, ln in enumerate(lines):
                draws.append((x, base + n * e.get('lead', 0), [(c, b, new[k + j][2]) for j, (c, b) in enumerate(ln)], size, track))
                k += len(ln) + 1
            for u in sel: cut[u['s']] = u['e']
            report.append(f'  OK   {rid} p{pno}: size {size:.2f} track {track:+.3f} fit {rms:.2f}pt, {len(lines)} line(s), '
                          f'width {old_w:.1f} -> {width:.1f}pt: {e["new"]!r}')
        shift = {}
        for mv in moves:
            box = pymupdf.Rect(mv['box'])
            for u in us:
                if box.contains((u['r'].tl + u['r'].br) / 2) and u['s'] not in cut:
                    a, b, c, d = u['ctm'][:4]; det = a * d - b * c
                    dx, dy = (c * mv['dy']) / det, (-a * mv['dy']) / det      # page-space (0, -dy) in user space
                    shift[u['s']] = (u['e'], b'q 1 0 0 1 %.4f %.4f cm ' % (dx, dy))
            report.append(f"  MOVE p{pno}: {sum(1 for u in us if box.contains((u['r'].tl + u['r'].br) / 2))} fills down {mv['dy']}pt")
        for pt in paints:
            box, src = pymupdf.Rect(pt['box']), pymupdf.sRGB_to_pdf(int(pt['from'][1:], 16))
            rgbn = b'%.4f %.4f %.4f rg ' % pymupdf.sRGB_to_pdf(int(pt['color'][1:], 16))
            hit = [u for u in us if box.contains((u['r'].tl + u['r'].br) / 2) and u['s'] not in cut and u['s'] not in shift
                   and all(abs(a - b) < 0.03 for a, b in zip(u['col'], src))]
            for u in hit: shift[u['s']] = (u['e'], b'q ' + rgbn)
            report.append(f"  PAINT p{pno}: {len(hit)} fills {pt['from']} -> {pt['color']}")
        out, last = [], 0
        for s in sorted(set(cut) | set(shift)):
            out.append(data[last:s])
            if s in cut: last = cut[s]
            else: e, pre = shift[s]; out.append(pre + data[s:e] + b' Q'); last = e
        out.append(data[last:])
        doc.update_stream(xref, b''.join(out))
        for x, y, ln, size, track in draws:
            for ch, bold, col in ln:
                if ch != ' ':
                    page.insert_text((x, y), ch, fontsize=size, fontfile=FONTS[bold], fontname=NAMES[bold], color=col)
                x += FONT[bold].text_length(ch, size) + track
    doc.save(dst, garbage=3, deflate=True)
    print(f'outline edits -> {dst}'); print('\n'.join(report))


def lines(pdf, pno, box=None):
    doc = pymupdf.open(pdf); page = doc[int(pno) - 1]
    _, _, us = units(doc, page)
    _, gl = glyphs_in(us, pymupdf.Rect(box) if box else page.rect)
    rows = []                                 # a glyph joins the line its vertical span overlaps by half its height
    for u in sorted(gl, key=lambda u: -u['r'].height):
        r = next((r for r in rows if min(r['y1'], u['r'].y1) - max(r['y0'], u['r'].y0) > 0.5 * u['r'].height
                  and u['r'].x0 < r['x1'] + 20 and u['r'].x1 > r['x0'] - 20), None)
        if r: r['g'].append(u); r['x0'] = min(r['x0'], u['r'].x0); r['x1'] = max(r['x1'], u['r'].x1)
        else: rows.append({'y0': u['r'].y0, 'y1': u['r'].y1, 'x0': u['r'].x0, 'x1': u['r'].x1, 'g': [u]})
    for r in sorted(rows, key=lambda r: (round(r['y1']), r['x0'])):
        g = sorted(r['g'], key=lambda u: u['r'].x0)
        bb = pymupdf.Rect(g[0]['r']); [bb.include_rect(u['r']) for u in g]
        h = np.median([u['r'].height for u in g])
        words = 1 + sum(1 for a, b in zip(g, g[1:]) if b['r'].x0 - a['r'].x1 > 0.22 * h)
        cols = sorted({'#%02X%02X%02X' % tuple(round(255 * v) for v in u['col']) for u in g})
        print(f'[{bb.x0:.1f},{bb.y0:.1f},{bb.x1:.1f},{bb.y1:.1f}] glyphs {len(g)} words~{words} {" ".join(cols)}')


if __name__ == '__main__':
    assert styles('a bc d', {'bold_text': ['bc']}) == [False, False, True, True, False, False] and styles('ab', {'bold_upto': 1}) == [True, False]
    assert abs(sum(ink('H', False)[:2]) - 2 * 0.3) < 0.3 and ink('g', False)[3] < 0 < ink('T', False)[2]   # self-check
    if sys.argv[1] == 'lines': lines(sys.argv[2], sys.argv[3], [float(v) for v in sys.argv[4:8]] if len(sys.argv) > 7 else None)
    else: apply(*sys.argv[2:6])
