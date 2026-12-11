"""QA for an in-place rebranded PDF. Runs the repo's content checks and adds PDF-level checks the HTML tools can't do.

  python -P tools/inplace/qa.py jobs/<slug> <out.pdf> [qaDir=jobs/<slug>/02-inplace/qa]

Writes <qaDir>/QA.md (one table, ERROR / WARN / OK per check) and <qaDir>/sheet-pNN.png (source | output, for the
visual design pass with .claude/skills/rebrand-design-qa). Checks:
  content   tools/compare.mjs (every word vs source + approved map)        links   tools/check-pdf.mjs --links
  portal    tools/portal-check.mjs (client rulebook)                       contrast  every text span vs the pixels
  palette   text colours outside the 5 brand colours                                 behind it (WCAG AA)
  overlap   text spans that collide, or run off the page                   linkarea  overlapping link areas (D12)
Exit code 1 when any ERROR.
"""
import json, os, re, subprocess, sys
import numpy as np
import pymupdf

PALETTE = {'#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF'}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def node(*args):
    """(exit code, last output line). Exit 0 = pass, 2 = the check found errors, anything else = the tool failed."""
    r = subprocess.run(['node', *args], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout.strip().splitlines() or [r.stderr.strip() or 'no output'])[-1]


def tool_check(name, report, code_line):
    """A Node check as a gate row: a crash, a missing report or exit != 0 is a fail (FINAL-PLAN §6)."""
    code, line = code_line
    if not os.path.exists(report): return (name, 'fail', f'tool failed, no report (exit {code}): {line}', report)
    return (name, 'pass' if code == 0 else 'fail', line if code in (0, 2) else f'tool failed (exit {code}): {line}', report)


def lum(c):
    c = np.asarray(c, float) / 255
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def ratio(a, b):
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def spans(page):
    for b in page.get_text('dict')['blocks']:
        for ln in b.get('lines', []):
            for s in ln['spans']:
                if s['text'].strip() and s['alpha'] > 0: yield s


def under(patch, col, type3):
    """Background pixels under a span. Redaction leaves Type3 glyphs on the render (from-contact p4 2026-12-08: the
    heading digit '3.' was compared with its own Cobalt pixels, 1.9:1): drop the pixels in the text's own colour."""
    if not type3: return patch
    keep = patch[np.abs(patch.astype(int) - np.array(col)).max(axis=1) > 40]
    return keep if len(keep) >= 0.1 * len(patch) else patch


def type3_fonts(page):
    return {f[3] for f in page.get_fonts() if f[2] == 'Type3'} | {f[4] for f in page.get_fonts() if f[2] == 'Type3'}


assert len(under(np.array([[0, 0, 0]] * 5 + [[255, 255, 255]] * 5, np.uint8), [0, 0, 0], True)) == 5


def background(doc, pno, dpi=96):
    """Page render with all text removed: what the text actually sits on."""
    tmp = pymupdf.open(); tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    p = tmp[0]
    p.add_redact_annot(p.rect)
    p.apply_redactions(images=0, graphics=0, text=0)
    pix = p.get_pixmap(dpi=dpi, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3), dpi / 72


def source_ratios(src):
    """(page index, span text) -> lowest contrast ratio of that text in the source."""
    out = {}
    if not os.path.exists(src): return out
    doc = pymupdf.open(src)
    for page in doc:
        bg, k = background(doc, page.number); t3 = type3_fonts(page)
        for s in spans(page):
            x0, y0, x1, y1 = (int(v * k) for v in s['bbox'])
            patch = bg[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3)
            if not len(patch): continue
            col = [(s['color'] >> sh) & 255 for sh in (16, 8, 0)]
            patch = under(patch, col, s['font'] in t3 or s['font'].startswith('Type3'))
            lb = lum(patch)
            ref = np.percentile(lb, 20) if lum(col) < np.median(lb) else np.percentile(lb, 80)   # the worst part under the text (was reversed: dc p3 table, p4 map labels passed)
            key = (page.number, s['text'].strip())
            out[key] = min(out.get(key, 99), ratio(float(lum(col)), float(ref)))
    return out


def job_scope(job):
    """Colour scope from job.json ('all' | 'none' | text naming sections); default all."""
    f = os.path.join(job, 'job.json')
    return json.load(open(f, encoding='utf-8')).get('colour_scope', 'all') if os.path.exists(f) else 'all'


import collections
def _ncomp(doc, owner, name):
    if name in ('DeviceRGB', 'RGB'): return 3
    if name in ('DeviceGray', 'G'): return 1
    if name in ('DeviceCMYK', 'CMYK'): return 4
    if name == 'Pattern': return 'P'
    t, v = doc.xref_get_key(owner, f'Resources/ColorSpace/{name}')
    if t == 'null':
        rt, rv = doc.xref_get_key(owner, 'Resources')
        if rt == 'xref': t, v = doc.xref_get_key(int(rv.split()[0]), f'ColorSpace/{name}')
    if t == 'null': return 'MISSING'
    if t == 'xref': v = doc.xref_object(int(v.split()[0]))
    v = v.strip()
    if v.startswith('/'): return _ncomp(doc, owner, v[1:].split()[0])
    m = re.match(r'\[\s*/(\w+)', v)
    if not m: return '?'
    k = m.group(1)
    if k == 'ICCBased':
        x = int(re.search(r'(\d+) 0 R', v).group(1)); return int(doc.xref_get_key(x, 'N')[1])
    if k in ('Separation', 'Indexed'): return 1
    if k == 'DeviceN': return v.split(']')[0].count('/') - 1
    if k == 'Pattern': return 'P'
    if k in ('CalRGB', 'Lab'): return 3
    if k == 'CalGray': return 1
    return '?'
TOK_ = re.compile(rb'\((?:\.|[^\()])*\)|/[^\s/\[\]<>()]*|[-+]?\d*\.?\d+|[A-Za-z\'"*]+\*?')
def _cs_fault(doc, owner, data):
    bad = collections.Counter(); cur = {'f': 1, 's': 1}; stack = []; st = []
    for m in TOK_.finditer(data):
        t = m.group()
        if t[:1] in b'/(' or re.fullmatch(rb'[-+]?\d*\.?\d+', t): stack.append(t); continue
        op = t.decode('latin1')
        if op == 'q': st.append(dict(cur))
        elif op == 'Q' and st: cur = st.pop()
        elif op in ('cs', 'CS') and stack: cur['f' if op == 'cs' else 's'] = _ncomp(doc, owner, stack[-1][1:].decode('latin1'))
        elif op in ('rg', 'g', 'k'): cur['f'] = {'rg': 3, 'g': 1, 'k': 4}[op]
        elif op in ('RG', 'G', 'K'): cur['s'] = {'RG': 3, 'G': 1, 'K': 4}[op]
        elif op in ('sc', 'scn', 'SC', 'SCN'):
            n = cur['f' if op[0] == 's' else 's']; nums = [x for x in stack if not x.startswith(b'/')]; names = [x for x in stack if x.startswith(b'/')]
            if n == 'MISSING': bad['colourspace missing'] += 1
            elif n == 'P':
                if not names: bad[f'{op} numbers in Pattern space'] += 1
            elif isinstance(n, int) and (len(nums) != n or names): bad[f'{op} {len(nums)} values{" +name" if names else ""} in {n}-comp space'] += 1
        stack = []
    return bool(bad)


def colour_space_faults(doc):
    """Streams that set a colour with the wrong number of values for the colour space in force (a form drawn inside
    another's colour space counts too: compare with the source's number, never read it alone)."""
    n = sum(_cs_fault(doc, pg.xref, pg.read_contents()) for pg in doc)
    return n + sum(_cs_fault(doc, x, doc.xref_stream(x) or b'') for x in range(1, doc.xref_length()) if doc.xref_get_key(x, 'Subtype')[1] == '/Form')


def main(job, out_pdf, qa=None):
    qa = qa or os.path.join(job, '02-inplace', 'qa')
    os.makedirs(qa, exist_ok=True)
    rows = []
    src_extract = os.path.join(job, '01-analysis', 'source', 'extract.json')
    # a source extract older than the extractor compares in another format (2026-12-08: links by object number -> by page)
    src_pdf = os.path.join(job, '00-source', 'source.pdf')
    if os.path.exists(src_pdf) and (not os.path.exists(src_extract) or os.path.getmtime(src_extract) < max(os.path.getmtime(os.path.join(ROOT, 'tools', f)) for f in ('extract.mjs', 'lib/pdf.mjs'))):
        node('tools/extract.mjs', src_pdf, os.path.dirname(src_extract))
    code, line = node('tools/extract.mjs', out_pdf, os.path.join(qa, 'out'))
    out_extract = os.path.join(qa, 'out', 'extract.json')
    if code or not os.path.exists(out_extract): rows.append(('extract output', 'fail', f'extract failed (exit {code}): {line}', None))
    cmap = os.path.join(job, 'approved-change-map.md')
    rep = lambda f: os.path.join(qa, f)
    for f in ('content-compare.md', 'pdf-checks.md', 'portal.md', 'portal.json'):
        if os.path.exists(rep(f)): os.remove(rep(f))   # a stale report from an earlier run must not count as a pass
    rows.append(tool_check('content', rep('content-compare.md'), node('tools/compare.mjs', src_extract, out_extract, cmap, rep('content-compare.md'))))
    rows.append(tool_check('links + fonts', rep('pdf-checks.md'), node('tools/check-pdf.mjs', src_extract, out_extract, rep('pdf-checks.md'), '--links', '--map', cmap)))
    rows.append(tool_check('portal', rep('portal.json'), node('tools/portal-check.mjs', src_extract, out_extract, rep('portal.md'), cmap)))

    doc = pymupdf.open(out_pdf)
    low, low_src, offpal, clash, linkov = [], [], {}, [], []
    # contrast misses the user accepted, answering the contrast question (decisions.md: "where no approved pair fits the
    # design, ask"): reported as a warning with the user's reason, never silently (sbcaas p3 2026-12-08: Azure map labels)
    cmf = os.path.join(job, '02-inplace', 'colour-map.json')
    accepted = json.load(open(cmf, encoding='utf-8')).get('accept_contrast', []) if os.path.exists(cmf) else []
    src_ratio = source_ratios(os.path.join(job, '00-source', 'source.pdf'))
    src_doc = pymupdf.open(os.path.join(job, '00-source', 'source.pdf')) if os.path.exists(os.path.join(job, '00-source', 'source.pdf')) else None
    src_bg = {}
    # A scanned heading may carry a single searchable text layer beneath its visible
    # raster lettering. In that case the rendered pixels at the text bbox are the
    # lettering itself, not its background. Verify the declared artwork and judge
    # its actual ink/background pair instead of reporting a false 1:1 ratio.
    art_contrast = {}
    art_cfg = os.path.join(job, '02-build', 'auto-config.json')
    if os.path.exists(art_cfg):
        ac = json.load(open(art_cfg, encoding='utf-8'))
        html = [x.get('html', '') for x in ac.get('addHtml', [])]
        for spec in ac.get('searchable_art', []):
            try:
                name, label = spec['image'], spec['text']
                text_i = next(i for i, h in enumerate(html) if label in h and '<div' in h)
                image_i = next(i for i, h in enumerate(html) if name in h and '<img' in h)
                if image_i <= text_i: continue
                file = os.path.join(job, '02-build', name)
                pix = pymupdf.Pixmap(file)
                pixels = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3]
                ink = np.array([int(spec['ink'][i:i + 2], 16) for i in (1, 3, 5)])
                paper = np.array([int(spec['background'][i:i + 2], 16) for i in (1, 3, 5)])
                if (np.all(np.abs(pixels.astype(int) - ink) <= 2, axis=2).sum() < 100
                        or np.all(np.abs(pixels.astype(int) - paper) <= 2, axis=2).sum() < 100): continue
                art_contrast[(spec['page'], label)] = ratio(float(lum(ink)), float(lum(paper)))
            except (KeyError, ValueError, OSError, StopIteration):
                continue
    # two links that already overlap in the source are the source's (shiprocket p1 2026-12-09: the Contact Us button
    # links home, its words link the CPaaS page); dropping one would lose a link, so they are not a D12 failure
    def src_pair(pno, u, v):
        if not src_doc or pno >= len(src_doc): return False
        L = src_doc[pno].get_links()
        return any({a.get('uri'), b.get('uri')} == {u, v} and (a['from'] & b['from']).get_area() > 1 for i, a in enumerate(L) for b in L[i + 1:])
    for page in doc:
        bg, k = background(doc, page.number)
        ss = list(spans(page)); t3 = type3_fonts(page)
        for s in ss:
            x0, y0, x1, y1 = (int(v * k) for v in s['bbox'])
            patch = bg[max(0, y0):max(y0 + 1, y1), max(0, x0):max(x0 + 1, x1)].reshape(-1, 3)
            if not len(patch): continue
            col = [(s['color'] >> sh) & 255 for sh in (16, 8, 0)]
            patch = under(patch, col, s['font'] in t3 or s['font'].startswith('Type3'))
            lb = lum(patch)
            # judge against the worst 20 % of the background, like contrast-check.mjs
            ref = np.percentile(lb, 20) if lum(col) < np.median(lb) else np.percentile(lb, 80)   # the worst part under the text (was reversed: dc p3 table, p4 map labels passed)
            r = ratio(float(lum(col)), float(ref))
            large = s['size'] >= 18 or (s['size'] >= 14 and (s['flags'] & 16 or 'Bold' in s['font']))
            need = 3.0 if large else 4.5
            r = max(r, art_contrast.get((page.number + 1, s['text'].strip()), 0))
            if r < need:
                was = src_ratio.get((page.number, s['text'].strip()))
                if was is None and src_doc is not None and page.number < len(src_doc):
                    # renamed/re-wrapped line (europe 2026-12-07): the same colour on the source's background in the same box
                    if page.number not in src_bg: src_bg[page.number] = background(src_doc, page.number)
                    sb, sk = src_bg[page.number]
                    sp = sb[max(0, int(s['bbox'][1] * sk)):max(int(s['bbox'][1] * sk) + 1, int(s['bbox'][3] * sk)),
                            max(0, int(s['bbox'][0] * sk)):max(int(s['bbox'][0] * sk) + 1, int(s['bbox'][2] * sk))].reshape(-1, 3)
                    if len(sp):
                        sl = lum(sp); was = ratio(float(lum(col)), float(np.percentile(sl, 20) if lum(col) < np.median(sl) else np.percentile(sl, 80)))
                item = f"p{page.number + 1} {r:.1f}:1 (needs {need}) '{s['text'].strip()[:40]}'"
                # same text, no worse than in the source: not caused by the rebrand (e.g. white page numbers on a photo)
                ok = next((x for x in accepted if x.get('page') == page.number + 1 and pymupdf.Rect(x['bbox']).contains(pymupdf.Point(s['origin']))
                           and '#%06X' % s['color'] == x.get('colour', '').upper()), None)
                if was is not None and r >= was - 0.2: low_src.append(item + f' (source {was:.1f}:1)')
                elif ok: low_src.append(item + f" (accepted by the user: {ok.get('why', 'answered')})")
                else: low.append(item)
            h = '#%02X%02X%02X' % tuple(col)
            # one step off is how a palette colour reads back after it was written with 3 decimals (#144CA7 -> #134BA6,
            # #717171 -> #707070: 5 jobs failed on it, 2026-12-07); the eye cannot tell, the gate must not
            if not any(all(abs(c - int(q[i:i + 2], 16)) <= 2 for c, i in zip(col, (1, 3, 5))) for q in PALETTE): offpal.setdefault(h, []).append(f"p{page.number + 1} '{s['text'].strip()[:30]}'")
            if s['bbox'][2] > page.rect.width - 5 or s['bbox'][0] < 5:
                clash.append(f"p{page.number + 1} off page edge: '{s['text'].strip()[:40]}'")
        boxes = [pymupdf.Rect(s['bbox']) for s in ss]
        for i, a in enumerate(boxes):
            for j in range(i + 1, len(boxes)):
                inter = a & boxes[j]
                if inter.is_valid and inter.width > 2 and inter.height > 0.5 * min(a.height, boxes[j].height) \
                        and ss[i]['text'].strip() != ss[j]['text'].strip():
                    clash.append(f"p{page.number + 1} text overlaps: '{ss[i]['text'].strip()[:25]}' / '{ss[j]['text'].strip()[:25]}'")
        links = page.get_links()
        for i, a in enumerate(links):
            for b in links[i + 1:]:
                if (a['from'] & b['from']).get_area() > 1 and not src_pair(page.number, a.get('uri'), b.get('uri')):
                    linkov.append(f"p{page.number + 1} {a.get('uri')} / {b.get('uri')}")
    cfg = json.load(open(os.path.join(job, '02-inplace', 'colour-map.json'), encoding='utf-8')) if os.path.exists(os.path.join(job, '02-inplace', 'colour-map.json')) else {}
    keep = {k.upper() for k in cfg.get('keep', [])}           # approved exceptions (logos, flagged colours answered "keep")
    scope = job_scope(job)
    cm_md = open(cmap, encoding='utf-8').read() if os.path.exists(cmap) else ''
    asked = set(re.findall(r'^\| Q-\d+ \| colour \| Colour (#[0-9A-F]{6}) .*\| OPEN', cm_md, re.M))   # open client question: gated there
    offpal = {k: v for k, v in offpal.items() if k not in keep | asked}
    rows.append(('contrast (WCAG AA)', 'fail' if low else 'warning' if low_src else 'pass',
                 f'{len(low)} text spans below AA (worse than the source), e.g. ' + '; '.join(low[:6]) if low
                 else f'{len(low_src)} spans below AA as in the source or accepted by the user, e.g. ' + '; '.join(low_src[:3]) if low_src else 'all text spans pass AA', None))
    rows.append(('text palette', 'not_applicable' if scope == 'none' else 'fail' if offpal else 'pass',
                 f'{len(offpal)} off-palette text colours: ' + ', '.join(offpal) if offpal else 'all text in palette colours', None))
    rows.append(('overlap / overflow', 'warning' if clash else 'pass', f'{len(clash)} found' if clash else 'none', None))
    rows.append(('link areas (D12)', 'fail' if linkov else 'pass', f'{len(linkov)} overlapping' if linkov else 'no overlaps', None))
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # -P drops the script dir
    from logos import find
    left = find(out_pdf)   # matched by ink shape, so a recoloured logo still counts; a covered one would not render
    # a weak match the source doesn't have is recoloured art, not a logo: a logo can't appear from nowhere and real ones
    # score 0.88-1.0 (multichannel p1 2026-12-09: the cover's blue wave blob, 0.61)
    if left and src_doc is not None:
        had = find(src_doc.name)
        left = [l for l in left if l[3] >= 0.8 or any(h[0] == l[0] and pymupdf.Rect(h[1]).intersects(pymupdf.Rect(l[1])) for h in had)]
    dj = os.path.join(job, '02-inplace', 'design.json')
    # an image logo whose box holds no real image any more is gone: a logo on a photo leaves photo ink that still
    # resembles its reference (kotak p1 "vayu | Cloud")
    gone = lambda pg, box: not any(i[2] > 1 and i[3] > 1 and any(pymupdf.Rect(box).contains(r) for r in doc[pg - 1].get_image_rects(i[0]))
                                   for i in doc[pg - 1].get_images(full=True))
    img_boxes = [(pg, box) for pg, box, kind, *_ in (json.load(open(dj, encoding='utf-8')).get('remove_logo', []) if os.path.exists(dj) else [])
                 if kind == 'image']
    left = [l for l in left if not any(l[0] == pg and pymupdf.Rect(l[1]).intersects(pymupdf.Rect(box) + (-2, -2, 2, 2)) and gone(pg, pymupdf.Rect(box) + (-2, -2, 2, 2))
                                       for pg, box in img_boxes)]
    for pg, box, *_ in (json.load(open(dj, encoding='utf-8')).get('remove_logo', []) if os.path.exists(dj) else []):
        b = pymupdf.Rect(box)   # a fill drawn over the old logo's box = a patch, not a removal
        # a shape the source already has there is the logo's own backdrop (mobile-first p16 2026-12-08: the white hub
        # disc of the diagram under the removed Kaleyra mark), not a patch
        was = [d['rect'] for d in src_doc[pg - 1].get_drawings()] if src_doc and pg <= len(src_doc) else []
        if pg <= len(doc) and any(d.get('fill') and d['rect'].contains(b) and d['rect'].get_area() < 4 * b.get_area()
                                  and not any(max(abs(u - v) for u, v in zip(d['rect'], w)) < 1 for w in was)
                                  for d in doc[pg - 1].get_drawings()):
            left.append([pg, box, 'patch over it', 0])
    rows.append(('old izo logos removed', 'fail' if left else 'pass',
                 '; '.join(f'p{p} {k} at {b}' for p, b, k, _ in left) if left else 'none left', None))

    # no colour set with the wrong number of values for its colour space, beyond what the source has: a `Q` too many
    # (drop-shadow removal) left colours without their space and Acrobat refused the Retail deck (2026-12-08, "An error
    # exists on this page") while MuPDF and pdf.js rendered it without a word
    odd = colour_space_faults(doc) - (colour_space_faults(src_doc) if src_doc else 0)
    rows.append(('colour operators valid', 'fail' if odd > 0 else 'pass',
                 f'{odd} drawing stream(s) set colours their colour space cannot take: Acrobat will not show the page' if odd > 0 else 'as in the source', None))

    # palette only (user 2026-12-08: "we can't have any other colour than the accepted palette"): red/orange/yellow ink
    # left outside photographs and small marks (logos). shortcut: a warning for the Check step, not a fail, until the
    # photo/logo exclusion has proved itself on live jobs; then make it a fail.
    from design import objects
    obs = objects(doc) if scope != 'none' else []; warm = []
    for page in (doc if scope != 'none' else []):
        px = page.get_pixmap(dpi=50, alpha=False); a = np.frombuffer(px.samples, np.uint8).reshape(px.height, px.width, 3).astype(np.float32) / 255
        mx, mn = a.max(2), a.min(2); m = ((mx - mn) / np.maximum(mx, 1e-6) > 0.45) & (mx > 0.35) & (a[..., 0] > a[..., 2] + 0.15) & (a[..., 0] >= a[..., 1] * 0.9)
        k = 50 / 72
        for o in obs:
            if o['page'] == page.number + 1 and (o.get('photo') or o['role'] == 'small mark'):
                m[max(0, int(o['bbox'][1] * k)):int(o['bbox'][3] * k) + 1, max(0, int(o['bbox'][0] * k)):int(o['bbox'][2] * k) + 1] = False
        if m.mean() > 0.0015:
            ys, xs = np.nonzero(m); warm.append(f'p{page.number + 1} {100 * m.mean():.1f}% of the page at {[round(v / k) for v in (xs.min(), ys.min(), xs.max(), ys.max())]}')
    rows.append(('graphics palette', 'not_applicable' if scope == 'none' else 'warning' if warm else 'pass',
                 'warm (red/orange/yellow) ink outside photos and logos: ' + '; '.join(warm) if warm else 'no warm ink outside photos and logos', None))

    src = pymupdf.open(os.path.join(job, '00-source', 'source.pdf'))
    for i in range(len(doc)):
        sheet = pymupdf.open(); w, h = doc[i].rect.width, doc[i].rect.height
        pg = sheet.new_page(width=2 * w + 10, height=h)
        if i < len(src): pg.show_pdf_page(pymupdf.Rect(0, 0, w, h), src, i)
        pg.show_pdf_page(pymupdf.Rect(w + 10, 0, 2 * w + 10, h), doc, i)
        pg.get_pixmap(dpi=80).save(os.path.join(qa, f'sheet-p{i + 1:02}.png'))

    errors = sum(r[1] == 'fail' for r in rows)
    lines = [f'# QA: {os.path.basename(out_pdf)}', '', f"**Automated checks: {'FAIL' if errors else 'PASS'}** ({errors} failing)", '',
             '| check | status | result | detail |', '|---|---|---|---|']
    for name, st, res, det in rows:
        lines.append(f"| {name} | {st.upper()} | {res} | {os.path.basename(det) if det else ''} |")
    json.dump({'pdf': out_pdf, 'checks': [dict(name=n, status=st, detail=res, report=det) for n, st, res, det in rows],
               'low_contrast': low, 'low_contrast_as_source': low_src, 'off_palette': offpal, 'overlap': clash, 'link_overlap': linkov},
              open(os.path.join(qa, 'qa.json'), 'w', encoding='utf-8'), indent=1)
    for title, items in (('Low contrast', low), ('Off-palette text', [f'{k}: {", ".join(v[:4])}' for k, v in offpal.items()]),
                         ('Overlap / overflow', clash), ('Overlapping links', linkov)):
        if items: lines += ['', f'## {title}', *[f'- {t}' for t in items[:60]]]
    lines += ['', 'Visual pass: walk every sheet-pNN.png (left source, right output) against rules D1-D12 of '
              '.claude/skills/rebrand-design-qa/SKILL.md and add the Design QA table below.']
    open(os.path.join(qa, 'QA.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('\n'.join(lines[:6 + len(rows)]))
    return errors


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')         # node results carry '→'; the Windows console default can't print it
    sys.exit(1 if main(*sys.argv[1:4]) else 0)
