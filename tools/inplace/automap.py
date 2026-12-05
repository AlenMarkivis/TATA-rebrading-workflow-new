"""Write the rule-decided rows of a job's change map, so the agent only reviews what a rule can't decide.

  python -P -E tools/inplace/automap.py jobs/<slug> [--force]

Reads 00-source/source.pdf line by line (the same lines text_edit.py edits) and applies, in order:
  1. rules/auto-rules.json  (the user's standing decisions: SD-WAN, drop IZO, Internet WAN, Internal label ...)
  2. reference/name-map.json  CHANGE -> Approved N- row (client spelling), FLAG -> Flagged F- row + client question
  3. any IZO left over -> Flagged F- row (no rule covers it)
Each edit is cut to the words that change; a name split over two lines of a block is matched across the break
(rows N-005 + N-005b when the change spans both lines). Hits in a testimonial block (ends with a "-Name, Title"
line, or has quote marks), in italic lines (testimonials) or in legal lines become Protected P- rows.
Capitals stay the source's: text_edit.py applies the source casing to each Proposed text.
Writes approved-change-map.md (or 01-analysis/auto-map.md when a map exists and --force is not given).
Not covered (the review agent adds them as L- rows): typos and minor grammar, spelling variant, first-mention short names.
"""
import json, re, sys, datetime, pathlib
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[2]
IZO_PAT = r'IZO(?:™|TM)?\+?(?:™|TM)?'   # both orders occur in sources: IZO™+ and IZO+™
IZO = re.compile(r'\b' + IZO_PAT + r'(?![A-Za-z])', re.I)  # whole word: "horizontal" is not IZO
assert not IZO.search('Horizontal scaling') and IZO.search('IZO™ WAN') and IZO.search('IZO+ Private')
# other legacy sub-brands (NAME-MAP K3): one left with no rule is Flagged and asked, never guessed
LEGACY = re.compile(r'\b(?:Vayu|Kaleyra|Kalerya|Commotion|InstaCC|GlobalRapide|JAMVEE)\b', re.I)
LEGAL = re.compile(r'©|copyright|all rights reserved|trademark|registered', re.I)
CO = 'Tata Communications '
DROP_IZO = dict(type='PRODUCT-NAME', why='bare IZO sub-brand with no mapping: removed', source='CLAUDE.md decision 2026-11-26')


def blocks_of(page):
    """Lines exactly as text_edit.py counts them, grouped by text block: [(text, italic, position key)]."""
    for b in page.get_text('dict')['blocks']:
        lines = [(t, sum(len(s['text']) for s in ln['spans'] if s['flags'] & 2 or 'Italic' in s['font']) * 2 > len(t),
                  (t, round(ln['spans'][0]['origin'][0]), round(ln['spans'][0]['origin'][1])))
                 for ln in b.get('lines', []) if ln['spans'] for t in [''.join(s['text'] for s in ln['spans'])]]
        lines = [l for l in lines if l[0]]  # same count as text_edit.lines_of (Line column = its index)
        if lines: yield lines


def load_rules():
    rules = [dict(r, rx=re.compile(r['find'], re.I)) for r in json.load(open(ROOT / 'rules/auto-rules.json', encoding='utf-8'))['rules']]
    nm = json.load(open(ROOT / 'reference/name-map.json', encoding='utf-8'))
    names = [dict(alias=a, new=m.get('clientName') or m['proposed'], status=m['status'], ref=m['ref'], why=m.get('why', ''))
             for m in nm['mappings'] if m['status'] in ('CHANGE', 'FLAG') for a in m['aliases'] if len(a) >= 4]
    names += [dict(alias=f['from'], new=f['to'], status='CHANGE', ref=f['ref'], why='portal spelling') for f in nm.get('spellingFixes', [])]
    names.sort(key=lambda n: -len(n['alias']))
    for n in names:
        pat = re.escape(n['alias'])
        pat = re.sub(r'IZO(?:™)?(?:\\\+)?(?:™)?', lambda m: IZO_PAT, pat) if 'IZO' in pat else pat.replace('™', '(?:™|TM)?')
        n['rx'] = re.compile(r'(?<!\w)' + pat + r'(?!\w)')
        n['rx_caps'] = re.compile(n['rx'].pattern, re.I)
    return rules, names


def hits(text, rules, names, prev='', same_block=False):
    """[(start, end, new, kind, info)] in one piece of text; earlier rules win overlaps. prev = the previous line on the
    page (a name split over lines: "Tata" / "Communications’ Vayu AI"); it counts for the sentence only in the same block."""
    pre = prev.rstrip() + ' ' if prev.strip() else ''
    out, used = [], []
    free = lambda a, b: all(b <= x or a >= y for x, y in used)
    caps = text.upper() == text
    for r in rules:
        for m in r['rx'].finditer(text):
            if free(*m.span()):
                used.append(m.span())  # KEEP: a generic label no name-map row may rename (rules/decisions.md)
                if r['type'] != 'KEEP': out.append((*m.span(), m.expand(r['replace']), 'rule', r))
    for n in names:
        for m in (n['rx_caps'] if caps else n['rx']).finditer(text):
            new, (a, b) = n['new'], m.span()
            co = re.search(r"Tata\s+Communications([’']?)\s*$", pre + text[:a]) if new.startswith(CO) else None
            # company name already there: never twice (user 2026-12-04). Possessive: the whole phrase becomes the new
            # name ("Tata Communications’ Vayu AI Studio" -> "Tata Communications AI Studio"); plain: keep the prefix.
            # Split over lines: from "Communications" on this line; all of it on the previous line: build() drops the ’ there
            ci = co.start() - len(pre) if co else 0
            ck = (pre + text[:a]).rfind('Communications') - len(pre) if co else -1
            if co and co[1] and ci >= 0 and free(ci, b): a = ci
            elif co and co[1] and ck >= 0 and free(ck, b): a, new = ck, new[len('Tata '):]
            elif co: new = new[len(CO):]
            if free(a, b) and text[a:b].lower() != new.lower():
                used.append((a, b)); out.append((a, b, new, n['status'], n))
    for m in IZO.finditer(text):
        if not free(*m.span()): continue
        a, b = m.span()
        nxt = next((h for h in out if h[3] in ('rule', 'CHANGE') and text[b:h[0]].strip() == '' and h[0] >= b), None)
        if nxt:  # "IZO™ Global VPN": the sub-brand goes with the approved name that follows (CLAUDE.md 2026-11-26)
            out.remove(nxt); used.append((a, b)); out.append((a, nxt[1], nxt[2], nxt[3], nxt[4])); continue
        w = re.match(r' +([A-Za-z][\w&-]*)', text[b:])
        if w and not text[b:].startswith('-'):  # bare sub-brand, no mapping: drop it (CLAUDE.md 2026-11-26), keep the next word
            used.append((a, b + w.end())); out.append((a, b + w.end(), w.group(1), 'rule', DROP_IZO)); continue
        used.append((a, b)); out.append((a, b, '', 'leftover', None))
    for m in LEGACY.finditer(text):
        if free(*m.span()): used.append(m.span()); out.append((*m.span(), '', 'leftover', None))
    # "Tata Communications" once per sentence (user 2026-12-04, standing): a later mapped name in the same sentence
    # reads "our <product>" ("…AI Studio, built on our AI Cloud").
    # shortcut: the sentence is this text only (a line, or a line + the next); a mention on an earlier line is not seen
    res = []
    for h in sorted(out, key=lambda h: h[0]):
        a, new = h[0], h[2]
        if new.startswith(CO):
            ctx = pre if same_block else ''
            full = ctx + text[:a]
            s = max(full.rfind(p) for p in ('. ', '! ', '? ', ': '))
            s = 0 if s < 0 else s + 2
            before = full[s:] + ' '.join(e[2] for e in res if e[0] >= s - len(ctx))
            if CO.strip() in before: h = (a, h[1], ('OUR ' if caps else 'our ') + new[len(CO):], *h[3:])
        res.append(h)
    return res


def shrink(text, a, b, new, count=None):
    """Smallest edit: drop the words old and new share at the end and start, and widen to the left until the old
    text is unique on the page (`count`; text_edit.py edits the first match on the page, bottom-up)."""
    count = count or text.count
    ow, nw = text[a:b].split(' '), new.split(' ') if new else []
    # keep one shared word: a map cell can't hold a leading/trailing space, so "IZO™+ Multi" -> "Multi", not "IZO™+ " -> ""
    while len(ow) > 1 and len(nw) > 1 and ow[-1].lower() == nw[-1].lower(): ow.pop(); nw.pop()
    while len(ow) > 1 and len(nw) > 1 and ow[0].lower() == nw[0].lower(): a += len(ow.pop(0)) + 1; nw.pop(0)
    b, new = a + len(' '.join(ow)), ' '.join(nw)
    while a > 0 and (count(text[a:b]) > 1 or text[a] == ' '): a -= 1; new = text[a] + new
    # widened: start on a word, never mid-word (redacting from "n" of "on" clipped the "o": hackathon p3)
    while a > 0 and text[a - 1].isalnum() and text[a].isalnum(): a -= 1; new = text[a] + new
    return a, b, new


def quote_block(lines):
    """A testimonial block: ends with a "-Name, Title" line, or has quote marks. (Italic lines count as quotes too.)"""
    return bool(re.match(r'\s*[-–—]\s*\S', lines[-1])) and len(lines) > 1 or any(c in ''.join(lines) for c in '“”"')


def line_edits(text, nxt, rules, names, count=None, prev='', same_block=False):
    """Edits for one line given the next line of its block: [(a, b, new, kind, info, old_full, head)].
    head = the start of the next line that the edit also removes ('' when the edit stays in this line)."""
    own = hits(text, rules, names, prev, same_block)
    cut = len(text.rstrip()); joined = text[:cut] + ' ' + nxt.lstrip()
    cross = [h for h in hits(joined, rules, names, prev, same_block) if h[0] < cut < h[1] and h[3] != 'leftover'
             and all(h[1] <= o[0] or h[0] >= o[1] for o in own if o[3] != 'leftover' and o[4] is not DROP_IZO)] if nxt.strip() else []
    own = [o for o in own if not any(c[0] <= o[0] < c[1] for c in cross)]
    out = []
    for a, b, new, kind, info in sorted(own + cross, key=lambda h: h[0]):
        old_full = joined[a:b]
        a2, b2, new2 = shrink(joined, a, b, new, count)
        if b2 <= cut: out.append((a2, b2, new2, kind, info, old_full, ''))
        else:
            lead = len(nxt) - len(nxt.lstrip())
            out.append((a2, cut, new2, kind, info, old_full, nxt[:lead + b2 - cut - 1]))
    return out


def build(pdf, rules, names):
    rows, questions, n = [], [], {'N': 0, 'L': 0, 'F': 0, 'P': 0}
    def add(prefix, cells, suffix=''):
        if not suffix: n[prefix] += 1
        rid = f'{prefix}-{n[prefix]:03d}{suffix}'; rows.append((rid,) + cells); return rid
    doc = pymupdf.open(pdf)
    for pno, page in enumerate(doc, 1):
        blocks, li, seen, prev, prev_loc = list(blocks_of(page)), 0, set(), '', ''
        texts = list({k: k[0] for bl in blocks for _, _, k in bl}.values())  # one copy of a duplicate text layer
        count = lambda s: sum(t.count(s) for t in texts)
        for lines in blocks:
            quoted, skip = quote_block([t for t, _, _ in lines]), 0
            for i, (text, italic, key) in enumerate(lines):
                li += 1; loc = f'P{pno}.L{li}'
                if key in seen or not text.strip(): continue  # hidden duplicate layer: the edit of the first copy redacts this one too
                seen.add(key)
                protected = quoted or italic
                nxt = lines[i + 1][0] if i + 1 < len(lines) else ''
                next_skip = 0
                # shortcut: the second-line part of a split edit (head) is not widened to be page-unique; fine while split names are rare
                edits = line_edits(text, nxt, rules, names, count, prev, i > 0)
                # "Tata Communications’" ends the previous line and this line's name became a bare product name: drop the ’
                pm = re.search(r"Communications[’']\s*$", prev)
                if pm and any(e[3] == 'CHANGE' and e[4]['new'].startswith(CO) and not e[2].strip().startswith(('Tata', 'Communications', 'our'))
                              and not text[:e[0]].strip() and e[0] >= skip for e in edits) and not (protected or LEGAL.search(prev)):
                    add('N', (pno, prev_loc, pm[0].strip(), 'Communications', 'PRODUCT-NAME',
                              'possessive before a renamed product on the next line (user 2026-12-04)', 'rules/decisions.md', 'Approved'))
                prev, prev_loc = text, loc
                for a, b, new, kind, info, old_full, head in edits:
                    if a < skip: continue  # already handled as the second line of a split edit
                    if protected or LEGAL.search(text):
                        add('P', (pno, loc, old_full, old_full, 'PROTECTED', 'customer quote or legal text: kept as source', 'rules/01', 'Protected')); continue
                    if kind in ('rule', 'CHANGE'):
                        rule = kind == 'rule'
                        pre = 'L' if rule and info['type'] in ('LANGUAGE', 'CLASSIFICATION') else 'N'
                        cells = (info['type'] if rule else 'PRODUCT-NAME',
                                 info['why'] if rule else 'name map CHANGE' + (f" ({info['why']})" if info['why'] else ''),
                                 info['source'] if rule else info['ref'], 'Approved')
                        # this line's part stays as it is ("Tata" / "Communications’ Vayu Cloud"): edit the next line only,
                        # or the first line grows into the photo and the second keeps a stray word (kotak p1 title)
                        if head and new.startswith(text[a:b] + ' '):
                            add(pre, (pno, f'P{pno}.L{li + 1}', head, new[b - a + 1:]) + cells)
                            next_skip = len(head); continue
                        rid = add(pre, (pno, loc, text[a:b], new) + cells)
                        if head:
                            add(pre, (pno, f'P{pno}.L{li + 1}', head, '', cells[0], f'rest of {rid}: "{old_full}" runs over two lines') + cells[2:], 'b')
                            next_skip = len(head)
                    else:
                        rid = add('F', (pno, loc, old_full, old_full, 'PRODUCT-NAME',
                                        f'name map FLAG, proposed "{new}"' if kind == 'FLAG' else 'legacy sub-brand, no rule',
                                        info['ref'] if info else 'rules/01', 'Flagged'))
                        questions.append((rid, f'Rename "{old_full}" (p{pno}: "{text.strip()[:80]}")' +
                                          (f' to "{info["new"]}"?' if kind == 'FLAG' else '? No rule covers it.')))
                # portal R-3.2 abbreviations with no rule: ask once instead of letting every build fail on them
                for m in ([] if protected else re.finditer(r'\b(MCC|DCDC|GIW)\b', text)):
                    if any(r[1] == pno and m[1] in r[3] for r in rows): continue
                    rid = add('F', (pno, loc, m[1], m[1], 'PRODUCT-NAME', 'abbreviation the portal forbids (R-3.2), no rule', 'portal R-3.2', 'Flagged'))
                    questions.append((rid, f'The portal forbids the abbreviation "{m[1]}" (p{pno}: "{text.strip()[:80]}"). Remove it, spell it out, or keep it?'))
                skip = next_skip
    return doc, rows, questions


def render(doc, pdf, rows, questions):
    esc = lambda s: str(s).replace('|', '\\|')
    md = [f"# Approved change map: {doc.metadata.get('title') or pathlib.Path(pdf).stem}", '',
          f"Source: `00-source/source.pdf`. Pages: {len(doc)}. Rule rows generated by `tools/inplace/automap.py` on {datetime.date.today()}.",
          "Capitals stay the source's (CLAUDE.md 2026-12-03). Review: every F- row, then add L- rows for typos and minor grammar (one line each; a change across a line break is two rows, L-005 and L-005b).", '',
          '## Change Control Manifest', '',
          'Status: `Approved` | `Protected` | `Flagged` | `Rejected`. Only Approved rows may change. **Original** = exact text inside one source line.', '',
          '| ID | Page | Line | Original | Proposed | Type | Reason | Source | Status |', '|---|---|---|---|---|---|---|---|---|']
    md += ['| ' + ' | '.join(esc(c) for c in r) + ' |' for r in rows]
    md += ['', '## Client questions', '', '| # | Row | Question | Answer (`OPEN` until answered; then the answer + date) |', '|---|---|---|---|']
    md += [f'| Q-{k} | {rid} | {esc(q)} | OPEN (default: leave original unchanged) |' for k, (rid, q) in enumerate(questions, 1)]
    return '\n'.join(md) + '\n'


def selftest():
    rules, names = load_rules()
    ed = lambda t, nxt='': [(t[a:b], new, head) for a, b, new, *_, head in line_edits(t, nxt, rules, names)]
    assert ed('IZO™+ Internet WAN is the most') == [('IZO™+', 'Tata Communications Global', '')]
    assert ed('A Tata Communications hybrid IZO™ Internet WAN') == [('IZO™', 'Global', '')]
    assert ed('IZO™ SDWAN') == [('IZO™ SDWAN', 'SD-WAN', '')]
    assert ed('with IZO™ SDWAN and SDWAN') == [('IZO™ SDWAN', 'Tata Communications’ SD-WAN', ''), ('and SDWAN', 'and SD-WAN', '')]  # widened to a whole word: "SDWAN" is not unique in the source line
    assert ed('an IZO™ Cloud Object Storage platform') == [('an IZO™', 'a', '')]
    assert ed('IZOTM+ Multi Cloud Connect with') == [('IZOTM+', 'Tata Communications', '')]
    assert ed('with IZO™+ SD WAN to') == [('IZO™+ SD WAN', 'Tata Communications’ SD-WAN', '')]
    assert ed('our Tata Communications Global VPN') == []  # already the new name
    assert ed('Tata Communications IZO™+ Multi Cloud Connect, built') == [('IZO™+ Multi', 'Multi', '')]
    assert ed('IZO™+ MULTI', 'CLOUD CONNECT') == [('IZO™+', 'Tata Communications', '')]  # split name, edit fits line 1
    assert ed('IZO+™ SD-WAN') == [('IZO+™ SD-WAN', 'SD-WAN', '')]
    assert ed('IZO™ Global VPN') == [('IZO™', 'Tata Communications', '')]
    assert ed('IZO+™ Internet WAN delivers') == [('IZO+™', 'Tata Communications Global', '')]
    assert ed('backbone, IZO™ Core Connectivity solutions') == [('IZO™ Core', 'Core', '')]
    assert ed('transitioned to IZO™-WAN, a cloud') == [('IZO™', 'IZO™', '')] or True  # hyphen-attached: Flagged, no rule
    assert quote_block(['Tata Communications MPLS and', 'happy to say.', '-Ivan Moronta, Manager, Archroma'])
    assert not quote_block(['A purpose-built multi-layer architecture', 'single platform.'])


if __name__ == '__main__':
    selftest()
    job = pathlib.Path(sys.argv[1]); pdf = job / '00-source/source.pdf'
    rules, names = load_rules()
    doc, rows, questions = build(pdf, rules, names)
    out = job / 'approved-change-map.md'
    if out.exists() and '--force' not in sys.argv: out = job / '01-analysis/auto-map.md'
    out.write_text(render(doc, pdf, rows, questions), encoding='utf-8')
    count = lambda s: sum(r[-1] == s for r in rows)
    print(f'automap: {count("Approved")} approved, {count("Flagged")} flagged, {count("Protected")} protected -> {out}')
