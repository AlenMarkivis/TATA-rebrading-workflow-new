"""Repair the text map of Figma Type3 fonts in a job's source copy, before anything reads its text.
Figma exports write some glyph codes with an empty ToUnicode entry ("<8E> <>": mobile-first-guide 2026-12-08, 33 codes:
list numbers, bullets, the last letter of many lines). MuPDF then reads the code itself as the character ("Personalizatioy",
"xz" for "2."), and every tool downstream re-sets or compares those wrong letters. The page picture is not touched.
  - a code whose glyph program (metrics) is the same as glyphs that all map to one character -> that character
  - any other empty code -> a private-use character (U+E000 + code; MuPDF ignores U+FFFD and reads the code again):
    unknown, so font_swap keeps it as artwork (its outline stays) and never re-sets it
A glyph code with no entry at all is treated the same way.
Usage: python -P -E tools/inplace/fix_tounicode.py <pdf>     (rewritten in place only when something was repaired)
"""
import collections, os, re, sys
import pymupdf

ENTRY = re.compile(rb'<([0-9A-Fa-f]{2})>\s*<([0-9A-Fa-f]*)>')


def type3_fonts(doc):
    """{font xref: (ToUnicode xref, {code: glyph program}, {code: text or ''})} for Type3 fonts with a text map."""
    out = {}
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] != '/Type3' or doc.xref_get_key(x, 'ToUnicode')[0] != 'xref': continue
        tu = int(doc.xref_get_key(x, 'ToUnicode')[1].split()[0])
        names, code = {}, 0   # /Differences [ 0 /C0 /C1 ... ]: code -> glyph name
        for n, name in re.findall(r'(\d+)(?=\s*/|\s*\])|/([^\s/\[\]]+)', doc.xref_get_key(x, 'Encoding/Differences')[1].strip('[]') + ' '):
            if n: code = int(n)
            else: names[code] = name; code += 1
        procs = dict(re.findall(r'/([^\s/]+)\s+(\d+) 0 R', doc.xref_get_key(x, 'CharProcs')[1]))
        glyph = {c: doc.xref_stream(int(procs[n])).strip() for c, n in names.items() if n in procs}
        text = {int(a, 16): bytes.fromhex(b.decode()).decode('utf-16-be', 'replace') for a, b in ENTRY.findall(doc.xref_stream(tu))}
        out[x] = (tu, glyph, text)
    return out


def main(pdf):
    doc = pymupdf.open(pdf)
    fonts = type3_fonts(doc)
    votes = collections.defaultdict(set)   # glyph program -> characters it is mapped to anywhere in the document
    for _, glyph, text in fonts.values():
        for c, t in text.items():
            if t.strip('\n') and c in glyph: votes[glyph[c]].add(t.strip('\n'))   # Figma maps a line's last "." to ".\n" too
    known = unknown = 0
    for x, (tu, glyph, text) in fonts.items():
        fix = {}
        for c in glyph:
            if text.get(c): continue
            v = votes.get(glyph[c], ())
            fix[c] = next(iter(v)) if len(v) == 1 else chr(0xE000 + c)
            known += len(v) == 1; unknown += len(v) != 1
        if fix:
            hx = lambda c: fix[c].encode('utf-16-be').hex().upper().encode()
            s = ENTRY.sub(lambda m: m[0] if m[2] or int(m[1], 16) not in fix else b'<%s> <%s>' % (m[1], hx(int(m[1], 16))), doc.xref_stream(tu))
            new = b''.join(b'1 beginbfchar\n<%02X> <%s>\nendbfchar\n' % (c, hx(c)) for c in fix if c not in text)
            doc.update_stream(tu, s.replace(b'endcmap', new + b'endcmap', 1))
    if known or unknown:
        doc.save(pdf + '.tmp', garbage=0, deflate=True); doc.close(); os.replace(pdf + '.tmp', pdf)
        assert all(text.get(c) for _, glyph, text in type3_fonts(pymupdf.open(pdf)).values() for c in glyph), 'glyph codes without text left'
    print(f'fix_tounicode: {known} glyph code(s) given their character, {unknown} marked unknown (kept as artwork)')


if __name__ == '__main__':
    main(sys.argv[1])
