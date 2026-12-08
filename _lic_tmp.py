import pymupdf, re
base="D:/TATA Rebrand Workflow/jobs/build-vs-partner-a-three-year-tco-analysis-of-multi-agent-ai/"
for tag,f in [("SRC","00-source/source.pdf"),("OUT","02-inplace/v2.pdf")]:
    d=pymupdf.open(base+f)
    for pno in (6,15):
        for line in d[pno].get_text("text").splitlines():
            if re.search(r"licen",line,re.I):
                print(tag,"p"+str(pno+1),repr(line.strip()))
    d.close()
