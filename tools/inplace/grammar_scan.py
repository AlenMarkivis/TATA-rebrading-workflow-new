"""Deterministic grammar candidates for one job, so the proofreader only confirms (CLAUDE.md 2026-12-01 minor grammar).

  python -P -E tools/inplace/grammar_scan.py jobs/<slug>     -> 01-analysis/grammar-candidates.json

Finds: doubled words, "a"/"an" before the wrong sound, spaced hyphens used as dashes (" - " -> " – "), words that break
the document's own spelling variant (UK vs US, CLAUDE.md 2026-11-27), and compounds written two ways in one document.
Lines are numbered like automap.py / text_edit.py (P<page>.L<n>). Every candidate is a proposal: nothing is applied
until the proofreader accepts it. Lines in quotes, italics or legal text are skipped (Protected).
"""
import collections, json, pathlib, re, sys
import pymupdf

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from automap import blocks_of, quote_block, shrink, LEGAL  # same line numbering as the change map

UK_US = {  # UK form -> US form; enough to judge a document's variant
    # the content check's K5 pairs (compare.mjs): each needs a candidate here, or a K5 error has no fix (automakers 2026-12-09 "fiber")
    'fibre': 'fiber', 'fibres': 'fibers', 'fuelled': 'fueled', 'signalling': 'signaling', 'modelling': 'modeling', 'labelled': 'labeled', 'travelling': 'traveling', 'travelled': 'traveled', 'cancelled': 'canceled', 'instil': 'instill', 'realised': 'realized',
    'organisation': 'organization', 'organisations': 'organizations', 'centre': 'center', 'centres': 'centers',
    'optimise': 'optimize', 'optimised': 'optimized', 'optimising': 'optimizing', 'optimisation': 'optimization',
    'modernise': 'modernize', 'modernisation': 'modernization', 'colour': 'color', 'colours': 'colors',
    'behaviour': 'behavior', 'analyse': 'analyze', 'analysed': 'analyzed', 'prioritise': 'prioritize',
    'prioritised': 'prioritized', 'customise': 'customize', 'customised': 'customized', 'utilise': 'utilize',
    'utilisation': 'utilization', 'minimise': 'minimize', 'maximise': 'maximize', 'standardise': 'standardize',
    'standardised': 'standardized', 'centralised': 'centralized', 'centralise': 'centralize', 'enrol': 'enroll',
    'licence': 'license', 'defence': 'defense', 'programme': 'program', 'favour': 'favor', 'labour': 'labor',
    'realise': 'realize', 'recognise': 'recognize', 'virtualisation': 'virtualization', 'digitalisation': 'digitalization',
    'synchronise': 'synchronize', 'authorise': 'authorize', 'authorised': 'authorized', 'catalogue': 'catalog',
    'favourite': 'favorite', 'favourites': 'favorites', 'instalment': 'installment', 'instalments': 'installments',
}
US_UK = {v: k for k, v in UK_US.items()}
AN_EXCEPT = re.compile(r'^(?:u[nsrt]|eu|one|once|uni|use|usu|ubi)', re.I)       # "a unified", "a European", "a one-off"
A_EXCEPT = re.compile(r'^(?:hour|honest|honou?r|heir|[aefhilmnorsx][A-Z0-9-]*$)')  # "an hour", "an SLA", "an MPLS"
# acronyms read as a word take "a" (vno p2 2026-12-09: "a SIP Trunk" became "an SIP Trunk")
SAID = re.compile(r'^(?:SIP|SIM|SASE|SAN|SOAR|LAN|MAN|RAM|ROM|NAS)(?![A-Za-z])')
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
# a source / citation line: third-party titles keep their own spelling (secure-ai p3 "Data center demands, McKinsey, 2025")
CITE = re.compile(r'^\s*(?:sources?|references?)\s*:|,\s*(?:19|20)\d\d\b|https?://|www\.', re.I)


def lines_of(pdf):
    """[(page, line id, text, protected)] in change-map numbering."""
    out = []
    for pno, page in enumerate(pymupdf.open(pdf), 1):
        li = 0
        for lines in blocks_of(page):
            quoted = quote_block([t for t, _, _ in lines])
            for text, italic, _ in lines:
                li += 1
                out.append((pno, f'P{pno}.L{li}', text, quoted or italic or bool(LEGAL.search(text)) or bool(CITE.search(text))))
    return out


def scan(lines):
    cands = []
    page_text = collections.defaultdict(list)
    for p, _, t, _ in lines: page_text[p].append(t)

    def add(p, lid, text, a, b, new, kind, why):
        count = lambda s: sum(x.count(s) for x in page_text[p])
        a2, b2, new2 = shrink(text, a, b, new, count)
        if text[a2:b2] != new2:
            cands.append(dict(id=f'G-{len(cands) + 1:03d}', page=p, line=lid, original=text[a2:b2], proposed=new2, kind=kind, why=why))

    words = collections.Counter(w.lower() for _, _, t, prot in lines if not prot for w in WORD.findall(t))
    uk = sum(n for w, n in words.items() if w in UK_US); us = sum(n for w, n in words.items() if w in US_UK)
    # a clear majority only (2:1): Bajaj 4 UK vs 3 US is a mixed document, its spelling stays the source's (user
    # decision 2026-11-27 fixes words that break the majority; there is none)
    variant = 'UK' if uk >= 2 * us and uk else 'US' if us >= 2 * uk and us else 'mixed' if uk and us else None
    wrong = US_UK if variant == 'UK' else UK_US if variant == 'US' else {}
    # compounds written both ways ("real-time" and "real time"): propose the majority form
    hyph = collections.Counter(m.group(0).lower() for _, _, t, prot in lines if not prot for m in re.finditer(r'\b[a-z]+-[a-z]+\b', t, re.I))
    for p, lid, text, prot in lines:
        if prot: continue
        for m in re.finditer(r'\b(\w+) \1\b', text, re.I):
            if m.group(1).lower() not in ('that', 'had', 'very'):
                add(p, lid, text, m.start(), m.end(), m.group(1), 'doubled word', 'doubled word')
        for m in re.finditer(r'\b(an?) ([A-Za-z][\w-]*)', text):
            art, w = m.group(1), m.group(2)
            vowel = w[0].lower() in 'aeiou'
            needs_an = vowel and not AN_EXCEPT.match(w) or not vowel and bool(A_EXCEPT.match(w)) and not w[0].isupper() or bool(re.match(r'^[AEFHILMNORSX][A-Z0-9]', w)) and not SAID.match(w)
            if (art.lower() == 'a') == needs_an:
                fix = ('an' if art.lower() == 'a' else 'a'); fix = fix.capitalize() if art[0].isupper() else fix
                add(p, lid, text, m.start(), m.end(), f'{fix} {w}', 'article', f'"{art}" before "{w}"')
        # portal R-6.6 blocks the job with no other fix (wfa 2026-12-10: "Tata Communications’s solutions")
        for m in re.finditer(r"Tata\s+Communications([’'])s(?![A-Za-z])", text):
            add(p, lid, text, m.start(), m.end(), f'Tata Communications{m.group(1)}', 'possessive', 'never "Tata Communications’s" (portal R-6.6)')
        for m in re.finditer(r'(\w) - (\w)', text):
            add(p, lid, text, m.start(), m.end(), f'{m.group(1)} – {m.group(2)}', 'dash', 'spaced hyphen used as a dash')
        for m in WORD.finditer(text):
            w = m.group(0)
            if w.lower() in wrong:
                fix = wrong[w.lower()]; fix = fix.capitalize() if w[0].isupper() else fix
                add(p, lid, text, m.start(), m.end(), fix, 'spelling variant', f'document is {variant} English ({max(uk, us)} vs {min(uk, us)})')
        for m in re.finditer(r'\b([a-z]+) ([a-z]+)\b', text, re.I):
            j = f'{m.group(1)}-{m.group(2)}'.lower()
            if hyph[j] >= 2:
                add(p, lid, text, m.start(), m.end(), f'{m.group(1)}-{m.group(2)}', 'hyphenation', f'"{j}" is hyphenated {hyph[j]}x elsewhere (check noun vs adjective use)')
    return variant, cands


def selftest():
    assert scan([(1, 'P1.L1', 'Data Centre, favourite instalments; centralized, optimized', False)])[0] == 'mixed'
    v, c = scan([(1, 'P1.L1', 'Our organisation and the the centre', False), (1, 'P1.L2', 'a organisation with an unified view', False),
                 (1, 'P1.L3', 'one organization - fast', False), (1, 'P1.L4', 'a “quote the the”', True)])
    src = {'P1.L1': 'Our organisation and the the centre', 'P1.L2': 'a organisation with an unified view', 'P1.L3': 'one organization - fast'}
    for x in c: src[x['line']] = src[x['line']].replace(x['original'], x['proposed'], 1)
    assert v == 'UK', v
    assert src == {'P1.L1': 'Our organisation and the centre', 'P1.L2': 'an organisation with a unified view', 'P1.L3': 'one organisation – fast'}, src
    assert all(x['line'] != 'P1.L4' for x in c)  # protected line untouched
    c = scan([(1, 'P1.L1', 'Tata Communications’s solutions', False)])[1]
    assert [(x['original'], x['proposed']) for x in c] in ([('’s', '’')], [('Communications’s', 'Communications’')], [('Tata Communications’s', 'Tata Communications’')]), c
    assert CITE.search('2. Data center demands, McKinsey, 2025') and not CITE.search('data centres built for workloads')


if __name__ == '__main__':
    selftest()
    job = pathlib.Path(sys.argv[1])
    lines = lines_of(job / '00-source/source.pdf')
    variant, cands = scan(lines)
    wrong = US_UK if variant == 'UK' else UK_US if variant == 'US' else {}
    # off-variant words in quotes / legal / citations stay as the source: compare.mjs K5 accepts exactly these
    kept = [dict(page=p, word=w.lower()) for p, _, t, prot in lines if prot for w in WORD.findall(t) if w.lower() in wrong]
    out = job / '01-analysis/grammar-candidates.json'
    out.write_text(json.dumps(dict(variant=variant, candidates=cands, kept=kept), indent=1, ensure_ascii=False), encoding='utf-8')
    cmap = job / 'approved-change-map.md'   # compare.mjs K5 reads the variant from this header line
    if variant and cmap.exists():
        md = cmap.read_text(encoding='utf-8')
        line = f'Spelling variant: {variant} English (grammar_scan; CLAUDE.md decision 2026-11-27).' if variant != 'mixed' else \
            'Spelling variant: mixed, no clear majority: spelling kept as the source (grammar_scan; CLAUDE.md decision 2026-11-27).'
        md = re.sub(r'^Spelling variant:.*$', line, md, flags=re.M) if re.search(r'^Spelling variant:', md, re.M) \
            else md.replace('\n## Change Control Manifest', f'{line}\n\n## Change Control Manifest', 1)
        cmap.write_text(md, encoding='utf-8')
    print(f'grammar_scan: {variant or "unknown"} English, {len(cands)} candidates -> {out}')
