"""Drop hidden duplicate text layers in place: a BT..ET block that is byte-identical to an earlier one on the same page
(same font, position and glyphs = a faux-bold double strike) is removed. Nothing else is touched.
Usage: python -P -E tools/inplace/dedupe_text.py <in.pdf> <out.pdf>
shortcut: only blocks in the page's own content stream, only exact repeats; upgrade for copies drawn inside forms."""
import re, sys
import pymupdf

doc = pymupdf.open(sys.argv[1])
for page in doc:
    page.clean_contents()
    x = page.get_contents()[0]
    st = doc.xref_stream(x)
    seen, drop = set(), 0
    def keep(m):
        global drop
        b = m.group(0)
        if b in seen: drop += 1; return b''
        seen.add(b); return b
    new = re.sub(rb'BT\b.*?\bET', keep, st, flags=re.S)
    if drop:
        doc.update_stream(x, new); print(f'p{page.number + 1}: removed {drop} duplicate text block(s)')
doc.save(sys.argv[2], garbage=3, deflate=True)
