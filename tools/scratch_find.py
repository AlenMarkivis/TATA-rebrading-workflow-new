import pymupdf

def dump(path, label):
    d = pymupdf.open(path)
    p = d[0]
    print('===', label, p.rect)
    data = p.get_text('rawdict')
    for b in data['blocks']:
        if b.get('type', 0) != 0:
            continue
        for l in b['lines']:
            for s in l['spans']:
                txt = ''.join(c['c'] for c in s['chars'])
                y = s['bbox'][1]
                if 850 < y < 1120:
                    col = s['color']
                    print('#%06X' % col, [round(c, 1) for c in s['bbox']], repr(txt))

dump('D:/TATA Rebrand Workflow/jobs/ransomware-rundown-the-leading-3-their-fallout-and-how-to-sa/00-source/source.pdf', 'SOURCE')
dump('D:/TATA Rebrand Workflow/jobs/ransomware-rundown-the-leading-3-their-fallout-and-how-to-sa/02-inplace/v2.pdf', 'V2')
