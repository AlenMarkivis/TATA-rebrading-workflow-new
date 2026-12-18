"""Light redesign, step 1 (scripts only): what the template is filled from.

  python -P -E tools/light/extract.py jobs/<slug> [lightDir=jobs/<slug>/03-build/light]

Writes in lightDir:
  text.json     per page: text lines (bbox, size, bold, colour) and links; a page whose text is drawn as shapes
                (outlined) is read by OCR instead (ocr: true, lines without bbox)
  assets.json   artwork found on the pages: images, full-page background pictures, icons, QR codes, each a PNG in a/
                  a/<id>.png       as in the source (photos, logos, illustrations: their colours kept)
                  a/<id>-ink.png   icons / QR only: the ink on a transparent ground, recoloured Royal (+ Azure accents)
                  a/<id>-white.png icons only: the same ink in white (+ Azure accents), for Royal / Cobalt fills
  pages/pN.png  each source page at 100 dpi, assets.png a numbered sheet of the assets (for the designer agent)

  python -P -E tools/light/extract.py cut jobs/<slug> <page> <x0> <y0> <x1> <y1> [icon|qr|image]
cuts one more asset out of the source page (pt, top-left origin; the 100 dpi page pictures: pt = px x 0.72), adds it to
assets.json as p<page>-cut<N> and prints its id: for an icon the detection missed.

  python -P -E tools/light/extract.py scan <pdf>
prints what the user is told before a light redesign is switched on (JSON): pages, dark pages, pages with outlined text,
pictures, QR codes. No files written.
"""
import json, os, subprocess, sys, zlib, struct
import numpy as np
import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROY, AZ, WHITE = np.array([0, 0x30, 0x80]), np.array([0, 0xAA, 0xFF]), np.array([255, 255, 255])
HEAD, FOOT = 70, 60   # pt: the logo band and the footer strip; artwork there is the old logo / chrome, not content


def save_png(rgba, path):
    """Plain RGBA PNG (pymupdf premultiplies alpha and wraps colours at partial opacity)."""
    h, w = rgba.shape[:2]
    raw = b''.join(b'\0' + r.tobytes() for r in np.clip(rgba, 0, 255).astype(np.uint8))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw, 9)) + ch(b'IEND', b''))


def crop(page, box, zoom):
    pm = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(box), alpha=False)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, 3).astype(float)


def ink(a):
    """Alpha of everything that is not the ground (the crop's border colour) and the un-mixed ink colour."""
    bd = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]); bg = np.median(bd, 0)
    dist = np.sqrt(((a - bg) ** 2).sum(-1))
    al = np.clip((dist - 20) / max(0.55 * dist.max(), 1), 0, 1)
    fg = (a - (1 - al[..., None]) * bg) / np.maximum(al[..., None], 0.05)
    return al, fg


def recolour(al, fg, main):
    """Very light or very dark ink -> the main colour (Royal or white); mid-tone coloured ink -> Azure accent."""
    lum = fg @ [.3, .59, .11]
    acc = (lum > 90) & (lum < 200) & (fg.max(-1) - fg.min(-1) > 40)
    out = np.zeros(al.shape + (4,)); out[..., :3] = main; out[acc, :3] = AZ
    a2 = al.copy(); a2[acc] = np.clip(a2[acc] / 0.7, 0, 1); out[..., 3] = a2 * 255
    return out


def tight(al, thr=0.1):
    ys, xs = np.where(al > thr)
    return (ys.min(), ys.max() + 1, xs.min(), xs.max() + 1) if len(xs) else None


def text_of(page):
    lines = []
    for b in page.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            sp = [s for s in l['spans'] if s['text'].strip()]
            if not sp: continue
            t = ''.join(s['text'] for s in l['spans']).strip(); s0 = max(sp, key=lambda s: len(s['text']))
            lines.append(dict(t=t, bbox=[round(v, 1) for v in l['bbox']], size=round(s0['size'], 1),
                              bold=bool(s0['flags'] & 16) or 'bold' in s0['font'].lower(), colour='#%06X' % s0['color']))
    return lines


def ocr_pages(src, pages, d):
    """OCR (Windows engine) for pages without a text layer: {page: [(line text, [word boxes in pt])]}."""
    od = os.path.join(d, 'ocr'); os.makedirs(od, exist_ok=True)
    for n in pages: src[n - 1].get_pixmap(dpi=300).save(os.path.join(od, f'p{n}.png'))
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', os.path.join(ROOT, 'tools/light/ocr.ps1'), od],
                   check=True, capture_output=True)
    k = 72 / 300; out = {}
    for n in pages:
        L = json.load(open(os.path.join(od, f'p{n}.png.json'), encoding='utf-8-sig')) or []
        if isinstance(L, dict): L = [L]
        out[n] = [(l['t'], [pymupdf.Rect(w['x'] * k, w['y'] * k, (w['x'] + w['w']) * k, (w['y'] + w['h']) * k) for w in (l.get('w') or [])]) for l in L]
    return out


def blobs(page, words):
    """Icons and QR codes as the page shows them (vector, raster or inside a picture): compact marks that stand out
    from their surroundings and are not text. Returns [(rect, 'icon' | 'qr')]."""
    z = 3; a = crop(page, page.rect, z).astype(np.float32); h, w = a.shape[:2]; k = 45
    ii = np.zeros((h + 1, w + 1, 3), np.float32); ii[1:, 1:] = a.cumsum(0).cumsum(1)
    y0, y1 = np.clip(np.arange(h) - k, 0, h), np.clip(np.arange(h) + k + 1, 0, h)
    x0, x1 = np.clip(np.arange(w) - k, 0, w), np.clip(np.arange(w) + k + 1, 0, w)
    mean = (ii[y1][:, x1] - ii[y0][:, x1] - ii[y1][:, x0] + ii[y0][:, x0]) / ((y1 - y0)[:, None] * (x1 - x0)[None, :])[..., None]
    ink = np.sqrt(((a - mean) ** 2).sum(-1)) > 45
    for r in words: ink[max(0, int(r.y0 * z) - 3):int(r.y1 * z) + 3, max(0, int(r.x0 * z) - 3):int(r.x1 * z) + 3] = False
    H, W = h // z, w // z
    cells = ink[:H * z, :W * z].reshape(H, z, W, z).any((1, 3))
    grow = cells.copy()
    for dy in (-2, -1, 1, 2):
        for dx in (-2, -1, 0, 1, 2):
            grow[max(dy, 0):H + min(dy, 0), max(dx, 0):W + min(dx, 0)] |= cells[max(-dy, 0):H - max(dy, 0), max(-dx, 0):W - max(dx, 0)]
    lab = np.zeros((H, W), np.int32); out = []; n = 0
    for sy, sx in zip(*np.nonzero(grow)):
        if lab[sy, sx]: continue
        n += 1; lab[sy, sx] = n; st = [(sy, sx)]; ys = []; xs = []
        while st:
            y, x = st.pop(); ys.append(y); xs.append(x)
            for yy, xx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= yy < H and 0 <= xx < W and grow[yy, xx] and not lab[yy, xx]: lab[yy, xx] = n; st.append((yy, xx))
        r = pymupdf.Rect(min(xs), min(ys), max(xs) + 1, max(ys) + 1)
        if r.y1 < HEAD or r.y0 > page.rect.height - FOOT: continue
        sub = ink[int(r.y0 * z):int(r.y1 * z), int(r.x0 * z):int(r.x1 * z)]
        flips = np.abs(np.diff(sub.astype(np.int8), axis=1)).sum(1).mean() if sub.size else 0
        if 45 <= r.width <= 170 and 0.85 <= r.width / r.height <= 1.18 and flips > 6: out.append((r, 'qr'))
        elif 10 <= r.width <= 70 and 10 <= r.height <= 70 and 0.4 <= r.width / r.height <= 2.5 and sub.mean() > 0.08: out.append((r, 'icon'))
    return out


def cut_one(page, r, kind, aid, d, assets):
    """One icon / QR / picture as files in a/ plus its assets.json entry."""
    n = page.number + 1
    if kind == 'image':
        page.get_pixmap(dpi=200, clip=r).save(os.path.join(d, 'a', f'{aid}.png'))
        assets.append(dict(id=aid, page=n, kind=kind, bbox=[round(v, 1) for v in r], w=round(r.width), h=round(r.height))); return aid
    a = crop(page, r + (-2, -2, 2, 2), 12 if kind == 'qr' else 10); al, fg = ink(a); t = tight(al, 0.5 if kind == 'qr' else 0.1)
    if not t: return None
    al, fg = al[t[0]:t[1], t[2]:t[3]], fg[t[0]:t[1], t[2]:t[3]]
    if kind == 'qr':   # hard module edges, Royal on transparent (shown dark on a white tile)
        out = np.zeros(al.shape + (4,)); out[..., :3] = ROY; out[..., 3] = np.clip((al - 0.35) / 0.3, 0, 1) * 255
        save_png(out, os.path.join(d, 'a', f'{aid}-ink.png'))
    else:
        save_png(recolour(al, fg, ROY), os.path.join(d, 'a', f'{aid}-ink.png'))
        save_png(recolour(al, fg, WHITE), os.path.join(d, 'a', f'{aid}-white.png'))
    page.get_pixmap(dpi=300, clip=r).save(os.path.join(d, 'a', f'{aid}.png'))
    assets.append(dict(id=aid, page=n, kind=kind, bbox=[round(v, 1) for v in r], w=round(r.width), h=round(r.height)))
    return aid


def pictures_only(src, i):
    """A copy of page i with text and vector art (outlined text included) removed; the pictures stay."""
    tmp = pymupdf.open(); tmp.insert_pdf(src, from_page=i, to_page=i); tp = tmp[0]
    tp.add_redact_annot(tp.rect)
    tp.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
    return tmp, tp   # tmp must stay referenced while tp is used


def cut(job, page, x0, y0, x1, y1, kind='icon', d=None):
    d = d or os.path.join(job, '03-build', 'light')
    src = pymupdf.open(os.path.join(job, '00-source', 'source.pdf')); n = int(page)
    af = os.path.join(d, 'assets.json'); assets = json.load(open(af, encoding='utf-8'))
    k = 1 + sum(1 for a in assets if a['id'].startswith(f'p{n}-cut'))
    # a picture is cut without the text and cards drawn over it (a part of a background photo)
    tmp, pg = pictures_only(src, n - 1) if kind == 'image' else (None, src[n - 1])
    r = pymupdf.Rect(float(x0), float(y0), float(x1), float(y1))
    # 'map': a map or diagram drawn as shapes, cut as the page shows it, its labels in the picture; the words in the box
    # go with the asset, so the word check does not expect them as live text (cdn-poplist-map 2026-12-18)
    aid = cut_one(pg, r, 'image' if kind == 'map' else kind, f'p{n}-cut{k}', d, assets)
    if not aid: print('ERROR nothing drawn in that box'); return 1
    assets[-1]['page'] = n   # an 'image' cut comes from a one-page copy: its own page number is 1
    if kind == 'map': assets[-1]['text'] = pg.get_textbox(r)
    json.dump(assets, open(af, 'w', encoding='utf-8'), indent=1); print(aid); return 0


def scan(pdf):
    src = pymupdf.open(pdf); dark, outlined, pics = [], [], 0
    for page in src:
        n = page.number + 1; pm = page.get_pixmap(dpi=20)
        if np.frombuffer(pm.samples, np.uint8).reshape(-1, pm.n)[:, :3].mean() < 110: dark.append(n)
        if len(page.get_text().strip()) < 40 and len(page.get_drawings()) > 150: outlined.append(n)
        pics += sum(1 for i in page.get_image_info() if min(pymupdf.Rect(i['bbox']).width, pymupdf.Rect(i['bbox']).height) >= 60)
    print(json.dumps(dict(pages=len(src), dark_pages=dark, outlined_text_pages=outlined, pictures=pics)))


def main(job, d=None):
    d = d or os.path.join(job, '03-build', 'light')
    for sub in ('a', 'pages'): os.makedirs(os.path.join(d, sub), exist_ok=True)
    src = pymupdf.open(os.path.join(job, '00-source', 'source.pdf'))
    pages, need_ocr = [], []
    for page in src:
        n = page.number + 1
        page.get_pixmap(dpi=100).save(os.path.join(d, 'pages', f'p{n}.png'))
        lines = text_of(page)
        # a link to another page of the document (a contents list) is "#page:N", as tools/extract.mjs writes it (SEBI 2026-12-18)
        links = [dict(uri=l.get('uri') or f"#page:{l['page'] + 1}", text=' '.join(page.get_textbox(l['from']).split())) for l in page.get_links()
                 if l.get('uri') or (l.get('kind') == pymupdf.LINK_GOTO and l.get('page', -1) >= 0)]
        chars = sum(len(l['t']) for l in lines)
        # outlined text (many paths) or a flattened page: one picture covering most of it (retail deck 2026-12-18)
        flat = any(abs(pymupdf.Rect(i['bbox']) & page.rect) > 0.8 * abs(page.rect) for i in page.get_image_info())
        if chars < 40 and (len(page.get_drawings()) > 150 or flat): need_ocr.append(n)
        pages.append(dict(page=n, ocr=False, lines=lines, links=links))
    got = ocr_pages(src, need_ocr, d) if need_ocr else {}
    if got:
        for p in pages:
            if p['page'] in got: p.update(ocr=True, lines=[dict(t=t, bbox=[round(v, 1) for v in pymupdf.Rect(ws[0]).include_rect(ws[-1])] if ws else None) for t, ws in got[p['page']]])
    json.dump(dict(pages=pages), open(os.path.join(d, 'text.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)

    assets = []
    for page in src:
        n, k = page.number + 1, 0
        words = [pymupdf.Rect(w[:4]) for w in page.get_text('words')] + [r for _, ws in (got.get(n) or []) for r in ws]
        H = page.rect.height
        # pictures: every image drawn at 60pt or more, cut out as the page shows it, without the text layer on top
        tmp, tp = pictures_only(src, page.number)
        seen = []
        for info in page.get_image_info():
            r = pymupdf.Rect(info['bbox']) & page.rect
            # the same picture twice (near-identical boxes) is one; a picture inside a larger one (a photo on a
            # full-page background) is its own (Cloud 2026-12-17: the background swallowed every other picture)
            if r.is_empty or min(r.width, r.height) < 60 or any((r & s).get_area() > 0.8 * max(r.get_area(), s.get_area()) for s in seen): continue
            # a full-page picture is the page's background photo: kept as "background", for a banner (Europe slide
            # 2026-12-17: skipping it lost the only picture of the page)
            kind = 'background' if r.get_area() > 0.9 * page.rect.get_area() else 'image'
            seen.append(r); k += 1; aid = f'p{n}-{"bg" if kind == "background" else "img"}{k}'
            tp.get_pixmap(dpi=150 if kind == 'background' else 200, clip=r).save(os.path.join(d, 'a', f'{aid}.png'))
            assets.append(dict(id=aid, page=n, kind=kind, bbox=[round(v, 1) for v in r], w=round(r.width), h=round(r.height)))
        for r, kind in blobs(page, words):
            k += 1; cut_one(page, r, kind, f'p{n}-{kind}{k}', d, assets)
    json.dump(assets, open(os.path.join(d, 'assets.json'), 'w', encoding='utf-8'), indent=1)

    # numbered sheet: the recoloured ink for icons / QR, the picture itself otherwise
    cols, cell = 6, 95; rows = max(1, -(-len(assets) // cols))
    sheet = pymupdf.open(); sp = sheet.new_page(width=cols * cell + 10, height=rows * cell + 10)
    for i, a in enumerate(assets):
        x, y = 5 + (i % cols) * cell, 5 + (i // cols) * cell
        f = os.path.join(d, 'a', f"{a['id']}{'-ink' if a['kind'] in ('icon', 'qr') else ''}.png")
        sp.draw_rect(pymupdf.Rect(x, y, x + cell - 6, y + cell - 6), color=(0.8, 0.8, 0.8), width=0.5)
        sp.insert_image(pymupdf.Rect(x + 4, y + 4, x + cell - 10, y + cell - 22), filename=f, keep_proportion=True)
        sp.insert_text((x + 4, y + cell - 11), a['id'], fontsize=7)
    sp.get_pixmap(dpi=110).save(os.path.join(d, 'assets.png'))
    print(f"light extract: {len(pages)} pages ({len(need_ocr)} by OCR: {need_ocr or 'none'}), {len(assets)} assets "
          f"({sum(a['kind'] == 'image' for a in assets)} images, {sum(a['kind'] == 'icon' for a in assets)} icons, {sum(a['kind'] == 'qr' for a in assets)} QR)")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    if sys.argv[1] == 'cut': sys.exit(cut(*sys.argv[2:9]))
    if sys.argv[1] == 'scan': sys.exit(scan(sys.argv[2]))
    main(*sys.argv[1:3])
