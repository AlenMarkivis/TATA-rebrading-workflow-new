import pymupdf, re, sys
sys.path.insert(0, "D:/TATA Rebrand Workflow/tools/inplace")
from design import ops, page_stream

doc = pymupdf.open("D:/TATA Rebrand Workflow/jobs/quarterly-cyber-threat-insights-for-executives-q2-2024/02-inplace/v2-text.pdf")
page = doc[6]
mm = ops(doc.xref_stream(page_stream(doc, page)))
for op in [2,5,17,30,45,3,6,18,31,46,1,4,16,29,44]:
    name = mm[op].group(1).decode()
    t, v = doc.xref_get_key(page.xref, 'Resources/Shading/' + name)
    todo = [int(v.split()[0])]; seen=set(); colours=[]
    while todo:
        x = todo.pop()
        if x in seen: continue
        seen.add(x); ob = doc.xref_object(x)
        todo += [int(r) for r in re.findall(r'(\d+) 0 R', ob) if doc.xref_get_key(int(r), 'FunctionType')[0] != 'null']
        for m in re.finditer(r'(/C[01])\s*\[([^\]]*)\]', ob):
            c=[float(q) for q in m.group(2).split()]
            if len(c)==3:
                hexv='#%02X%02X%02X'%tuple(round(q*255) for q in c)
                colours.append(hexv)
    print(f"op {op} ({name}):", sorted(set(colours)))
