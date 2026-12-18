"""Light redesign, step 3 (scripts only): content.json -> light.pdf in the fixed template.

  python -P -E tools/light/render.py jobs/<slug> [lightDir=jobs/<slug>/03-build/light]

Reads lightDir/content.json (written by the light-designer role; format in team/light-designer.md), builds
lightDir/light.html with tools/light/light.css, prints it with tools/light/export.mjs (which fits each page:
fit.json), puts the official logo band (reference/tata-logo-band.pdf) on every rebuilt page and writes lightDir/light.pdf.
A page marked {"keep_source": true} is the source page, unchanged. Renders lightDir/out/pN.png for review.
"""
import html, json, os, re, subprocess, sys
import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
K = [1.0]   # the page being rendered: source pt per template pt (the template's type is A4-sized)


def scale_of(W, H):
    """A big page (a 1600x1200 slide) is built at an A4-like size and scaled up to the source's, so the type keeps its
    proportion to the page (retail deck 2026-12-18: text came out a third of the source size). A4/Letter: 1."""
    k = min(W, H) / 595.276   # an A5 page (smarter-cities 2026-12-18, 7-8pt body) is built at A4 and scaled down
    return k if k > 1.5 or k < 0.85 else 1.0
ARR = '<div class="arr"><svg viewBox="0 0 9 12"><path d="M1.5 1.5 7 6 1.5 10.5" fill="none" stroke="#00AAFF" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></div>'
CHK = ('<svg viewBox="0 0 18 18"><circle cx="9" cy="9" r="8.2" fill="none" stroke="#00AAFF" stroke-width="1.3"/>'
       '<path d="M5.3 9.3 7.9 11.8 12.8 6.4" fill="none" stroke="#144CA7" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>')


SOCIAL = {   # white glyphs on Royal tiles (footer on white: Royal rounded tiles, white glyphs)
    'linkedin': '<rect x="3" y="6" width="2.2" height="7"/><circle cx="4.1" cy="3.9" r="1.3"/><path d="M7 6h2.1v1c.4-.7 1.2-1.2 2.3-1.2 1.8 0 2.6 1.1 2.6 3V13h-2.2V9.3c0-.9-.3-1.5-1.1-1.5-.8 0-1.3.6-1.3 1.5V13H7z"/>',
    'youtube': '<rect x="2" y="4" width="12" height="8" rx="2.2"/><path d="M7 6.2v3.6L10 8z" fill="#003080"/>',
    'x.com': '<path d="M3 3h2.6l2.6 3.6L11.2 3H13l-4 4.6L13.4 13h-2.6L8 9.2 4.7 13H3l4.4-5z"/>',
    'twitter': '<path d="M3 3h2.6l2.6 3.6L11.2 3H13l-4 4.6L13.4 13h-2.6L8 9.2 4.7 13H3l4.4-5z"/>',
    'instagram': '<rect x="2.7" y="2.7" width="10.6" height="10.6" rx="3" fill="none" stroke="#FFFFFF" stroke-width="1.4"/><circle cx="8" cy="8" r="2.5" fill="none" stroke="#FFFFFF" stroke-width="1.4"/><circle cx="11.3" cy="4.7" r=".8"/>',
    'facebook': '<path d="M9 14V8.6h1.8l.3-2.1H9V5.2c0-.6.2-1 1-1h1.1V2.3c-.2 0-.9-.1-1.6-.1-1.6 0-2.7 1-2.7 2.8v1.5H5v2.1h1.8V14z"/>',
}
LINK = '<path d="M6.5 9.5l3-3M5 8l-1.5 1.5a2.1 2.1 0 003 3L8 11M11 8l1.5-1.5a2.1 2.1 0 00-3-3L8 5" stroke="#FFFFFF" fill="none" stroke-width="1.4"/>'


def social(uri):
    g = next((v for k, v in SOCIAL.items() if k in uri.lower()), LINK)
    return f'<a class="so" href="{html.escape(uri)}"><svg viewBox="0 0 16 16" fill="#FFFFFF">{g}</svg></a>'


class Bad(Exception): pass


def inline(t):
    """Escaped text; **bold** and [label](url) are the only markup."""
    t = html.escape(str(t or ''), quote=False)
    t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
    # "#page:N" (a link to page N of this document) is carried as an internal.page URL and made a page link after the print
    t = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', lambda m: f'<a href="{html.escape(re.sub(r"^#page:(\d+)$", r"https://internal.page/\1", m.group(2)))}">{m.group(1)}</a>', t)
    # a "Tata Communications <Name>" product name never breaks over two lines (content rule K8)
    return re.sub(r'Tata Communications(?: [A-Z][\w+-]*){0,2}', lambda m: f'<span style="white-space:nowrap">{m.group(0)}</span>', t)


def render(doc, d, assets, sizes, links):
    def img(aid, variant=''):
        if not aid: return ''
        if aid not in assets: raise Bad(f'unknown asset "{aid}" (see assets.json)')
        f = f'a/{aid}{variant}.png'
        return f if os.path.exists(os.path.join(d, f)) else f'a/{aid}.png'

    def icon(aid, white=False):
        return f'<img src="{img(aid, "-white" if white else "-ink")}" alt="">' if aid else ''

    def block(b, first):
        t = b.get('type')
        if t == 'title':
            acc = f'<span class="accent">{inline(b["accent"])}</span>' if b.get('accent') else ''
            tag = 'h1' if b.get('size', 'cover' if first else 'page') == 'cover' else 'h2'
            return f'<{tag}>{inline(b.get("text"))}{" " if b.get("text") and acc else ""}{acc}</{tag}>'
        if t == 'heading':   # with the source's heading icon, if it had one
            return f'<h3 class="heading{" hi" if b.get("icon") else ""}">{icon(b.get("icon"))}<span>{inline(b["text"])}</span></h3>'
        if t == 'subheading': return f'<h4>{inline(b["text"])}</h4>'
        if t == 'lead': return f'<p class="lead">{inline(b["text"])}</p>'
        if t == 'para': return f'<p>{inline(b["text"])}</p>'
        if t == 'paras': return '<div class="paras">' + ''.join(f'<p>{inline(x)}</p>' for x in b['items']) + '</div>'
        if t == 'bullets': return '<ul class="bullets">' + ''.join(f'<li>{inline(x)}</li>' for x in b['items']) + '</ul>'
        if t in ('image', 'banner'):
            # no height: the whole picture at its own proportions (nothing cropped); a height crops it, around "position"
            # (the subject: e.g. "50% 30%"); a banner runs the full page width
            a = assets[b['asset']]
            h = f'height:{float(b["height"]) / K[0]:.1f}pt' if b.get('height') else f'aspect-ratio:{a["w"]}/{a["h"]}'
            fit = 'contain' if b.get('fit') == 'contain' else 'cover'
            return f'<div class="{"banner" if t == "banner" else "frame"}" style="{h}"><img src="{img(b["asset"])}" style="object-fit:{fit};object-position:{b.get("position", "50% 50%")}" alt=""></div>'
        if t == 'hub':   # radial infographic: a centre label, items around a ring (left half, right half), icons on the ring
            items = b['items']; nl = (len(items) + 1) // 2; sides = (items[:nl], items[nl:])
            m = max(len(s) for s in sides); H = max(200, 92 * m)   # items spread over H; the ring stays 180pt wide
            Wr = 180; R = Wr / 2 - 22
            def fr(k, n): return 0.0 if n == 1 else -0.8 + 1.6 * k / (n - 1)   # -0.8..0.8 of the half height
            ring, cols = '', []
            for side, its in enumerate(sides):
                col = ''
                for k, it in enumerate(its):
                    f = fr(k, len(its)); y = f * R; x = (R * R - y * y) ** 0.5 * (-1 if side == 0 else 1)
                    ring += f'<div class="ic hubic" style="left:{Wr / 2 + x - 19:.1f}pt;top:{H / 2 + y - 19:.1f}pt">{icon(it.get("icon"))}</div>'
                    col += f'<div class="hubit" style="top:{H / 2 + f * (H / 2 - 30):.1f}pt">{f"<h4>{inline(it.get('title'))}</h4>" if it.get("title") else ""}<p>{inline(it.get("text"))}</p></div>'
                cols.append(f'<div class="hubside {"l" if side == 0 else "r"}" style="height:{H}pt">{col}</div>')
            centre = f'<div class="hubc" style="width:{Wr * 0.46:.0f}pt;height:{Wr * 0.46:.0f}pt"><span>{inline(b.get("centre", ""))}</span></div>'
            return (f'<div class="hub" style="grid-template-columns:1fr {Wr}pt 1fr">{cols[0]}<div class="hubring" style="width:{Wr}pt;height:{H}pt">'
                    f'<svg viewBox="0 0 {Wr} {H}"><circle cx="{Wr / 2}" cy="{H / 2}" r="{R}" fill="none" stroke="#00AAFF" stroke-width="1.5"/></svg>{centre}{ring}</div>{cols[1]}</div>')
        if t == 'timeline':   # steps in order on a vertical line, alternating sides (or all on one side: "side":"right")
            rows = []
            for k, it in enumerate(b['items']):
                body = f'<div class="tlx">{f"<h4>{inline(it.get("title"))}</h4>" if it.get("title") else ""}<p>{inline(it.get("text"))}</p></div>'
                left = b.get('side') != 'right' and k % 2 == 0
                rows.append(f'<div class="trow"><div class="tl-l">{body if left else ""}</div><div class="tl-c"><div class="ic">{icon(it.get("icon"))}</div></div><div class="tl-r">{"" if left else body}</div></div>')
            return f'<div class="tl{" one" if b.get("side") == "right" else ""}">' + ''.join(rows) + '</div>'
        if t == 'split':
            ratio = {'1:1': '1fr 1fr', '2:1': '2fr 1fr', '1:2': '1fr 2fr', '3:2': '3fr 2fr', '2:3': '2fr 3fr'}.get(b.get('ratio', '1:1'), '1fr 1fr')
            al = 'center' if b.get('align', 'center') == 'center' else 'start'
            return (f'<div class="split" style="grid-template-columns:{ratio};align-items:{al}"><div>' + ''.join(block(x, False) for x in b['left'])
                    + '</div><div>' + ''.join(block(x, False) for x in b['right']) + '</div></div>')
        if t == 'flow':
            three = any(i.get('b') for i in b['items'])
            rows = []
            for i in b['items']:
                a = f'<div class="cell ch">{icon(i.get("a_icon"))}{inline(i["a"])}</div>'
                c = f'<div class="cell oc">{icon(i.get("c_icon"), white=True)}{inline(i["c"])}</div>'
                mid = f'{ARR}<div class="cell ap">{inline(i.get("b"))}</div>' if three else ''
                rows.append(f'<div class="row {"r3" if three else "r2"}">{a}{mid}{ARR}{c}</div>')
            return '<div class="flow">' + ''.join(rows) + '</div>'
        if t == 'cards':
            cols = int(b.get('cols', 2))
            return (f'<div class="cards" style="grid-template-columns:repeat({cols},1fr)">' + ''.join(
                f'<div class="card"><div class="hd">{f"<div class=ic>{icon(i.get("icon"))}</div>" if i.get("icon") else ""}<h4>{inline(i.get("title"))}</h4></div><p>{inline(i.get("text"))}</p></div>'
                for i in b['items']) + '</div>')
        if t == 'checklist':
            return '<div class="checks">' + ''.join(f'<div class="chk">{CHK}<div>{f"<h4>{inline(i.get("title"))}</h4>" if i.get("title") else ""}<p>{inline(i.get("text"))}</p></div></div>' for i in b['items']) + '</div>'
        if t == 'iconlist':
            return '<div class="ilist">' + ''.join(f'<div class="irow{"" if i.get("icon") else " ni"}">{icon(i.get("icon"))}<p>{f"<b>{inline(i.get("label"))}</b> " if i.get("label") else ""}{inline(i.get("text"))}</p></div>' for i in b['items']) + '</div>'
        if t == 'stats':
            n = len(b['items'])
            return f'<div class="stats" style="grid-template-columns:repeat({n},1fr)">' + ''.join(f'<div class="stat"><div class="v">{inline(i["value"])}</div><p>{inline(i.get("label"))}</p></div>' for i in b['items']) + '</div>'
        if t == 'quote':
            return f'<div class="quote"><p>{inline(b["text"])}</p>{f"<p class=by>{inline(b.get("by"))}</p>" if b.get("by") else ""}</div>'
        if t == 'table':
            hd = ''.join(f'<th>{inline(x)}</th>' for x in b.get('header') or [])
            return f'<table class="tbl">{f"<tr>{hd}</tr>" if hd else ""}' + ''.join('<tr>' + ''.join(f'<td>{inline(x)}</td>' for x in r) + '</tr>' for r in b['rows']) + '</table>'
        if t == 'logos':
            h = float(b.get('height', 26 * K[0])) / K[0]
            return '<div class="logos">' + ''.join(f'<img src="{img(a)}" style="height:{h}pt" alt="">' for a in b['assets']) + '</div>'
        if t == 'cta':
            qr = f'<div class="qr"><img src="{img(b["qr"], "" if doc.get("qr_style") == "as-source" else "-ink")}" alt="QR code"></div>' if b.get('qr') else ''
            sub = f'<p class="s">{inline(b["sub"])}</p>' if b.get('sub') else ''
            btn = b.get('button') or {}
            bt = (f'<a class="btn" href="{html.escape(btn["url"])}">{inline(btn.get("text"))}</a>' if btn.get('url') else f'<span class="btn">{inline(btn.get("text"))}</span>') if btn.get('text') else ''
            return f'<div class="cta{" pin" if b.get("pin", True) else ""}"><div><p>{inline(b["text"])}</p>{sub}{f"<div class=bw>{bt}</div>" if bt else ""}</div>{qr}</div>'
        if t == 'spacer': return f'<div style="height:{float(b.get("pt", 10 * K[0])) / K[0]:.1f}pt"></div>'
        raise Bad(f'unknown block type "{t}"')

    foot = doc.get('footer') or {}
    out = []
    for i, pg in enumerate(doc['pages']):
        W, H = sizes[i]; K[0] = scale_of(W, H); W, H = round(W / K[0], 2), round(H / K[0], 2); size = f'width:{W}pt;height:{H}pt'
        if pg.get('keep_source'): out.append(f'<section class="page keep" style="{size}"></section>'); continue
        # a source link the page's text does not carry (social icons, icon buttons) is kept as a tile in the footer
        used = json.dumps([pg, foot], ensure_ascii=False)   # links the page or the footer strip already carries
        soc = ''.join(social(u) for u in dict.fromkeys(l['uri'] for l in links[i] if l['uri'] not in used and not l['uri'].startswith('#page:')))
        legal, tag = inline(foot.get('legal', '')).replace(chr(10), '<br>'), inline(pg.get('tag', foot.get('tag', '')))   # a page's own folio in the strip ("tag" on the page)
        if pg.get('footer') is False: foot_html = ''   # the source page has no footer
        elif doc.get('footer_style') == 'strip':   # the source's footer strip, kept as a Royal band across the bottom
            btn = foot.get('button') or {}
            b_html = f'<a class="btn" href="{html.escape(btn["url"])}">{inline(btn.get("text"))}</a>' if btn.get('url') else (f'<span class="btn">{inline(btn.get("text"))}</span>' if btn.get('text') else '')
            top = f'<div class="r1"><p>{inline(foot.get("info", ""))}</p><span class="end">{b_html}{f"<span class=soc>{soc}</span>" if soc else ""}</span></div>' if foot.get('info') or b_html or soc else ''
            foot_html = f'<div class="foot strip">{top}<div class="r2"><span>{legal}</span><b>{tag}</b></div></div>'
        else:
            foot_html = (f'<div class="foot"><span>{legal}</span><span class="end">{f"<span class=soc>{soc}</span>" if soc else ""}<b>{tag}</b></span></div>'
                         if foot.get('legal') or foot.get('tag') or soc else '')
        pins = [b for b in pg['blocks'] if b.get('type') == 'cta' and b.get('pin', True)]
        flow = [b for b in pg['blocks'] if b not in pins]
        out.append(f'<section class="page" style="{size}"><div class="head"></div><div class="body">'
                   + ''.join(block(b, i == 0 and j == 0) for j, b in enumerate(flow)) + '</div>'
                   + ''.join(block(b, False) for b in pins) + foot_html + '</section>')
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>light</title><style>'
            + open(os.path.join(ROOT, 'tools/light/light.css'), encoding='utf-8').read()
            + f'@page{{size:{sizes[0][0] / scale_of(*sizes[0]):.2f}pt {sizes[0][1] / scale_of(*sizes[0]):.2f}pt;margin:0}}</style></head><body>' + ''.join(out) + '</body></html>')


def main(job, d=None):
    d = d or os.path.join(job, '03-build', 'light')
    doc = json.load(open(os.path.join(d, 'content.json'), encoding='utf-8'))
    src = pymupdf.open(os.path.join(job, '00-source', 'source.pdf'))
    if len(doc.get('pages', [])) != len(src):
        print(f'ERROR content.json has {len(doc.get("pages", []))} pages, the source {len(src)}'); return 1
    assets = {a['id']: a for a in json.load(open(os.path.join(d, 'assets.json'), encoding='utf-8'))}
    sizes = [(round(p.rect.width, 2), round(p.rect.height, 2)) for p in src]
    if len(set(sizes)) > 1: print(f'WARNING mixed page sizes {sorted(set(sizes))}: Chrome prints every page at the first size')
    links = [p['links'] for p in json.load(open(os.path.join(d, 'text.json'), encoding='utf-8'))['pages']]
    try: page_html = render(doc, d, assets, sizes, links)
    except (Bad, KeyError, TypeError, ValueError) as e: print(f'ERROR content.json: {e!r}'); return 1
    open(os.path.join(d, 'light.html'), 'w', encoding='utf-8').write(page_html)
    r = subprocess.run(['node', os.path.join(ROOT, 'tools/light/export.mjs'), os.path.join(d, 'light.html'), os.path.join(d, 'raw.pdf'), os.path.join(d, 'fit.json')],
                       cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: print('ERROR export:', (r.stderr or r.stdout).strip()[-600:]); return 1
    out, logo = pymupdf.open(os.path.join(d, 'raw.pdf')), pymupdf.open(os.path.join(ROOT, 'reference/tata-logo-band.pdf'))
    if len(out) != len(src): print(f'ERROR the print has {len(out)} pages, the source {len(src)} (a page ran over)'); return 1
    for i, pg in enumerate(doc['pages']):
        if pg.get('keep_source'):
            out.delete_page(i); out.insert_pdf(src, from_page=i, to_page=i, start_at=i)
        else:   # the band's wordmark at the left margin, the TATA mark at the right one, whatever the page width
            k = scale_of(src[i].rect.width, src[i].rect.height)
            if k != 1:   # built at A4-like size: scaled to the source page, links with it
                big = pymupdf.open(); big.new_page(width=src[i].rect.width, height=src[i].rect.height)
                big[0].show_pdf_page(big[0].rect, out, i)
                f = big[0].rect.width / out[i].rect.width
                for l in out[i].get_links():
                    l['from'] = l['from'] * f; l.pop('id', None); big[0].insert_link(l)
                out.delete_page(i); out.insert_pdf(big, start_at=i)
            # Chrome rounds the page size to whole px: give the page the source's exact size (webex 2026-12-18: 0.5pt off failed the geometry gate)
            if out[i].rect != src[i].rect and abs(out[i].rect.width - src[i].rect.width) < 2 and abs(out[i].rect.height - src[i].rect.height) < 2:
                out[i].set_mediabox(pymupdf.Rect(0, 0, src[i].rect.width, src[i].rect.height))
            W = out[i].rect.width
            out[i].show_pdf_page(pymupdf.Rect(0, 0, 300 * k, 70 * k), logo, 0, clip=pymupdf.Rect(0, 0, 300, 70))
            out[i].show_pdf_page(pymupdf.Rect(W - 115.276 * k, 0, W, 70 * k), logo, 0, clip=pymupdf.Rect(480, 0, 595.276, 70))
    for p in out:   # internal.page/N -> a link to page N (a kept source page keeps its own links)
        for l in p.get_links():
            m = re.match(r'https://internal\.page/(\d+)$', l.get('uri') or '')
            if m and int(m.group(1)) <= len(out):
                p.delete_link(l); p.insert_link({'kind': pymupdf.LINK_GOTO, 'from': l['from'], 'page': int(m.group(1)) - 1, 'to': pymupdf.Point(0, 0)})
    out.save(os.path.join(d, 'light.pdf'), garbage=3, deflate=True)
    os.makedirs(os.path.join(d, 'out'), exist_ok=True)
    for p in out: p.get_pixmap(dpi=100).save(os.path.join(d, 'out', f'p{p.number + 1}.png'))
    fit = json.load(open(os.path.join(d, 'fit.json'), encoding='utf-8'))
    for f in fit: print(f"p{f['page']}: {'OVERFLOW ' + str(f['over']) + 'pt' if f['over'] > 0 else 'fits'}, filled {f['fill']}%, type x{f['s']}, space x{f['g']}")
    print(f"light.pdf: {len(out)} pages -> {d}/light.pdf")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import layoutcheck
    layoutcheck.main(job, d)   # how far the layout moved from the source's (a remark, the designer's yardstick)
    return 1 if any(f['over'] > 0 for f in fit) else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(*sys.argv[1:3]))
