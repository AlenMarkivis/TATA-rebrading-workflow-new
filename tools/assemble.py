"""Assemble the final PDF: the in-place output with the T2 pages swapped in (FINAL-PLAN §3 preservation rule).

  python -P -E tools/assemble.py jobs/<slug> <t0.pdf> <t2.pdf> <pages, e.g. 1,3> <out.pdf>

t2.pdf holds the rebuilt pages in page order. For each swapped page: the page is replaced in place (order, size and
rotation checked), the source page's URI links are re-created over the same visible text on the new page (or the same
area when that text isn't found, e.g. an icon), and the source bookmarks are re-applied. Anything that can't be
carried is printed as LOST and returned in assembly.json; gates.py decides whether that blocks delivery.
"""
import json, pathlib, sys
import pymupdf


def anchor(page, rect):
    return page.get_text('text', clip=rect).strip()


def folios(page):
    """Printed page numbers: digit-only lines in the top or bottom 8 % of the page -> [(text, origin, size, colour)]."""
    h = page.rect.height; out = []
    for b in page.get_text('dict')['blocks']:
        for ln in b.get('lines', []):
            t = ''.join(sp['text'] for sp in ln['spans']).strip()
            if t.isdigit() and (ln['bbox'][1] < 0.08 * h or ln['bbox'][3] > 0.92 * h):
                sp = ln['spans'][0]; out.append((t, sp['origin'], sp['size'], sp['color'], pymupdf.Rect(ln['bbox'])))
    return out


def main(job, t0, t2, pages, out):
    job = pathlib.Path(job); pages = sorted(pages)
    src, doc, new = pymupdf.open(job / '00-source/source.pdf'), pymupdf.open(t0), pymupdf.open(t2)
    if len(new) != len(pages): raise SystemExit(f'assemble: t2.pdf has {len(new)} pages for {len(pages)} T2 pages')
    if len(doc) != len(src): raise SystemExit(f'assemble: in-place output has {len(doc)} pages, source {len(src)}')
    toc, lost, moved = src.get_toc(simple=False), [], []
    for k, pno in enumerate(pages):
        i = pno - 1
        s, n = src[i], new[k]
        if abs(s.rect.width - n.rect.width) > 0.5 or abs(s.rect.height - n.rect.height) > 0.5:
            raise SystemExit(f'assemble: T2 page {pno} is {n.rect.width:.0f}x{n.rect.height:.0f}, source {s.rect.width:.0f}x{s.rect.height:.0f}')
        nums = folios(doc[i])   # from the in-place page: already in the output colours and font
        doc.delete_page(i)
        doc.insert_pdf(new, from_page=k, to_page=k, start_at=i)
        p = doc[i]
        if s.rotation: p.set_rotation(s.rotation)
        # an HTML rebuild that dropped the printed page number (unified p7 2026-12-07 "source shows 6, output none"): put it back
        for t, o, size, col, r in nums:
            if p.get_text('text', clip=r + (-4, -4, 4, 4)).strip() != t:
                p.insert_text(o, t, fontsize=size, fontfile='C:/Windows/Fonts/trebuc.ttf', fontname='TrebPN',
                              color=tuple(((col >> sh) & 255) / 255 for sh in (16, 8, 0)))
                moved.append(f'p{pno} page number {t} restored')
        for l in p.get_links(): p.delete_link(l)  # links come from the source, not the HTML export
        for l in s.get_links():
            if not l.get('uri'): continue
            text = anchor(s, l['from'])
            hits = p.search_for(text) if text else []
            r = hits[0] if hits else l['from']
            if not hits and text: lost.append(f'p{pno} link {l["uri"]}: text "{text[:30]}" not found, kept at the source area')
            p.insert_link({'kind': pymupdf.LINK_URI, 'from': r, 'uri': l['uri']})
            moved.append(f'p{pno} {l["uri"]}')
    if toc: doc.set_toc(toc)
    out = pathlib.Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out, garbage=3, deflate=True)
    chk = pymupdf.open(out)
    assert len(chk) == len(src), 'page count changed in assembly'
    rep = dict(t2_pages=pages, links_carried=moved, lost=lost, bookmarks=len(toc))
    (job / '04-assembly').mkdir(exist_ok=True)
    (job / '04-assembly/assembly.json').write_text(json.dumps(rep, indent=1), encoding='utf-8')
    print(f'assemble: {len(pages)} T2 page(s) swapped, {len(moved)} links carried, {len(lost)} warnings -> {out}')
    for t in lost: print('  LOST', t)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    a = sys.argv[1:]
    main(a[0], a[1], a[2], [int(x) for x in a[3].split(',')], a[4])
