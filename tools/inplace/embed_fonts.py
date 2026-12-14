"""Embed fonts the PDF uses but doesn't embed (CLAUDE.md 2026-12-02: always embed fonts). Attaches the Windows
Trebuchet MS file to every non-embedded simple TrueType Trebuchet font. Widths/encoding stay the source's.
No subsetting: PyMuPDF's subset_fonts() garbles these simple WinAnsi fonts (spaces, h, y, o lost; SEBI ebook).

  python -P -E tools/inplace/embed_fonts.py <in.pdf> <out.pdf>

Fonts it can't embed (other families, Type0/CID, Type1) are printed as WARN; check-pdf in qa.py reports them as ERROR.
shortcut: simple TrueType Trebuchet only, whole font file (~0.5 MB per style); add families to FILES when a PDF needs them.
"""
import pathlib, re, sys
import pymupdf

FILES = {'TrebuchetMS': 'trebuc.ttf', 'TrebuchetMS-Bold': 'trebucbd.ttf',
         'TrebuchetMS-Italic': 'trebucit.ttf', 'TrebuchetMS-BoldItalic': 'trebucbi.ttf',
         'Trebuchet-BoldItalic': 'trebucbi.ttf'}


def legacy_tokens():
    """[(token, case_sensitive)]: the portal check's own list (R-3.1 reads the title too; Roampulse brochure 2026-12-14)."""
    src = open(pathlib.Path(__file__).resolve().parents[1] / 'portal/nameMap.data.ts', encoding='utf-8').read()
    block = src.split('LEGACY_TOKENS', 1)[1].split('];', 1)[0]
    return [(t, cs == 'true') for t, cs in re.findall(r'"token": "([^"]+)".*?"caseSensitive": (true|false)', block, re.S)] + [('Kalerya', False)]


def font_file(base):
    """'TrebuchetMS,Bold' / 'TrebuchetMS-Bold' -> Windows font path, or None."""
    f = FILES.get(base.lstrip('/').replace(',', '-'))
    return f and 'C:/Windows/Fonts/' + f


def main(src, dst):
    d = pymupdf.open(src); done, cache = [], {}
    for x in range(1, d.xref_length()):
        if d.xref_get_key(x, 'Type')[1] != '/Font' or d.xref_get_key(x, 'Subtype')[1] != '/TrueType': continue
        t, fd = d.xref_get_key(x, 'FontDescriptor')
        if t != 'xref': continue
        fdx = int(fd.split()[0])
        if any(d.xref_get_key(fdx, k)[0] != 'null' for k in ('FontFile', 'FontFile2', 'FontFile3')): continue
        base = d.xref_get_key(x, 'BaseFont')[1]
        path = font_file(base)
        if not path: continue
        if path not in cache:                 # one stream per font file, shared by every font dict using it
            data = open(path, 'rb').read()
            sx = d.get_new_xref(); d.update_object(sx, '<<>>'); d.update_stream(sx, data)
            d.xref_set_key(sx, 'Length1', str(len(data))); cache[path] = sx
        d.xref_set_key(fdx, 'FontFile2', f'{cache[path]} 0 R'); done.append(base.lstrip('/'))
    left = sorted({f[3] for p in range(len(d)) for f in d.get_page_fonts(p) if f[1] == 'n/a'})
    title = d.metadata.get('title') or ''
    # letter boundaries, not \b: the underscore in 'TC_CloudLyte Infographics' is a word character (retail 2026-12-07)
    if any(re.search(r'(?<![A-Za-z])' + re.escape(t) + r'(?![A-Za-z])', title, 0 if cs else re.I) for t, cs in legacy_tokens()):
        # K6: no old name in the title. The cover's largest text (already rebranded) is the title; nothing invented
        spans = [s for b in d[0].get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans'] if s['text'].strip()]
        top = max((s['size'] for s in spans), default=0)
        # within 15 % of the largest: a title line set a little smaller to fit (RoamPulse cover badge 2026-12-14)
        new = ' '.join(s['text'].strip() for s in spans if s['size'] >= 0.85 * top - 0.5)
        d.set_metadata({**d.metadata, 'title': new}); print(f'  title (K6): "{title}" -> "{new}"')
    # "0 0 0 rg Q": what a redaction leaves of default-black text (boost p7 2026-12-08). It paints nothing, but
    # check-pdf counts the operator as old-palette black
    for p in d:
        for x in p.get_contents():
            s = d.xref_stream(x); t = re.sub(rb'(?<![\d.])0 0 0 rg(\s+Q)(?![A-Za-z*])', rb'\1', s)
            if t != s: d.update_stream(x, t)
    d.save(dst, garbage=3, deflate=True)
    print(f'embedded {len(done)} fonts ({", ".join(sorted(set(done))) or "none needed"}) -> {dst}')
    if left: print('  WARN still not embedded:', ', '.join(left))


if __name__ == '__main__':
    assert font_file('/TrebuchetMS,Bold').endswith('trebucbd.ttf') and font_file('Arial') is None
    main(*sys.argv[1:3])
