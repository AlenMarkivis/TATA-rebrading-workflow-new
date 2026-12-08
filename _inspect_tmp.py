import fitz
d=fitz.open('jobs/tata-communications-schindler-case-study/02-inplace/v2-text.pdf')
p=d[3]
print('rect', p.rect)
for i in p.get_images(full=True):
    print('IMG xref',i[0],'w',i[2],'h',i[3],'smask',i[1],'name',i[7])
for x in p.get_xobjects():
    print('XOBJ', x)
cs=p.read_contents().decode('latin-1')
print('stream len', len(cs))
print('re ops', cs.count(' re'))
