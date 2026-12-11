"""T2: rebuild only the job's T2 pages in HTML and export them as one PDF (FINAL-PLAN §3, P3).

  python -P -E tools/t2.py jobs/<slug> <pages, e.g. 1,3>      -> 03-build/t2.pdf (+ 02-build/<slug>-t2.html)

First run writes 02-build/auto-config.json with one `replace` per Approved N-/L- row on those pages (capitals kept as
text_edit.py keeps them). After that the config is the HTML patcher's settings file: edit it (lineStyle, addHtml, css,
replace) and rerun; never hand-edit the HTML. Needs Chrome (export-pdf.mjs).
"""
import json, pathlib, re, subprocess, sys
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/inplace'))
from text_edit import edits_from_map, keep_case


def node(*args):
    r = subprocess.run(['node', *map(str, args)], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: raise SystemExit(f'{args[0]} failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-400:]}')
    return r.stdout.strip()


def replaces(job, pages):
    src = pymupdf.open(job / '00-source/source.pdf')
    out = []
    for e in edits_from_map(str(job / 'approved-change-map.md')):
        if 'skip' in e or e['page'] not in pages: continue
        line = next((t for b in src[e['page'] - 1].get_text('dict')['blocks'] for l in b.get('lines', [])
                     for t in [''.join(s['text'] for s in l['spans'])] if e['old'] in t), e['old'])
        new = e['new'] if e.get('exact_case') else keep_case(e['old'], e['new'], any(c.isalpha() for c in line) and line.upper() == line)
        out.append(dict(page=e['page'], find=e['old'], replace=new, row=e['id']))
    return out


def strip_unused_black_before_images(pdf):
    """Remove Chrome's black colour setup when its next paint is only an image.

    Image Do ignores the current stroke and fill colours. Chrome emits this
    setup for a full-page <img>, and the PDF palette check otherwise counts it
    even though it paints no black object. This is opt-in per job.
    """
    doc = pymupdf.open(pdf)
    changed = 0
    pattern = rb'(?m)^0 0 0 RG 0 0 0 rg[ \t]*\r?\n(?=/G\d+ gs\r?\nEMC\r?\n/X\d+ Do)'
    for page in doc:
        for xref in page.get_contents():
            original = doc.xref_stream(xref)
            cleaned, count = re.subn(pattern, b'', original)
            if count:
                doc.update_stream(xref, cleaned)
                changed += count
    if changed:
        cleaned_pdf = pdf.with_name('t2-colour-clean.pdf')
        doc.save(cleaned_pdf, garbage=4, deflate=True)
        doc.close()
        cleaned_pdf.replace(pdf)
    else:
        doc.close()
    return changed


def main(job, pages):
    job = pathlib.Path(job); pages = sorted(pages)
    an, b = job / '01-analysis/source', job / '02-build'
    (b / 'assets/src').mkdir(parents=True, exist_ok=True); (job / '03-build').mkdir(exist_ok=True)
    if not (an / 'graphics-only.pdf').exists(): node('tools/strip-text.mjs', job / '00-source/source.pdf', an / 'graphics-only.pdf')
    if not (b / 'assets/src/images.json').exists(): node('tools/extract-images.mjs', job / '00-source/source.pdf', b / 'assets/src')
    cfgf = b / 'auto-config.json'
    cfg = json.loads(cfgf.read_text(encoding='utf-8')) if cfgf.exists() else {}
    if 'replace' not in cfg:
        cfg['replace'] = replaces(job, set(pages))
        cfgf.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding='utf-8')
    log = node('tools/auto-build.mjs', job, '--pages', ','.join(map(str, pages)))
    out = job / '03-build/t2.pdf'
    node('tools/export-pdf.mjs', b / f'{job.name}-t2.html', out, '--source', job / '00-source/source.pdf')
    if cfg.get('strip_unused_black_before_images'):
        print(f't2: removed {strip_unused_black_before_images(out)} unused black colour setup(s) before images')
    n = len(pymupdf.open(out))
    if n != len(pages): raise SystemExit(f't2: exported {n} pages for {len(pages)} T2 pages: the HTML overflows a page (fix auto-config.json)')
    print('\n'.join(l for l in log.splitlines() if 'NOT FOUND' in l or l.startswith('auto-build')))
    print(f't2: pages {pages} -> {out}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1], [int(x) for x in sys.argv[2].split(',')])
