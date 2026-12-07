"""Compact review packet for one job (FINAL-PLAN rule 5): the only thing the advisor, builder and QA read first.

  python -P -E tools/packet.py jobs/<slug> <out.pdf> [qaDir]   -> 05-qa/packet.md + 05-qa/grid.png

packet.md: triage exceptions, change-map rows, open questions, colour proposal, gate results with the failing
details (top items only). grid.png: every page's source | output sheet in one small contact sheet.
"""
import json, pathlib, re, sys
import pymupdf


def rows(cmap):
    out = []
    for line in cmap.read_text(encoding='utf-8').splitlines():
        c = [x.strip() for x in line.split('|')]
        if len(c) >= 10 and re.match(r'^[NLFPS]-\d+[a-z]?$', c[1]): out.append(c[1:-1])
    return out


def top(items, n=12):
    return items[:n] + ([f'... {len(items) - n} more'] if len(items) > n else [])


def grid(job, pdf, qa, width=520):
    sheets = sorted(qa.glob('sheet-p*.png'))
    if not sheets: return None
    pix = [pymupdf.Pixmap(str(s)) for s in sheets]
    h = max(int(p.height * width / p.width) for p in pix)
    cols = 2; rows_n = (len(pix) + 1) // 2
    doc = pymupdf.open(); pg = doc.new_page(width=cols * width + 10, height=rows_n * (h + 14))
    for i, s in enumerate(sheets):
        x, y = (i % cols) * (width + 10), (i // cols) * (h + 14)
        pg.insert_text((x + 2, y + 10), f'p{i + 1}  source | output', fontsize=9)
        pg.insert_image(pymupdf.Rect(x, y + 12, x + width, y + 12 + h), filename=str(s), keep_proportion=True)
    f = job / '05-qa/grid.png'
    pg.get_pixmap(dpi=72).save(f)
    return f


def main(job, pdf, qa=None):
    job = pathlib.Path(job); qa = pathlib.Path(qa) if qa else job / '02-inplace/qa'
    (job / '05-qa').mkdir(exist_ok=True)
    meta = json.loads((job / 'job.json').read_text(encoding='utf-8')) if (job / 'job.json').exists() else {}
    tri = json.loads((job / '01-analysis/triage.json').read_text(encoding='utf-8'))
    md = [f"# Packet: {job.name}", '', f"Pages {len(tri['pages'])} · colour scope {meta.get('colour_scope', 'all')} · "
          f"redesign {meta.get('redesign') or 'none'} · output `{pathlib.Path(pdf).name}`", '', '## Pages needing a decision']
    ex = [p for p in tri['pages'] if p['tier'] != 'T0' or p['confidence'] == 'low']
    md += [f"- p{p['page']} {p['tier']} ({p['confidence']}): {'; '.join(p['reasons'])}" for p in ex] or ['- none: every page T0, high confidence']
    rs = rows(job / 'approved-change-map.md')
    md += ['', f"## Change map ({len(rs)} rows)", '| ID | p | Original | Proposed | Reason | Status |', '|---|---|---|---|---|---|']
    md += [f"| {r[0]} | {r[1]} | {r[3]} | {r[4]} | {r[6][:60]} | {r[-1]} |" for r in rs if not r[0].startswith('P')]
    qs = [l for l in (job / 'approved-change-map.md').read_text(encoding='utf-8').splitlines() if re.match(r'^\| Q-\d+', l)]
    md += ['', '## Client questions'] + (qs or ['none'])
    # the user's answers beside the source PDF (evolving 2026-12-07: QA saw "client questions none" and escalated the
    # oranges the user had answered "keep"): settled decisions, not findings
    src = (meta.get('source') or {}).get('path', '')
    af = pathlib.Path(re.sub(r'\.pdf$', '.answers.json', src, flags=re.I)) if src else None
    ans = json.loads(af.read_text(encoding='utf-8')) if af and af.exists() else {}
    bf = af.parent / 'answers.json' if af else None   # the batch folder's answers (job.mjs answersOf): every PDF in it
    if bf and bf.exists():
        b = json.loads(bf.read_text(encoding='utf-8'))
        for k in ('rows', 'colours'): ans[k] = {**(b.get(k) or {}), **(ans.get(k) or {})}
    items = [f'- colour {h}: {v} (user answer: {"keep the source colour, not a finding" if str(v).lower() == "keep" else "map to " + v})' for h, v in (ans.get('colours') or {}).items()]
    items += [f'- text "{k}" -> "{v}" (user answer)' for k, v in (ans.get('rows') or {}).items()]
    items += [f'- design {k}: {json.dumps(v)[:120]} (user answer)' for k, v in (ans.get('design') or {}).items()]
    if items: md += ['', '## User answers (settled: never a finding, never changed)'] + items
    cp = job / '01-analysis/colour-proposal.md'
    if cp.exists(): md += ['', '## Colour proposal'] + cp.read_text(encoding='utf-8').splitlines()[2:]
    g = qa / 'gates.json'
    if g.exists():
        gj = json.loads(g.read_text(encoding='utf-8'))
        md += ['', '## Gates', f"portal {gj['portal']['status']} ({gj['portal']['verdict']}) · internal {gj['internal']['status']} · visual {gj['visual']['status']}"]
        md += [f"- FAIL {x['name']}: {x['detail']}" for x in gj['internal']['gates'] if x['status'] == 'fail']
        md += [f"- WARN {x['name']}: {x['detail']}" for x in gj['internal']['gates'] if x['status'] == 'warning']
        md += [f"- portal {b['severity']} {b['rule']} p{b['page']}: {b['message'][:120]}" for b in gj['portal']['blocking']]
    qj = qa / 'qa.json'
    if qj.exists():
        q = json.loads(qj.read_text(encoding='utf-8'))
        for title, items in (('Low contrast', q['low_contrast']), ('Off-palette text', [f'{k}: {", ".join(v[:3])}' for k, v in q['off_palette'].items()]),
                             ('Overlap', q['overlap']), ('Link overlap', q['link_overlap'])):
            if items: md += ['', f'### {title}'] + [f'- {t}' for t in top(items)]
    for rep in ('content-compare.md', 'pdf-checks.md'):
        f = qa / rep
        if f.exists():
            bad = [l for l in f.read_text(encoding='utf-8').splitlines() if l.startswith('| ERROR')]
            if bad: md += ['', f'### {rep} errors'] + top(bad)
    gr = grid(job, pdf, qa)
    md += ['', f"Contact sheet: `{gr.relative_to(job)}` (source left, output right). Zoom: `python -P -E tools/zoom.py {job.as_posix()} <pdf> <page> x0 y0 x1 y1`" if gr else '']
    (job / '05-qa/packet.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print(f"packet: {len(md)} lines -> {job / '05-qa/packet.md'}")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(*sys.argv[1:4])
