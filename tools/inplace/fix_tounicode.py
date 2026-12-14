"""Repair the text map of Figma Type3 fonts in a job's source copy, before anything reads its text.
Figma exports write some glyph codes with an empty ToUnicode entry ("<8E> <>": mobile-first-guide 2026-12-08, 33 codes:
list numbers, bullets, the last letter of many lines). MuPDF then reads the code itself as the character ("Personalizatioy",
"xz" for "2."), and every tool downstream re-sets or compares those wrong letters. The page picture is not touched.
  - a code whose glyph program (metrics) is the same as glyphs that all map to one character -> that character
  - any other empty code -> a private-use character (U+E000 + code; MuPDF ignores U+FFFD and reads the code again):
    unknown, so font_swap keeps it as artwork (its outline stays) and never re-sets it
A glyph code with no entry at all is treated the same way.
Tagged PDFs: /ActualText on structure elements is removed (ricoh-europe 2026-12-09). MuPDF 1.25+ spreads a paragraph's
ActualText over its glyphs, one character further off per line ("trac" / "k record"), so every edit landed on the wrong
glyphs; it would also keep the old names hidden in the tags of the output. The glyphs' own text is the same words.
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
        cp = doc.xref_get_key(x, 'CharProcs')   # inline dict, or a reference to one (draft-8th-september 2026-12-09)
        procs = dict(re.findall(r'/([^\s/]+)\s+(\d+) 0 R', doc.xref_object(int(cp[1].split()[0])) if cp[0] == 'xref' else cp[1]))
        glyph = {c: doc.xref_stream(int(procs[n])).strip() for c, n in names.items() if n in procs}
        text = {int(a, 16): bytes.fromhex(b.decode()).decode('utf-16-be', 'replace') for a, b in ENTRY.findall(doc.xref_stream(tu))}
        out[x] = (tu, glyph, text)
    return out


def ligatures(doc):
    """Simple fonts with no ToUnicode whose /Differences name ligature glyphs (red-cross p5 2026-12-09: /f_t.liga read "f"
    by MuPDF and "" by pdf.js, so "after" became "afer"/"aer"): a ToUnicode with those codes only ("ft"). Other codes still
    come from the encoding in both readers. -> codes mapped."""
    n = 0
    for x in sorted({f[0] for pg in doc for f in pg.get_fonts(full=True) if f[2] in ('Type1', 'TrueType')}):
        if doc.xref_get_key(x, 'ToUnicode')[0] != 'null': continue
        lig, code = {}, 0
        for num, name in re.findall(r'(\d+)(?=\s*/|\s*\])|/([^\s/\[\]]+)', doc.xref_get_key(x, 'Encoding/Differences')[1].strip('[]') + ' '):
            if num: code = int(num); continue
            parts = name.split('.')[0].split('_')
            word = ''.join(parts) if len(parts) > 1 and all(re.fullmatch(r'[A-Za-z]', p) for p in parts) else \
                {'fi': 'fi', 'fl': 'fl', 'ff': 'ff', 'ffi': 'ffi', 'ffl': 'ffl'}.get(parts[0], '')
            if word: lig[code] = word
            code += 1
        if not lig: continue
        cm = (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Lig def /CMapType 2 def\n'
              b'1 begincodespacerange <00> <FF> endcodespacerange\n%d beginbfchar\n' % len(lig)
              + b''.join(b'<%02X> <%s>\n' % (c, w.encode('utf-16-be').hex().upper().encode()) for c, w in lig.items())
              + b'endbfchar endcmap CMapName currentdict /CMap defineresource pop end end')
        s = doc.get_new_xref(); doc.update_object(s, '<<>>'); doc.update_stream(s, cm)
        doc.xref_set_key(x, 'ToUnicode', f'{s} 0 R'); n += len(lig)
    return n


def title_case(doc):
    """Figma's Title Case transform (verisure p4-p6, grofers p4/p5, isansys 2026-12-09): the capital glyph is drawn but
    the text map gives the small letter ("helped" under "Helped"), so every re-set line lost its capitals. A code mapped to
    a small letter whose glyph metrics (the d1 line: width + box) are exactly those of a glyph mapped to the capital of the
    same letter anywhere in the document is that capital. Metrics, not the whole program: Figma writes the same outline
    with different rounding. shortcut: a capital with no correctly mapped twin anywhere stays small; upgrade with an
    outline comparison if one is reported."""
    fonts = type3_fonts(doc)
    caps = collections.defaultdict(set)
    for x, (_, glyph, text) in fonts.items():
        # a font that maps small drawings to capitals (private-5g 2026-12-14: font 149 gave "A"/"P"/"T" to its x-height
        # and descender letters) is no witness: its "capitals" made every body letter of the same box a capital
        # ("suPPoRTs mIssIon cRITIcaL")
        if sum(text[c].isupper() for c in glyph_low(doc, x, glyph, text)) >= 3: continue
        for c, t in text.items():
            if c in glyph and len(t) == 1 and t.isupper(): caps[t].add(glyph[c].split(b'\n')[0])
    # a font's change that adds capitals inside lower-case words ("suPPoRTs", "NETwOrk") is undone: Title Case and
    # all-caps repairs never do that (private-5g 2026-12-14: metrics twins across 14 fonts of one family were not twins)
    # (a few are fine: draft-8th-september's heading fix also gives "WITh", left to a change-map row; undone only when
    # over a quarter of the words a font's change touches come out mixed)
    words = lambda: re.findall(r'[^\W\d_]{2,}', ' '.join(p.get_text() for p in pymupdf.open('pdf', doc.tobytes(garbage=0))))
    mixed = lambda w: not (w.islower() or w.isupper() or w[0].isupper() and w[1:].islower())
    n, base = 0, None
    for x, (tu, glyph, text) in fonts.items():
        low = glyph_low(doc, x, glyph, text)
        up = {c for c, t in text.items() if c in glyph and len(t) == 1 and t.islower() and c not in low and glyph[c].split(b'\n')[0] in caps.get(t.upper(), ())}
        up |= glyph_cap(doc, x, glyph, text) - low
        down = {c for c in low if text[c].isupper()}
        if not up and not down: continue
        hx = lambda c: (text[c].lower() if c in down else text[c].upper()).encode('utf-16-be').hex().upper().encode()
        if base is None: base = words()
        old = doc.xref_stream(tu)
        doc.update_stream(tu, ENTRY.sub(lambda m: b'<%s> <%s>' % (m[1], hx(int(m[1], 16))) if int(m[1], 16) in up | down else m[0], old))
        now = words()
        # small letters drawn but mapped to capitals: i and l have ascenders, so glyph_low leaves "ruraL scenarIo"
        # (smart-metering p5 2026-12-14: "Rural scenario" read "RURAL SCENARIO"); with I/L small too, if that is cleaner
        for c in sorted(c for c, t in text.items() if t in ('I', 'L') and c in glyph) if down and len(now) == len(base) else ():
            first = doc.xref_stream(tu); down.add(c)
            doc.update_stream(tu, ENTRY.sub(lambda m: b'<%s> <%s>' % (m[1], hx(int(m[1], 16))) if int(m[1], 16) in up | down else m[0], old))
            alt = words()
            if len(alt) == len(base) and sum(map(mixed, alt)) < sum(map(mixed, now)): now = alt
            else: down.discard(c); doc.update_stream(tu, first)
        hit = [w for v, w in zip(base, now) if v != w]
        if len(now) == len(base) and sum(map(mixed, hit)) - sum(mixed(v) for v, w in zip(base, now) if v != w) > len(hit) / 4:
            doc.update_stream(tu, old); continue
        base = now; n += len(up) + len(down)
    return n


def small_il(doc):
    """Codes mapped to "I" / "L" that draw the small letter (india-smart-metering 2026-12-14: "ExecutIve summary",
    "probLem", "Last-mILe"; i and l have ascenders, so glyph_low and the metrics twins cannot tell them). Each such code is
    tried as the small letter and kept only when it clears at least two mixed-case words ("ExecutIve" -> "Executive")
    and makes none ("IoT" -> "ioT" is refused; "India" -> "india" clears nothing, so it stays). -> codes changed."""
    words = lambda: re.findall(r'[^\W\d_]{2,}', ' '.join(p.get_text() for p in pymupdf.open('pdf', doc.tobytes(garbage=0))))
    mixed = lambda w: not (w.islower() or w.isupper() or w[0].isupper() and w[1:].islower())
    n, base = 0, None
    for x, (tu, glyph, text) in type3_fonts(doc).items():
        for c in [c for c, t in text.items() if t in ('I', 'L') and c in glyph]:
            if base is None: base = words()
            old = doc.xref_stream(tu)
            doc.update_stream(tu, ENTRY.sub(lambda m: b'<%s> <%s>' % (m[1], text[c].lower().encode('utf-16-be').hex().upper().encode()) if int(m[1], 16) == c else m[0], old))
            now = words()
            if len(now) != len(base): doc.update_stream(tu, old); continue
            made = sum(mixed(w) and not mixed(v) for v, w in zip(base, now)); cleared = sum(mixed(v) and not mixed(w) for v, w in zip(base, now))
            if cleared >= 2 and not made: base = now; n += 1
            else: doc.update_stream(tu, old)
    return n


def glyph_low(doc, x, glyph, text):
    """Codes of a letter with no ascender (a c e m ...) whose glyph top is at x-height (< 0.6 em): a small letter, whatever
    its map says. AirAsia 2026-12-09: the small "a" was mapped to "A" in one font, so its metrics counted as a capital and
    the metrics rule above turned every "a" into "A" ("TAtA CommunicAtions")."""
    fm = doc.xref_get_key(x, 'FontMatrix')[1].strip('[]').split()
    d = float(fm[3]) if len(fm) == 6 else 0
    low = set()
    for c, t in text.items():
        p = glyph.get(c, b'').split(b'\n')[0].split()
        if len(t) == 1 and t.lower() in 'acemnorsuvwxz' and len(p) == 7 and p[6] == b'd1' and 0 < float(p[5]) * d < 0.6: low.add(c)
    return low


def glyph_cap(doc, x, glyph, text):
    """Codes mapped to a small letter whose box is a capital's (draft-8th-september p1 2026-12-09: "REIMAgINE ... WITh ...
    ExPERIENCE", capitals with no correctly mapped twin, so the metrics rule above missed them):
      x-height letters reaching >= 0.68 em; g p q y with no descender (bottom > -0.05 em);
    shortcut: ascender letters (b d f h k l t) are left: their height and width do not tell a capital (tried 2026-12-09:
      cap-height and width rules made "tHe", "anD", "oFFer" in cx-infographic / from-contact); needs an outline compare."""
    fm = doc.xref_get_key(x, 'FontMatrix')[1].strip('[]').split()
    d = float(fm[3]) if len(fm) == 6 else 0
    box = {}
    for c, t in text.items():
        p = glyph.get(c, b'').split(b'\n')[0].split()
        if len(p) == 7 and p[6] == b'd1' and len(t.strip('\n')) == 1: box[c] = (t.strip('\n'), float(p[3]) * d, float(p[5]) * d)   # d1: wx wy llx lly urx ury
    up = set()
    for c, (t, bot, top) in box.items():
        if t in 'acemnorsuvwxz' and top >= 0.68: up.add(c)
        elif t in 'gpqy' and bot > -0.05 and top > 0.6: up.add(c)
    return up


def main(pdf):
    doc = pymupdf.open(pdf)
    lig = ligatures(doc)
    caps = title_case(doc) + small_il(doc)
    # a Type3 FontDescriptor with no FontName makes pdf.js drop the font ("invalid font name"): no source text at all for
    # the content check, every word "extra" (india-smart-metering 2026-12-14, 19 fonts)
    named = 0
    for x in range(1, doc.xref_length()):
        if doc.xref_get_key(x, 'Subtype')[1] == '/Type3' and doc.xref_get_key(x, 'FontDescriptor')[0] != 'null' and doc.xref_get_key(x, 'FontDescriptor/FontName')[0] == 'null':
            doc.xref_set_key(x, 'FontDescriptor/FontName', f'/T3Font{x}'); named += 1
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
    # shortcut: struct-tree ActualText only; inline "/Span <</ActualText ...>> BDC" in content streams is left, strip it too if it shows up
    actual = [x for x in range(1, doc.xref_length()) if doc.xref_get_key(x, 'Type')[1] == '/StructElem' and doc.xref_get_key(x, 'ActualText')[0] != 'null']
    for x in actual: doc.xref_set_key(x, 'ActualText', 'null')
    if known or unknown or actual or lig or caps or named:
        doc.save(pdf + '.tmp', garbage=0, deflate=True); doc.close(); os.replace(pdf + '.tmp', pdf)
        assert all(text.get(c) for _, glyph, text in type3_fonts(pymupdf.open(pdf)).values() for c in glyph), 'glyph codes without text left'
    print(f'fix_tounicode: {known} glyph code(s) given their character, {unknown} marked unknown (kept as artwork), {len(actual)} tag ActualText removed, {lig} ligature code(s) given their letters, {caps} Title Case capital(s) restored, {named} Type3 font(s) named')


if __name__ == '__main__':
    main(sys.argv[1])
