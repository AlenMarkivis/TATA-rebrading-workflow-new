"""Light redesign gate: every word of the source page is on the same page of light.pdf, and nothing is added.

  python -P -E tools/light/wordcheck.py jobs/<slug> [lightDir=jobs/<slug>/03-build/light]

Compares word counts per page (text.json from extract.py vs the text of light.pdf). The Tata logo wordmark ("TATA",
"TATA COMMUNICATIONS" as a line of its own) is the logo band, not text. Pages kept as the source are skipped.
Pages read by OCR: a missing/extra pair that is one OCR slip apart (0/O, 1/l/I, one letter; never a number) counts
as found; a word the designer names in content.json "ocr_notes" {"<page>": {"not_on_page": [OCR garbage],
"missed_by_ocr": [words the OCR did not read]}} counts as explained and is listed for the user. Anything else left
over fails, on every page. Writes lightDir/wordcheck.json. Exit 1 = FAIL.
"""
import collections, json, os, re, sys
import pymupdf

# Case-sensitive: the wordmark is set in capitals; a "Tata Communications" line in mixed case is real text (an
# eyebrow over a title, a heading, a diagram label) and must be counted.
LOGO = re.compile(r'^\s*TATA(\s+COMMUNICATIONS)?\s*$')


def reading_order(lines):
    """Lines in text.json order, except that a line ending in a hyphen is followed by the line directly below it
    (same left edge, next line down), so a word broken over two lines in one column is joined even when a line of
    the next column comes between them in the extraction order."""
    ls = list(lines)
    i = 0
    while i < len(ls) - 1:
        a = ls[i]
        if a['t'].rstrip().endswith('-') and a.get('bbox'):
            ax0, ay0, ax1, ay1 = a['bbox'][:4]
            h = max(ay1 - ay0, 1)
            j = next((k for k in range(i + 1, len(ls)) if ls[k].get('bbox') and abs(ls[k]['bbox'][0] - ax0) < 4
                      and 0 < ls[k]['bbox'][1] - ay0 < 2.2 * h), None)
            if j is not None and j != i + 1: ls.insert(i + 1, ls.pop(j))
        i += 1
    return ls


def words(text):
    t = text.replace('\u2019', "'").replace('\u2018', "'").replace('\u00a0', ' ').replace('\u2013', '-').replace('\u2014', '-')
    t = re.sub(r'(\w)-\s*\n\s*(\w)', r'\1-\2', t)   # a hyphenated word broken over two lines
    # hyphen parts counted apart: a line-end hyphen joined to the wrong next line is not a lost word (light batch 2026-12-18)
    return [p.lower() for w in re.findall(r"[\w©®™$€£%+#@&'./:-]+", t) for p in w.split('-') if re.search(r'[\w©$€£%#@&]', p)]


def strip(w): return w.strip(".,:;'\"()")


def slip(a, b):
    """One OCR slip apart: same after OCR confusions, or one letter different / missing. b is the output word: one
    with a digit must match exactly (a number is never taken as an OCR slip)."""
    if re.search(r'\d', b): return False
    m = str.maketrans('01|5©', 'oiiso')
    a, b = strip(a).translate(m), strip(b).translate(m)
    if a == b: return True
    if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1: return False
    if len(a) == len(b): return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def main(job, d=None):
    d = d or os.path.join(job, '03-build', 'light')
    tj = json.load(open(os.path.join(d, 'text.json'), encoding='utf-8'))
    doc = json.load(open(os.path.join(d, 'content.json'), encoding='utf-8'))
    out = pymupdf.open(os.path.join(d, 'light.pdf'))
    res, fail, explained = [], False, []
    allassets = json.load(open(os.path.join(d, 'assets.json'), encoding='utf-8'))
    pics = [a for a in allassets if a.get('text')]
    # typo fixes the user approved in <pdf>.light.json "fixes" {"old word": "new word"}: the source counts as fixed
    # words on the source page that its text layer lacks (drawn as shapes), checked on the page picture: "source_words" {"<page>": "text"}
    seen = (json.load(open(os.path.join(job, 'job.json'), encoding='utf-8')).get('brief') or {}).get('source_words') or {}
    removed = (json.load(open(os.path.join(job, 'job.json'), encoding='utf-8')).get('brief') or {}).get('removed_logo') or []
    brief = json.load(open(os.path.join(job, 'job.json'), encoding='utf-8')).get('brief') or {}
    misread = {k: ' '.join((brief.get(key) or {}).get(k, '') for key in ('ocr_misread', 'hidden_text')) for k in {*(brief.get('ocr_misread') or {}), *(brief.get('hidden_text') or {})}}   # hidden_text: text layer words the page never shows (covered), checked on the page picture
    fixes = {strip(k.lower()): strip(v.lower()) for k, v in ((json.load(open(os.path.join(job, 'job.json'), encoding='utf-8')).get('brief') or {}).get('fixes') or {}).items()}
    for p in tj['pages']:
        n = p['page']
        if n > len(out) or doc['pages'][n - 1].get('keep_source'): continue
        # a line drawn twice at the same place (fake bold / shadow, CTI 2026-12-18) is one line on the page
        # (within 1.5pt: rounding split the threat report's 944.3 / 944.8 copies, 2026-12-18)
        same = lambda a, b: a['t'] == b['t'] and all(abs(x - y) <= 1.5 for x, y in zip(a.get('bbox') or (), b.get('bbox') or ()))
        lines = p['lines'] if p['ocr'] else [l for i, l in enumerate(p['lines']) if not any(same(l, m) for m in p['lines'][:i])]
        if p['ocr']:   # a flattened page: a line inside a picture the page uses is shown by that picture (retail 2026-12-18)
            boxes = [a['bbox'] for a in allassets if a['id'].startswith(f'p{n}-') and f'"{a["id"]}"' in json.dumps(doc['pages'][n - 1])]
            inside = lambda bb: bb and any(x0 <= (bb[0] + bb[2]) / 2 <= x1 and y0 <= (bb[1] + bb[3]) / 2 <= y1 for x0, y0, x1, y1 in boxes)
            lines = [l for l in lines if not inside(l.get('bbox'))]   # bbox to the point: a 0.1pt offset copy is the same line
        src = collections.Counter(fixes.get(strip(w), strip(w)) for w in words('\n'.join(l['t'] for l in reading_order(lines) if not LOGO.match(l['t']))))
        src.update(strip(w) for w in words(seen.get(str(n), '')))
        src.subtract(strip(w) for w in words(misread.get(str(n), ''))); src = +src   # OCR misreads, checked on the page picture
        # a legacy logo lockup removed by rule ("removed_logo": its words, on every page that has them)
        for t in removed:
            if all(src[strip(w)] for w in words(t)): src.subtract(strip(w) for w in words(t)); src = +src
        used = json.dumps(doc['pages'][n - 1])   # a map cut ('map') carries its labels in the picture
        for a in pics:
            if f'"{a["id"]}"' in used: src -= collections.Counter(strip(w) for w in words(a['text']))
        got = collections.Counter(strip(w) for w in words(out[n - 1].get_text()))
        miss, extra = src - got, got - src
        miss.pop('', None); extra.pop('', None)
        slips = []
        if p['ocr']:
            for m in list(miss.elements()):
                e = next((x for x in extra.elements() if slip(m, x)), None)
                if e: miss[m] -= 1; extra[e] -= 1; slips.append(f'{m}->{e}')
            miss, extra = +miss, +extra
            note = (doc.get('ocr_notes') or {}).get(str(n)) or {}
            for key, c in (('not_on_page', miss), ('missed_by_ocr', extra)):
                for w in note.get(key) or []:
                    w = strip(w.lower())
                    if c[w] > 0 and not re.search(r'\d', w): c[w] -= 1; explained.append(f'p{n} {key}: {w}')
            miss, extra = +miss, +extra
        bad = bool(miss or extra)
        fail |= bad
        res.append(dict(page=n, ocr=p['ocr'], status='FAIL' if bad else 'pass', missing=sorted(miss.elements()),
                        added=sorted(extra.elements()), ocr_slips=slips))
        print(f"p{n}{' (OCR)' if p['ocr'] else ''}: {res[-1]['status']}"
              + (f"; missing {res[-1]['missing'][:20]}" if miss else '') + (f"; added {res[-1]['added'][:20]}" if extra else '')
              + (f"; OCR slips taken as found: {slips[:10]}" if slips else ''))
    if explained: print('explained by the designer as OCR errors:', '; '.join(explained))
    json.dump(dict(status='FAIL' if fail else 'pass', pages=res, ocr_explained=explained), open(os.path.join(d, 'wordcheck.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print('word check:', 'FAIL' if fail else 'pass')
    return 1 if fail else 0


assert slip('0', '©') and slip('nb-10t', 'nb-iot') and not slip('100+', '700+') and not slip('and', 'any')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(*sys.argv[1:3]))
