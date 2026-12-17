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
   "outline_rects": [[page, [x0,y0,x1,y1]], ...],   # thin rounded outline for inline cards whose fill was mapped white
   "gradient_images": {"2552x1138": ["#003080", "#144CA7"]},   # image WxH (or xref) -> [dark, light]: luminance mapped onto the ramp;
                                                    #   add "visible" to take the range from SMask-opaque pixels only
   "solid":   [[page, op, "#003080"]],          # faded/masked fill in a rectangle -> one solid palette colour
   "screen":  [[page, op]],                      # photo on a dark background -> Screen blend into the band
   "crush_black": ["2250x1266"],                 # ...and its near-black backdrop set to black (no rectangle)
   "whiten":  [[page, [x0,y0,x1,y1], ["#144CA7"]]],   # icon parts in these colours inside the area -> white
   "white_icons": [[page, [x0,y0,x1,y1], "#144CA7", 1.4]],  # D1: white square tiles with the glyph knocked out (social
                                                 #   icons) -> plain white glyph, no tile, on this solid background
   "move_text": [[page, "Operate", dx, dy]],    # D7: move one live text span (exact text on that page, or ["text", baseline y] when it occurs more than once) by dx,dy pt;
                                                 #   same font, size, colour, baseline (re-set via redaction of its text only);
                                                 #   part of a span works too; optional 5th value: size factor
   "tile_to_band": [[page, [x0,y0,x1,y1]]],      # D1: azure social-icon tiles whose first path starts in the area are painted
                                                 #   in the band's own Royal->Cobalt gradient colour (white glyph stays). Chromium
                                                 #   exports only (blocks `q .24 .. cm`, band gradient stops 0.4286 over 833 pt)
   "blue_patterns": [[page, ["P842"]]],           # these gradient patterns of the page (any colour, greys too) -> Royal..Cobalt by lightness
   "pattern_colours": {"#00AAFF": "#144CA7"},    # axial/radial gradient patterns (PatternType 2, e.g. Chromium CSS
                                                 #   gradients): function end colours (/C0 /C1) and 8-bit RGB samples that match -> new colour
   "dedupe_links": true,
   "trim_links": true,                           # D12: neighbouring link areas that still overlap (e.g. 29 pt social
                                                 #   icons on a 25 pt pitch) are cut at the middle of the overlap
   "text_layer": [[page, [x0,y0,x1,y1], "text"]],   # invisible, searchable text over outlined (vector) text
   "flatten": [[page, op]],                      # a form faded by a soft mask under text -> drawn solid (no fade)
   "social_tiles": [[page, [x0,y0,x1,y1], "linkedin|x|youtube|facebook|instagram" (optional: an icon with no link)]],     # D1: raster icons in these social link areas -> standard rounded tiles
   "blue_keep": {"WxH": [[fx0,fy0,fx1,fy1]]},     # parts of a blue_images picture that keep their colours (fractions of it)
   "blue_images": ["WxH!"],                     # "!": recolour the picture even when it reads as a photo (use with blue_only)
   "blue_only": {"WxH": ["purple"]},            # only these colour families of a blue_images picture change: red orange yellow green purple
   "hue_shift": ["WxH"],                         # raster artwork in the old teal: teal hues -> Cobalt (other colours kept)
   "paper":   [[page, op]],                      # a pale patterned full-page image the page needs as its paper -> plain white
   "remove_logo": [[page, [x0,y0,x1,y1], "image|vector|pixels"]],
   "shading_stops": [[page, op, {"#FF8636": "#144CA7"}]],   # one sh op's (or a form Do op's) gradient stops in a colour -> another; "*": every stop; CMYK stops too  # old izo logos (logos.py find): deleted, never covered
   "move": [[page, [x0,y0,x1,y1], dx, dy]],     # what is inside the box (paths, text, link) moves (user layout fix)
   "drop_shadows": [[page, "Fm1"]],             # a tile/panel form's soft-masked shadow layer is removed (grey boxes in browsers)
   "warm_keep": ["#RRGGBB"],                     # gradient stops warm_gradients leaves as they are (skin, hair)
   "unblend_photos": true,                      # photos drawn in Overlay/Multiply/... over a gradient -> Normal (own colours)
   "white_buttons": [[page, [x0,y0,x1,y1]]],    # contact button on a dark band -> white, band-colour text; add "label" as 3rd value for a button that is pixels
                                                 #   (raster pixels or vector paths; propose fills it from the links)
   "remove_images": ["WxH"],                    # a texture layer by its image size, removed on every page that draws it
   "grid_paths": [[page, [n, ...]]],           # vector grid / mosaic layers (pattern or translucent paths): unpainted; [] keeps them
   "blend_images": ["WxH"],                     # dark background image whose navy no longer matches the recoloured page:
                                                 #   its edge colour (and similar pixels) -> the page colour around it
   "overlay": [[page, op, "#003080", 0.55]],    # translucent palette panel right after op (a background photo), under the
                                                 #   text; optional 5th item [x0,y0,x1,y1] limits it (default: the page);
                                                 #   optional 6th item: corner radius in pt (rounded box like the cards)
   "chart_marks": [[page, [x0,y0,x1,y1], {"hatch": "#FFFFFF", "outline": "#00AAFF"}]],  # chart series (one filled path, box ±1 pt) -> stripes / outline on top
   "feather": {"WxH": 40}}                       # image edges inside the page fade out over N pt; [N, [x0,y0,x1,y1]] when a clip cuts it
A card that is a form with a filled path is made in place: its fills become white and are stroked in the outline colour,
in the card's own shape and stacking order (whatever the source card covered stays covered). Other cards: outline on top.
dedupe_links (D12): overlapping link areas -> one per item (the largest area's URL on the smallest area); dropped URLs
are printed.
shortcut: ops are found by regex on top-level page content (`/Name Do`, `/Name sh`); ops inside forms are reached by
removing the form. Upgrade to a form-aware walk when a PDF needs it.
"""
import json, math, os, pathlib, re, sys
import numpy as np
import pymupdf
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
from text_edit import band, redact_keep_links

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
    if t != 'xref': return False
    x = int(v.split()[0])
    # ...or through a constant opacity (boost p6 2026-12-08: the band drawn at ca .67 came out a pale, off-palette Azure)
    ca = doc.xref_get_key(x, 'ca')
    return doc.xref_get_key(x, 'SMask')[0] == 'xref' or (ca[0] in ('int', 'real', 'float') and float(ca[1]) < 0.99)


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
    # a gradient drawn with `sh` in the card's clip: white too (Cars24 p2 2026-12-07: its fading soft mask went with the
    # gs above, so the pale pink->lilac card came out a solid blue gradient under dark text)
    st = doc.xref_stream(fx) or b''
    st2 = re.sub(rb'/[\w.+-]+\s+sh(?![\w*])', b'q 1 1 1 rg -10000 -10000 20000 20000 re f Q', st)
    if st2 != st:
        # the gradient's clip is the card's shape: with no filled path of its own it is filled white and outlined there
        # (Cars24 p2 2026-12-08: the "About" panel came out as bare text). `W B` paints first, then clips
        # all four corners rounded: a cover card that is open at the top (Cars24 p1) stays plain white
        if not done and len(re.findall(rb'(?<![\w/*.])W\s+n(?![\w*])', st2)) == 1 and len(re.findall(rb'(?<![\w/*.])c(?![\w*])', re.split(rb'(?<![\w/*.])W\s+n', st2)[0])) >= 4:
            st2 = b'1 1 1 rg %.4f %.4f %.4f RG %.2f w ' % (*rgb, width) + re.sub(rb'(?<![\w/*.])W\s+n(?![\w*])', b'W B', re.sub(rb'/[\w.+-]+\s+gs\b', b'', st2))
            # its sub-form is the card's shadow: gone, or it gets a second, square outline (Cars24 p2)
            doc.update_stream(fx, re.sub(rb'/[\w.+-]+\s+Do\b', b'', st2)); return True
        doc.update_stream(fx, st2)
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
            clips = list(CLIP.finditer(data, 0, m.start()))        # shortcut: rectangular clips only
            # the op's own clip only: the nearest earlier clip can be the page's (ccaas-survey 2026-12-09: twelve tile fills
            # painted whole pages Royal). A clip over half the page is not a tile or bar: the op is left as it is
            clip = clips[-1] if clips else None
            if page_box and clip:
                pa = abs((page_box[2] - page_box[0]) * (page_box[3] - page_box[1])); w, h = float(clip.group(3)), float(clip.group(4))
                if abs(w * h) > 0.5 * pa: clip = None
            if clip is None: print(f'  op {i}: solid skipped (no tile-sized clip of its own)'); continue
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
    effect.mask, effect.test = d, test
    ys, xs = np.where(d)
    k = 72 / 36
    bbox = pymupdf.Rect(xs.min() * k, ys.min() * k, (xs.max() + 1) * k, (ys.max() + 1) * k)
    lum_with, lum_without = base[d].mean(), test[d].mean()
    lw = base[d].mean(axis=1)
    effect.range = (float(np.percentile(lw, 5)), float(np.percentile(lw, 95)))   # darkest / lightest part it leaves
    return bbox, float(lum_with), float(lum_without)


def mosaic_tiles(page, mm):
    """Op indices that draw one tile of a sliced picture: on a page with over 200 ops, an image under 128 px on both
    sides. Each op test is a full-page render (baker p3 2026-12-09: 4,426 tiles, 10 min per step); a tile alone is no
    decision (its picture's colours are the colour map's)."""
    if len(mm) <= 200: return set()
    small = {im[7].encode() for im in page.get_images(full=True) if im[2] < 128 and im[3] < 128}
    return {i for i, m in enumerate(mm) if m.group(2) == b'Do' and m.group(1) in small}


def cmd_list(src, *pages):
    doc = pymupdf.open(src)
    want = {int(p) for p in pages}   # optional page numbers: the whole PDF takes minutes (evolving 2026-12-07: builder ran out of turns)
    for page in doc:
        if want and page.number + 1 not in want: continue
        xref = page_stream(doc, page)
        data = doc.xref_stream(xref)
        print(f'--- page {page.number + 1}')
        for i, m in enumerate(ops(data)):
            bbox, lw, lo = effect(doc, page.number, xref, data, i)
            if bbox is None: print(f'  op {i:3} {m.group(1).decode():8} {m.group(2).decode():2}  (no visible effect)'); continue
            print(f'  op {i:3} {m.group(1).decode():8} {m.group(2).decode():2}  area=({bbox.x0:.0f},{bbox.y0:.0f},'
                  f'{bbox.x1:.0f},{bbox.y1:.0f})  lum with={lw:5.1f} without={lo:5.1f}')


# ---------- the object list (SYSTEM-PLAN.md step 1): what is on each page, once, for every later step
BLUE_HUES = (195, 245)   # the palette's blues: Azure 200, Cobalt 217, Royal 218


def _hexmean(a): return '#%02X%02X%02X' % tuple(int(v) for v in np.asarray(a).reshape(-1, 3).mean(0).round())


def _off_brand(hexcol):
    """A saturated colour whose hue is not a palette blue (greys, white, near-black and the blues are not off-brand)."""
    import colorsys
    h, l, sat = colorsys.rgb_to_hls(*[int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)])
    return sat > 0.25 and 0.08 < l < 0.92 and not BLUE_HUES[0] <= h * 360 <= BLUE_HUES[1]


def _op_image(doc, fx, depth=0):
    """The largest image an op draws (itself, or inside its form): (xref, w, h) or None."""
    if doc.xref_get_key(fx, 'Subtype')[1] == '/Image':
        return fx, int(doc.xref_get_key(fx, 'Width')[1]), int(doc.xref_get_key(fx, 'Height')[1])
    got = [_op_image(doc, x, depth + 1) for x in subforms(doc, fx)] if depth < 3 else []
    return max((g for g in got if g), key=lambda g: g[1] * g[2], default=None)


def objects(doc, final=None):
    """Everything painted on each page with a visible effect: where it is, what it looks like, and a role where a rule
    is sure. Two kinds: top-level `Do` / `sh` ops (id p1.3, removed with "remove") and paths painted straight on the page
    (id p1.k7 = the 7th path paint, removed with "grid_paths"; listed from 0.3 % of the page, on pages with <= 200 paints).
    role: photo | background picture | grid | social icon | button | small mark | panel | unknown; "sure": False = for the
    Look step to decide. "group": objects of one size and colour (one decision for all of them).
    With `final` (the corrected PDF of the same source) each object also gets "outcome": kept | removed | recoloured | changed.
    shortcut: what a form paints inside itself is one object (the form). Upgrade with a form-aware walk when a PDF needs it."""
    out = []
    PAINTS = (b'f', b'f*', b'F', b'B', b'B*', b'b', b'b*', b'S', b's')
    for page in doc:
        pno, xref = page.number, page_stream(doc, page)
        data, forms, W, H = doc.xref_stream(xref), page_forms(doc, page), page.rect.width, page.rect.height
        links = [(pymupdf.Rect(l['from']), l.get('uri') or '') for l in page.get_links()]
        fin = render(final[pno]) if final is not None and pno < len(final) and abs(final[pno].rect.width - W) < 1 else None
        base, rows = render(doc[pno]), []

        def fxof(name):   # page_forms misses XObjects PyMuPDF lists as images or inherits (InterGlobe X4, the cover picture)
            if name in forms: return forms[name]
            t, v = doc.xref_get_key(page.xref, 'Resources/XObject/' + name.decode())
            return int(v.split()[0]) if t == 'xref' else None

        def row(ident, kind, name, test, fx=None, inside=None):
            d = np.abs(base - test).max(axis=2) > 6
            if not d.any(): return
            ys, xs = np.where(d); bbox = pymupdf.Rect(xs.min() * 2, ys.min() * 2, (xs.max() + 1) * 2, (ys.max() + 1) * 2)   # 36 dpi -> points
            img = _op_image(doc, fx) if fx else None
            o = dict(id=f'p{pno + 1}.{ident}', page=pno + 1, op=ident, name=name, type='image' if fx and img and img[0] == fx else kind,
                     bbox=[round(v) for v in bbox], share=round(bbox.get_area() / (W * H), 3), colour=_hexmean(base[d]), under=_hexmean(test[d]))
            if kind == 'path' and o['share'] < 0.003: return
            if img:
                o['image'] = f'{img[1]}x{img[2]}'
                o['dpi'] = round(img[1] / max(1.0, bbox.width) * 72)   # under 100 on a large picture = it prints soft (InterGlobe cover: 63)
                try: o['photo'] = bool(is_photo(pymupdf.Pixmap(doc, img[0])))
                except Exception: o['photo'] = False   # an image PyMuPDF cannot decode is not judged
            o['off_brand'] = _off_brand(o['colour'])
            hit = [u for r, u in links if (r & bbox).get_area() > 0.4 * min(r.get_area(), bbox.get_area()) and bbox.get_area() < 4 * r.get_area()]
            if fin is not None and fin.shape == base.shape:
                a, b, c = base[d].astype(float), test[d].astype(float), fin[d].astype(float)
                to_src, to_gone = np.abs(c - a).mean(), np.abs(c - b).mean()
                ga, gc = a.mean(1), c.mean(1)
                same_shape = len(ga) > 8 and ga.std() > 4 and gc.std() > 2 and np.corrcoef(ga, gc)[0, 1] > 0.6
                # the step the object makes against the 2 px around it: with it, without it, and in the final file
                ring = np.zeros_like(d)
                for dy in (-2, 0, 2):
                    for dx in (-2, 0, 2): ring |= np.roll(np.roll(d, dy, 0), dx, 1)
                ring &= ~d
                step = [float(np.abs(x[d].mean(0) - x[ring].mean(0)).max()) for x in (base, test, fin)] if ring.sum() > 8 else None
                if step and step[0] - step[1] > 8:   # it stands out from its surroundings: judge by whether it still does
                    o['outcome'] = 'removed' if abs(step[2] - step[1]) < abs(step[2] - step[0]) else 'kept' if to_src < 10 else 'recoloured'
                else: o['outcome'] = 'kept' if to_src < 10 else 'removed' if to_gone < 10 and to_gone < to_src else 'recoloured' if same_shape or np.abs(gc - ga).mean() < 25 else 'changed'
                o['final_colour'] = _hexmean(fin[d])
            o['_link'], o['_wh'] = (hit[0] if hit else ''), (W, H)
            if inside: o['in'] = inside            # the form whose stream paints it (its xref in this file)
            if fx and o['type'] == 'form' and b'BT' in (doc.xref_stream(fx) or b''): o['has_text'] = True
            rows.append(o); return o

        def inside_form(fx, prefix, depth=1):
            """What a large form paints, listed one by one (a footer band is one form holding the band, the logo, the button
            and the icons: InterGlobe p8). Two levels deep; a form with over 120 parts is left whole."""
            fdata = doc.xref_stream(fx) or b''; kids = ops(fdata)
            npnt = sum(1 for m in GTOK.finditer(fdata) if m.group(4) in PAINTS)
            if not 2 <= len(kids) + npnt <= 120: return
            t, v = doc.xref_get_key(fx, 'Resources/XObject')
            if t == 'xref': v = doc.xref_object(int(v.split()[0]))
            names = {n.encode(): int(x) for n, x in re.findall(r'/([\w.+-]+)\s+(\d+) 0 R', v or '')}
            try:
                for i, m in enumerate(kids):
                    doc.update_stream(fx, without(fdata, {i}), compress=0)
                    o = row(f'{prefix}/{i}', 'shading' if m.group(2) == b'sh' else 'form', m.group(1).decode(), render(doc[pno]), names.get(m.group(1)), fx)
                    if o and o['type'] == 'form' and o['share'] >= 0.05 and depth < 2 and m.group(1) in names:
                        doc.update_stream(fx, fdata, compress=0); inside_form(names[m.group(1)], f'{prefix}/{i}', depth + 1)
                for k in range(npnt):
                    doc.update_stream(fx, unpaint(fdata, {k}), compress=0)
                    row(f'{prefix}/k{k}', 'path', '', render(doc[pno]), None, fx)
            finally: doc.update_stream(fx, fdata, compress=0)

        try:
            mm = ops(data); tiles = mosaic_tiles(page, mm)
            for i, m in enumerate(mm):
                if i in tiles: continue
                doc.update_stream(xref, without(data, {i}), compress=0)
                fx = fxof(m.group(1))
                o = row(i, 'shading' if m.group(2) == b'sh' else 'form', m.group(1).decode(), render(doc[pno]), fx)
                if o and fx and o['type'] == 'form' and o['share'] >= 0.05:
                    doc.update_stream(xref, data, compress=0); inside_form(fx, str(i))
            npaint = sum(1 for m in GTOK.finditer(data) if m.group(4) in PAINTS)
            for k in range(npaint if npaint <= 200 else 0):
                doc.update_stream(xref, unpaint(data, {k}), compress=0)
                row(f'k{k}', 'path', '', render(doc[pno]))
        finally: doc.update_stream(xref, data, compress=0)
        out += rows
    # decorative grid blocks: 4+ unlinked squares of one size anywhere in the document (InterGlobe: 52 x 52 pt blocks on
    # pages 1-6 and 8); a block cut by the page edge counts by its full side. A logo of nearly that size does not match.
    side = lambda o: max(o['bbox'][2] - o['bbox'][0], o['bbox'][3] - o['bbox'][1])
    cand = [o for o in out if o['type'] != 'shading' and not o['_link'] and not o.get('photo') and 30 <= side(o) <= 70
            and (abs((o['bbox'][2] - o['bbox'][0]) - (o['bbox'][3] - o['bbox'][1])) <= 2
                 or min(o['bbox'][0], o['bbox'][1], o['_wh'][0] - o['bbox'][2], o['_wh'][1] - o['bbox'][3]) <= 1)]
    med = float(np.median([side(o) for o in cand])) if cand else 0
    squares = [o for o in cand if abs(side(o) - med) <= 2]
    groups = {}
    for o in out:
        link = o.pop('_link'); (W, H) = o.pop('_wh'); w, h = o['bbox'][2] - o['bbox'][0], o['bbox'][3] - o['bbox'][1]
        if SOCIAL.search(link): o.update(role='social icon', sure=True)
        elif link and max(w, h) < 0.4 * W: o.update(role='button', sure=True)
        # a hint, not a verdict: over 55 corrected PDFs the user kept 102 of 168 such squares (icon tiles, table cells) and
        # removed or recoloured the rest, so the Look step decides (tests/examples.json 2026-12-07)
        elif len(squares) >= 4 and any(o is q for q in squares): o.update(role='grid', sure=False)
        elif o.get('photo') and o['share'] >= 0.15: o.update(role='background picture' if o['share'] >= 0.6 or w >= 0.95 * W else 'photo', sure=not o['off_brand'])
        elif o.get('photo'): o.update(role='photo', sure=True)
        # white paper under the page (a full-page white fill) is not a design decision
        elif o['share'] >= 0.15 and o['type'] != 'image' and min(int(o['colour'][i:i + 2], 16) for i in (1, 3, 5)) >= 240: o.update(role='paper', sure=True)
        elif o['share'] >= 0.15: o.update(role='background picture' if o['type'] == 'image' else 'panel', sure=False)
        elif o['share'] < 0.01: o.update(role='small mark', sure=not o['off_brand'])   # logo, wordmark or icon: kept unless told otherwise
        else: o.update(role='unknown', sure=False)
        # one decision for look-alikes: same kind, role and size (2 pt), or the same image drawn again
        # (not by colour or name: InterGlobe's 16 blocks are 16 forms in 16 blues)
        key = ('grid',) if o['role'] == 'grid' else (o['type'], o['role'], o.get('image', ''), round(w / 2), round(h / 2))
        groups.setdefault(key, []).append(o)
    for n, g in enumerate(sorted((g for g in groups.values() if len(g) >= 3), key=lambda g: g[0]['id'])):
        for o in g: o['group'] = f'g{n + 1}'
    return out


def cmd_objects(src, out_json, sheets=None, final=None):
    """objects.json, and with a folder one numbered sheet per page: the doubtful objects boxed in red with their id,
    the sure ones in grey. This is what the Look step is shown."""
    doc = pymupdf.open(src)
    objs = objects(doc, pymupdf.open(final) if final else None)
    json.dump(objs, open(out_json, 'w', encoding='utf-8'), indent=1)
    if sheets:
        os.makedirs(sheets, exist_ok=True)
        for page in pymupdf.open(src):   # a fresh copy: the boxes never reach the job's file
            mine = [o for o in objs if o['page'] == page.number + 1 and o['share'] >= 0.002]
            for o in mine:
                col = (0.55, 0.55, 0.55) if o['sure'] else (0.9, 0, 0)
                r = pymupdf.Rect(o['bbox']); page.draw_rect(r, color=col, width=0.8 if o['sure'] else 1.6)
                tag = pymupdf.Rect(r.x0, r.y0, r.x0 + 6 + 5.5 * len(str(o['op'])), r.y0 + 11) & page.rect
                page.draw_rect(tag, color=col, fill=col); page.insert_text((tag.x0 + 2, tag.y0 + 8.5), str(o['op']), fontsize=8, color=(1, 1, 1))
            page.get_pixmap(dpi=72).save(os.path.join(sheets, f'objects-p{page.number + 1:02}.png'))
    n = len(objs); doubt = sum(not o['sure'] for o in objs)
    print(f'objects: {n} on {len(doc)} page(s), {doubt} for the Look step -> {out_json}')
    return objs


def cmd_candidates(src, objects_json, outdir, limit=24):
    """For each doubtful object (one per group, largest first): one strip with the page as it could come out:
    A as in the source | B removed | C in blue tones | D plain Royal (large objects only). The Look step picks by sight.
    B is the real result (the object is unpainted). C and D are previews painted on the render; the build makes the real one.
    Writes <outdir>/cand-<id>.png and candidates.json [{id, group, members, options}]."""
    import colorsys
    doc = pymupdf.open(src); objs = json.load(open(objects_json, encoding='utf-8')); os.makedirs(outdir, exist_ok=True)
    seen, picks = set(), []
    size = {}
    for o in objs: size[o.get('group') or o['id']] = size.get(o.get('group') or o['id'], 0) + o['share']   # a group counts by all its members
    for o in sorted((o for o in objs if not o['sure']), key=lambda o: -size[o.get('group') or o['id']]):
        g = o.get('group') or o['id']
        if g in seen: continue
        seen.add(g); picks.append(o)
    shot = lambda page: np.frombuffer((px := page.get_pixmap(dpi=72, alpha=False)).samples, np.uint8).reshape(px.height, px.width, 3).copy()
    listed = []
    for o in picks[:int(limit)]:
        page = doc[o['page'] - 1]; xref = page_stream(doc, page); data = doc.xref_stream(xref)
        members = [m for m in objs if (m.get('group') or m['id']) == (o.get('group') or o['id'])]
        here = [m for m in members if m['page'] == o['page']]
        a = shot(page)
        edits = {}                              # stream xref -> (ops to drop, path paints to unpaint)
        for m in here:
            last = str(m['op']).split('/')[-1]; e = edits.setdefault(m.get('in', xref), (set(), set()))
            (e[1].add(int(last[1:])) if last.startswith('k') else e[0].add(int(last)))
        keep = {x: doc.xref_stream(x) for x in edits}
        try:
            for x, (drop, unp) in edits.items(): doc.update_stream(x, unpaint(without(keep[x], drop), unp), compress=0)
            b = shot(doc[o['page'] - 1])
        finally:
            for x, v in keep.items(): doc.update_stream(x, v, compress=0)
        mask = np.abs(a.astype(int) - b.astype(int)).max(2) > 6
        opts = {'A': a, 'B': b}
        # a faint overlay (a mosaic wash over a band: Unified Cloud p6) has only two real answers, keep or remove: painting
        # it blue gave a ragged patch over the text. Blue previews are for solid things only.
        solid = mask.any() and float(np.abs(a.astype(int) - b.astype(int)).max(2)[mask].mean()) > 40
        if solid and not any(m.get('has_text') for m in here):   # a painted preview would hide the text the object holds
            c = a.copy(); px = a[mask].astype(float) / 255
            lum = px @ np.array([0.2126, 0.7152, 0.0722])
            lo, hi = np.array([0, 48, 128]) / 255, np.array([0, 170, 255]) / 255      # Royal .. Azure by lightness, white kept white
            t = np.clip(lum / 0.6, 0, 1)[:, None]; blue = lo + (hi - lo) * t
            w = np.clip((lum - 0.6) / 0.4, 0, 1)[:, None]
            c[mask] = np.clip((blue * (1 - w) + w) * 255, 0, 255).astype(np.uint8); opts['C'] = c
            if o['share'] >= 0.15:
                d = a.copy(); d[mask] = (0, 48, 128); opts['D'] = d
        # crop: the object with room around it, never under 220 pt wide; a strip of the options with a letter on each
        x0, y0, x1, y1 = o['bbox']; pad = max(30, (220 - (x1 - x0)) / 2)
        X0, Y0 = int(max(0, x0 - pad)), int(max(0, y0 - pad)); X1, Y1 = int(min(a.shape[1], x1 + pad)), int(min(a.shape[0], y1 + pad))
        tiles = [v[Y0:Y1, X0:X1] for v in opts.values()]
        gap = np.full((Y1 - Y0, 8, 3), 255, np.uint8)
        tall = X1 - X0 > 420                    # wide objects (bands): one option under the other
        if tall: gap = np.full((22, X1 - X0, 3), 255, np.uint8)
        strip = np.concatenate([x for t in tiles for x in (t, gap)][:-1], axis=0 if tall else 1)
        pm = pymupdf.Pixmap(pymupdf.csRGB, strip.shape[1], strip.shape[0], np.ascontiguousarray(strip).tobytes(), False)
        d2 = pymupdf.open(); pg = d2.new_page(width=strip.shape[1], height=strip.shape[0] + 16)
        pg.insert_image(pymupdf.Rect(0, 16, strip.shape[1], strip.shape[0] + 16), pixmap=pm)
        for n, k in enumerate(opts): pg.insert_text((3, n * (Y1 - Y0 + 22) + 12) if tall else (n * (X1 - X0 + 8) + 3, 12), {'A': 'A as source', 'B': 'B removed', 'C': 'C blue tones', 'D': 'D plain Royal'}[k], fontsize=10)
        name = f"cand-{re.sub(r'[^\w]+', '-', o['id'])}.png"; pg.get_pixmap(dpi=72).save(os.path.join(outdir, name))
        listed.append(dict(id=o['id'], group=o.get('group'), role=o['role'], page=o['page'], members=[m['id'] for m in members], options=list(opts), image=name))
    json.dump(listed, open(os.path.join(outdir, 'candidates.json'), 'w', encoding='utf-8'), indent=1)
    print(f'candidates: {len(listed)} decision(s) of {len(picks)} doubtful -> {outdir}')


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
    out, photos = [], set()
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Image': continue
        try: pix = pymupdf.Pixmap(doc, x)
        except Exception: continue
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)   # CMYK tiles (dc p2)
        if pix.n - pix.alpha != 3: continue
        key = f'{pix.width}x{pix.height}'
        small = pix.width * pix.height < 20000   # dc p2 network: a mosaic of tiles (not photos): mostly teal-to-navy counts
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
        if not small and is_photo(pix): photos.add(key); continue   # a photo keeps its colours (Burjeel p4 teal scrubs)
        if small:
            m = teal_mask(a, COBALT_HUE)
            # a green partner logo is not the old teal (Yealink, hue 160; the teals are 178-179)
            if m.mean() >= 0.5 and 165 <= np.median(hsv(a[m])[0]) <= 190: out.append(key)
        else:
            # the old teals are 178-179; artwork already in Azure (hue ~200, Kaleyra icons and backgrounds) is not shifted
            m = teal_mask(a[::4, ::4])
            if m.mean() >= share and np.median(hsv(a[::4, ::4][m])[0]) <= 190: out.append(key)
    return sorted(set(out) - photos)   # settings go by WxH: a photo sharing the size keeps it out


def mask_for(doc, smask, pix):
    """The image's soft mask at the image's own size (Cavell 2026-12-07: a mask at another resolution crashed the build)."""
    m = pymupdf.Pixmap(doc, int(smask[1].split()[0]))
    return m if (m.width, m.height) == (pix.width, pix.height) else pymupdf.Pixmap(m, pix.width, pix.height)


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
    if smask[0] == 'xref': new = pymupdf.Pixmap(new, mask_for(doc, smask, new))   # keep its transparency
    doc[0].replace_image(xref, pixmap=new)
    return int(m.sum())


def offblue_mask(a):
    """Pixels in a non-blue hue (orange glow, green, red...) with some colour: s >= 0.15, v >= 0.15."""
    h, s, v = hsv(a)
    return (s >= 0.15) & (v >= 0.15) & ~((h >= 150) & (h <= 260))


def blue_images(doc, skip=()):
    """Decorative artwork images (not photos: _flat < 40) shown at >= 5 % of a page with >= 1 % of their pixels in a
    non-blue hue (user 2026-12-07: "only blue as the graphic colours"; evolving cover: an orange glow on a navy mosaic,
    5 % of the coloured pixels). Small images (logos, < 5 % of the page) and photos keep their colours. -> ["WxH"]"""
    out, photos = set(), set()
    for page in doc:
        area = page.rect.get_area()
        for im in page.get_images(full=True):
            x = im[0]; key = f'{im[2]}x{im[3]}'
            if key in skip or key in photos or im[2] < 200: continue
            try:
                if max((r.get_area() for r in page.get_image_rects(x)), default=0) < 0.05 * area: continue
                pix = pymupdf.Pixmap(doc, x)
            except Exception: continue
            if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            if pix.n - pix.alpha != 3: continue
            # settings go by WxH: a photo the size of a plain background (GlobalRapide p1 cover vs p4) keeps the key out
            if _flat(pix) >= 40 or is_photo(pix): photos.add(key); continue
            a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[::2, ::2, :3]
            m = offblue_mask(a)
            if m.mean() < 0.01: continue
            # photos keep their colours: their coloured areas have texture (voice-apis p1 teal T-shirt cut-out: median
            # neighbour step 10, p2/p8/p13/p21 photos 3-18; flat artwork: red rings, evolving glow 0)
            step = np.abs(np.diff(a.astype(np.int16).sum(2), axis=1))[m[:, 1:]]
            # and so do app screenshots (voice-apis p14 Swiggy phone: sharp text, 90th percentile step 154; artwork <= 6)
            # and photos of people that are mostly smooth and dark (reimagine 1915x882 hands with a phone: 7.7 % skin tones;
            # artwork <= 4.9 %: red rings' edges, evolving glow)
            h, s_, v = hsv(a)
            skin = (((h <= 45) | (h >= 345)) & (s_ >= 0.15) & (s_ < 0.6) & (v >= 0.25)).mean()
            if np.median(step) < 2 and np.percentile(step, 90) < 20 and skin < 0.06: out.add(key)
            else: photos.add(key)
    return sorted(out - photos)


# violet: blue-purple inside the blue band, reached only by naming it in blue_only (fraud one-pager 2026-12-09: #5D4D86 tile, hue 257)
HUES = {'red': [(345, 360), (0, 15)], 'orange': [(15, 45)], 'yellow': [(45, 70)], 'green': [(70, 150)], 'purple': [(260, 345)],
        'violet': [(245, 260)]}


def blue_pixels(doc, xref, keep=(), only=()):
    """Non-blue pixels -> the Cobalt hue, same saturation and brightness (texture and fades kept, as hue_shift).
    keep: boxes [fx0, fy0, fx1, fy1] as fractions of the picture that stay as they are (design.json "blue_keep": a
    third-party logo inside an illustration, boost p1 2026-12-08: the WhatsApp mark on the rocket keeps its green)."""
    pix = pymupdf.Pixmap(doc, xref)
    if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    if pix.n - pix.alpha != 3: return 0
    smask = doc.xref_get_key(xref, 'SMask')
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()
    m = offblue_mask(a)
    # only: colour families to change (design.json "blue_only": a purple overlay on an office photograph, juniper p1
    # 2026-12-09: the overlay turns blue, the photograph's wood and skin tones keep their colours)
    rng = [r for n in only for r in HUES.get(n, [])]
    if rng:   # named families replace the off-blue test (same pixels for every family outside the blue band)
        hue, s0, v0 = hsv(a); m = (s0 >= 0.15) & (v0 >= 0.15) & np.logical_or.reduce([(hue >= lo) & (hue < hi) for lo, hi in rng])
    for x0, y0, x1, y1 in keep: m[int(y0 * pix.height):int(y1 * pix.height), int(x0 * pix.width):int(x1 * pix.width)] = False
    if not m.any(): return 0
    _, s, v = hsv(a[m])
    # a bright, saturated red or pink keeps both when only its hue turns: an electric blue (#0055FF) no palette colour
    # is near (Burjeel p2 2026-12-08). A fully saturated pixel is at most as bright as Cobalt; a pale one may go to white
    v = np.minimum(v, 0.655 + (1 - s) * 0.345)
    hh = COBALT_HUE / 60; i = int(hh) % 6; f = hh - int(hh)
    p_, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    a[m] = np.stack([(v, t, p_), (q, v, p_), (p_, v, t), (p_, q, v), (t, p_, v), (v, p_, q)][i], axis=-1) * 255
    new = pymupdf.Pixmap(pymupdf.csRGB, pix.width, pix.height, a.tobytes(), False)
    if smask[0] == 'xref': new = pymupdf.Pixmap(new, mask_for(doc, smask, new))
    doc[0].replace_image(xref, pixmap=new)
    return int(m.sum())


def _page_bg_image(doc, page_no):
    """Return (xref, pix, float32 RGB array) for the largest image on 1-based page_no."""
    imgs = doc[page_no - 1].get_images(full=True)
    xref = max(imgs, key=lambda im: im[2] * im[3])[0]
    pix = pymupdf.Pixmap(doc, xref)
    if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].astype(np.float32)
    return xref, pix, a


def recolour_blue(doc, page_no, y0=0, hue=216.0):
    """Shift all hues below y0 on page_no's main image to blue `hue` (keeps saturation, brightness, and white)."""
    xref, pix, a = _page_bg_image(doc, page_no)
    sub = a[y0:] / 255.0
    mx, mn = sub.max(axis=2), sub.min(axis=2)
    s = np.where(mx > 1e-6, (mx - mn) / mx, 0.0)
    v = mx
    hh = hue / 60.0; ii = int(hh) % 6; ff = hh - int(hh)
    p_, q_, t_ = v * (1 - s), v * (1 - s * ff), v * (1 - s * (1 - ff))
    rgb = [(v, t_, p_), (q_, v, p_), (p_, v, t_), (p_, q_, v), (t_, p_, v), (v, p_, q_)][ii]
    a[y0:] = (np.stack(rgb, axis=-1) * 255.0).clip(0, 255)
    new = pymupdf.Pixmap(pymupdf.csRGB, pix.width, pix.height, a.astype(np.uint8).tobytes(), False)
    doc[0].replace_image(xref, pixmap=new)
    print(f'  p{page_no} recolour_blue y>={y0} -> hue {hue:.0f}')


def clean_bg_grid(doc, page_no, dark, light, lum_max=74.0, protect_box=None):
    """Replace dark off-palette/grid background on page_no's main image with a smooth dark->light gradient."""
    xref, pix, a = _page_bg_image(doc, page_no)
    H, W, _ = a.shape
    c0, c1 = (np.array(pymupdf.sRGB_to_rgb(int(h[1:], 16)), np.float32) for h in (dark, light))
    bg = c0 + (c1 - c0) * np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    alpha = ((lum - lum_max) / 26.0).clip(0.0, 1.0)[..., None]
    if protect_box:
        x0, y0, x1, y1 = protect_box
        yy, xx = np.ogrid[:H, :W]
        in_box = (xx >= x0) & (xx <= x1) & (yy >= y0) & (yy <= y1)
        alpha[in_box & ((a[..., 0] > a[..., 2] - 15) | (lum > 90))] = 1.0
    out = (bg * (1.0 - alpha) + a * alpha).clip(0, 255).astype(np.uint8)
    doc[0].replace_image(xref, pixmap=pymupdf.Pixmap(pymupdf.csRGB, W, H, out.tobytes(), False))
    if lum_max >= 255: doc.xref_set_key(xref, 'SMask', 'null')
    print(f'  p{page_no} clean_bg_grid {dark}->{light}')


def ps_eval(code, args):
    """Tiny PostScript calculator (PDF FunctionType 4): numbers, {procs}, stack/arith/compare ops, if/ifelse."""
    toks = re.findall(rb'\{|\}|[^\s{}]+', code)
    def parse(i):
        out = []
        while i < len(toks):
            t = toks[i]
            if t == b'{': sub, i = parse(i + 1); out.append(sub)
            elif t == b'}': return out, i + 1
            else: out.append(t); i += 1
        return out, i
    prog, _ = parse(0)
    prog = prog[0] if len(prog) == 1 and isinstance(prog[0], list) else prog
    st = list(args)
    def run(p):
        for t in p:
            if isinstance(t, list): st.append(t); continue
            try: st.append(float(t)); continue
            except ValueError: pass
            o = t.decode()
            if o == 'dup': st.append(st[-1])
            elif o == 'pop': st.pop()
            elif o == 'exch': st[-1], st[-2] = st[-2], st[-1]
            elif o == 'index': n = int(st.pop()); st.append(st[-1 - n])
            elif o == 'copy': n = int(st.pop()); st.extend(st[-n:] if n else [])
            elif o == 'roll':
                j = int(st.pop()); n = int(st.pop())
                if n: seg = st[-n:]; j %= n; st[-n:] = seg[-j:] + seg[:-j] if j else seg
            elif o in ('add', 'sub', 'mul', 'div', 'gt', 'lt', 'ge', 'le', 'eq', 'ne', 'max', 'min'):
                b, a = st.pop(), st.pop()
                st.append({'add': a + b, 'sub': a - b, 'mul': a * b, 'div': a / b if b else 0, 'gt': a > b, 'lt': a < b,
                           'ge': a >= b, 'le': a <= b, 'eq': a == b, 'ne': a != b, 'max': max(a, b), 'min': min(a, b)}[o])
            elif o == 'neg': st.append(-st.pop())
            elif o == 'abs': st.append(abs(st.pop()))
            elif o == 'cvr' or o == 'cvi': st.append(float(st.pop()) if o == 'cvr' else float(int(st.pop())))
            elif o == 'true': st.append(True)
            elif o == 'false': st.append(False)
            elif o == 'not': st.append(not st.pop())
            elif o == 'if':
                pr = st.pop(); c = st.pop()
                if c: run(pr)
            elif o == 'ifelse':
                p2 = st.pop(); p1 = st.pop(); c = st.pop(); run(p1 if c else p2)
            else: raise ValueError(f'PS op {o}')
    run(prog)
    return [float(v) for v in st]


def ps_ramps(doc, light, dark):
    """Colour gradients drawn by PostScript functions (FunctionType 4: Banca Widiba's purple bands, #4F439A -> #23143B,
    which the colour map cannot read) become the palette ramp: the lighter end -> light, the darker -> dark (decisions:
    dark bands Royal -> Cobalt). The function stays FunctionType 4, its code now a straight line between the new ends."""
    Y = (0.2126, 0.7152, 0.0722)
    hx = lambda h: [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    pal = {tuple(hx(h)) for h in ('#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF')}
    n = 0
    for x in range(1, doc.xref_length()):
        try: o = doc.xref_object(x, compressed=True)
        except Exception: continue
        if '/FunctionType 4' not in o or not doc.xref_is_stream(x): continue
        try: a, b = (ps_eval(doc.xref_stream(x), [t])[:3] for t in (0.0, 1.0))
        except Exception: continue
        if len(a) < 3 or len(b) < 3: continue   # an opacity/1-output function: not a colour
        if all(min(sum(abs(p - q) for p, q in zip(c, pc)) for pc in pal) < 0.03 for c in (a, b)): continue   # already palette
        la, lb = (sum(w * v for w, v in zip(Y, c)) for c in (a, b))
        c0, c1 = (hx(light), hx(dark)) if la >= lb else (hx(dark), hx(light))
        d = [q - p for p, q in zip(c0, c1)]
        code = (f'{{ dup {d[0]:.6f} mul {c0[0]:.6f} add exch dup {d[1]:.6f} mul {c0[1]:.6f} add exch '
                f'{d[2]:.6f} mul {c0[2]:.6f} add }}').encode()
        doc.update_stream(x, code); n += 1
    print(f'  PostScript colour ramps -> {light}..{dark}: {n}')


def ps_selftest():
    lin = b'{ dup -0.5 mul 1 add exch dup 0 mul 0.5 add exch 0.25 mul 0 add }'
    assert ps_eval(lin, [1.0]) == [0.5, 0.5, 0.25], ps_eval(lin, [1.0])
    assert ps_eval(b'{ 0 gt { 0 } { 1 } ifelse }', [0.3]) == [0.0]


def untint_mask(a):
    """0..1 weight of the teal background pattern: teal hue (185-207 deg), clearly saturated, brighter than the navy base
    but darker than white/Azure art (sbcaas 2026-12-08: squares lum 76-111, base 33, map dots and cards <= 71, cloud 130+)."""
    mx, mn = a.max(-1), a.min(-1); sat = (mx - mn) / np.maximum(mx, 1)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    hue = np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) % 360
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    return (((hue >= 185) & (hue <= 207) & (sat > 0.55)) * ((lum - 45) / 20).clip(0, 1) * ((125 - lum) / 10).clip(0, 1)).astype(np.float32)


def open_mask(w, r=2):
    """Morphological opening: thin features (divider lines, outlines) leave the mask, areas stay."""
    def roll(m, op):
        out = m.copy()
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1): out = op(out, np.roll(np.roll(m, dy, 0), dx, 1))
        return out
    return np.minimum(w, roll(roll(w, np.minimum), np.maximum))


def untint_bg(doc, page_no, keep=()):
    """The page picture's teal background pattern (mosaic squares) blends into its plain navy base (user 2026-12-08
    sbcaas: "the teal pattern is there"). Art in the same picture stays: brighter/darker than the pattern, thin lines
    (opening), keep boxes in page points (p2 cloud, p5 footer band). Icon pictures are not touched (their tiles are
    gradients of the same teal): an icon square that held the pattern is cut out by unmatte_pages."""
    page = doc[page_no - 1]
    xref0, pix, a = _page_bg_image(doc, page_no)
    Y = np.array([0.2126, 0.7152, 0.0722], np.float32)
    base = np.median(a[(a @ Y) < 40], axis=0) if ((a @ Y) < 40).any() else a.reshape(-1, 3).min(0)
    done = 0
    for im in page.get_images(full=True):
        x = im[0]; rr = page.get_image_rects(x)
        if not rr or x != xref0: continue   # icon tiles keep their own gradients: a teal square is cut out by unmatte_pages
        src = pymupdf.Pixmap(doc, x)
        if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
        H, W = src.height, src.width
        arr = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)
        rgb = arr[..., :3].astype(np.float32)
        w = open_mask(untint_mask(rgb))
        r = rr[0]
        for k in keep:   # page points -> this picture's pixels
            kb = pymupdf.Rect(k) & r
            if kb.is_empty: continue
            x0, x1 = int((kb.x0 - r.x0) / r.width * W), int((kb.x1 - r.x0) / r.width * W) + 1
            y0, y1 = int((kb.y0 - r.y0) / r.height * H), int((kb.y1 - r.y0) / r.height * H) + 1
            w[max(0, y0):y1, max(0, x0):x1] = 0
        if not (w > 0.5).any(): continue
        out = (rgb * (1 - w[..., None]) + base * w[..., None]).clip(0, 255).astype(np.uint8)
        pm = pymupdf.Pixmap(pymupdf.csRGB, W, H, out.tobytes(), False)
        if src.alpha: pm = pymupdf.Pixmap(pm, pymupdf.Pixmap(pymupdf.csGRAY, W, H, np.ascontiguousarray(arr[..., 3]).tobytes(), False))
        page.replace_image(x, pixmap=pm); done += 1
    print(f'  p{page_no} teal pattern untinted in {done} picture(s), keep boxes {len(keep)}')


def untint_selftest():
    a = np.array([[[31, 108, 147], [17, 34, 64], [64, 190, 255], [18, 41, 85], [255, 255, 255]]], np.float32)
    w = untint_mask(a)[0]
    assert w[0] > 0.9 and w[1] == 0 and w[2] == 0 and w[3] == 0 and w[4] == 0, w
    m = np.zeros((20, 20), np.float32); m[2:12, 2:12] = 1; m[15, :] = 1   # a square stays, a 1-px line leaves
    o = open_mask(m); assert o[7, 7] == 1 and o[15, 10] == 0, o


def degrid_tint(doc, page_no, sx, sy, xo, yo, dark, light):
    """Remove baked-in mosaic grid and tint dark-navy photo overlay onto dark->light while keeping logos/cloud/shield."""
    xref, pix, a = _page_bg_image(doc, page_no)
    H, W, _ = a.shape
    for yc in range(yo, H, sy):
        y0, y1 = max(0, yc - 3), min(H - 1, yc + 4)
        for y in range(y0 + 1, y1):
            t = (y - y0) / (y1 - y0)
            m = (a[y].max(axis=1) < 160)[:, None]
            a[y] = np.where(m, a[y0] * (1 - t) + a[y1] * t, a[y])
    ys = [0] + list(range(yo, H, sy)) + [H]
    xs = [0] + list(range(xo, W, sx)) + [W]
    ny, nx = len(ys) - 1, len(xs) - 1
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    dark_m = lum < 140
    dh = np.zeros((ny, nx - 1, 3), np.float32)
    for i in range(ny):
        y0, y1 = ys[i] + 10, ys[i + 1] - 10
        if y1 <= y0: continue
        for j in range(nx - 1):
            xb = xs[j + 1]
            m = dark_m[y0:y1, xb - 4] & dark_m[y0:y1, xb + 4]
            if m.sum() > 20:
                dh[i, j] = np.median(a[y0:y1, xb + 1:xb + 4][m] - a[y0:y1, xb - 4:xb - 1][m], axis=(0, 1))
    dv = np.zeros((ny - 1, nx, 3), np.float32)
    for i in range(ny - 1):
        yb = ys[i + 1]
        for j in range(nx):
            x0, x1 = xs[j] + 10, xs[j + 1] - 10
            if x1 <= x0: continue
            m = dark_m[yb - 4, x0:x1] & dark_m[yb + 4, x0:x1]
            if m.sum() > 20:
                dv[i, j] = np.median(a[yb + 1:yb + 4, x0:x1][:, m] - a[yb - 4:yb - 1, x0:x1][:, m], axis=(0, 1))
    off = np.zeros((ny, nx, 3), np.float32)
    for _ in range(80):
        nxt = off.copy()
        for i in range(ny):
            for j in range(nx):
                acc = np.zeros(3, np.float32); cnt = 0
                if j > 0: acc += off[i, j - 1] + dh[i, j - 1]; cnt += 1
                if j < nx - 1: acc += off[i, j + 1] - dh[i, j]; cnt += 1
                if i > 0: acc += off[i - 1, j] + dv[i - 1, j]; cnt += 1
                if i < ny - 1: acc += off[i + 1, j] - dv[i, j]; cnt += 1
                if cnt: nxt[i, j] = acc / cnt
        off = nxt - off.mean(axis=(0, 1), keepdims=True)
    mx = a.max(axis=2); mn = a.min(axis=2)
    sat = np.where(mx > 1, (mx - mn) / mx, 0)
    yy, xx = np.ogrid[:H, :W]
    art_zone = (yy < 140) | ((xx < 750) & (yy < 800))
    skip = art_zone & ((lum > 145) | ((a[..., 2] > 170) & (sat > 0.5)))
    for i in range(ny):
        for j in range(nx):
            m = ~skip[ys[i]:ys[i + 1], xs[j]:xs[j + 1]]
            a[ys[i]:ys[i + 1], xs[j]:xs[j + 1]][m] -= off[i, j]
    a = a.clip(0, 255)
    lum2 = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mx2, mn2 = a.max(axis=2), a.min(axis=2)
    sat2 = np.where(mx2 > 1, (mx2 - mn2) / mx2, 0)
    c0, c1 = (np.array(pymupdf.sRGB_to_rgb(int(h[1:], 16)), np.float32) for h in (dark, light))
    base = c0 + (c1 - c0) * (0.2 + 0.6 * (1 - np.linspace(0, 1, H, dtype=np.float32)[:, None, None]))
    tinted = (base + ((lum2 - 45.0) * 0.75)[..., None]).clip(0, 255)
    keep = np.where(art_zone, ((lum2 - 135.0) / 40.0).clip(0, 1) * (sat2 < 0.25), 0.0)
    keep[art_zone & (a[..., 2] > 165) & (sat2 > 0.45)] = 1.0
    out = (tinted * (1 - keep[..., None]) + a * keep[..., None]).clip(0, 255).astype(np.uint8)
    doc[0].replace_image(xref, pixmap=pymupdf.Pixmap(pymupdf.csRGB, W, H, out.tobytes(), False))
    print(f'  p{page_no} degrid_tint {dark}->{light}')


def replace_images(doc, items):
    """Replace an image matching WxH with a local image file: [[WxH, path], ...]."""
    for key, path in items:
        pix = pymupdf.Pixmap(path)
        if pix.colorspace and pix.colorspace.n != 3: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        for x in images_by_key(doc, key):
            doc[0].replace_image(x, pixmap=pix)
            print(f'  image {key} xref {x}: replaced with {path} ({pix.width}x{pix.height})')


def clean_footer_band(doc, items):
    """Clean a raster footer band WxH to dark->light gradient, keep rule rows, and shift icon/button pixels: [[page, WxH, dark, light, rule_y, src_box_px, dx_px, move_box_pt, dx_pt], ...]."""
    for pno, key, dark, light, rule_y, box, dx_px, mbox, dx_pt in items:
        c0, c1 = (np.array(pymupdf.sRGB_to_rgb(int(h[1:], 16)), np.float32) for h in (dark, light))
        for x in images_by_key(doc, key):
            pix = pymupdf.Pixmap(doc, x)
            a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()
            H, W, _ = a.shape
            bg = np.broadcast_to((c0 + (c1 - c0) * np.linspace(0, 1, H, dtype=np.float32)[:, None, None]).clip(0, 255).astype(np.uint8), (H, W, 3)).copy()
            x0, y0, x1, y1 = box
            patch = a[y0:y1, x0:x1].copy()
            # drop old dark-navy corners around rounded white tiles/buttons
            plum = patch.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            bg_patch = bg[y0:y1, x0 + dx_px:x1 + dx_px]
            dark_px = (plum < 50) & (patch[..., 2] < 100)
            dark_px[4:-4, 294:360] = False   # keep X social icon's dark tile intact for social_tiles
            patch[dark_px] = bg_patch[dark_px]
            rule = a[rule_y[0]:rule_y[1], 120:W - 120].copy() if rule_y else None
            a[:] = bg
            if rule is not None: a[rule_y[0]:rule_y[1], 120:W - 120] = rule
            a[y0:y1, x0 + dx_px:x1 + dx_px] = patch
            doc[0].replace_image(x, pixmap=pymupdf.Pixmap(pymupdf.csRGB, W, H, a.tobytes(), False))
            print(f'  image {key} xref {x}: cleaned band {dark}->{light}, shifted box by dx={dx_px}px')
        if mbox and dx_pt:
            page = doc[pno - 1]; mr = pymupdf.Rect(mbox)
            spans = [(pymupdf.Point(s['origin']), s['text'], s['size'], 'bold' in s['font'].lower())
                     for b in page.get_text('dict')['blocks'] if 'lines' in b and pymupdf.Rect(b['bbox']).intersects(mr)
                     for l in b['lines'] for s in l['spans'] if s['text'].strip()]
            moved_links = []
            for l in list(page.get_links()):
                if l.get('uri') and l['from'].intersects(mr):
                    moved_links.append((l['from'] + (dx_pt, 0, dx_pt, 0), l['uri']))
                    page.delete_link(l)
            page.add_redact_annot(mr, fill=False)
            redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            for org, txt, sz, bld in spans:
                page.insert_text((org.x + dx_pt, org.y), txt, fontsize=sz,
                                 fontname='TrebucBd' if bld else 'Trebuc',
                                 fontfile='C:/Windows/Fonts/trebucbd.ttf' if bld else 'C:/Windows/Fonts/trebuc.ttf',
                                 color=(1, 1, 1))
            for nr, uri in moved_links:
                page.insert_link({'kind': pymupdf.LINK_URI, 'from': nr, 'uri': uri})
                if 'contact' in uri.lower() and nr.y0 > 500:
                    d_tmp = pymupdf.open(); p_tmp = d_tmp.new_page(width=nr.width, height=nr.height)
                    p_tmp.draw_rect(p_tmp.rect, color=None, fill=(1, 1, 1), radius=3 / min(nr.width, nr.height))
                    tw = pymupdf.Font(fontfile='C:/Windows/Fonts/trebucbd.ttf').text_length('Contact us', 8.5)
                    p_tmp.insert_text(((nr.width - tw) / 2, nr.height / 2 + 3.0), 'Contact us',
                                      fontsize=8.5, fontname='TrebucBd', fontfile='C:/Windows/Fonts/trebucbd.ttf',
                                      color=(0, 48 / 255, 128 / 255))
                    page.insert_image(nr, pixmap=p_tmp.get_pixmap(dpi=288, alpha=True))


def band_images(doc):
    """Decorative band images in off-palette colours (loti p2-p5 footer: a 1330x103 navy-to-orange strip): ["WxH"].
    A band = a wide strip (>= 5:1), mostly saturated colour, with >= 20 % of it outside the teal-to-blue family (150-245 deg; teal is hue_shift's job).
    Photos are never strips of flat saturated colour, so they are not picked.
    Proposed as gradient_images (brightness mapped onto Royal..Azure: texture and fade kept, palette colours only).
    shortcut: strips only; a square off-palette illustration still needs the advisor or a T2 rebuild."""
    out = []
    # a band runs across its page: a strip drawn under half the page width is a wordmark logo, which keeps its colours
    # (elevating p13 2026-12-08: the 800x151 "City Union Bank" logo, 231 pt wide, was mapped onto the blue ramp)
    drawn = {}
    for p in doc:
        for i in p.get_image_info(xrefs=True):
            drawn[i['xref']] = max(drawn.get(i['xref'], 0), (i['bbox'][2] - i['bbox'][0]) / p.rect.width)
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Image' or drawn.get(x, 1) < 0.5: continue
        try: pix = pymupdf.Pixmap(doc, x)
        except Exception: continue
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.n - pix.alpha != 3 or pix.width < 5 * pix.height or pix.width < 300: continue
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[::2, ::2, :3]
        h, s, v = hsv(a); col = (s > 0.25) & (v > 0.2)
        if col.mean() >= 0.5 and (col & ~((h >= 150) & (h <= 245))).sum() >= 0.2 * col.sum():   # teal: hue_shift's job
            out.append(f'{pix.width}x{pix.height}')
    return sorted(set(out))


def _aligned(a):
    """(share of the edges that lie on the busiest rows/columns, edge density) of a grey array: ~1 for blocky tiles."""
    a = a.astype(np.int16); dx = np.abs(np.diff(a, axis=1)) > 8; dy = np.abs(np.diff(a, axis=0)) > 8
    n = int(dx.sum() + dy.sum()); k = max(8, min(a.shape) // 40)
    if n < 50: return 0.0, 0.0
    return float((np.sort(dx.sum(0))[::-1][:k].sum() + np.sort(dy.sum(1))[::-1][:k].sum()) / n), n / a.size


def is_photo(pix):
    """Distinct colours on a 160 px copy >= 50 (2026-12-07 batch: photos of people 51-136, artwork and logos <= 47).
    _flat counts at full size, so a big smooth photo scored like flat artwork (Burjeel cover 6, GlobalRapide cover 4)."""
    if pix.alpha: pix = pymupdf.Pixmap(pix, 0)
    sc = 160 / max(pix.width, pix.height)
    if sc < 1: pix = pymupdf.Pixmap(pix, max(1, round(pix.width * sc)), max(1, round(pix.height * sc)))
    q = (np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3] >> 3).reshape(-1, 3).astype(np.int32)
    return len(np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2])) * 1000 / len(q) >= 50


def _flat(pix):
    """Distinct colours per 1000 px (photo ~234, flat artwork 0-78; see teal_images)."""
    c = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[::2, ::2, :3]
    q = (c >> 3).reshape(-1, 3).astype(np.int32)
    return len(np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2])) * 1000 / max(1, len(q))


GTOK = re.compile(rb'(/[\w.+-]+)\s+(gs|SCN|scn|cs|CS)\b|([-\d.]+)\s+w\b|(?<![\w/*.])(q|Q|BT|ET|re|m|l|c|v|y|h|f\*?|F|B\*?|b\*?|S|s|n|sh|Do|rg|RG|k|K|g|G|sc|SC)(?![\w*])')


def gs_translucent(doc, page, name):
    """An ExtGState that fades what it paints (ca/CA < 1 or a soft mask)."""
    t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState/' + name)
    ob = doc.xref_object(int(v.split()[0])) if t == 'xref' else v
    a = [float(x) for x in re.findall(r'/(?:ca|CA)\s+([\d.]+)', ob or '')]
    return bool((a and min(a) < 0.99) or re.search(r'/SMask\s+\d+\s+0\s+R', ob or ''))


def grid_paths(doc, page, data=None):
    """Vector grid / mosaic layers (user 2026-12-07: "a lot of grid pattern in the background ... separate elements,
    I was easily able to remove them"): a run of >= 5 path paints in a row, each drawn with a pattern colour or a
    translucent ExtGState, straight lines / rectangles only, outside text, same paint kind (all strokes of one width,
    or all fills). Returns [[paint index, ...]] per run (index = n-th path paint in the page stream).
    PyMuPDF get_drawings skips pattern-coloured paths, so these never showed up as drawings (vayu-edge-brief p2:
    14 72-pt pattern strokes, each its own layer). shortcut: opaque flat-colour line grids are not caught (tables use
    those); add them when a source needs it."""
    data = data if data is not None else doc.xref_stream(page_stream(doc, page))
    st, cur = [], dict(pat=False, gs=False, w=1.0)
    path, intext, k, cands = set(), False, -1, []
    for m in GTOK.finditer(data):
        name, op2, wv, op = m.group(1), m.group(2), m.group(3), m.group(4)
        if op2 in (b'SCN', b'scn'): cur['pat'] = True
        elif op2 == b'gs': cur['gs'] = gs_translucent(doc, page, name.decode()[1:])
        elif wv: cur['w'] = float(wv)
        elif op == b'q': st.append(dict(cur))
        elif op == b'Q': cur = st.pop() if st else cur
        elif op in (b'BT', b'ET'): intext = op == b'BT'
        elif op in (b'rg', b'RG', b'k', b'K', b'g', b'G', b'sc', b'SC'): cur['pat'] = False
        elif op in (b're', b'm', b'l', b'c', b'v', b'y', b'h'): path.add(op)
        elif op in (b'f', b'f*', b'F', b'B', b'B*', b'b', b'b*', b'S', b's', b'sh', b'n'):
            if op not in (b'n', b'sh'):
                k += 1
                ok = (cur['pat'] or cur['gs']) and not intext and path and not path & {b'c', b'v', b'y'}
                cands.append((k, ok, op in (b'S', b's'), round(cur['w'], 1)))
            path = set()
    runs, run = [], []
    for c in cands + [(None, False, None, None)]:
        if c[1] and (not run or (c[2], c[3] if c[2] else 0) == (run[-1][2], run[-1][3] if run[-1][2] else 0)): run.append(c); continue
        if len(run) >= 5: runs.append([x[0] for x in run])
        run = [c] if c[1] else []
    return runs


def unpaint(data, idx):
    """Path paints number idx (as grid_paths counts them) -> 'n': the path is built but never painted."""
    out, last, k = [], 0, -1
    for m in GTOK.finditer(data):
        op = m.group(4)
        if op in (b'f', b'f*', b'F', b'B', b'B*', b'b', b'b*', b'S', b's'):
            k += 1
            if k in idx: out.append(data[last:m.start()] + b'n'); last = m.end()
    return b''.join(out) + data[last:]


def grid_path_pages(doc, min_area=0.03):   # 3 %: a header band of tiles (pricing list p1 header: 5.7 %)
    """[[page, [path index, ...]]]: the grid layers to unpaint. Each path is tested alone by rendering: a tile changes
    0.3-40 % of the page (ushering p1: a whole-page glow and the bars of a small chart icon were in the run too and are
    kept); the tiles left must still be >= 5 and together change >= min_area of the page."""
    out = []
    for page in doc:
        xref = page_stream(doc, page); data = doc.xref_stream(xref)
        runs = grid_paths(doc, page, data)
        if not runs: continue
        a = render(page, 36); keep = []
        def changed(idx):
            doc.update_stream(xref, unpaint(data, idx)); m = np.abs(a - render(page, 36)).max(axis=2) > 12; doc.update_stream(xref, data)
            if not m.any(): return 0.0
            ys, xs = np.nonzero(m); return (np.ptp(ys) + 1) * (np.ptp(xs) + 1) / m.size
        for r in runs:
            tiles = [i for i in r if 0.003 <= changed({i}) <= 0.4]
            if len(tiles) >= 5: keep += tiles
        if keep:
            doc.update_stream(xref, unpaint(data, set(keep))); m = np.abs(a - render(page, 36)).max(axis=2) > 12; doc.update_stream(xref, data)
            if m.mean() >= min_area: out.append([page.number + 1, keep])
    return out


def grid_images(doc):
    """["WxH"] for remove_images: translucent square-grid / pixel-block textures (user 2026-12-04 "we are not using grid
    backgrounds", 2026-12-05 networking p1 mosaic over the photo). A grid = a flat-colour image whose soft mask is
    translucent nearly everywhere with block edges on a few rows/columns. Measured on every 2026-12 source: the 8 grids
    0.94-1.0 aligned, 0.99+ translucent, 0.003-0.01 edge density; photo cut-outs ~0 translucent. A smaller flat
    translucent piece on top of a grid is part of it (networking fzImg1: blocks in its colours, a soft-faded mask).
    Vector grids drawn as separate path layers: grid_path_pages (user 2026-12-07)."""
    grids, rest = {}, {}
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Image' or doc.xref_get_key(x, 'SMask')[0] != 'xref': continue
        try:
            pix = pymupdf.Pixmap(doc, x); m = pymupdf.Pixmap(doc, int(doc.xref_get_key(x, 'SMask')[1].split()[0]))
        except Exception: continue
        if pix.width * pix.height < 40000 or m.n != 1: continue
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        if pix.n - pix.alpha != 3: continue
        a = np.frombuffer(m.samples, np.uint8).reshape(m.height, m.width)
        part, flat = float(((a > 0) & (a < 255)).mean()), _flat(pix)
        al, dens = _aligned(a)
        key = f'{pix.width}x{pix.height}'
        if part >= 0.7 and al >= 0.9 and 0.003 <= dens <= 0.02 and flat < 5: grids[x] = key
        elif part >= 0.9 and flat < 5: rest[x] = key
    if not grids: return []
    out = set(grids.values())
    px = lambda k: int(k.split('x')[0]) * int(k.split('x')[1])
    def reach(owner, seen):   # image xrefs a page or form can draw (its XObject tree)
        for v in re.findall(r'(\d+) 0 R', doc.xref_get_key(owner, 'Resources/XObject')[1] or ''):
            k = int(v)
            if k in seen: continue
            seen.add(k)
            if doc.xref_get_key(k, 'Subtype')[1] == '/Form': reach(k, seen)
        return seen
    for page in doc:
        info = {i['xref']: pymupdf.Rect(i['bbox']) for i in page.get_image_info(xrefs=True) if i.get('xref')}
        drawn = reach(page.xref, set())
        boxes = [r for x, r in info.items() if x in grids]
        # compute p1: the grid sits in a transparency-group form that get_image_info skips (no box): same page is enough
        blind = any(x in drawn and x not in info for x in grids)
        for x, key in rest.items():
            r = info.get(x)
            # a piece is small beside its grid (590x281 = 3 % of 3141x1767); a background picture (4400x2475) is not one
            if px(key) >= 0.1 * min(px(g) for g in grids.values()): continue
            if r and (blind or any((r & b).get_area() > 0.5 * r.get_area() for b in boxes)): out.add(key)
    return sorted(out)


BLEND_TOK = re.compile(rb'(?<![\w/])(q|Q|Tj|TJ|f\*?|F|S|s|B\*?|b\*?|EI)(?![\w*])|/([^\s/\[\]()<>{}%]+)\s+(gs|Do|sh)\b')


def blended_photos(doc):
    """[(owner xref, stream xref, (start, end) of "/Name Do", image xrefs)]: photos painted with a non-Normal blend mode
    (Overlay, Multiply...) take their colour from the gradient under them: a blue duotone, and new colours once that
    gradient is recoloured (user 2026-12-05, Bajaj p1/p2: "random blue overlay, blend modes were off"; their fix shows
    each photo in its own colours). A photo is >= 300 px a side and not a wide strip: decorative banners (>= 4:1,
    Bajaj footers 3507x777) get their blue from the blend and keep it (the user's fix kept them bright blue)."""
    out = []
    def res(owner, kind, name):
        t, v = doc.xref_get_key(owner, f'Resources/{kind}/{name}')
        return int(v.split()[0]) if t == 'xref' else None
    def photo(i):
        w, h = (int(doc.xref_get_key(i, k)[1]) for k in ('Width', 'Height'))
        # a soft-masked image is cut-out artwork (Ushering 2026-12-07: Multiply shadows under isometric cubes turned into
        # pale glows when drawn Normal); the Bajaj/pitti photos have no SMask
        if not (min(w, h) >= 300 and max(w, h) < 4 * min(w, h) and doc.xref_get_key(i, 'SMask')[0] == 'null'): return False
        # a blended mosaic texture is not a photo (Burjeel p5 2026-12-07: drawn Normal it hid the earth photo and legal line)
        try: pix = pymupdf.Pixmap(doc, i)
        except Exception: return True
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        return pix.n - pix.alpha != 3 or is_photo(pix)
    def images_in(fx, depth=0):
        if doc.xref_get_key(fx, 'Subtype')[1] == '/Image': return {fx}
        got = set()
        for name in re.findall(r'/([^\s/<>\[\]]+)\s+\d+ 0 R', doc.xref_get_key(fx, 'Resources/XObject')[1] or '') if depth < 4 else []:
            k = res(fx, 'XObject', name)
            if k: got |= images_in(k, depth + 1)
        return got
    def bm(owner, gs):
        m = re.search(r'/BM\s*/(\w+)', doc.xref_object(gs)) if gs else None
        return m.group(1) if m else None
    def walk(owner, streams, seen, depth=0):
        cur, stack = None, []
        for sx in streams:
            for m in BLEND_TOK.finditer(doc.xref_stream(sx) or b''):
                op = m.group(1) or m.group(3)
                if op == b'q': stack.append(cur)
                elif op == b'Q': cur = stack.pop() if stack else None
                elif op == b'gs':
                    g = res(owner, 'ExtGState', m.group(2).decode())
                    if g and bm(owner, g): cur = bm(owner, g)
                elif op == b'Do':
                    x = res(owner, 'XObject', m.group(2).decode())
                    if not x: continue
                    pics = {i for i in images_in(x) if photo(i)}
                    if cur not in (None, 'Normal', 'Compatible') and pics: out.append((owner, sx, m.span(), pics))
                    elif not pics and doc.xref_get_key(x, 'Subtype')[1] == '/Form' and x not in seen and depth < 4:
                        seen.add(x); walk(x, [x], seen, depth + 1)
    for page in doc: walk(page.xref, page.get_contents(), set())
    return out


def unblend_photos(doc):
    draws = blended_photos(doc)
    if not draws: return
    gs = doc.get_new_xref(); doc.update_object(gs, '<< /Type /ExtGState /BM /Normal >>')
    for owner in {o for o, *_ in draws}:
        t, v = doc.xref_get_key(owner, 'Resources/ExtGState')
        host = int(v.split()[0]) if t == 'xref' else owner   # shared ExtGState dict: add the name there
        doc.xref_set_key(host, 'PhotoNormal' if t == 'xref' else 'Resources/ExtGState/PhotoNormal', f'{gs} 0 R')
    by = {}
    for owner, sx, span, pics in draws: by.setdefault(sx, []).append(span)
    for sx, spans in by.items():
        data = doc.xref_stream(sx)
        for a, b in sorted(spans, reverse=True):   # the draw alone, in its own state: q ... Q restores the blend after it
            data = data[:a] + b' q /PhotoNormal gs ' + data[a:b] + b' Q' + data[b:]
        doc.update_stream(sx, data)
    print(f'  {len(draws)} blended photo draw(s) -> Normal (photo in its own colours)')


def cta_moves(doc):
    """[[page, box, dx, 0]] for `move`: under a left-aligned paragraph, the bullet list and the button line up with the
    paragraph's left edge (user 2026-12-04 Bajaj p6 "align the paragraph and CTA to left"; 2026-12-05 pitti p5 "paragraph,
    pointer and button not aligned": source bullets 5.6 pt in, button centred in the column). A button = a link holding a
    filled shape and one short text line; only a button that starts right of the paragraph edge, with that paragraph
    within 150 pt above it, is moved. shortcut: one text column above the button; side-by-side buttons are left alone."""
    out = []
    for page in doc:
        lines = [(pymupdf.Rect(l['bbox']), ''.join(sp['text'] for sp in l['spans']).strip())
                 for b in page.get_text('dict')['blocks'] for l in b.get('lines', [])]
        lines = [(r, t) for r, t in lines if t]
        shapes = [g['rect'] for g in page.get_drawings() if g.get('fill') and 60 <= g['rect'].width <= 220 and 14 <= g['rect'].height <= 40]
        btns = []
        for l in page.get_links():
            lr = pymupdf.Rect(l['from'])
            face = [r for r in shapes if (r & lr).get_area() > 0.8 * r.get_area()]
            label = [r for r, t in lines if r in lr + (-2, -2, 2, 2) and len(t) <= 30]
            # a button in a row with other links (footer: CONTACT US | social icons) is laid out with that row: left alone
            # (GlobalRapide Teams p2 2026-12-07: moved alone, it left its shadow behind and broke the centred row)
            row = any(abs((o.y0 + o.y1) / 2 - (lr.y0 + lr.y1) / 2) < 8 and 0 < o.x0 - lr.x1 < 150
                      for o in (pymupdf.Rect(k['from']) for k in page.get_links()))
            if len(face) >= 1 and len(label) == 1 and not row: btns.append((lr | face[0], face[0]))
        for box, face in btns:
            if any(o is not box and abs(o.y0 - box.y0) < 10 for o, _ in btns): continue   # a row of buttons
            above = [(r, t) for r, t in lines if box.y0 - 150 <= r.y1 <= box.y0 + 1 and r.x0 < face.x0 and r.x1 > face.x0 - 80]
            para = [r for r, t in above if not t.startswith(('•', '•', '-', '–'))]
            bul = [r for r, t in above if t.startswith(('•', '•'))]
            xs = sorted(round(r.x0 * 2) / 2 for r in para)
            if len(xs) < 2: continue
            # the paragraph edge: the leftmost x that at least two lines share (continuation lines of bullets sit right of it)
            P = next((x for x in xs if xs.count(x) >= 2), None)
            if P is None or not (2 < face.x0 - P < 200): continue
            if bul and 1 < min(r.x0 for r in bul) - P <= 12:
                bx = min(r.x0 for r in bul)
                rows = [r for r, t in above if r.y0 >= min(b.y0 for b in bul) - 1 and r.x0 >= bx - 1]
                u = pymupdf.Rect(rows[0])
                for r in rows[1:]: u |= r
                out.append([page.number + 1, [round(v, 1) for v in u + (-1.5, -1.5, 1.5, 1.5)], round(P - bx, 1), 0])
            out.append([page.number + 1, [round(v, 1) for v in box + (-2, -2, 2, 2)], round(P - face.x0, 1), 0])
    return out


def propose(src):
    """Starting design.json for the advisor (D2 washes, light panels -> white cards; rules/decisions.md palette):
    a form/shading that only tints the page a little ("wash": >= 20 % of the page, light, makes it darker) -> remove;
    a smaller light panel (0.5-20 % of the page) -> card. Images only when near-white and >= half the page (texture)."""
    doc = pymupdf.open(src); out, cards, frames = {'remove': [], 'card': [], 'paper': [], 'flatten': [], 'icon_tiles': []}, [], []
    # blended photos are photos: drawn Normal, and never hue-shifted, ramped or blended (user 2026-12-05)
    draws = blended_photos(doc)
    pk = {f"{doc.xref_get_key(x, 'Width')[1]}x{doc.xref_get_key(x, 'Height')[1]}" for *_, pics in draws for x in pics}
    out['unblend_photos'] = bool(draws)
    out['move'] = cta_moves(doc)   # bullets and button onto the paragraph's left edge (user 2026-12-04/05)
    out['remove_images'] = grid_images(doc)   # translucent grid / pixel-block textures (user 2026-12-04/05)
    out['grid_paths'] = grid_path_pages(doc)   # vector grid / mosaic layers: unpainted (user 2026-12-07)
    out['hue_shift'] = [k for k in teal_images(doc) if k not in pk]
    # off-palette decorative bands -> the Royal..Azure ramp (gradient_images, applied by gradient_map)
    out['gradient_images'] = {k: ['#003080', '#00AAFF'] for k in band_images(doc) if k not in pk}
    out['blue_images'] = blue_images(doc, set(pk) | set(out['hue_shift']) | set(out['gradient_images']))   # non-blue artwork pictures (user 2026-12-07)
    out['warm_gradients'] = ['#003080', '#144CA7']   # non-blue gradient stops -> Royal..Cobalt by lightness (enhancing p4: Azure end left white text at 4.3:1) (user 2026-12-07: graphics are blue only)
    cm_ = pathlib.Path(src).parent / 'colour-map.json'   # beside vN-text.pdf in 02-inplace
    out['blend_images'] = [k for k in mismatched_images(doc, json.loads(cm_.read_text(encoding='utf-8')) if cm_.exists() else None) if k not in pk]   # navy pictures on a recoloured page: no hard steps (user 2026-12-04)
    out['drop_shadows'] = shadow_forms(doc)   # soft-mask drop shadows: grey boxes in browser viewers (user 2026-12-04)
    # D1: every social icon -> the standard tile (white on a dark band, Royal on light); social_tiles handles both, and
    # pixels of a flat page picture too (interglobe 2026-12-07: white_buttons lost the X, its dark tile ~ the band)
    out['social_tiles'] = social_areas(doc)
    out['white_buttons'] = [a for a in button_areas(doc) if a not in out['social_tiles']]   # contact buttons on a dark band
    for page in doc:
        xref = page_stream(doc, page); data = doc.xref_stream(xref); area = page.rect.get_area()
        forms = page_forms(doc, page)
        texts = [pymupdf.Rect(l['bbox']) for b in page.get_text('dict')['blocks'] for l in b.get('lines', [])
                 if ''.join(s['text'] for s in l['spans']).strip()]
        pics = [r for x in page.get_images(full=True) for r in page.get_image_rects(x[0])]
        mm = ops(data); tiles = mosaic_tiles(page, mm)
        for i, m in enumerate(mm):
            if i in tiles: continue
            img = m.group(1).startswith(b'Im')
            bbox, lw, lo = effect(doc, page.number, xref, data, i)
            if bbox is None: continue
            # an icon tile: a small form that is only a drop shadow plus its pale face (the icon is drawn after it).
            # The user wants no boxes behind icons (2026-12-05, Bajaj p4/p5, pitti p4: "grey boxes behind the logos"):
            # the whole tile goes; bigger panels only lose the shadow (drop_shadows)
            if [page.number + 1, m.group(1).decode()] in out['drop_shadows'] and max(bbox.width, bbox.height) < 80                     and not re.search(rb'\b(Do|BT|sh)\b', SHADOW.sub(b'', doc.xref_stream(forms[m.group(1)]), count=1)):
                out['remove'].append([page.number + 1, i]); out['icon_tiles'].append([page.number + 1, i]); continue
            share = bbox.get_area() / area
            if img and share >= 0.5 and 230 <= lw < 252 and lo < lw - 2:
                # the page's paper is a pale patterned image (secure-ai p2: teal squares); removing it would bare what
                # it hides, so it becomes plain white instead
                out['paper'].append([page.number + 1, i]); continue
            under = sum((bbox & t).get_area() for t in texts if bbox.intersects(t)) / max(bbox.get_area(), 1)
            if m.group(2) == b'sh' and share < 0.002 and under > 0.8:
                # a gradient painted through one letter's outline, over the same live letter (revenue-cycle / instacc p4
                # KPI figures 2026-12-09): font_swap re-sets the text in Trebuchet and the Gotham-shaped gradient stayed
                # beside it, a ghost "100%". The live text carries the figure; the gradient twin goes
                out['remove'].append([page.number + 1, i]); continue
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
                if panel(page, bbox): cards.append((page.number + 1, i, bbox))
                continue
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
                elif panel(page, bbox): cards.append((page.number + 1, i, bbox))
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


def unpaint_line(doc, page, x0, y, tol=0.3):
    """Leave a thin stroked line unpainted (S -> n) where the page stream draws it as "q 1 0 0 1 x y cm ... S" starting
    at (x0, y) in page space: a zero-height path that redaction does not count as covered (underlines, header rules)."""
    H = page.mediabox.height
    for cx in page.get_contents():
        c = doc.xref_stream(cx)
        hit = next((m for m in re.finditer(rb'q\s+1 0 0 1 (-?[\d.]+) (-?[\d.]+) cm([^Q]{0,120}?)\sS(?![A-Za-z])', c)
                    if abs(float(m[1]) - x0) < tol and abs(float(m[2]) - (H - y)) < tol), None)
        if hit: doc.update_stream(cx, c[:hit.end() - 1] + b'n' + c[hit.end():]); return True
    return False


def realign_underlines(doc, src):
    """Link underlines are paths of their own: when the text moves (rename, font swap) they stay at the source position
    (vayu-edge-brief p8 2026-12-07: under "cli|ck here or c"). Each source underline (a thin line matching one span's
    width, just under it) is redrawn under the same text in the output, in its output colour; its link area follows."""
    for sp, op in zip(src, doc):
        spans = [s for b in sp.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip()]
        out = [s for b in op.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip()]
        todo = []

        def tight(pg, s):   # the words' own extent: a span's box also holds its trailing space
            t = pg.search_for(s['text'].strip(), clip=pymupdf.Rect(s['bbox']) + (-1, -1, 1, 1))
            return dict(s, bbox=(t[0].x0, s['bbox'][1], t[-1].x1, s['bbox'][3])) if t else s
        drawn = sp.get_drawings()
        cover = [e for e in drawn if 'f' in e['type'] and (e.get('fill_opacity') or 0) >= 0.99 and e['rect'].height > 4
                 and len(e['items']) == 1]   # one solid box; a card frame is two boxes with a hole
        for d in drawn:
            r = d['rect']
            # an old footer link hidden under a later fill (cdn-datasheet p2 2026-12-15): its underline came back under the CTA
            if any(e['seqno'] > d['seqno'] and e['rect'].x0 <= r.x0 and e['rect'].x1 >= r.x1 and e['rect'].y0 < r.y0 and e['rect'].y1 > r.y1 for e in cover): continue
            # a stroked line, or a thin filled bar (Word exports: whatsapp-buttons p5, maximise p9 2026-12-08)
            bar = d['type'] == 'f' and len(d['items']) == 1 and d['items'][0][0] == 're'
            if not (d['type'] == 's' or bar) or r.height > (1.2 if bar else 1) or r.width < 8 or len(d['items']) > 3: continue
            s = next((t for t in (tight(sp, s) for s in spans if s['origin'][1] - 1 <= r.y0 <= s['bbox'][3] + 3 and abs(s['bbox'][0] - r.x0) < 1.5)
                      if abs(t['bbox'][2] - r.x1) < 1.5), None)
            if not s: continue
            now = next((e for e in op.get_drawings() if e['type'] == d['type'] and abs(e['rect'].y0 - r.y0) < 0.3
                        and abs(e['rect'].x0 - r.x0) < 0.3 and abs(e['rect'].x1 - r.x1) < 0.3), None)
            if not now: continue
            col = now['fill'] if bar else now['color']
            # the same words in the output, nearest the old place
            o = min((o for o in out if o['text'].strip() == s['text'].strip()), default=None,
                    key=lambda o: abs(o['origin'][1] - s['origin'][1]) + abs(o['bbox'][0] - s['bbox'][0]))
            if o is not None and abs(o['origin'][1] - s['origin'][1]) <= 40: os_ = [tight(op, o)]
            else:
                # renamed link text: the words no longer match. The output's text in the underline's colour, from the
                # old line down to two lines below, is the link (whatsapp-buttons p5 "Communications Kaleyra.")
                ci = sum(round(c * 255) << sh for c, sh in zip(col, (16, 8, 0)))
                os_ = [tight(op, o) for o in out if o['color'] == ci and -2 <= o['origin'][1] - s['origin'][1] <= 2.6 * s['size']
                       and o['bbox'][2] > r.x0 - 2]
            first = True
            for o in os_:
                if abs(o['bbox'][0] - r.x0) < 0.5 and abs(o['bbox'][2] - r.x1) < 0.5 and abs(o['origin'][1] - s['origin'][1]) < 0.5: continue
                y = o['origin'][1] + (r.y0 - s['origin'][1])
                # (old line: removed once, link area: follows the first piece, new line, colour, bar height or None, stroke width)
                todo.append((pymupdf.Rect(r.x0, r.y0 - 0.4, r.x1, r.y1 + 0.4) if first else None, (o['bbox'][0], y, o['bbox'][2]), col,
                             r.height if bar else None, now.get('width') or 0.5, pymupdf.Rect(s['bbox']) if first else None, pymupdf.Rect(o['bbox'])))
                first = False
        if not todo: continue
        # the old line: its path is left unpainted (S -> n) where the stream draws it at that spot ("q 1 0 0 1 x y cm ... S",
        # a zero-height closed path that redaction does not count as covered); otherwise redaction removes it
        H = op.mediabox.height
        left = [old for old, _, _, bar, *_ in todo if old and (bar or not unpaint_line(doc, op, old.x0, (old.y0 + old.y1) / 2))]
        for old in left: op.add_redact_annot(old, fill=False)
        if left: redact_keep_links(op, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                                   text=pymupdf.PDF_REDACT_TEXT_NONE)
        for old, (x0, y, x1), col, bar, w, sb, ob in todo:
            if bar: op.draw_rect(pymupdf.Rect(x0, y, x1, y + bar), color=None, fill=col, width=0)
            else: op.draw_line((x0, y), (x1, y), color=col, width=w)
            # the link area over the old words moves with them: the annotation's /Rect is set directly (links re-inserted
            # by an earlier redaction have no xref in get_links(), and update_link failed: "bad xref" 2026-12-07)
            for ax, kind, _ in op.annot_xrefs() if sb else ():
                if kind != pymupdf.PDF_ANNOT_LINK: continue
                v = [float(t) for t in doc.xref_get_key(ax, 'Rect')[1].strip('[] ').split()]
                if len(v) != 4: continue
                r = pymupdf.Rect(v[0], H - v[3], v[2], H - v[1])   # PDF space -> page space
                if (r & sb).get_area() > 0.5 * sb.get_area():
                    n = pymupdf.Rect(ob.x0, r.y0 + ob.y0 - sb.y0, ob.x1, r.y1 + ob.y1 - sb.y1)
                    doc.xref_set_key(ax, 'Rect', f'[{n.x0:.2f} {H - n.y1:.2f} {n.x1:.2f} {H - n.y0:.2f}]')
            print(f'  p{op.number + 1} underline moved to {round(x0, 1)}-{round(x1, 1)}')


def logo_band(doc, src, cfg):
    """User 2026-12-07 (vayu-edge-brief: "all pages need logo band in top"): the cover's TATA COMMUNICATIONS wordmark
    (top left) and TATA symbol (top right) on every other page, at the cover's positions, redrawn from the source's
    paths: white where the band is dark, the source's wordmark blue where it is light. The page's own header (small
    wordmark top right, thin rule) is removed first, never painted over.
      {"from": 1, "logos": [[x0,y0,x1,y1], ...], "remove": [[x0,y0,x1,y1], ...], "blue": "#3C85C6"}
    "src": a PDF under the project (reference/tata-logo-band.pdf: the two logos at the cover positions) when the
    source has no cover with both logos (pricing list 2026-12-07: one page, small wordmark only); then every page gets it."""
    if cfg.get('src'): src = pymupdf.open(str(pathlib.Path(__file__).resolve().parents[2] / cfg['src']))
    sp = src[cfg.get('from', 1) - 1]
    boxes = [pymupdf.Rect(b) for b in cfg['logos']]
    paths = [d for d in sp.get_drawings() if d.get('fill') and any((b + (-1, -1, 1, 1)).contains(d['rect']) for b in boxes)]
    band = pymupdf.Rect(boxes[0]); [band.include_rect(b) for b in boxes]
    blue = [int(cfg.get('blue', '#3C85C6')[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    for page in doc:
        if page.number == sp.number and not cfg.get('src'): continue
        # "to": {..., "only": true}: those pages only, the rest keep no band (a Kaleyra logo replaced where it stood)
        if (cfg.get('to') or {}).get('only') and page.number + 1 not in cfg['to']['pages']: continue
        for b in map(pymupdf.Rect, cfg.get('remove', [])):   # a thin rule: unpainted in the stream; the rest: redacted
            if not (b.height < 2 and unpaint_line(doc, page, b.x0, (b.y0 + b.y1) / 2, tol=1)): page.add_redact_annot(b, fill=False)
        redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                          text=pymupdf.PDF_REDACT_TEXT_NONE)
        # "to": {"pages": [...], "boxes": [[x0,y0,x1,y1], ...]}: on those pages each logo is scaled into its box (aspect kept,
        # top-left anchored) instead of the cover position (5-ways-banking 2026-12-09: headings and art fill the top of
        # every inner page; the band goes where the removed Kaleyra logo was, on the dark footer)
        to = cfg.get('to')
        if to and page.number + 1 in to['pages']:
            fit = lambda a, t: (lambda s: pymupdf.Matrix(s, 0, 0, s, t.x0 - a.x0 * s, t.y0 - a.y0 * s))(min(t.width / a.width, t.height / a.height))
            place = {tuple(bx): fit(bx, pymupdf.Rect(t)) for bx, t in zip(boxes, to['boxes'])}
            area = boxes[0] * place[tuple(boxes[0])]; [area.include_rect(bx * place[tuple(bx)]) for bx in boxes[1:]]
        else: place, area = None, band
        pix = page.get_pixmap(clip=area + (-4, -4, 4, 4), dpi=36)
        a = np.frombuffer(pix.samples, np.uint8).reshape(-1, pix.n)[:, :3].astype(float)
        col = (1, 1, 1) if dark(np.median(a, axis=0)) else blue
        # a band that stops short of the page edge (mobile-first p19/p22/p25 2026-12-08: Royal to x 547, the white symbol
        # at 514-555 ran onto the white margin, "TAT"): that logo moves left until it is 6 pt inside the band
        row = lambda bx: [dark(page.get_pixmap(clip=(x, bx.y0, x + 1, bx.y1), dpi=18).pixel(0, 0)[:3]) for x in range(int(bx.x0), int(min(bx.x1 + 6, page.rect.x1 - 1)))]
        shift = place or {}
        for bx in boxes if not place else []:
            r = row(bx); k = next((i for i, v in enumerate(r) if v != r[0]), len(r))
            shift[tuple(bx)] = pymupdf.Matrix(1, 0, 0, 1, min(0, int(bx.x0) + k - 6 - bx.x1) if k < len(r) and col == (1, 1, 1) else 0, 0)
        sh = page.new_shape()
        for d in paths:
            m = shift[next(tuple(bx) for bx in boxes if (bx + (-1, -1, 1, 1)).contains(d['rect']))]
            for it in d['items']:
                if it[0] == 'l': sh.draw_line(it[1] * m, it[2] * m)
                elif it[0] == 'c': sh.draw_bezier(it[1] * m, it[2] * m, it[3] * m, it[4] * m)
                elif it[0] == 're': sh.draw_rect(it[1] * m)
                elif it[0] == 'qu': sh.draw_quad(it[1] * m)
            sh.finish(fill=col, color=None, even_odd=d.get('even_odd', False), closePath=d.get('closePath', True))
        sh.commit()
        print(f'  p{page.number + 1} logo band: {len(paths)} paths, {"white" if col == (1, 1, 1) else "blue"}')


def panel(page, bbox):
    """A card is a panel: one filled path covering half its box or more. A network mesh of small soft-masked nodes is
    not (vayu-edge-brief p4/p6/p8 2026-12-07: every node got a white fill and an Azure outline)."""
    big = [d for d in page.get_drawings() if d.get('fill') and (d['rect'] & bbox).get_area() >= 0.5 * bbox.get_area()]
    # the mesh itself is one path of 150 segments over the whole box: line art, not a panel (a panel is a simple shape)
    # a circle (a stat disc or its shadow: automakers p7 2026-12-09, square Azure boxes cut through the discs) is no card:
    # a square box, filled by curves only, covering about pi/4 of it
    disc = lambda d: abs(d['rect'].width - d['rect'].height) < 0.1 * d['rect'].width and all(it[0] == 'c' for it in d['items']) and len(d['items']) >= 4
    if big and all(disc(d) for d in big): return False
    return any(len(d['items']) <= 16 for d in big) and not any(len(d['items']) > 60 for d in big)


def write_pixels(page, x, src, px):
    """New pixels for image `x` (src: its Pixmap, px: HxWxn array). In place, same xref: replace_image makes a new one,
    and the next edit on this picture read the stale original (interglobe p8 2026-12-07)."""
    doc = page.parent; H, W = px.shape[:2]
    if 'DCT' in doc.xref_get_key(x, 'Filter')[1] and not src.alpha and src.n == 3 and doc.xref_get_key(x, 'BitsPerComponent')[1] == '8':
        doc.update_stream(x, pymupdf.Pixmap(pymupdf.csRGB, W, H, px[..., :3].tobytes(), False).tobytes('jpg', jpg_quality=92), compress=False)
        for k, v in (('Filter', '/DCTDecode'), ('ColorSpace', '/DeviceRGB'), ('DecodeParms', 'null'), ('Decode', 'null'), ('ColorTransform', 'null')):
            doc.xref_set_key(x, k, v)   # the bytes are a JPEG (update_stream took them as decoded data)
    elif not src.alpha and src.n == 3:
        doc.update_stream(x, px[..., :3].tobytes(), compress=True)
        for k, v in (('Filter', '/FlateDecode'), ('ColorSpace', '/DeviceRGB'), ('BitsPerComponent', '8'), ('DecodeParms', 'null'), ('Decode', 'null')):
            doc.xref_set_key(x, k, v)
    else:
        out = pymupdf.Pixmap(pymupdf.csRGB, W, H, px[..., :3].tobytes(), False)
        if src.alpha: out = pymupdf.Pixmap(out, pymupdf.Pixmap(pymupdf.csGRAY, W, H, px[..., 3].tobytes(), False))
        page.replace_image(x, pixmap=out)


def logo_pixels(page, box):
    """A logo that is pixels of a bigger page picture (interglobe p8 2026-12-07: "vayu | SD-WAN" in the footer JPEG):
    its box in that picture is filled from the picture's own pixels around it (each pixel the mean of the left-right and
    top-bottom blends of the 3-pixel border), so the band's gradient runs through. Nothing is drawn on the page."""
    cover = [(r.get_area(), im[0], r) for im in page.get_images(full=True) for r in page.get_image_rects(im[0]) if r.contains(box)]
    if not cover: return 'no picture contains it'
    _, x, r = min(cover, key=lambda c: c[0])
    src = pymupdf.Pixmap(page.parent, x)
    if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
    H, W = src.height, src.width
    px = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n).copy()
    sx, sy = W / r.width, H / r.height
    m0, n0 = max(3, int((box.x0 - r.x0) * sx)), max(3, int((box.y0 - r.y0) * sy))
    m1, n1 = min(W - 3, int(np.ceil((box.x1 - r.x0) * sx))), min(H - 3, int(np.ceil((box.y1 - r.y0) * sy)))
    if m1 <= m0 or n1 <= n0: return 'box outside the picture'
    # a cut-out picture (soft mask): the logo's part of the mask goes transparent. Filling its colours left the logo's
    # shape in the mask, drawn in the fill colour (boost p1 2026-12-08: the Kaleyra wordmark came out black)
    doc = page.parent; sm = doc.xref_get_key(x, 'SMask')
    if sm[0] == 'xref':
        mx = int(sm[1].split()[0]); mp = pymupdf.Pixmap(doc, mx)
        if mp.n == 1 and (mp.width, mp.height) == (W, H):
            ma = np.frombuffer(mp.samples, np.uint8).reshape(H, W).copy(); ma[n0:n1, m0:m1] = 0
            doc.update_stream(mx, ma.tobytes(), compress=True)
            for k, v in (('Filter', '/FlateDecode'), ('ColorSpace', '/DeviceGray'), ('BitsPerComponent', '8'), ('DecodeParms', 'null'), ('Decode', 'null')):
                doc.xref_set_key(mx, k, v)
            return f'made transparent in the mask of image {x}'
    a = px[..., :3].astype(np.float32)
    L, R = a[n0:n1, m0 - 3:m0].mean(1), a[n0:n1, m1:m1 + 3].mean(1)          # (h, 3)
    T, B = a[n0 - 3:n0, m0:m1].mean(0), a[n1:n1 + 3, m0:m1].mean(0)          # (w, 3)
    tx = np.linspace(0, 1, m1 - m0)[None, :, None]; ty = np.linspace(0, 1, n1 - n0)[:, None, None]
    fill = (L[:, None] * (1 - tx) + R[:, None] * tx + T[None] * (1 - ty) + B[None] * ty) / 2
    px[n0:n1, m0:m1, :3] = fill.round().clip(0, 255).astype(np.uint8)
    write_pixels(page, x, src, px)
    return f'pixels of image {x} filled from the picture around it'


def remove_logo(page, box, kind):
    """Delete a logo from the page content (tools/inplace/logos.py finds them). image: the image object is emptied
    (only when every use of it on this page is inside the logo box, so no other artwork goes with it); vector: the
    paths that lie wholly inside the box are deleted from the content stream. No fill is drawn: what was behind the
    logo shows through."""
    r = box + (-1, -1, 1, 1)
    if kind == 'pixels': return logo_pixels(page, r)
    if kind == 'image':
        n = 0
        for img in page.get_images(full=True):
            rects = page.get_image_rects(img[0])
            # mostly inside, not wholly: `design.py list` gives the ink area, smaller than the placement (ricoh p5 2026-12-09)
            if rects and all((r & x).get_area() >= 0.8 * x.get_area() for x in rects): page.delete_image(img[0]); n += 1
        return f'{n} image(s)'
    before = sum(1 for d in page.get_drawings() if r.contains(d['rect']))
    page.add_redact_annot(r, fill=False)
    redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
           text=pymupdf.PDF_REDACT_TEXT_NONE)
    n = before - sum(1 for d in page.get_drawings() if r.contains(d["rect"]))
    return f'{n} path(s)' if n else 'no paths: ' + logo_pixels(page, r)   # the logo is pixels of a page picture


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
        if pix.alpha: pix = pymupdf.Pixmap(pix, 0)   # the base image comes with its SMask merged in: 4 bytes per pixel striped the logo
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
        out = np.zeros_like(a) if x == sm else np.full_like(a, 255)
        r0, r1 = y0 * pix.height // h0, y1 * pix.height // h0
        top = (pix.height - (r1 - r0)) // 2
        out[top:top + r1 - r0] = a[r0:r1]
        doc.xref_set_key(x, 'DecodeParms', 'null')
        doc.update_stream(x, out.tobytes(), compress=True)


def unshare_annots(doc):
    """garbage=3 saves merge identical link objects of different pages into one: a delete_link on one page then removed
    the link on the other too (fraud-prevention p1/p2 2026-12-09). Each page gets its own copy."""
    seen = set()
    for page in doc:
        t, v = doc.xref_get_key(page.xref, 'Annots')
        if t != 'array': continue
        new = []
        for x in map(int, re.findall(r'(\d+) 0 R', v)):
            if x in seen:
                n = doc.get_new_xref(); doc.update_object(n, doc.xref_object(x)); doc.xref_set_key(n, 'P', f'{page.xref} 0 R'); x = n
            seen.add(x); new.append(x)
        doc.xref_set_key(page.xref, 'Annots', '[' + ' '.join(f'{x} 0 R' for x in new) + ']')


def unshare_selftest():
    d = pymupdf.open()
    for _ in range(2): d.new_page().insert_link({'kind': 2, 'from': pymupdf.Rect(10, 10, 50, 20), 'uri': 'https://a.b/'})
    x = d.xref_get_key(d[0].xref, 'Annots')[1]; d.xref_set_key(d[1].xref, 'Annots', x)   # p2 shares p1's link object
    d = pymupdf.open('pdf', d.tobytes()); unshare_annots(d); d[0].delete_link(d[0].get_links()[0])
    assert len(pymupdf.open('pdf', d.tobytes())[1].get_links()) == 1


def dedupe_links(page):
    # a link over a large area that holds a much smaller link to the same URL is a stray copy (flipkart p6 2026-12-09: a
    # footer-wide Twitter link over the Twitter icon and four other links): the icon's link stays, the copy goes
    for l in page.get_links():
        if l.get('uri') and any(m is not l and m.get('uri') == l['uri'] and l['from'].contains(m['from'])
                                and l['from'].get_area() > 4 * m['from'].get_area() for m in page.get_links()):
            print(f"  p{page.number + 1} dropped stray large link {l['uri']}"); page.delete_link(l)
    links = page.get_links()
    groups = []
    for l in links:
        r = l['from']
        # stacked copies are about the same size: a share of the larger one (flipkart p6 2026-12-09: a footer-wide Twitter
        # link swallowed the "click here" link inside it and its URL was lost)
        g = next((g for g in groups if any((r & m['from']).get_area() > 0.3 * max(r.get_area(), m['from'].get_area())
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
    key, _, pg = key.partition('@')   # "WxH@page": only the pictures of that size drawn on that page (NBFC: every page
    w, h = key.split('x')             # is a 1786x2526 picture; "blue" for the cover must not recolour the white pages)
    on = {i[0] for i in doc[int(pg) - 1].get_images(full=True)} if pg else None
    def key_of(x, k):   # an object insert_text reserved but has not written yet cannot be read (SOC 2026-12-11: xref 604)
        try: return doc.xref_get_key(x, k)[1]
        except Exception: return None
    return [x for x in range(1, doc.xref_length()) if key_of(x, 'Subtype') == '/Image'
            and key_of(x, 'Width') == w and key_of(x, 'Height') == h
            and key_of(x, 'ColorSpace') != '/DeviceGray' and (on is None or x in on)]


def art_by_key(doc, key):
    """images_by_key for recolour settings: a photo that shares the size keeps its colours (Burjeel p3 2026-12-07: photo
    and mosaic band both 1756x389; xrefs are renumbered by the build, so a setting cannot name one by xref)."""
    if key.endswith('!'): return images_by_key(doc, key[:-1])   # "WxH!": a photo recoloured on purpose, with blue_only (purple glows in case-study photos, user 2026-12-10)
    def art(x):
        try: pix = pymupdf.Pixmap(doc, x)
        except Exception: return True
        if pix.colorspace and pix.colorspace.n == 4: pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        return pix.n - pix.alpha != 3 or not is_photo(pix)
    xs = images_by_key(doc, key)
    if '@' in key:   # "WxH@page" naming that page's full-page background: recoloured even when it reads as a photo (tx-hub p3/p4 2026-12-08)
        pg = doc[int(key.partition('@')[2]) - 1]
        # half the page or more: a background (ricoh p6 2026-12-09: the light-streak picture fills the right 64 %)
        full = lambda x: any((r & pg.rect).get_area() >= 0.5 * pg.rect.get_area() for r in pg.get_image_rects(x))
        return [x for x in xs if full(x) or art(x)]
    return xs if 'x' not in key else [x for x in xs if art(x)]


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
        # ...unless the dark ink is most of the shape: a dark tile with a light glyph whose rim blurred into the band
        # (interglobe p8 2026-12-07: near-black X tile on navy came out as a navy square with a white X)
        if glyph.sum() > 0.6 * (a > 0.5).sum(): glyph = (a > 0.5) & (lum >= 0.6)
    # a saturated tile (Instagram gradient, YouTube red, LinkedIn blue), square or rounded: the glyph is its unsaturated
    # (white/black) ink; by brightness the gradient's yellow and purple corners read as glyph (Unified p6 2026-12-07)
    mx, mn = img.max(axis=2), img.min(axis=2); sat = (mx - mn) / np.maximum(mx, 1)
    ink = (sat < 0.25) & (a > 0.5)
    if (a > 0.5).any() and np.median(sat[a > 0.5]) > 0.4 and 0.02 < ink.sum() / (a > 0.5).sum() < 0.5: glyph = ink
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


def drop_shadings(page, box):
    """Top-level shading ops (`/Name sh`) whose visible effect lies wholly inside `box` leave the page (Ushering p5
    2026-12-07: the Instagram tile is a clipped gradient shading; redaction keeps shadings, so its corners showed
    around the new rounded tile)."""
    doc = page.parent; xref = page_stream(doc, page); data = doc.xref_stream(xref)
    drop = set()
    for i, m in enumerate(ops(data)):
        if m.group(2) != b'sh': continue
        r = effect(doc, page.number, xref, data, i)[0]
        if r is not None and (box + (-3, -3, 3, 3)).contains(r): drop.add(i)
    if drop: doc.update_stream(xref, without(data, drop))


def ink_extent(shot, a):
    """The part of area a (pt, on a 72 dpi page render) that stands out from the band around it: an icon or button can be
    smaller or larger than its link area."""
    arr = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, shot.n)[..., :3]
    band = ring_colour(shot, a); y0, y1, x0, x1 = int(max(0, a.y0)), int(min(shot.height, a.y1)), int(max(0, a.x0)), int(min(shot.width, a.x1))
    m = np.abs(arr[y0:y1, x0:x1].astype(np.float32) - band).sum(axis=2) > 60
    if not m.any(): return pymupdf.Rect(a)
    ys, xs = np.nonzero(m); return pymupdf.Rect(x0 + xs.min(), y0 + ys.min(), x0 + xs.max() + 1, y0 + ys.max() + 1)


NETWORKS = [('linkedin', r'linkedin\.com'), ('x', r'(?<![a-z])x\.com|twitter\.com'), ('youtube', r'youtube\.com|youtu\.be'),
            ('facebook', r'facebook\.com'), ('instagram', r'instagram\.com')]
ROYAL_RGB = (0, 48 / 255, 128 / 255)


def _glyph(sh, net, r, fg, bg):
    """One network's mark as vector paths inside tile r (fg on bg). Simple, even shapes: they stay sharp at any zoom."""
    s = r.width; P = lambda u, v: pymupdf.Point(r.x0 + u * s, r.y0 + v * s)
    R = lambda u0, v0, u1, v1: pymupdf.Rect(P(u0, v0), P(u1, v1))
    if net == 'x':
        sh.draw_line(P(0.30, 0.28), P(0.70, 0.72)); sh.draw_line(P(0.70, 0.28), P(0.30, 0.72))
        sh.finish(color=fg, width=0.085 * s, lineCap=1)
    elif net == 'linkedin':
        sh.draw_circle(P(0.315, 0.30), 0.058 * s); sh.draw_rect(R(0.265, 0.42, 0.365, 0.73)); sh.draw_rect(R(0.44, 0.42, 0.54, 0.73)); sh.draw_rect(R(0.635, 0.55, 0.735, 0.73))
        sh.finish(fill=fg, color=None)
        sh.draw_bezier(P(0.49, 0.58), P(0.49, 0.40), P(0.685, 0.40), P(0.685, 0.58)); sh.finish(color=fg, width=0.10 * s, closePath=False)
    elif net == 'youtube':
        sh.draw_rect(R(0.20, 0.32, 0.80, 0.68), radius=0.3); sh.finish(fill=fg, color=None)
        sh.draw_polyline([P(0.44, 0.41), P(0.44, 0.59), P(0.61, 0.50)]); sh.finish(fill=bg, color=None, closePath=True)
    elif net == 'facebook':
        sh.draw_rect(R(0.46, 0.36, 0.56, 0.78)); sh.draw_rect(R(0.36, 0.46, 0.66, 0.55)); sh.finish(fill=fg, color=None)
        sh.draw_bezier(P(0.51, 0.40), P(0.51, 0.27), P(0.56, 0.25), P(0.66, 0.26)); sh.finish(color=fg, width=0.10 * s, closePath=False)
    elif net == 'instagram':
        sh.draw_rect(R(0.25, 0.25, 0.75, 0.75), radius=0.28); sh.draw_circle(P(0.5, 0.5), 0.125 * s); sh.finish(color=fg, width=0.07 * s)
        sh.draw_circle(P(0.652, 0.348), 0.036 * s); sh.finish(fill=fg, color=None)


def social_vector(doc, areas):
    """D1, drawn (user 2026-12-08: "social icons need to be fixed properly ... don't bake icons into the background, keep
    it separate"): every social link area gets one tile of the row's size, as vector paths on top of the page: a white
    tile with a Royal mark on a coloured band, a Royal tile with a white mark on white. The old icon's own image or paths
    leave the page; an icon that is pixels of a bigger picture is covered by a patch of the band colour under the tile.
    No picture is edited and nothing is rasterised.
    shortcut: the patch is one flat colour (the band around the icon); on a steep gradient it can show. Upgrade to a
    sampled gradient patch if a source needs it. A row with an icon whose link names no known network is left as it is."""
    for pno in sorted({a[0] for a in areas}):
        page = doc[pno - 1]; shot = page.get_pixmap(dpi=72); links = page.get_links()
        items = []
        for _, box, *net in (a for a in areas if a[0] == pno):
            area = pymupdf.Rect(box)
            # shown text only: an old copyright line hidden under the footer ran across the icons (cdn-esd p2 2026-12-15)
            words = any(s['alpha'] and s['text'].strip() for b in page.get_text('dict', clip=area)['blocks'] for l in b.get('lines', []) for s in l['spans'])
            # an icon is small, about square and holds no text: a text link to a network ("Watch now", Power p14) is content
            if max(area.width, area.height) > 60 or max(area.width, area.height) > 1.4 * min(area.width, area.height) or words:
                print(f'  p{pno} social link area {[round(v) for v in area]}: not an icon (size or text), left as it is'); continue
            uri = next((l.get('uri') or '' for l in links if (pymupdf.Rect(l['from']) & area).get_area() >= 0.5 * min(area.get_area(), pymupdf.Rect(l['from']).get_area()) > 0), '')
            items.append((area, next((n for n, rx in NETWORKS if re.search(rx, uri, re.I)), *(net or [None]))))
        rows = []
        for it in sorted(items, key=lambda i: (i[0].y0, i[0].x0)):
            row = next((r for r in rows if abs((r[0][0].y0 + r[0][0].y1) - (it[0].y0 + it[0].y1)) / 2 < 4), None)
            (row.append(it) if row else rows.append([it]))
        todo = []
        for row in rows:
            if any(n is None for _, n in row):
                print(f'  p{pno} social row at y {round(row[0][0].y0)}: an icon has no known network link, row left as it is'); continue
            # the icon itself can be smaller or larger than its link area: measure what differs from the band inside it
            # ...up to 2 pt outside it (InterGlobe p8), never past the middle to its neighbour (Networking p2: 29 pt link
            # areas on a 25 pt pitch measured the neighbour too and the tiles grew over each other)
            row.sort(key=lambda it: it[0].x0 + it[0].x1); cxs = [(a.x0 + a.x1) / 2 for a, _ in row]
            mids = [-1e9] + [(p + q) / 2 for p, q in zip(cxs, cxs[1:])] + [1e9]
            ext = [ink_extent(shot, pymupdf.Rect(max(a.x0 - 2, mids[i] + 0.5), a.y0 - 2, min(a.x1 + 2, mids[i + 1] - 0.5), a.y1 + 2)) for i, (a, _) in enumerate(row)]
            side = float(np.median([max(e.width, e.height) for e in ext])); cy = float(np.median([(e.y0 + e.y1) / 2 for e in ext]))
            if len(cxs) > 1: side = min(side, 0.9 * min(q - p for p, q in zip(cxs, cxs[1:])))
            if side < 6:   # two link areas on one icon, or nothing measurable (Compute p1): nothing safe to draw
                print(f'  p{pno} social row at y {round(row[0][0].y0)}: icons not measurable (side {side:.1f} pt), row left as it is'); continue
            px = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, shot.n)[..., :3]
            white = [px[int(e.y0):int(e.y1) + 1, int(e.x0):int(e.x1) + 1].min(axis=2) >= 235 for e in ext]
            if all(w.size and w.mean() >= 0.38 for w in white) and float(ring_colour(shot, ext[0]) @ np.array([0.2126, 0.7152, 0.0722])) < 200:
                print(f'  p{pno} social row at y {round(row[0][0].y0)}: already white tiles on the band, kept as drawn'); continue
            union = pymupdf.Rect(ext[0])
            for e in ext[1:]: union |= e
            band = ring_colour(shot, union)
            on_dark = float(band @ np.array([0.2126, 0.7152, 0.0722])) < 200   # white tiles on any coloured band (AI-first p4: Azure footer)
            ex = [(e.x0 + e.x1) / 2 for e in ext]; even = list(np.linspace(ex[0], ex[-1], len(ex)))
            if max(abs(p - q) for p, q in zip(ex, even)) < 4: ex = even   # nearly even in the source: exactly even now (Networking p2)
            for (a, net), e, cx in zip(row, ext, ex):
                todo.append((a, e, pymupdf.Rect(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2), net, band, on_dark))
        if not todo: continue
        for a, e, tile, *_ in todo:          # the old icon's own parts go first (a redaction renumbers the page's content)
            old = (e | tile) + (-1, -1, 1, 1)
            big = any(pymupdf.Rect(i['bbox']).intersects(old) and not (old + (-2, -2, 2, 2)).contains(pymupdf.Rect(i['bbox'])) for i in page.get_image_info())
            page.add_redact_annot(old, fill=False)
            redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE if big else pymupdf.PDF_REDACT_IMAGE_REMOVE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, text=pymupdf.PDF_REDACT_TEXT_NONE)
            drop_shadings(page, old)
            page = doc.reload_page(page)   # a redaction leaves the page's link list stale (links would be lost or not resized)
        for a, e, tile, net, band, on_dark in todo:
            sh = page.new_shape(); bg, fg = ((1, 1, 1), ROYAL_RGB) if on_dark else (ROYAL_RGB, (1, 1, 1))
            sh.draw_rect((e | tile) + (-1, -1, 1, 1)); sh.finish(fill=tuple(float(v) / 255 for v in ring_colour(shot, e | tile, pad=3)), color=None)   # hides what is left of the old icon
            sh.draw_rect(tile, radius=0.18); sh.finish(fill=bg, color=None)
            _glyph(sh, net, tile, fg, bg); sh.commit()
            for l in page.get_links():
                if (pymupdf.Rect(l['from']) & a).get_area() >= 0.5 * min(a.get_area(), pymupdf.Rect(l['from']).get_area()) > 0:
                    l['from'] = tile; page.update_link(l)
            print(f'  p{pno} social icon {net} at {[round(v, 1) for v in tile]}: vector {"white tile, Royal mark" if on_dark else "Royal tile, white mark"} (D1)')
        page = None


CONTACT = re.compile(r'contact', re.I)
CTA_LABEL = re.compile(r'\s*(?:Contact|Get|Start|Explore|Learn|Book|Request|Talk|Download|Know|Visit|Sign|Try|Discover|Read|Schedule|Find)\b', re.I)


def hexrgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def chart_marks(page, box, spec):
    """A chart with more series than palette blues (juniper p4 2026-12-08: 7 series, 3 blues): the filled path whose box
    is `box` (±1 pt; one path = one series' bars) gets 45° stripes ({"hatch": "#FFFFFF"}) and/or an outline
    ({"outline": "#00AAFF"}) drawn on top of each of its rectangles. The fill itself comes from the colour map."""
    box = pymupdf.Rect(box); n = 0; sh = page.new_shape()
    rgb = lambda h: tuple(v / 255 for v in hexrgb(h))
    for d in page.get_drawings():
        if not d.get('fill') or max(abs(a - b) for a, b in zip(d['rect'], box)) > 1: continue
        rects, run = [it[1] for it in d['items'] if it[0] == 're'], []
        for it in d['items'] + [('end',)]:   # table cells drawn as line quads (boost p7): one rectangle per run of joined lines
            if it[0] == 'l' and (not run or abs(it[1] - run[-1]) < 0.01): run += [it[1], it[2]] if not run else [it[2]]; continue
            if len(run) >= 3: rects.append(pymupdf.Rect(min(p.x for p in run), min(p.y for p in run), max(p.x for p in run), max(p.y for p in run)))
            run = [it[1], it[2]] if it[0] == 'l' else []
        for r in rects:
            if spec.get('hatch'):
                step, c = spec.get('step', 2.5), r.y0 - r.x1 + spec.get('step', 2.5) / 2
                while c < r.y1 - r.x0:   # line y = x + c, clipped to the rectangle
                    x0, x1 = max(r.x0, r.y0 - c), min(r.x1, r.y1 - c)
                    if x1 > x0: sh.draw_line((x0, x0 + c), (x1, x1 + c))
                    c += step
                sh.finish(color=rgb(spec['hatch']), width=spec.get('width', 0.7), fill=None, closePath=False)
            if spec.get('outline'):
                sh.draw_rect(r + (0.4, 0.4, -0.4, -0.4)); sh.finish(color=rgb(spec['outline']), width=0.8, fill=None)
        n += 1
    sh.commit(); return n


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
    lin = lambda c: np.where(c / 255 <= 0.04045, c / 255 / 12.92, ((c / 255 + 0.055) / 1.055) ** 2.4) @ np.array([0.2126, 0.7152, 0.0722])
    ink = band if 1.05 / (lin(np.asarray(band, np.float64)) + 0.05) >= 7 else np.array([0, 48, 128], np.float32)   # AA with margin (anti-aliased glyphs read lighter), else Royal (kaleyra-ai p4: 5:1 band measured 3.4:1)
    out[tile] = (np.array([255, 255, 255], np.float32) * (1 - g) + ink * g)[tile]
    return out


def unmatte_selftest():
    img = np.full((20, 20, 3), (2, 17, 53), np.float32); img[5:15, 5:15] = 230; img[9:11, 9:11] = (2, 17, 53)   # navy matte, icon with a navy dot
    al = matte_alpha(img, np.array([2, 17, 53], np.float32))
    assert al[0, 0] == 0 and al[10, 10] == 255 and al[7, 7] == 255, al   # matte gone, the dot inside the icon stays


def white_buttons_selftest():
    img = np.full((30, 80, 3), 40, np.uint8); img[5:25, 5:75] = 255; img[12:18, 20:60] = (20, 80, 160)   # white button, blue label
    pm = pymupdf.Pixmap(pymupdf.csRGB, 80, 30, img.tobytes(), False)
    assert white_pixels(pm, pymupdf.Rect(0, 0, 80, 30), np.array([40, 40, 40], np.float32))
    img[5:25, 5:75] = (0, 170, 255); pm = pymupdf.Pixmap(pymupdf.csRGB, 80, 30, img.tobytes(), False)
    assert not white_pixels(pm, pymupdf.Rect(0, 0, 80, 30), np.array([40, 40, 40], np.float32))


def white_pixels(shot, area, band):
    """A picture button that is already white (kaleyra-tx-hub p4, 2026-12-08): its pixels off the band are mostly white."""
    a = pymupdf.IRect(area) & shot.irect
    if a.is_empty: return False
    img = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, shot.n)[a.y0:a.y1, a.x0:a.x1, :3].astype(np.float32)
    body = img[np.linalg.norm(img - np.asarray(band, np.float32), axis=-1) > 60]
    return len(body) > 0 and bool((np.median(body, axis=0) >= 235).all())


def white_buttons(doc, areas):
    """D1 on a dark band (user 2026-12-04): the button under each area becomes white, its text the band colour.
    A button that is pixels of a picture: a new button is placed on top as its own object, the picture is never edited
    (user 2026-12-08). With the wording as third value ([page, box, "Contact us"]) it is a vector tile with real text.
    Vector: its filled paths -> white (whiten); live text on it is made Royal by contrast_fix (AA)."""
    shots = {}
    for pno, box, *lab in areas:
        page = doc[pno - 1]; area = pymupdf.Rect(box)
        if pno not in shots: shots[pno] = page.get_pixmap(dpi=72)
        band = ring_colour(shots[pno], area)
        near = area + (-1, -1, 1, 1)
        fills = [d for d in page.get_drawings() if d.get('fill') and d['rect'] in near and d['rect'].get_area() >= 0.3 * area.get_area()]
        tile = max(fills, key=lambda d: (d['rect'].get_area(), d['seqno']), default=None)   # the button/tile shape itself
        if not tile:   # link area much larger than the button (SSE datasheet p3): the filled shape under the label is the button
            labels = [pymupdf.Rect(sp['bbox']) for sp in live_spans(page, near)]
            tile = max((d for d in page.get_drawings() if d.get('fill') and d['rect'] in near and d['rect'].get_area() > 0
                        and any((lb & d['rect']).get_area() >= 0.8 * lb.get_area() > 0 for lb in labels)),
                       key=lambda d: (d['rect'].get_area(), d['seqno']), default=None)
            if tile: near = tile['rect'] + (-1, -1, 1, 1)   # only the button: band text inside the link area stays as it is
        if tile and min(tile['fill']) >= 0.97 or not tile and white_pixels(shots[pno], area, band):
            print(f'  p{pno} white button {box}: already white'); continue
        cover = [] if tile else [(r.get_area(), x, r) for x in [im[0] for im in page.get_images(full=True)] for r in page.get_image_rects(x)
                                 if (r & area).get_area() >= 0.8 * area.get_area()]
        if cover:   # pixels of a picture: the picture stays as it is, the new button is its own object on top (user 2026-12-08)
            ext = ink_extent(shots[pno], area + (-2, -2, 2, 2)); bandf = tuple(float(v) / 255 for v in band)
            if lab:     # wording given (design.json or the Look step): a vector tile with real text
                sh = page.new_shape(); sh.draw_rect(ext + (-1.5, -1.5, 1.5, 1.5)); sh.finish(fill=bandf, color=None)
                sh.draw_rect(ext, radius=0.12); sh.finish(fill=(1, 1, 1), color=None); sh.commit()
                royal_label(page, ext, lab[0])
                print(f'  p{pno} white button {box}: vector white tile, text "{lab[0]}" (picture below untouched)')
            elif spans := live_spans(page, near):   # live label over picture pixels (kaleyra-ai p4): vector tile, same text in Royal
                sh = page.new_shape(); sh.draw_rect(ext + (-1.5, -1.5, 1.5, 1.5)); sh.finish(fill=bandf, color=None)
                sh.draw_rect(ext, radius=0.12); sh.finish(fill=(1, 1, 1), color=None); sh.commit()
                relabel_royal(page, spans)
                print(f'  p{pno} white button {box}: vector white tile over the picture, live label kept')
            else:       # wording unknown: never guessed. The old label is kept as a picture of its own, on top
                clip = ext + (-1.5, -1.5, 1.5, 1.5); shot = page.get_pixmap(clip=clip, dpi=300, alpha=False)
                res = knock_white(np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3).astype(np.float32), band)
                if res is None: print(f'  p{pno} white button {box}: nothing to recolour'); continue
                src_px = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3); out = res.round().clip(0, 255).astype(np.uint8)
                al = ((out != src_px).any(axis=2) * 255).astype(np.uint8)   # only the button itself: the picture shows around it
                page.insert_image(clip, pixmap=pymupdf.Pixmap(pymupdf.Pixmap(pymupdf.csRGB, shot.width, shot.height, out.tobytes(), False),
                                                              pymupdf.Pixmap(pymupdf.csGRAY, shot.width, shot.height, al.tobytes(), False)))
                print(f'  p{pno} white button {box}: white button placed on top as its own picture (label is pixels; for sharp text add the wording: [page, box, "label"])')
        elif tile:   # vector: the tile's colour -> white; a glyph cut out of it shows the band; live text: contrast_fix
            col = '#%02X%02X%02X' % tuple(round(c * 255) for c in tile['fill'])
            spans = live_spans(page, near)
            if not spans:   # label is not live text (an image or outlines over the tile, GPU p4): render, knock, place on top
                shot = shot_without_text(doc, pno, near)
                res = knock_white(np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3).astype(np.float32), band)
                if res is not None:
                    page.insert_image(near, pixmap=pymupdf.Pixmap(pymupdf.csRGB, shot.width, shot.height, res.round().clip(0, 255).astype(np.uint8).tobytes(), False))
                    print(f'  p{pno} white button {box}: vector {col} + non-text label -> white (rendered)'); continue
            print(f'  p{pno} white button {box}: vector {col} -> white, {whiten(page, near, [col])}')
            relabel_royal(page, spans)
        else: print(f'  p{pno} white button {box}: nothing found')


def shot_without_text(doc, pno, clip):
    """300 dpi render of clip without its live text (ransomware p14 2026-12-11: an e-mail hidden under the outlined
    label was baked into the knocked button picture as dark ink). The text itself stays on the page, under the picture."""
    tmp = pymupdf.open(); tmp.insert_pdf(doc, from_page=pno - 1, to_page=pno - 1); pg = tmp[0]
    pg.add_redact_annot(clip, fill=False)
    pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE, text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    return pg.get_pixmap(clip=clip, dpi=300, alpha=False)


def royal_label(page, ext, text):
    """The button wording in Trebuchet Bold Royal, centred in ext."""
    font = pymupdf.Font(fontfile='C:/Windows/Fonts/trebucbd.ttf')
    fs = min(0.42 * ext.height, 0.8 * ext.width / font.text_length(text, 1))
    page.insert_text((ext.x0 + (ext.width - font.text_length(text, fs)) / 2, (ext.y0 + ext.y1) / 2 + 0.35 * fs), text, fontsize=fs,
                     fontname='TrebucBd', fontfile='C:/Windows/Fonts/trebucbd.ttf', color=ROYAL_RGB)


def live_spans(page, near):
    # an e-mail or web address is no button label (ransomware p14 2026-12-11: an address hidden under the button's
    # outline strokes was redrawn in Royal over "Contact us")
    return [sp for bl in page.get_text('dict', clip=near)['blocks'] for ln in bl.get('lines', []) for sp in ln['spans']
            if sp['text'].strip() and pymupdf.Rect(sp['bbox']) in near + (-2, -2, 2, 2) and not re.search(r'@|https?://|www\.', sp['text'])]


def relabel_royal(page, spans):
    """A white tile was painted over the label: it goes back on top in Royal (white on white otherwise), the old copy
    is removed (text only) so it is not extracted twice; same centre, size and weight, brand font."""
    for sp in spans: page.add_redact_annot(sp['bbox'], fill=False)
    if spans: redact_keep_links(page, images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    for sp in spans:
        ff = 'C:/Windows/Fonts/' + ('trebucbd.ttf' if 'bold' in sp['font'].lower() else 'trebuc.ttf')
        w = pymupdf.Font(fontfile=ff).text_length(sp['text'], sp['size']); r = pymupdf.Rect(sp['bbox'])
        page.insert_text(((r.x0 + r.x1 - w) / 2, sp['origin'][1]), sp['text'], fontsize=sp['size'], fontfile=ff,
                         fontname='TrebB' if 'bd' in ff else 'TrebR', color=pymupdf.sRGB_to_pdf(0x003080))
        print(f'    label "{sp["text"]}" redrawn Royal')


def is_box_shape(items):
    """A path drawn as a box: a rectangle / quad item, or at least two straight sides."""
    return any(i[0] in ('re', 'qu') for i in items) or sum(i[0] == 'l' for i in items) >= 2


assert is_box_shape([('re',)]) and is_box_shape([('l',), ('c',), ('l',), ('c',)]) and not is_box_shape([('c',)] * 14)


def button_areas(doc):
    """Social and contact link areas on a dark band: [[page, [x0,y0,x1,y1]]] for white_buttons."""
    out = []
    for p in doc:
        shot = None
        for l in p.get_links():
            uri = l.get('uri') or ''
            if l['from'].y0 < 0.8 * p.rect.height: continue   # footer row only (kubernetes p1: links in body text)
            # a CTA by its label when the URL says nothing (sbcaas p5: "CONTACT" -> ...?form=true)
            if not (SOCIAL.search(uri) or CONTACT.search(uri) or CTA_LABEL.match(p.get_text('text', clip=l['from']))): continue
            shot = shot or p.get_pixmap(dpi=72); r = [round(v, 1) for v in l['from']]
            if dark(ring_colour(shot, pymupdf.Rect(r))) and [p.number + 1, r] not in out: out.append([p.number + 1, r])
        # a button without a contact URL (GPU "#getstarted", no link at all): an Azure filled box of button size on a dark band
        for d in p.get_drawings():
            f, rr = d.get('fill'), d['rect']
            # footer CTA on a dark band is white (user 2026-12-07): any palette-blue button with a label, not only Azure
            if not f or min(max(abs(a - b) for a, b in zip(f, c)) for c in ((0, 0.6667, 1), (0.0784, 0.298, 0.6549), (0, 0.1882, 0.502))) > 0.05 \
                    or not (40 <= rr.width <= 160 and 12 <= rr.height <= 32) or rr.y0 < 0.8 * p.rect.height: continue
            # a button has straight sides (box, rounded box, pill); an all-curve shape is artwork (ddos battle story
            # 2026-12-10: a hero's Azure boots near the foot of a tall page were painted as a white button)
            if not is_box_shape(d['items']): continue
            # ...and a label: an empty Azure box is a shape (de-risking p6 2026-12-11: a timeline arrow went white)
            if not p.get_text('text', clip=rr).strip(): continue
            # Royal/Cobalt: only a box labelled like a CTA (k8sgpt p3: a Royal code box near the foot is no button)
            if f[2] < 0.9 and not CTA_LABEL.match(p.get_text('text', clip=rr)): continue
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


def matte_alpha(img, edge, lo=15, hi=42):
    """Alpha 0..255 that hides the matte: pixels near the edge colour reached from the border (flood fill, so the same
    colour inside the picture stays), soft over lo..hi colour distance."""
    d = np.linalg.norm(img - edge, axis=-1); cand = d < hi   # never 'darker than the matte': that ate a dark suit and a dark photo (kaleyra-ai 2026-12-08)
    reach = np.zeros_like(cand); reach[0] = cand[0]; reach[-1] = cand[-1]; reach[:, 0] = cand[:, 0]; reach[:, -1] = cand[:, -1]
    while True:
        g = reach.copy(); g[1:] |= reach[:-1]; g[:-1] |= reach[1:]; g[:, 1:] |= reach[:, :-1]; g[:, :-1] |= reach[:, 1:]
        g &= cand
        if (g == reach).all(): break
        reach = g
    return np.where(reach, ((d - lo) / (hi - lo)).clip(0, 1) * 255, 255).astype(np.uint8)


CLIP_IMG = re.compile(rb'(?<![\w/])q\s+((?:(?:[-\d.]+\s+){2,6}[mlcvy]\s+|h\s+|(?:[-\d.]+\s+){4}re\s+)+)W\*?\s+n\s+q\s+((?:[-\d.]+\s+){6})cm\s+/([\w.+-]+)\s+Do')


def straight_clip(doc, page_no, key):
    """The clip path right before a picture of `key` on page_no -> the picture's own box (Genesys p8/p23 2026-12-09: a
    ragged brush clip on the photo edge read as a distorted image once the band was Royal; the edge is then faded with
    "feather"). -> pictures changed."""
    page = doc[page_no - 1]; x = page_stream(doc, page); data = doc.xref_stream(x)
    names = {i[7]: i[0] for i in page.get_images(full=True)}   # resource name -> xref
    want = set(images_by_key(doc, key)); n = 0
    def repl(m):
        nonlocal n
        if names.get(m.group(3).decode()) not in want: return m.group(0)
        a, b, c, d, e, f = (float(v) for v in m.group(2).split())
        xs = [e, e + a, e + c, e + a + c]; ys = [f, f + b, f + d, f + b + d]
        n += 1
        return m.group(0).replace(m.group(1), b'%.3f %.3f %.3f %.3f re\n' % (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)), 1)
    new = CLIP_IMG.sub(repl, data)
    if n: doc.update_stream(x, new)
    print(f'  p{page_no} image {key}: {n} ragged clip(s) -> its straight box')
    return n


def soft_white_edge(doc, key, px):
    """A photo whose white surround is baked in (Genesys p20/p21 2026-12-09: a ragged JPEG edge on the white page): the
    white reached from its border goes transparent (matte_alpha) and the alpha is blurred over px pixels, so the ragged
    edge blends into the page. -> pictures changed."""
    n = 0
    for x in images_by_key(doc, key):
        src = pymupdf.Pixmap(doc, x)
        if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
        W, H = src.width, src.height
        rgb = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)[..., :3]
        al = matte_alpha(rgb.astype(np.float32), np.array([255, 255, 255], np.float32)).astype(np.float32)
        for axis in (0, 1):   # box blur twice ~ a soft ramp
            for _ in range(2):
                c = np.cumsum(np.pad(al, [(px, px + 1) if k == axis else (0, 0) for k in (0, 1)], mode='edge'), axis=axis)
                al = (np.take(c, range(2 * px + 1, c.shape[axis]), axis=axis) - np.take(c, range(0, c.shape[axis] - 2 * px - 1), axis=axis)) / (2 * px + 1)
        page = next((p for p in doc if p.get_image_rects(x)), None)
        if page is None: continue
        base = pymupdf.Pixmap(pymupdf.csRGB, W, H, np.ascontiguousarray(rgb).tobytes(), False)
        page.replace_image(x, pixmap=pymupdf.Pixmap(base, pymupdf.Pixmap(pymupdf.csGRAY, W, H, al.clip(0, 255).round().astype(np.uint8).tobytes(), False)))
        n += 1
    print(f'  image {key}: white surround -> soft transparent edge ({px} px) on {n} picture(s)')
    return n


def soft_edge_selftest():
    img = np.full((40, 40, 3), 255, np.float32); img[10:, 15:] = (40, 60, 90)   # white corner, dark photo
    al = matte_alpha(img, np.array([255, 255, 255], np.float32))
    assert al[0, 0] == 0 and al[30, 30] == 255, al


def unmatte(doc, x, edge):
    """The picture's navy matte becomes transparent, so it sits on any new background (a recolour toward one ring
    colour left a rectangle on a gradient page: kaleyra-ai p2 man, tx-hub p1 icon discs, 2026-12-08)."""
    src = pymupdf.Pixmap(doc, x)
    if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
    W, H = src.width, src.height
    a = np.frombuffer(src.samples, np.uint8).reshape(H, W, src.n)
    rgb_f = a[..., :3].astype(np.float32)
    border = np.concatenate([rgb_f[0], rgb_f[-1], rgb_f[:, 0], rgb_f[:, -1]])
    share = (np.linalg.norm(border - edge, axis=-1) < 30).mean()
    # a fade, not a flat matte (cards touch 2 sides: kaleyra-ai p2); a photograph needs a mostly flat border: its own
    # dark scene is no matte (Schindler p3/p5 photos 0.36-0.40; kaleyra-ai hero 0.68, cut-out man 0.99)
    if share < 0.25 or share < 0.6 and is_photo(src): return False
    # a big picture whose border is not flat is a dark photo, not a matte: few colours fool is_photo (Schindler p3
    # hands-and-phone 1599 px: 11% of the border within 8 of the edge colour, kaleyra-ai hero 18%; cut-out man 51%)
    if max(W, H) > 800 and (np.linalg.norm(border - edge, axis=-1) < 8).mean() < 0.3: return False
    al = matte_alpha(rgb_f, edge)
    if src.alpha: al = np.minimum(al, a[..., 3])
    else:
        sm = doc.xref_get_key(x, 'SMask')
        if sm[0] == 'xref':
            m = mask_for(doc, sm, src); al = np.minimum(al, np.frombuffer(m.samples, np.uint8).reshape(H, W))
    if (al == 255).all(): return False
    rgb = pymupdf.Pixmap(pymupdf.csRGB, W, H, np.ascontiguousarray(a[..., :3]).tobytes(), False)
    page = next(p for p in doc if p.get_image_rects(x))
    page.replace_image(x, pixmap=pymupdf.Pixmap(rgb, pymupdf.Pixmap(pymupdf.csGRAY, W, H, np.ascontiguousarray(al).tobytes(), False)))
    return True


def corner_colour(doc, x):
    """Medians of the picture's four corner patches (a shadow can darken one or two of them), or []."""
    try: src = pymupdf.Pixmap(doc, x)
    except Exception: return []
    if src.colorspace and src.colorspace.n != 3: src = pymupdf.Pixmap(pymupdf.csRGB, src)
    a = np.frombuffer(src.samples, np.uint8).reshape(src.height, src.width, src.n)[..., :3].astype(np.float32)
    k = max(2, min(a.shape[:2]) // 25)
    cs = [np.median(q.reshape(-1, 3), axis=0) for q in (a[:k, :k], a[:k, -k:], a[-k:, :k], a[-k:, -k:])]
    return cs


def navy_on_gradient(doc, cfg):
    """Pictures with a dark navy edge on a page whose background picture went onto the Royal..Azure ramp: their matte
    is made transparent (unmatte) (kaleyra-ai 2026-12-08: hero, phone and icon tiles kept the old navy as hard boxes).
    Found here, after the recolour: propose sees the page before it, so mismatched_images cannot."""
    bg = {x for k in cfg.get('gradient_images', {}) for x in art_by_key(doc, k)}
    out = []
    for page in doc:
        ims = [im[0] for im in page.get_images(full=True)]
        # unmatte_pages: the user's pages whose background picture was removed (sbcaas 2026-12-08: icon tiles kept the teal-navy square)
        if not bg & set(ims) and page.number + 1 not in cfg.get('unmatte_pages', []): continue
        shot = page.get_pixmap(dpi=72)
        for x in ims:
            if x in bg or str(x) in out or not page.get_image_rects(x): continue
            try: r = image_edge_vs_ring(doc, page, x, shot)
            except Exception: continue
            if r is None: continue
            e, ring, _ = r
            Y = np.array([0.2126, 0.7152, 0.0722], np.float32)
            navy = lambda c: c[2] >= c[0] + 10 and float(c @ Y) < 110 and np.linalg.norm(c - ring) > 25
            if not navy(e):   # a card filling most of its picture: the matte shows only at the rounded corners (kaleyra-ai p2)
                cs = [c for c in corner_colour(doc, x) if navy(c)]
                if cs: e = max(cs, key=lambda c: float(c @ Y))   # the matte; a darker corner is shadow
            # navy, purple-navy or teal matte (blue over red), darkish (tx-hub p3 teal icon tile), and no longer the page colour
            if navy(e):
                out.append(str(x))
                print(f'  image xref {x}: navy matte #%02X%02X%02X -> transparent: {unmatte(doc, x, e)}' % tuple(int(v) for v in e))
    return out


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
            # a ring far brighter/darker than the edge is another object (a dark band under a pale tile), not the
            # recoloured page: no recolour turns near-white into navy (winning p5 2026-12-08: pale mosaic went blue blocks)
            if abs(float((edge - ring) @ np.array([0.2126, 0.7152, 0.0722]))) > 40: continue   # a real recolour step is small: navy -> Royal ~21, pale -> white ~10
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
            # a separate soft mask (Cavell corner glow 2026-12-08) is lost by replace_image: its hidden black corners
            # showed as a hard rectangle on six pages
            sm = doc.xref_get_key(x, 'SMask'); masked = not src.alpha and sm[0] == 'xref'
            if masked: rgb = pymupdf.Pixmap(rgb, mask_for(doc, sm, rgb))
            if sm[0] == 'xref' and 'DCT' not in doc.xref_get_key(x, 'Filter')[1]:
                # Pixmap(doc, x) merges a separate SMask (src.alpha True): replace_image then left a second, unmasked
                # copy (juniper p2-9 bottom wave 2026-12-08 turned black). Write the RGB in place, keep the mask object.
                doc.update_stream(x, np.ascontiguousarray(out).tobytes(), compress=True)
                for k, v in (('Filter', '/FlateDecode'), ('ColorSpace', '/DeviceRGB'), ('BitsPerComponent', '8'), ('DecodeParms', 'null'), ('Decode', 'null')):
                    doc.xref_set_key(x, k, v)
            elif 'DCT' in doc.xref_get_key(x, 'Filter')[1] and not src.alpha and not masked: page.replace_image(x, stream=rgb.tobytes('jpg', jpg_quality=92))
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


# no second `q` inside the match: in a tidied stream ("q/GS1 gs", no space) the match began at the clip's `q` before it
# and left one `Q` too many; every colour after it lost its colour space and Acrobat refused the page (Retail 2026-12-08)
_NOQ = rb'(?:(?!(?<![\w.])q(?![\w*]))[^Q])*?'
# `q` followed by a space, as before: matching "q/GS1 gs" too took Banca's whole cover artwork for a shadow (regress)
SHADOW = re.compile(rb'(?<![\w.])q\s' + _NOQ + rb'/(\w+)\s+gs\s' + _NOQ + rb'/(\w+)\s+Do\s*Q\s*')
assert SHADOW.sub(b'', b'q 0 0 9 9 re W n q/GS1 gs 1 0 0 1 0 0 cm /Im0 Do Q Q') == b'q 0 0 9 9 re W n q/GS1 gs 1 0 0 1 0 0 cm /Im0 Do Q Q'
assert SHADOW.sub(b'', b'q 0 0 9 9 re W n q /GS1 gs 1 0 0 1 0 0 cm /Im0 Do Q Q') == b'q 0 0 9 9 re W n Q'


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


def hide_removed(doc, cfg):
    """On a page with a `move`, the `remove` ops go before it: the moved copy took the washes along and the move shifted the
    op numbers, so every wash came back (sailgp 2026-12-15). An empty clip, as in move_boxes: the op count stays."""
    for p in {m[0] for m in cfg.get('move', [])}:
        idx = {r[1] for r in cfg.get('remove', []) if r[0] == p} - {c[1] for c in cfg.get('card', []) if c[0] == p}
        if not idx: continue
        xref = page_stream(doc, doc[p - 1]); data = doc.xref_stream(xref)
        for i, m in reversed(list(enumerate(ops(data)))):
            if i in idx: data = data[:m.start()] + b'q 0 0 0 0 re W n ' + m.group(0) + b' Q' + data[m.end():]
        doc.update_stream(xref, data)
        cfg['remove'] = [r for r in cfg['remove'] if r[0] != p or r[1] not in idx]


def move_boxes(doc, items):
    """[[page, [x0,y0,x1,y1], dx, dy]]: what is drawn inside the box (vector paths, text, its link) moves by dx, dy
    (user 2026-12-04, Bajaj p6 "align the paragraph and CTA to left"). The box's look is copied as vector content from
    a snapshot (glyphs, kerning stay the source's), then the originals in the box are removed: text and paths wholly
    inside; image / shading layers wholly inside are hidden. shortcut: the box must hold only what moves (no background under it), upgrade if a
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
        sp.clean_contents()
        for sx in sp.get_contents():
            st = sn.xref_stream(sx)
            st2 = re.sub(rb'[-\d.]+ [-\d.]+ ([-\d.]+) ([-\d.]+) re\s+f\*?',
                         lambda m: b'' if float(m.group(1)) > r.width + 20 or float(m.group(2)) > r.height + 20 else m.group(0), st)
            if st2 != st: sn.update_stream(sx, st2)
        snaps.append(sn)
    for (pno, box, dx, dy), snap in zip(items, snaps):
        page = doc[pno - 1]; r = pymupdf.Rect(box)
        # image / shading layers wholly inside the box went into the copy: the originals are hidden (pricing footer
        # 2026-12-07: the Instagram gradient stayed behind). An empty clip, so the op count (list numbers) stays
        xref = page_stream(doc, page); data = doc.xref_stream(xref); hide = []
        for i, m in enumerate(ops(data)):
            bb = effect(doc, page.number, xref, data, i)[0]
            if bb is not None and bb in r + (-1, -1, 1, 1): hide.append(m)
        for m in reversed(hide): data = data[:m.start()] + b'q 0 0 0 0 re W n ' + m.group(0) + b' Q' + data[m.end():]
        if hide: doc.update_stream(xref, data)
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


CTM_TOK = re.compile(rb'(?<![\w/])(q|Q)(?![\w*])|((?:[-\d.]+\s+){6})cm\b')


def overlay(doc, items):
    """[[page, op, "#003080", 0.55, [x0,y0,x1,y1]?]]: a translucent palette panel drawn right after paint op `op`
    (from `list`), so it covers that photo and everything under it but stays under the text drawn later (user
    2026-12-07 europe p1: "need an overlay on bg image so content is visible"). The box (page points, top-left
    origin) defaults to the page. Adds no Do/sh op, so the other settings' op numbers stay valid."""
    for p, i, hexc, alpha, *box in items:
        rad = float(box[1]) if len(box) > 1 else 0
        page = doc[p - 1]; xref = page_stream(doc, page); data = doc.xref_stream(xref)
        m = ops(data)[i]
        ctm, stack = pymupdf.Matrix(1, 0, 0, 1, 0, 0), []   # CTM at the op: replay q/Q/cm before it
        for t in CTM_TOK.finditer(data, 0, m.end()):
            if t.group(1) == b'q': stack.append(ctm)
            elif t.group(1) == b'Q': ctm = stack.pop() if stack else ctm
            else: ctm = pymupdf.Matrix(*[float(v) for v in t.group(2).split()]) * ctm
        r = pymupdf.Rect(box[0]) if box else page.rect
        h = page.mediabox.height
        pdf = pymupdf.Rect(r.x0, h - r.y1, r.x1, h - r.y0) * ~ctm   # PDF user space -> the op's coordinates
        gs = doc.get_new_xref(); doc.update_object(gs, f'<< /Type /ExtGState /ca {alpha} /CA {alpha} /BM /Normal >>')
        t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState')
        if t == 'xref': doc.xref_set_key(int(v.split()[0]), 'GSoverlay', f'{gs} 0 R')
        else: doc.xref_set_key(page.xref, 'Resources/ExtGState/GSoverlay', f'{gs} 0 R')
        rgb = ' '.join('%.4f' % (int(hexc[k:k + 2], 16) / 255) for k in (1, 3, 5))
        if rad > 0:   # rounded corners (hybrid-wan 2026-12-10: boxes to match the source's rounded cards): 4 Bezier arcs
            q0 = pymupdf.Rect(r.x0, h - r.y1, r.x1, h - r.y0); rad = min(rad, q0.width / 2, q0.height / 2); k = rad * 0.5523
            x0, y0, x1, y1 = q0
            seg = [('m', [(x0 + rad, y0)]), ('l', [(x1 - rad, y0)]), ('c', [(x1 - rad + k, y0), (x1, y0 + rad - k), (x1, y0 + rad)]),
                   ('l', [(x1, y1 - rad)]), ('c', [(x1, y1 - rad + k), (x1 - rad + k, y1), (x1 - rad, y1)]),
                   ('l', [(x0 + rad, y1)]), ('c', [(x0 + rad - k, y1), (x0, y1 - rad + k), (x0, y1 - rad)]),
                   ('l', [(x0, y0 + rad)]), ('c', [(x0, y0 + rad - k), (x0 + rad - k, y0), (x0 + rad, y0)])]
            path = ' '.join(' '.join('%.3f %.3f' % tuple(pymupdf.Point(*pt) * ~ctm) for pt in pts) + ' ' + op for op, pts in seg)
            ins = f' q /GSoverlay gs {rgb} rg {path} h f Q '.encode()
        else:
            ins = f' q /GSoverlay gs {rgb} rg {pdf.x0:.3f} {pdf.y0:.3f} {pdf.width:.3f} {pdf.height:.3f} re f Q '.encode()
        doc.update_stream(xref, data[:m.end()] + ins + data[m.end():])
        print(f'  p{p} op {i}: {hexc} overlay at {alpha:.0%} over {tuple(round(v) for v in r)}')


def shading_stops(doc, items):
    """[[page, op, {"#FF8636": "#144CA7"}]]: the gradient stops of one `sh` op (its own Function objects, followed
    through stitching functions) in a listed colour change; the same colour elsewhere stays (evolving cover floor
    2026-12-07: Royal -> orange plane; the orange cloud sides share that stop and stay)."""
    for pg, op, cmap in items:
        page = doc[pg - 1]; mm = ops(doc.xref_stream(page_stream(doc, page)))
        if op >= len(mm) or mm[op].group(2) not in (b'sh', b'Do'): print(f'  p{pg} op {op}: not a shading, skipped'); continue
        if mm[op].group(2) == b'Do':   # a form holding the gradient (automotive-cx p1 2026-12-14: the cover's black fade, X1)
            t, v = doc.xref_get_key(page.xref, 'Resources/XObject/' + mm[op].group(1).decode())
            sh = re.findall(r'/\w+ (\d+) 0 R', doc.xref_get_key(int(v.split()[0]), 'Resources/Shading')[1]) if t == 'xref' else []
        else:
            t, v = doc.xref_get_key(page.xref, 'Resources/Shading/' + mm[op].group(1).decode())
            sh = [v.split()[0]] if t == 'xref' else []
        if not sh: print(f'  p{pg} op {op}: shading not found'); continue
        # "*": every stop; 4-number stops are CMYK, matched and written as CMYK (RGB = (1-C)(1-K), as warm_gradients)
        rgb = lambda h: [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        pairs = [(None if k == '*' else rgb(k), rgb(w)) for k, w in cmap.items()]
        cmyk_of = lambda b: (lambda k: [1 - q / (1 - k) if k < 1 else 0 for q in b] + [k])(1 - max(b))
        todo, seen, n = [int(x) for x in sh], set(), 0
        while todo:
            x = todo.pop()
            if x in seen: continue
            seen.add(x); ob = doc.xref_object(x)
            todo += [int(r) for r in re.findall(r'(\d+) 0 R', ob) if doc.xref_get_key(int(r), 'FunctionType')[0] != 'null']
            if '/FunctionType 2' not in ob: continue
            def sub(m):
                nonlocal n
                c = [float(q) for q in m.group(2).split()]
                if len(c) not in (3, 4): return m.group(0)
                v = c if len(c) == 3 else [(1 - q) * (1 - c[3]) for q in c[:3]]
                for a, b in pairs:
                    if a is None or all(abs(p_ - q) < 0.01 for p_, q in zip(v, a)):
                        n += 1; return m.group(1) + ' [ ' + ' '.join('%.4f' % q for q in (b if len(c) == 3 else cmyk_of(b))) + ' ]'
                return m.group(0)
            o2 = re.sub(r'(/C[01])\s*\[([^\]]*)\]', sub, ob)
            if o2 != ob: doc.update_object(x, o2)
        print(f'  p{pg} op {op}: {n} gradient stop(s) recoloured')


def blue_lightness(rgb, lo, hi):
    """An RGB colour (0..1) -> the blue between lo and hi (0..1 RGB) at its lightness, as warm_gradients does."""
    import colorsys
    t = min(1, max(0, (colorsys.rgb_to_hls(*rgb)[1] - 0.2) / 0.5))
    return [a + (b - a) * t for a, b in zip(lo, hi)]


assert [round(v, 3) for v in blue_lightness([0.3, 0.3, 0.3], [0, 0, 0], [1, 1, 1])] == [0.2] * 3


def blue_patterns(doc, items, ends):
    """[[page, ["P842", ...]]]: the named gradient patterns of the page's resources go blue, every colour (greys too) by
    its lightness between the two ends (mmx p9 2026-12-14: dark grey icon discs, user "make them blue"). Function
    type 2 ends and 8-bit RGB sampled tables; other function types are reported."""
    lo, hi = ([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in (ends[0], ends[-1]))
    for pg, names in items:
        page = doc[pg - 1]
        for nm in names:
            t, v = doc.xref_get_key(page.xref, f'Resources/Pattern/{nm}')
            if t != 'xref': print(f'  p{pg} pattern {nm}: not found'); continue
            todo, seen, n = [int(v.split()[0])], set(), 0
            while todo:
                x = todo.pop()
                if x in seen: continue
                seen.add(x); ob = doc.xref_object(x)
                todo += [int(r) for r in re.findall(r'(\d+) 0 R', ob)]
                ft = doc.xref_get_key(x, 'FunctionType')[1]
                if ft == '2':
                    o2 = re.sub(r'(/C[01])\s*\[([^\]]*)\]', lambda m: m.group(1) + ' [ ' + ' '.join('%.4f' % q for q in blue_lightness(
                        [float(q) for q in m.group(2).split()], lo, hi)) + ' ]' if len(m.group(2).split()) == 3 else m.group(0), ob)
                    if o2 != ob: doc.update_object(x, o2); n += 1
                elif ft == '0' and doc.xref_get_key(x, 'BitsPerSample')[1] == '8' and len(doc.xref_get_key(x, 'Range')[1].strip('[] ').split()) == 6:
                    st = doc.xref_stream(x)
                    doc.update_stream(x, bytes(round(c * 255) for k in range(0, len(st) - 2, 3) for c in blue_lightness([q / 255 for q in st[k:k + 3]], lo, hi))); n += 1
                elif ft not in ('null', '3'): print(f'  p{pg} pattern {nm}: function xref {x} type {ft} not recoloured')
            print(f'  p{pg} pattern {nm}: {n} function(s) -> blue')


def cmd_apply(src, dst, spec):
    cfg = json.load(open(spec, encoding='utf-8'))
    # pale tints the colour map makes white are white in gradient patterns too: a pale wash kept behind body text
    # pushed Grey below AA and the contrast fix turned it Royal (globalrapide-for-teams p2 2026-12-08)
    cmf = os.path.join(os.path.dirname(os.path.abspath(spec)), 'colour-map.json')
    if os.path.exists(cmf):
        for old, new in (json.load(open(cmf, encoding='utf-8')).get('fill') or {}).items():
            if new.upper() == '#FFFFFF' and min(int(old[i:i + 2], 16) for i in (1, 3, 5)) >= 200:
                cfg.setdefault('pattern_colours', {}).setdefault(old.upper(), '#FFFFFF')
    o = cfg.get('outline', {})
    col = pymupdf.sRGB_to_pdf(int(o.get('color', '#00AAFF')[1:], 16))
    doc = pymupdf.open(src)
    unshare_annots(doc)
    overlay(doc, cfg.get('overlay', []))   # first: it adds no op, so later settings keep the `list` op numbers
    shading_stops(doc, cfg.get('shading_stops', []))
    for pg, idx in cfg.get('grid_paths', []):   # path paint numbers: recolour and text edits keep the paint order
        page = doc[pg - 1]; xref = page_stream(doc, page)
        doc.update_stream(xref, unpaint(doc.xref_stream(xref), set(idx))); print(f'  p{pg} grid layers removed: {len(idx)} paths')
    page = None   # a Page kept alive caches its links: a later move's new link /Rects were lost (pricing list 2026-12-07)
    if cfg.get('warm_gradients'):
        # non-blue gradient ends -> a blue of the same lightness between the two given colours
        # (vayu-edge-brief p1/p2 mosaic glow 2026-12-07: 20 stops from #FF8636 down to #5E403C; user "no orange pattern")
        import colorsys
        # first and last: a user answer is appended to the scripts' pair by the list merge in job.mjs (3 values crashed the
        # build of two delivered PDFs, found by regress 2026-12-07); the answer is the last one
        lo_c, hi_c = ([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in (cfg['warm_gradients'][0], cfg['warm_gradients'][-1]))
        from recolor import non_rgb_shading
        cmy, other = non_rgb_shading(doc)   # DeviceN CMY stops: RGB = 1 - CMY both ways (revenue-cycle p4 2026-12-09: pale pills went peach)
        inv = [False]
        keep = [[int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in cfg.get('warm_keep', [])]
        def warm_sub(m):
            v = [float(t) for t in m.group(2).split()]
            # CMYK stops as RGB and back (ddos-protection p1/p2 2026-12-11: a teal-to-purple CMYK title panel was left)
            cmyk = len(v) == 4 and not inv[0]
            if cmyk: v = [(1 - t) * (1 - v[3]) for t in v[:3]]
            if len(v) != 3: return m.group(0)
            if inv[0]: v = [1 - t for t in v]
            # skin and hair keep their colours (ddos battle story 2026-12-10: a face's #EBBF85..#D27D49 shading went Cobalt)
            if any(max(abs(t - k) for t, k in zip(v, kc)) < 0.01 for kc in keep): return m.group(0)
            hh, ll, ss = colorsys.rgb_to_hls(*v)
            # user 2026-12-07 "only blue as the graphic colours": every saturated non-blue stop (orange, red, green,
            # purple...), not only the warm ones; blues (150-260 deg) and greys keep
            # teal (150-190 deg) is no palette blue: it maps too (user rule "no teal"; ddos-protection 2026-12-11)
            if 190 <= hh * 360 <= 260 or ss < 0.2 or max(v) - min(v) < 0.11: return m.group(0)
            # a pale stop is a light panel, not artwork: white (Cars24 p2 pink card went Cobalt under dark text, 1.1:1)
            if ll >= 0.8: return m.group(1) + (' [ 0 0 0 0 ]' if cmyk else ' [ 0 0 0 ]' if inv[0] else ' [ 1 1 1 ]')
            t = min(1, max(0, (ll - 0.2) / 0.5))
            out = [a + (b - a) * t for a, b in zip(lo_c, hi_c)]
            if cmyk: return m.group(1) + ' [ ' + ' '.join('%.4f' % (1 - c) for c in out) + ' 0 ]'
            return m.group(1) + ' [ ' + ' '.join('%.4f' % ((1 - c) if inv[0] else c) for c in out) + ' ]'
        n = 0
        for x in range(1, doc.xref_length()):
            try: ob = doc.xref_object(x)
            except Exception: continue
            if '/PatternType 2' not in ob and '/FunctionType 2' not in ob or x in other: continue
            inv[0] = x in cmy
            o2 = re.sub(r'(/C[01])\s*\[([^\]]*)\]', warm_sub, ob)
            if o2 != ob: doc.update_object(x, o2); n += 1
        print(f'  warm gradients -> blue: {n} objects')
    blue_patterns(doc, cfg.get('blue_patterns', []), cfg.get('warm_gradients') or ['#003080', '#144CA7'])
    for old, new in cfg.get('pattern_colours', {}).items():
        a, b = [[c / 255 for c in pymupdf.sRGB_to_rgb(int(h[1:], 16))] if False else [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for h in (old, new)]
        n = 0
        for x in range(1, doc.xref_length()):
            try: ob = doc.xref_object(x)
            except Exception: continue
            # the ends sit in the pattern, or in a function object of a shading drawn with `sh` (vayu-edge-brief p4 stack)
            if '/PatternType 2' not in ob and '/FunctionType 2' not in ob: continue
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
        for x in art_by_key(doc, key): gradient_map(doc, x, dark, light, *mode)   # same-size icons share a key
    for key, (y0, y1) in cfg.get('image_keep_rows', {}).items(): keep_rows(doc, image_xref(doc, key), y0, y1)
    for key in cfg.get('crush_black', []): crush_black(doc, image_xref(doc, key))
    drop_shadows(doc, cfg.get('drop_shadows', []))
    if cfg.get('unblend_photos'): unblend_photos(doc)
    # a photo laid over a band in Overlay turns electric blue (#0050F0) once the band is Royal (Burjeel p2 2026-12-08):
    # Soft Light keeps the picture's texture between Royal and Cobalt
    # only on a page whose band picture was set to plain Royal: over a light band Overlay is right (TataCliq p2)
    n = 0; royal = {x for k, v in cfg.get('gradient_images', {}).items() if v[0] == v[1] for x in art_by_key(doc, k)}
    for page in doc:
        if not royal & {im[0] for im in page.get_images(full=True)}: continue
        t, v = doc.xref_get_key(page.xref, 'Resources/ExtGState')
        host = int(v.split()[0]) if t == 'xref' else page.xref; pre = '' if t == 'xref' else 'Resources/ExtGState/'
        for name in doc.xref_get_keys(host) if t == 'xref' else re.findall(r'/([^\s/]+)\s+\d+ 0 R', v):
            g = doc.xref_get_key(host, pre + name)
            if g[0] == 'xref' and doc.xref_get_key(int(g[1].split()[0]), 'BM')[1] == '/Overlay':
                doc.xref_set_key(int(g[1].split()[0]), 'BM', '/SoftLight'); n += 1
    if n: print(f'  {n} Overlay blend state(s) -> Soft Light')
    # old izo/vayu logos leave the page first: deleted, never painted over (user 2026-12-04). Before any move: a box
    # moved into the logo's place went with it (pricing list 2026-12-07: the footer CTA moved to the margin lost its button)
    for pg, box, kind, *_ in cfg.get('remove_logo', []):
        print(f'  p{pg} izo logo removed ({kind}): {remove_logo(doc[pg - 1], pymupdf.Rect(box), kind)}')
    # "label": [[page, [x0,y0,x1,y1], "text"]]: a removed legacy logo's card takes the new name (red-cross p3 2026-12-09:
    # the Kaleyra logo left an empty diagram card). Royal Trebuchet bold, centred, at most 2 lines; needs a change-map
    # row "(image text)" -> text so the content check expects the words
    for pg, box, text in cfg.get('label', []):
        page, r = doc[pg - 1], pymupdf.Rect(box); font = pymupdf.Font(fontfile='C:/Windows/Fonts/trebucbd.ttf')
        words = text.split(); lines = [text]
        if font.text_length(text, 0.42 * r.height) > 0.9 * r.width:   # two lines, split nearest the middle
            k = min(range(1, len(words)), key=lambda k: abs(font.text_length(' '.join(words[:k]), 1) - font.text_length(' '.join(words[k:]), 1)))
            lines = [' '.join(words[:k]), ' '.join(words[k:])]
        fs = min(0.42 * r.height / len(lines), 0.85 * r.width / max(font.text_length(l, 1) for l in lines))
        for i, l in enumerate(lines):
            y = (r.y0 + r.y1) / 2 + (i - (len(lines) - 1) / 2) * 1.2 * fs + 0.35 * fs
            page.insert_text(((r.x0 + r.x1 - font.text_length(l, fs)) / 2, y), l, fontsize=fs, fontname='TrebucBd',
                             fontfile='C:/Windows/Fonts/trebucbd.ttf', color=ROYAL_RGB)
        print(f'  p{pg} label "{text}" in {box}')
    hide_removed(doc, cfg)
    move_boxes(doc, cfg.get('move', []))
    for pno, box, dx, dy in cfg.get('move', []):   # social tiles / buttons inside a moved box move with it (pricing footer)
        for k in ('social_tiles', 'white_buttons'):
            cfg[k] = [[pg, [a[0] + dx, a[1] + dy, a[2] + dx, a[3] + dy] if pg == pno and pymupdf.Rect(a) in pymupdf.Rect(box) + (-1, -1, 1, 1) else a, *r]
                      for pg, a, *r in cfg.get(k, [])]
    for pg, y0, *rest in cfg.get('recolour_blue', []):
        recolour_blue(doc, pg, y0, *(rest[:1]))
    if cfg.get('ps_ramps'): ps_ramps(doc, *cfg['ps_ramps'])   # [light, dark]
    for u in cfg.get('untint_bg', []): untint_bg(doc, *(u if isinstance(u, list) else [u]))   # page or [page, [keep boxes]]
    for pg, dark, light, *rest in cfg.get('clean_bg_grid', []):
        clean_bg_grid(doc, pg, dark, light, *rest)
    for pg, sx, sy, xo, yo, dark, light in cfg.get('degrid_tint', []):
        degrid_tint(doc, pg, sx, sy, xo, yo, dark, light)
    replace_images(doc, cfg.get('replace_images', []))
    clean_footer_band(doc, cfg.get('clean_footer_band', []))
    # social icons are drawn as vectors at the very end (social_vector): nothing is written into a picture any more
    wb, soc = cfg.get('white_buttons', []), [pymupdf.Rect(b) for _, b, *_ in cfg.get('social_tiles', [])]
    if True:   # a light band recoloured dark (ramp picture or vector band): its white button had gone Azure (kaleyra-ai p4, sbcaas p5 2026-12-08)
        wb = wb + [a for a in button_areas(doc) if not any(a[0] == b[0] and (pymupdf.Rect(a[1]) & pymupdf.Rect(b[1])).get_area() > 0 for b in wb)
                   and not any((pymupdf.Rect(a[1]) & s).get_area() > 0 for s in soc)]
    white_buttons(doc, [a for a in wb if a[:2] not in cfg.get('social_tiles', [])])   # an icon once
    navy_on_gradient(doc, cfg)
    blend_images(doc, cfg.get('blend_images', []))
    for pg, key in cfg.get('straight_clip', []): straight_clip(doc, pg, key)   # before feather: the fade needs the straight box
    for key, px in cfg.get('soft_white_edge', {}).items(): soft_white_edge(doc, key, px)
    for key, px in cfg.get('feather', {}).items(): feather(doc, key, px)
    for key in cfg.get('blue_images', []):
        for x in art_by_key(doc, key): print(f'  image {key}: {blue_pixels(doc, x, cfg.get("blue_keep", {}).get(key, ()), cfg.get("blue_only", {}).get(key, ()))} non-blue pixels -> Cobalt hue')
    for key in cfg.get('hue_shift', []):
        for x in art_by_key(doc, key): print(f'  image {key}: {hue_shift(doc, x)} teal pixels -> Cobalt')
    for page in doc:
        p = page.number + 1
        link_matches = [str(x).casefold() for x in cfg.get('remove_link_matches', [])]
        for link in list(page.get_links()):
            target = ' '.join(str(link.get(k, '') or '') for k in ('uri', 'file', 'name', 'nameddest')).casefold()
            if link_matches and any(x in target for x in link_matches):
                page.delete_link(link)
                print(f"  p{p} removed unportable link matching {next(x for x in link_matches if x in target)}")
        # after insert_link get_links() is stale (xref 0) until reload: trim_links then wiped the new link (fraud-prevention p2)
        if cfg.get('dedupe_links'): dedupe_links(page); page = doc.reload_page(page)
        if cfg.get('trim_links'): trim_links(page)
        for pg, box, spec in cfg.get('chart_marks', []):
            if pg == p: print(f'  p{p} chart marks {spec}: {chart_marks(page, box, spec)} path(s)')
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
        for pg, txt, dx, dy, *k in cfg.get('move_text', []):
            if pg != p: continue
            txt, at = txt if isinstance(txt, list) else (txt, None)   # [text, baseline y]: one of several equal texts (always-game p5 2026-12-15: the bullets)
            sp = [dict(s, dir=l['dir']) for b in page.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip() == txt and (at is None or abs(s['origin'][1] - at) < 2)]
            if not sp:   # part of a span (mes-brochure p2 2026-12-15: three diagram tiles' labels read as one line)
                for s in (s for b in page.get_text('rawdict')['blocks'] for l in b.get('lines', []) for s in [dict(s, dir=l['dir']) for s in l['spans']]):
                    i = ''.join(c['c'] for c in s['chars']).find(txt)
                    if i < 0: continue
                    cs = s['chars'][i:i + len(txt)]
                    sp.append(dict(s, text=txt, origin=cs[0]['origin'], bbox=(cs[0]['bbox'][0] + 0.1, s['bbox'][1], cs[-1]['bbox'][2] - 0.1, s['bbox'][3])))
            assert len(sp) == 1, f'move_text: {len(sp)} spans match {txt!r} on p{p}'
            sp = sp[0]
            # keep the span's own direction (AI-first p3 2026-12-07: vertical "VALUE CREATION" was re-set horizontally)
            rot = round(math.degrees(math.atan2(-sp['dir'][1], sp['dir'][0]))) % 360
            # a thin strip for level text: the full box took the lines it overlaps (fan-engagement p3 2026-12-15)
            page.add_redact_annot(band(sp['bbox'][0], sp['bbox'][2], sp, 0.2) if rot == 0 else pymupdf.Rect(sp['bbox']), cross_out=False)
            redact_keep_links(page, keep_invisible=True, images=0, graphics=0)
            bold = bool(sp['flags'] & 16)
            f = 'trebucbd.ttf' if bold else 'trebuc.ttf'
            page.insert_text((sp['origin'][0] + dx, sp['origin'][1] + dy), sp['text'], fontsize=sp['size'] * (k[0] if k else 1), fontname='TrebMB' if bold else 'TrebMR',
                             fontfile='C:/Windows/Fonts/' + f, color=pymupdf.sRGB_to_pdf(sp['color']), rotate=rot)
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
        rem -= cards   # an op made a card is not also removed (evolving p3 2026-12-07: washes went plain white, no outline)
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
    for page in doc:                          # last: the glyph is measured against the final (solid) band
        for pg, box, bg, *sc in cfg.get('white_icons', []):
            if pg == page.number + 1: print(f'  p{pg} {white_icons(page, pymupdf.Rect(box), bg, *sc)} tiled icons -> plain white')
    page = None   # the loop's last Page kept alive dropped the links re-inserted on a fresh one (gen-ai p4 2026-12-07: 4 social links lost)
    social_vector(doc, cfg.get('social_tiles', []))
    src_pdf = pathlib.Path(src).resolve().parents[1] / '00-source/source.pdf'
    if src_pdf.exists(): realign_underlines(doc, pymupdf.open(src_pdf))
    lb = cfg.get('logo_band')   # a list: one placement per set of pages (leonardo 2026-12-10: where each Kaleyra logo was)
    for c in (lb if isinstance(lb, list) else [lb] if lb else []):
        if src_pdf.exists(): logo_band(doc, pymupdf.open(src_pdf), c)
    for item in cfg.get('outline_rects', []):
        pg, box, *style = item
        if not 1 <= pg <= len(doc): continue
        r = pymupdf.Rect(box)
        if r.is_empty or r.width < 2 or r.height < 2: continue
        opt = style[0] if style else {}
        ink = opt.get('color', '#00AAFF')
        col = tuple(int(ink[i:i + 2], 16) / 255 for i in (1, 3, 5))
        doc[pg - 1].draw_rect(r, color=col,
                              width=opt.get('width', 0.75),
                              radius=opt.get('radius', 8) / min(r.width, r.height))
    picture_text(doc, cfg.get('picture_text', []))
    doc.save(dst, garbage=3, deflate=True)
    print('design ->', dst)


def wipe_light_text(a, delta=40, grow=2):
    """a: HxWx3 float pixels of a strip with light text on a darker background. The text pixels (lighter by `delta` than
    the row's background, read in the strip's left and right margins, grown by `grow` px for anti-aliasing) are filled
    along each row from the nearest background pixels on either side, so gradients and art between the words stay.
    The margins, not the whole row: a heading row is mostly letters (p2 heading left traces of the old crossbars)."""
    lum = a @ np.array([0.299, 0.587, 0.114])
    e = max(4, a.shape[1] // 60)
    m = lum > np.median(np.hstack([lum[:, :e], lum[:, -e:]]), axis=1, keepdims=True) + delta
    for _ in range(grow):
        m = m | np.roll(m, 1, 0) | np.roll(m, -1, 0) | np.roll(m, 1, 1) | np.roll(m, -1, 1)
    out = a.copy(); xs = np.arange(a.shape[1])
    for y in range(a.shape[0]):
        k = ~m[y]
        if m[y].any() and k.sum() >= 2:
            for c in range(3): out[y, m[y], c] = np.interp(xs[m[y]], xs[k], a[y, k, c])
    return out


def wipe_selftest():
    a = np.full((10, 40, 3), 30.0); a[:, :, 2] = np.linspace(60, 120, 40); a[3:7, 10:20] = 255   # white bar on a gradient
    out = wipe_light_text(a, grow=1)
    assert out.max() < 130 and abs(out[5, 15, 2] - np.linspace(60, 120, 40)[15]) < 8, out[5, 15]
    a[4, 6:36] = 255   # a row that is mostly letters (heading crossbar) is still wiped
    assert wipe_light_text(a, grow=1)[4, 20].max() < 130


def picture_text(doc, items):
    """Wording that is pixels of a flat page picture (RoamPulse brochure 2026-12-14: every page one JPEG, user: "dont
    change image only text"). The picture is never edited: for each `wipe` box a copy of that strip with its light text
    wiped out (wipe_light_text) is placed on top, then `rects` (a badge) and the new `lines` as live Trebuchet text.
      {"page": 1, "wipe": [[x0,y0,x1,y1]], "rects": [{"box": [...], "fill": "#00AAFF", "radius": 0.2}],
       "lines": [{"text": "...", "x": 37, "y": 576, "size": 11, "bold": false, "color": "#FFFFFF"}],
       "links": [{"box": [...], "uri": "https://..."}]}
    shortcut: light text on a darker ground only; dark text on a light ground needs the opposite mask."""
    for it in items:
        page = doc[it['page'] - 1]
        for box in it.get('wipe', []):
            r = pymupdf.Rect(box); shot = page.get_pixmap(clip=r, dpi=300, alpha=False)
            a = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.width, 3).astype(np.float64)
            out = wipe_light_text(a).round().clip(0, 255).astype(np.uint8)
            page.insert_image(r, pixmap=pymupdf.Pixmap(pymupdf.csRGB, shot.width, shot.height, out.tobytes(), False))
        for rc in it.get('rects', []):
            r = pymupdf.Rect(rc['box']); col = tuple(int(rc['fill'][i:i + 2], 16) / 255 for i in (1, 3, 5))
            page.draw_rect(r, color=None, fill=col, radius=rc.get('radius'))
        for ln in it.get('lines', []):
            b = ln.get('bold', False); col = ln.get('color', '#FFFFFF')
            page.insert_text((ln['x'], ln['y']), ln['text'], fontsize=ln['size'], fontname='TrebPB' if b else 'TrebPR',
                             fontfile='C:/Windows/Fonts/' + ('trebucbd.ttf' if b else 'trebuc.ttf'),
                             color=tuple(int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)))
        for lk in it.get('links', []):
            page.insert_link({'kind': pymupdf.LINK_URI, 'from': pymupdf.Rect(lk['box']), 'uri': lk['uri']})
        print(f"  p{it['page']} picture text: {len(it.get('wipe', []))} strips wiped, {len(it.get('lines', []))} lines set")


def _light(hexcol):
    """A picture whose mean colour is light (luminance over 0.6)."""
    if not (isinstance(hexcol, str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', hexcol)): return False
    r, g, b = (int(hexcol[i:i + 2], 16) / 255 for i in (1, 3, 5)); return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.6


def decide(objs, cands, look, cfg):
    """The Look step's confident decisions -> design.json settings (cfg is changed in place). Returns (applied, open):
    open = what no setting can do yet or the agent was not sure of; it goes to the Check step / the user, never guessed.
    remove -> `remove` (a top-level op) or `grid_paths` (a path); royal / blue -> `gradient_images` (a picture) or `solid`;
    recolour -> `blue_images` + `blue_keep` (a picture: non-blue pixels only, boxed logos kept);
    label -> the wording of that page's picture button in `white_buttons`.
    shortcut: a part inside a form (id with "/") has no setting yet and is reported open; add one when the pilots need it."""
    by = {o['id']: o for o in objs}; members = {c['id']: c['members'] for c in cands}; done, left = [], []
    for d in look.get('decisions', []):
        act = d.get('action')
        if d.get('label'):
            for b in cfg.get('white_buttons', []):
                if b[0] == by.get(d['id'], {}).get('page') and len(b) == 2: b.append(d['label']); done.append(f"{d['id']} button label \"{d['label']}\"")
        if act == 'keep':
            # a confident keep outranks the scripts' own `remove` / `card` for that layer (flexible-suite p2/p3 2026-12-09:
            # propose dropped two near-white full-page pictures that held the cards, bullets and button; Look had said keep)
            if d.get('confident'):
                for oid in members.get(d['id'], [d['id']]):
                    o = by.get(oid)
                    if o and isinstance(o.get('op'), int) and any(r[:2] == [o['page'], o['op']] for r in cfg.get('remove', []) + cfg.get('card', [])):
                        for k in ('remove', 'card'): cfg[k] = [r for r in cfg.get(k, []) if r[:2] != [o['page'], o['op']]]
                        cfg.setdefault('keep_ops', []).append([o['page'], o['op']]); done.append(f'{oid} keep (scripts wanted it removed)')
            continue
        if act == 'ask' or not d.get('confident'): left.append(f"{d['id']} {act}: {d.get('why', '')}"); continue
        for oid in members.get(d['id'], [d['id']]):
            o = by.get(oid)
            if not o or '/' in oid: left.append(f'{oid} {act}: no setting for a part inside a form'); continue
            pg, op = o['page'], o['op']
            if act == 'remove' and isinstance(op, int): cfg.setdefault('remove', []).append([pg, op])
            elif act == 'remove':
                row = next((r for r in cfg.setdefault('grid_paths', []) if r[0] == pg), None) or cfg['grid_paths'].append([pg, []]) or cfg['grid_paths'][-1]
                row[1] = sorted(set(row[1]) | {int(op[1:])})
            elif act == 'blue' and o.get('image') and _light(o.get('colour')):
                # a light picture (white page background with a few rules, flexible-suite p1 2026-12-09) under a Royal->Azure
                # ramp turns flat Azure: only its non-blue pixels go blue, white stays white
                if o['image'] not in cfg.setdefault('blue_images', []): cfg['blue_images'].append(o['image'])
            elif act in ('royal', 'blue') and o.get('image'): cfg.setdefault('gradient_images', {})[f"{o['image']}@{pg}"] = ['#003080', '#003080' if act == 'royal' else '#00AAFF']
            elif act == 'recolour' and o.get('image'):
                # an illustration: only its non-blue pixels turn blue (blue_pixels), white, text and blues stay; the Look
                # step boxes the logos / photo subjects in it that keep their colours (boost p1 2026-12-08: the WhatsApp
                # mark went blue under a whole-picture ramp). Boxes are fractions of the picture, padded 3 %
                if o['image'] not in cfg.setdefault('blue_images', []): cfg['blue_images'].append(o['image'])
                cfg.get('gradient_images', {}).pop(f"{o['image']}@{pg}", None)
                fam = [n for n in d.get('only') or [] if n in HUES]
                if fam: cfg.setdefault('blue_only', {})[o['image']] = fam
                for b in d.get('keep') or []:
                    if isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and -0.01 <= v <= 1.01 for v in b) and b[0] < b[2] and b[1] < b[3]:
                        cfg.setdefault('blue_keep', {}).setdefault(o['image'], []).append([round(max(0, b[0] - .03), 3), round(max(0, b[1] - .03), 3), round(min(1, b[2] + .03), 3), round(min(1, b[3] + .03), 3)])
            elif act == 'royal' and isinstance(op, int): cfg.setdefault('solid', []).append([pg, op, '#003080'])
            elif act == 'blue' and o.get('type') == 'path': pass   # a drawn shape's colour: the colour map turns every non-blue to a blue already
            else: left.append(f'{oid} {act}: no setting for this kind of object'); continue
            done.append(f'{oid} {act}')
    return done, left


def cmd_decide(objects_json, candidates_json, look_json, design_json):
    rd = lambda f: json.load(open(f, encoding='utf-8')); cfg = rd(design_json) if os.path.exists(design_json) else {}
    done, left = decide(rd(objects_json), rd(candidates_json), rd(look_json), cfg)
    json.dump(cfg, open(design_json, 'w', encoding='utf-8'), indent=1)
    print('applied:', *done, sep='\n  '); print('open:', *left, sep='\n  ')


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
    d = pymupdf.open(); pg = d.new_page(); pg.insert_text((100, 110), 'Watch now', fontsize=10)
    for r, u in (((90, 95, 300, 140), 'https://youtube.com/w'), ((90, 300, 114, 324), 'https://x.com/a')):
        pg.draw_rect(r, color=None, fill=(1, 0, 0)) if r[1] == 300 else None; pg.insert_link({'kind': 2, 'from': pymupdf.Rect(r), 'uri': u})
    d = pymupdf.open('pdf', d.tobytes()); social_vector(d, [[1, [90, 95, 300, 140]], [1, [90, 300, 114, 324]]])
    assert 'Watch now' in d[0].get_text() and len(d[0].get_drawings()) >= 2 and not any(dr['rect'].y0 < 200 for dr in d[0].get_drawings())   # a text link is never tiled
    cr = {}; assert decide([dict(id='p1.0', page=1, op=0, image='9x9')], [], {'decisions': [dict(id='p1.0', action='recolour', confident=True, keep=[[.5, .5, .7, .7], [2, 0, 1, 1]])]}, cr) == (['p1.0 recolour'], [])
    assert cr == {'blue_images': ['9x9'], 'blue_keep': {'9x9': [[.47, .47, .73, .73]]}}, cr
    bd = pymupdf.open(); bp = bd.new_page(width=40, height=20); ba = np.zeros((20, 40, 3), np.uint8); ba[:, :20] = (150, 60, 160); ba[:, 20:] = (200, 140, 60)
    bp.insert_image(bp.rect, pixmap=pymupdf.Pixmap(pymupdf.csRGB, 40, 20, ba.tobytes(), False)); bx = bp.get_images()[0][0]
    assert blue_pixels(bd, bx, (), ('purple',)) == 400   # the purple half only; the orange (wood) half stays
    bo = np.frombuffer(pymupdf.Pixmap(bd, bx).samples, np.uint8).reshape(20, 40, 3); assert tuple(bo[5, 30]) == (200, 140, 60) and bo[5, 5][2] > bo[5, 5][0], bo[5, 5]
    ck = {'remove': [[2, 0], [3, 1]], 'card': [[2, 5]]}
    decide([dict(id='p2.0', page=2, op=0, image='9x9', colour='#E5F1F7'), dict(id='p1.0', page=1, op=0, image='9x9', colour='#FAFAFA')], [],
           {'decisions': [dict(id='p2.0', action='keep', confident=True), dict(id='p1.0', action='blue', confident=True)]}, ck)
    assert ck == {'remove': [[3, 1]], 'card': [[2, 5]], 'keep_ops': [[2, 0]], 'blue_images': ['9x9']}, ck
    untint_selftest()
    ps_selftest()
    white_buttons_selftest(); unmatte_selftest(); unshare_selftest()
    _d, _t = pymupdf.open(), pymupdf.open(); _p = _d.new_page(); _t.new_page(width=50, height=50).draw_rect(pymupdf.Rect(0, 0, 50, 50), fill=(1, 0, 0))   # hide_removed: op 0 gone, op 1 stays, count kept
    for _x in (0, 100): _p.show_pdf_page(pymupdf.Rect(_x, 0, _x + 50, 50), _t)
    _c = {'move': [[1, [0, 0, 5, 5], 0, 0]], 'remove': [[1, 0], [2, 3]]}; hide_removed(_d, _c); _m = _d[0].get_pixmap()
    assert _m.pixel(25, 25) == (255, 255, 255) and _m.pixel(125, 25) == (255, 0, 0) and _c['remove'] == [[2, 3]]
    cf ={'white_buttons': [[2, [0, 0, 9, 9]]], 'grid_paths': [[1, [4]]]}
    assert decide([dict(id='p1.3', page=1, op=3), dict(id='p1.k2', page=1, op='k2'), dict(id='p2.0', page=2, op=0, image='10x10'), dict(id='p2.1/k1', page=2, op='k1')],
                  [dict(id='p1.3', members=['p1.3', 'p1.k2'])],
                  {'decisions': [dict(id='p1.3', action='remove', confident=True), dict(id='p2.0', action='blue', confident=True, label='Contact us'),
                                 dict(id='p2.1/k1', action='remove', confident=True), dict(id='p1.k2', action='royal', confident=False)]}, cf)[1].__len__() == 2
    assert cf == {'white_buttons': [[2, [0, 0, 9, 9], 'Contact us']], 'grid_paths': [[1, [2, 4]]], 'remove': [[1, 3]], 'gradient_images': {'10x10@2': ['#003080', '#00AAFF']}}, cf
    {'decide': lambda a: cmd_decide(*a), 'list': lambda a: cmd_list(*a), 'apply': lambda a: cmd_apply(*a), 'objects': lambda a: cmd_objects(*a), 'candidates': lambda a: cmd_candidates(*a),
     'propose': lambda a: print(json.dumps(propose(*a)), file=out)}[sys.argv[1]](sys.argv[2:])
