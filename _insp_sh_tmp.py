import sys, fitz, re
p = sys.argv[1]
d = fitz.open(p)
pg = d[0]
res = d.xref_get_key(pg.xref, "Resources")
rxref = int(res[1].split()[0]) if res[0]=='xref' else pg.xref
shd = d.xref_get_key(rxref, "Shading")
print("Shading entry:", shd)
src = shd[1] if shd[0] in ('dict','xref') else ''
if shd[0]=='xref':
    sx=int(shd[1].split()[0]); src=str(d.xref_get_keys(sx))
for m in re.finditer(r'/(\w+)\s+(\d+)\s+0\s+R', str(src)):
    name, sx = m.group(1), int(m.group(2))
    print("=== Shading", name, sx)
    for k in d.xref_get_keys(sx):
        print("   ", k, d.xref_get_key(sx,k))
    fnxref=None
    fn=d.xref_get_key(sx,"Function")
    print("   Function raw:", fn)
