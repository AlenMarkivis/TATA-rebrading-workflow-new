"""Designer-level fixes on a PDF in place (rebrand-design-qa D2/D5/D3): drop faded background layers, turn pale
filled cards into clean white cards with a thin outline, and map decorative gradient images onto palette colours.
Text, photos and logos are never touched.

  python -P tools/inplace/design.py list  <in.pdf>                 # every top-level paint op (Do / sh) per page,
                                                                   #   with the area it covers and how it changes it
  python -P tools/inplace/design.py apply <in.pdf> <out.pdf> <design.json>

design.json:
  {"remove":  [[page, op], ...],                    # ops from `list` to drop (faded textures, washes)
   "card":    [[page, op], [page, op, [x0,y0,x1,y1]], ...],   # drop the pale fill, draw a rounded outline at its
                                                    #   area (measured, or the given rect when the fill fades out)
   "outline": {"color": "#00AAFF", "width": 0.75, "radius": 8},
   "gradient_images": {"2552x1138": ["#003080", "#144CA7"]},   # image WxH (or xref) -> [dark, light]: luminance mapped onto the ramp;
                                                    #   add "visible" to take the range from SMask-opaque pixels only
   "solid":   [[page, op, "#003080"]],          # faded/masked fill in a rectangle -> one solid palette colour
   "screen":  [[page, op]],                      # photo on a dark background -> Screen blend into the band
   "crush_black": ["2250x1266"],                 # ...and its near-black backdrop set to black (no rectangle)
   "whiten":  [[page, [x0,y0,x1,y1], ["#144CA7"]]],   # icon parts in these colours inside the area -> white
   "white_icons": [[page, [x0,y0,x1,y1], "#144CA7", 1.4]],  # D1: white square tiles with the glyph knocked out (social
                                                 #   icons) -> plain white glyph, no tile, on this solid background
   "move_text": [[page, "Operate", dx, dy]],     # D7: move one live text span (exact text on that page) by dx,dy pt;
                                                 #   same font, size, colour, baseline (re-set via redaction of its text only)
   "tile_to_band": [[page, [x0,y0,x1,y1]]],      # D1: azure social-icon tiles whose first path starts in the area are painted
                                                 #   in the band's own Royal->Cobalt gradient colour (white glyph stays). Chromium
                                                 #   exports only (blocks `q .24 .. cm`, band gradient stops 0.4286 over 833 pt)
   "pattern_colours": {"#00AAFF": "#144CA7"},    # axial/radial gradient patterns (PatternType 2, e.g. Chromium CSS
                                                 #   gradients): function end colours (/C0 /C1) and 8-bit RGB samples that match -> new colour
   "dedupe_links": true,
   "trim_links": true,                           # D12: neighbouring link areas that still overlap (e.g. 29 pt social
                                                 #   icons on a 25 pt pitch) are cut at the middle of the overlap
   "text_layer": [[page, [x0,y0,x1,y1], "text"]],   # invisible, searchable text over outlined (vector) text
   "flatten": [[page, op]],                      # a form faded by a soft mask under text -> drawn solid (no fade)
   "social_tiles": [[page, [x0,y0,x1,y1]]],     # D1: raster icons in these social link areas -> standard rounded tiles
   "hue_shift": ["WxH"],                         # raster artwork in the old teal: teal hues -> Cobalt (other colours kept)
   "paper":   [[page, op]],                      # a pale patterned full-page image the page needs as its paper -> plain white
   "remove_logo": [[page, [x0,y0,x1,y1], "image|vector"]],  # old izo logos (logos.py find): deleted, never covered
   "move": [[page, [x0,y0,x1,y1], dx, dy]],     # what is inside the box (paths, text, link) moves (user layout fix)
   "drop_shadows": [[page, "Fm1"]],             # a tile/panel form's soft-masked shadow layer is removed (grey boxes in browsers)
   "white_buttons": [[page, [x0,y0,x1,y1]]],    # social/contact on a dark band -> white button/tile, band-colour text/glyph
                                                 #   (raster pixels or vector paths; propose fills it from the links)
   "remove_images": ["WxH"],                    # a texture layer by its image size, removed on every page that draws it
   "blend_images": ["WxH"],                     # dark background image whose navy no longer matches the recoloured page:
                                                 #   its edge colour (and similar pixels) -> the page colour around it
   "feather": {"WxH": 40}}                       # image edges inside the page fade out over N pt; [N, [x0,y0,x1,y1]] when a clip cuts it
A card that is a form with a filled path is made in place: its fills become white and are stroked in the outline colour,
in the card's own shape and stacking order (whatever the source card covered stays covered). Other cards: outline on top.
dedupe_links (D12): overlapping link areas -> one per item (the largest area's URL on the smallest area); dropped URLs
are printed.
shortcut: ops are found by regex on top-level page content (`/Name Do`, `/Name sh`); ops inside forms are reached by
removing the form. Upgrade to a form-aware walk when a PDF needs it.
"""
import json, os, pathlib, re, sys
import numpy as np
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
from text_edit import redact_keep_links

OP = re.compile(rb'/([A-Za-z0-9_.+-]+)\s+(Do|sh)\b')


def page_stream(doc, page):
    page.clean_contents()                     # one content stream per page
    return page.get_contents()[0]


def ops(data):
    return list(OP.finditer(data))


PAINT = re.compile(rb'(?<![\w/*.])(f\*?|F|B\*?|b\*?|S|s|sh)(?![\w*])')
FILLCOL = re.compile(rb'(?<![\w/.])(?:[-\d.]+\s+){0,4}(?:/[\w.+-]+\s+)?(?:scn|sc|rg|g|k)(?![\w])')


def subforms(doc, fx):
    t, v = doc.xref_get_key(fx, 'Resources/XObject')
    if t == 'xref': v = doc.xref_object(int(v.split()[0]))   # the XObject dict is its own object
    return [int(x) for x in re.findall(r'(\d+) 0 R', v)] if t in ('dict', 'xref') else []


def form_kind(doc, fx, depth=0):
    """What a form paints: {'fill', 'stroke', 'shade'} (nested forms included)."""
    got = set()
    for op in PAINT.findall(doc.xref_stream(fx) or b''):
        got.add('shade' if op == b'sh' else 'stroke' if op in (b'S', b's') else 'fill')
    if depth < 3:
        for x in subforms(doc, fx):
            if doc.xref_get_key(x, 'Subtype')[1] == '/Form': got |= form_kind(doc, x, depth + 1)
    return got


def page_forms(doc, page):
    return {n.encode(): x for x, n, inv, *_ in page.get_xobjects() if not inv}


def faded(doc, fx, depth=0):
    """The form paints through a soft mask (a fade), itself or in a nested form."""
    t, v = doc.xref_get_key(fx, 'Resources/ExtGState')
    gs = re.findall(r'(\d+) 0 R', v) if t in ('dict', 'xref') else []
    if t == 'xref': gs = re.findall(r'(\d+) 0 R', doc.xref_object(int(v.split()[0])))
    if any(doc.xref_get_key(int(g), 'SMask')[0] == 'xref' for g in gs): return True
    return depth < 3 and any(faded(doc, x, depth + 1) for x in subforms(doc, fx) if doc.xref_get_key(x, 'Subtype')[1] == '/Form')


def gs_before(data, mm, i):
    """The last `/Name gs` the page sets between op i-1 and op i: (match, name) or (None, None)."""
    lo = mm[i - 1].end() if i else 0
    g = list(re.finditer(rb'/([\w.+-]+)\s+gs\b', data[lo:mm[i].start()]))
    return (g[-1], g[-1].group(1).decode()) if g else (None, None)


def masked_by_page(doc, page, data, mm, i):
    """Op i is drawn through a soft mask the PAGE sets (dc p3 cells: `/GS12 gs /Fm11 Do`, the fade lives there)."""
    _, name = gs_before(data, mm, i)
    if not name: return False
    t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState/' + name)
    return t == 'xref' and doc.xref_get_key(int(v.split()[0]), 'SMask')[0] == 'xref'


def flatten(doc, fx, depth=0):
    """Drop the form's soft masks / opacity: its fill is drawn solid (dc p3 table cells faded Cobalt->white, so no
    text colour could read on both ends)."""
    st = doc.xref_stream(fx) or b''
    new = re.sub(rb'/[\w.+-]+\s+gs\b', b'', st)
    if new != st: doc.update_stream(fx, new)
    if depth < 3:
        for x in subforms(doc, fx):
            if doc.xref_get_key(x, 'Subtype')[1] == '/Form': flatten(doc, x, depth + 1)


def card_in_place(doc, fx, rgb, width, depth=0):
    """Card in its own shape and stacking order (secure-ai run: an outline drawn last crossed the cards over it):
    every fill in the form becomes white and is also stroked in the outline colour. False if it has no filled path."""
    st = doc.xref_stream(fx) or b''; done = False
    if any(op not in (b'S', b's', b'sh') for op in PAINT.findall(st)):
        st = FILLCOL.sub(b'1 1 1 rg', st)
        st = re.sub(rb'/[\w.+-]+\s+gs\b', b'', st)   # a soft mask / opacity would fade the outline with the old tint
        st = re.sub(rb'(?<![\w/*.])(f\*|B\*|b\*)(?![\w*])', b'B*', st)
        st = re.sub(rb'(?<![\w/*.])(f|F|b)(?![\w*])', b'B', st)
        doc.update_stream(fx, b'%.4f %.4f %.4f RG %.2f w ' % (*rgb, width) + st); done = True
    if depth < 3:
        for x in subforms(doc, fx):
            if doc.xref_get_key(x, 'Subtype')[1] == '/Form': done = card_in_place(doc, x, rgb, width, depth + 1) or done
    return done


CLIP = re.compile(rb'([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+) re\s+W\s+n')


def bleed(clip, box, slack=1.0, pad=2.0):
    """A clip rect (x y w h, any sign) with sides within `slack` pt of the page box's sides -> x y w h with each
    such side pushed `pad` pt past the page edge (the whole page: the box plus `pad` all round), else None.
    A fill exactly at the page edge leaves a light anti-aliased hairline (EDP p2-p4; ops-resilience p8 footer band).
    shortcut: assumes the clip is in page space (no cm before it); upgrade to a CTM-aware walk if a PDF needs it."""
    x, y, w, h = clip
    r = [min(x, x + w), min(y, y + h), max(x, x + w), max(y, y + h)]
    if not all(box[0] - slack <= r[k] <= box[2] + slack and box[1] - slack <= r[k + 1] <= box[3] + slack for k in (0, 2)):
        return None                           # not inside the page: leave it alone
    touch = [abs(a - b) <= slack for a, b in zip(r, box)]
    if not any(touch): return None
    e = [box[k] + (pad if k > 1 else -pad) if t else r[k] for k, t in enumerate(touch)]
    return [e[0], e[1], e[2] - e[0], e[3] - e[1]]


def without(data, drop, solid=None, screen=(), page_box=None):
    """Drop ops; `solid` {i: (r,g,b)}: fill the op's rectangular clip with one colour instead (no fade/mask);
    a clip that is the whole page (`page_box`, PDF user space, no cm) is dropped and the fill bleeds past the edge.
    `screen`: draw those ops with Screen blending (a photo's black background disappears into the band)."""
    solid = solid or {}
    out, last = [], 0
    for i, m in enumerate(ops(data)):
        if i in drop: out.append(data[last:m.start()]); last = m.end()
        elif i in solid:
            clip = list(CLIP.finditer(data, 0, m.start()))[-1]        # shortcut: rectangular clips only
            end = data.index(b'Q', m.end()) + 1
            rgb = b' '.join(b'%.4f' % v for v in solid[i])
            full = page_box and bleed([float(v) for v in clip.groups()], page_box)
            if full:
                out.append(data[last:clip.start()] + b' q ' + rgb + b' rg ' + b' '.join(b'%.3f' % v for v in full) + b' re f Q')
            else:
                out.append(data[last:clip.end()] + b' q ' + rgb + b' rg ' + b' '.join(clip.groups()) + b' re f Q')
            last = end
        elif i in screen: out.append(data[last:m.start()] + b'/GSscreen gs '); last = m.start()
    out.append(data[last:])
    return b''.join(out)


def render(page, dpi=36):
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3).astype(np.int16)


_BASE = {}


def effect(doc, pno, xref, data, i, thr=6):
    """Area (in points) and mean brightness change that op i makes on its page."""
    key = (id(doc), pno, hash(data))   # the unchanged page renders the same for every op tested on it
    if key not in _BASE: _BASE.clear(); _BASE[key] = render(doc[pno])
    base = _BASE[key]
    doc.update_stream(xref, without(data, {i}), compress=0)   # scratch render: deflating each test took 55 s on dc
    test = render(doc[pno])
    doc.update_stream(xref, data, compress=0)   # the final save deflates
    d = np.abs(base - test).max(axis=2) > thr
    if not d.any(): return None, 0.0, 0.0
    ys, xs = np.where(d)
    k = 72 / 36
    bbox = pymupdf.Rect(xs.min() * k, ys.min() * k, (xs.max() + 1) * k, (ys.max() + 1) * k)
    lum_with, lum_without = base[d].mean(), test[d].mean()
    lw = base[d].mean(axis=1)
    effect.range = (float(np.percentile(lw, 5)), float(np.percentile(lw, 95)))   # darkest / lightest part it leaves
    return bbox, float(lum_with), float(lum_without)


def cmd_list(src):
    doc = pymupdf.open(src)
    for page in doc:
        xref = page_stream(doc, page)
        data = doc.xref_stream(xref)
        print(f'--- page {page.number + 1}')
        for i, m in enumerate(ops(data)):
            bbox, lw, lo = effect(doc, page.number, xref, data, i)
            if bbox is None: print(f'  op {i:3} {m.group(1).decode():8} {m.group(2).decode():2}  (no visible effect)'); continue
            print(f'  op {i:3} {m.group(1).decode():8} {m.group(2).decode():2}  area=({bbox.x0:.0f},{bbox.y0:.0f},'
                  f'{bbox.x1:.0f},{bbox.y1:.0f})  lum with={lw:5.1f} without={lo:5.1f}')


TEAL = (150, 200)   # hue range (degrees) of the old brand teals (#009E99 178, #3DC2BF 179, #33B1AD 178)
COBALT_HUE = 217    # #144CA7


def hsv(rgb):
    c = rgb.astype(np.float32) / 255
    mx, mn = c.max(axis=-1), c.min(axis=-1); d = mx - mn
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    h = np.where(mx == r, (g - b) / np.maximum(d, 1e-6) % 6, np.where(mx == g, (b - r) / np.maximum(d, 1e-6) + 2,
                                                                        (r - g) / np.maximum(d, 1e-6) + 4)) * 60
    return h, np.where(mx > 0, d / np.maximum(mx, 1e-6), 0), mx


def teal_mask(rgb, hi=TEAL[1]):
    # shifting uses hi=COBALT_HUE: hues between the teal band and Cobalt move too, else a fade jumps at 200 (dc p2 panel)
    h, s, v = hsv(rgb)
    return (h >= TEAL[0]) & (h <= hi) & (s > 0.08) & (v > 0.05)   # dark and greyish teals too: no hard edge in a fade


def teal_images(doc, share=0.1):
    """Raster artwork that is largely the old teal (dc p2 DC-to-DC diagram): ["WxH", ...]. Photos rarely are."""
    out = []
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Image': continue
        try: pix = pymupdf.Pixmap(doc, x)
        except Exception: continue
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)   # CMYK tiles (dc p2)
        if pix.n - pix.alpha != 3: continue
        small = pix.width * pix.height < 20000   # dc p2 network: a mosaic of tiles (not photos): mostly teal-to-navy counts
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
        if not small:   # a photo keeps its colours (decisions.md): many distinct colours per pixel, unlike flat artwork
            # shortcut: measured on the 2026-12 jobs (photo 234 per 1000 px, artwork 2-78), revisit if a big photo slips through
            q = (a[::2, ::2] >> 3).reshape(-1, 3).astype(np.int32)
            if len(np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2])) * 1000 / max(1, len(q)) >= 150: continue
        if teal_mask(a, COBALT_HUE).mean() >= 0.5 if small else teal_mask(a[::4, ::4]).mean() >= share: out.append(f'{pix.width}x{pix.height}')
    return sorted(set(out))


def hue_shift(doc, xref):
    """Teal pixels -> Cobalt hue, same saturation and brightness (yellow icons, red warnings, white text untouched)."""
    pix = pymupdf.Pixmap(doc, xref)
    if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    if pix.n - pix.alpha != 3: return 0   # a grey image of the same size
    smask = doc.xref_get_key(xref, 'SMask')
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()
    m = teal_mask(a, COBALT_HUE)
    if not m.any(): return 0
    _, s, v = hsv(a[m])
    hh = COBALT_HUE / 60; i = int(hh) % 6; f = hh - int(hh)
    p_, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    rgb = [(v, t, p_), (q, v, p_), (p_, v, t), (p_, q, v), (t, p_, v), (v, p_, q)][i]
    a[m] = np.stack(rgb, axis=-1) * 255
    new = pymupdf.Pixmap(pymupdf.csRGB, pix.width, pix.height, a.tobytes(), False)
    if smask[0] == 'xref': new = pymupdf.Pixmap(new, pymupdf.Pixmap(doc, int(smask[1].split()[0])))   # keep its transparency
    doc[0].replace_image(xref, pixmap=new)
    return int(m.sum())


def band_images(doc):
    """Decorative band images in off-palette colours (loti p2-p5 footer: a 1330x103 navy-to-orange strip): ["WxH"].
    A band = a wide strip (>= 5:1), mostly saturated colour, with >= 20 % of it outside the teal-to-blue family (150-245 deg; teal is hue_shift's job).
    Photos are never strips of flat saturated colour, so they are not picked.
    Proposed as gradient_images (brightness mapped onto Royal..Azure: texture and fade kept, palette colours only).
    shortcut: strips only; a square off-palette illustration still needs the advisor or a T2 rebuild."""
    out = []
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Image': continue
        try: pix = pymupdf.Pixmap(doc, x)
        except Exception: continue
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.n - pix.alpha != 3 or pix.width < 5 * pix.height or pix.width < 300: continue
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[::2, ::2, :3]
        h, s, v = hsv(a); col = (s > 0.25) & (v > 0.2)
        if col.mean() >= 0.5 and (col & ~((h >= 150) & (h <= 245))).sum() >= 0.2 * col.sum():   # teal: hue_shift's job
            out.append(f'{pix.width}x{pix.height}')
    return sorted(set(out))


def propose(src):
    """Starting design.json for the advisor (D2 washes, light panels -> white cards; rules/decisions.md palette):
    a form/shading that only tints the page a little ("wash": >= 20 % of the page, light, makes it darker) -> remove;
    a smaller light panel (0.5-20 % of the page) -> card. Images only when near-white and >= half the page (texture)."""
    doc = pymupdf.open(src); out, cards, frames = {'remove': [], 'card': [], 'paper': [], 'flatten': []}, [], []
    out['hue_shift'] = teal_images(doc)
    # off-palette decorative bands -> the Royal..Azure ramp (gradient_images, applied by gradient_map)
    out['gradient_images'] = {k: ['#003080', '#00AAFF'] for k in band_images(doc)}
    cm_ = pathlib.Path(src).parent / 'colour-map.json'   # beside vN-text.pdf in 02-inplace
    out['blend_images'] = mismatched_images(doc, json.loads(cm_.read_text(encoding='utf-8')) if cm_.exists() else None)   # navy pictures on a recoloured page: no hard steps (user 2026-12-04)
    out['drop_shadows'] = shadow_forms(doc)   # soft-mask drop shadows: grey boxes in browser viewers (user 2026-12-04)
    out['white_buttons'] = button_areas(doc)   # D1: social/contact on a dark band -> white (user 2026-12-04)
    out['social_tiles'] = [a for a in social_areas(doc) if a not in out['white_buttons']]   # D1: the rest -> the standard tile
    for page in doc:
        xref = page_stream(doc, page); data = doc.xref_stream(xref); area = page.rect.get_area()
        forms = page_forms(doc, page)
        texts = [pymupdf.Rect(l['bbox']) for b in page.get_text('dict')['blocks'] for l in b.get('lines', [])
                 if ''.join(s['text'] for s in l['spans']).strip()]
        pics = [r for x in page.get_images(full=True) for r in page.get_image_rects(x[0])]
        mm = ops(data)
        for i, m in enumerate(mm):
            img = m.group(1).startswith(b'Im')
            bbox, lw, lo = effect(doc, page.number, xref, data, i)
            if bbox is None: continue
            share = bbox.get_area() / area
            if img and share >= 0.5 and 230 <= lw < 252 and lo < lw - 2:
                # the page's paper is a pale patterned image (secure-ai p2: teal squares); removing it would bare what
                # it hides, so it becomes plain white instead
                out['paper'].append([page.number + 1, i]); continue
            under = sum((bbox & t).get_area() for t in texts if bbox.intersects(t)) / max(bbox.get_area(), 1)
            dark, light = effect.range
            fx = forms.get(m.group(1))
            # measured on dc p3: dark cells reach 78-98, the light middle column 128-169 (stays a fade: dark text reads)
            if fx and share < 0.05 and under > 0.08 and dark < 110 and light - dark > 60 \
                    and (faded(doc, fx) or masked_by_page(doc, page, data, mm, i)):   # small cells only, never a hero overlay
                # a fill faded by a soft mask under text (dc p3 table cells, Cobalt->white): no text colour reads on
                # both ends, so the fill is drawn solid
                out['flatten'].append([page.number + 1, i]); continue
            if not img and lw < lo and lo < 140 and lo - lw < 30 and share < 0.2 and under > 0.5:
                # a soft dark shadow behind text on a dark photo (dc p1 heading): it stays where the old lines were
                # when the text is re-set ("...TIVITY" ghost), and flat text is the brand look
                out['remove'].append([page.number + 1, i]); continue
            if fx and lw >= 215 and lw - lo > 60 and 0.005 <= share < 0.2 and under > 0.3:
                # a pale (translucent) card over a dark photo, holding text (kotak p2): a solid white card, so its body
                # text stays Grey instead of being darkened to blue by the contrast fix
                cards.append((page.number + 1, i, bbox)); continue
            if not (lw < lo - 2 and lw >= 185): continue
            if img:   # a near-white image under half the page or more is a background texture, not a photo
                if share >= 0.5 and lw >= 230: out['remove'].append([page.number + 1, i])
                continue
            # a bare shading painted on the page (Bajaj p2: the cyan wash behind the keys photo) is a gradient, not a
            # panel: a card there was painted over the photo
            # ...and one that fills the same box as an image is that picture's own fade (Bajaj p2: removing it took the
            # keys photo with it, QA 2026-12-04): part of the photo, kept
            if any((bbox & r).get_area() > 0.8 * max(bbox.get_area(), r.get_area()) for r in pics): continue
            kind = form_kind(doc, forms[m.group(1)]) if m.group(1) in forms else {'shade'} if m.group(2) == b'sh' else {'fill'}
            if kind and kind <= {'stroke'}:   # outline only (secure-ai p2 brackets): a line, recolour keeps it...
                frames.append((page.number + 1, i, bbox)); continue
            if share >= 0.2 and lw >= 225: out['remove'].append([page.number + 1, i])
            elif 0.005 <= share < 0.2 and min(bbox.width, bbox.height) >= 40:
                if bbox.width >= 0.9 * page.rect.width: out['remove'].append([page.number + 1, i])   # full-width band: no card at the trim
                elif 'shade' in kind and 'fill' not in kind: out['remove'].append([page.number + 1, i])   # pale gradient tint: a wash
                # an icon tile (Bajaj p5: 58 pt, an icon, no text) is not a text card: an outline there doubled its own edge
                elif max(bbox.width, bbox.height) < 80 and not page.get_text('text', clip=bbox).strip(): continue
                else: cards.append((page.number + 1, i, bbox))
    # one outline per panel (QA run 4: double borders): drop a candidate that holds another (outer container) or that
    # is a near copy of one already kept (shadow or tint layer, offset by a few points); those layers are removed instead
    src_pdf = pathlib.Path(src).resolve().parents[1] / '00-source/source.pdf'   # <job>/02-inplace/v1-text.pdf -> source
    if src_pdf.exists():
        sys.path.insert(0, str(pathlib.Path(__file__).parent)); from logos import find, lockups   # -P: no script dir on the path
        out['remove_logo'] = find(str(src_pdf))
        if (rows := lockups(str(src_pdf))): out['image_keep_rows'] = rows   # vayu mark under the wordmark, one image
    logo = lambda p, b: any(q == p and (b & pymupdf.Rect(r)).get_area() > 0.5 * min(b.get_area(), pymupdf.Rect(r).get_area())
                            for q, r, *_ in out.get('remove_logo', []))
    keep = []
    smaller = lambda c: [o for o in cards if o is not c and o[0] == c[0] and o[2].get_area() < 0.8 * c[2].get_area()]
    for c in sorted(cards, key=lambda c: (c[0], -c[1])):   # topmost first: of near copies the face is kept, not a shadow
        if logo(c[0], c[2]):   # the logo's backing plate goes with the logo (else an empty card is left behind)
            out['remove'].append([c[0], c[1]]); continue
        if any(c[2].contains(o[2]) for o in smaller(c)):
            out['remove'].append([c[0], c[1]]); continue
        # a backdrop panel under two or more cards without holding them (secure-ai p1: its outline crossed the cards)
        if sum((c[2] & o[2]).get_area() > 0.3 * o[2].get_area() for o in smaller(c)) >= 2:
            out['remove'].append([c[0], c[1]]); continue
        if any(k[0] == c[0] and max(abs(a - b) for a, b in zip(k[2], c[2])) <= 8 for k in keep):
            out['remove'].append([c[0], c[1]]); continue
        keep.append(c)
    # ...unless it frames two or more cards: the border of a backdrop panel (secure-ai p1/p3, user 2026-12-04)
    for f in frames:
        if sum(o[0] == f[0] and (f[2] & o[2]).get_area() > 0.3 * o[2].get_area() for o in cards) >= 2:
            out['remove'].append([f[0], f[1]])
    out['card'] = sorted([p, i] for p, i, _ in keep)
    out['remove'] = sorted(out['remove'])
    return out


def remove_logo(page, box, kind):
    """Delete a logo from the page content (tools/inplace/logos.py finds them). image: the image object is emptied
    (only when every use of it on this page is inside the logo box, so no other artwork goes with it); vector: the
    paths that lie wholly inside the box are deleted from the content stream. No fill is drawn: what was behind the
    logo shows through."""
    r = box + (-1, -1, 1, 1)
    if kind == 'image':
        n = 0
        for img in page.get_images(full=True):
            rects = page.get_image_rects(img[0])
            if rects and all(r.contains(x) for x in rects): page.delete_image(img[0]); n += 1
        return f'{n} image(s)'
    before = sum(1 for d in page.get_drawings() if r.contains(d['rect']))
    page.add_redact_annot(r, fill=False)
    redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
           text=pymupdf.PDF_REDACT_TEXT_NONE)
    return f'{before - sum(1 for d in page.get_drawings() if r.contains(d["rect"]))} path(s)'


def gradient_map(doc, xref, dark, light, mode=None):
    pix = pymupdf.Pixmap(doc, xref)
    if pix.alpha: pix = pymupdf.Pixmap(pix, 0)            # the SMask stays a separate object
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(np.float32)
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    lo, hi = lum.min(), lum.max()
    sm = doc.xref_get_key(xref, 'SMask')
    if mode == 'visible' and sm[0] == 'xref':          # range from opaque pixels only: hidden black no longer counts as "dark"
        m = pymupdf.Pixmap(doc, int(sm[1].split()[0]))
        vis = np.frombuffer(m.samples, np.uint8).reshape(m.height, m.width) >= 250
        if vis.shape == lum.shape and vis.any(): lo, hi = np.percentile(lum[vis], 2), lum[vis].max()
    t = ((lum - lo) / max(1.0, hi - lo)).clip(0, 1)[..., None]
    c0, c1 = (np.array(pymupdf.sRGB_to_rgb(int(h[1:], 16)), np.float32) for h in (dark, light))
    out = (c0 + (c1 - c0) * t).clip(0, 255).astype(np.uint8)
    doc.update_stream(xref, out.tobytes(), compress=True)
    for k in ('DecodeParms', 'Decode'): doc.xref_set_key(xref, k, 'null')
    doc.xref_set_key(xref, 'ColorSpace', '/DeviceRGB'); doc.xref_set_key(xref, 'BitsPerComponent', '8')
    doc.xref_set_key(xref, 'Width', str(pix.width)); doc.xref_set_key(xref, 'Height', str(pix.height))


def keep_rows(doc, xref, y0, y1):
    """Keep pixel rows y0..y1 of an image with an SMask (a lockup's wordmark), make the rest transparent and centre
    the kept band vertically (LOTI: TATA COMMUNICATIONS kept, the vayu logo below it removed)."""
    sm = int(doc.xref_get_key(xref, 'SMask')[1].split()[0])
    h0 = pymupdf.Pixmap(doc, xref).height   # y0..y1 are image rows; a mask at another resolution (kotak p4: 2x) is scaled
    for x in (xref, sm):
        pix = pymupdf.Pixmap(doc, x)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
        out = np.zeros_like(a) if x == sm else np.full_like(a, 255)
        r0, r1 = y0 * pix.height // h0, y1 * pix.height // h0
        top = (pix.height - (r1 - r0)) // 2
        out[top:top + r1 - r0] = a[r0:r1]
        doc.xref_set_key(x, 'DecodeParms', 'null')
        doc.update_stream(x, out.tobytes(), compress=True)


def dedupe_links(page):
    links = page.get_links()
    groups = []
    for l in links:
        r = l['from']
        g = next((g for g in groups if any((r & m['from']).get_area() > 0.3 * min(r.get_area(), m['from'].get_area())
                                           for m in g)), None)
        (g.append(l) if g else groups.append([l]))
    for g in groups:
        if len(g) < 2: continue
        # a real URL beats an empty/named action of the same size (kotak p7: empty link stacked on LinkedIn became URI "None")
        keep = max(g, key=lambda l: (bool(l.get('uri')), l['from'].get_area()))
        if not keep.get('uri'):   # no URL in the group: keep the first source link as it is, drop its copies (D12)
            for l in g[1:]: page.delete_link(l)
            continue
        rect = min(g, key=lambda l: l['from'].get_area())['from']
        for l in g: page.delete_link(l)
        page.insert_link({'kind': pymupdf.LINK_URI, 'from': rect, 'uri': keep['uri']})
        for l in g:
            if l.get('uri') != keep.get('uri'): print(f"  p{page.number + 1} dropped duplicate link {l.get('uri') or l.get('nameddest')}")


def trim(rects):
    """Neighbouring rects that overlap (less than dedupe's 30 %) are cut at the middle of the overlap, across its
    thinner side, so no two areas overlap (D12). Returns new Rects in the same order."""
    rs = [pymupdf.Rect(r) for r in rects]
    for i in range(len(rs)):
        for j in range(i + 1, len(rs)):
            a, b = rs[i], rs[j]
            o = a & b
            if o.is_empty or o.get_area() > 0.3 * min(a.get_area(), b.get_area()): continue
            if o.width <= o.height:
                lo, hi = (a, b) if a.x0 + a.x1 <= b.x0 + b.x1 else (b, a)
                lo.x1 = hi.x0 = (o.x0 + o.x1) / 2
            else:
                lo, hi = (a, b) if a.y0 + a.y1 <= b.y0 + b.y1 else (b, a)
                lo.y1 = hi.y0 = (o.y0 + o.y1) / 2
    return rs


def trim_links(page):
    links = page.get_links()
    for l, r in zip(links, trim([l['from'] for l in links])):
        if r != l['from']: l['from'] = r; page.update_link(l)


def crush_black(doc, xref):
    """A photo used on a band with Screen blending: its near-black backdrop (measured on the image border) is set
    to pure black so it vanishes into the band and leaves no visible rectangle (D5). Mid-tones and the subject keep
    their colours (levels from the border's 95th percentile)."""
    pix = pymupdf.Pixmap(doc, xref)
    if pix.alpha: pix = pymupdf.Pixmap(pix, 0)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(np.float32)
    border = np.concatenate([a[:8].reshape(-1, 3), a[-8:].reshape(-1, 3), a[:, :8].reshape(-1, 3), a[:, -8:].reshape(-1, 3)])
    bp = np.percentile(border, 95, axis=0) + 2
    out = ((a - bp) * 255 / (255 - bp)).clip(0, 255).astype(np.uint8)
    doc.update_stream(xref, out.tobytes(), compress=True)
    for k in ('DecodeParms', 'Decode'): doc.xref_set_key(xref, k, 'null')
    doc.xref_set_key(xref, 'Filter', '/FlateDecode')
    doc.xref_set_key(xref, 'ColorSpace', '/DeviceRGB'); doc.xref_set_key(xref, 'BitsPerComponent', '8')


def whiten(page, area, colours):
    """Icon glyph parts in `colours` inside `area` are painted white (D4: white glyph on a Royal disc). The shapes
    are redrawn in white on top of themselves, so the icon keeps its exact outline. White detail that sat on top of
    a whitened part (e.g. a chart line on a screen) is redrawn Royal so it stays visible."""
    want = [pymupdf.sRGB_to_pdf(int(h[1:], 16)) for h in colours]
    near = lambda f, w: max(abs(a - b) for a, b in zip(f, w)) < 0.03
    drs = [d for d in page.get_drawings() if d.get('fill') and d['rect'] in area]
    hit = [d for d in drs if any(near(d['fill'], w) for w in want)]
    detail = [d for d in drs if near(d['fill'], (1, 1, 1)) and any(d['seqno'] > h['seqno'] and d['rect'] in h['rect']
                                                                    for h in hit)]
    sh = page.new_shape()
    for group, fill in ((hit, (1, 1, 1)), (detail, pymupdf.sRGB_to_pdf(0x003080))):
        for d in group:
            for it in d['items']:
                if it[0] == 'l': sh.draw_line(it[1], it[2])
                elif it[0] == 'c': sh.draw_bezier(it[1], it[2], it[3], it[4])
                elif it[0] == 're':   # keep the winding direction: a reversed rect is a cut-out (LinkedIn 'i' stem)
                    r = it[1]; pts = [r.tl, r.tr, r.br, r.bl] if it[2] == 1 else [r.tl, r.bl, r.br, r.tr]
                    sh.draw_polyline(pts + [pts[0]])
                elif it[0] == 'qu': sh.draw_quad(it[1])
            sh.finish(fill=fill, color=None, even_odd=d.get('even_odd', False), closePath=d.get('closePath', False))
    sh.commit()
    return f'{len(hit)} (+{len(detail)} details kept Royal)'


def white_icons(page, area, bg, scale=1):
    """D1: white tiles whose glyph is knocked out (the glyph shows the dark band) become a plain white glyph with no
    tile: the glyph is measured from a render inside the tile and placed as a white image with that alpha, after the
    tile is painted over in `bg`; `scale` enlarges the glyph about its centre (D1: icons about 16-18 pt). Drop the tiles' drop shadows with `remove`.
    shortcut: raster glyph (600 dpi) and a solid `bg` behind the tiles; upgrade to a vector inverse if a band is a gradient."""
    bgc = pymupdf.sRGB_to_pdf(int(bg[1:], 16)); lum_bg = 255 * (0.299 * bgc[0] + 0.587 * bgc[1] + 0.114 * bgc[2])
    tiles = [d['rect'] for d in page.get_drawings() if d.get('fill') and min(d['fill']) > 0.97 and d['rect'] in area
             and 12 <= d['rect'].width <= 30 and abs(d['rect'].width - d['rect'].height) < 1]
    for r in tiles:
        inner = r + (2, 2, -2, -2)              # inside the rounded corners
        pix = page.get_pixmap(clip=inner, dpi=600, alpha=False)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].astype(np.float32)
        lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
        alpha = ((255 - lum) * 255 / (255 - lum_bg)).clip(0, 255).astype(np.uint8)
        # pure-white RGB with the alpha as a separate /SMask: edges blend white -> bg, no dark fringe (D6)
        white = pymupdf.Pixmap(pymupdf.csRGB, pix.width, pix.height, b'\xff' * (3 * pix.width * pix.height), False)
        mask = pymupdf.Pixmap(pymupdf.csGRAY, pix.width, pix.height, alpha.tobytes(), False)
        assert min(white.samples) == 255, 'white_icons: glyph RGB must be pure white'
        page.draw_rect(r + (-0.6, -0.6, 0.6, 0.6), color=None, fill=bgc)
        c = (inner.tl + inner.br) / 2; big = pymupdf.Rect(c, c) + (-inner.width * scale / 2, -inner.height * scale / 2, inner.width * scale / 2, inner.height * scale / 2)
        page.insert_image(big, stream=white.tobytes('png'), mask=mask.tobytes('png'))
    return len(tiles)


def images_by_key(doc, key):
    if 'x' not in key: return [int(key)]
    w, h = key.split('x')
    return [x for x in range(1, doc.xref_length()) if doc.xref_get_key(x, 'Subtype')[1] == '/Image'
            and doc.xref_get_key(x, 'Width')[1] == w and doc.xref_get_key(x, 'Height')[1] == h
            and doc.xref_get_key(x, 'ColorSpace')[1] != '/DeviceGray']


def image_xref(doc, key):
    """Image by "WIDTHxHEIGHT" (stable across saves; xref numbers are not) or by xref number."""
    hits = images_by_key(doc, key)
    assert len(hits) == 1, f'image {key}: {len(hits)} matches'
    return hits[0]


SOCIAL = re.compile(r'linkedin\.com|(?<![a-z])x\.com|twitter\.com|youtube\.com|youtu\.be|facebook\.com|instagram\.com', re.I)


def social_areas(doc):
    """Link areas of social networks: [[page, [x0,y0,x1,y1]]] (one per visible icon; duplicate link areas merged)."""
    out = []
    for p in doc:
        for l in p.get_links():
            r = [round(v, 1) for v in l['from']]
            if SOCIAL.search(l.get('uri') or '') and [p.number + 1, r] not in out: out.append([p.number + 1, r])
        # an icon in the same row with a dead or missing link (kotak p7 YouTube) is still one of the set (D1: one style)
        row = [pymupdf.Rect(b) for pg, b in out if pg == p.number + 1]
        for im in p.get_images(full=True):
            for r in p.get_image_rects(im[0]):
                if any((r & a).get_area() > 0.3 * r.get_area() for a in row): continue
                if not 0.7 < r.width / max(r.height, 1) < 1.5: continue   # icons are near-square; a logo beside the row is not
                if any(abs((r.y0 + r.y1) - (a.y0 + a.y1)) / 2 < 4 and 0.6 < r.height / max(a.height, 1) < 1.6
                       and min(abs(r.x0 - a.x1), abs(a.x0 - r.x1)) < 2 * a.width for a in row):
                    out.append([p.number + 1, [round(v, 1) for v in r]]); row.append(r)
    return out


def social_tile(img, alpha, dark_bg, band):
    """One D1 tile from a source icon (any style: square tile, rounded tile or bare glyph), same pixel size.
    The glyph is what differs from the icon's own tile colour (a tile icon), or the icon's opaque ink (a bare glyph);
    it is re-centred at 58 % of the tile. Light page: Royal tile, white glyph. Dark band: white tile, glyph in the band
    colour (rules/decisions.md "Social icons", user 2026-12-03)."""
    H, W = img.shape[:2]; S = min(H, W)
    lum = img @ np.array([0.2126, 0.7152, 0.0722], np.float32) / 255
    a = alpha / 255 if alpha is not None else np.ones((H, W), np.float32)
    edge = np.concatenate([lum[0], lum[-1], lum[:, 0], lum[:, -1]]); ea = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    if (a > 0.5).mean() > 0.6 and (ea > 0.5).mean() > 0.3:   # a tile (opaque square): the glyph is what differs from its fill
        tile_l = np.median(lum[a > 0.5]); glyph = (np.abs(lum - tile_l) > 0.3) & (a > 0.5)
        # ...or a knock-out: transparent inside the tile (loti X / LinkedIn: one-colour images, the shape is the SMask)
        m = int(0.12 * S); inner = np.zeros_like(glyph); inner[m:H - m, m:W - m] = True
        glyph |= (a < 0.5) & inner
    else:                                                       # a bare glyph: its ink, minus inner knock-outs in the paper colour
        glyph = (a > 0.5) & (lum < 0.6)
    if not glyph.any(): return None
    ys, xs = np.nonzero(glyph); g = glyph[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32)
    k = 0.58 * S / max(g.shape)
    gh, gw = max(1, round(g.shape[0] * k)), max(1, round(g.shape[1] * k))
    yi = (np.arange(gh) / k).astype(int).clip(0, g.shape[0] - 1); xi = (np.arange(gw) / k).astype(int).clip(0, g.shape[1] - 1)
    gm = np.zeros((H, W), np.float32); oy, ox = (H - gh) // 2, (W - gw) // 2
    gm[oy:oy + gh, ox:ox + gw] = g[yi][:, xi]
    # rounded square, radius 22 % of the side, anti-aliased by distance to the corner circles
    yy, xx = np.mgrid[0:H, 0:W] + 0.5; r = 0.22 * S
    dx = np.maximum(np.maximum(r - xx, xx - (W - r)), 0); dy = np.maximum(np.maximum(r - yy, yy - (H - r)), 0)
    tile_a = np.clip(r - np.hypot(dx, dy) + 0.5, 0, 1)
    tile_c, glyph_c = (np.array([255, 255, 255], np.float32), np.array(band, np.float32)) if dark_bg else (np.array([0, 48, 128], np.float32), np.array([255, 255, 255], np.float32))
    rgb = tile_c * (1 - gm[..., None]) + glyph_c * gm[..., None]
    return rgb.round().astype(np.uint8), (tile_a * 255).round().astype(np.uint8)


def social_tiles(doc, areas):
    """Rebuild every raster icon inside a social link area as the standard tile (D1). Vector icons are left alone.
    shortcut: raster icons only; vector social icons keep the source style (QA reports a mix)."""
    shot = {}
    for pno, box in areas:
        page = doc[pno - 1]; area = pymupdf.Rect(box)
        if pno not in shot: shot[pno] = page.get_pixmap(dpi=72)
        pix = shot[pno]; ring = area + (-6, -6, 6, 6)
        arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
        y0, y1, x0, x1 = (int(max(0, min(v, lim))) for v, lim in ((ring.y0, pix.height), (ring.y1, pix.height), (ring.x0, pix.width), (ring.x1, pix.width)))
        border = np.concatenate([arr[y0:y0 + 3, x0:x1].reshape(-1, 3), arr[y1 - 3:y1, x0:x1].reshape(-1, 3)])
        band = np.median(border, axis=0) if len(border) else np.array([255, 255, 255])
        dark = float(band @ np.array([0.2126, 0.7152, 0.0722])) < 128
        # by xref, not get_image_info: it reports one xref for same-size images that differ only in their SMask (loti p5)
        for x in [im[0] for im in page.get_images(full=True)]:
            if not any((r & area).get_area() >= 0.5 * r.get_area() > 0 for r in page.get_image_rects(x)): continue
            src = pymupdf.Pixmap(doc, x)
            if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
            img = np.frombuffer(src.samples, np.uint8).reshape(src.height, src.width, src.n)[..., :3].astype(np.float32)
            sm = doc.xref_get_key(x, 'SMask'); alpha = None
            if src.alpha: alpha = np.frombuffer(src.samples, np.uint8).reshape(src.height, src.width, src.n)[..., -1].astype(np.float32)
            elif sm[0] == 'xref':
                m = pymupdf.Pixmap(doc, int(sm[1].split()[0]))
                alpha = np.frombuffer(m.samples, np.uint8).reshape(m.height, m.width).astype(np.float32)
                if alpha.shape != (src.height, src.width):   # mask at another resolution (kotak p7: 95 px mask, 48 px icon)
                    alpha = alpha[(np.arange(src.height) * m.height // src.height)][:, (np.arange(src.width) * m.width // src.width)]
            t = social_tile(img, alpha, dark, band)
            if t is None: continue
            rgb, a = t
            new = pymupdf.Pixmap(pymupdf.Pixmap(pymupdf.csRGB, src.width, src.height, rgb.tobytes(), False), pymupdf.Pixmap(pymupdf.csGRAY, src.width, src.height, a.tobytes(), False))
            page.replace_image(x, pixmap=new)
            print(f'  p{pno} social icon xref {x}: {"white tile, band-colour glyph" if dark else "Royal tile, white glyph"} (D1)')


CONTACT = re.compile(r'contact', re.I)


def hexrgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def ring_colour(shot, area, pad=5):
    """Median colour just outside `area` on a 72 dpi page render: the band the button sits on."""
    a = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, shot.n)[..., :3]
    r = area + (-pad, -pad, pad, pad); x0, y0 = max(0, int(r.x0)), max(0, int(r.y0)); x1, y1 = min(shot.width, int(r.x1)), min(shot.height, int(r.y1))
    ring = np.concatenate([a[y0:y0 + 2, x0:x1].reshape(-1, 3), a[y1 - 2:y1, x0:x1].reshape(-1, 3),
                           a[y0:y1, x0:x0 + 2].reshape(-1, 3), a[y0:y1, x1 - 2:x1].reshape(-1, 3)])
    return np.median(ring, axis=0).astype(np.float32) if len(ring) else np.array([255, 255, 255], np.float32)


def dark(rgb): return float(np.asarray(rgb) @ np.array([0.2126, 0.7152, 0.0722])) < 128


def knock_white(img, band, alpha=None):
    """Pixels of a button/tile (differ from the band) -> white; its glyph/text (differs from the tile's own fill) ->
    the band colour, anti-aliased. Holes inside the tile (a dark glyph the colour of the band) count as tile."""
    d_band = np.linalg.norm(img - band, axis=-1)
    shape = (alpha > 128) if alpha is not None else d_band > 40
    if shape.mean() < 0.1: return None
    rows, cols = np.nonzero(shape)
    span_r = np.zeros_like(shape); span_c = np.zeros_like(shape)
    for y in np.unique(rows): xs = cols[rows == y]; span_r[y, xs.min():xs.max() + 1] = True
    for x in np.unique(cols): ys = rows[cols == x]; span_c[ys.min():ys.max() + 1, x] = True
    tile = span_r & span_c                       # convex-ish tile, glyph holes filled
    body = shape & (d_band > 60)
    fill = np.median(img[body if body.any() else shape], axis=0)
    g = ((np.linalg.norm(img - fill, axis=-1) - 30) / 60).clip(0, 1)[..., None]
    out = img.copy()
    out[tile] = (np.array([255, 255, 255], np.float32) * (1 - g) + band * g)[tile]
    return out


def white_buttons(doc, areas):
    """D1 on a dark band (user 2026-12-04): the button or social tile under each area becomes white, its text/glyph
    the band colour. Raster (a flat full-page picture or an icon image): pixels edited in the smallest image covering
    the area. Vector: its filled paths -> white (whiten); live text on it is made Royal by contrast_fix (AA).
    shortcut: upright images only (no rotation/flip in the placement); upgrade when a rotated button turns up."""
    shots = {}
    for pno, box in areas:
        page = doc[pno - 1]; area = pymupdf.Rect(box)
        if pno not in shots: shots[pno] = page.get_pixmap(dpi=72)
        band = ring_colour(shots[pno], area)
        near = area + (-1, -1, 1, 1)
        fills = [d for d in page.get_drawings() if d.get('fill') and d['rect'] in near and d['rect'].get_area() >= 0.3 * area.get_area()]
        tile = max(fills, key=lambda d: (d['rect'].get_area(), d['seqno']), default=None)   # the button/tile shape itself
        if tile and min(tile['fill']) >= 0.97:
            print(f'  p{pno} white button {box}: already white'); continue
        cover = [] if tile else [(r.get_area(), x, r) for x in [im[0] for im in page.get_images(full=True)] for r in page.get_image_rects(x)
                                 if (r & area).get_area() >= 0.8 * area.get_area()]
        if cover:
            _, x, r = min(cover, key=lambda c: c[0])
            src = pymupdf.Pixmap(doc, x)
            if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
            W, H = src.width, src.height
            a = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)
            img = a[..., :3].astype(np.float32); al = a[..., 3].astype(np.float32) if src.alpha else None
            sx, sy = W / r.width, H / r.height
            cx0, cy0 = max(0, int((area.x0 - 1 - r.x0) * sx)), max(0, int((area.y0 - 1 - r.y0) * sy))
            cx1, cy1 = min(W, int((area.x1 + 1 - r.x0) * sx) + 1), min(H, int((area.y1 + 1 - r.y0) * sy) + 1)
            res = knock_white(img[cy0:cy1, cx0:cx1], band, None if al is None else al[cy0:cy1, cx0:cx1])
            if res is None: print(f'  p{pno} white button {box}: nothing to recolour'); continue
            img[cy0:cy1, cx0:cx1] = res
            rgb = pymupdf.Pixmap(pymupdf.csRGB, W, H, img.round().clip(0, 255).astype(np.uint8).tobytes(), False)
            if src.alpha: rgb = pymupdf.Pixmap(rgb, pymupdf.Pixmap(pymupdf.csGRAY, W, H, al.astype(np.uint8).tobytes(), False))
            if 'DCT' in doc.xref_get_key(x, 'Filter')[1] and not src.alpha: page.replace_image(x, stream=rgb.tobytes('jpg', jpg_quality=92))
            else: page.replace_image(x, pixmap=rgb)
            print(f'  p{pno} white button {box}: image xref {x} pixels (band #%02X%02X%02X)' % tuple(int(v) for v in band))
        elif tile:   # vector: the tile's colour -> white; a glyph cut out of it shows the band; live text: contrast_fix
            col = '#%02X%02X%02X' % tuple(round(c * 255) for c in tile['fill'])
            spans = [sp for bl in page.get_text('dict', clip=near)['blocks'] for ln in bl.get('lines', []) for sp in ln['spans']
                     if sp['text'].strip() and pymupdf.Rect(sp['bbox']) in near + (-2, -2, 2, 2)]
            if not spans:   # label is not live text (an image or outlines over the tile, GPU p4): render, knock, place on top
                shot = page.get_pixmap(clip=near, dpi=300, alpha=False)
                res = knock_white(np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3).astype(np.float32), band)
                if res is not None:
                    page.insert_image(near, pixmap=pymupdf.Pixmap(pymupdf.csRGB, shot.width, shot.height, res.round().clip(0, 255).astype(np.uint8).tobytes(), False))
                    print(f'  p{pno} white button {box}: vector {col} + non-text label -> white (rendered)'); continue
            print(f'  p{pno} white button {box}: vector {col} -> white, {whiten(page, near, [col])}')
            # whiten paints on top: the label goes back over it in Royal (white on white otherwise), the old copy is
            # removed (text only) so it is not extracted twice; same centre, size and weight, brand font
            for sp in spans: page.add_redact_annot(sp['bbox'], fill=False)
            if spans: redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                        text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            for sp in spans:
                ff = 'C:/Windows/Fonts/' + ('trebucbd.ttf' if 'bold' in sp['font'].lower() else 'trebuc.ttf')
                w = pymupdf.Font(fontfile=ff).text_length(sp['text'], sp['size']); r = pymupdf.Rect(sp['bbox'])
                page.insert_text(((r.x0 + r.x1 - w) / 2, sp['origin'][1]), sp['text'], fontsize=sp['size'], fontfile=ff,
                                 fontname='TrebB' if 'bd' in ff else 'TrebR', color=pymupdf.sRGB_to_pdf(0x003080))
                print(f'    label "{sp["text"]}" redrawn Royal')
        else: print(f'  p{pno} white button {box}: nothing found')


def button_areas(doc):
    """Social and contact link areas on a dark band: [[page, [x0,y0,x1,y1]]] for white_buttons."""
    out = []
    for p in doc:
        shot = None
        for l in p.get_links():
            uri = l.get('uri') or ''
            if not (SOCIAL.search(uri) or CONTACT.search(uri)) or l['from'].y0 < 0.8 * p.rect.height: continue   # footer row only (kubernetes p1: links in body text)
            shot = shot or p.get_pixmap(dpi=72); r = [round(v, 1) for v in l['from']]
            if dark(ring_colour(shot, pymupdf.Rect(r))) and [p.number + 1, r] not in out: out.append([p.number + 1, r])
        # a button without a contact URL (GPU "#getstarted", no link at all): an Azure filled box of button size on a dark band
        for d in p.get_drawings():
            f, rr = d.get('fill'), d['rect']
            if not f or max(abs(a - b) for a, b in zip(f, (0, 0.6667, 1))) > 0.05 or not (40 <= rr.width <= 160 and 12 <= rr.height <= 32) or rr.y0 < 0.8 * p.rect.height: continue
            shot = shot or p.get_pixmap(dpi=72); r = [round(v, 1) for v in rr]
            if dark(ring_colour(shot, rr)) and [p.number + 1, r] not in out: out.append([p.number + 1, r])
    # one area per item: a link area around a smaller one (GPU: 29 pt halo links around 17 pt tiles) is dropped
    R = lambda a: pymupdf.Rect(a[1]) + (-1, -1, 1, 1)
    out = [a for a in out if not any(b is not a and b[0] == a[0] and pymupdf.Rect(b[1]) in R(a) and pymupdf.Rect(b[1]) != pymupdf.Rect(a[1]) for b in out)]
    dup = lambda a, b: a[0] == b[0] and (pymupdf.Rect(a[1]) & pymupdf.Rect(b[1])).get_area() > 0.6 * pymupdf.Rect(a[1]).get_area()
    return [a for i, a in enumerate(out) if not any(dup(a, b) for b in out[:i])]


def feather(doc, key, spec):
    """Image edges inside the page fade to transparent (user 2026-12-04: no harsh straight cut edges on background
    photos/textures). spec = pt, or [pt, [x0,y0,x1,y1]] when a clip cuts the image (the visible box, page points).
    The fade is measured in page space through the image's own transform (rotated/skewed placements included);
    box edges at the page edge do not fade. An existing SMask is kept (multiplied)."""
    pt, box = (spec, None) if isinstance(spec, (int, float)) else (spec[0], spec[1])
    for x in images_by_key(doc, key):
        page = next((p for p in doc if p.get_image_rects(x)), None)
        if page is None: continue
        bb, m = page.get_image_rects(x, transform=True)[0]
        src = pymupdf.Pixmap(doc, x)
        if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
        W, H = src.width, src.height
        sm = doc.xref_get_key(x, 'SMask'); al = np.full((H, W), 255, np.float32)
        if src.alpha: al = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)[..., 3].astype(np.float32)
        elif sm[0] == 'xref':
            mk = pymupdf.Pixmap(doc, int(sm[1].split()[0]))
            if (mk.width, mk.height) == (W, H): al = np.frombuffer(mk.samples, np.uint8).reshape(H, W).astype(np.float32)
        vis = (pymupdf.Rect(box) if box else bb) & page.rect
        u = ((np.arange(W, dtype=np.float32) + 0.5) / W)[None, :]; v = ((np.arange(H, dtype=np.float32) + 0.5) / H)[:, None]
        X = m.a * u + m.c * v + m.e; Y = m.b * u + m.d * v + m.f      # page position of every pixel (row 0 = image top)
        f = np.ones((H, W), np.float32)
        ease = lambda d: (np.clip(d / pt, 0, 1)) ** 1.5
        if vis.x0 > page.rect.x0 + 1: f = np.minimum(f, ease(X - vis.x0))
        if vis.x1 < page.rect.x1 - 1: f = np.minimum(f, ease(vis.x1 - X))
        if vis.y0 > page.rect.y0 + 1: f = np.minimum(f, ease(Y - vis.y0))
        if vis.y1 < page.rect.y1 - 1: f = np.minimum(f, ease(vis.y1 - Y))
        al = (al * f).round().astype(np.uint8)
        rgb = pymupdf.Pixmap(pymupdf.csRGB, W, H, np.ascontiguousarray(np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)[..., :3]).tobytes(), False)
        page.replace_image(x, pixmap=pymupdf.Pixmap(rgb, pymupdf.Pixmap(pymupdf.csGRAY, W, H, al.tobytes(), False)))
        print(f'  image {key} xref {x}: edges feathered over {pt} pt (visible box {[round(c) for c in vis]})')


def image_edge_vs_ring(doc, page, x, shot):
    """(edge colour of the image, colour of the page just around it, its visible box) or None. Edge = median of the
    image's outer 3 % (opaque pixels only); ring = the page render just outside its box (clamped to the page)."""
    bb = page.get_image_rects(x)[0] & page.rect
    src = pymupdf.Pixmap(doc, x)
    if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
    W, H = src.width, src.height
    a = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)
    sm = doc.xref_get_key(x, 'SMask'); al = a[..., 3] if src.alpha else None
    if al is None and sm[0] == 'xref':
        mk = pymupdf.Pixmap(doc, int(sm[1].split()[0]))
        if (mk.width, mk.height) == (W, H): al = np.frombuffer(mk.samples, np.uint8).reshape(H, W)
    k = max(2, int(0.03 * min(W, H))); edge = np.zeros((H, W), bool); edge[:k] = edge[-k:] = True; edge[:, :k] = edge[:, -k:] = True
    if al is not None: edge &= al > 128
    if edge.sum() < 50: return None
    return np.median(a[..., :3][edge], axis=0).astype(np.float32), ring_colour(shot, bb, pad=4), bb


def blend_images(doc, keys):
    """Background images keep the source's dark navy while the page around them was recoloured (BFSI: #041A4A page
    -> Royal, the hero/texture/footer pictures stay navy: hard steps where they end, user 2026-12-04 "harsh cut shapes").
    Pixels near the image's own edge colour move to the page colour; brighter content (photo, light art) moves less."""
    shots = {}
    for key in keys:
        for x in images_by_key(doc, key):
            page = next((p for p in doc if p.get_image_rects(x)), None)
            if page is None: continue
            if page.number not in shots: shots[page.number] = page.get_pixmap(dpi=72)
            r = image_edge_vs_ring(doc, page, x, shots[page.number])
            if r is None: continue
            edge, ring, _ = r
            src = pymupdf.Pixmap(doc, x)
            if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
            W, H = src.width, src.height
            a = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)
            img = a[..., :3].astype(np.float32)
            L = img @ np.array([0.2126, 0.7152, 0.0722], np.float32); le = float(edge @ np.array([0.2126, 0.7152, 0.0722]))
            w = np.clip(1 - np.abs(L - le) / 90, 0, 1)[..., None]
            out = (img + (ring - edge) * w).round().clip(0, 255).astype(np.uint8)
            rgb = pymupdf.Pixmap(pymupdf.csRGB, W, H, np.ascontiguousarray(out).tobytes(), False)
            if src.alpha: rgb = pymupdf.Pixmap(rgb, pymupdf.Pixmap(pymupdf.csGRAY, W, H, np.ascontiguousarray(a[..., 3]).tobytes(), False))
            if 'DCT' in doc.xref_get_key(x, 'Filter')[1] and not src.alpha: page.replace_image(x, stream=rgb.tobytes('jpg', jpg_quality=92))
            else: page.replace_image(x, pixmap=rgb)
            print(f'  image {key} xref {x}: edge #%02X%02X%02X -> page #%02X%02X%02X' % (*[int(v) for v in edge], *[int(v) for v in ring]))


def mismatched_images(doc, cmap=None):
    """Background images (>= 5 % of the page) whose edge is a colour the colour map recoloured (fill) while the page
    around them now shows its new colour: the recolour, not the design, made the step. No map, no proposal."""
    pairs = [(np.array(hexrgb(a_), np.float32), np.array(hexrgb(b_), np.float32)) for a_, b_ in ((cmap or {}).get('fill') or {}).items()]
    out = []
    if not pairs: return out
    for page in doc:
        shot = None
        for im in page.get_images(full=True):
            x = im[0]; rr = page.get_image_rects(x)
            if not rr or (rr[0] & page.rect).get_area() < 0.05 * page.rect.get_area(): continue
            shot = shot or page.get_pixmap(dpi=72)
            r = image_edge_vs_ring(doc, page, x, shot)
            if r is None: continue
            edge, ring, _ = r
            if any(np.linalg.norm(edge - s_) < 25 and np.linalg.norm(ring - d_) < 30 for s_, d_ in pairs): out.append(f'{im[2]}x{im[3]}')
    return sorted(set(out))


def only_images(doc, fx, keys, depth=0):
    """The form draws one of `keys` and nothing else of substance (no text, no other image), nested forms included."""
    if doc.xref_get_key(fx, 'Resources/Font')[0] != 'null': return False
    kids = subforms(doc, fx); hit = False
    for k in kids:
        st = doc.xref_get_key(k, 'Subtype')[1]
        if st == '/Image':
            if k in keys: hit = True
            elif doc.xref_get_key(k, 'ColorSpace')[1] != '/DeviceGray': return False   # another picture (a gray one is a mask)
        elif st == '/Form':
            if depth > 3 or not only_images(doc, k, keys, depth + 1): return False
            hit = True
    return hit


SHADOW = re.compile(rb'q\s[^Q]*?/(\w+)\s+gs\s[^Q]*?/(\w+)\s+Do\s*Q\s*')


def masked(doc, fx, gs):
    """The ExtGState `gs` of form `fx` has a soft mask (a dict, not /None)."""
    t, v = doc.xref_get_key(fx, f'Resources/ExtGState/{gs}')
    if t != 'xref': return False
    return doc.xref_get_key(int(v.split()[0]), 'SMask')[0] in ('xref', 'dict')


def shadow_forms(doc):
    """[[page, form name]]: tile/panel forms that draw a sub-form through a soft mask, then their own face (a drop
    shadow). Browser viewers (pdf.js) paint the mask's whole box grey: square boxes behind every tile (user 2026-12-04,
    Bajaj p4/p5 "stray boxes behind icons")."""
    out = []
    for page in doc:
        for x, name, inv, *_ in page.get_xobjects():
            if inv: continue
            data = doc.xref_stream(x) or b''
            m = SHADOW.search(data)
            if m and masked(doc, x, m.group(1).decode()) and re.search(rb'\bf\*?\s', data[m.end():]):
                out.append([page.number + 1, name])
    return out


def drop_shadows(doc, items):
    for pno, name in items:
        fx = page_forms(doc, doc[pno - 1]).get(name.encode())
        if not fx: continue
        data = doc.xref_stream(fx)
        new = SHADOW.sub(lambda m: b'' if masked(doc, fx, m.group(1).decode()) else m.group(0), data, count=1)
        if new != data: doc.update_stream(fx, new); print(f'  p{pno} {name}: drop shadow removed')


def move_boxes(doc, items):
    """[[page, [x0,y0,x1,y1], dx, dy]]: what is drawn inside the box (vector paths, text, its link) moves by dx, dy
    (user 2026-12-04, Bajaj p6 "align the paragraph and CTA to left"). The box's look is copied as vector content from
    a snapshot (glyphs, kerning stay the source's), then the originals in the box are removed: text and paths wholly
    inside; images untouched. shortcut: the box must hold only what moves (no background under it), upgrade if a
    move over a picture is ever asked."""
    if not items: return
    snaps = []
    for pno, box, dx, dy in items:   # every copy before any move: a box's copy never holds another moved box twice
        # the copy holds only the box: a clip hides the rest of the page but its text is still extracted (Bajaj p6
        # run: the whole page's text twice, shifted to the page edge)
        sn = pymupdf.open(); sn.insert_pdf(doc, from_page=pno - 1, to_page=pno - 1); sp = sn[0]; r = pymupdf.Rect(box)
        for q in (pymupdf.Rect(sp.rect.x0, sp.rect.y0, sp.rect.x1, r.y0), pymupdf.Rect(sp.rect.x0, r.y1, sp.rect.x1, sp.rect.y1),
                  pymupdf.Rect(sp.rect.x0, r.y0, r.x0, r.y1), pymupdf.Rect(r.x1, r.y0, sp.rect.x1, r.y1)):
            if not q.is_empty: sp.add_redact_annot(q, fill=False)
        sp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                            text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        snaps.append(sn)
    for (pno, box, dx, dy), snap in zip(items, snaps):
        page = doc[pno - 1]; r = pymupdf.Rect(box)
        page.add_redact_annot(r, fill=False)
        redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)   # its links come back where they were...
        page.show_pdf_page(r + (dx, dy, dx, dy), snap, 0, clip=r)
        # ...and move with the box: each link annot's /Rect, at the PDF level (PyMuPDF's page caches its annots)
        links, M = [], page.transformation_matrix
        t, v = doc.xref_get_key(page.xref, 'Annots')
        arr = doc.xref_object(int(v.split()[0])) if t == 'xref' else v if t == 'array' else ''
        for ax in map(int, re.findall(r'(\d+) 0 R', arr)):
            if doc.xref_get_key(ax, 'Subtype')[1] != '/Link': continue
            q = pymupdf.Rect([float(n) for n in doc.xref_get_key(ax, 'Rect')[1].strip('[]').split()]) * M
            if q in r + (-2, -2, 2, 2):
                n = (q + (dx, dy, dx, dy)) * ~M
                doc.xref_set_key(ax, 'Rect', f'[{n.x0:.3f} {n.y0:.3f} {n.x1:.3f} {n.y1:.3f}]'); links.append(ax)
        print(f'  p{pno} moved {[round(v) for v in r]} by ({dx}, {dy}); {len(links)} link(s)')


def cmd_apply(src, dst, spec):
    cfg = json.load(open(spec, encoding='utf-8'))
    o = cfg.get('outline', {})
    col = pymupdf.sRGB_to_pdf(int(o.get('color', '#00AAFF')[1:], 16))
    doc = pymupdf.open(src)
    for old, new in cfg.get('pattern_colours', {}).items():
        a, b = [[c / 255 for c in pymupdf.sRGB_to_rgb(int(h[1:], 16))] if False else [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in (old, new)]
        n = 0
        for x in range(1, doc.xref_length()):
            try: ob = doc.xref_object(x)
            except Exception: continue
            if '/PatternType 2' not in ob: continue
            def sub(m):
                nonlocal n
                v = [float(t) for t in m.group(2).split()]
                if len(v) == 3 and all(abs(p_ - q) < 0.01 for p_, q in zip(v, a)):
                    n += 1; return m.group(1) + ' [ ' + ' '.join('%.4f' % q for q in b) + ' ]'
                return m.group(0)
            o2 = re.sub(r'(/C[01])\s*\[([^\]]*)\]', sub, ob)
            if o2 != ob: doc.update_object(x, o2)
        for x in range(1, doc.xref_length()):     # sampled gradients (FunctionType 0, 8-bit RGB, e.g. InDesign): samples that match
            if doc.xref_get_key(x, 'FunctionType')[1] != '0' or doc.xref_get_key(x, 'BitsPerSample')[1] != '8': continue
            if len(doc.xref_get_key(x, 'Range')[1].strip('[] ').split()) != 6: continue
            smp = bytearray(doc.xref_stream(x)); hit = 0
            for i in range(0, len(smp) - 2, 3):
                if all(abs(smp[i + k] / 255 - a[k]) < 0.01 for k in range(3)): smp[i:i + 3] = bytes(round(q * 255) for q in b); hit = 1
            if hit: doc.update_stream(x, bytes(smp)); n += 1
        print(f'  pattern colours {old} -> {new}: {n} ends/sampled functions')
    for key, (dark, light, *mode) in cfg.get('gradient_images', {}).items():
        for x in images_by_key(doc, key): gradient_map(doc, x, dark, light, *mode)   # same-size icons share a key
    for key, (y0, y1) in cfg.get('image_keep_rows', {}).items(): keep_rows(doc, image_xref(doc, key), y0, y1)
    for key in cfg.get('crush_black', []): crush_black(doc, image_xref(doc, key))
    drop_shadows(doc, cfg.get('drop_shadows', []))
    move_boxes(doc, cfg.get('move', []))
    social_tiles(doc, cfg.get('social_tiles', []))
    white_buttons(doc, cfg.get('white_buttons', []))
    blend_images(doc, cfg.get('blend_images', []))
    for key, px in cfg.get('feather', {}).items(): feather(doc, key, px)
    for key in cfg.get('hue_shift', []):
        for x in images_by_key(doc, key): print(f'  image {key}: {hue_shift(doc, x)} teal pixels -> Cobalt')
    for page in doc:
        p = page.number + 1
        if cfg.get('dedupe_links'): dedupe_links(page)
        if cfg.get('trim_links'): trim_links(page)
        for pg, box, cols in cfg.get('whiten', []):
            if pg == p: print(f'  p{p} whitened {whiten(page, pymupdf.Rect(box), cols)} icon shapes')
        areas = [pymupdf.Rect(b_) + (-1, -1, 1, 1) for pg, b_ in cfg.get('tile_to_band', []) if pg == p]
        if areas:
            xr = page_stream(doc, page); st = doc.xref_stream(xr)
            parts = re.split(rb'(?=q \.24 0 0 -\.24 0 841\.92 cm)', st); n = 0
            for k, ch in enumerate(parts):
                cm = re.search(rb'3\.125 0 0 3\.125 0 (-?[\d.]+) cm', ch)
                if not cm: continue
                ty = float(cm.group(1))
                def paint(x, y):
                    pt = pymupdf.Point(float(x) * .75, (float(y) * 3.125 + ty) * .24)
                    if not any(a.contains(pt) for a in areas): return None
                    t = min(1, pt.x / 833 / .4286)            # position on the band gradient Royal -> Cobalt (pattern stops)
                    c = [0 + t * .0784, .1882 + t * (.298 - .1882), .502 + t * (.6549 - .502)]
                    return ' '.join('%.4f' % v for v in c).encode()
                pre = rb'0 \.6667 1 rg (?:0 \.6667 1 RG ?)?(?:/\w+ gs )?'
                first = re.search(pre + rb'([-\d.]+) ([-\d.]+) m ', ch)
                if first and (cb := paint(*first.groups())):      # tile chunk: every azure part (incl. glyph cut-outs)
                    parts[k] = ch.replace(b'0 .6667 1 rg', cb + b' rg').replace(b'0 .6667 1 RG', cb + b' RG'); n += 1
                else:                                              # tile inside a larger chunk: that path only
                    def one(m_):
                        nonlocal n
                        cb = paint(m_.group(1), m_.group(2))
                        if not cb: return m_.group(0)
                        n += 1; return m_.group(0).replace(b'0 .6667 1 rg', cb + b' rg').replace(b'0 .6667 1 RG', cb + b' RG')
                    parts[k] = re.sub(pre + rb'([-\d.]+) ([-\d.]+) m [^f]*? f\b', one, ch)
            print(f'  p{p} {n} icon tiles painted in the band colour'); doc.update_stream(xr, b''.join(parts))
        for pg, txt, dx, dy in cfg.get('move_text', []):
            if pg != p: continue
            sp = [s for b in page.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip() == txt]
            assert len(sp) == 1, f'move_text: {len(sp)} spans match {txt!r} on p{p}'
            sp = sp[0]
            page.add_redact_annot(pymupdf.Rect(sp['bbox']), cross_out=False)
            redact_keep_links(page, images=0, graphics=0)
            bold = bool(sp['flags'] & 16)
            f = 'trebucbd.ttf' if bold else 'trebuc.ttf'
            page.insert_text((sp['origin'][0] + dx, sp['origin'][1] + dy), sp['text'], fontsize=sp['size'], fontname='TrebMB' if bold else 'TrebMR',
                             fontfile='C:/Windows/Fonts/' + f, color=pymupdf.sRGB_to_pdf(sp['color']))
        for pg, box, text in cfg.get('text_layer', []):
            if pg != p: continue
            r = pymupdf.Rect(box)
            fs = r.width / pymupdf.Font(fontfile='C:/Windows/Fonts/trebuc.ttf').text_length(text, 1)
            page.insert_text((r.x0, r.y1), text, fontsize=fs, fontname='TrebR', fontfile='C:/Windows/Fonts/trebuc.ttf', render_mode=3)
        rem = {i for pg, i in cfg.get('remove', []) if pg == p}
        if cfg.get('remove_images'):   # a texture by its image size, wherever it is drawn (kubernetes grid: a form per page)
            keys = {x for k in cfg['remove_images'] for x in images_by_key(doc, k)}
            imgs_ = {x[7].encode(): x[0] for x in page.get_images(full=True) if not x[9]}
            for i, m_ in enumerate(ops(doc.xref_stream(page_stream(doc, page)))):
                n_ = m_.group(1); fx = page_forms(doc, page).get(n_)
                if imgs_.get(n_) in keys or (fx and only_images(doc, fx, keys)): rem.add(i); print(f'  p{p} op {i}: texture layer removed')
        given = {c[1]: pymupdf.Rect(c[2]) for c in cfg.get('card', []) if c[0] == p and len(c) > 2}
        cards = {c[1] for c in cfg.get('card', []) if c[0] == p}
        solid = {c[1]: pymupdf.sRGB_to_pdf(int(c[2][1:], 16)) for c in cfg.get('solid', []) if c[0] == p}
        screen = {i for pg, i in cfg.get('screen', []) if pg == p}
        paper = {i for pg, i in cfg.get('paper', []) if pg == p}
        flat = {i for pg, i in cfg.get('flatten', []) if pg == p}
        if not rem and not cards and not solid and not screen and not paper and not flat: continue
        xref = page_stream(doc, page)
        data = doc.xref_stream(xref)
        mm, forms = ops(data), page_forms(doc, page)
        imgs = {x[7].encode(): x[0] for x in page.get_images(full=True) if not x[9]}   # drawn by the page itself (forms reuse names)
        for i in paper:   # patterned paper -> plain white, same place in the stack (nothing under it is bared)
            if i < len(mm) and mm[i].group(1) in imgs:
                white = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), 0); white.clear_with(255)
                page.replace_image(imgs[mm[i].group(1)], pixmap=white)
                print(f'  p{p} op {i}: patterned paper image -> white')
        cut = []
        for i in flat:   # faded fill under text -> solid: its own masks, and the one the page sets before it
            if i >= len(mm): continue
            if mm[i].group(1) in forms: flatten(doc, forms[mm[i].group(1)])
            g, _ = gs_before(data, mm, i)
            if g and masked_by_page(doc, page, data, mm, i):
                lo = mm[i - 1].end() if i else 0; cut.append((lo + g.start(), lo + g.end()))
        for a_, b_ in sorted(cut, reverse=True): data = data[:a_] + data[b_:]   # op indices are unchanged (gs is no op)
        mm = ops(data)
        inplace = {i for i in cards if i not in given and i < len(mm) and mm[i].group(2) == b'Do' and mm[i].group(1) in forms
                   and card_in_place(doc, forms[mm[i].group(1)], col, o.get('width', 0.75))}
        cards -= inplace
        # the page's own opacity/soft mask before an in-place card fades the new white too (kotak p2: ca .95 over a
        # dark photo left the card grey and the contrast fix turned its body text blue)
        cut = []
        for i in inplace:
            g, name = gs_before(data, mm, i)
            if not name: continue
            t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState/' + name)
            if t != 'xref': continue
            gx = int(v.split()[0]); ca = doc.xref_get_key(gx, 'ca')
            if doc.xref_get_key(gx, 'SMask')[0] == 'xref' or (ca[0] in ('real', 'float') and float(ca[1]) < 1):
                lo = mm[i - 1].end() if i else 0; cut.append((lo + g.start(), lo + g.end()))
        for a_, b_ in sorted(cut, reverse=True): data = data[:a_] + data[b_:]
        mm = ops(data)
        boxes = [given.get(i) or effect(doc, page.number, xref, data, i, thr=1)[0] for i in sorted(cards)]  # faint fill edges count
        doc.update_stream(xref, without(data, rem | cards, solid, screen, tuple(page.mediabox)))
        if screen:                            # after clean_contents, which drops resources not yet used
            gs = doc.get_new_xref(); doc.update_object(gs, '<</Type/ExtGState/BM/Screen>>')
            t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState')
            if t == 'xref': doc.xref_set_key(int(v.split()[0]), 'GSscreen', f'{gs} 0 R')
            else: doc.xref_set_key(page.xref, 'Resources/ExtGState/GSscreen', f'{gs} 0 R')
        for r in boxes:
            if r is None: continue
            page.draw_rect(r, color=col, width=o.get('width', 0.75), radius=o.get('radius', 8) / min(r.width, r.height))
    for page in doc:                          # old izo logos leave the page: deleted, never painted over (user 2026-12-04)
        for pg, box, kind, *_ in cfg.get('remove_logo', []):
            if pg == page.number + 1: print(f'  p{pg} izo logo removed ({kind}): {remove_logo(page, pymupdf.Rect(box), kind)}')
    for page in doc:                          # last: the glyph is measured against the final (solid) band
        for pg, box, bg, *sc in cfg.get('white_icons', []):
            if pg == page.number + 1: print(f'  p{pg} {white_icons(page, pymupdf.Rect(box), bg, *sc)} tiled icons -> plain white')
    doc.save(dst, garbage=3, deflate=True)
    print('design ->', dst)


if __name__ == '__main__':
    out = sys.stdout; sys.stdout = sys.stderr   # progress prints (selftest included) never mix into propose's JSON
    t = trim([(291.6, 794.3, 320.9, 823.6), (318.3, 794.3, 347.5, 823.6), (343, 794.3, 372, 823.6), (0, 0, 10, 10)])
    assert all((a & b).is_empty for k, a in enumerate(t) for b in t[k + 1:]) and t[0].x1 == t[1].x0 and abs(t[0].x1 - 319.6) < 1e-3, t
    assert bleed([0, 841.89, 595.276, -841.89], (0, 0, 595.276, 841.89)) == [-2, -2, 599.276, 845.89]
    assert bleed([10, 10, 100, 100], (0, 0, 595, 842)) is None
    assert bleed([0, 0, 595.275, 74.415], (0, 0, 595.276, 841.89)) == [-2, -2, 599.276, 76.415]   # footer band: 3 edges
    assert bleed([0, 700, 300, 50], (0, 0, 595, 842)) == [-2, 700, 302, 50]                     # left edge only
    d = pymupdf.open(); pg = d.new_page(); pg.draw_rect((100, 100, 160, 120), color=None, fill=(0, 0, 1))
    pg.insert_text((105, 114), 'Go', fontsize=10); pg.insert_link({'kind': 2, 'from': pymupdf.Rect(100, 100, 160, 120), 'uri': 'https://x.y/'})
    pg.insert_link({'kind': 2, 'from': pymupdf.Rect(10, 10, 40, 20), 'uri': 'https://a.b/'})
    d = pymupdf.open('pdf', d.tobytes()); move_boxes(d, [[1, [99, 99, 161, 121], -80, 0]]); pg = d[0]   # reopened: new-page links show
    assert sorted(round(l['from'].x0) for l in pg.get_links()) == [10, 20] and pg.get_text('text', clip=(15, 95, 85, 125)).strip() == 'Go'
    assert not pg.get_text('text', clip=(95, 95, 165, 125)).strip()   # moved, not copied
    assert pg.get_text('text').count('Go') == 1                         # and the copy holds nothing from outside the box
    assert bleed([-500, 0, 100, 100], (0, 0, 595, 842)) is None                                 # off-page clip
    {'list': lambda a: cmd_list(*a), 'apply': lambda a: cmd_apply(*a),
     'propose': lambda a: print(json.dumps(propose(*a)), file=out)}[sys.argv[1]](sys.argv[2:])
