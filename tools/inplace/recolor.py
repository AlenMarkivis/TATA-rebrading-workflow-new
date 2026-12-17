"""In-place recolour of a PDF: rewrites colour operators in page and form content streams, and shading
function colours, from a role map. Nothing else in the PDF is touched (layout, fonts, images stay byte-identical).

Usage: python -P tools/inplace/recolor.py <in.pdf> <out.pdf> <map.json>
map.json: {"text": {"#434142": "#717171", ...},   # colour used to SHOW text (Tj/TJ/'/")
           "fill": {"#009D9A": "#144CA7", ...},   # colour used for paths (fill and stroke) and shadings
           "tolerance": 6}                         # max per-channel difference to count as a match
Optional keys (absent = old behaviour):
  "regions": [{"page": 1, "bbox": [x0,y0,x1,y1], "bold": true, "text": {...}, "text_dark": {...}}, ...]
        text shown in a region uses that region's map first (first region that matches; every given condition must
        hold: page number, text origin inside bbox (page points, y down), bold font yes/no); colours the region
        doesn't map fall back to the global maps. Text only: paths/shadings use the global "fill" map.
  "mesh": "map" | ["#003080", "#144CA7"] | {"1": [...], "*": "map"}
        recolour mesh shadings (types 4-7, DeviceRGB, colours in the stream): "map" = every vertex through "fill";
        [dark, light] = luminance of the shading's vertices spread onto that ramp; a dict picks by page ("*" = rest).
  "forms": {"320": {"#4DD9FF": "#00AAFF"}}
        fill map used first inside that form XObject (by xref, from the source PDF): one shape that shares its colour
        with others but plays another role (e.g. a diagram circle vs the bullets of the same azure).
  "implicit_black": true | [page, ...]
        content drawn before any colour operator (PDF default black) counts as #000000 for the maps on those pages
        (the page streams are merged first; forms inherit the page's colour where they set none).
  "keep_boxes": [[page, [x0,y0,x1,y1]], ...]
  "fill_boxes": [[page, [x0,y0,x1,y1], {"#FF8536": "#144CA7"}], ...]   # a fill mapped only for paths starting in the box
        a filled path whose first point lies in a box (page points, y down) keeps its source fill colour: a logo that
        shares its colour with artwork that is recoloured (Vayu logo in the old orange; user: logos keep their colours).
Colours not in a map stay as they are (logos: just leave their colours out of the map).
shortcut: DeviceRGB/DeviceGray/DeviceCMYK operators and 3-component sc/scn only; ICC/Separation/Pattern colours
and sampled (Type 0) shading functions are reported, not changed. Upgrade when a PDF needs them.
"""
import colorsys, functools, json, re, sys
import pymupdf

TOK = re.compile(rb"""
    (?P<ws>\s+) | (?P<com>%[^\r\n]*) |
    (?P<str>\((?:\\.|[^\\()]|\((?:\\.|[^\\()])*\))*\)) |
    (?P<hex><[0-9A-Fa-f\s]*>) | (?P<dict><<|>>) | (?P<arr>[\[\]]) |
    (?P<name>/[^\s/\[\]()<>{}%]*) | (?P<num>[+-]?(?:\d+\.?\d*|\.\d+)) |
    (?P<op>[A-Za-z'"*0-9]+|[^\s])
""", re.X | re.S)


def hexrgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def to_hex(rgb): return '#%02X%02X%02X' % tuple(max(0, min(255, round(c))) for c in rgb)


class Mapper:
    def __init__(self, cfg):
        self.tol = cfg.get('tolerance', 6)
        self.cfg, self.forms = cfg, cfg.get('forms', {})
        self.maps = {k: [(hexrgb(a), b.upper()) for a, b in cfg.get(k, {}).items()] for k in ('text', 'text_dark', 'fill')}
        self.hits, self.unmapped = {}, {}
        self.implicit = cfg.get('implicit_black', False)
        self.keep_boxes = [(p, pymupdf.Rect(b)) for p, b in cfg.get('keep_boxes', [])]
        self.fill_boxes = [(p, pymupdf.Rect(b), {tuple(hexrgb(k)): v.upper() for k, v in m.items()}) for p, b, m in cfg.get('fill_boxes', [])]
        self.regions = [dict(r, maps={k: [(hexrgb(a), b.upper()) for a, b in r.get(k, {}).items()]
                                      for k in ('text', 'text_dark')}) for r in cfg.get('regions', [])]

    def look(self, kind, rgb255, maps=None, quiet=False):
        # the nearest entry within tolerance, not the first: an exact entry added later wins over a near one
        # (revenue-cycle p4 2026-12-09: "#E9EFEE": "#FFFFFF" lost to an earlier "#EFEFEF": "#00AAFF")
        near = [(max(abs(a - b) for a, b in zip(src, rgb255)), k, src, dst) for k, (src, dst) in enumerate((maps or self.maps).get(kind, []))]
        near = [n for n in near if n[0] <= self.tol]
        if near:
            _, _, src, dst = min(near)
            self.hits[(kind, to_hex(src), dst)] = self.hits.get((kind, to_hex(src), dst), 0) + 1
            return dst
        if not quiet: self.unmapped[to_hex(rgb255)] = self.unmapped.get(to_hex(rgb255), 0) + 1
        return None

    def region(self, page, pt, bold):
        """Maps of the first region the text at `pt` (page coords) on `page` falls in, or None."""
        for r in self.regions:
            if 'page' in r and r['page'] != page: continue
            if 'bbox' in r and not pymupdf.Rect(r['bbox']).contains(pymupdf.Point(pt)): continue
            if 'bold' in r and r['bold'] != bold: continue
            return r['maps']


def rgb_of(op, nums):
    if op in (b'rg', b'RG', b'sc', b'scn', b'SC', b'SCN') and len(nums) == 3: return [v * 255 for v in nums]
    if op in (b'g', b'G') and len(nums) == 1: return [nums[0] * 255] * 3
    if op in (b'k', b'K') and len(nums) == 4: return list(cmyk_rgb(*(round(v * 255) for v in nums)))
    # 4 numbers in an ICC / default CMYK space (liberty 2026-12-11: CorelDRAW "/CS26 cs 1 1 1 1 scn" black bands stayed)
    if op in (b'sc', b'scn', b'SC', b'SCN') and len(nums) == 4: return list(cmyk_rgb(*(round(v * 255) for v in nums)))
    return None


@functools.lru_cache(maxsize=None)
def cmyk_rgb(c, m, y, k):
    """MuPDF's own CMYK -> RGB (the one text extraction reports, so colour-map keys match): 0 0 0 1 k -> #231F20,
    not the naive #000000."""
    p = pymupdf.Pixmap(pymupdf.csCMYK, pymupdf.IRect(0, 0, 1, 1), False); p.set_pixel(0, 0, [c, m, y, k])
    return pymupdf.Pixmap(pymupdf.csRGB, p).pixel(0, 0)


def op_for(hexc, stroke):
    r, g, b = (v / 255 for v in hexrgb(hexc))
    return b'%.4f %.4f %.4f %s' % (r, g, b, b'RG' if stroke else b'rg')


def mul(a, b):  # PDF matrices [a b c d e f], row-vector convention: result = a then b
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


ID = [1, 0, 0, 1, 0, 0]


def wcag(rgb):
    c = [v / 255 for v in rgb]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a, b):
    la, lb = wcag(a), wcag(b); return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def fills(data):
    """[(fill hex, Rect, point count)] of every filled path in a content stream, in drawing order (stream space)."""
    out, ops, ctm, stack, pts, col = [], [], list(ID), [], [], None
    for m in TOK.finditer(data):
        kind, tok = m.lastgroup, m.group()
        if kind in ('ws', 'com'): continue
        if kind != 'op': ops.append((kind, tok)); continue
        nums = [float(t) for k, t in ops if k == 'num']; ops = []
        if tok == b'q': stack.append(list(ctm))
        elif tok == b'Q': ctm = stack.pop() if stack else list(ID)
        elif tok == b'cm' and len(nums) == 6: ctm = mul(nums, ctm)
        elif tok in (b'm', b'l') and len(nums) == 2: pts.append(nums)
        elif tok == b'c' and len(nums) == 6: pts += [nums[0:2], nums[2:4], nums[4:6]]
        elif tok in (b'v', b'y') and len(nums) == 4: pts += [nums[0:2], nums[2:4]]
        elif tok == b're' and len(nums) == 4:
            x, y, w, h = nums; pts += [[x, y], [x + w, y + h]]
        elif tok in (b'f', b'F', b'f*', b'B', b'B*', b'b', b'b*'):
            if pts and col:
                xy = [(p[0] * ctm[0] + p[1] * ctm[2] + ctm[4], p[0] * ctm[1] + p[1] * ctm[3] + ctm[5]) for p in pts]
                out.append((col, pymupdf.Rect(min(x for x, _ in xy), min(y for _, y in xy), max(x for x, _ in xy), max(y for _, y in xy)), len(pts)))
            pts = []
        elif tok in (b'n', b'S', b's'): pts = []
        elif tok in (b'rg', b'g', b'k', b'sc', b'scn'):
            rgb = rgb_of(tok, nums)
            if rgb is not None: col = to_hex(rgb)
    return out


def label_overrides(data, M):
    """Outlined labels (a small box with glyph paths on it, dc p4 map: teal box, navy letters) whose two colours
    map to a pair that no longer contrasts (Cobalt box, Royal letters): in this stream the box goes white and the
    letters Royal (user 2026-12-04). {} when there are none."""
    fs = fills(data)
    pairs = {}
    for i, (a, ra, n) in enumerate(fs):
        # a label is a box wider than tall; a square tile with a drawn icon on it is art (e-book p12 2026-12-09: olive
        # icon tiles with dark line-art turned every olive paint of the page white: rules, the Learn More button)
        if ra.width < 1.8 * ra.height: continue
        # a label box is a (rounded) rectangle; a country with PoP markers on it is a map (carrier-mobility p2 2026-12-14:
        # every on-net country went white)
        if n > 40: continue
        inside = [b for b, rb, _ in fs[i + 1:] if b != a and ra.contains(rb) and rb.get_area() < 0.5 * ra.get_area()]
        if 2 <= len(inside) <= 60:
            b = max(set(inside), key=inside.count); pairs[(a, b)] = pairs.get((a, b), 0) + 1
    out = {}
    for (a, b), n in pairs.items():
        if n < 3: continue
        ma, mb = (hexrgb(M.look('fill', hexrgb(h), quiet=True) or h) for h in (a, b))
        if contrast(hexrgb(a), hexrgb(b)) >= 3 and contrast(ma, mb) < 3:
            # white letters (red box -> Azure): the box goes Cobalt; white stays white. Turning white Royal turned every
            # white shape of the stream Royal (enhancing p15 2026-12-07: a speech bubble went navy under black text)
            if sum(hexrgb(b)) >= 3 * 242: out[a] = "#144CA7"
            elif sum(hexrgb(a)) >= 3 * 242: out[b] = "#144CA7"
            else: out[a], out[b] = '#FFFFFF', '#003080'
    return out



def spot_space(doc, x):
    """A spot colour space [/Separation /Name alt <<FunctionType 2 C0 C1 N>>] -> tint -> RGB 0-255, or None.
    alt: Lab-ranged ICC (Range 0..100) / RGB / CMYK (Cisco p3 2026-12-09: PANTONE 583 C lime ring, Lab alternate)."""
    o = doc.xref_object(x)
    m = re.match(r'\s*\[\s*/Separation\s*/(?!All\b)\S+\s+(.*?)<<(.*)>>\s*\]\s*$', o, re.S)
    if not m: return None
    f = m.group(2)
    if not re.search(r'/FunctionType\s+2\b', f): return None
    arr = lambda k, d: [float(v) for v in re.findall(r'-?[\d.]+', (re.search(r'/%s\s*\[([^\]]*)\]' % k, f) or [0, d])[1])]
    c0, c1 = arr('C0', '0'), arr('C1', '1')
    n = float((re.search(r'/N\s+([\d.]+)', f) or [0, 1])[1])
    alt = m.group(1).strip()
    r = re.match(r'(\d+) 0 R', alt)
    if r: alt = doc.xref_object(int(r.group(1)))
    lab = '/Lab' in alt or (len(c1) == 3 and re.search(r'/Range\s*\[\s*0\s+100\b', f))
    k = len(c1)
    if k not in (3, 4) or len(c0) != k: return None

    def rgb(t):
        c = [a + t ** n * (b - a) for a, b in zip(c0, c1)]
        if k == 4: return [(1 - c[i]) * (1 - c[3]) * 255 for i in range(3)]
        if not lab: return [v * 255 for v in c]
        fy = (c[0] + 16) / 116; fx, fz = fy + c[1] / 500, fy - c[2] / 200   # Lab D50 -> XYZ -> sRGB (Bradford)
        X, Y, Z = (w * (v ** 3 if v > 6 / 29 else 3 * (6 / 29) ** 2 * (v - 4 / 29)) for w, v in zip((0.96422, 1, 0.82521), (fx, fy, fz)))
        lin = (3.1338561 * X - 1.6168667 * Y - 0.4906146 * Z, -0.9787684 * X + 1.9161415 * Y + 0.0334540 * Z,
               0.0719453 * X - 0.2289914 * Y + 1.4052427 * Z)
        return [255 * min(1, max(0, 1.055 * v ** (1 / 2.4) - 0.055 if v > 0.0031308 else 12.92 * v)) for v in lin]
    return rgb


class Ctx:
    """Per-page context: background sampler (text removed) and form XObjects to follow at Do."""
    def __init__(self, page, bg, forms):
        self.T = list(page.transformation_matrix)  # PDF user space -> page coords (y down)
        self.bg, self.forms = bg, forms           # bg: Pixmap at 72 dpi; forms: {b'/Name': xref}
        self.pno = page.number + 1
        # registration colour spaces (/Separation /All: tint 1 = black on every plate; whitepaper page numbers)
        doc, cs = page.parent, page.parent.xref_get_key(page.xref, 'Resources/ColorSpace')
        names = re.findall(r'/(\w+)\s+(\d+) 0 R', cs[1]) if cs[0] == 'dict' else []
        self.reg = {b'/' + n.encode() for n, x in names if re.match(r'\s*\[\s*/Separation\s*/All\b', doc.xref_object(int(x)))}
        # shortcut: page-level spaces only; a form's own /All space keeps its colour (QA's palette check reports it)
        self.spot = {b'/' + n.encode(): s for n, x in names for s in [spot_space(doc, int(x))] if s}


    def point(self, m):
        x, y = m[4], m[5]
        return x * self.T[0] + y * self.T[2] + self.T[4], x * self.T[1] + y * self.T[3] + self.T[5]

    def bold(self, fonts, name):
        x = (fonts or {}).get(name)
        return bool(x) and bool(re.search(r'bold|black|heavy', self.doc.xref_get_key(x, 'BaseFont')[1], re.I))

    def dark_at(self, m):
        px, py = self.point(m)
        px, py = int(min(max(px, 0), self.bg.width - 1)), int(min(max(py, 0), self.bg.height - 1))
        r, g, b = self.bg.pixel(px, py)[:3]
        return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 < 0.45

    def hid_at(self, m, rgb):
        """The source drew this text colour on (nearly) its own background: hidden there (contrast < 1.3)."""
        if self.srcbg is None: return False
        px, py = self.point(m)
        px, py = int(min(max(px, 0), self.srcbg.width - 1)), int(min(max(py, 0), self.srcbg.height - 1))
        L = lambda c: sum(w * ((v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4) for w, v in zip((0.2126, 0.7152, 0.0722), c))
        a, b = L(rgb), L(self.srcbg.pixel(px, py)[:3])
        return (max(a, b) + 0.05) / (min(a, b) + 0.05) < 1.3


SWATCH = ('#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF')
PAINT = {b'f', b'F', b'f*', b'B', b'B*', b'b', b'b*', b'n'}


def rewrite(data, M, ctx=None, ctm0=ID, done=None, fonts=None, fill0=None, implicit=False):
    """fonts: {b'/Name': xref} of this stream's resources (regions' "bold"); fill0: source fill colour in effect
    when the stream starts; implicit: page stream that starts in the PDF default black (implicit_black)."""
    M0 = M                           # nested forms get the mapping without this stream's label overrides
    ov = label_overrides(data, M)    # outlined labels that the map would make dark-on-dark: this stream only
    if ov:
        M = Mapper({**M.cfg, 'fill': {**M.cfg.get('fill', {}), **ov}})
        print(f'  outlined labels kept readable: ' + ', '.join(f'{k} -> {v}' for k, v in ov.items()))
    out, operands = [], []           # operands: list of (kind, bytes) since the last operator
    cspace = [None, None]            # current fill / stroke colour space name (cs / CS)
    imp_dst = None                   # the colour the page's default black was given (implicit pages)
    if implicit:
        fill0 = [0, 0, 0]
        # default-black graphics (video playbook p7 2026-12-09: bullet dots) go with the body text they sit in; black has no fill role
        dst = imp_dst = M.look('fill', fill0, quiet=True) or M.look('text', fill0)
        if dst: out.append(op_for(dst, False) + b' ' + op_for(dst, True) + b' ')
    fill_src = fill0                 # current source fill colour (0-255 rgb) as set by the content
    fill_raw = None                  # its source operator (device k/rg/g), re-emitted as is inside keep_boxes
    font = None
    stack, in_inline = [], False
    path_pt = None                   # first point of the path being built (keep_boxes)
    ctm, tm, tlm, TL, fs = list(ctm0), list(ID), list(ID), 0.0, 10.0
    for m in TOK.finditer(data):
        kind, tok = m.lastgroup, m.group()
        if in_inline:                # inline image body: copy raw until EI
            if kind == 'op' and tok == b'EI': in_inline = False
            out.append(tok); continue
        if kind in ('ws', 'com'):
            out.append(tok); continue
        if kind != 'op':
            operands.append((kind, tok)); continue
        nums = [float(t) for k, t in operands if k == 'num']
        raw_operands = b' '.join(t for _, t in operands)
        emitted = None
        if tok == b'q': stack.append((fill_src, fill_raw, list(ctm)))
        elif tok == b'Q': fill_src, fill_raw, ctm = stack.pop() if stack else (fill0, None, list(ctm0))
        elif tok == b'ID': in_inline = True
        elif tok == b'cm' and len(nums) == 6: ctm = mul(nums, ctm)
        elif tok in (b'cs', b'CS') and operands: cspace[tok == b'CS'] = operands[0][1]
        elif tok in (b'm', b're') and len(nums) >= 2 and path_pt is None: path_pt = mul([1, 0, 0, 1, nums[0], nums[1]], ctm)
        elif tok == b'BT': tm, tlm = list(ID), list(ID)
        elif tok == b'Tm' and len(nums) == 6: tm, tlm = list(nums), list(nums)
        elif tok in (b'Td', b'TD') and len(nums) == 2:
            if tok == b'TD': TL = -nums[1]
            tlm = mul([1, 0, 0, 1, nums[0], nums[1]], tlm); tm = list(tlm)
        elif tok in (b'T*', b"'", b'"'): tlm = mul([1, 0, 0, 1, 0, -TL], tlm); tm = list(tlm)
        elif tok == b'TL' and nums: TL = nums[0]
        elif tok == b'Tf' and nums:
            fs = nums[-1]
            if operands[0][0] == 'name': font = operands[0][1]
        elif tok == b'Do' and ctx and operands and operands[0][1] in ctx.forms:
            fx = ctx.forms[operands[0][1]]
            if done is not None and fx not in done:   # recolour the form with the CTM it is drawn with
                done.add(fx)
                fm = ctx.doc.xref_get_key(fx, 'Matrix')
                fmat = [float(v) for v in fm[1].strip('[]').split()] if fm[0] == 'array' else list(ID)
                fdata = ctx.doc.xref_stream(fx)
                ffonts = (res_names(ctx.doc, fx, 'Font') or fonts) if M.regions else None
                FM = Mapper({**M0.cfg, 'fill': {**M0.forms[str(fx)], **{k: v for k, v in M0.cfg.get('fill', {}).items() if k not in M0.forms[str(fx)]}}}) if str(fx) in M0.forms else M0   # form entries first (tolerance)
                # names in the form's own resources: a form inside a form (design.py move: the moved box is a page
                # snapshot wrapped twice) was otherwise recoloured unplaced, without its position (Burjeel p5 2026-12-07:
                # contrast_fix's region for the moved "Transform Now" never matched)
                outer = ctx.forms; ctx.forms = {**outer, **form_names(ctx.doc, fx)}
                try: fnew = rewrite(fdata, FM, ctx, mul(fmat, ctm), done, ffonts, fill_src if M.implicit else None)
                finally: ctx.forms = outer
                if fnew != fdata: ctx.doc.update_stream(fx, fnew)
        rgb = rgb_of(tok, nums) if all(k == 'num' for k, _ in operands) else None
        # a pattern fill (`/P0 scn`: gradient-filled text) is not the colour set before it: text shown in it keeps the
        # pattern, which the gradient rules recolour (Cars24 p4 2026-12-08: three of four gradient labels were given the
        # Grey of an earlier black fill, one stayed a gradient)
        if tok == b'scn' and operands and not all(k == 'num' for k, _ in operands): fill_src, fill_raw = None, None
        if tok in (b'sc', b'scn', b'SC', b'SCN') and len(nums) == 1 and ctx and cspace[tok in (b'SC', b'SCN')] in getattr(ctx, 'reg', ()):
            rgb = [(1 - nums[0]) * 255] * 3   # registration tint -> grey; written back as DeviceRGB below
            tok_rgb = True
        elif tok in (b'sc', b'scn', b'SC', b'SCN') and len(nums) == 1 and ctx and cspace[tok in (b'SC', b'SCN')] in getattr(ctx, 'spot', {}):
            rgb = ctx.spot[cspace[tok in (b'SC', b'SCN')]](nums[0])   # spot tint -> its RGB; mapped ones written as DeviceRGB
            tok_rgb = M.look('fill', rgb) is not None
        else: tok_rgb = False
        if rgb is not None:
            stroke = tok in (b'RG', b'G', b'K', b'SC', b'SCN')
            if not stroke: fill_src, fill_raw = rgb, (raw_operands + b' ' + tok if tok in (b'k', b'rg', b'g') else None)
            dst = M.look('fill', rgb)
            # mapped colours are written as rg / RG (DeviceRGB), also for an sc/scn in an ICC space: MuPDF's redaction
            # rewrite moved "/CS15 cs" after "r g b scn" and the colour reset to black (ransomware p4 2026-12-11).
            # shortcut: a CMYK scn as rg is safe while the stream sets its cs before each scn (CorelDRAW does)
            if dst: emitted = op_for(dst, stroke)
        if tok in (b'Tj', b'TJ', b"'", b'"') and fill_src is not None:
            # sample the background a little above the baseline, in text space
            on_dark = ctx is not None and ctx.dark_at(mul([1, 0, 0, 1, 0, 0.3 * fs], mul(tm, ctm)))
            # text the source hid (black on a dark photo: threat-report q3-2024 p7 2026-12-11, a stale '- Q2 2024' under the
            # heading, a black copy under a white heading) takes the nearest swatch, not white: nothing the reader never saw
            # becomes visible (decisions: hidden shapes), and the text palette stays the five swatches
            hid = on_dark and ctx.hid_at(mul([1, 0, 0, 1, 0, 0.3 * fs], mul(tm, ctm)), fill_src)
            rm = ctx and M.regions and M.region(ctx.pno, ctx.point(mul(tm, ctm)), ctx.bold(fonts, font))
            tdst = rm and (on_dark and M.look('text_dark', fill_src, rm, True) or M.look('text', fill_src, rm, True))
            by_region = bool(tdst)   # a region the settings set wins over the hidden-text swatch (ransomware p14 2026-12-11)
            if not tdst: tdst = M.look('text_dark' if on_dark and M.maps.get('text_dark') else 'text', fill_src)
            if on_dark and tdst is None and M.maps.get('text_dark'): tdst = M.look('text', fill_src)
            if hid and not by_region: tdst = min(SWATCH, key=lambda h: sum((x - y) ** 2 for x, y in zip(hexrgb(h), fill_src)))
            if tdst:                 # show text in its text colour, then restore the path colour
                fdst = None
                for src, d in M.maps['fill']:
                    if all(abs(a - b) <= M.tol for a, b in zip(src, fill_src)): fdst = d; break
                if not fdst and imp_dst and fill_raw is None and fill_src == fill0: fdst = imp_dst   # still the default black
                restore = op_for(fdst, False) if fdst else b'%.4f %.4f %.4f rg' % tuple(v / 255 for v in fill_src)
                glue(out)
                out.append(op_for(tdst, False) + b' ' + raw_operands + b' ' + tok + b' ' + restore)
                operands = []; continue
        if tok in (b'S', b's'): path_pt = None   # a stroke ends the path too: the next fill took its point (first T of the Tata logo, outside keep_boxes)
        if tok in PAINT:
            pt, path_pt = path_pt, None
            if pt and ctx and M.keep_boxes and fill_src is not None and tok != b'n' and                     any(p == ctx.pno and r.contains(pymupdf.Point(ctx.point(pt))) for p, r in M.keep_boxes):
                cur = M.look('fill', fill_src, quiet=True)   # paint in the source colour, then back to the mapped one
                glue(out)
                # the source operator itself: CMYK rounded to bytes and back drifts a step (#3D85C6 -> old #3D86C6, pitti logo)
                out.append((fill_raw + b' ' if fill_raw else b'%.4f %.4f %.4f rg ' % tuple(v / 255 for v in fill_src)) + tok + (b' ' + op_for(cur, False) if cur else b''))
                operands = []; continue
            # a fill mapped inside a box only (evolving p7 2026-12-07: orange bullets; the same orange stays in the art)
            hit = pt and ctx and M.fill_boxes and fill_src is not None and tok != b'n' and next((m for p, r, m in M.fill_boxes
                  if p == ctx.pno and r.contains(pymupdf.Point(ctx.point(pt)))), None)
            new = hit and next((v for k, v in hit.items() if all(abs(x - y) <= M.tol for x, y in zip(k, fill_src))), None)
            if new:
                cur = M.look('fill', fill_src, quiet=True)
                glue(out)
                out.append(op_for(new, False) + b' ' + tok + b' ' + (op_for(cur, False) if cur else b'%.4f %.4f %.4f rg' % tuple(v / 255 for v in fill_src)))
                operands = []; continue
        if emitted: glue(out)
        out.append((emitted if emitted else (raw_operands + b' ' + tok if raw_operands else tok)))
        operands = []
    if operands: out.append(b' '.join(t for _, t in operands))
    return _join(out)


def glue(out):
    """Space before an inserted colour op when the previous token ends in a regular character (merged streams
    write 'TD[(..)]TJ'; without it the output reads 'TD1.0 0 0 rg')."""
    if out and out[-1][-1:] and out[-1][-1:] not in b' \t\r\n\f\x00()<>[]{}/%': out.append(b' ')


def _join(parts):
    # tokens were stripped of separators only between operands and operator; whitespace tokens were kept as-is
    return b''.join(parts)


def reach(doc, roots):
    """Every object referenced (transitively) from roots: the shadings and functions a soft mask draws with."""
    seen, todo = set(roots), list(roots)
    while todo:
        for k in re.findall(r'(\d+) 0 R', doc.xref_object(todo.pop(), compressed=True)):
            if int(k) not in seen: seen.add(int(k)); todo.append(int(k))
    return seen


def non_rgb_shading(doc):
    """(cmy, other): the functions of shadings whose 3 numbers are not RGB. A DeviceN [/Cyan /Magenta /Yellow] card read
    [0 0 0] (white) as black, mapped it to Royal and wrote Royal's RGB back as CMY: a peach card (revenue-cycle p2-p4
    2026-12-09). cmy: recoloured through RGB = 1 - CMY; other (Lab, ...): left as in the source. 4-component CMYK and
    1-component spaces never match the 3-number rule below, so they are not listed."""
    cmy, other = set(), set()
    for x in range(1, doc.xref_length()):
        try:
            if doc.xref_get_key(x, 'ShadingType')[0] == 'null': continue
        except Exception: continue
        typ, cs = doc.xref_get_key(x, 'ColorSpace')
        if typ == 'xref': cs = doc.xref_object(int(cs.split()[0]), compressed=True)
        icc = re.search(r'/ICCBased\s*(\d+) 0 R', cs)
        if icc and doc.xref_get_key(int(icc[1]), 'N')[1] == '3': continue
        if re.match(r'\s*\[?\s*/(?:DeviceRGB|CalRGB|RGB)\b', cs): continue
        # plain CMYK: 4-number stops, which only design.py warm_gradients reads (as CMYK; ddos-protection 2026-12-11)
        if re.match(r'\s*\[?\s*/DeviceCMYK\b', cs): continue
        fn = doc.xref_get_key(x, 'Function')
        objs = {x} | reach(doc, {int(k) for k in re.findall(r'(\d+) 0 R', fn[1])} if fn[0] in ('xref', 'array') else set())
        (cmy if re.match(r'\s*\[\s*/DeviceN\s*\[\s*/Cyan\s*/Magenta\s*/Yellow\s*\]', cs) else other).update(objs)
    return cmy, other


PSN = r'(-?[\d.]+)'
PS_CONST = re.compile(r'%s exch %s exch %s exch' % (PSN, PSN, PSN))
PS_SEG = re.compile(r'dup %s gt \{ exch pop exch pop exch pop ' % PSN + ' '.join([r'dup %s sub %s mul %s add exch' % (PSN, PSN, PSN)] * 3) + r' \} if')
PS_END = re.compile(r'dup %s gt \{ exch pop exch pop exch pop %s exch %s exch %s exch \} if' % (PSN, PSN, PSN, PSN))


def recolor_ps(src, look):
    """A type 4 (PostScript) RGB gradient as Chrome/Skia writes it (Figma exports: grofers p1 hero band and footers,
    isansys, verisure 2026-12-09, purple bands kept because only types 0 and 2 were read): a start colour, one linear
    segment per stop ("dup T gt { ... dup T sub K mul C add exch x3 } if") and an end colour. Each stop is looked up;
    slopes are laid again between the new stops. -> new program, or None when the program has another shape."""
    segs, end, consts = list(PS_SEG.finditer(src)), list(PS_END.finditer(src)), list(PS_CONST.finditer(src))
    if not segs or len(end) != 1 or len(consts) != 2: return None
    f = lambda m, *ix: [float(m.group(i)) for i in ix]
    T = [f(s, 1)[0] for s in segs] + [f(end[0], 1)[0]]
    stops = [f(s, 4, 7, 10) for s in segs] + [f(end[0], 2, 3, 4)]
    new = []
    for c in stops:
        h = look(c)
        new.append([v / 255 for v in hexrgb(h)] if h else c)
    if new == stops: return src
    num = lambda v: '%.6f' % v
    out, i = src, 0
    def seg(m):
        nonlocal i
        k = i; i += 1; dt = (T[k + 1] - T[k]) or 1
        parts = ['dup %s sub %s mul %s add exch' % (num(T[k]), num((new[k + 1][j] - new[k][j]) / dt), num(new[k][j])) for j in range(3)]
        return 'dup %s gt { exch pop exch pop exch pop %s } if' % (num(T[k]), ' '.join(parts))
    out = PS_SEG.sub(seg, out)
    out = PS_END.sub(lambda m: 'dup %s gt { exch pop exch pop exch pop %s exch %s exch %s exch } if' % (m.group(1), *map(num, new[-1])), out)
    return PS_CONST.sub(lambda m: '%s exch %s exch %s exch' % tuple(map(num, new[0])), out, count=1)


def recolor_functions(doc, M, skip=(), cmy=()):
    changed = 0
    for x in range(1, doc.xref_length()):
        if x in skip: continue   # a soft mask's gradient is opacity, not colour (Teams p1 2026-12-08: grey -> white hid the photo)
        try: t = doc.xref_get_key(x, 'FunctionType')
        except Exception: continue
        if t[1] == 'null':   # functions written inside a shading/pattern, also stitched (cloud-optimisation callout + footer)
            src = doc.xref_object(x)
            if '/FunctionType 2' in src:
                def one(m):
                    nonlocal changed
                    nums = [float(v) for v in m.group(2).split()]
                    inv = (lambda v: 1 - v) if x in cmy else (lambda v: v)
                    dst = len(nums) == 3 and M.look('fill', [inv(v) * 255 for v in nums])
                    if not dst: return m.group(0)
                    changed += 1; return m.group(1) + '[%.4f %.4f %.4f]' % tuple(inv(v / 255) for v in hexrgb(dst))
                new = re.sub(r'(/C[01]\s*)\[([^\]]*)\]', one, src)
                if new != src: doc.update_object(x, new)
        if t[1] == '2':
            for key in ('C0', 'C1'):
                typ, val = doc.xref_get_key(x, key)
                if typ != 'array': continue
                nums = [float(v) for v in val.strip('[]').split()]
                if len(nums) != 3: continue
                inv = (lambda v: 1 - v) if x in cmy else (lambda v: v)   # DeviceN CMY: RGB = 1 - CMY, both ways
                dst = M.look('fill', [inv(v) * 255 for v in nums])
                if dst:
                    doc.xref_set_key(x, key, '[%.4f %.4f %.4f]' % tuple(inv(v / 255) for v in hexrgb(dst))); changed += 1
        elif t[1] == '4':
            rng = doc.xref_get_key(x, 'Range')[1].strip('[]').split()
            if x in cmy or len(rng) != 6: continue   # one output: an opacity ramp (soft mask), not colour
            src = doc.xref_stream(x).decode('latin-1')
            def stop(c):   # a band's gradient is drawn once but fills a large area: weighed as a much-used colour, so the
                h = M.look('fill', [v * 255 for v in c])   # colour proposal (12 most used) maps it (grofers hero 2026-12-09)
                if not h: M.unmapped[to_hex([v * 255 for v in c])] += 199
                return h
            new = recolor_ps(src, stop)
            if new is None: print(f'  NOTE PostScript shading function xref {x} not recoloured (unknown shape)'); continue
            if new != src: doc.update_stream(x, new.encode('latin-1')); changed += 1
        elif t[1] == '0':
            if x in cmy: continue   # shortcut: CMY sampled tables are left; convert like C0/C1 if one shows up
            # sampled gradient (dc p2 "Always-on" panel, dark teal): old-teal samples take the Cobalt hue, same
            # saturation and brightness (a lookup table has no two end colours to map)
            bits, rng = doc.xref_get_key(x, 'BitsPerSample')[1], doc.xref_get_key(x, 'Range')[1].strip('[]').split()
            st = doc.xref_stream(x)
            if bits != '8' or len(rng) != 6 or not st or len(st) % 3:
                print(f'  NOTE sampled shading function xref {x} not recoloured (not 8-bit RGB)'); continue
            ends = ramp(st, M.look('fill', list(st[:3]), quiet=True), M.look('fill', list(st[-3:]), quiet=True))
            if ends:   # both end colours mapped: the fade is laid again between them (instacc p1 2026-12-09: purple bubble kept)
                doc.update_stream(x, ends); changed += 1; continue
            out, n = bytearray(st), 0
            for k in range(0, len(st), 3):
                h, s_, v = colorsys.rgb_to_hsv(*(c / 255 for c in st[k:k + 3]))
                if 150 <= h * 360 <= 217 and s_ > 0.08 and v > 0.05:   # design.teal_mask(hi=COBALT_HUE): no jump in the fade
                    out[k:k + 3] = bytes(round(c * 255) for c in colorsys.hsv_to_rgb(217 / 360, s_, v)); n += 1
            if n: doc.update_stream(x, bytes(out)); changed += 1
    return changed


def ramp(st, A, B):
    """An 8-bit RGB sample table whose first and last colours map to A and B (hex): each sample keeps its place along the
    old fade (projection onto first->last) and takes that place between A and B. None when an end is not mapped."""
    if not A or not B: return None
    a, b, A, B = st[:3], st[-3:], hexrgb(A), hexrgb(B)
    d = [y - x for x, y in zip(a, b)]; dd = sum(v * v for v in d)
    out = bytearray()
    for k in range(0, len(st), 3):
        t = min(1, max(0, sum((c - x) * v for c, x, v in zip(st[k:k + 3], a, d)) / dd)) if dd else 0
        out += bytes(round(p + t * (q - p)) for p, q in zip(A, B))
    return bytes(out)


assert ramp(bytes([64, 49, 94] * 2 + [16, 62, 97] * 2), '#003080', '#144CA7') == bytes([0, 48, 128] * 2 + [20, 76, 167] * 2)
assert ramp(bytes([1, 2, 3] * 4), '#003080', None) is None


def mesh_colours(t, data, bf, bc, bpc, nc):
    """Bit offsets of every colour in a type 4-7 mesh stream (each vertex/patch starts on a byte boundary)."""
    pos, out, end = 0, [], len(data) * 8
    while True:
        f = get_bits(data, pos, bf) if t != 5 and pos + bf <= end else 0
        pts, cols = {4: (1, 1), 5: (1, 1), 6: (12, 4) if f == 0 else (8, 2), 7: (16, 4) if f == 0 else (12, 2)}[t]
        size = (bf if t != 5 else 0) + pts * 2 * bc + cols * nc * bpc
        if pos + size > end: return out
        c0 = pos + (bf if t != 5 else 0) + pts * 2 * bc
        out += [c0 + k * nc * bpc for k in range(cols)]
        pos = (pos + size + 7) // 8 * 8


def get_bits(data, pos, n):
    v = 0
    for k in range(n): v = v << 1 | (data[(pos + k) >> 3] >> (7 - (pos + k) % 8)) & 1
    return v


def set_bits(data, pos, n, v):
    for k in range(n):
        i, b = (pos + k) >> 3, 7 - (pos + k) % 8
        data[i] = data[i] & ~(1 << b) | ((v >> (n - 1 - k)) & 1) << b


def recolor_meshes(doc, M, rule):
    """Mesh shadings (types 4-7) whose colours sit in the stream: "map" through the fill map, or [dark, light] =
    luminance spread onto the ramp. `rule` is the colour-map "mesh" value (a dict picks by page, "*" = the rest)."""
    page_of = {}
    for page in doc:
        for x in res_names(doc, page.xref, 'Shading').values(): page_of.setdefault(x, str(page.number + 1))
        # ...and inside its forms (de-risking p6 2026-12-11: tile meshes in Fm8/Fm12 kept their pale teal)
        for fx in [i[0] for i in page.get_xobjects()]:
            for x in res_names(doc, fx, 'Shading').values(): page_of.setdefault(x, str(page.number + 1))
    changed = 0
    for x in range(1, doc.xref_length()):
        t = doc.xref_get_key(x, 'ShadingType')[1]
        if t not in ('4', '5', '6', '7') or not doc.xref_is_stream(x): continue
        r = rule.get(page_of.get(x), rule.get('*')) if isinstance(rule, dict) else rule
        if not r: continue
        if doc.xref_get_key(x, 'Function')[0] != 'null' or doc.xref_get_key(x, 'ColorSpace')[1] != '/DeviceRGB':
            print(f'  NOTE mesh shading xref {x} (function or non-RGB colour space) not recoloured'); continue
        key = lambda k: int(doc.xref_get_key(x, k)[1] or 0) if doc.xref_get_key(x, k)[0] == 'int' else 0
        bf, bc, bpc = key('BitsPerFlag'), key('BitsPerCoordinate'), key('BitsPerComponent')
        dec = [float(v) for v in doc.xref_get_key(x, 'Decode')[1].strip('[]').split()][4:10]
        data = bytearray(doc.xref_stream(x)); top = (1 << bpc) - 1
        offs = mesh_colours(int(t), data, bf, bc, bpc, 3)
        rgb = [[255 * (dec[2 * c] + get_bits(data, o + c * bpc, bpc) / top * (dec[2 * c + 1] - dec[2 * c]))
                for c in range(3)] for o in offs]
        if r == 'map': new = [M.look('fill', c) for c in rgb]
        else:
            lum = [0.2126 * a + 0.7152 * b + 0.0722 * c for a, b, c in rgb]
            lo, hi = min(lum), max(lum); c0, c1 = hexrgb(r[0]), hexrgb(r[1])
            new = [to_hex([a + (b - a) * (l - lo) / max(1e-6, hi - lo) for a, b in zip(c0, c1)]) for l in lum]
        for o, h in zip(offs, new):
            if not h: continue
            for c, v in enumerate(hexrgb(h)):
                lo_, hi_ = dec[2 * c], dec[2 * c + 1]
                set_bits(data, o + c * bpc, bpc, round(min(max((v / 255 - lo_) / (hi_ - lo_), 0), 1) * top))
        doc.update_stream(x, bytes(data)); changed += 1
    return changed


def background(doc):
    """72-dpi render of every page with all text removed (what sits behind the text)."""
    tmp = pymupdf.open(); tmp.insert_pdf(doc); pix = []
    for p in tmp:
        p.add_redact_annot(p.rect)
        p.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                           text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        pix.append(p.get_pixmap(dpi=72))
    return pix


def res_names(doc, owner_xref, kind):
    """{b'/Name': xref} of the `kind` resources (XObject, Font, Shading) of a page or form."""
    typ, val = doc.xref_get_key(owner_xref, 'Resources/' + kind)
    if typ == 'xref': val = doc.xref_object(int(val.split()[0]))
    elif typ != 'dict': return {}
    return {('/' + n).encode(): int(x) for n, x in re.findall(r'/([^\s/<>\[\]]+)\s+(\d+)\s+0\s+R', val)}


def form_names(doc, owner_xref):
    """{b'/Name': xref} of form XObjects in the resources of a page or form."""
    return {n: x for n, x in res_names(doc, owner_xref, 'XObject').items() if doc.xref_get_key(x, 'Subtype')[1] == '/Form'}


def recolour(doc, M, bgs, cfg, srcbgs=None):
    """Rewrite every colour in doc (pages, unplaced forms, shading functions, meshes). Returns counts for the log."""
    done = set()
    for page in doc:
        ctx = Ctx(page, bgs[page.number], form_names(doc, page.xref)); ctx.doc = doc
        ctx.srcbg = srcbgs[page.number] if srcbgs else None
        # nested forms resolve their own XObjects in rewrite (a flat merge here let a nested /Fm1 replace the page's /Fm1:
        # Burjeel p5 2026-12-07, design.py move snapshots are all /Fm1 /Fm2)
        imp = M.implicit is True or page.number + 1 in (M.implicit or ())
        # one stream: the default black is known where each part starts, and a q/cm/BT in one stream still holds in
        # the next (split streams cut mid-path: a cm lost there put the dark-background sample 30pt off, secure-ai p1)
        if imp or len(page.get_contents()) > 1: page.clean_contents()
        fonts = res_names(doc, page.xref, 'Font') if M.regions else None
        for x in page.get_contents():
            data = doc.xref_stream(x)
            new = rewrite(data, M, ctx, ID, done, fonts, implicit=imp)
            if new != data: doc.update_stream(x, new)
    left = 0
    # the drawing of a soft mask is not colour but opacity (black = hidden): never recoloured. Black -> Royal in a mask
    # made a cover's photo and background vanish (Banca p1 2026-12-08)
    masks = set()
    for x in range(1, doc.xref_length()):
        for pre in ('', 'SMask/'):
            g = doc.xref_get_key(x, pre + 'G')
            if g[0] == 'xref' and doc.xref_get_key(x, pre + 'S')[1] in ('/Luminosity', '/Alpha'): masks.add(int(g[1].split()[0]))
    todo = list(masks)
    while todo:
        for k in re.findall(r'(\d+) 0 R', doc.xref_get_key(todo.pop(), 'Resources/XObject')[1]):
            if int(k) not in masks and doc.xref_get_key(int(k), 'Subtype')[1] == '/Form': masks.add(int(k)); todo.append(int(k))
    for x in range(1, doc.xref_length()):     # forms never drawn from a page content: recolour without position
        if x in masks: continue
        if x not in done and doc.xref_is_stream(x) and doc.xref_get_key(x, 'Subtype')[1] == '/Form':
            data = doc.xref_stream(x); new = rewrite(data, M)
            if new != data: doc.update_stream(x, new); left += 1
    cmy, other = non_rgb_shading(doc)
    nf = recolor_functions(doc, M, reach(doc, masks) | other, cmy)
    ng = 0; groups = set()                    # CMYK blending space (Illustrator CMYK files) shifts every RGB colour
    for x in range(1, doc.xref_length()):     #   written above (Royal renders #25397B): blend in RGB instead
        if doc.xref_get_key(x, 'S')[1] == '/Transparency' and doc.xref_get_key(x, 'CS')[1] == '/DeviceCMYK':
            doc.xref_set_key(x, 'CS', '/DeviceRGB'); ng += 1; groups.add(x)
    # a luminosity soft mask drawn in such a group keeps its backdrop colour /BC in CMYK: [1 1 1 1] (black) read as RGB is
    # white, and Acrobat shows every soft shadow as a hard pale box (Burjeel p4, user 2026-12-08; MuPDF hides the fault)
    nb = 0
    for x in range(1, doc.xref_length()):
        for pre in ('', 'SMask/'):
            g = doc.xref_get_key(x, pre + 'G')
            if g[0] != 'xref' or doc.xref_get_key(x, pre + 'S')[1] != '/Luminosity': continue
            gr = doc.xref_get_key(int(g[1].split()[0]), 'Group')
            if gr[0] != 'xref' or int(gr[1].split()[0]) not in groups: continue
            t, v = doc.xref_get_key(x, pre + 'BC'); bx = int(v.split()[0]) if t == 'xref' else None
            nums = (doc.xref_object(bx) if bx else v).replace('[', ' ').replace(']', ' ').split()
            if len(nums) != 4: continue
            c, m_, y, k = (float(q) for q in nums); rgb3 = '[%g %g %g]' % ((1 - c) * (1 - k), (1 - m_) * (1 - k), (1 - y) * (1 - k))
            if bx: doc.update_object(bx, rgb3)
            else: doc.xref_set_key(x, pre + 'BC', rgb3)
            nb += 1
    if nb: print(f'  {nb} soft-mask backdrop(s) CMYK -> RGB')
    if ng: print(f'  {ng} transparency group(s) DeviceCMYK -> DeviceRGB')
    if cfg.get('mesh'): nf += recolor_meshes(doc, M, cfg['mesh'])
    return done, left, nf


# a hex or plain (no inner parentheses) string shown with the ' operator (next line, then show)
QUOTE_OP = re.compile(rb'(<[0-9A-Fa-f\s]*>|\((?:[^()\\]|\\.)*\))\s*\'(?=\s|$)')


def unquote_text(doc):
    """The ' text operator as T* + Tj: MuPDF's redaction rewrite turned one into "0 0 TD", which zeroes the leading,
    so the quote's next lines all fell on one baseline (liberty p1 2026-12-11). Pages and forms, before any edit."""
    n = 0
    xs = {c for pg in doc for c in pg.get_contents()} | {x for x in range(1, doc.xref_length())
                                                         if doc.xref_is_stream(x) and doc.xref_get_key(x, 'Subtype')[1] == '/Form'}
    for x in xs:
        st = doc.xref_stream(x) or b''
        new, k = QUOTE_OP.subn(rb'T* \1 Tj', st)
        if k: doc.update_stream(x, new); n += k
    return n


assert QUOTE_OP.sub(rb'T* \1 Tj', b"<0044> '\nET") == b"T* <0044> Tj\nET" and QUOTE_OP.sub(rb'T* \1 Tj', b"(a\\)b) '") == b"T* (a\\)b) Tj"


def main(src, dst, mapfile):
    cfg = json.load(open(mapfile, encoding='utf-8'))
    M = Mapper(cfg)
    # Text on dark goes white (text_dark), judged on the background AFTER recolouring: a light teal cell that becomes
    # Cobalt must take white text (dc p3: grey text left on Cobalt cells). So the shapes are recoloured first on a
    # scratch copy, and its backgrounds decide.
    scratch = pymupdf.open(src)
    shapes_only = {k: v for k, v in cfg.items() if k not in ('text', 'text_dark', 'regions')}
    srcbgs = background(scratch)
    recolour(scratch, Mapper(shapes_only), srcbgs, shapes_only)
    bgs = background(scratch)
    doc = pymupdf.open(src)
    # a page /DefaultRGB ICC profile colour-manages every DeviceRGB colour written here: Royal rendered (37,57,123)
    # (liberty 2026-12-11). Palette colours are exact sRGB values, so the default goes
    for pg in doc:
        for xr, key in ((pg.xref, 'Resources/ColorSpace/DefaultRGB'), (pg.xref, 'Resources')):
            if key == 'Resources':
                t, v = doc.xref_get_key(pg.xref, 'Resources')
                if t == 'xref' and doc.xref_get_key(int(v.split()[0]), 'ColorSpace/DefaultRGB')[0] != 'null':
                    doc.xref_set_key(int(v.split()[0]), 'ColorSpace/DefaultRGB', 'null')
            elif doc.xref_get_key(xr, key)[0] != 'null': doc.xref_set_key(xr, key, 'null')
        # a page transparency group blending in CMYK round-trips every colour through it (liberty: the same (37,57,123)):
        # the page blends in RGB, so palette values print as written
        if doc.xref_get_key(pg.xref, 'Group/CS')[0] not in ('null', 'name') or doc.xref_get_key(pg.xref, 'Group/CS')[1] == '/DeviceCMYK':
            # a /Group that is its own object is set there: the "Group/CS" path through the reference left PyMuPDF's
            # "(fitz: replace me!)" as the colour space (managed-sase 2026-12-11, MuPDF "could not parse color space")
            t, v = doc.xref_get_key(pg.xref, 'Group')
            if t == 'xref': doc.xref_set_key(int(v.split()[0]), 'CS', '/DeviceRGB')
            else: doc.xref_set_key(pg.xref, 'Group/CS', '/DeviceRGB')
    q = unquote_text(doc)
    if q: print(f"  ' text operator -> T* Tj: {q}")
    done, left, nf = recolour(doc, M, bgs, cfg, srcbgs)
    doc.save(dst, garbage=3, deflate=True)
    print(f'recoloured {doc.page_count} pages, {len(done)} forms in place (+{left} unplaced), {nf} shading colours -> {dst}')
    for (k, s_, d), n in sorted(M.hits.items()): print(f'  {k:9} {s_} -> {d}  x{n}')
    top = sorted(M.unmapped.items(), key=lambda kv: -kv[1])[:40]
    print('  left unchanged (not in map):', ', '.join(f'{h} x{n}' for h, n in top))


if __name__ == '__main__':
    b = bytearray(2); set_bits(b, 3, 8, 0xA5); assert get_bits(b, 3, 8) == 0xA5 and b == bytearray([0x14, 0xA0])
    m4 = bytes([0] + [0] * 8 + [10, 20, 30]) * 2                  # type 4: flag 8 + 2x32 coords + rgb, 12 B each
    assert mesh_colours(4, m4, 8, 32, 8, 3) == [72, 168]
    assert mesh_colours(6, bytes(1 + 12 * 8 + 12), 8, 32, 8, 3) == [8 + 12 * 64 + 24 * k for k in range(4)]
    _d = pymupdf.open(); _x = _d.get_new_xref()   # a function written inside a pattern (stitched) is recoloured
    _d.update_object(_x, '<< /PatternType 2 /Shading << /Function << /FunctionType 3 /Functions [ << /C0 [ 0 .1294 .349 ] /C1 [ 1 0 0 ] /FunctionType 2 >> ] >> >> >>')
    assert recolor_functions(_d, Mapper({'tolerance': 6, 'fill': {'#002159': '#003080'}})) == 1 and '/C0 [ 0 .1882 .502 ]' in _d.xref_object(_x)
    _ps = ('{  0.309804 exch 0.262745 exch 0.603922 exch dup 0.000000 gt { exch pop exch pop exch pop dup 0.000000 sub -0.172549 mul '
           '0.309804 add exch dup 0.000000 sub -0.184314 mul 0.262745 add exch dup 0.000000 sub -0.372549 mul 0.603922 add exch } if '
           'dup 1.000000 gt { exch pop exch pop exch pop 0.137255 exch 0.078431 exch 0.231373 exch } if pop }')
    _M = Mapper({'tolerance': 6, 'fill': {'#4F439A': '#144CA7', '#23143B': '#003080'}})
    _new = recolor_ps(_ps, lambda c: _M.look('fill', [v * 255 for v in c]))
    assert _new.startswith('{  0.078431 exch 0.298039 exch 0.654902 exch') and '0.000000 exch 0.188235 exch 0.501961 exch } if pop }' in _new, _new
    assert '-0.078431 mul 0.078431 add' in _new and recolor_ps('{ 0 gt { 0 } { 1 } ifelse }', lambda c: None) is None
    main(*sys.argv[1:4])
