import pymupdf, re, sys
sys.path.insert(0, "tools/inplace")
import design as d
doc = pymupdf.open("jobs/cars24-case-study-cpaas/02-inplace/v2-text.pdf")
page = doc[1]
forms = d.page_forms(doc, page)
print("forms:", list(forms.keys()))
fx = forms.get(b'Fm1')
st = doc.xref_stream(fx)
print("Fm1 len", len(st))
print(st.decode('latin1'))
print("=== subforms ===")
for x in d.subforms(doc, fx):
    print("sub", x, doc.xref_get_key(x, 'Subtype'))
    print(doc.xref_stream(x).decode('latin1')[:1500])
