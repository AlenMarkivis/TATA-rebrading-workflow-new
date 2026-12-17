"""Light redesign: does the new page keep the source's layout? (user 2026-12-17: "the information hierarchy and layout
of the source document should be respected")

  python -P -E tools/light/layoutcheck.py jobs/<slug> [lightDir=jobs/<slug>/03-build/light]

Each source text line (text.json, with its box) is found again in light.pdf by its first words. It has MOVED when its
height on the page changed by more than 12% of the page, or it changed column (left / centre / right third). Its
HIERARCHY changed when its size relative to the page's body text grew or shrank by more than 35% (a heading demoted,
body text promoted; text-layer pages only). Writes
lightDir/layout.json; prints per page "N of M lines moved" and the moved ones. A page with more than 25% moved lines
is a layout change: a remark for the designer to fix (render.py runs this after each build), not a delivery stop.
"""
import json, os, re, sys
import pymupdf

LIMIT_DY, LIMIT_SHARE, LIMIT_SIZE = 0.12, 0.25, 0.35


def norm(t): return re.findall(r'[a-z0-9]+', t.lower().replace('\u2019', "'"))


def side(x0, x1, W):
    """Which column a line sits in: L / C / R thirds by its centre; a line over most of the width is F (full)."""
    if (x1 - x0) / W > 0.6: return 'F'
    c = (x0 + x1) / 2 / W
    return 'L' if c < 0.37 else 'R' if c > 0.63 else 'C'


def median(v): v = sorted(v); return v[len(v) // 2] if v else 1


def main(job, d=None):
    d = d or os.path.join(job, '03-build', 'light')
    tj = json.load(open(os.path.join(d, 'text.json'), encoding='utf-8'))
    doc = json.load(open(os.path.join(d, 'content.json'), encoding='utf-8'))
    src, out = pymupdf.open(os.path.join(job, '00-source', 'source.pdf')), pymupdf.open(os.path.join(d, 'light.pdf'))
    res = []
    for p in tj['pages']:
        n = p['page']
        if n > len(out) or doc['pages'][n - 1].get('keep_source'): continue
        SW, SH = src[n - 1].rect.width, src[n - 1].rect.height
        OW, OH = out[n - 1].rect.width, out[n - 1].rect.height
        olines = []
        for b in out[n - 1].get_text('dict')['blocks']:
            for l in b.get('lines', []):
                t = ''.join(s['text'] for s in l['spans'])
                if t.strip(): olines.append((norm(t), l['bbox'], max(s['size'] for s in l['spans'])))
        body_s = median([l['size'] for l in p['lines'] if l.get('size')]); body_o = median([sz for _, _, sz in olines])
        moved, demoted, matched = [], [], 0
        for l in p['lines']:
            ws = norm(l['t'])
            if not ws or not l.get('bbox'): continue
            key = ws[:3]   # a short line (a heading) must be a whole output line
            m = next(((bb, sz) for ow, bb, sz in olines if (ow == ws if len(ws) < 4 else any(ow[i:i + 3] == key for i in range(max(1, len(ow) - 2))))), None)
            if not m: continue
            hit, osz = m; matched += 1
            if l.get('size'):
                rs, ro = l['size'] / body_s, osz / body_o
                if abs(ro - rs) / rs > LIMIT_SIZE: demoted.append(dict(text=l['t'][:60], source=round(rs, 2), now=round(ro, 2)))
            sb = l['bbox']; dy = ((hit[1] + hit[3]) / 2 / OH) - ((sb[1] + sb[3]) / 2 / SH)
            s0, s1 = side(sb[0], sb[2], SW), side(hit[0], hit[2], OW)
            if abs(dy) > LIMIT_DY or (s0 != s1 and 'F' not in (s0, s1)):
                moved.append(dict(text=l['t'][:60], dy=round(dy, 2), side=f'{s0}->{s1}'))
        share = len(moved) / matched if matched else 0
        res.append(dict(page=n, matched=matched, moved=len(moved), share=round(share, 2), changed=share > LIMIT_SHARE, lines=moved, hierarchy=demoted))
        print(f"layout p{n}: {len(moved)} of {matched} lines moved{' - LAYOUT CHANGED' if share > LIMIT_SHARE else ''}; "
              f"{len(demoted)} change(s) of hierarchy (size vs body text)"
              + ''.join(f"\n   moved {m['side']} dy {m['dy']:+.2f}: {m['text']}" for m in moved[:8])
              + ''.join(f"\n   size x{h['source']} -> x{h['now']}: {h['text']}" for h in demoted[:8]))
    json.dump(res, open(os.path.join(d, 'layout.json'), 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(*sys.argv[1:3]))
