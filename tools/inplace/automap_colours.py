"""First colour map for one job, by role, without an agent (FINAL-PLAN step 4). Palette only: never sampled from
reference PDFs (CLAUDE.md 2026-12-03: Royal #003080, Cobalt #144CA7, Azure #00AAFF, Grey #717171, white).

  python -P -E tools/inplace/automap_colours.py jobs/<slug> [--force]
  -> 02-inplace/colour-map.json (kept if it exists, unless --force) + 01-analysis/colour-proposal.md

Text colours (spans): neutral greys/blacks -> Grey for body, Royal where the colour is mostly heading-size; blues and
teals -> Royal (dark) / Cobalt (mid); text on a dark background -> white (text_dark). Fill colours (the colours
recolor.py leaves unchanged): blue/teal family by lightness -> Royal / Cobalt / Azure / white (light panels).
Never mapped: black/white/greys in fills (masks, photos), the Tata wordmark blue (#3D85C6 family, "keep"), and any
other hue (orange, green, red...): those are Flagged colours for the advisor / user (legends can carry meaning).
"""
import colorsys, json, pathlib, re, subprocess, sys
import pymupdf

ROYAL, COBALT, AZURE, GREY, WHITE = '#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF'
PALETTE = {ROYAL, COBALT, AZURE, GREY, WHITE}
WORDMARK = [(0x3D, 0x85, 0xC6)]  # Tata Communications logo blue: never recoloured
ROOT = pathlib.Path(__file__).resolve().parents[2]


def rgb(h): return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def hls(h):
    r, g, b = (c / 255 for c in rgb(h))
    return colorsys.rgb_to_hls(r, g, b)  # hue 0-1, lightness 0-1, saturation 0-1


def family(h):
    """'neutral' | 'blue' (blues, navies, teals, cyans) | 'other' (a hue outside the brand family)."""
    hue, l, s = hls(h)
    r, g, b = rgb(h)
    if s < 0.18 or max(r, g, b) - min(r, g, b) < 28: return 'neutral'
    return 'blue' if 0.42 <= hue <= 0.72 else 'other'


def is_wordmark(h): return any(all(abs(a - b) <= 8 for a, b in zip(rgb(h), w)) for w in WORDMARK)


def text_colours(pdf):
    """{hex: {'chars': n, 'big': n (chars >= 13 pt or bold >= 11 pt)}} for live text."""
    out = {}
    for page in pymupdf.open(pdf):
        for b in page.get_text('dict')['blocks']:
            for ln in b.get('lines', []):
                for s in ln['spans']:
                    t = s['text'].strip()
                    if not t or s['alpha'] == 0: continue
                    h = '#%06X' % s['color']
                    d = out.setdefault(h, {'chars': 0, 'big': 0})
                    d['chars'] += len(t)
                    if s['size'] >= 13 or (s['size'] >= 11 and (s['flags'] & 16 or 'Bold' in s['font'])): d['big'] += len(t)
    return out


def fill_colours(pdf):
    """Colours recolor.py meets with an empty map, by use count (paths, strokes, shadings and text together)."""
    tmp = pathlib.Path(pdf).parent.parent / '01-analysis' / '_empty-map.json'
    tmp.write_text('{"tolerance": 6}')
    r = subprocess.run([sys.executable, '-P', '-E', str(ROOT / 'tools/inplace/recolor.py'), str(pdf), str(tmp.with_suffix('.pdf')), str(tmp)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    tmp.unlink(); tmp.with_suffix('.pdf').unlink(missing_ok=True)
    if r.returncode: raise SystemExit(f'recolor dry run failed: {r.stderr.strip()[-300:]}')
    line = next((l for l in r.stdout.splitlines() if 'left unchanged' in l), '')
    return {h: int(n) for h, n in re.findall(r'(#[0-9A-F]{6}) x(\d+)', line)}


def text_role(h, d):
    fam = family(h)
    if fam == 'other' or is_wordmark(h): return None
    l = hls(h)[1]
    if l > 0.85: return None                       # white-ish text: stays (it sits on a dark band)
    if fam == 'neutral': return ROYAL if d['big'] > d['chars'] / 2 and l < 0.3 else GREY
    return ROYAL if l < 0.3 else COBALT


def fill_role(h):
    if family(h) != 'blue' or is_wordmark(h): return None
    l = hls(h)[1]
    return ROYAL if l < 0.3 else COBALT if l < 0.55 else AZURE if l < 0.85 else WHITE


def propose(pdf):
    tc, fc = text_colours(pdf), fill_colours(pdf)
    text = {h: text_role(h, d) for h, d in tc.items() if h not in PALETTE}
    fill = {h: fill_role(h) for h in fc if h not in PALETTE}
    flagged = sorted({h for h in list(tc) + list(fc) if family(h) == 'other' and h not in PALETTE})
    keep = sorted({h for h in list(tc) + list(fc) if is_wordmark(h)})
    cmap = {'tolerance': 6,
            'text': {h: v for h, v in text.items() if v},
            'text_dark': {h: WHITE for h in tc if h not in PALETTE and family(h) != 'other' and not is_wordmark(h)},
            'fill': {h: v for h, v in fill.items() if v}, 'keep': keep}
    return cmap, tc, fc, flagged


def selftest():
    assert family('#009E99') == 'blue' and family('#58595B') == 'neutral' and family('#EC9B31') == 'other'
    assert fill_role('#082B51') == ROYAL and fill_role('#0057CA') == COBALT and fill_role('#CCDEF5') == WHITE
    assert text_role('#58595B', {'chars': 100, 'big': 0}) == GREY and text_role('#082B51', {'chars': 10, 'big': 9}) == ROYAL
    assert is_wordmark('#3D87C7') and fill_role('#3D85C6') is None


if __name__ == '__main__':
    selftest()
    job = pathlib.Path(sys.argv[1]); pdf = job / '00-source/source.pdf'
    cmap, tc, fc, flagged = propose(pdf)
    out = job / '02-inplace/colour-map.json'; out.parent.mkdir(exist_ok=True)
    if out.exists() and '--force' not in sys.argv: print(f'kept existing {out}')
    else: out.write_text(json.dumps(cmap, indent=1), encoding='utf-8')
    md = ['# Colour proposal (automap_colours.py)', '', '| colour | use | family | text -> | fill -> |', '|---|---|---|---|---|']
    for h in sorted(set(tc) | set(fc), key=lambda h: -(tc.get(h, {}).get('chars', 0) + fc.get(h, 0))):
        md.append(f"| {h} | text {tc.get(h, {}).get('chars', 0)} chars, paint {fc.get(h, 0)} | {family(h)}{' (wordmark)' if is_wordmark(h) else ''} "
                  f"| {cmap['text'].get(h, '-')} | {cmap['fill'].get(h, '-')} |")
    md += ['', '**Flagged colours (outside the brand family: ask, never map):** ' + (', '.join(flagged) or 'none')]
    (job / '01-analysis/colour-proposal.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    print(f"automap_colours: text {len(cmap['text'])}, fill {len(cmap['fill'])}, flagged {len(flagged)} -> {out}")
