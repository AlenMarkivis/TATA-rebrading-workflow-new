"""Per-page triage for one job (FINAL-PLAN §3): measure each page, list its features, propose an edit tier.

  python -P -E tools/triage.py jobs/<slug> [--redesign 2,4]   -> 01-analysis/triage.json + triage.md

Signals per page: live text vs image area, fonts, unreadable characters, nested forms, the text_edit dry run of the
approved change map (NOT DONE = an overflow or a font with no installed file), and the page's features (links,
annotations, bookmarks pointing to it, form fields, tags). Tier:
  T0  default
  T2  a redesign page the user named; a dry-run edit that can't be made in place (overflow / unsupported font)
  manual  encrypted or unreadable PDF; garbled text (> 5 % U+FFFD); or T2 needed but a REQUIRED feature on the page
          (job.json features.levels) can't be carried over by assemble.py (only links can: FINAL-PLAN preservation rule)
Low confidence (advisor must look): a page mostly image with little live text (text may be baked into images).
"""
import json, os, pathlib, re, subprocess, sys
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_LEVELS = {'links': 'required', 'annotations': 'required', 'bookmarks': 'best_effort', 'forms': 'best_effort', 'tags': 'best_effort'}
CARRIED = {'links', 'bookmarks'}  # what assemble.py re-creates on a swapped page


def _run_edits(job, cmap):
    tmp, src = job / '01-analysis' / '_dryrun.pdf', job / '00-source/source.pdf'
    run = lambda pdf: subprocess.run([sys.executable, '-P', '-E', str(ROOT / 'tools/inplace/text_edit.py'), str(pdf), str(tmp), str(cmap)],
                                     capture_output=True, text=True, encoding='utf-8', errors='replace')
    r = run(src)
    if 'UNSUPPORTED FONT' in r.stdout:   # as run.sh: re-set in Trebuchet first (vayu-edge-brief p4 2026-12-07: Gotham-Bold)
        sw = job / '01-analysis' / '_swapped.pdf'
        pg = ','.join(sorted({m for m in re.findall(r'NOT DONE\s+\S+ p(\d+):.*UNSUPPORTED FONT', r.stdout)}))   # those pages only
        subprocess.run([sys.executable, '-P', '-E', str(ROOT / 'tools/inplace/font_swap.py'), str(src), str(sw), pg], capture_output=True)
        if sw.exists(): r = run(sw); sw.unlink(missing_ok=True)
    tmp.unlink(missing_ok=True)
    return {m[1]: (int(m[2]), m[4].strip()) for m in re.finditer(r'NOT DONE\s+(\S+) p(\d+): (.*?)\s{2}(.+)', r.stdout)}


def _fit_map(job, text, opts):
    """Change map with the given fit options on their rows: a temp file for _run_edits."""
    tmp = job / '01-analysis' / '_fitmap.md'
    tmp.write_text(chr(10).join(next((l.replace(' | Approved |', f' {o} | Approved |') for r, o in opts.items() if l.startswith(f'| {r} |')), l)
                                for l in text.splitlines()), encoding='utf-8')
    return tmp


def dry_run(job):
    """({page: [reasons]} for approved edits text_edit can't make in place, {row: fit option that makes it fit}).
    Overflows are retried with the fit options (FINAL-PLAN: fix by settings before a T2 rebuild)."""
    cmap = job / 'approved-change-map.md'
    if not cmap.exists(): return {}, {}
    fails, fixes = _run_edits(job, cmap), {}
    text = cmap.read_text(encoding='utf-8')
    # the user's "shrink to fit" for this PDF (<pdf>.answers.json "fit_shrink_more": true): down to 70 % before any rebuild
    src = json.loads((job / 'job.json').read_text(encoding='utf-8')).get('source', {}).get('path', '') if (job / 'job.json').exists() else ''
    ans = pathlib.Path(re.sub(r'\.pdf$', '.answers.json', src, flags=re.I))
    more = ('[fit:shrink-more]',) if src and ans.exists() and json.loads(ans.read_text(encoding='utf-8')).get('fit_shrink_more') else ()
    # twice: a row can start to overflow only when another row's option has been applied (boost p14 2026-12-08: N-002
    # had room until N-001 took its extra line), and then needs the options from the start
    for opt in 2 * (('[fit:extra-lines]', '[fit:shrink]', '[fit:shrink] [fit:extra-lines]', '[fit:cell]', '[fit:cell] [fit:shrink]') + more):
        todo = [rid for rid, (_, why) in fails.items() if why.startswith('overflow') and rid not in fixes]
        if not todo: break
        still = _run_edits(job, _fit_map(job, text, {**fixes, **{r: opt for r in todo}}))
        fixes.update({r: opt for r in todo if r not in still})
        for r, v in still.items(): fails.setdefault(r, v)
    if fixes:   # rows on one page share the free space: confirm all the chosen options together, as the build runs them
        for r in _run_edits(job, _fit_map(job, text, fixes)): fixes.pop(r, None)
    (job / '01-analysis' / '_fitmap.md').unlink(missing_ok=True)
    out = {}
    for rid, (pg, why) in fails.items():
        if rid not in fixes: out.setdefault(pg, []).append(f'{rid} {why}')
    return out, {r: (fails[r][0], o) for r, o in fixes.items()}


def features(doc):
    toc_pages = {}
    for lvl, title, page, *_ in doc.get_toc(simple=False):
        if page > 0: toc_pages[page] = toc_pages.get(page, 0) + 1
    tagged = bool(doc.pdf_catalog() and 'StructTreeRoot' in doc.xref_object(doc.pdf_catalog()))
    pages = []
    for p in doc:
        annots = [a for a in p.annots()] if p.annots() else []
        pages.append(dict(links=len([l for l in p.get_links() if l.get('uri') or l.get('page') is not None]),
                          annotations=len([a for a in annots if a.type[0] not in (pymupdf.PDF_ANNOT_LINK, pymupdf.PDF_ANNOT_WIDGET)]),
                          bookmarks=toc_pages.get(p.number + 1, 0), forms=len(list(p.widgets())), tags=tagged))
    return pages


def measure(p):
    area = p.rect.width * p.rect.height
    img = sum(pymupdf.Rect(i['bbox']).intersect(p.rect).get_area() for i in p.get_image_info())
    text = p.get_text()
    fonts = sorted({f[3].split('+')[-1] for f in p.get_fonts()})
    nested = sum(1 for x in p.get_xobjects())
    bad = text.count('�') / max(1, len(text))
    return dict(chars=len(text.strip()), image_share=round(min(1, img / area), 2), fonts=fonts, forms_xobjects=nested, garbled=round(bad, 3))


def main(job, redesign=()):
    job = pathlib.Path(job)
    meta = json.load(open(job / 'job.json', encoding='utf-8')) if (job / 'job.json').exists() else {}
    levels = dict(DEFAULT_LEVELS, **meta.get('features', {}).get('levels', {}))
    doc = pymupdf.open(job / '00-source/source.pdf')
    if doc.needs_pass or doc.is_encrypted:
        res = dict(document='manual', reason='encrypted PDF', pages=[])
    else:
        (dr, fixes), feats, pages = dry_run(job), features(doc), []
        for p, f in zip(doc, feats):
            n = p.number + 1; m = measure(p); reasons, tier, conf = [], 'T0', 'high'
            if m['garbled'] > 0.05: tier, reasons = 'manual', [f"{m['garbled']:.0%} unreadable characters"]
            else:
                if n in redesign: tier = 'T2'; reasons.append('redesign page named by the user')
                if n in dr: tier = 'T2'; reasons += [f'cannot edit in place: {r}' for r in dr[n]]
                for rid, (pg, opt) in fixes.items():
                    if pg == n: conf = 'low'; reasons.append(f'{rid} fits in place only with {opt}: advisor to approve (else T2)')
                if m['image_share'] > 0.6 and m['chars'] < 400: conf = 'low'; reasons.append(f"mostly image ({m['image_share']:.0%}), little live text: check for text baked into images")
                if tier == 'T2' and n not in redesign:
                    # auto-build redraws vector artwork and loses gradients, icons and labels (fixture dc p3: 2234 shapes,
                    # 52 forms -> white text on white cells); such a page is a manual rebuild, not an automatic one
                    shapes, forms = len(p.get_drawings()), len(p.get_xobjects())
                    if shapes > 300 or forms > 20: tier = 'manual'; reasons.append(f'T2 not reliable here: vector-heavy artwork ({shapes} shapes, {forms} forms): manual rebuild')
                if tier == 'T2':
                    blocked = [k for k, v in f.items() if v and levels.get(k) == 'required' and k not in CARRIED]
                    if blocked: tier = 'manual'; reasons.append('T2 not allowed: required ' + ', '.join(blocked) + ' cannot be carried to a rebuilt page')
                    lost = [k for k, v in f.items() if v and levels.get(k) == 'best_effort' and k not in CARRIED]
                    if lost: reasons.append('warning: ' + ', '.join(lost) + ' may be lost on the rebuilt page (best effort)')
            pages.append(dict(page=n, tier=tier, confidence=conf, reasons=reasons or ['supported edits only'], features=f, **m))
        res = dict(document='ok', levels=levels, pages=pages, fit_options={r: o for r, (_, o) in fixes.items()})
    (job / '01-analysis/triage.json').write_text(json.dumps(res, indent=1), encoding='utf-8')
    md = ['# Triage', '', '| page | tier | confidence | text chars | image | fonts | features | reasons |', '|---|---|---|---|---|---|---|---|']
    for p in res['pages']:
        ft = ', '.join(f'{k} {v}' for k, v in p['features'].items() if v and k != 'tags') or '-'
        md.append(f"| {p['page']} | {p['tier']} | {p['confidence']} | {p['chars']} | {p['image_share']:.0%} | {', '.join(p['fonts'])[:60]} | {ft} | {'; '.join(p['reasons'])} |")
    (job / '01-analysis/triage.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    tiers = [p['tier'] for p in res['pages']]
    print(f"triage: {tiers.count('T0')} T0, {tiers.count('T2')} T2, {tiers.count('manual')} manual, "
          f"{sum(p['confidence'] == 'low' for p in res['pages'])} low-confidence -> {job / '01-analysis/triage.json'}")
    return res


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    rd = sys.argv[sys.argv.index('--redesign') + 1] if '--redesign' in sys.argv else ''
    main(sys.argv[1], {int(x) for x in rd.split(',') if x.strip()})
