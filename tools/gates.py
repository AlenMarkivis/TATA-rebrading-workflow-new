"""Delivery gate for one job (FINAL-PLAN §6). One exit code: 0 = every hard gate passes, 1 = blocked.

  python -P -E tools/gates.py jobs/<slug> <final.pdf> [qaDir]

Reads the automated checks qa.py wrote (<qaDir>/qa.json, portal.json) and adds the document-level gates:
  page count + geometry      same as the source
  flagged items              an unanswered Flagged row blocks delivery (even if its portal failure is expected)
  prohibited terms           SDWAN / IZO left in the output, beyond what Protected / Flagged rows keep
  required features          links (destination + a clickable area over the visible item) per job.json levels
Writes <qaDir>/gates.json + GATES.md with three separate outcomes: portal, internal, visual (visual comes from
05-qa/QA-FINDINGS.json when the QA agent has run; until then it is "pending"). Delivered = all three pass.
"""
import json, os, re, sys
import pymupdf

PROHIBITED = [('SDWAN', re.compile(r'\bSD ?WAN\b')), ('IZO', re.compile(r'\bIZO', re.I))]


def change_rows(path):
    rows = []
    if not os.path.exists(path): return rows
    for line in open(path, encoding='utf-8'):
        c = [x.strip() for x in line.split('|')]
        if len(c) >= 10 and re.match(r'^[NLFPS]-\d+[a-z]?$', c[1]):
            rows.append(dict(id=c[1], page=c[2], original=c[4], proposed=c[5], status=c[-2]))
    return rows


def open_questions(path):
    """Client questions still OPEN: (question id, row id, text)."""
    out = []
    if not os.path.exists(path): return out
    for line in open(path, encoding='utf-8'):
        c = [x.strip() for x in line.split('|')]
        if len(c) >= 6 and re.match(r'^Q-\d+$', c[1]) and c[4].upper().startswith('OPEN'): out.append((c[1], c[2], c[3]))
    return out


def visible(page, r):
    """Something is drawn under a link area: text, an image or a vector shape."""
    return bool(page.get_text('text', clip=r).strip()) or any(pymupdf.Rect(i['bbox']).intersects(r) for i in page.get_image_info())         or any(d['rect'].intersects(r) for d in page.get_drawings())


def links_ok(src, out, pages_t2, moves=()):
    """Every source link: same destination on the same page, and its area covers visible content on the output page.
    On T0 pages the area must overlap the source area; on T2 pages (reflowed) any area with that destination counts."""
    missing = []
    for pno in range(min(len(src), len(out))):
        have = [l for l in out[pno].get_links() if l.get('uri')]
        slinks = src[pno].get_links()
        for l in slinks:
            uri = l.get('uri')
            if not uri: continue
            # design.json "move" (a footer CTA put on the margin, pricing list 2026-12-07): the link is expected where it went
            for mp, box, dx, dy in moves:
                if mp == pno + 1 and l['from'] in pymupdf.Rect(box) + (-2, -2, 2, 2): l = dict(l, **{'from': l['from'] + (dx, dy, dx, dy)}); break
            same = [h for h in have if h['uri'] == uri]
            # D12: a hidden duplicate (overlaps another source link > 30%, as design.py dedupe_links groups them) may be
            # dropped when the item keeps one link
            dup = any(m is not l and (m['from'] & l['from']).get_area() > 0.3 * min(m['from'].get_area(), l['from'].get_area()) for m in slinks)
            if not same and dup and any((h['from'] & l['from']).get_area() > 0 for h in have): continue
            if not same: missing.append(f'p{pno + 1} {uri}: no link with this destination'); continue
            # moved with its words (design.py realign_underlines: a longer rename earlier in the line) is still on its item
            words = lambda pg, r: ' '.join(pg.get_textbox(r).split())
            if pno + 1 not in pages_t2 and not any((h['from'] & l['from']).get_area() > 0 for h in same) \
                    and not any((ws := words(src[pno], l['from'])) and (wo := words(out[pno], h['from'])) and (wo in ws or ws in wo)
                                for h in same):   # source box may take a letter of the next word ('click here o')
                missing.append(f'p{pno + 1} {uri}: link area moved off its item')
            # a link that covers nothing in the source either (k8sgpt p3: areas off the page) is the source's, not ours
            elif not any(visible(out[pno], h['from']) for h in same) and visible(src[pno], l['from']):
                missing.append(f'p{pno + 1} {uri}: link area covers nothing visible')
    return missing


def main(job, pdf, qa=None):
    qa = qa or os.path.join(job, '02-inplace', 'qa')
    meta = json.load(open(os.path.join(job, 'job.json'), encoding='utf-8')) if os.path.exists(os.path.join(job, 'job.json')) else {}
    t2 = {p['page'] for p in meta.get('pages', []) if p.get('tier') == 'T2'}
    gates = []
    add = lambda name, ok, detail: gates.append(dict(name=name, status='pass' if ok else 'fail', detail=detail))

    qaj = os.path.join(qa, 'qa.json')
    if not os.path.exists(qaj): add('automated checks', False, 'qa.json missing: qa.py did not run or crashed')
    else:
        for c in json.load(open(qaj, encoding='utf-8'))['checks']:
            if c['name'] != 'portal': gates.append(dict(name=c['name'], status=c['status'], detail=c['detail']))

    src, out = pymupdf.open(os.path.join(job, '00-source', 'source.pdf')), pymupdf.open(pdf)
    add('page count', len(src) == len(out), f'{len(out)} pages (source {len(src)})')
    bad = [f'p{i + 1}' for i in range(min(len(src), len(out)))
           if abs(src[i].rect.width - out[i].rect.width) > 0.5 or abs(src[i].rect.height - out[i].rect.height) > 0.5
           or src[i].rotation != out[i].rotation]
    add('page geometry', not bad, 'all pages match the source' if not bad else 'size/rotation differs: ' + ', '.join(bad))

    cmap = os.path.join(job, 'approved-change-map.md')
    rows, qs = change_rows(cmap), open_questions(cmap)
    add('flagged items answered', not qs, 'none open' if not qs else f'{len(qs)} OPEN: ' + '; '.join(f'{q} ({r})' for q, r, _ in qs[:8]))

    kept = ' '.join(r['original'] for r in rows if r['status'] in ('Protected', 'Flagged'))
    left = []
    for name, rx in PROHIBITED:
        n_out = sum(len(rx.findall(p.get_text())) for p in out)
        n_kept = len(rx.findall(kept))
        if n_out > n_kept: left.append(f'{name} x{n_out - n_kept}')
    add('prohibited terms', not left, 'none beyond Protected/Flagged rows' if not left else 'left in output: ' + ', '.join(left))

    levels = meta.get('features', {}).get('levels', {'links': 'required'})
    if levels.get('links', 'required') == 'required':
        dj = os.path.join(job, '02-inplace', 'design.json')
        dj_cfg = json.load(open(dj, encoding='utf-8')) if os.path.exists(dj) else {}
        moves = dj_cfg.get('move', []) + [[p, mb, dx, 0] for p, *_, mb, dx in dj_cfg.get('clean_footer_band', []) if mb and dx]
        miss = links_ok(src, out, t2, moves)
        add('links preserved', not miss, 'every source link present' if not miss else f'{len(miss)}: ' + '; '.join(miss[:6]))

    pj = os.path.join(qa, 'portal.json')
    if os.path.exists(pj):
        p = json.load(open(pj, encoding='utf-8'))
        # a legacy name inside text the rules protect (a customer quote) is kept on purpose (user 2026-12-07): listed, not a failure
        acc = [b for b in p['blocking'] if b.get('accepted')]
        portal = dict(status='fail' if len(acc) < len(p['blocking']) else 'pass', verdict=p['verdict'] + (f', {len(acc)} accepted: protected text' if acc else ''),
                      counts=p['counts'], blocking=p['blocking'])
    else: portal = dict(status='fail', verdict='NOT RUN', counts={}, blocking=[])

    vf = os.path.join(job, '05-qa', 'QA-FINDINGS.json')
    # the findings are about this job's own builds: a PDF from elsewhere (a hand-made redesign checked against the job,
    # 2026-12-17) is not judged by them
    if not os.path.abspath(pdf).lower().startswith(os.path.abspath(job).lower() + os.sep):
        visual = dict(status='pending', open_major=None, note='QA findings are for the job\'s own builds, not this file')
    elif os.path.exists(vf):
        v = json.load(open(vf, encoding='utf-8'))
        opn = [f for f in v.get('findings') or [] if f.get('status', 'open') == 'open' and f.get('severity') in ('critical', 'major')]
        # a pass needs evidence (review 2026-12-07): a findings list and a design result for every page
        seen = {int(d['page']) for d in v.get('design_qa') or [] if str(d.get('page', '')).isdigit()}
        n = len(pymupdf.open(pdf)); miss = [] if isinstance(v.get('findings'), list) else ['no findings list']
        if len(seen & set(range(1, n + 1))) < n: miss.append(f'design_qa covers {len(seen)} of {n} pages')
        visual = dict(status='fail' if opn or miss else 'pass', open_major=len(opn), incomplete=miss)
    else: visual = dict(status='pending', open_major=None)

    internal = 'fail' if any(g['status'] == 'fail' for g in gates) else 'pass'
    res = dict(pdf=pdf, portal=portal, internal=dict(status=internal, gates=gates), visual=visual,
               needs_answer=bool(qs), deliverable=portal['status'] == internal == visual['status'] == 'pass')
    json.dump(res, open(os.path.join(qa, 'gates.json'), 'w', encoding='utf-8'), indent=1)
    md = [f'# Gates: {os.path.basename(pdf)}', '',
          f"| outcome | status |", '|---|---|', f"| portal | {portal['status'].upper()} ({portal['verdict']}) |",
          f"| internal gates | {internal.upper()} |", f"| visual QA | {visual['status'].upper()} |",
          f"| **deliverable** | **{'YES' if res['deliverable'] else 'NO'}** |", '', '| gate | status | detail |', '|---|---|---|']
    md += [f"| {g['name']} | {g['status'].upper()} | {g['detail']} |" for g in gates]
    open(os.path.join(qa, 'GATES.md'), 'w', encoding='utf-8').write('\n'.join(md) + '\n')
    print('\n'.join(md[:8]))
    return 0 if portal['status'] == 'pass' and internal == 'pass' else 1


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(*sys.argv[1:4]))
