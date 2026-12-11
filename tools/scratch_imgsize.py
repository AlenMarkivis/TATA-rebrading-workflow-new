import pymupdf
d = pymupdf.open('jobs/anonymous-siem-case-study-final/02-inplace/v2-text.pdf')
for pno in (1, 2):
    for img in d[pno].get_images(full=True):
        print('page', pno + 1, 'xref', img[0], 'size', str(img[2]) + 'x' + str(img[3]), 'name', img[7])
