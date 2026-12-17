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

LOGO = re.compile(r'^\s*TATA(\s+COMMUNICATIONS)?\s*$', re.I)


def words(text):
    t = text.replace('\u2019', "'").replace('\u2018', "'").replace('\u00a0', ' ').replace('\u2013', '-').replace('\u2014', '-')
    t = re.sub(r'(\w)-\s*\n\s*(\w)', r'\1-\2', t)   # a hyphenated word broken over two lines
    return [w.lower() for w in re.findall(r"[\w©®™$€£%+#@&'./:-]+", t) if re.search(r'[\w©$€£%#@&]', w)]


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
    for p in tj['pages']:
        n = p['page']
        if n > len(out) or doc['pages'][n - 1].get('keep_source'): continue
        src = collections.Counter(strip(w) for w in words('\n'.join(l['t'] for l in p['lines'] if not LOGO.match(l['t']))))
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
